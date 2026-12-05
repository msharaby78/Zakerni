"""Per-scale subprocess helper: render every verse at all required sizes and themes."""

from __future__ import annotations

import os
import sys
import unicodedata
from pathlib import Path

from fontTools.ttLib import TTFont
from PySide6.QtCore import Qt
from PySide6.QtGui import QFont, QFontDatabase, QTextLayout, QTextOption
from PySide6.QtWidgets import QApplication, QComboBox, QLabel, QPushButton, QToolButton, QWidget

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from zakerni.arabic import format_verse_for_display
from zakerni.db import QuranRepository
from zakerni.paths import quran_font_path
from zakerni.state import Settings
from zakerni.theme import DARK_THEME, LIGHT_THEME, build_stylesheet
from zakerni.ui.dialogs import JumpToVerseDialog
from zakerni.ui.reading_window import ReadingWindow
from zakerni.ui.fallback_window import FallbackWindow
from zakerni.ui.saved_window import SavedVersesDialog
from zakerni.ui.settings_window import SettingsDialog

FORBIDDEN_LINE_START = set("\u06dd\u06d6\u06d7\u06d8\u06d9\u06da\u06db\u06dc\u06e9")


def assert_all_verse_layouts(app: QApplication, repo: QuranRepository, family: str, scale: float) -> None:
    tt = TTFont(quran_font_path())
    cmap = tt.getBestCmap()
    dc_name = cmap.get(0x25CC)
    dc_gid = tt.getGlyphID(dc_name) if dc_name else None

    with repo._connect() as conn:
        verses = conn.execute(
            "SELECT id, ayah_number, text_uthmani FROM verses ORDER BY id"
        ).fetchall()
    assert len(verses) == 6236, f"Expected 6236 verses, found {len(verses)}"

    all_chars = set("٠١٢٣٤٥٦٧٨٩﴿﴾۝ ")
    for _verse_id, _ayah, text in verses:
        all_chars.update(text)
    missing_cmap = sorted((c for c in all_chars if ord(c) not in cmap), key=ord)
    assert not missing_cmap, "Missing glyphs in bundled font: " + ", ".join(f"U+{ord(c):04X}" for c in missing_cmap)

    option = QTextOption()
    option.setTextDirection(Qt.LayoutDirection.RightToLeft)
    option.setAlignment(Qt.AlignmentFlag.AlignRight)
    # Match QTextEdit's default WordWrap mode; the reader does not force breaks inside words.
    option.setWrapMode(QTextOption.WrapMode.WordWrap)

    # A fixed physical text width is expressed in logical pixels at each scale.
    line_width = max(150.0, 480.0 / scale)
    for theme in (LIGHT_THEME, DARK_THEME):
        app.setStyleSheet(build_stylesheet(theme))
        for point_size in (16, 22, 34):
            font = QFont(family, point_size)
            for verse_id, ayah, raw_text in verses:
                formatted = format_verse_for_display(raw_text, ayah)
                layout = QTextLayout(formatted, font)
                layout.setTextOption(option)
                layout.beginLayout()
                while True:
                    line = layout.createLine()
                    if not line.isValid():
                        break
                    line.setLineWidth(line_width)
                layout.endLayout()

                assert layout.lineCount() > 0, f"No layout line for verse {verse_id}"
                for line_index in range(layout.lineCount()):
                    line = layout.lineAt(line_index)
                    start = line.textStart()
                    end = start + line.textLength()
                    segment = formatted[start:end].lstrip(" \u00a0\u2060")
                    if not segment:
                        continue
                    first_char = segment[0]
                    assert first_char not in FORBIDDEN_LINE_START, (
                        f"Orphaned Quran mark U+{ord(first_char):04X} at line start: "
                        f"verse={verse_id}, {point_size}pt, scale={scale}, theme={theme.name}"
                    )
                    assert not unicodedata.category(first_char).startswith("M"), (
                        f"Orphaned combining mark U+{ord(first_char):04X}: "
                        f"verse={verse_id}, {point_size}pt, scale={scale}, theme={theme.name}"
                    )
                    assert not segment.rstrip().endswith("\u06de"), (
                        f"Orphaned Rub-el-Hizb at line end: verse={verse_id}, "
                        f"{point_size}pt, scale={scale}, theme={theme.name}"
                    )

                for run in layout.glyphRuns():
                    glyph_ids = run.glyphIndexes()
                    assert 0 not in glyph_ids, (
                        f"Missing .notdef glyph: verse={verse_id}, {point_size}pt, "
                        f"scale={scale}, theme={theme.name}"
                    )
                    if dc_gid is not None:
                        assert dc_gid not in glyph_ids, (
                            f"Dotted-circle fallback: verse={verse_id}, {point_size}pt, "
                            f"scale={scale}, theme={theme.name}"
                        )


def assert_scaled_ui(app: QApplication, repo: QuranRepository, family: str) -> None:
    long_verse_id = repo.find_verse_by_surah_ayah(2, 282)
    long_verse = repo.get_verse(long_verse_id)

    for theme in (LIGHT_THEME, DARK_THEME):
        app.setStyleSheet(build_stylesheet(theme))
        for point_size in (16, 22, 34):
            window = ReadingWindow(family, repo.get_total_verses())
            window.resize(720, 560)
            window.set_verse(
                long_verse,
                saved_verse_id=long_verse_id,
                is_bookmarked=False,
                font_size_pt=point_size,
                postpone_minutes=15,
            )
            window.show()
            app.processEvents()

            assert window.layoutDirection() == Qt.LayoutDirection.RightToLeft
            assert window.quran_view.layoutDirection() == Qt.LayoutDirection.RightToLeft
            assert window.tafsir_view.layoutDirection() == Qt.LayoutDirection.RightToLeft
            assert window.quran_view.height() >= 80
            assert window.tafsir_view.height() >= 60
            assert window.quran_view.toPlainText().count("۝") == 1
            assert window.progress_badge.text().endswith("٦٬٢٣٦")
            for label in window.findChildren(QLabel):
                assert label.alignment() & Qt.AlignmentFlag.AlignRight, f"Non-RTL label: {label.text()}"

            win_rect = window.rect()
            interactive = [
                widget
                for widget in window.findChildren(QWidget)
                if isinstance(widget, (QPushButton, QToolButton, QComboBox)) and widget.isVisible()
            ]
            rects = []
            for widget in interactive:
                top_left = widget.mapTo(window, widget.rect().topLeft())
                rect = widget.rect().translated(top_left)
                assert widget.width() >= 24 and widget.height() >= 24, f"Small control: {widget.size()}"
                assert win_rect.contains(rect), f"Clipped control: {widget.objectName()} {rect} in {win_rect}"
                for _prev_widget, prev_rect in rects:
                    assert not rect.intersects(prev_rect), f"Overlapping controls: {widget.objectName()}"
                rects.append((widget, rect))

            image = window.grab().toImage()
            assert not image.isNull() and image.width() > 0 and image.height() > 0

            # Verify the selector popup opens and retains the chosen value.
            window.postpone_combo.setCurrentIndex(window.postpone_combo.findData(10))
            assert window.postpone_combo.currentData() == 10
            window.postpone_combo.showPopup()
            app.processEvents()
            assert window.postpone_combo.view().isVisible()
            window.postpone_combo.hidePopup()
            window.close()
            app.processEvents()

        # The surah/verse and settings dropdowns remain functional at each scale/theme.
        jump = JumpToVerseDialog(repo.get_surahs(), current_surah=2, current_ayah=142)
        jump.show()
        app.processEvents()
        jump.surah_combo.setCurrentIndex(jump.surah_combo.findData(2))
        jump.ayah_combo.setCurrentIndex(jump.ayah_combo.findData(142))
        assert jump.selected_surah_ayah() == (2, 142)
        jump.surah_combo.showPopup()
        app.processEvents()
        assert jump.surah_combo.view().isVisible()
        jump.surah_combo.hidePopup()
        jump.close()

        settings = SettingsDialog(Settings())
        settings.show()
        app.processEvents()
        settings.theme_combo.setCurrentIndex(settings.theme_combo.findData("dark"))
        assert settings.theme_combo.currentData() == "dark"
        settings.theme_combo.showPopup()
        app.processEvents()
        assert settings.theme_combo.view().isVisible()
        settings.theme_combo.hidePopup()
        settings.close()
        app.processEvents()

        saved = SavedVersesDialog()
        saved.set_verses([repo.get_verse(1)], repo.get_total_verses())
        saved.show()
        app.processEvents()
        assert saved.layoutDirection() == Qt.LayoutDirection.RightToLeft
        assert saved.list_widget.layoutDirection() == Qt.LayoutDirection.RightToLeft
        assert saved.list_widget.item(0).textAlignment() & Qt.AlignmentFlag.AlignRight
        for label in saved.findChildren(QLabel):
            assert label.alignment() & Qt.AlignmentFlag.AlignRight
        saved.close()

        fallback = FallbackWindow()
        fallback.update_status("ذكرني — التذكير القادم: ٠٢:٠٠ م", False)
        fallback.show()
        app.processEvents()
        assert fallback.layoutDirection() == Qt.LayoutDirection.RightToLeft
        for label in fallback.findChildren(QLabel):
            assert label.alignment() & Qt.AlignmentFlag.AlignRight
        fallback.close()
        app.processEvents()


def main() -> int:
    mode = sys.argv[1]
    scale = float(sys.argv[2])
    app = QApplication(sys.argv[:1])
    app.setLayoutDirection(Qt.LayoutDirection.RightToLeft)
    fid = QFontDatabase.addApplicationFont(str(quran_font_path()))
    assert fid != -1, "Failed to load bundled Amiri Quran font"
    family = QFontDatabase.applicationFontFamilies(fid)[0]
    repo = QuranRepository()

    if mode == "sweep":
        assert_all_verse_layouts(app, repo, family, scale)
        print(f"SWEEP_OK verses=6236 sizes=16,22,34 scales={scale} themes=light,dark")
    elif mode == "ui":
        assert_scaled_ui(app, repo, family)
        print(f"SCALE_UI_OK scales={scale} themes=light,dark sizes=16,22,34")
    else:
        raise ValueError(f"Unknown helper mode: {mode}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
