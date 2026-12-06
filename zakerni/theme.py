"""Theme palettes, WCAG contrast helpers, Windows high-contrast detection, and QSS."""

from dataclasses import dataclass
import ctypes

from PySide6.QtGui import QPalette
from PySide6.QtWidgets import QApplication

from zakerni.paths import ui_icons_dir


@dataclass(frozen=True)
class ThemePalette:
    name: str
    bg: str
    surface: str
    surface_alt: str
    text: str
    text_muted: str
    accent: str
    accent_hover: str
    accent_text: str
    gold: str
    border: str
    focus_ring: str
    banner_bg: str
    banner_text: str
    danger: str


LIGHT_THEME = ThemePalette(
    name="light",
    bg="#F7F4EB",
    surface="#FFFEFA",
    surface_alt="#EFE9DC",
    text="#1B241E",
    text_muted="#49544C",
    accent="#174F40",
    accent_hover="#12392F",
    accent_text="#FFFFFF",
    gold="#765719",
    border="#827967",
    focus_ring="#174F40",
    banner_bg="#EAE3D3",
    banner_text="#1B241E",
    danger="#9E2A2B",
)

DARK_THEME = ThemePalette(
    name="dark",
    bg="#121614",
    surface="#1C231F",
    surface_alt="#252E29",
    text="#EFE9DC",
    text_muted="#BDB5A4",
    accent="#2D7059",
    accent_hover="#245B48",
    accent_text="#FFFFFF",
    gold="#DFBA63",
    border="#707B73",
    focus_ring="#E5C573",
    banner_bg="#2B261B",
    banner_text="#EFE9DC",
    danger="#E57373",
)


def get_theme(name: str) -> ThemePalette:
    return DARK_THEME if name == "dark" else LIGHT_THEME


def _rel_luminance(hex_color: str) -> float:
    h = hex_color.lstrip("#")
    r, g, b = int(h[0:2], 16) / 255.0, int(h[2:4], 16) / 255.0, int(h[4:6], 16) / 255.0

    def _lin(c: float) -> float:
        return c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4

    return 0.2126 * _lin(r) + 0.7152 * _lin(g) + 0.0722 * _lin(b)


def contrast_ratio(fg_hex: str, bg_hex: str) -> float:
    l1 = _rel_luminance(fg_hex)
    l2 = _rel_luminance(bg_hex)
    hi, lo = max(l1, l2), min(l1, l2)
    return (hi + 0.05) / (lo + 0.05)


def is_windows_high_contrast() -> bool:
    """Detect whether Windows High Contrast mode is active (SPI_GETHIGHCONTRAST = 0x0042)."""
    try:
        class HIGHCONTRASTW(ctypes.Structure):
            _fields_ = [
                ("cbSize", ctypes.c_uint),
                ("dwFlags", ctypes.c_uint),
                ("lpszDefaultScheme", ctypes.c_wchar_p),
            ]

        hc = HIGHCONTRASTW()
        hc.cbSize = ctypes.sizeof(HIGHCONTRASTW)
        if ctypes.windll.user32.SystemParametersInfoW(0x0042, hc.cbSize, ctypes.byref(hc), 0):
            return bool(hc.dwFlags & 0x00000001)  # HCF_HIGHCONTRASTON
    except Exception:
        pass
    return False


def build_stylesheet(theme: ThemePalette, high_contrast: bool = False) -> str:
    """Build cohesive RTL QSS with accessible, modern combo-box dropdowns."""
    if high_contrast:
        pal = QApplication.palette()
        bg = pal.color(QPalette.ColorRole.Window).name()
        surface = pal.color(QPalette.ColorRole.Base).name()
        text = pal.color(QPalette.ColorRole.WindowText).name()
        hi = pal.color(QPalette.ColorRole.Highlight).name()
        hi_txt = pal.color(QPalette.ColorRole.HighlightedText).name()
        border = pal.color(QPalette.ColorRole.Text).name()
        t = ThemePalette(
            name="high_contrast",
            bg=bg,
            surface=surface,
            surface_alt=surface,
            text=text,
            text_muted=text,
            accent=hi,
            accent_hover=hi,
            accent_text=hi_txt,
            gold=hi,
            border=border,
            focus_ring=hi,
            banner_bg=surface,
            banner_text=text,
            danger=hi,
        )
    else:
        t = theme

    icon_dir = ui_icons_dir()

    def icon_url(name: str) -> str:
        # Qt stylesheets resolve filesystem images from an absolute path; a file://
        # URL can be silently ignored by the Windows and Linux widget styles.
        return str((icon_dir / name).resolve()).replace("\\", "/")

    palette_suffix = "dark" if _rel_luminance(t.bg) < 0.35 else "light"
    down_arrow = icon_url(f"chevron-down-{palette_suffix}.png")
    up_arrow = icon_url(f"chevron-up-{palette_suffix}.png")
    checkmark = icon_url("check-white.png")

    return f"""
    QWidget {{
        background-color: {t.bg};
        color: {t.text};
        font-size: 10.5pt;
    }}
    QDialog, QMainWindow {{
        background-color: {t.bg};
    }}
    QFrame#Card {{
        background-color: {t.surface};
        border: 1px solid {t.surface_alt};
        border-radius: 16px;
    }}
    QFrame#TafsirCard {{
        background-color: {t.surface_alt};
        border: 1px solid {t.surface_alt};
        border-radius: 16px;
    }}
    QFrame#SettingsSection {{
        background-color: {t.surface};
        border: 1px solid {t.surface_alt};
        border-radius: 12px;
    }}
    QFrame#Banner {{
        background-color: {t.banner_bg};
        border: 1px solid {t.border};
        border-radius: 8px;
    }}
    QFrame#FallbackStatus {{
        background-color: {t.surface_alt};
        border: 1px solid {t.border};
        border-radius: 10px;
    }}
    QFrame#FallbackDivider {{
        background-color: {t.border};
        border: none;
        max-height: 1px;
    }}
    QLabel#SurahTitle {{
        font-size: 18pt;
        font-weight: 700;
        color: {t.text};
        background: transparent;
    }}
    QLabel#AppIdentity {{
        font-size: 10pt;
        font-weight: 700;
        color: {t.gold};
        background: transparent;
    }}
    QLabel#MetaBadge {{
        font-size: 10.5pt;
        font-weight: 600;
        color: {t.gold};
        background-color: {t.surface_alt};
        border: 1px solid {t.border};
        border-radius: 6px;
        padding: 3px 10px;
    }}
    QLabel#MutedLabel {{
        color: {t.text_muted};
        background: transparent;
    }}
    QLabel#FallbackStatusHeading {{
        color: {t.gold};
        font-weight: 700;
        background: transparent;
    }}
    QLabel#FallbackStatusMessage {{
        color: {t.text};
        background: transparent;
    }}
    QLabel#SettingsDescription {{
        color: {t.text_muted};
        background: transparent;
        text-align: right;
    }}
    QLabel#SettingsSectionTitle {{
        font-size: 12pt;
        font-weight: 700;
        color: {t.accent if t.name == "light" else t.gold};
        background: transparent;
        text-align: right;
    }}
    QLabel#SectionHeading {{
        font-size: 12pt;
        font-weight: 700;
        color: {t.accent if t.name == "light" else t.gold};
        background: transparent;
    }}
    QLabel#ErrorLabel {{
        color: {t.danger};
        font-weight: 600;
        background: transparent;
    }}
    QTextEdit#QuranView {{
        background-color: {t.surface};
        color: {t.text};
        border: none;
        selection-background-color: {t.accent};
        selection-color: {t.accent_text};
    }}
    QTextEdit#TafsirView {{
        background-color: {t.surface_alt};
        color: {t.text};
        border: none;
        selection-background-color: {t.accent};
        selection-color: {t.accent_text};
    }}
    QPushButton, QToolButton {{
        background-color: {t.surface};
        color: {t.text};
        border: 1px solid {t.border};
        border-radius: 10px;
        padding: 6px 14px;
        min-height: 34px;
        font-weight: 600;
        text-align: right;
    }}
    QPushButton:hover, QToolButton:hover {{
        background-color: {t.surface_alt};
    }}
    QPushButton#IconButton, QToolButton#IconButton {{
        padding: 4px;
        min-width: 40px;
        max-width: 44px;
        min-height: 40px;
        max-height: 44px;
        text-align: center;
    }}
    QToolButton#MoreButton {{
        padding: 6px 12px;
        padding-left: 34px;
        text-align: right;
    }}
    QToolButton#MoreButton::menu-indicator {{
        image: url("{down_arrow}");
        subcontrol-origin: padding;
        subcontrol-position: left center;
        width: 14px;
        height: 14px;
        left: 10px;
    }}
    QPushButton:focus, QToolButton:focus, QComboBox:focus, QSpinBox:focus, QTimeEdit:focus, QListWidget:focus, QCheckBox:focus {{
        border: 2px solid {t.focus_ring};
        outline: none;
    }}
    QPushButton#PrimaryButton {{
        background-color: {t.accent};
        color: {t.accent_text};
        border: 2px solid {t.accent};
        border-radius: 8px;
        padding: 8px 20px;
        min-height: 32px;
        font-weight: 700;
    }}
    QPushButton#PrimaryButton:hover {{
        background-color: {t.accent_hover};
        border-color: {t.accent_hover};
    }}
    QPushButton#PrimaryButton:focus {{
        border: 2px solid {t.focus_ring};
    }}
    QPushButton#QuietButton {{
        background-color: transparent;
        color: {t.text_muted};
        border: 1px solid {t.border};
    }}
    QPushButton#QuietButton:hover {{
        background-color: {t.surface_alt};
        color: {t.text};
    }}
    QPushButton#ActiveBookmark {{
        background-color: {t.banner_bg};
        color: {t.gold};
        border: 1px solid {t.gold};
    }}
    QComboBox {{
        background-color: {t.surface};
        color: {t.text};
        border: 1px solid {t.border};
        border-radius: 8px;
        padding: 6px 12px;
        padding-left: 38px;
        min-height: 32px;
        text-align: right;
        selection-background-color: {t.accent};
        selection-color: {t.accent_text};
    }}
    QComboBox:hover {{
        border-color: {t.accent};
        background-color: {t.surface_alt};
    }}
    QComboBox:focus {{
        border: 2px solid {t.focus_ring};
    }}
    QLineEdit {{
        background-color: {t.surface};
        color: {t.text};
        border: 1px solid {t.border};
        border-radius: 8px;
        padding: 8px 10px;
        selection-background-color: {t.accent};
    }}
    QLineEdit:hover {{
        border-color: {t.accent};
    }}
    QLineEdit:focus {{
        border: 2px solid {t.focus_ring};
    }}
    QComboBox:disabled {{
        color: {t.text_muted};
        background-color: {t.surface_alt};
    }}
    QComboBox::drop-down {{
        subcontrol-origin: padding;
        subcontrol-position: left center;
        width: 32px;
        border: none;
        border-right: 1px solid {t.border};
        border-top-left-radius: 7px;
        border-bottom-left-radius: 7px;
        background-color: {t.surface_alt};
    }}
    QComboBox::drop-down:hover {{
        background-color: {t.banner_bg};
    }}
    QComboBox::down-arrow {{
        image: url("{down_arrow}");
        width: 14px;
        height: 14px;
    }}
    QComboBox QAbstractItemView {{
        background-color: {t.surface};
        color: {t.text};
        border: 1px solid {t.border};
        border-radius: 8px;
        outline: none;
        padding: 4px;
        selection-background-color: {t.accent};
        selection-color: {t.accent_text};
    }}
    QComboBox QAbstractItemView::item {{
        min-height: 30px;
        padding: 6px 10px;
        text-align: right;
        border-radius: 4px;
    }}
    QComboBox QAbstractItemView::item:hover {{
        background-color: {t.surface_alt};
        color: {t.text};
    }}
    QComboBox QAbstractItemView::item:selected {{
        background-color: {t.accent};
        color: {t.accent_text};
    }}
    QSpinBox, QTimeEdit {{
        background-color: {t.surface};
        color: {t.text};
        border: 1px solid {t.border};
        border-radius: 8px;
        padding: 5px 10px;
        padding-left: 36px;
        min-height: 36px;
    }}
    QSpinBox:hover, QTimeEdit:hover {{
        border-color: {t.accent};
    }}
    QSpinBox::up-button, QTimeEdit::up-button {{
        subcontrol-origin: border;
        subcontrol-position: left top;
        width: 30px;
        height: 18px;
        border-right: 1px solid {t.border};
        border-bottom: 1px solid {t.border};
        border-top-left-radius: 7px;
        background-color: {t.surface_alt};
    }}
    QSpinBox::down-button, QTimeEdit::down-button {{
        subcontrol-origin: border;
        subcontrol-position: left bottom;
        width: 30px;
        height: 18px;
        border-right: 1px solid {t.border};
        border-bottom-left-radius: 7px;
        background-color: {t.surface_alt};
    }}
    QSpinBox::up-button:hover, QTimeEdit::up-button:hover,
    QSpinBox::down-button:hover, QTimeEdit::down-button:hover {{
        background-color: {t.banner_bg};
    }}
    QSpinBox::up-arrow, QTimeEdit::up-arrow {{
        image: url("{up_arrow}");
        width: 12px;
        height: 9px;
    }}
    QSpinBox::down-arrow, QTimeEdit::down-arrow {{
        image: url("{down_arrow}");
        width: 12px;
        height: 9px;
    }}
    QCheckBox {{
        spacing: 10px;
        text-align: right;
    }}
    QCheckBox::indicator {{
        width: 20px;
        height: 20px;
        border: 2px solid {t.border};
        border-radius: 5px;
        background-color: {t.surface};
    }}
    QCheckBox::indicator:hover {{
        border-color: {t.accent};
    }}
    QCheckBox::indicator:checked {{
        border-color: {t.accent};
        background-color: {t.accent};
        image: url("{checkmark}");
    }}
    QCheckBox::indicator:unchecked {{
        background-color: {t.surface};
    }}
    QListWidget {{
        background-color: {t.surface};
        color: {t.text};
        border: 1px solid {t.border};
        border-radius: 8px;
        padding: 4px;
    }}
    QListWidget::item {{
        padding: 10px 12px;
        border-bottom: 1px solid {t.surface_alt};
        text-align: right;
    }}
    QListWidget::item:selected {{
        background-color: {t.accent};
        color: {t.accent_text};
    }}
    QListWidget::item:hover:!selected {{
        background-color: {t.surface_alt};
    }}
    QMenu {{
        background-color: {t.surface};
        color: {t.text};
        border: 1px solid {t.border};
        padding: 4px;
    }}
    QMenu::item {{
        padding: 9px 16px;
        min-height: 22px;
        text-align: right;
        border-radius: 4px;
    }}
    QMenu::item:selected {{
        background-color: {t.accent};
        color: {t.accent_text};
    }}
    QMenu::separator {{
        height: 1px;
        margin: 4px 8px;
        background-color: {t.border};
    }}
    QScrollBar:vertical {{
        background: {t.surface_alt};
        width: 12px;
        border-radius: 6px;
    }}
    QScrollBar::handle:vertical {{
        background: {t.border};
        min-height: 28px;
        border-radius: 6px;
    }}
    """
