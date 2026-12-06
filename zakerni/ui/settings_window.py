"""Settings dialog with consistent RTL rows, explicit labels, and modern selectors."""

from PySide6.QtCore import QTimer, Qt, QTime
from PySide6.QtWidgets import (
    QAbstractSpinBox,
    QApplication,
    QCheckBox,
    QComboBox,
    QDialog,
    QFormLayout,
    QFrame,
    QScrollArea,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QSizePolicy,
    QSpinBox,
    QTimeEdit,
    QVBoxLayout,
    QWidget,
)

from zakerni.arabic import to_arabic_indic
from zakerni.state import (
    MAX_INTERVAL_MINUTES,
    MIN_INTERVAL_MINUTES,
    POSTPONE_OPTIONS,
    Settings,
    parse_hhmm,
    validate_settings_values,
)

INTERVAL_PRESETS = (15, 30, 45, 60, 90, 120)


class SettingsDialog(QDialog):
    """Unified RTL settings dialog supporting save, cancel, validation, and defaults."""

    def __init__(self, current_settings: Settings, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._initial_settings = current_settings
        self._result_settings: Settings | None = None
        self._custom_interval_label: QLabel | None = None

        self.setWindowTitle("الإعدادات — ذكرني")
        self.setLayoutDirection(Qt.LayoutDirection.RightToLeft)
        self.setMinimumWidth(460)

        root = QVBoxLayout(self)
        root.setSpacing(6)
        root.setContentsMargins(16, 8, 16, 8)

        heading = QLabel("إعدادات التذكير والمظهر")
        heading.setObjectName("SectionHeading")
        heading.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        root.addWidget(heading)

        content_scroll = QScrollArea()
        self.content_scroll = content_scroll
        content_scroll.setObjectName("SettingsScrollArea")
        content_scroll.setFrameShape(QScrollArea.Shape.NoFrame)
        content_scroll.setWidgetResizable(True)
        content_scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        content_scroll.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)
        content_scroll.setMinimumHeight(180)
        content = QWidget()
        content.setObjectName("SettingsContent")
        content_layout = QVBoxLayout(content)
        content_layout.setContentsMargins(2, 0, 10, 0)
        content_layout.setSpacing(4)

        def add_section(title_text: str, description_text: str) -> QFormLayout:
            section = QFrame()
            section.setObjectName("SettingsSection")
            section.setLayoutDirection(Qt.LayoutDirection.RightToLeft)
            section_layout = QVBoxLayout(section)
            section_layout.setContentsMargins(12, 6, 12, 6)
            section_layout.setSpacing(5)

            section_title = QLabel(title_text)
            section_title.setObjectName("SettingsSectionTitle")
            section_title.setTextFormat(Qt.TextFormat.RichText)
            section_title.setText(f'<p dir="rtl" align="right" style="margin:0">{title_text}</p>')
            section_title.setAccessibleName(title_text)
            section_title.setLayoutDirection(Qt.LayoutDirection.RightToLeft)
            section_title.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
            section_title.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)
            section_layout.addWidget(section_title)

            description = QLabel(description_text)
            description.setObjectName("SettingsDescription")
            description.setTextFormat(Qt.TextFormat.RichText)
            description.setText(f'<p dir="rtl" align="right" style="margin:0">{description_text}</p>')
            description.setAccessibleName(description_text)
            description.setLayoutDirection(Qt.LayoutDirection.RightToLeft)
            description.setWordWrap(True)
            description.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
            description.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)
            section_layout.addWidget(description)

            section_form = QFormLayout()
            section_form.setVerticalSpacing(6)
            section_form.setHorizontalSpacing(16)
            section_form.setRowWrapPolicy(QFormLayout.RowWrapPolicy.WrapLongRows)
            section_form.setLabelAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
            section_form.setFormAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignTop)
            section_form.setFieldGrowthPolicy(QFormLayout.FieldGrowthPolicy.AllNonFixedFieldsGrow)
            section_layout.addLayout(section_form)
            content_layout.addWidget(section)
            return section_form

        reminders_form = add_section(
            "التذكيرات",
            "حدد الفاصل الزمني بين التذكيرات ومدة التأجيل الافتراضية.",
        )
        self.form_layout = reminders_form

        # A single preset selector is shown by default. The custom spin box is a
        # separately labelled full-width row, shown only when “مخصص...” is selected.
        self.interval_combo = QComboBox()
        self._prepare_combo(self.interval_combo)
        for mins in INTERVAL_PRESETS:
            self.interval_combo.addItem(f"كل {to_arabic_indic(mins)} دقيقة", mins)
        self.interval_combo.addItem("مخصص...", -1)
        reminders_form.addRow("فترة التذكير:", self.interval_combo)

        self.custom_interval_spin = QSpinBox()
        self.custom_interval_spin.setLayoutDirection(Qt.LayoutDirection.RightToLeft)
        self.custom_interval_spin.setAlignment(Qt.AlignmentFlag.AlignRight)
        self.custom_interval_spin.setButtonSymbols(QAbstractSpinBox.ButtonSymbols.UpDownArrows)
        self.custom_interval_spin.setRange(MIN_INTERVAL_MINUTES, MAX_INTERVAL_MINUTES)
        self.custom_interval_spin.setSuffix(" دقيقة")
        self._set_control_width(self.custom_interval_spin)
        reminders_form.addRow("المدة المخصصة:", self.custom_interval_spin)
        self._custom_interval_label = reminders_form.labelForField(self.custom_interval_spin)
        self.interval_combo.currentIndexChanged.connect(self._on_interval_mode_changed)

        self.postpone_combo = QComboBox()
        self._prepare_combo(self.postpone_combo)
        for mins in POSTPONE_OPTIONS:
            self.postpone_combo.addItem(f"{to_arabic_indic(mins)} دقيقة", mins)
        reminders_form.addRow("مدة التأجيل الافتراضية:", self.postpone_combo)

        quiet_form = add_section(
            "ساعات الهدوء",
            "أوقف التذكيرات خلال الفترة المحددة. يمكن أن تمتد الفترة إلى اليوم التالي.",
        )

        self.quiet_checkbox = QCheckBox("تفعيل ساعات الهدوء")
        self.quiet_checkbox.setLayoutDirection(Qt.LayoutDirection.RightToLeft)
        self.quiet_checkbox.toggled.connect(self._on_quiet_toggled)
        quiet_form.addRow("", self.quiet_checkbox)

        self.quiet_start_edit = QTimeEdit()
        # Time numerals keep their conventional HH:mm reading order even in RTL UI.
        self.quiet_start_edit.setLayoutDirection(Qt.LayoutDirection.LeftToRight)
        self.quiet_start_edit.setAlignment(Qt.AlignmentFlag.AlignRight)
        self.quiet_start_edit.setButtonSymbols(QAbstractSpinBox.ButtonSymbols.UpDownArrows)
        self.quiet_start_edit.setAccessibleName("وقت بداية ساعات الهدوء")
        self.quiet_start_edit.setDisplayFormat("HH:mm")
        self._set_control_width(self.quiet_start_edit)
        quiet_form.addRow("من:", self.quiet_start_edit)
        self._quiet_start_label = quiet_form.labelForField(self.quiet_start_edit)

        self.quiet_end_edit = QTimeEdit()
        self.quiet_end_edit.setLayoutDirection(Qt.LayoutDirection.LeftToRight)
        self.quiet_end_edit.setAlignment(Qt.AlignmentFlag.AlignRight)
        self.quiet_end_edit.setButtonSymbols(QAbstractSpinBox.ButtonSymbols.UpDownArrows)
        self.quiet_end_edit.setAccessibleName("وقت نهاية ساعات الهدوء")
        self.quiet_end_edit.setDisplayFormat("HH:mm")
        self._set_control_width(self.quiet_end_edit)
        quiet_form.addRow("إلى:", self.quiet_end_edit)
        self._quiet_end_label = quiet_form.labelForField(self.quiet_end_edit)

        appearance_form = add_section(
            "المظهر والتشغيل",
            "اختر مظهراً مستقلاً عن سمة ويندوز، وحدد ما إذا كان التطبيق يبدأ مع ويندوز.",
        )

        self.theme_combo = QComboBox()
        self._prepare_combo(self.theme_combo)
        self.theme_combo.addItem("فاتح (افتراضي)", "light")
        self.theme_combo.addItem("داكن", "dark")
        appearance_form.addRow("المظهر:", self.theme_combo)

        self.autostart_checkbox = QCheckBox("تشغيل «ذكرني» تلقائياً عند بدء تشغيل ويندوز")
        self.autostart_checkbox.setLayoutDirection(Qt.LayoutDirection.RightToLeft)
        appearance_form.addRow("", self.autostart_checkbox)

        note = QLabel("تُحفظ الإعدادات محلياً على جهازك فقط. التغيير في المظهر لا يعتمد على سمة ويندوز.")
        note.setWordWrap(True)
        note.setObjectName("MutedLabel")
        content_layout.addWidget(note)

        self.error_label = QLabel()
        self.error_label.setObjectName("ErrorLabel")
        self.error_label.setWordWrap(True)
        self.error_label.setVisible(False)
        content_layout.addWidget(self.error_label)
        content_scroll.setWidget(content)
        root.addWidget(content_scroll, 1)

        btns = QHBoxLayout()
        btns.setDirection(QHBoxLayout.Direction.RightToLeft)
        btns.setSpacing(10)
        self.save_btn = QPushButton("حفظ الإعدادات")
        self.save_btn.setObjectName("PrimaryButton")
        self.save_btn.setDefault(True)
        self.save_btn.clicked.connect(self._on_save)

        self.restore_btn = QPushButton("استعادة الافتراضيات")
        self.restore_btn.clicked.connect(self._on_restore_defaults)

        self.cancel_btn = QPushButton("إلغاء")
        self.cancel_btn.setObjectName("QuietButton")
        self.cancel_btn.clicked.connect(self.reject)

        btns.addWidget(self.save_btn)
        btns.addWidget(self.restore_btn)
        btns.addStretch()
        btns.addWidget(self.cancel_btn)
        root.addLayout(btns)

        self.load_from_settings(current_settings)
        for label in self.findChildren(QLabel):
            label.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        self.adjustSize()
        self.resize(max(460, self.width()), max(640, self.height()))

    def showEvent(self, event) -> None:
        super().showEvent(event)
        QTimer.singleShot(0, self._fit_to_available_screen)

    def _fit_to_available_screen(self) -> None:
        screen = self.screen() or QApplication.primaryScreen()
        if screen is None:
            return
        available = screen.availableGeometry()
        max_width = max(300, available.width() - 32)
        max_height = max(240, available.height() - 32)
        self.setMinimumWidth(min(460, max_width))
        self.resize(min(max(self.width(), self.minimumWidth()), max_width), min(self.height(), max_height))

    @staticmethod
    def _prepare_combo(combo: QComboBox) -> None:
        combo.setObjectName("ModernCombo")
        combo.setLayoutDirection(Qt.LayoutDirection.RightToLeft)
        combo.setEditable(False)
        combo.setMinimumContentsLength(8)
        combo.setMaxVisibleItems(12)
        combo.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
        SettingsDialog._set_control_width(combo)
        combo.view().setLayoutDirection(Qt.LayoutDirection.RightToLeft)
        combo.view().setTextElideMode(Qt.TextElideMode.ElideNone)

    @staticmethod
    def _set_control_width(control: QWidget) -> None:
        control.setMinimumWidth(210)
        control.setMaximumWidth(260)

    def load_from_settings(self, s: Settings) -> None:
        idx = self.interval_combo.findData(s.interval_minutes)
        if idx >= 0:
            self.interval_combo.setCurrentIndex(idx)
        else:
            self.interval_combo.setCurrentIndex(self.interval_combo.findData(-1))
        self.custom_interval_spin.setValue(s.interval_minutes)
        self._on_interval_mode_changed()

        p_idx = self.postpone_combo.findData(s.postpone_minutes)
        self.postpone_combo.setCurrentIndex(max(0, p_idx))

        self.quiet_checkbox.setChecked(s.quiet_hours_enabled)
        t_start = parse_hhmm(s.quiet_start)
        t_end = parse_hhmm(s.quiet_end)
        self.quiet_start_edit.setTime(QTime(t_start.hour, t_start.minute))
        self.quiet_end_edit.setTime(QTime(t_end.hour, t_end.minute))
        self._on_quiet_toggled(s.quiet_hours_enabled)

        th_idx = self.theme_combo.findData(s.theme)
        self.theme_combo.setCurrentIndex(max(0, th_idx))
        self.autostart_checkbox.setChecked(s.start_with_windows)
        self.error_label.setVisible(False)

    def _on_interval_mode_changed(self) -> None:
        is_custom = self.interval_combo.currentData() == -1
        self.custom_interval_spin.setEnabled(is_custom)
        self.custom_interval_spin.setVisible(is_custom)
        if self._custom_interval_label is not None:
            self._custom_interval_label.setVisible(is_custom)
        if not is_custom:
            self.custom_interval_spin.setValue(int(self.interval_combo.currentData()))

    def _on_quiet_toggled(self, checked: bool) -> None:
        self.quiet_start_edit.setEnabled(checked)
        self.quiet_end_edit.setEnabled(checked)
        self.quiet_start_edit.setVisible(checked)
        self.quiet_end_edit.setVisible(checked)
        self._quiet_start_label.setVisible(checked)
        self._quiet_end_label.setVisible(checked)

    def _on_restore_defaults(self) -> None:
        defaults = Settings(font_size_pt=self._initial_settings.font_size_pt)
        self.load_from_settings(defaults)

    def current_interval_value(self) -> int:
        data = int(self.interval_combo.currentData())
        return int(self.custom_interval_spin.value()) if data == -1 else data

    def _on_save(self) -> None:
        interval = self.current_interval_value()
        postpone = int(self.postpone_combo.currentData())
        q_enabled = self.quiet_checkbox.isChecked()
        q_start = self.quiet_start_edit.time().toString("HH:mm")
        q_end = self.quiet_end_edit.time().toString("HH:mm")
        theme = str(self.theme_combo.currentData())
        autostart = self.autostart_checkbox.isChecked()

        errs = validate_settings_values(
            interval_minutes=interval,
            postpone_minutes=postpone,
            quiet_hours_enabled=q_enabled,
            quiet_start=q_start,
            quiet_end=q_end,
            theme=theme,
            font_size_pt=self._initial_settings.font_size_pt,
        )
        if errs:
            self.error_label.setText("\n".join(errs))
            self.error_label.setVisible(True)
            return

        self._result_settings = Settings(
            interval_minutes=interval,
            postpone_minutes=postpone,
            quiet_hours_enabled=q_enabled,
            quiet_start=q_start,
            quiet_end=q_end,
            theme=theme,
            font_size_pt=self._initial_settings.font_size_pt,
            start_with_windows=autostart,
        )
        self.accept()

    def result_settings(self) -> Settings | None:
        return self._result_settings
