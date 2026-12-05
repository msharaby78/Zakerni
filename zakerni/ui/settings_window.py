"""Settings (الإعدادات) dialog with plain Arabic validation and restore-defaults."""

from PySide6.QtCore import Qt, QTime
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDialog,
    QFormLayout,
    QHBoxLayout,
    QLabel,
    QPushButton,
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

        self.setWindowTitle("الإعدادات — ذكرني")
        self.setLayoutDirection(Qt.LayoutDirection.RightToLeft)
        self.setMinimumWidth(460)

        root = QVBoxLayout(self)
        root.setSpacing(14)
        root.setContentsMargins(20, 18, 20, 18)

        heading = QLabel("إعدادات التذكير والمظهر")
        heading.setObjectName("SectionHeading")
        heading.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        root.addWidget(heading)

        form = QFormLayout()
        form.setSpacing(12)
        form.setLabelAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        form.setFormAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignTop)
        form.setFieldGrowthPolicy(QFormLayout.FieldGrowthPolicy.AllNonFixedFieldsGrow)

        # Reminder interval
        interval_row = QHBoxLayout()
        interval_row.setDirection(QHBoxLayout.Direction.RightToLeft)
        interval_row.setSpacing(8)
        self.interval_combo = QComboBox()
        self._prepare_combo(self.interval_combo)
        for mins in INTERVAL_PRESETS:
            self.interval_combo.addItem(f"كل {to_arabic_indic(mins)} دقيقة", mins)
        self.interval_combo.addItem("مخصص...", -1)
        self.interval_combo.currentIndexChanged.connect(self._on_interval_mode_changed)

        self.custom_interval_spin = QSpinBox()
        self.custom_interval_spin.setLayoutDirection(Qt.LayoutDirection.RightToLeft)
        self.custom_interval_spin.setAlignment(Qt.AlignmentFlag.AlignRight)
        self.custom_interval_spin.setRange(MIN_INTERVAL_MINUTES, MAX_INTERVAL_MINUTES)
        self.custom_interval_spin.setSuffix(" دقيقة")
        interval_row.addWidget(self.interval_combo, 1)
        interval_row.addWidget(self.custom_interval_spin)
        form.addRow("فترة التذكير:", interval_row)

        # Postpone duration
        self.postpone_combo = QComboBox()
        self._prepare_combo(self.postpone_combo)
        for mins in POSTPONE_OPTIONS:
            self.postpone_combo.addItem(f"{to_arabic_indic(mins)} دقيقة", mins)
        form.addRow("مدة التأجيل الافتراضية:", self.postpone_combo)

        # Quiet hours
        self.quiet_checkbox = QCheckBox("تفعيل ساعات الهدوء (تشمل الفترات الممتدة بعد منتصف الليل)")
        self.quiet_checkbox.setLayoutDirection(Qt.LayoutDirection.RightToLeft)
        self.quiet_checkbox.toggled.connect(self._on_quiet_toggled)
        form.addRow("", self.quiet_checkbox)

        quiet_row = QHBoxLayout()
        quiet_row.setDirection(QHBoxLayout.Direction.RightToLeft)
        quiet_row.setSpacing(8)
        self.quiet_start_edit = QTimeEdit()
        self.quiet_start_edit.setLayoutDirection(Qt.LayoutDirection.RightToLeft)
        self.quiet_start_edit.setAlignment(Qt.AlignmentFlag.AlignRight)
        self.quiet_start_edit.setDisplayFormat("HH:mm")
        self.quiet_end_edit = QTimeEdit()
        self.quiet_end_edit.setLayoutDirection(Qt.LayoutDirection.RightToLeft)
        self.quiet_end_edit.setAlignment(Qt.AlignmentFlag.AlignRight)
        self.quiet_end_edit.setDisplayFormat("HH:mm")
        quiet_from = QLabel("من")
        quiet_to = QLabel("إلى")
        quiet_from.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        quiet_to.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        quiet_row.addWidget(quiet_from)
        quiet_row.addWidget(self.quiet_start_edit)
        quiet_row.addWidget(quiet_to)
        quiet_row.addWidget(self.quiet_end_edit)
        quiet_row.addStretch()
        form.addRow("أوقات الهدوء:", quiet_row)

        # Appearance
        self.theme_combo = QComboBox()
        self._prepare_combo(self.theme_combo)
        self.theme_combo.addItem("فاتح (افتراضي)", "light")
        self.theme_combo.addItem("داكن", "dark")
        form.addRow("المظهر:", self.theme_combo)

        # Start with Windows
        self.autostart_checkbox = QCheckBox("تشغيل «ذكرني» تلقائياً عند بدء تشغيل ويندوز")
        self.autostart_checkbox.setLayoutDirection(Qt.LayoutDirection.RightToLeft)
        form.addRow("", self.autostart_checkbox)

        root.addLayout(form)

        note = QLabel("تُحفظ الإعدادات محلياً على جهازك فقط. التغيير في المظهر لا يعتمد على سمة ويندوز.")
        note.setWordWrap(True)
        note.setObjectName("MutedLabel")
        note.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        root.addWidget(note)

        self.error_label = QLabel()
        self.error_label.setObjectName("ErrorLabel")
        self.error_label.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        self.error_label.setWordWrap(True)
        self.error_label.setVisible(False)
        root.addWidget(self.error_label)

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

    @staticmethod
    def _prepare_combo(combo: QComboBox) -> None:
        combo.setObjectName("ModernCombo")
        combo.setLayoutDirection(Qt.LayoutDirection.RightToLeft)
        combo.setEditable(False)
        combo.setMinimumContentsLength(8)
        combo.setMaxVisibleItems(12)
        combo.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
        combo.view().setLayoutDirection(Qt.LayoutDirection.RightToLeft)
        combo.view().setTextElideMode(Qt.TextElideMode.ElideNone)

    def load_from_settings(self, s: Settings) -> None:
        idx = self.interval_combo.findData(s.interval_minutes)
        if idx >= 0:
            self.interval_combo.setCurrentIndex(idx)
            self.custom_interval_spin.setValue(s.interval_minutes)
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
        if not is_custom:
            self.custom_interval_spin.setValue(int(self.interval_combo.currentData()))

    def _on_quiet_toggled(self, checked: bool) -> None:
        self.quiet_start_edit.setEnabled(checked)
        self.quiet_end_edit.setEnabled(checked)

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
