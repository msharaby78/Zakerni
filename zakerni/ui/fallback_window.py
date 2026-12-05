"""Fallback reachability window shown only if the Windows system tray icon fails."""

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QFrame,
    QLabel,
    QMainWindow,
    QPushButton,
    QVBoxLayout,
    QWidget,
)


class FallbackWindow(QMainWindow):
    """RTL fallback controls shown when the system tray is unavailable."""

    show_verse_clicked = Signal()
    pause_toggle_clicked = Signal()
    saved_clicked = Signal()
    settings_clicked = Signal()
    quit_clicked = Signal()

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setWindowTitle("ذكرني — لوحة التحكم")
        self.setLayoutDirection(Qt.LayoutDirection.RightToLeft)
        self.setMinimumWidth(380)

        central = QWidget()
        central.setLayoutDirection(Qt.LayoutDirection.RightToLeft)
        self.setCentralWidget(central)
        root = QVBoxLayout(central)
        root.setContentsMargins(20, 20, 20, 20)
        root.setSpacing(12)

        card = QFrame()
        card.setObjectName("Card")
        card.setLayoutDirection(Qt.LayoutDirection.RightToLeft)
        c_layout = QVBoxLayout(card)
        c_layout.setContentsMargins(16, 16, 16, 16)
        c_layout.setSpacing(10)

        title = QLabel("ذكرني — التذكير اليومي بالقرآن الكريم")
        title.setObjectName("SectionHeading")
        title.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        title.setWordWrap(True)
        c_layout.addWidget(title)

        note = QLabel("أيقونة شريط المهام غير متاحة حالياً، لذا تبقى هذه النافذة مفتوحة للوصول السريع.")
        note.setWordWrap(True)
        note.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        note.setObjectName("MutedLabel")
        c_layout.addWidget(note)

        self.status_label = QLabel()
        self.status_label.setWordWrap(True)
        self.status_label.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        c_layout.addWidget(self.status_label)

        self.show_btn = QPushButton("عرض آية الآن")
        self.show_btn.setObjectName("PrimaryButton")
        self.show_btn.clicked.connect(self.show_verse_clicked.emit)

        self.pause_btn = QPushButton("إيقاف مؤقت لبقية اليوم")
        self.pause_btn.clicked.connect(self.pause_toggle_clicked.emit)

        self.saved_btn = QPushButton("الآيات المحفوظة")
        self.saved_btn.clicked.connect(self.saved_clicked.emit)

        self.settings_btn = QPushButton("الإعدادات")
        self.settings_btn.clicked.connect(self.settings_clicked.emit)

        self.quit_btn = QPushButton("إنهاء")
        self.quit_btn.setObjectName("QuietButton")
        self.quit_btn.clicked.connect(self.quit_clicked.emit)

        for btn in (self.show_btn, self.pause_btn, self.saved_btn, self.settings_btn, self.quit_btn):
            c_layout.addWidget(btn)

        root.addWidget(card)

    def update_status(self, status_text: str, is_paused: bool) -> None:
        self.status_label.setText(status_text)
        self.pause_btn.setText("استئناف التذكير اليوم" if is_paused else "إيقاف مؤقت لبقية اليوم")
