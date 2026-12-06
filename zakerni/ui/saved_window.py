"""Saved Verses (الآيات المحفوظة) dialog."""

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QDialog,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from zakerni.arabic import format_ayah_ref, format_count_ar, format_juz_label, to_arabic_indic
from zakerni.db import VerseDetail


class SavedVersesDialog(QDialog):
    """Display, open, and remove saved individual verses."""

    verse_opened = Signal(int)
    bookmark_removed = Signal(int)

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setWindowTitle("الآيات المحفوظة — ذكرني")
        self.setLayoutDirection(Qt.LayoutDirection.RightToLeft)
        self.setMinimumSize(460, 400)
        self.resize(560, 520)

        root = QVBoxLayout(self)
        root.setSpacing(12)
        root.setContentsMargins(20, 18, 20, 18)

        title = QLabel("الآيات المحفوظة")
        title.setObjectName("SectionHeading")
        title.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        root.addWidget(title)

        self.search_edit = QLineEdit()
        self.search_edit.setObjectName("SavedVerseSearch")
        self.search_edit.setLayoutDirection(Qt.LayoutDirection.RightToLeft)
        self.search_edit.setClearButtonEnabled(True)
        self.search_edit.setPlaceholderText("ابحث باسم السورة أو رقم الآية أو نص الآية…")
        self.search_edit.setAccessibleName("البحث في الآيات المحفوظة")
        self.search_edit.textChanged.connect(self._filter_verses)
        root.addWidget(self.search_edit)

        self.empty_label = QLabel(
            "لا توجد آيات محفوظة بعد.\n"
            "يمكنك حفظ أي آية من شاشة القراءة للرجوع إليها لاحقاً."
        )
        self.empty_label.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        self.empty_label.setWordWrap(True)
        self.empty_label.setObjectName("MutedLabel")
        root.addWidget(self.empty_label, 1)

        self.no_results_label = QLabel("لا توجد آيات محفوظة تطابق هذا البحث.")
        self.no_results_label.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        self.no_results_label.setWordWrap(True)
        self.no_results_label.setObjectName("MutedLabel")
        self.no_results_label.hide()
        root.addWidget(self.no_results_label, 1)

        self.list_widget = QListWidget()
        self.list_widget.setLayoutDirection(Qt.LayoutDirection.RightToLeft)
        self.list_widget.setAccessibleName("قائمة الآيات المحفوظة")
        self.list_widget.setTextElideMode(Qt.TextElideMode.ElideRight)
        self.list_widget.itemDoubleClicked.connect(self._on_open_selected)
        self.list_widget.currentRowChanged.connect(self._update_buttons)
        root.addWidget(self.list_widget, 1)

        btns = QHBoxLayout()
        btns.setDirection(QHBoxLayout.Direction.RightToLeft)
        btns.setSpacing(10)

        self.open_btn = QPushButton("فتح الآية")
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

    def set_verses(self, verses: list[VerseDetail], total_verses: int) -> None:
        self.list_widget.clear()
        self.search_edit.clear()
        has_items = len(verses) > 0
        self.search_edit.setVisible(has_items)
        self.list_widget.setVisible(has_items)
        self.empty_label.setVisible(not has_items)
        self.no_results_label.hide()

        for verse in verses:
            ref = format_ayah_ref(verse.surah_name_ar, verse.ayah_number)
            juz = format_juz_label(verse.juz_number)
            text = verse.text_uthmani
            snippet = text[:65] + ("…" if len(text) > 65 else "")
            item_text = (
                f"{ref}  ({juz} • الآية {to_arabic_indic(verse.id)} "
                f"من {format_count_ar(total_verses)})\n{snippet}"
            )
            item = QListWidgetItem(item_text)
            item.setTextAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
            item.setData(Qt.ItemDataRole.UserRole, verse.id)
            item.setData(
                Qt.ItemDataRole.UserRole + 1,
                f"{ref} {juz} {to_arabic_indic(verse.id)} {text}".casefold(),
            )
            self.list_widget.addItem(item)

        if has_items:
            self.list_widget.setCurrentRow(0)
        self._update_buttons()

    def _filter_verses(self, query: str) -> None:
        query = query.strip().casefold()
        visible_count = 0
        for row in range(self.list_widget.count()):
            item = self.list_widget.item(row)
            visible = not query or query in item.data(Qt.ItemDataRole.UserRole + 1)
            item.setHidden(not visible)
            visible_count += int(visible)
        has_verses = self.list_widget.count() > 0
        self.no_results_label.setVisible(has_verses and visible_count == 0)
        current = self.list_widget.currentItem()
        if visible_count == 0:
            self.list_widget.setCurrentRow(-1)
        elif current is None or current.isHidden():
            for row in range(self.list_widget.count()):
                if not self.list_widget.item(row).isHidden():
                    self.list_widget.setCurrentRow(row)
                    break
        self._update_buttons()

    def _update_buttons(self) -> None:
        item = self.list_widget.currentItem()
        has_sel = item is not None and not item.isHidden()
        self.open_btn.setEnabled(has_sel)
        self.remove_btn.setEnabled(has_sel)

    def _on_open_selected(self) -> None:
        item = self.list_widget.currentItem()
        if item is not None:
            verse_id = int(item.data(Qt.ItemDataRole.UserRole))
            self.verse_opened.emit(verse_id)
            self.accept()

    def _on_remove_selected(self) -> None:
        row = self.list_widget.currentRow()
        item = self.list_widget.currentItem()
        if item is None:
            return
        verse_id = int(item.data(Qt.ItemDataRole.UserRole))
        self.list_widget.takeItem(row)
        self.bookmark_removed.emit(verse_id)
        if self.list_widget.count() == 0:
            self.search_edit.setVisible(False)
            self.list_widget.setVisible(False)
            self.empty_label.setVisible(True)
            self.no_results_label.setVisible(False)
        self._update_buttons()

    def keyPressEvent(self, event) -> None:
        if event.key() == Qt.Key.Key_Delete and self.list_widget.hasFocus():
            self._on_remove_selected()
            event.accept()
            return
        super().keyPressEvent(event)
