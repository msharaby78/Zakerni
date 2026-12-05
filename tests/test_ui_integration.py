"""Increment 4 tests: Saved Passages, Settings save/cancel/restore, Tray menu/tooltip, Fallback, Controller."""

from datetime import datetime
from pathlib import Path
import sys
import tempfile
import unittest

from PySide6.QtWidgets import QApplication

from zakerni.app import ZakerniAppController
from zakerni.db import QuranRepository
from zakerni.state import Settings
from zakerni.ui.saved_window import SavedPassagesDialog
from zakerni.ui.settings_window import SettingsDialog


class UIIntegrationTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.app = QApplication.instance() or QApplication(sys.argv)

    def test_controller_reminder_browse_bookmarks_and_fallback(self) -> None:
        fixed_now = datetime(2026, 12, 4, 10, 0, 0)
        with tempfile.TemporaryDirectory() as tmp:
            ctrl = ZakerniAppController(
                self.app,
                data_dir=Path(tmp),
                force_no_tray=True,
                now_fn=lambda: fixed_now,
            )
            try:
                self.assertFalse(ctrl.tray_available)
                self.assertIsNotNone(ctrl.fallback_window)
                self.assertTrue(ctrl.fallback_window.isVisible())

                # Tray menu exact action order & no custom QSS
                action_texts = [a.text() for a in ctrl.tray.menu.actions() if not a.isSeparator()]
                self.assertEqual(
                    action_texts,
                    [
                        "عرض مقطع الآن",
                        "إيقاف مؤقت لبقية اليوم",
                        "المقاطع المحفوظة",
                        "الإعدادات",
                        "إنهاء",
                    ],
                )
                self.assertEqual(ctrl.tray.menu.styleSheet(), "")

                # Show passage 1 (Al-Fatiha)
                ctrl.show_saved_passage()
                self.assertTrue(ctrl.reading_window.isVisible())
                self.assertEqual(ctrl.state.current_passage_id, 1)

                # Postpone keeps position 1 and updates tooltip
                ctrl.on_postpone(15)
                self.assertEqual(ctrl.state.current_passage_id, 1)
                tip, _badge, paused = ctrl.build_status_text(fixed_now)
                self.assertIn("مؤجل", tip)
                self.assertFalse(paused)

                # Mark read advances 1 -> 2
                ctrl.show_saved_passage()
                ctrl.on_mark_read()
                self.assertEqual(ctrl.state.current_passage_id, 2)

                # Browse next shows 3 in browse mode without moving saved position (2)
                ctrl.show_saved_passage()
                ctrl.on_browse_next()
                self.assertEqual(ctrl._displayed_passage_id, 3)
                self.assertEqual(ctrl.state.current_passage_id, 2)
                self.assertTrue(ctrl.reading_window.browse_banner.isVisible())

                # Dismiss preserves saved position 2
                ctrl.on_dismiss()
                self.assertEqual(ctrl.state.current_passage_id, 2)

                # Bookmark toggle + SavedPassagesDialog
                ctrl.on_toggle_bookmark(3)
                self.assertIn(3, ctrl.state.bookmarks)

                saved_dlg = SavedPassagesDialog()
                summaries = ctrl.repo.get_passage_summaries(ctrl.state.bookmarks)
                saved_dlg.set_passages(summaries, ctrl.total_passages)
                self.assertEqual(saved_dlg.list_widget.count(), 1)
                self.assertFalse(saved_dlg.empty_label.isVisible())
                saved_dlg.bookmark_removed.connect(ctrl._remove_bookmark_from_dialog)
                saved_dlg._on_remove_selected()
                self.assertEqual(ctrl.state.bookmarks, [])
                self.assertFalse(saved_dlg.list_widget.isVisible())
                self.assertFalse(saved_dlg.empty_label.isHidden())
                saved_dlg.close()

                # Pause / resume updates tooltip & fallback status
                ctrl.toggle_pause_today()
                tip_p, badge_p, is_p = ctrl.build_status_text(fixed_now)
                self.assertTrue(is_p)
                self.assertIn("متوقف", tip_p)
                self.assertIsNotNone(badge_p)
                self.assertIn("استئناف", ctrl.fallback_window.pause_btn.text())
                ctrl.toggle_pause_today()
                self.assertFalse(ctrl.scheduler.is_paused_today(fixed_now, ctrl.state))
            finally:
                ctrl.tick_timer.stop()
                ctrl.reading_window.close()
                if ctrl.fallback_window:
                    ctrl.fallback_window.close()

    def test_settings_dialog_validation_save_cancel_restore(self) -> None:
        initial = Settings(interval_minutes=45, postpone_minutes=10, theme="dark")
        dlg = SettingsDialog(initial)
        try:
            self.assertEqual(dlg.current_interval_value(), 45)
            self.assertEqual(dlg.theme_combo.currentData(), "dark")

            # Invalid quiet hours (equal start & end) shows Arabic error and blocks save
            dlg.quiet_checkbox.setChecked(True)
            dlg.quiet_start_edit.setTime(dlg.quiet_start_edit.time().fromString("23:00", "HH:mm"))
            dlg.quiet_end_edit.setTime(dlg.quiet_end_edit.time().fromString("23:00", "HH:mm"))
            dlg._on_save()
            self.assertIsNone(dlg.result_settings())
            self.assertFalse(dlg.error_label.isHidden())
            self.assertTrue(len(dlg.error_label.text()) > 0)

            # Restore defaults resets interval=60, postpone=15, theme=light, quiet=False
            dlg._on_restore_defaults()
            self.assertEqual(dlg.current_interval_value(), 60)
            self.assertEqual(dlg.postpone_combo.currentData(), 15)
            self.assertEqual(dlg.theme_combo.currentData(), "light")
            self.assertFalse(dlg.quiet_checkbox.isChecked())

            # Save valid custom settings
            dlg.interval_combo.setCurrentIndex(dlg.interval_combo.findData(-1))
            dlg.custom_interval_spin.setValue(75)
            dlg.quiet_checkbox.setChecked(True)
            dlg.quiet_start_edit.setTime(dlg.quiet_start_edit.time().fromString("23:30", "HH:mm"))
            dlg.quiet_end_edit.setTime(dlg.quiet_end_edit.time().fromString("05:30", "HH:mm"))
            dlg._on_save()
            res = dlg.result_settings()
            self.assertIsNotNone(res)
            self.assertEqual(res.interval_minutes, 75)
            self.assertTrue(res.quiet_hours_enabled)
            self.assertEqual((res.quiet_start, res.quiet_end), ("23:30", "05:30"))
        finally:
            dlg.close()

    def test_jump_to_surah_ayah_lookup(self) -> None:
        repo = QuranRepository()
        pid = repo.find_passage_by_surah_ayah(112, 1)
        p = repo.get_passage(pid)
        self.assertEqual(p.surah_id, 112)
        self.assertEqual(p.verses[0].ayah_number, 1)


if __name__ == "__main__":
    unittest.main(verbosity=2)
