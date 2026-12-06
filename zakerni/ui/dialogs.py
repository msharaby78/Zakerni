"""Secondary unified dialogs: Jump to Surah/Verse, Confirm Start-From-Here, Sources."""

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QComboBox,
    QDialog,
    QFormLayout,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from zakerni.arabic import format_count_ar, to_arabic_indic
from zakerni.db import Surah


class JumpToVerseDialog(QDialog):
    """Allow jumping to any surah/ayah without changing the saved verse."""

    def __init__(self, surahs: list[Surah], current_surah: int = 1, current_ayah: int = 1, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._surahs = surahs
        self.setWindowTitle("الانتقال إلى سورة وآية")
        self.setLayoutDirection(Qt.LayoutDirection.RightToLeft)
        self.setMinimumWidth(480)

        root = QVBoxLayout(self)
        root.setSpacing(14)
        root.setContentsMargins(20, 20, 20, 20)

        intro = QLabel("اختر السورة ورقم الآية لتصفح آية دون تغيير موضع القراءة المحفوظ.")
        intro.setWordWrap(True)
        intro.setObjectName("MutedLabel")
        intro.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        root.addWidget(intro)

        self.selection_label = QLabel()
        self.selection_label.setObjectName("MetaBadge")
        self.selection_label.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        root.addWidget(self.selection_label)

        form = QFormLayout()
        form.setSpacing(10)
        form.setLabelAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        form.setFormAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignTop)
        form.setFieldGrowthPolicy(QFormLayout.FieldGrowthPolicy.AllNonFixedFieldsGrow)

        self.surah_combo = QComboBox()
        self._prepare_combo(self.surah_combo)
        self.surah_combo.setMinimumWidth(300)
        for s in surahs:
            self.surah_combo.addItem(
                f"{to_arabic_indic(s.id)}. سورة {s.name_ar} ({to_arabic_indic(s.verses_count)} آية)",
                s.id,
            )
        idx = max(0, min(len(surahs) - 1, current_surah - 1)) if surahs else -1
        if idx >= 0:
            self.surah_combo.setCurrentIndex(idx)

        self.ayah_combo = QComboBox()
        self._prepare_combo(self.ayah_combo)
        self.ayah_combo.setMinimumWidth(120)
        if idx >= 0:
            self._populate_ayahs(surahs[idx].verses_count, current_ayah)

        self.surah_combo.currentIndexChanged.connect(self._on_surah_changed)
        self.ayah_combo.currentIndexChanged.connect(self._update_selection_label)

        form.addRow("السورة:", self.surah_combo)
        form.addRow("رقم الآية:", self.ayah_combo)
        root.addLayout(form)

        btns = QHBoxLayout()
        btns.setDirection(QHBoxLayout.Direction.RightToLeft)
        btns.setSpacing(10)
        self.go_btn = QPushButton("انتقال إلى الآية")
        self.go_btn.setObjectName("PrimaryButton")
        self.go_btn.setDefault(True)
        self.cancel_btn = QPushButton("إلغاء")
        self.cancel_btn.setObjectName("QuietButton")

        self.go_btn.clicked.connect(self.accept)
        self.cancel_btn.clicked.connect(self.reject)
        btns.addWidget(self.go_btn)
        btns.addWidget(self.cancel_btn)
        btns.addStretch()
        root.addLayout(btns)
        for label in self.findChildren(QLabel):
            label.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        self._update_selection_label()

    @staticmethod
    def _prepare_combo(combo: QComboBox) -> None:
        combo.setObjectName("ModernCombo")
        combo.setLayoutDirection(Qt.LayoutDirection.RightToLeft)
        combo.setEditable(False)
        combo.setMinimumContentsLength(5)
        combo.setMaxVisibleItems(12)
        combo.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
        combo.view().setLayoutDirection(Qt.LayoutDirection.RightToLeft)
        combo.view().setTextElideMode(Qt.TextElideMode.ElideNone)

    def _populate_ayahs(self, count: int, selected_ayah: int = 1) -> None:
        self.ayah_combo.clear()
        for ayah in range(1, count + 1):
            self.ayah_combo.addItem(to_arabic_indic(ayah), ayah)
        idx = max(0, min(count - 1, selected_ayah - 1))
        if count:
            self.ayah_combo.setCurrentIndex(idx)

    def _on_surah_changed(self, index: int) -> None:
        if 0 <= index < len(self._surahs):
            self._populate_ayahs(self._surahs[index].verses_count, 1)
            self._update_selection_label()

    def _update_selection_label(self, *_args) -> None:
        surah_index = self.surah_combo.currentIndex()
        ayah = self.ayah_combo.currentData()
        if 0 <= surah_index < len(self._surahs) and ayah is not None:
            surah = self._surahs[surah_index]
            self.selection_label.setText(
                f"الموضع المحدد: سورة {surah.name_ar} — الآية {to_arabic_indic(int(ayah))}"
            )
        else:
            self.selection_label.clear()

    def selected_surah_ayah(self) -> tuple[int, int]:
        surah_id = int(self.surah_combo.currentData())
        ayah = int(self.ayah_combo.currentData())
        return surah_id, ayah


class ConfirmStartHereDialog(QDialog):
    """Explicit confirmation before changing the saved reading position."""

    def __init__(self, target_label: str, saved_label: str, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setWindowTitle("تأكيد تغيير موضع القراءة")
        self.setLayoutDirection(Qt.LayoutDirection.RightToLeft)
        self.setMinimumWidth(400)

        root = QVBoxLayout(self)
        root.setSpacing(14)
        root.setContentsMargins(20, 20, 20, 20)

        msg = QLabel(
            f"هل تريد جعل «{target_label}» موضع القراءة المحفوظ الجديد؟\n\n"
            f"سيتم استبدال موضعك الحالي ({saved_label}) بهذا الموضع لتتابع التذكيرات منه."
        )
        msg.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        msg.setWordWrap(True)
        root.addWidget(msg)

        btns = QHBoxLayout()
        btns.setDirection(QHBoxLayout.Direction.RightToLeft)
        btns.setSpacing(10)
        self.confirm_btn = QPushButton("نعم، ابدأ من هنا")
        self.confirm_btn.setObjectName("PrimaryButton")
        self.confirm_btn.setDefault(True)
        self.cancel_btn = QPushButton("إلغاء")
        self.cancel_btn.setObjectName("QuietButton")

        self.confirm_btn.clicked.connect(self.accept)
        self.cancel_btn.clicked.connect(self.reject)
        btns.addWidget(self.confirm_btn)
        btns.addWidget(self.cancel_btn)
        btns.addStretch()
        root.addLayout(btns)


class AboutSourcesDialog(QDialog):
    """Credit text, tafsir, and font sources offline."""

    def __init__(self, meta: dict[str, str], total_verses: int, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setWindowTitle("عن المصادر — ذكرني")
        self.setLayoutDirection(Qt.LayoutDirection.RightToLeft)
        self.setMinimumWidth(460)

        root = QVBoxLayout(self)
        root.setSpacing(12)
        root.setContentsMargins(20, 20, 20, 20)

        title = QLabel("ذكرني — رفيق القراءة اليومية للقرآن الكريم")
        title.setObjectName("SectionHeading")
        title.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        root.addWidget(title)

        for label, key in [
            ("النص القرآني:", "quran_text_source"),
            ("التفسير:", "tafsir_source"),
            ("خط المصحف:", "font_credit"),
        ]:
            head = QLabel(label)
            head.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
            head.setStyleSheet("font-weight: 700; background: transparent;")
            body = QLabel(meta.get(key, ""))
            body.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
            body.setWordWrap(True)
            body.setObjectName("MutedLabel")
            root.addWidget(head)
            root.addWidget(body)

        note = QLabel(
            "يعمل التطبيق دون اتصال بالإنترنت بالكامل ولا يرسل أي بيانات خارج جهازك. "
            f"إجمالي الآيات في المصحف: {format_count_ar(total_verses)} آية."
        )
        note.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        note.setWordWrap(True)
        note.setObjectName("MutedLabel")
        root.addWidget(note)

        close_btn = QPushButton("إغلاق")
        close_btn.setObjectName("PrimaryButton")
        close_btn.clicked.connect(self.accept)
        btns = QHBoxLayout()
        btns.setDirection(QHBoxLayout.Direction.RightToLeft)
        btns.addWidget(close_btn)
        btns.addStretch()
        root.addLayout(btns)
