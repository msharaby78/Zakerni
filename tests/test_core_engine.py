"""Increment 2 tests: repository, state persistence, scheduler, quiet hours, single-instance, autostart."""

from datetime import datetime, timedelta
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

from PySide6.QtWidgets import QApplication

from zakerni.arabic import format_juz_label, format_time_ar, format_verse_for_display, to_arabic_indic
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
    def test_repository_and_layout_only_guards(self) -> None:
        repo = QuranRepository()
        self.assertEqual(repo.get_total_passages(), 599)
        self.assertEqual(len(repo.get_surahs()), 114)

        p1 = repo.get_passage(1)
        self.assertEqual(p1.surah_id, 1)
        self.assertEqual((p1.start_ayah, p1.end_ayah), (1, 7))
        self.assertEqual(len(p1.verses), 7)

        # Stored DB text remains pure; layout-only guard adds U+00A0 U+2060 at format time
        p_waqf = repo.get_passage(repo.find_passage_by_surah_ayah(2, 25))
        v25 = next(v for v in p_waqf.verses if v.ayah_number == 25)
        self.assertNotIn("\u2060", v25.text_uthmani)
        formatted = format_verse_for_display(v25.text_uthmani, v25.ayah_number)
        self.assertIn("\u00a0\u2060\u06dd٢٥", formatted)
        self.assertIn("\u00a0\u2060\u06d6", formatted)

        self.assertEqual(format_juz_label(1, 1), "الجزء ١")
        self.assertEqual(format_juz_label(1, 2), "الجزء ١ – ٢")
        self.assertEqual(to_arabic_indic("120"), "١٢٠")
        self.assertEqual(format_time_ar(datetime(2026, 12, 4, 14, 5)), "٠٢:٠٥ م")

    def test_position_safety_and_snooze(self) -> None:
        state = AppState(current_passage_id=5)
        sched = ReminderScheduler(state, total_passages=599)
        now = datetime(2026, 12, 4, 10, 0, 0)

        # Postpone must NOT advance position
        snooze_until = sched.postpone(now, 15)
        self.assertEqual(state.current_passage_id, 5)
        self.assertEqual(snooze_until, now + timedelta(minutes=15))
        fire, reason = sched.compute_next_fire(now + timedelta(minutes=5))
        self.assertEqual(reason, "snoozed")
        self.assertEqual(fire, snooze_until)

        # Dismiss must NOT advance position and clears snooze
        sched.dismiss(now + timedelta(minutes=5))
        self.assertEqual(state.current_passage_id, 5)
        self.assertIsNone(state.snoozed_until_iso)

        # Mark read advances 5 -> 6 and wraps 599 -> 1
        new_pid = sched.mark_read(now + timedelta(minutes=6))
        self.assertEqual(new_pid, 6)
        self.assertEqual(state.current_passage_id, 6)

        sched.set_reading_position(599)
        self.assertEqual(sched.mark_read(now + timedelta(minutes=7)), 1)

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

        # Pause today while quiet hours cross midnight -> next fire pushes past 06:00 next morning
        t_day = datetime(2026, 12, 4, 15, 0)
        sched.pause_for_today(t_day)
        self.assertTrue(sched.is_paused_today(t_day, state))
        self.assertFalse(sched.is_due(datetime(2026, 12, 4, 20, 0)))
        next_fire, reason = sched.compute_next_fire(t_day)
        self.assertEqual(reason, "paused")
        self.assertEqual(next_fire, datetime(2026, 12, 5, 6, 0))

        # Next day resumes automatically
        self.assertFalse(sched.is_paused_today(datetime(2026, 12, 5, 6, 1), state))

        # Manual resume works immediately
        sched.pause_for_today(t_day)
        sched.resume_today(t_day + timedelta(minutes=10))
        self.assertFalse(sched.is_paused_today(t_day + timedelta(minutes=10), state))

    def test_upgrade_safety_and_corrupt_recovery(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            data_dir = Path(tmp)
            store = StateStore(data_dir=data_dir, total_passages=599)

            # Simulate legacy v1 partial JSON
            legacy = {
                "schema_version": 1,
                "passage_index": 120,
                "interval_minutes": 45,
                "theme": "dark",
                "bookmarks": [1, 120, 9999, "bad"],
            }
            store.path.write_text(json.dumps(legacy), encoding="utf-8")
            loaded = store.load()
            self.assertEqual(loaded.current_passage_id, 120)
            self.assertEqual(loaded.settings.interval_minutes, 45)
            self.assertEqual(loaded.settings.theme, "dark")
            self.assertEqual(loaded.bookmarks, [1, 120])

            # Save back and reload
            store.save(loaded)
            reloaded = store.load()
            self.assertEqual(reloaded.schema_version, 2)
            self.assertEqual(reloaded.current_passage_id, 120)

            # Corrupt JSON creates backup and cleanly returns fresh defaults
            store.path.write_text("{corrupt json", encoding="utf-8")
            recovered = store.load()
            self.assertEqual(recovered.current_passage_id, 1)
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
            # Idempotent disable when already absent
            self.assertTrue(set_autostart_enabled(False))


if __name__ == "__main__":
    unittest.main(verbosity=2)
