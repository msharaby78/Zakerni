"""Secondary unified dialogs: Jump to Surah/Verse, Confirm Start-From-Here, Sources."""

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QComboBox,
    QDialog,
    QFormLayout,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QSpinBox,
    QVBoxLayout,
    QWidget,
)

from zakerni.arabic import to_arabic_indic
from zakerni.db import Surah


class JumpToVerseDialog(QDialog):
    """Allow jumping to any surah (1-114) and verse (1..verses_count)."""

    def __init__(self, surahs: list[Surah], current_surah: int = 1, current_ayah: int = 1, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._surahs = surahs
        self.setWindowTitle("الانتقال إلى سورة وآية")
        self.setLayoutDirection(Qt.LayoutDirection.RightToLeft)
        self.setMinimumWidth(380)

        root = QVBoxLayout(self)
        root.setSpacing(14)
        root.setContentsMargins(20, 20, 20, 20)

        intro = QLabel("اختر السورة ورقم الآية لتصفح المقطع المرتبط بها دون تغيير موضع القراءة المحفوظ.")
        intro.setWordWrap(True)
        intro.setObjectName("MutedLabel")
        root.addWidget(intro)

        form = QFormLayout()
        form.setSpacing(10)

        self.surah_combo = QComboBox()
        for s in surahs:
            self.surah_combo.addItem(
                f"{to_arabic_indic(s.id)}. سورة {s.name_ar} ({to_arabic_indic(s.verses_count)} آية)",
                s.id,
            )
        idx = max(0, min(len(surahs) - 1, current_surah - 1))
        self.surah_combo.setCurrentIndex(idx)

        self.ayah_spin = QSpinBox()
        self.ayah_spin.setMinimum(1)
        self.ayah_spin.setMaximum(surahs[idx].verses_count)
        self.ayah_spin.setValue(max(1, min(surahs[idx].verses_count, current_ayah)))

        self.surah_combo.currentIndexChanged.connect(self._on_surah_changed)

        form.addRow("السورة:", self.surah_combo)
        form.addRow("رقم الآية:", self.ayah_spin)
        root.addLayout(form)

        btns = QHBoxLayout()
        btns.setSpacing(10)
        self.go_btn = QPushButton("انتقال للمقطع")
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

    def _on_surah_changed(self, index: int) -> None:
        if 0 <= index < len(self._surahs):
            max_v = self._surahs[index].verses_count
            self.ayah_spin.setMaximum(max_v)
            if self.ayah_spin.value() > max_v:
                self.ayah_spin.setValue(max_v)

    def selected_surah_ayah(self) -> tuple[int, int]:
        surah_id = int(self.surah_combo.currentData())
        ayah = int(self.ayah_spin.value())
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
        msg.setWordWrap(True)
        root.addWidget(msg)

        btns = QHBoxLayout()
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

    def __init__(self, meta: dict[str, str], parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setWindowTitle("عن المصادر — ذكرني")
        self.setLayoutDirection(Qt.LayoutDirection.RightToLeft)
        self.setMinimumWidth(460)

        root = QVBoxLayout(self)
        root.setSpacing(12)
        root.setContentsMargins(20, 20, 20, 20)

        title = QLabel("ذكرني — رفيق القراءة اليومية للقرآن الكريم")
        title.setObjectName("SectionHeading")
        root.addWidget(title)

        for label, key in [
            ("النص القرآني:", "quran_text_source"),
            ("التفسير:", "tafsir_source"),
            ("خط المصحف:", "font_credit"),
        ]:
            head = QLabel(label)
            head.setStyleSheet("font-weight: 700; background: transparent;")
            body = QLabel(meta.get(key, ""))
            body.setWordWrap(True)
            body.setObjectName("MutedLabel")
            root.addWidget(head)
            root.addWidget(body)

        note = QLabel(
            f"يعمل التطبيق دون اتصال بالإنترنت بالكامل ولا يرسل أي بيانات خارج جهازك. "
            f"إجمالي المقاطع في الختمة: {to_arabic_indic(meta.get('passage_count', '599'))} مقطعاً."
        )
        note.setWordWrap(True)
        note.setObjectName("MutedLabel")
        root.addWidget(note)

        close_btn = QPushButton("إغلاق")
        close_btn.setObjectName("PrimaryButton")
        close_btn.clicked.connect(self.accept)
        btns = QHBoxLayout()
        btns.addWidget(close_btn)
        btns.addStretch()
        root.addLayout(btns)
