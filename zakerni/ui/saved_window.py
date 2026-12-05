"""Saved Passages (المقاطع المحفوظة) dialog."""

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QDialog,
    QHBoxLayout,
    QLabel,
    QListWidget,
    QListWidgetItem,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from zakerni.arabic import format_ayah_ref, format_juz_label, to_arabic_indic
from zakerni.db import PassageDetail


class SavedPassagesDialog(QDialog):
    """Display, open, and remove bookmarked passages."""

    passage_opened = Signal(int)
    bookmark_removed = Signal(int)

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setWindowTitle("المقاطع المحفوظة — ذكرني")
        self.setLayoutDirection(Qt.LayoutDirection.RightToLeft)
        self.setMinimumSize(460, 400)
        self.resize(520, 440)

        root = QVBoxLayout(self)
        root.setSpacing(12)
        root.setContentsMargins(20, 18, 20, 18)

        title = QLabel("المقاطع المحفوظة")
        title.setObjectName("SectionHeading")
        root.addWidget(title)

        self.empty_label = QLabel(
            "لا توجد مقاطع محفوظة بعد.\n"
            "يمكنك حفظ أي مقطع من شاشة القراءة للرجوع إليه لاحقاً."
        )
        self.empty_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.empty_label.setWordWrap(True)
        self.empty_label.setObjectName("MutedLabel")
        root.addWidget(self.empty_label, 1)

        self.list_widget = QListWidget()
        self.list_widget.setAccessibleName("قائمة المقاطع المحفوظة")
        self.list_widget.itemDoubleClicked.connect(self._on_open_selected)
        self.list_widget.currentRowChanged.connect(self._update_buttons)
        root.addWidget(self.list_widget, 1)

        btns = QHBoxLayout()
        btns.setSpacing(10)

        self.open_btn = QPushButton("فتح المقطع")
        self.open_btn.setObjectName("PrimaryButton")
        self.open_btn.setDefault(True)
        self.open_btn.clicked.connect(self._on_open_selected)

        self.remove_btn = QPushButton("إزالة من المحفوظات")
        self.remove_btn.clicked.connect(self._on_remove_selected)

        self.close_btn = QPushButton("إغلاق")
        self.close_btn.setObjectName("QuietButton")
        self.close_btn.clicked.connect(self.reject)

        btns.addWidget(self.open_btn)
        btns.addWidget(self.remove_btn)
        btns.addStretch()
        btns.addWidget(self.close_btn)
        root.addLayout(btns)

    def set_passages(self, passages: list[PassageDetail], total_passages: int) -> None:
        self.list_widget.clear()
        has_items = len(passages) > 0
        self.list_widget.setVisible(has_items)
        self.empty_label.setVisible(not has_items)

        for p in passages:
            ref = format_ayah_ref(p.surah_name_ar, p.start_ayah, p.end_ayah)
            juz = format_juz_label(p.juz_start, p.juz_end)
            snippet = p.verses[0].text_uthmani[:65] if p.verses else ""
            if len(p.verses[0].text_uthmani) > 65:
                snippet += "…"
            item_text = (
                f"{ref}  ({juz} • المقطع {to_arabic_indic(p.id)} من {to_arabic_indic(total_passages)})\n"
                f"{snippet}"
            )
            item = QListWidgetItem(item_text)
            item.setData(Qt.ItemDataRole.UserRole, p.id)
            self.list_widget.addItem(item)

        if has_items:
            self.list_widget.setCurrentRow(0)
        self._update_buttons()

    def _update_buttons(self) -> None:
        has_sel = self.list_widget.currentItem() is not None
        self.open_btn.setEnabled(has_sel)
        self.remove_btn.setEnabled(has_sel)

    def _on_open_selected(self) -> None:
        item = self.list_widget.currentItem()
        if item is not None:
            pid = int(item.data(Qt.ItemDataRole.UserRole))
            self.passage_opened.emit(pid)
            self.accept()

    def _on_remove_selected(self) -> None:
        row = self.list_widget.currentRow()
        item = self.list_widget.currentItem()
        if item is None:
            return
        pid = int(item.data(Qt.ItemDataRole.UserRole))
        self.list_widget.takeItem(row)
        self.bookmark_removed.emit(pid)
        if self.list_widget.count() == 0:
            self.list_widget.setVisible(False)
            self.empty_label.setVisible(True)
        self._update_buttons()

    def keyPressEvent(self, event) -> None:
        if event.key() == Qt.Key.Key_Delete and self.list_widget.hasFocus():
            self._on_remove_selected()
            event.accept()
            return
        super().keyPressEvent(event)
