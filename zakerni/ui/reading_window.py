"""Main Reading Window for ذكرني (Dhikrni)."""

from PySide6.QtCore import QSize, Qt, QTimer, Signal
from PySide6.QtGui import QAction, QFont, QIcon, QKeySequence, QShortcut, QTextBlockFormat, QTextCursor, QTextLayout, QTextOption
from PySide6.QtWidgets import (
    QBoxLayout,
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
    format_count_ar,
    format_juz_label,
    format_verse_for_display,
    to_arabic_indic,
)
from zakerni.db import VerseDetail
from zakerni.paths import ui_icons_dir
from zakerni.state import DEFAULT_FONT_SIZE, MAX_FONT_SIZE, MIN_FONT_SIZE, POSTPONE_OPTIONS


class ReadingWindow(QMainWindow):
    """Calm, RTL reading surface with one ayah and explicit read/postpone/dismiss choices."""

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

    def __init__(self, quran_font_family: str, total_verses: int, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._quran_font_family = quran_font_family
        self._total_verses = total_verses
        self._current_verse: VerseDetail | None = None
        self._saved_verse_id: int = 1
        self._font_size_pt: int = DEFAULT_FONT_SIZE
        self._is_bookmarked: bool = False
        self._is_paused: bool = False

        self.setWindowTitle("ذكرني — القراءة اليومية")
        self.setLayoutDirection(Qt.LayoutDirection.RightToLeft)
        self.setMinimumSize(340, 300)
        self.resize(720, 500)

        self._feedback_timer = QTimer(self)
        self._feedback_timer.setSingleShot(True)
        self._feedback_timer.timeout.connect(self._hide_feedback)

        self._build_ui()
        self._setup_shortcuts()

    @staticmethod
    def _rtl_row(layout: QBoxLayout) -> None:
        layout.setDirection(QBoxLayout.Direction.RightToLeft)

    def _build_ui(self) -> None:
        central = QWidget()
        central.setLayoutDirection(Qt.LayoutDirection.RightToLeft)
        self.setCentralWidget(central)
        root = QVBoxLayout(central)
        root.setContentsMargins(20, 16, 20, 16)
        root.setSpacing(12)

        # 1. Header bar
        header = QHBoxLayout()
        self._rtl_row(header)
        header.setSpacing(8)

        title_col = QVBoxLayout()
        title_col.setSpacing(6)
        self.app_name_label = QLabel("ذكرني")
        self.app_name_label.setObjectName("AppIdentity")
        self.app_name_label.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        title_col.addWidget(self.app_name_label)
        self.surah_label = QLabel()
        self.surah_label.setObjectName("SurahTitle")
        self.surah_label.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        self.surah_label.setWordWrap(True)
        title_col.addWidget(self.surah_label)

        badges = QHBoxLayout()
        self._rtl_row(badges)
        badges.setSpacing(8)
        self.juz_badge = QLabel()
        self.juz_badge.setObjectName("MetaBadge")
        self.progress_badge = QLabel()
        self.progress_badge.setObjectName("MetaBadge")
        self.status_badge = QLabel()
        self.status_badge.setObjectName("MetaBadge")
        self.status_badge.setVisible(False)
        for label in (self.juz_badge, self.progress_badge, self.status_badge):
            label.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        badges.addWidget(self.juz_badge)
        badges.addWidget(self.progress_badge)
        badges.addWidget(self.status_badge)
        badges.addStretch()
        title_col.addLayout(badges)

        header.addLayout(title_col, 1)

        # Keep the settings gear in the header; place the remaining actions in a
        # dedicated toolbar below so they retain clear spacing at narrow widths.
        controls = QHBoxLayout()
        self._rtl_row(controls)
        controls.setSpacing(8)

        self.font_dec_btn = QPushButton("أ−")
        self.font_dec_btn.setObjectName("IconButton")
        self.font_dec_btn.setToolTip("تصغير النص (Ctrl+-)")
        self.font_dec_btn.setAccessibleName("تصغير نص القرآن")
        self.font_dec_btn.setFixedSize(42, 42)
        self.font_dec_btn.clicked.connect(lambda: self._adjust_font(-2))

        self.font_inc_btn = QPushButton("أ+")
        self.font_inc_btn.setObjectName("IconButton")
        self.font_inc_btn.setToolTip("تكبير النص (Ctrl++)")
        self.font_inc_btn.setAccessibleName("تكبير نص القرآن")
        self.font_inc_btn.setFixedSize(42, 42)
        self.font_inc_btn.clicked.connect(lambda: self._adjust_font(+2))

        self.bookmark_btn = QPushButton("حفظ")
        self.bookmark_btn.setToolTip("حفظ هذه الآية في الآيات المحفوظة")
        self.bookmark_btn.setMinimumWidth(72)
        self.bookmark_btn.clicked.connect(self._on_bookmark_clicked)

        self.gear_btn = QToolButton()
        self.gear_btn.setObjectName("IconButton")
        self.gear_btn.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonIconOnly)
        self.gear_btn.setIconSize(QSize(22, 22))
        self.gear_btn.setToolTip("الإعدادات")
        self.gear_btn.setAccessibleName("فتح الإعدادات")
        self.gear_btn.clicked.connect(self.open_settings_clicked.emit)

        controls.addWidget(self.gear_btn)
        header.addLayout(controls)
        root.addLayout(header)

        # Secondary actions live in a separate “More” menu; the gear is settings-only.
        self.more_menu = QMenu(self)
        self.more_menu.setObjectName("ReadingMoreMenu")
        self.more_menu.setLayoutDirection(Qt.LayoutDirection.RightToLeft)
        self.act_saved = QAction("الآيات المحفوظة", self)
        self.act_jump = QAction("الانتقال إلى سورة وآية...", self)
        self.act_start_here = QAction("البدء من هذه الآية...", self)
        self.act_pause = QAction("إيقاف مؤقت لبقية اليوم", self)
        self.act_sources = QAction("عن المصادر", self)
        self.act_saved.triggered.connect(self.open_saved_clicked.emit)
        self.act_jump.triggered.connect(self.open_jump_clicked.emit)
        self.act_start_here.triggered.connect(self._on_start_here)
        self.act_pause.triggered.connect(self.pause_toggle_clicked.emit)
        self.act_sources.triggered.connect(self.open_sources_clicked.emit)
        for act in (self.act_saved, self.act_jump, self.act_start_here, self.act_pause, self.act_sources):
            self.more_menu.addAction(act)

        self.more_btn = QToolButton()
        self.more_btn.setObjectName("MoreButton")
        self.more_btn.setText("المزيد")
        self.more_btn.setAccessibleName("المزيد من خيارات الآية")
        self.more_btn.setPopupMode(QToolButton.ToolButtonPopupMode.InstantPopup)
        self.more_btn.setMenu(self.more_menu)

        surface_controls = QHBoxLayout()
        self._rtl_row(surface_controls)
        surface_controls.setSpacing(8)
        surface_controls.addWidget(self.font_dec_btn)
        surface_controls.addWidget(self.font_inc_btn)
        surface_controls.addWidget(self.bookmark_btn)
        surface_controls.addWidget(self.more_btn)
        surface_controls.addStretch()
        root.addLayout(surface_controls)

        # 2. Inline status / browse / feedback banner
        self.browse_banner = QFrame()
        self.browse_banner.setObjectName("Banner")
        browse_layout = QHBoxLayout(self.browse_banner)
        self._rtl_row(browse_layout)
        browse_layout.setContentsMargins(12, 8, 12, 8)
        self.browse_label = QLabel()
        self.browse_label.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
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
        self._rtl_row(fb_layout)
        fb_layout.setContentsMargins(12, 6, 12, 6)
        self.feedback_label = QLabel()
        self.feedback_label.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        self.feedback_label.setStyleSheet("background: transparent; font-weight: 600;")
        self.feedback_label.setWordWrap(True)
        fb_layout.addWidget(self.feedback_label)
        self.feedback_banner.setVisible(False)
        root.addWidget(self.feedback_banner)

        # 3. Main reading splitter: exactly one Quran verse + its full tafsir block
        splitter = QSplitter(Qt.Orientation.Vertical)
        self.splitter = splitter
        splitter.setChildrenCollapsible(False)
        splitter.setLayoutDirection(Qt.LayoutDirection.RightToLeft)
        splitter.setStretchFactor(0, 1)
        splitter.setStretchFactor(1, 1)

        quran_card = QFrame()
        quran_card.setObjectName("Card")
        qc_layout = QVBoxLayout(quran_card)
        qc_layout.setContentsMargins(20, 16, 20, 14)
        qc_layout.setSpacing(12)

        self.quran_view = QTextEdit()
        self.quran_view.setObjectName("QuranView")
        self.quran_view.setReadOnly(True)
        self.quran_view.setMinimumHeight(96)
        self.quran_view.setLayoutDirection(Qt.LayoutDirection.RightToLeft)
        self.quran_view.setWordWrapMode(QTextOption.WrapMode.WordWrap)
        self.quran_view.setAlignment(Qt.AlignmentFlag.AlignHCenter)
        self.quran_view.setAccessibleName("نص الآية القرآنية")
        qc_layout.addWidget(self.quran_view, 1)

        browse_row = QHBoxLayout()
        self._rtl_row(browse_row)
        browse_row.setSpacing(8)
        self.prev_btn = QPushButton("→ الآية السابقة")
        self.prev_btn.setObjectName("QuietButton")
        self.prev_btn.setToolTip("تصفح الآية السابقة (Alt+Right)")
        self.prev_btn.clicked.connect(self.browse_prev_clicked.emit)

        self.next_btn = QPushButton("الآية التالية ←")
        self.next_btn.setObjectName("QuietButton")
        self.next_btn.setToolTip("تصفح الآية التالية (Alt+Left)")
        self.next_btn.clicked.connect(self.browse_next_clicked.emit)

        browse_row.addWidget(self.prev_btn)
        browse_row.addStretch()
        browse_row.addWidget(self.next_btn)
        qc_layout.addLayout(browse_row)

        tafsir_card = QFrame()
        tafsir_card.setObjectName("TafsirCard")
        tc_layout = QVBoxLayout(tafsir_card)
        tc_layout.setContentsMargins(20, 14, 20, 14)
        tc_layout.setSpacing(8)

        tafsir_head = QHBoxLayout()
        self._rtl_row(tafsir_head)
        self.tafsir_heading = QLabel("التفسير الميسر")
        self.tafsir_heading.setObjectName("SectionHeading")
        self.tafsir_heading.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        self.tafsir_more_cue = QLabel("مرّر لأسفل لقراءة باقي التفسير ↓")
        self.tafsir_more_cue.setObjectName("MutedLabel")
        self.tafsir_more_cue.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        self.tafsir_more_cue.setVisible(False)
        tafsir_head.addWidget(self.tafsir_heading)
        tafsir_head.addStretch()
        tafsir_head.addWidget(self.tafsir_more_cue)
        tc_layout.addLayout(tafsir_head)

        self.tafsir_view = QTextEdit()
        self.tafsir_view.setObjectName("TafsirView")
        self.tafsir_view.setReadOnly(True)
        self.tafsir_view.setMinimumHeight(72)
        self.tafsir_view.setLayoutDirection(Qt.LayoutDirection.RightToLeft)
        self.tafsir_view.setWordWrapMode(QTextOption.WrapMode.WordWrap)
        self.tafsir_view.setAlignment(Qt.AlignmentFlag.AlignRight)
        self.tafsir_view.setAccessibleName("التفسير الميسر الكامل للآية أو مجموعة الآيات")
        self.tafsir_view.verticalScrollBar().valueChanged.connect(self._update_tafsir_cue)
        self.tafsir_view.verticalScrollBar().rangeChanged.connect(lambda _a, _b: self._update_tafsir_cue())
        tc_layout.addWidget(self.tafsir_view, 1)

        splitter.addWidget(quran_card)
        splitter.addWidget(tafsir_card)
        splitter.setStretchFactor(0, 3)
        splitter.setStretchFactor(1, 2)
        root.addWidget(splitter, 1)

        # 4. One clear decision bar
        decision_bar = QHBoxLayout()
        self._rtl_row(decision_bar)
        decision_bar.setSpacing(10)

        self.read_btn = QPushButton("قرأت هذه الآية")
        self.read_btn.setObjectName("PrimaryButton")
        self.read_btn.setDefault(True)
        self.read_btn.clicked.connect(self.mark_read_clicked.emit)

        self.postpone_combo = QComboBox()
        self._prepare_combo(self.postpone_combo)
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
        self.setTabOrder(self.prev_btn, self.more_btn)
        self.setTabOrder(self.more_btn, self.next_btn)
        self.setTabOrder(self.next_btn, self.font_dec_btn)
        self.setTabOrder(self.font_dec_btn, self.font_inc_btn)
        self.setTabOrder(self.font_inc_btn, self.bookmark_btn)
        self.setTabOrder(self.bookmark_btn, self.more_btn)
        self.setTabOrder(self.more_btn, self.gear_btn)
        self.set_theme("light")

    def set_theme(self, theme_name: str) -> None:
        suffix = "dark" if theme_name == "dark" else "light"
        gear_path = ui_icons_dir() / f"gear-{suffix}.png"
        self.gear_btn.setIcon(QIcon(str(gear_path)))

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        if self._current_verse is not None:
            QTimer.singleShot(0, self._update_quran_alignment)
            QTimer.singleShot(0, self._adjust_splitter_to_content)

    def showEvent(self, event) -> None:
        super().showEvent(event)
        QTimer.singleShot(0, self._update_quran_alignment)
        QTimer.singleShot(0, self._adjust_splitter_to_content)

    def _measure_quran_alignment(self) -> Qt.AlignmentFlag:
        text = self.quran_view.toPlainText()
        if not text:
            return Qt.AlignmentFlag.AlignHCenter
        option = QTextOption()
        option.setTextDirection(Qt.LayoutDirection.RightToLeft)
        option.setWrapMode(QTextOption.WrapMode.WordWrap)
        layout = QTextLayout(text, self.quran_view.font())
        layout.setTextOption(option)
        layout.beginLayout()
        while True:
            line = layout.createLine()
            if not line.isValid():
                break
            line_width = self.quran_view.viewport().width() - 2 * self.quran_view.document().documentMargin()
            line.setLineWidth(max(1, line_width))
        layout.endLayout()
        # With RTL QTextOption direction, Qt::AlignLeading places wrapped lines
        # at the visual right edge (AlignRight becomes the visual left edge here).
        return Qt.AlignmentFlag.AlignLeading if layout.lineCount() > 1 else Qt.AlignmentFlag.AlignHCenter

    def _update_quran_alignment(self) -> None:
        if self._current_verse is None:
            return
        alignment = self._measure_quran_alignment()
        document = self.quran_view.document()
        text_option = document.defaultTextOption()
        if text_option.alignment() != alignment:
            text_option.setAlignment(alignment)
            document.setDefaultTextOption(text_option)
        cursor = self.quran_view.textCursor()
        cursor.movePosition(QTextCursor.MoveOperation.Start)
        block_format = cursor.blockFormat()
        if block_format.alignment() != alignment:
            block_format.setAlignment(alignment)
            cursor.setBlockFormat(block_format)

    def _adjust_splitter_to_content(self) -> None:
        total = self.splitter.height()
        if total < 240:
            return
        quran_doc_height = self.quran_view.document().size().height()
        tafsir_doc_height = self.tafsir_view.document().size().height()
        quran_size = max(150, min(total - 105, int(quran_doc_height + 72)))
        tafsir_size = max(105, min(total - quran_size, int(tafsir_doc_height + 58)))
        if quran_size + tafsir_size > total:
            quran_size = max(130, int(total * 0.62))
            tafsir_size = max(100, total - quran_size)
        self.splitter.setSizes([quran_size, tafsir_size])

    @staticmethod
    def _prepare_combo(combo: QComboBox) -> None:
        combo.setObjectName("ModernCombo")
        combo.setLayoutDirection(Qt.LayoutDirection.RightToLeft)
        combo.setEditable(False)
        combo.setMinimumContentsLength(7)
        combo.setMaxVisibleItems(12)
        combo.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
        combo.view().setLayoutDirection(Qt.LayoutDirection.RightToLeft)
        combo.view().setTextElideMode(Qt.TextElideMode.ElideNone)

    def _setup_shortcuts(self) -> None:
        QShortcut(QKeySequence("Ctrl++"), self, activated=lambda: self._adjust_font(+2))
        QShortcut(QKeySequence("Ctrl+="), self, activated=lambda: self._adjust_font(+2))
        QShortcut(QKeySequence("Ctrl+-"), self, activated=lambda: self._adjust_font(-2))
        QShortcut(QKeySequence("Ctrl+0"), self, activated=lambda: self._set_font(DEFAULT_FONT_SIZE))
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

    def set_verse(
        self,
        verse: VerseDetail,
        saved_verse_id: int,
        is_bookmarked: bool,
        font_size_pt: int,
        postpone_minutes: int,
        status_text: str | None = None,
        is_paused: bool = False,
    ) -> None:
        self._current_verse = verse
        self._saved_verse_id = saved_verse_id
        self._is_bookmarked = is_bookmarked
        self._font_size_pt = font_size_pt
        self._is_paused = is_paused

        self.surah_label.setText(format_ayah_ref(verse.surah_name_ar, verse.ayah_number))
        self.juz_badge.setText(format_juz_label(verse.juz_number))
        self.progress_badge.setText(
            f"الآية {to_arabic_indic(verse.id)} من {format_count_ar(self._total_verses)}"
        )

        if status_text:
            self.status_badge.setText(status_text)
            self.status_badge.setVisible(True)
        else:
            self.status_badge.setVisible(False)

        self.act_pause.setText("استئناف التذكير اليوم" if is_paused else "إيقاف مؤقت لبقية اليوم")
        self._update_bookmark_button()

        idx = self.postpone_combo.findData(postpone_minutes)
        if idx >= 0:
            self.postpone_combo.setCurrentIndex(idx)

        is_browsing = verse.id != saved_verse_id
        self.browse_banner.setVisible(is_browsing)
        if is_browsing:
            self.browse_label.setText(
                f"أنت تتصفح الآية {to_arabic_indic(verse.id)} — "
                f"موضع قراءتك المحفوظ هو الآية {to_arabic_indic(saved_verse_id)}."
            )

        self.prev_btn.setEnabled(verse.id > 1)
        self.next_btn.setEnabled(verse.id < self._total_verses)

        self._render_verse_and_tafsir()

    def _render_verse_and_tafsir(self) -> None:
        if self._current_verse is None:
            return
        verse = self._current_verse

        # Apply only display guards/markers; the stored Quran text is untouched.
        q_font = QFont(self._quran_font_family, self._font_size_pt)
        q_font.setLetterSpacing(QFont.SpacingType.AbsoluteSpacing, 0.0)
        self.quran_view.setFont(q_font)
        self.quran_view.clear()

        q_option = QTextOption()
        q_option.setTextDirection(Qt.LayoutDirection.RightToLeft)
        q_option.setWrapMode(QTextOption.WrapMode.WordWrap)
        q_option.setAlignment(Qt.AlignmentFlag.AlignHCenter)
        self.quran_view.document().setDefaultTextOption(q_option)

        q_cursor = self.quran_view.textCursor()
        q_format = QTextBlockFormat()
        q_format.setLayoutDirection(Qt.LayoutDirection.RightToLeft)
        q_format.setAlignment(Qt.AlignmentFlag.AlignHCenter)
        q_format.setLineHeight(160.0, QTextBlockFormat.LineHeightTypes.ProportionalHeight.value)
        q_cursor.setBlockFormat(q_format)
        q_cursor.insertText(format_verse_for_display(verse.text_uthmani, verse.ayah_number))
        self.quran_view.moveCursor(QTextCursor.MoveOperation.Start)

        # Tafsir is display-only verbatim text: omit the redundant header citation,
        # and do not split or alter an explanation shared across multiple verses.
        t_pt = max(14, min(19, int(round(self._font_size_pt * 0.58))))
        t_font = QFont(self.font())
        t_font.setPointSize(t_pt)
        t_font.setLetterSpacing(QFont.SpacingType.AbsoluteSpacing, 0.0)
        self.tafsir_view.setFont(t_font)
        self.tafsir_view.clear()

        t_option = QTextOption()
        t_option.setTextDirection(Qt.LayoutDirection.RightToLeft)
        # For RTL text, logical leading edge is the visual right edge.
        t_option.setAlignment(Qt.AlignmentFlag.AlignLeading)
        t_option.setWrapMode(QTextOption.WrapMode.WordWrap)
        self.tafsir_view.document().setDefaultTextOption(t_option)

        t_cursor = self.tafsir_view.textCursor()
        t_format = QTextBlockFormat()
        t_format.setLayoutDirection(Qt.LayoutDirection.RightToLeft)
        t_format.setAlignment(Qt.AlignmentFlag.AlignLeading)
        t_format.setLineHeight(150.0, QTextBlockFormat.LineHeightTypes.ProportionalHeight.value)
        t_format.setBottomMargin(2)
        t_cursor.setBlockFormat(t_format)
        t_cursor.insertText(verse.tafsir_block.text_muyassar)
        self.tafsir_view.moveCursor(QTextCursor.MoveOperation.Start)

        self.font_dec_btn.setEnabled(self._font_size_pt > MIN_FONT_SIZE)
        self.font_inc_btn.setEnabled(self._font_size_pt < MAX_FONT_SIZE)
        QTimer.singleShot(0, self._update_quran_alignment)
        QTimer.singleShot(0, self._adjust_splitter_to_content)
        QTimer.singleShot(0, self._update_tafsir_cue)

    def _update_tafsir_cue(self) -> None:
        sb = self.tafsir_view.verticalScrollBar()
        more = sb.maximum() > 4 and sb.value() < sb.maximum() - 4
        self.tafsir_more_cue.setVisible(more)

    def _update_bookmark_button(self) -> None:
        if self._is_bookmarked:
            self.bookmark_btn.setText("محفوظة")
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
            self._render_verse_and_tafsir()
            self.font_size_changed.emit(clamped)

    def _on_bookmark_clicked(self) -> None:
        if self._current_verse:
            self.bookmark_toggled.emit(self._current_verse.id)

    def _on_postpone_clicked(self) -> None:
        mins = int(self.postpone_combo.currentData())
        self.postpone_clicked.emit(mins)

    def _on_start_here(self) -> None:
        if self._current_verse:
            self.start_from_here_clicked.emit(self._current_verse.id)

    def show_inline_feedback(self, message: str, duration_ms: int = 3500) -> None:
        self.feedback_label.setText(message)
        self.feedback_banner.setVisible(True)
        self._feedback_timer.start(duration_ms)

    def _hide_feedback(self) -> None:
        self.feedback_banner.setVisible(False)
