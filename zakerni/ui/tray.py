"""Standard Windows system tray icon and ordered plain-Arabic menu."""

from PySide6.QtCore import QObject, Qt, Signal
from PySide6.QtGui import QAction, QIcon
from PySide6.QtWidgets import QMenu, QSystemTrayIcon


class TrayManager(QObject):
    """Manage standard Windows tray icon, ordered context menu, and accurate tooltip."""

    show_passage_requested = Signal()
    pause_toggle_requested = Signal()
    saved_requested = Signal()
    settings_requested = Signal()
    quit_requested = Signal()

    def __init__(self, icon: QIcon, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self._icon = icon
        self.tray_icon: QSystemTrayIcon | None = None
        self.menu = QMenu()
        self.menu.setLayoutDirection(Qt.LayoutDirection.RightToLeft)

        # Exact order from requirements:
        # 1. show a passage now
        # 2. pause/resume for today
        # 3. saved passages
        # 4. settings
        # 5. quit
        self.act_show = QAction("عرض مقطع الآن", self.menu)
        self.act_pause = QAction("إيقاف مؤقت لبقية اليوم", self.menu)
        self.act_saved = QAction("المقاطع المحفوظة", self.menu)
        self.act_settings = QAction("الإعدادات", self.menu)
        self.act_quit = QAction("إنهاء", self.menu)

        self.act_show.triggered.connect(self.show_passage_requested.emit)
        self.act_pause.triggered.connect(self.pause_toggle_requested.emit)
        self.act_saved.triggered.connect(self.saved_requested.emit)
        self.act_settings.triggered.connect(self.settings_requested.emit)
        self.act_quit.triggered.connect(self.quit_requested.emit)

        self.menu.addAction(self.act_show)
        self.menu.addAction(self.act_pause)
        self.menu.addSeparator()
        self.menu.addAction(self.act_saved)
        self.menu.addAction(self.act_settings)
        self.menu.addSeparator()
        self.menu.addAction(self.act_quit)

    def try_start(self, force_unavailable: bool = False) -> bool:
        """Initialize the tray icon; return False if unavailable so fallback window opens."""
        if force_unavailable or not QSystemTrayIcon.isSystemTrayAvailable():
            return False
        self.tray_icon = QSystemTrayIcon(self._icon, self)
        self.tray_icon.setContextMenu(self.menu)
        self.tray_icon.activated.connect(self._on_activated)
        self.tray_icon.show()
        return self.tray_icon.isVisible()

    def _on_activated(self, reason: QSystemTrayIcon.ActivationReason) -> None:
        if reason in (
            QSystemTrayIcon.ActivationReason.Trigger,
            QSystemTrayIcon.ActivationReason.DoubleClick,
        ):
            self.show_passage_requested.emit()

    def update_state(self, tooltip: str, is_paused: bool) -> None:
        self.act_pause.setText("استئناف التذكير اليوم" if is_paused else "إيقاف مؤقت لبقية اليوم")
        if self.tray_icon is not None:
            self.tray_icon.setToolTip(tooltip)

    def stop(self) -> None:
        if self.tray_icon is not None:
            self.tray_icon.hide()
            self.tray_icon = None
