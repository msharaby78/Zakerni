"""Saved verses, modern RTL selectors, settings, tray order, fallback, and controller tests."""

from datetime import datetime
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QApplication, QLabel, QAbstractSpinBox

from zakerni.app import ZakerniAppController
from zakerni.arabic import to_arabic_indic
from zakerni.db import QuranRepository
from zakerni.state import Settings
from zakerni.theme import DARK_THEME, LIGHT_THEME, build_stylesheet
from zakerni.ui.dialogs import JumpToVerseDialog
from zakerni.ui.saved_window import SavedVersesDialog
from zakerni.ui.settings_window import SettingsDialog


class UIIntegrationTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.app = QApplication.instance() or QApplication(sys.argv)
        cls.app.setLayoutDirection(Qt.LayoutDirection.RightToLeft)

    def test_controller_reminder_browse_bookmarks_start_here_and_fallback(self) -> None:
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
                self.assertEqual(ctrl.total_verses, 6236)
                self.assertEqual(ctrl.state.current_verse_id, 1)

                # Tray has the same five-item order; separators are ignored.
                action_texts = [a.text() for a in ctrl.tray.menu.actions() if not a.isSeparator()]
                self.assertEqual(
                    action_texts,
                    [
                        "عرض آية الآن",
                        "إيقاف مؤقت لبقية اليوم",
                        "الآيات المحفوظة",
                        "الإعدادات",
                        "إنهاء",
                    ],
                )
                self.assertEqual(ctrl.tray.menu.layoutDirection(), Qt.LayoutDirection.RightToLeft)

                # The reader renders one verse and verse-based progress.
                ctrl.show_saved_verse()
                self.assertTrue(ctrl.reading_window.isVisible())
                self.assertEqual(ctrl.state.current_verse_id, 1)
                self.assertIn("الآية ١ من ٦٬٢٣٦", ctrl.reading_window.progress_badge.text())
                self.assertEqual(ctrl.reading_window._current_verse.id, 1)
                self.assertEqual(ctrl.reading_window.quran_view.toPlainText().count("۝"), 1)
                self.assertEqual(ctrl.reading_window.gear_btn.accessibleName(), "فتح الإعدادات")
                self.assertTrue(ctrl.reading_window.gear_btn.icon().isNull() is False)
                self.assertFalse(hasattr(ctrl.reading_window, "overflow_btn"))
                self.assertEqual(ctrl.reading_window.more_menu.actions()[0].text(), "الآيات المحفوظة")
                self.assertNotIn("الإعدادات", [action.text() for action in ctrl.reading_window.more_menu.actions()])
                self.assertIn("الجزء ١", ctrl.reading_window.juz_badge.text())

                # Postpone keeps position 1 and updates tooltip.
                ctrl.on_postpone(15)
                self.assertEqual(ctrl.state.current_verse_id, 1)
                tip, _badge, paused = ctrl.build_status_text(fixed_now)
                self.assertIn("مؤجل", tip)
                self.assertFalse(paused)

                # Explicit read confirmation advances exactly one verse.
                ctrl.show_saved_verse()
                ctrl.on_mark_read()
                self.assertEqual(ctrl.state.current_verse_id, 2)

                # Browsing next shows verse 3 without moving saved position (2).
                ctrl.show_saved_verse()
                ctrl.on_browse_next()
                self.assertEqual(ctrl._displayed_verse_id, 3)
                self.assertEqual(ctrl.state.current_verse_id, 2)
                self.assertTrue(ctrl.reading_window.browse_banner.isVisible())
                self.assertIn("الآية ٣", ctrl.reading_window.browse_label.text())

                # Dismiss and an unconfirmed Start From Here preserve the saved verse.
                ctrl.on_dismiss()
                self.assertEqual(ctrl.state.current_verse_id, 2)
                with patch("zakerni.app.ConfirmStartHereDialog.exec", return_value=0):
                    ctrl.on_start_from_here(9)
                self.assertEqual(ctrl.state.current_verse_id, 2)

                # Only confirmation commits the requested verse position.
                with patch("zakerni.app.ConfirmStartHereDialog.exec", return_value=1):
                    ctrl.on_start_from_here(9)
                self.assertEqual(ctrl.state.current_verse_id, 9)
                self.assertEqual(ctrl._displayed_verse_id, 9)

                # Bookmark a verse and exercise the saved-verse dialog.
                ctrl.on_toggle_bookmark(3)
                self.assertIn(3, ctrl.state.bookmarks)
                saved_dlg = SavedVersesDialog()
                summaries = ctrl.repo.get_verse_summaries(ctrl.state.bookmarks)
                saved_dlg.set_verses(summaries, ctrl.total_verses)
                self.assertEqual(saved_dlg.layoutDirection(), Qt.LayoutDirection.RightToLeft)
                self.assertEqual(saved_dlg.list_widget.layoutDirection(), Qt.LayoutDirection.RightToLeft)
                self.assertTrue(saved_dlg.list_widget.item(0).textAlignment() & Qt.AlignmentFlag.AlignRight)
                self.assertEqual(saved_dlg.list_widget.count(), 1)
                self.assertFalse(saved_dlg.empty_label.isVisible())
                self.assertEqual(saved_dlg.list_widget.item(0).data(Qt.ItemDataRole.UserRole), 3)
                saved_dlg.bookmark_removed.connect(ctrl._remove_bookmark_from_dialog)
                saved_dlg._on_remove_selected()
                self.assertEqual(ctrl.state.bookmarks, [])
                self.assertFalse(saved_dlg.list_widget.isVisible())
                self.assertFalse(saved_dlg.empty_label.isHidden())
                saved_dlg.close()

                # A verse in a grouped tafsir block still displays the entire verbatim explanation.
                with ctrl.repo._connect() as conn:
                    grouped = conn.execute(
                        """
                        SELECT v.id, tb.start_ayah, tb.end_ayah, tb.text_muyassar
                        FROM verses v JOIN tafsir_blocks tb ON tb.id = v.tafsir_block_id
                        WHERE tb.start_ayah < tb.end_ayah ORDER BY v.id LIMIT 1
                        """
                    ).fetchone()
                grouped_id, block_start, block_end, exact_tafsir = grouped
                grouped_verse = ctrl.repo.get_verse(grouped_id)
                ctrl.show_verse(grouped_id)
                expected_citation = (
                    f"الآيات {to_arabic_indic(block_start)}–{to_arabic_indic(block_end)} "
                    f"({grouped_verse.surah_name_ar}): "
                )
                self.assertEqual(
                    ctrl.reading_window.tafsir_view.toPlainText(),
                    exact_tafsir,
                    "Tafsir block range citation is intentionally omitted from display only.",
                )
                self.assertNotIn(expected_citation, ctrl.reading_window.tafsir_view.toPlainText())
                self.assertEqual(ctrl.reading_window.quran_view.toPlainText().count("۝"), 1)

                # Pause / resume behavior remains unchanged.
                ctrl.toggle_pause_today()
                tip_p, badge_p, is_p = ctrl.build_status_text(fixed_now)
                self.assertTrue(is_p)
                self.assertIn("متوقف", tip_p)
                self.assertIsNotNone(badge_p)
                self.assertIn("استئناف", ctrl.fallback_window.pause_btn.text())
                ctrl.toggle_pause_today()
                self.assertFalse(ctrl.scheduler.is_paused_today(fixed_now, ctrl.state))

                # Window surfaces and Arabic labels are RTL/right-aligned.
                for window in (ctrl.reading_window, ctrl.fallback_window):
                    self.assertEqual(window.layoutDirection(), Qt.LayoutDirection.RightToLeft)
                self.assertEqual(ctrl.reading_window.quran_view.layoutDirection(), Qt.LayoutDirection.RightToLeft)
                self.assertEqual(ctrl.reading_window.tafsir_view.layoutDirection(), Qt.LayoutDirection.RightToLeft)
                self.assertTrue(ctrl.reading_window.surah_label.alignment() & Qt.AlignmentFlag.AlignRight)
                self.assertTrue(ctrl.fallback_window.status_label.alignment() & Qt.AlignmentFlag.AlignRight)
            finally:
                ctrl.tick_timer.stop()
                ctrl.reading_window.close()
                if ctrl.fallback_window:
                    ctrl.fallback_window.close()

    def test_settings_dialog_validation_save_cancel_restore_and_rtl(self) -> None:
        initial = Settings(interval_minutes=45, postpone_minutes=10, theme="dark")
        dlg = SettingsDialog(initial)
        try:
            self.assertEqual(dlg.current_interval_value(), 45)
            self.assertEqual(dlg.interval_combo.currentData(), 45)
            self.assertTrue(dlg.custom_interval_spin.isHidden())
            self.assertEqual(dlg.theme_combo.currentData(), "dark")
            self.assertEqual(dlg.layoutDirection(), Qt.LayoutDirection.RightToLeft)
            for label in dlg.findChildren(QLabel):
                if label.text():
                    self.assertTrue(label.alignment() & Qt.AlignmentFlag.AlignRight, label.text())
            for combo in (dlg.interval_combo, dlg.postpone_combo, dlg.theme_combo):
                self.assertEqual(combo.objectName(), "ModernCombo")
                self.assertEqual(combo.layoutDirection(), Qt.LayoutDirection.RightToLeft)
                self.assertEqual(combo.view().layoutDirection(), Qt.LayoutDirection.RightToLeft)

            # Custom interval mode is the only time the separately-labelled spinbox is shown.
            dlg.interval_combo.setCurrentIndex(dlg.interval_combo.findData(30))
            self.assertTrue(dlg.custom_interval_spin.isHidden())
            dlg.interval_combo.setCurrentIndex(dlg.interval_combo.findData(-1))
            self.assertFalse(dlg.custom_interval_spin.isHidden())
            self.assertEqual(dlg.quiet_start_edit.accessibleName(), "وقت بداية ساعات الهدوء")
            self.assertEqual(dlg.quiet_end_edit.accessibleName(), "وقت نهاية ساعات الهدوء")
            self.assertEqual(dlg.quiet_start_edit.layoutDirection(), Qt.LayoutDirection.LeftToRight)
            self.assertEqual(dlg.quiet_end_edit.layoutDirection(), Qt.LayoutDirection.LeftToRight)
            self.assertEqual(dlg.quiet_start_edit.time().toString("HH:mm"), "23:00")
            self.assertEqual(dlg.quiet_end_edit.time().toString("HH:mm"), "06:00")
            self.assertEqual(dlg.quiet_start_edit.buttonSymbols(), QAbstractSpinBox.ButtonSymbols.UpDownArrows)
            self.assertEqual(dlg.quiet_end_edit.buttonSymbols(), QAbstractSpinBox.ButtonSymbols.UpDownArrows)
            dlg.quiet_checkbox.setChecked(True)
            self.assertTrue(dlg.quiet_start_edit.isEnabled())
            dlg.quiet_checkbox.setChecked(False)
            self.assertFalse(dlg.quiet_start_edit.isEnabled())
            self.assertFalse(dlg.quiet_end_edit.isEnabled())

            # Invalid quiet hours (equal start & end) show an Arabic error and block save.
            dlg.quiet_checkbox.setChecked(True)
            dlg.quiet_start_edit.setTime(dlg.quiet_start_edit.time().fromString("23:00", "HH:mm"))
            dlg.quiet_end_edit.setTime(dlg.quiet_end_edit.time().fromString("23:00", "HH:mm"))
            dlg._on_save()
            self.assertIsNone(dlg.result_settings())
            self.assertFalse(dlg.error_label.isHidden())
            self.assertGreater(len(dlg.error_label.text()), 0)

            # Restore defaults resets interval=60, postpone=15, theme=light, quiet=False.
            dlg._on_restore_defaults()
            self.assertEqual(dlg.current_interval_value(), 60)
            self.assertEqual(dlg.postpone_combo.currentData(), 15)
            self.assertEqual(dlg.theme_combo.currentData(), "light")
            self.assertFalse(dlg.quiet_checkbox.isChecked())

            # Save valid custom settings.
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

    def test_surah_and_verse_dropdowns_are_modern_and_keep_individual_verse(self) -> None:
        repo = QuranRepository()
        dlg = JumpToVerseDialog(repo.get_surahs(), current_surah=112, current_ayah=1)
        try:
            self.assertEqual(dlg.layoutDirection(), Qt.LayoutDirection.RightToLeft)
            self.assertEqual(dlg.selected_surah_ayah(), (112, 1))
            for label in dlg.findChildren(QLabel):
                if label.text():
                    self.assertTrue(label.alignment() & Qt.AlignmentFlag.AlignRight, label.text())
            for combo in (dlg.surah_combo, dlg.ayah_combo):
                self.assertEqual(combo.objectName(), "ModernCombo")
                self.assertEqual(combo.layoutDirection(), Qt.LayoutDirection.RightToLeft)
                self.assertEqual(combo.view().layoutDirection(), Qt.LayoutDirection.RightToLeft)
            self.assertIn("QComboBox::drop-down", build_stylesheet(LIGHT_THEME))
            self.assertIn("QComboBox QAbstractItemView::item:hover", build_stylesheet(DARK_THEME))

            # Selecting another surah rebuilds the verse selector without passage IDs.
            dlg.surah_combo.setCurrentIndex(dlg.surah_combo.findData(2))
            self.assertEqual(dlg.ayah_combo.count(), 286)
            dlg.ayah_combo.setCurrentIndex(dlg.ayah_combo.findData(142))
            self.assertEqual(dlg.selected_surah_ayah(), (2, 142))
            self.assertEqual(repo.find_verse_by_surah_ayah(*dlg.selected_surah_ayah()), 149)
        finally:
            dlg.close()

    def test_settings_theme_styles_include_dropdown_hover_focus_and_both_palettes(self) -> None:
        for theme in (LIGHT_THEME, DARK_THEME):
            qss = build_stylesheet(theme)
            self.assertIn(f"background-color: {theme.surface};", qss)
            self.assertIn("QComboBox:hover", qss)
            self.assertIn("QComboBox:focus", qss)
            self.assertIn("QComboBox::drop-down:hover", qss)
            self.assertIn("QComboBox::down-arrow", qss)
            self.assertIn(f"chevron-down-{theme.name}.png", qss)
            self.assertIn("QSpinBox::up-arrow", qss)
            self.assertIn("QTimeEdit::down-arrow", qss)
            self.assertIn("QCheckBox::indicator:checked", qss)
            self.assertIn("QComboBox QAbstractItemView::item:selected", qss)
            self.assertIn("text-align: right", qss)


if __name__ == "__main__":
    unittest.main(verbosity=2)
