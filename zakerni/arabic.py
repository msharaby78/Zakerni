"""Arabic formatting utilities and layout-only Quran line-break guards."""

from datetime import datetime
import re

_ARABIC_INDIC_TRANS = str.maketrans("0123456789", "٠١٢٣٤٥٦٧٨٩")

# Trailing Quranic pause / saktah / sajdah marks that belong to the preceding word
_TRAILING_SIGN_PATTERN = re.compile(r" ([\u06D6-\u06DC\u06E9])")
# Prefix Rub-el-Hizb mark that belongs to the following word
_PREFIX_RUB_PATTERN = re.compile(r"(\u06DE) ")


def to_arabic_indic(value: int | str) -> str:
    """Convert ASCII digits 0-9 to Arabic-Indic digits ٠-٩."""
    return str(value).translate(_ARABIC_INDIC_TRANS)


def format_time_ar(dt: datetime) -> str:
    """Format a local datetime as plain Arabic 12-hour clock (e.g. ٠٢:٣٠ م)."""
    hour_12 = dt.hour % 12
    if hour_12 == 0:
        hour_12 = 12
    period = "ص" if dt.hour < 12 else "م"
    return f"{to_arabic_indic(f'{hour_12:02d}:{dt.minute:02d}')} {period}"


def format_juz_label(juz_start: int, juz_end: int) -> str:
    """Return Arabic Juz label, showing both numbers only when crossing a boundary."""
    if juz_start == juz_end:
        return f"الجزء {to_arabic_indic(juz_start)}"
    return f"الجزء {to_arabic_indic(juz_start)} – {to_arabic_indic(juz_end)}"


def format_ayah_ref(surah_name: str, start_ayah: int, end_ayah: int) -> str:
    """Return Arabic surah and verse or range citation."""
    if start_ayah == end_ayah:
        return f"سورة {surah_name} — الآية {to_arabic_indic(start_ayah)}"
    return f"سورة {surah_name} — الآيات {to_arabic_indic(start_ayah)}–{to_arabic_indic(end_ayah)}"


def guard_quran_line_breaks(raw_text: str) -> str:
    """
    Layout-only helper: keep trailing waqf/saktah/sajdah marks attached to the
    preceding word and prefix Rub-el-Hizb marks attached to the following word
    using NBSP + Word Joiner (U+00A0 U+2060) at display time.
    Never modifies stored database text.
    """
    text = _TRAILING_SIGN_PATTERN.sub("\u00a0\u2060\\1", raw_text)
    return _PREFIX_RUB_PATTERN.sub("\\1\u00a0\u2060", text)


def format_verse_for_display(raw_text: str, ayah_number: int) -> str:
    """Format one verse with layout-only waqf guards and an attached verse-end marker."""
    guarded = guard_quran_line_breaks(raw_text.strip())
    marker = f"\u00a0\u2060\u06dd{to_arabic_indic(ayah_number)}"
    return f"{guarded}{marker}"
