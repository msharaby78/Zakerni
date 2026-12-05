"""Application controller tying together DB, verse scheduler, windows, tray, and theme."""

from datetime import datetime
import logging
from pathlib import Path
from typing import Callable

from PySide6.QtCore import QObject, QTimer, Qt
from PySide6.QtGui import QFontDatabase, QIcon
from PySide6.QtWidgets import QApplication

from zakerni.arabic import format_ayah_ref, format_time_ar, to_arabic_indic
from zakerni.autostart import set_autostart_enabled
from zakerni.db import QuranRepository
from zakerni.icon import create_app_icon
from zakerni.paths import quran_font_path
from zakerni.state import AppState, ReminderScheduler, Settings, StateStore
from zakerni.theme import build_stylesheet, get_theme, is_windows_high_contrast
from zakerni.ui.dialogs import AboutSourcesDialog, ConfirmStartHereDialog, JumpToVerseDialog
from zakerni.ui.fallback_window import FallbackWindow
from zakerni.ui.reading_window import ReadingWindow
from zakerni.ui.saved_window import SavedVersesDialog
from zakerni.ui.settings_window import SettingsDialog
from zakerni.ui.tray import TrayManager

logger = logging.getLogger("zakerni.app")


class ZakerniAppController(QObject):
    """Main application coordinator; all saved and browsed positions are verse IDs."""

    def __init__(
        self,
        app: QApplication,
        data_dir: Path | None = None,
        force_no_tray: bool = False,
        now_fn: Callable[[], datetime] = datetime.now,
    ) -> None:
        super().__init__()
        self.app = app
        self._now = now_fn

        self.repo = QuranRepository()
        self.total_verses = self.repo.get_total_verses()
        self.store = StateStore(
            data_dir=data_dir,
            total_verses=self.total_verses,
            legacy_passage_map_loader=self.repo.get_legacy_passage_start_verse_map,
        )
        self.state: AppState = self.store.load()
        self.scheduler = ReminderScheduler(self.state, total_verses=self.total_verses)
        self.scheduler.ensure_initialized(self._now())
        self.store.save(self.state)

        self.icon: QIcon = create_app_icon()
        self.app.setWindowIcon(self.icon)
        self.app.setLayoutDirection(Qt.LayoutDirection.RightToLeft)
        self.app.setQuitOnLastWindowClosed(False)

        self.quran_font_family = self._load_quran_font()
        self.apply_theme(self.state.settings.theme)

        self._displayed_verse_id: int = self.state.current_verse_id
        self.reading_window = ReadingWindow(self.quran_font_family, self.total_verses)
        self.reading_window.setWindowIcon(self.icon)
        self.reading_window.set_theme(self.state.settings.theme)
        self._connect_reading_signals()

        self.fallback_window: FallbackWindow | None = None
        self.tray = TrayManager(self.icon, self)
        self.tray.show_verse_requested.connect(self.show_saved_verse)
        self.tray.pause_toggle_requested.connect(self.toggle_pause_today)
        self.tray.saved_requested.connect(self.open_saved_verses)
        self.tray.settings_requested.connect(self.open_settings)
        self.tray.quit_requested.connect(self.quit_app)

        self.tray_available = self.tray.try_start(force_unavailable=force_no_tray)
        if not self.tray_available:
            logger.warning("System tray unavailable; opening fallback window.")
            self._ensure_fallback_window().show()

        self.tick_timer = QTimer(self)
        self.tick_timer.setInterval(15_000)
        self.tick_timer.timeout.connect(self._on_tick)
        self.tick_timer.start()

        self._refresh_status_and_tooltip()

    def _load_quran_font(self) -> str:
        fpath = quran_font_path()
        fid = QFontDatabase.addApplicationFont(str(fpath))
        if fid == -1:
            raise RuntimeError(f"Failed to load bundled Quran font: {fpath}")
        families = QFontDatabase.applicationFontFamilies(fid)
        if not families:
            raise RuntimeError("Bundled Quran font reported no font families")
        return families[0]

    def apply_theme(self, theme_name: str) -> None:
        theme = get_theme(theme_name)
        hc = is_windows_high_contrast()
        self.app.setStyleSheet(build_stylesheet(theme, high_contrast=hc))
        reading_window = getattr(self, "reading_window", None)
        if reading_window is not None:
            reading_window.set_theme(theme_name)

    def _connect_reading_signals(self) -> None:
        rw = self.reading_window
        rw.mark_read_clicked.connect(self.on_mark_read)
        rw.postpone_clicked.connect(self.on_postpone)
        rw.dismiss_clicked.connect(self.on_dismiss)
        rw.browse_prev_clicked.connect(self.on_browse_prev)
        rw.browse_next_clicked.connect(self.on_browse_next)
        rw.return_to_saved_clicked.connect(self.show_saved_verse)
        rw.bookmark_toggled.connect(self.on_toggle_bookmark)
        rw.font_size_changed.connect(self.on_font_size_changed)
        rw.open_saved_clicked.connect(self.open_saved_verses)
        rw.open_jump_clicked.connect(self.open_jump_dialog)
        rw.start_from_here_clicked.connect(self.on_start_from_here)
        rw.pause_toggle_clicked.connect(self.toggle_pause_today)
        rw.open_settings_clicked.connect(self.open_settings)
        rw.open_sources_clicked.connect(self.open_sources_dialog)

    def _ensure_fallback_window(self) -> FallbackWindow:
        if self.fallback_window is None:
            fb = FallbackWindow()
            fb.setWindowIcon(self.icon)
            fb.show_verse_clicked.connect(self.show_saved_verse)
            fb.pause_toggle_clicked.connect(self.toggle_pause_today)
            fb.saved_clicked.connect(self.open_saved_verses)
            fb.settings_clicked.connect(self.open_settings)
            fb.quit_clicked.connect(self.quit_app)
            self.fallback_window = fb
        return self.fallback_window

    def build_status_text(self, now: datetime | None = None) -> tuple[str, str | None, bool]:
        """Return (tray_tooltip, reading_window_status_badge, is_paused)."""
        cur_now = now or self._now()
        fire_dt, reason = self.scheduler.compute_next_fire(cur_now)
        is_paused = self.scheduler.is_paused_today(cur_now, self.state)
        time_str = format_time_ar(fire_dt)

        if reason == "paused":
            tip = f"ذكرني — متوقف مؤقتاً لبقية اليوم (يستأنف {time_str})"
            return tip, "متوقف مؤقتاً اليوم", True
        if reason == "quiet_hours":
            tip = f"ذكرني — ساعات الهدوء (التذكير القادم: {time_str})"
            return tip, f"ساعات الهدوء • القادم {time_str}", False
        if reason == "snoozed":
            tip = f"ذكرني — مؤجل إلى {time_str}"
            return tip, None, False
        tip = f"ذكرني — التذكير القادم: {time_str}"
        return tip, None, False

    def _refresh_status_and_tooltip(self) -> None:
        tip, _badge, is_paused = self.build_status_text()
        self.tray.update_state(tip, is_paused)
        if self.fallback_window is not None:
            self.fallback_window.update_status(tip, is_paused)

    def _render_verse_in_window(self, verse_id: int) -> None:
        self._displayed_verse_id = verse_id
        verse = self.repo.get_verse(verse_id)
        _tip, badge, is_paused = self.build_status_text()
        self.reading_window.set_verse(
            verse=verse,
            saved_verse_id=self.state.current_verse_id,
            is_bookmarked=(verse_id in self.state.bookmarks),
            font_size_pt=self.state.settings.font_size_pt,
            postpone_minutes=self.state.settings.postpone_minutes,
            status_text=badge,
            is_paused=is_paused,
        )

    def show_verse(self, verse_id: int | None = None) -> None:
        vid = verse_id if verse_id is not None else self.state.current_verse_id
        self._render_verse_in_window(vid)
        screen = self.app.primaryScreen()
        if screen is not None:
            avail = screen.availableGeometry()
            max_width = max(340, avail.width() - 32)
            max_height = max(300, avail.height() - 32)
            w = min(self.reading_window.width(), max_width)
            h = min(self.reading_window.height(), max_height)
            self.reading_window.resize(w, h)
        self.reading_window.show()
        self.reading_window.raise_()
        self.reading_window.activateWindow()

    def show_saved_verse(self) -> None:
        self.show_verse(self.state.current_verse_id)

    def _on_tick(self) -> None:
        now = self._now()
        if self.scheduler.is_due(now) and not self.reading_window.isVisible():
            self.show_saved_verse()
        self._refresh_status_and_tooltip()

    def on_mark_read(self) -> None:
        now = self._now()
        next_verse_id = self.scheduler.mark_read(now)
        self.store.save(self.state)
        self._refresh_status_and_tooltip()
        self.reading_window.show_inline_feedback(
            f"تم تسجيل القراءة. الآية التالية {to_arabic_indic(next_verse_id)}."
        )
        self.reading_window.hide()

    def on_postpone(self, minutes: int) -> None:
        now = self._now()
        until = self.scheduler.postpone(now, minutes)
        self.store.save(self.state)
        self._refresh_status_and_tooltip()
        self.reading_window.show_inline_feedback(
            f"تم تأجيل التذكير حتى {format_time_ar(until)}."
        )
        self.reading_window.hide()

    def on_dismiss(self) -> None:
        now = self._now()
        self.scheduler.dismiss(now)
        self.store.save(self.state)
        self._refresh_status_and_tooltip()
        self.reading_window.hide()

    def on_browse_prev(self) -> None:
        if self._displayed_verse_id > 1:
            self._render_verse_in_window(self._displayed_verse_id - 1)

    def on_browse_next(self) -> None:
        if self._displayed_verse_id < self.total_verses:
            self._render_verse_in_window(self._displayed_verse_id + 1)

    def on_toggle_bookmark(self, verse_id: int) -> None:
        added = self.scheduler.toggle_bookmark(verse_id)
        self.store.save(self.state)
        self._render_verse_in_window(self._displayed_verse_id)
        self.reading_window.show_inline_feedback(
            "تم حفظ الآية في الآيات المحفوظة." if added else "تمت إزالة الآية من المحفوظات."
        )

    def on_font_size_changed(self, new_pt: int) -> None:
        self.state.settings.font_size_pt = new_pt
        self.store.save(self.state)

    def toggle_pause_today(self) -> None:
        now = self._now()
        if self.scheduler.is_paused_today(now, self.state):
            self.scheduler.resume_today(now)
            msg = "تم استئناف التذكير اليوم."
        else:
            self.scheduler.pause_for_today(now)
            msg = "تم إيقاف التذكيرات مؤقتاً لبقية اليوم."
        self.store.save(self.state)
        self._refresh_status_and_tooltip()
        if self.reading_window.isVisible():
            self._render_verse_in_window(self._displayed_verse_id)
            self.reading_window.show_inline_feedback(msg)

    def open_saved_verses(self) -> None:
        dlg = SavedVersesDialog(self.reading_window if self.reading_window.isVisible() else None)
        verses = self.repo.get_verse_summaries(self.state.bookmarks)
        dlg.set_verses(verses, self.total_verses)
        dlg.verse_opened.connect(self.show_verse)
        dlg.bookmark_removed.connect(self._remove_bookmark_from_dialog)
        dlg.exec()

    def _remove_bookmark_from_dialog(self, verse_id: int) -> None:
        self.scheduler.remove_bookmark(verse_id)
        self.store.save(self.state)
        if self.reading_window.isVisible() and self._displayed_verse_id == verse_id:
            self._render_verse_in_window(verse_id)

    def open_jump_dialog(self) -> None:
        cur_verse = self.repo.get_verse(self._displayed_verse_id)
        dlg = JumpToVerseDialog(
            self.repo.get_surahs(),
            current_surah=cur_verse.surah_id,
            current_ayah=cur_verse.ayah_number,
            parent=self.reading_window,
        )
        if dlg.exec():
            surah_id, ayah = dlg.selected_surah_ayah()
            verse_id = self.repo.find_verse_by_surah_ayah(surah_id, ayah)
            self.show_verse(verse_id)

    def on_start_from_here(self, verse_id: int) -> None:
        target = self.repo.get_verse(verse_id)
        saved = self.repo.get_verse(self.state.current_verse_id)
        target_lbl = format_ayah_ref(target.surah_name_ar, target.ayah_number)
        saved_lbl = format_ayah_ref(saved.surah_name_ar, saved.ayah_number)
        dlg = ConfirmStartHereDialog(target_lbl, saved_lbl, parent=self.reading_window)
        if dlg.exec():
            self.scheduler.set_reading_position(verse_id)
            self.store.save(self.state)
            self._render_verse_in_window(verse_id)
            self.reading_window.show_inline_feedback("تم تحديث موضع القراءة المحفوظ إلى هذه الآية.")

    def open_settings(self) -> None:
        parent = self.reading_window if self.reading_window.isVisible() else None
        dlg = SettingsDialog(self.state.settings, parent=parent)
        if dlg.exec():
            new_settings = dlg.result_settings()
            if new_settings is not None:
                self.apply_settings(new_settings)

    def apply_settings(self, new_settings: Settings, update_registry: bool = True) -> None:
        if update_registry and new_settings.start_with_windows != self.state.settings.start_with_windows:
            ok = set_autostart_enabled(new_settings.start_with_windows)
            if not ok:
                new_settings.start_with_windows = self.state.settings.start_with_windows
        self.scheduler.apply_settings(new_settings, self._now())
        self.store.save(self.state)
        self.apply_theme(new_settings.theme)
        self._refresh_status_and_tooltip()
        if self.reading_window.isVisible():
            self._render_verse_in_window(self._displayed_verse_id)
            self.reading_window.show_inline_feedback("تم حفظ الإعدادات.")

    def open_sources_dialog(self) -> None:
        dlg = AboutSourcesDialog(self.repo.get_meta(), self.total_verses, parent=self.reading_window)
        dlg.exec()

    def quit_app(self) -> None:
        self.tick_timer.stop()
        self.tray.stop()
        self.store.save(self.state)
        self.app.quit()
