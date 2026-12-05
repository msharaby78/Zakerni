"""Main Reading Window for ذكرني (Dhikrni)."""

from PySide6.QtCore import Qt, QTimer, Signal
from PySide6.QtGui import QAction, QFont, QKeySequence, QShortcut, QTextBlockFormat, QTextCursor
from PySide6.QtWidgets import (
    QComboBox,
    QFrame,
    QHBoxLayout,
    QLabel,
    QMainWindow,
    QMenu,
    QPushButton,
    QSplitter,
    QTextEdit,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from zakerni.arabic import (
    format_ayah_ref,
    format_juz_label,
    format_verse_for_display,
    to_arabic_indic,
)
from zakerni.db import PassageDetail
from zakerni.state import MAX_FONT_SIZE, MIN_FONT_SIZE, POSTPONE_OPTIONS


class ReadingWindow(QMainWindow):
    """Calm, manuscript-inspired reading surface with clear read / postpone / dismiss choices."""

    mark_read_clicked = Signal()
    postpone_clicked = Signal(int)
    dismiss_clicked = Signal()
    browse_prev_clicked = Signal()
    browse_next_clicked = Signal()
    return_to_saved_clicked = Signal()
    bookmark_toggled = Signal(int)
    font_size_changed = Signal(int)
    open_saved_clicked = Signal()
    open_jump_clicked = Signal()
    start_from_here_clicked = Signal(int)
    pause_toggle_clicked = Signal()
    open_settings_clicked = Signal()
    open_sources_clicked = Signal()

    def __init__(self, quran_font_family: str, total_passages: int, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._quran_font_family = quran_font_family
        self._total_passages = total_passages
        self._current_passage: PassageDetail | None = None
        self._saved_passage_id: int = 1
        self._font_size_pt: int = 22
        self._is_bookmarked: bool = False
        self._is_paused: bool = False

        self.setWindowTitle("ذكرني — القراءة اليومية")
        self.setLayoutDirection(Qt.LayoutDirection.RightToLeft)
        self.setMinimumSize(520, 360)
        self.resize(720, 560)

        self._feedback_timer = QTimer(self)
        self._feedback_timer.setSingleShot(True)
        self._feedback_timer.timeout.connect(self._hide_feedback)

        self._build_ui()
        self._setup_shortcuts()

    def _build_ui(self) -> None:
        central = QWidget()
        self.setCentralWidget(central)
        root = QVBoxLayout(central)
        root.setContentsMargins(20, 16, 20, 16)
        root.setSpacing(12)

        # 1. Header bar
        header = QHBoxLayout()
        header.setSpacing(8)

        title_col = QVBoxLayout()
        title_col.setSpacing(4)
        self.surah_label = QLabel()
        self.surah_label.setObjectName("SurahTitle")
        self.surah_label.setWordWrap(True)
        title_col.addWidget(self.surah_label)

        badges = QHBoxLayout()
        badges.setSpacing(8)
        self.juz_badge = QLabel()
        self.juz_badge.setObjectName("MetaBadge")
        self.progress_badge = QLabel()
        self.progress_badge.setObjectName("MetaBadge")
        self.status_badge = QLabel()
        self.status_badge.setObjectName("MetaBadge")
        self.status_badge.setVisible(False)
        badges.addWidget(self.juz_badge)
        badges.addWidget(self.progress_badge)
        badges.addWidget(self.status_badge)
        badges.addStretch()
        title_col.addLayout(badges)

        header.addLayout(title_col, 1)

        # Surface controls: text size (-/+), bookmark toggle, overflow menu (⋮)
        controls = QHBoxLayout()
        controls.setSpacing(6)

        self.font_dec_btn = QPushButton("أ−")
        self.font_dec_btn.setToolTip("تصغير النص (Ctrl+-)")
        self.font_dec_btn.setAccessibleName("تصغير نص القرآن")
        self.font_dec_btn.setMinimumWidth(36)
        self.font_dec_btn.clicked.connect(lambda: self._adjust_font(-2))

        self.font_inc_btn = QPushButton("أ+")
        self.font_inc_btn.setToolTip("تكبير النص (Ctrl++)")
        self.font_inc_btn.setAccessibleName("تكبير نص القرآن")
        self.font_inc_btn.setMinimumWidth(36)
        self.font_inc_btn.clicked.connect(lambda: self._adjust_font(+2))

        self.bookmark_btn = QPushButton("حفظ")
        self.bookmark_btn.setToolTip("حفظ المقطع في المقاطع المحفوظة")
        self.bookmark_btn.clicked.connect(self._on_bookmark_clicked)

        self.overflow_btn = QToolButton()
        self.overflow_btn.setText("⋮")
        self.overflow_btn.setAccessibleName("قائمة الخيارات الإضافية")
        self.overflow_btn.setToolTip("المزيد من الخيارات")
        self.overflow_btn.setMinimumSize(36, 36)
        self.overflow_btn.setPopupMode(QToolButton.ToolButtonPopupMode.InstantPopup)

        self.overflow_menu = QMenu(self)
        self.overflow_menu.setObjectName("OverflowMenu")
        self.overflow_menu.setLayoutDirection(Qt.LayoutDirection.RightToLeft)
        self.act_saved = QAction("المقاطع المحفوظة", self)
        self.act_jump = QAction("الانتقال إلى سورة وآية...", self)
        self.act_start_here = QAction("البدء من هذا الموضع...", self)
        self.act_pause = QAction("إيقاف مؤقت لبقية اليوم", self)
        self.act_settings = QAction("الإعدادات", self)
        self.act_sources = QAction("عن المصادر", self)

        self.act_saved.triggered.connect(self.open_saved_clicked.emit)
        self.act_jump.triggered.connect(self.open_jump_clicked.emit)
        self.act_start_here.triggered.connect(self._on_start_here)
        self.act_pause.triggered.connect(self.pause_toggle_clicked.emit)
        self.act_settings.triggered.connect(self.open_settings_clicked.emit)
        self.act_sources.triggered.connect(self.open_sources_clicked.emit)

        for act in (
            self.act_saved,
            self.act_jump,
            self.act_start_here,
            self.act_pause,
            self.act_settings,
            self.act_sources,
        ):
            self.overflow_menu.addAction(act)
        self.overflow_btn.setMenu(self.overflow_menu)

        controls.addWidget(self.font_dec_btn)
        controls.addWidget(self.font_inc_btn)
        controls.addWidget(self.bookmark_btn)
        controls.addWidget(self.overflow_btn)
        header.addLayout(controls)
        root.addLayout(header)

        # 2. Inline status / browse / feedback banner
        self.browse_banner = QFrame()
        self.browse_banner.setObjectName("Banner")
        browse_layout = QHBoxLayout(self.browse_banner)
        browse_layout.setContentsMargins(12, 8, 12, 8)
        self.browse_label = QLabel()
        self.browse_label.setWordWrap(True)
        self.browse_label.setStyleSheet("background: transparent; font-weight: 600;")
        self.return_btn = QPushButton("العودة لموضع القراءة")
        self.return_btn.clicked.connect(self.return_to_saved_clicked.emit)
        browse_layout.addWidget(self.browse_label, 1)
        browse_layout.addWidget(self.return_btn)
        self.browse_banner.setVisible(False)
        root.addWidget(self.browse_banner)

        self.feedback_banner = QFrame()
        self.feedback_banner.setObjectName("Banner")
        fb_layout = QHBoxLayout(self.feedback_banner)
        fb_layout.setContentsMargins(12, 6, 12, 6)
        self.feedback_label = QLabel()
        self.feedback_label.setStyleSheet("background: transparent; font-weight: 600;")
        self.feedback_label.setWordWrap(True)
        fb_layout.addWidget(self.feedback_label)
        self.feedback_banner.setVisible(False)
        root.addWidget(self.feedback_banner)

        # 3. Main reading splitter: Quran card + Tafsir card
        splitter = QSplitter(Qt.Orientation.Vertical)
        splitter.setChildrenCollapsible(False)

        # Quran card
        quran_card = QFrame()
        quran_card.setObjectName("Card")
        qc_layout = QVBoxLayout(quran_card)
        qc_layout.setContentsMargins(16, 14, 16, 12)
        qc_layout.setSpacing(8)

        self.quran_view = QTextEdit()
        self.quran_view.setObjectName("QuranView")
        self.quran_view.setReadOnly(True)
        self.quran_view.setMinimumHeight(90)
        self.quran_view.setLayoutDirection(Qt.LayoutDirection.RightToLeft)
        self.quran_view.setAccessibleName("نص المقطع القرآني")
        qc_layout.addWidget(self.quran_view, 1)

        browse_row = QHBoxLayout()
        browse_row.setSpacing(8)
        # In RTL layout: first widget sits on the RIGHT (previous in reading order)
        self.prev_btn = QPushButton("→ المقطع السابق")
        self.prev_btn.setObjectName("QuietButton")
        self.prev_btn.setToolTip("تصفح المقطع السابق (Alt+Right)")
        self.prev_btn.clicked.connect(self.browse_prev_clicked.emit)

        self.next_btn = QPushButton("المقطع التالي ←")
        self.next_btn.setObjectName("QuietButton")
        self.next_btn.setToolTip("تصفح المقطع التالي (Alt+Left)")
        self.next_btn.clicked.connect(self.browse_next_clicked.emit)

        browse_row.addWidget(self.prev_btn)
        browse_row.addStretch()
        browse_row.addWidget(self.next_btn)
        qc_layout.addLayout(browse_row)

        # Tafsir card
        tafsir_card = QFrame()
        tafsir_card.setObjectName("TafsirCard")
        tc_layout = QVBoxLayout(tafsir_card)
        tc_layout.setContentsMargins(16, 12, 16, 10)
        tc_layout.setSpacing(6)

        tafsir_head = QHBoxLayout()
        self.tafsir_heading = QLabel("التفسير الميسر")
        self.tafsir_heading.setObjectName("SectionHeading")
        self.tafsir_more_cue = QLabel("مرّر لأسفل لقراءة باقي التفسير ↓")
        self.tafsir_more_cue.setObjectName("MutedLabel")
        self.tafsir_more_cue.setVisible(False)
        tafsir_head.addWidget(self.tafsir_heading)
        tafsir_head.addStretch()
        tafsir_head.addWidget(self.tafsir_more_cue)
        tc_layout.addLayout(tafsir_head)

        self.tafsir_view = QTextEdit()
        self.tafsir_view.setObjectName("TafsirView")
        self.tafsir_view.setReadOnly(True)
        self.tafsir_view.setMinimumHeight(65)
        self.tafsir_view.setLayoutDirection(Qt.LayoutDirection.RightToLeft)
        self.tafsir_view.setAccessibleName("التفسير الميسر")
        self.tafsir_view.verticalScrollBar().valueChanged.connect(self._update_tafsir_cue)
        self.tafsir_view.verticalScrollBar().rangeChanged.connect(lambda _a, _b: self._update_tafsir_cue())
        tc_layout.addWidget(self.tafsir_view, 1)

        splitter.addWidget(quran_card)
        splitter.addWidget(tafsir_card)
        splitter.setStretchFactor(0, 3)
        splitter.setStretchFactor(1, 2)
        root.addWidget(splitter, 1)

        # 4. Single clear decision bar
        decision_bar = QHBoxLayout()
        decision_bar.setSpacing(10)

        self.read_btn = QPushButton("قرأت هذا المقطع")
        self.read_btn.setObjectName("PrimaryButton")
        self.read_btn.setDefault(True)
        self.read_btn.clicked.connect(self.mark_read_clicked.emit)

        self.postpone_combo = QComboBox()
        self.postpone_combo.setAccessibleName("مدة التأجيل بالدقائق")
        for mins in POSTPONE_OPTIONS:
            self.postpone_combo.addItem(f"{to_arabic_indic(mins)} دقيقة", mins)
        self.postpone_combo.setCurrentIndex(POSTPONE_OPTIONS.index(15))

        self.postpone_btn = QPushButton("تأجيل")
        self.postpone_btn.clicked.connect(self._on_postpone_clicked)

        self.dismiss_btn = QPushButton("تجاهل")
        self.dismiss_btn.setObjectName("QuietButton")
        self.dismiss_btn.clicked.connect(self.dismiss_clicked.emit)

        decision_bar.addWidget(self.read_btn)
        decision_bar.addWidget(self.postpone_btn)
        decision_bar.addWidget(self.postpone_combo)
        decision_bar.addStretch()
        decision_bar.addWidget(self.dismiss_btn)
        root.addLayout(decision_bar)

        # Explicit keyboard tab order
        self.setTabOrder(self.read_btn, self.postpone_btn)
        self.setTabOrder(self.postpone_btn, self.postpone_combo)
        self.setTabOrder(self.postpone_combo, self.dismiss_btn)
        self.setTabOrder(self.dismiss_btn, self.prev_btn)
        self.setTabOrder(self.prev_btn, self.next_btn)
        self.setTabOrder(self.next_btn, self.font_dec_btn)
        self.setTabOrder(self.font_dec_btn, self.font_inc_btn)
        self.setTabOrder(self.font_inc_btn, self.bookmark_btn)
        self.setTabOrder(self.bookmark_btn, self.overflow_btn)

    def _setup_shortcuts(self) -> None:
        QShortcut(QKeySequence("Ctrl++"), self, activated=lambda: self._adjust_font(+2))
        QShortcut(QKeySequence("Ctrl+="), self, activated=lambda: self._adjust_font(+2))
        QShortcut(QKeySequence("Ctrl+-"), self, activated=lambda: self._adjust_font(-2))
        QShortcut(QKeySequence("Ctrl+0"), self, activated=lambda: self._set_font(22))
        QShortcut(QKeySequence(Qt.Key.Key_Escape), self, activated=self.dismiss_clicked.emit)
        QShortcut(QKeySequence("Ctrl+Return"), self, activated=self.mark_read_clicked.emit)
        QShortcut(QKeySequence("Alt+Right"), self, activated=self.browse_prev_clicked.emit)
        QShortcut(QKeySequence("Alt+Left"), self, activated=self.browse_next_clicked.emit)

    def keyPressEvent(self, event) -> None:
        if event.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
            fw = self.focusWidget()
            if fw is None or fw in (self.read_btn, self.quran_view, self.tafsir_view):
                self.mark_read_clicked.emit()
                event.accept()
                return
        super().keyPressEvent(event)

    def set_passage(
        self,
        passage: PassageDetail,
        saved_passage_id: int,
        is_bookmarked: bool,
        font_size_pt: int,
        postpone_minutes: int,
        status_text: str | None = None,
        is_paused: bool = False,
    ) -> None:
        self._current_passage = passage
        self._saved_passage_id = saved_passage_id
        self._is_bookmarked = is_bookmarked
        self._font_size_pt = font_size_pt
        self._is_paused = is_paused

        self.surah_label.setText(
            format_ayah_ref(passage.surah_name_ar, passage.start_ayah, passage.end_ayah)
        )
        self.juz_badge.setText(format_juz_label(passage.juz_start, passage.juz_end))
        self.progress_badge.setText(
            f"المقطع {to_arabic_indic(passage.id)} من {to_arabic_indic(self._total_passages)}"
        )

        if status_text:
            self.status_badge.setText(status_text)
            self.status_badge.setVisible(True)
        else:
            self.status_badge.setVisible(False)

        self.act_pause.setText("استئناف التذكير اليوم" if is_paused else "إيقاف مؤقت لبقية اليوم")
        self._update_bookmark_button()

        # Postpone combo sync
        idx = self.postpone_combo.findData(postpone_minutes)
        if idx >= 0:
            self.postpone_combo.setCurrentIndex(idx)

        # Browse banner if viewing away from saved position
        is_browsing = passage.id != saved_passage_id
        self.browse_banner.setVisible(is_browsing)
        if is_browsing:
            self.browse_label.setText(
                f"أنت تتصفح المقطع {to_arabic_indic(passage.id)} — موضع قراءتك المحفوظ هو المقطع {to_arabic_indic(saved_passage_id)}."
            )

        self.prev_btn.setEnabled(passage.id > 1)
        self.next_btn.setEnabled(passage.id < self._total_passages)

        self._render_quran_and_tafsir()

    def _render_quran_and_tafsir(self) -> None:
        if self._current_passage is None:
            return
        p = self._current_passage

        # Quran text with bundled Amiri Quran font and layout-only guards
        q_font = QFont(self._quran_font_family, self._font_size_pt)
        q_font.setLetterSpacing(QFont.SpacingType.AbsoluteSpacing, 0.0)
        self.quran_view.setFont(q_font)

        verse_strings = [
            format_verse_for_display(v.text_uthmani, v.ayah_number)
            for v in p.verses
        ]
        full_quran = " ".join(verse_strings)

        self.quran_view.clear()
        cursor = self.quran_view.textCursor()
        blk_fmt = QTextBlockFormat()
        blk_fmt.setLayoutDirection(Qt.LayoutDirection.RightToLeft)
        blk_fmt.setAlignment(Qt.AlignmentFlag.AlignRight)
        blk_fmt.setLineHeight(175.0, QTextBlockFormat.LineHeightTypes.ProportionalHeight.value)
        cursor.setBlockFormat(blk_fmt)
        cursor.insertText(full_quran)
        self.quran_view.moveCursor(QTextCursor.MoveOperation.Start)

        # Tafsir text using Windows system font (slightly scaled relative to Quran size, min 11pt)
        t_pt = max(11, min(18, int(round(self._font_size_pt * 0.56))))
        t_font = QFont(self.font())
        t_font.setPointSize(t_pt)
        t_font.setLetterSpacing(QFont.SpacingType.AbsoluteSpacing, 0.0)
        self.tafsir_view.setFont(t_font)

        self.tafsir_view.clear()
        t_cursor = self.tafsir_view.textCursor()
        t_fmt = QTextBlockFormat()
        t_fmt.setLayoutDirection(Qt.LayoutDirection.RightToLeft)
        t_fmt.setAlignment(Qt.AlignmentFlag.AlignRight)
        t_fmt.setLineHeight(175.0, QTextBlockFormat.LineHeightTypes.ProportionalHeight.value)
        t_fmt.setBottomMargin(8)

        for idx, tb in enumerate(p.tafsir_blocks):
            if idx > 0:
                t_cursor.insertBlock(t_fmt)
            else:
                t_cursor.setBlockFormat(t_fmt)
            if tb.start_ayah == tb.end_ayah:
                cite = f"الآية {to_arabic_indic(tb.start_ayah)} ({p.surah_name_ar}): "
            else:
                cite = f"الآيات {to_arabic_indic(tb.start_ayah)}–{to_arabic_indic(tb.end_ayah)} ({p.surah_name_ar}): "
            t_cursor.insertText(f"{cite}{tb.text_muyassar}")

        self.tafsir_view.moveCursor(QTextCursor.MoveOperation.Start)
        QTimer.singleShot(0, self._update_tafsir_cue)

        self.font_dec_btn.setEnabled(self._font_size_pt > MIN_FONT_SIZE)
        self.font_inc_btn.setEnabled(self._font_size_pt < MAX_FONT_SIZE)

    def _update_tafsir_cue(self) -> None:
        sb = self.tafsir_view.verticalScrollBar()
        more = sb.maximum() > 4 and sb.value() < sb.maximum() - 4
        self.tafsir_more_cue.setVisible(more)

    def _update_bookmark_button(self) -> None:
        if self._is_bookmarked:
            self.bookmark_btn.setText("محفوظ")
            self.bookmark_btn.setObjectName("ActiveBookmark")
        else:
            self.bookmark_btn.setText("حفظ")
            self.bookmark_btn.setObjectName("")
        self.bookmark_btn.style().unpolish(self.bookmark_btn)
        self.bookmark_btn.style().polish(self.bookmark_btn)

    def _adjust_font(self, delta: int) -> None:
        self._set_font(self._font_size_pt + delta)

    def _set_font(self, new_pt: int) -> None:
        clamped = max(MIN_FONT_SIZE, min(MAX_FONT_SIZE, new_pt))
        if clamped != self._font_size_pt:
            self._font_size_pt = clamped
            self._render_quran_and_tafsir()
            self.font_size_changed.emit(clamped)

    def _on_bookmark_clicked(self) -> None:
        if self._current_passage:
            self.bookmark_toggled.emit(self._current_passage.id)

    def _on_postpone_clicked(self) -> None:
        mins = int(self.postpone_combo.currentData())
        self.postpone_clicked.emit(mins)

    def _on_start_here(self) -> None:
        if self._current_passage:
            self.start_from_here_clicked.emit(self._current_passage.id)

    def show_inline_feedback(self, message: str, duration_ms: int = 3500) -> None:
        self.feedback_label.setText(message)
        self.feedback_banner.setVisible(True)
        self._feedback_timer.start(duration_ms)

    def _hide_feedback(self) -> None:
        self.feedback_banner.setVisible(False)
