"""Core repository, verse-position state, scheduling, and platform integration tests."""

from datetime import datetime, timedelta
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

from PySide6.QtWidgets import QApplication

from zakerni.arabic import (
    format_ayah_ref,
    format_juz_label,
    format_time_ar,
    format_verse_for_display,
    to_arabic_indic,
)
from zakerni.autostart import build_startup_command, is_autostart_enabled, set_autostart_enabled
from zakerni.db import QuranRepository
from zakerni.single_instance import SingleInstanceGuard
from zakerni.state import (
    AppState,
    ReminderScheduler,
    Settings,
    StateStore,
    validate_settings_values,
)


class CoreEngineTests(unittest.TestCase):
    def test_repository_uses_individual_verses_and_layout_only_guards(self) -> None:
        repo = QuranRepository()
        self.assertEqual(repo.get_total_verses(), 6236)
        self.assertEqual(len(repo.get_surahs()), 114)

        verse1 = repo.get_verse(1)
        self.assertEqual((verse1.id, verse1.surah_id, verse1.ayah_number, verse1.juz_number), (1, 1, 1, 1))
        self.assertEqual(repo.find_verse_by_surah_ayah(1, 1), 1)
        self.assertEqual(repo.find_verse_by_surah_ayah(2, 1), 8)
        boundary_verse = repo.get_verse(repo.find_verse_by_surah_ayah(2, 142))
        self.assertEqual(boundary_verse.juz_number, 2)
        self.assertEqual(format_juz_label(boundary_verse.juz_number), "الجزء ٢")

        # Stored DB text remains pure; layout-only guard adds U+00A0 U+2060 at display time.
        v25_id = repo.find_verse_by_surah_ayah(2, 25)
        v25 = repo.get_verse(v25_id)
        self.assertNotIn("\u2060", v25.text_uthmani)
        self.assertNotIn("\u00a0", v25.text_uthmani)
        formatted = format_verse_for_display(v25.text_uthmani, v25.ayah_number)
        self.assertIn("\u00a0\u2060\u06dd٢٥", formatted)
        self.assertIn("\u00a0\u2060\u06d6", formatted)

        self.assertEqual(format_juz_label(1), "الجزء ١")
        self.assertEqual(format_ayah_ref("الفاتحة", 1), "سورة الفاتحة — الآية ١")
        self.assertEqual(to_arabic_indic("120"), "١٢٠")
        self.assertEqual(format_time_ar(datetime(2026, 12, 4, 14, 5)), "٠٢:٠٥ م")

    def test_group_tafsir_is_returned_verbatim_for_each_verse(self) -> None:
        repo = QuranRepository()
        with repo._connect() as conn:
            row = conn.execute(
                """
                SELECT v.id, tb.id, tb.start_ayah, tb.end_ayah, tb.text_muyassar
                FROM verses v JOIN tafsir_blocks tb ON tb.id = v.tafsir_block_id
                WHERE tb.start_ayah < tb.end_ayah
                ORDER BY v.id LIMIT 1
                """
            ).fetchone()
        self.assertIsNotNone(row)
        verse_id, block_id, start, end, expected_text = row
        verse = repo.get_verse(verse_id)
        self.assertEqual(verse.tafsir_block.id, block_id)
        self.assertEqual((verse.tafsir_block.start_ayah, verse.tafsir_block.end_ayah), (start, end))
        self.assertEqual(verse.tafsir_block.text_muyassar, expected_text)
        self.assertNotEqual(start, end)

    def test_legacy_state_mapping_is_lazy_and_only_used_for_migration(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            calls: list[str] = []

            def load_legacy_map() -> dict[int, int]:
                calls.append("called")
                return {120: 1234}

            store = StateStore(
                data_dir=Path(tmp),
                total_verses=6236,
                legacy_passage_map_loader=load_legacy_map,
            )
            store.path.write_text(
                json.dumps({"schema_version": 3, "current_verse_id": 123, "bookmarks": [456]}),
                encoding="utf-8",
            )
            self.assertEqual(store.load().current_verse_id, 123)
            self.assertEqual(calls, [])

            store.path.write_text(
                json.dumps({"schema_version": 2, "current_passage_id": 120}),
                encoding="utf-8",
            )
            self.assertEqual(store.load().current_verse_id, 1234)
            self.assertEqual(calls, ["called"])

    def test_position_safety_and_verse_wrap(self) -> None:
        state = AppState(current_verse_id=5)
        sched = ReminderScheduler(state, total_verses=6236)
        now = datetime(2026, 12, 4, 10, 0, 0)

        # Postpone must NOT advance the saved verse.
        snooze_until = sched.postpone(now, 15)
        self.assertEqual(state.current_verse_id, 5)
        self.assertEqual(snooze_until, now + timedelta(minutes=15))
        fire, reason = sched.compute_next_fire(now + timedelta(minutes=5))
        self.assertEqual(reason, "snoozed")
        self.assertEqual(fire, snooze_until)

        # Dismiss must NOT advance the saved verse and clears snooze.
        sched.dismiss(now + timedelta(minutes=5))
        self.assertEqual(state.current_verse_id, 5)
        self.assertIsNone(state.snoozed_until_iso)

        # Only an explicit read confirmation advances one verse.
        next_verse_id = sched.mark_read(now + timedelta(minutes=6))
        self.assertEqual(next_verse_id, 6)
        self.assertEqual(state.current_verse_id, 6)

        # The last Quran verse wraps directly to verse one.
        sched.set_reading_position(6236)
        self.assertEqual(sched.mark_read(now + timedelta(minutes=7)), 1)
        self.assertEqual(state.current_verse_id, 1)

        with self.assertRaises(ValueError):
            sched.set_reading_position(6237)

    def test_pause_until_end_of_today_and_quiet_hours_cross_midnight(self) -> None:
        settings = Settings(
            interval_minutes=60,
            quiet_hours_enabled=True,
            quiet_start="23:00",
            quiet_end="06:00",
        )
        state = AppState(settings=settings)
        sched = ReminderScheduler(state)

        # Cross-midnight checks
        self.assertTrue(sched.is_in_quiet_hours(datetime(2026, 12, 4, 23, 0), settings))
        self.assertTrue(sched.is_in_quiet_hours(datetime(2026, 12, 4, 23, 45), settings))
        self.assertTrue(sched.is_in_quiet_hours(datetime(2026, 12, 5, 0, 15), settings))
        self.assertTrue(sched.is_in_quiet_hours(datetime(2026, 12, 5, 5, 59), settings))
        self.assertFalse(sched.is_in_quiet_hours(datetime(2026, 12, 5, 6, 0), settings))
        self.assertFalse(sched.is_in_quiet_hours(datetime(2026, 12, 4, 22, 59), settings))

        # Same-day quiet hours
        day_quiet = Settings(quiet_hours_enabled=True, quiet_start="13:00", quiet_end="15:00")
        self.assertTrue(sched.is_in_quiet_hours(datetime(2026, 12, 4, 14, 0), day_quiet))
        self.assertFalse(sched.is_in_quiet_hours(datetime(2026, 12, 4, 15, 0), day_quiet))

        # Pause today while quiet hours cross midnight -> next fire pushes past 06:00 next morning.
        t_day = datetime(2026, 12, 4, 15, 0)
        sched.pause_for_today(t_day)
        self.assertTrue(sched.is_paused_today(t_day, state))
        self.assertFalse(sched.is_due(datetime(2026, 12, 4, 20, 0)))
        next_fire, reason = sched.compute_next_fire(t_day)
        self.assertEqual(reason, "paused")
        self.assertEqual(next_fire, datetime(2026, 12, 5, 6, 0))

        # Next day resumes automatically.
        self.assertFalse(sched.is_paused_today(datetime(2026, 12, 5, 6, 1), state))

        # Manual resume works immediately.
        sched.pause_for_today(t_day)
        sched.resume_today(t_day + timedelta(minutes=10))
        self.assertFalse(sched.is_paused_today(t_day + timedelta(minutes=10), state))

    def test_upgrade_converts_legacy_position_json_to_verse_ids(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            data_dir = Path(tmp)
            legacy_map = {1: 1, 120: 1234}
            store = StateStore(
                data_dir=data_dir,
                total_verses=6236,
                legacy_passage_to_verse=legacy_map,
            )

            # Simulate the prior schema-v2 JSON; the old units are converted once.
            legacy = {
                "schema_version": 2,
                "current_passage_id": 120,
                "interval_minutes": 45,
                "theme": "dark",
                "bookmarks": [1, 120, 9999, "bad"],
            }
            store.path.write_text(json.dumps(legacy), encoding="utf-8")
            loaded = store.load()
            self.assertEqual(loaded.current_verse_id, 1234)
            self.assertEqual(loaded.settings.interval_minutes, 45)
            self.assertEqual(loaded.settings.theme, "dark")
            self.assertEqual(loaded.bookmarks, [1, 1234])

            store.save(loaded)
            persisted = json.loads(store.path.read_text(encoding="utf-8"))
            self.assertEqual(persisted["schema_version"], 3)
            self.assertEqual(persisted["current_verse_id"], 1234)
            self.assertNotIn("current_passage_id", persisted)
            reloaded = store.load()
            self.assertEqual(reloaded.current_verse_id, 1234)
            self.assertEqual(reloaded.bookmarks, [1, 1234])

            # Older v1 flat keys are also migrated through the same one-time map.
            legacy_v1 = {"schema_version": 1, "passage_index": 120, "theme": "dark"}
            self.assertEqual(
                AppState.from_dict(legacy_v1, 6236, legacy_map).current_verse_id,
                1234,
            )

            # Corrupt JSON creates a backup and safely returns fresh defaults.
            store.path.write_text("{corrupt json", encoding="utf-8")
            recovered = store.load()
            self.assertEqual(recovered.current_verse_id, 1)
            backups = list(data_dir.glob("state.corrupt.*.json"))
            self.assertEqual(len(backups), 1)

    def test_settings_validation_messages(self) -> None:
        self.assertEqual(
            validate_settings_values(60, 15, True, "23:00", "06:00", "light", 22),
            [],
        )
        errs = validate_settings_values(2, 20, True, "23:00", "23:00", "blue", 10)
        self.assertEqual(len(errs), 5)

    def test_single_instance_mutex(self) -> None:
        _app = QApplication.instance() or QApplication(sys.argv)
        guard_id = "Zakerni_Test_Mutex_Case"
        g1 = SingleInstanceGuard(app_id=guard_id)
        g2 = SingleInstanceGuard(app_id=guard_id)
        try:
            self.assertTrue(g1.acquire_or_notify())
            self.assertFalse(g2.acquire_or_notify())
        finally:
            g2.release()
            g1.release()

    def test_autostart_registry_flow(self) -> None:
        fake_store: dict[str, str] = {}

        class _FakeKey:
            def __enter__(self):
                return self

            def __exit__(self, *args):
                return False

        def fake_create_key(_root, _subkey):
            return _FakeKey()

        def fake_open_key(_root, _subkey, _res, _access):
            return _FakeKey()

        def fake_set_value(_key, name, _res, _typ, val):
            fake_store[name] = val

        def fake_query_value(_key, name):
            if name not in fake_store:
                raise FileNotFoundError(name)
            return fake_store[name], 1

        def fake_delete_value(_key, name):
            if name not in fake_store:
                raise FileNotFoundError(name)
            del fake_store[name]

        cmd = build_startup_command(executable=r"C:\Program Files\Zakerni\Zakerni.exe", script_path="main.py")
        self.assertIn("Zakerni.exe", cmd)

        with patch("zakerni.autostart.winreg.CreateKey", side_effect=fake_create_key), \
             patch("zakerni.autostart.winreg.OpenKey", side_effect=fake_open_key), \
             patch("zakerni.autostart.winreg.SetValueEx", side_effect=fake_set_value), \
             patch("zakerni.autostart.winreg.QueryValueEx", side_effect=fake_query_value), \
             patch("zakerni.autostart.winreg.DeleteValue", side_effect=fake_delete_value):
            self.assertFalse(is_autostart_enabled())
            self.assertTrue(set_autostart_enabled(True, command=cmd))
            self.assertTrue(is_autostart_enabled())
            self.assertTrue(set_autostart_enabled(False))
            self.assertFalse(is_autostart_enabled())
            self.assertTrue(set_autostart_enabled(False))


if __name__ == "__main__":
    unittest.main(verbosity=2)
