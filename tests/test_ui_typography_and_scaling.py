"""Increment 3 tests: WCAG contrast, line-break mark attachment, and 100%/150%/200% scaling in Light & Dark modes."""

import os
import subprocess
import sys
import unittest
import unicodedata
from pathlib import Path

from fontTools.ttLib import TTFont
from PySide6.QtCore import QPoint, QRect, Qt
from PySide6.QtGui import QFont, QFontDatabase, QTextBlockFormat, QTextCursor, QTextDocument
from PySide6.QtWidgets import QApplication, QComboBox, QLabel, QPushButton, QToolButton

from zakerni.arabic import format_verse_for_display
from zakerni.db import QuranRepository
from zakerni.paths import quran_font_path
from zakerni.theme import DARK_THEME, LIGHT_THEME, build_stylesheet, contrast_ratio
from zakerni.ui.reading_window import ReadingWindow

FORBIDDEN_LINE_START = set("\u06dd\u06d6\u06d7\u06d8\u06d9\u06da\u06db\u06dc\u06e9")


class TypographyAndScalingTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.app = QApplication.instance() or QApplication(sys.argv)
        fid = QFontDatabase.addApplicationFont(str(quran_font_path()))
        assert fid != -1
        cls.quran_family = QFontDatabase.applicationFontFamilies(fid)[0]
        cls.repo = QuranRepository()

    def test_wcag_contrast_light_and_dark(self) -> None:
        for theme in (LIGHT_THEME, DARK_THEME):
            with self.subTest(theme=theme.name):
                self.assertGreaterEqual(contrast_ratio(theme.text, theme.bg), 4.5)
                self.assertGreaterEqual(contrast_ratio(theme.text, theme.surface), 4.5)
                self.assertGreaterEqual(contrast_ratio(theme.text, theme.surface_alt), 4.5)
                self.assertGreaterEqual(contrast_ratio(theme.text_muted, theme.bg), 4.5)
                self.assertGreaterEqual(contrast_ratio(theme.text_muted, theme.surface), 4.5)
                self.assertGreaterEqual(contrast_ratio(theme.text_muted, theme.surface_alt), 4.5)
                self.assertGreaterEqual(contrast_ratio(theme.accent_text, theme.accent), 4.5)
                self.assertGreaterEqual(contrast_ratio(theme.accent_text, theme.accent_hover), 4.5)
                self.assertGreaterEqual(contrast_ratio(theme.gold, theme.bg), 4.5)
                self.assertGreaterEqual(contrast_ratio(theme.gold, theme.surface), 4.5)
                self.assertGreaterEqual(contrast_ratio(theme.banner_text, theme.banner_bg), 4.5)
                self.assertGreaterEqual(contrast_ratio(theme.border, theme.bg), 3.0)
                self.assertGreaterEqual(contrast_ratio(theme.border, theme.surface), 3.0)
                self.assertGreaterEqual(contrast_ratio(theme.focus_ring, theme.bg), 3.0)
                self.assertGreaterEqual(contrast_ratio(theme.focus_ring, theme.surface), 3.0)

    def test_line_break_mark_attachment_all_599_passages(self) -> None:
        """Prove no waqf sign, combining mark, or verse-end marker wraps alone to a line start."""
        tt = TTFont(quran_font_path())
        dc_name = tt.getBestCmap().get(0x25CC)
        dc_gid = tt.getGlyphID(dc_name) if dc_name else None

        doc = QTextDocument()
        doc.setDefaultTextOption(doc.defaultTextOption())
        total = self.repo.get_total_passages()

        # Test across representative small/default/large sizes and narrow/medium widths
        test_configs = [(16, 420.0), (22, 540.0), (34, 460.0)]
        for pt, width in test_configs:
            font = QFont(self.quran_family, pt)
            doc.setDefaultFont(font)
            doc.setTextWidth(width)
            for pid in range(1, total + 1):
                p = self.repo.get_passage(pid)
                formatted = " ".join(format_verse_for_display(v.text_uthmani, v.ayah_number) for v in p.verses)
                doc.clear()
                cur = QTextCursor(doc)
                fmt = QTextBlockFormat()
                fmt.setLayoutDirection(Qt.LayoutDirection.RightToLeft)
                fmt.setLineHeight(175.0, QTextBlockFormat.LineHeightTypes.ProportionalHeight.value)
                cur.setBlockFormat(fmt)
                cur.insertText(formatted)
                layout = doc.begin().layout()
                layout.beginLayout()
                while True:
                    line = layout.createLine()
                    if not line.isValid():
                        break
                    line.setLineWidth(width)
                layout.endLayout()

                for i in range(layout.lineCount()):
                    ln = layout.lineAt(i)
                    start = ln.textStart()
                    length = ln.textLength()
                    seg = formatted[start : start + length].lstrip(" ")
                    if not seg:
                        continue
                    first_ch = seg[0]
                    self.assertNotIn(
                        first_ch,
                        FORBIDDEN_LINE_START,
                        f"Orphaned mark U+{ord(first_ch):04X} at line start in passage {pid} ({pt}pt, w={width})",
                    )
                    self.assertFalse(
                        unicodedata.category(first_ch).startswith("M"),
                        f"Orphaned combining mark U+{ord(first_ch):04X} at line start in passage {pid}",
                    )
                    self.assertFalse(
                        seg.rstrip().endswith("\u06de"),
                        f"Orphaned Rub-el-Hizb U+06DE at line end in passage {pid}",
                    )
                for run in layout.glyphRuns():
                    gids = run.glyphIndexes()
                    self.assertNotIn(0, gids, f".notdef glyph in passage {pid} at {pt}pt")
                    if dc_gid is not None:
                        self.assertNotIn(dc_gid, gids, f"Dotted circle fallback in passage {pid} at {pt}pt")

    def test_scaling_100_150_200_light_and_dark(self) -> None:
        """Spawn isolated Qt subprocesses at 100%, 150%, 200% scaling and verify Light & Dark layout."""
        helper_code = """
import sys
from PySide6.QtCore import Qt
from PySide6.QtGui import QFontDatabase
from PySide6.QtWidgets import QApplication, QComboBox, QPushButton, QToolButton, QWidget
from zakerni.db import QuranRepository
from zakerni.paths import quran_font_path
from zakerni.theme import DARK_THEME, LIGHT_THEME, build_stylesheet
from zakerni.ui.reading_window import ReadingWindow

app = QApplication(sys.argv)
fid = QFontDatabase.addApplicationFont(str(quran_font_path()))
assert fid != -1
fam = QFontDatabase.applicationFontFamilies(fid)[0]
repo = QuranRepository()
long_pid = repo.find_passage_by_surah_ayah(2, 282)  # Longest verse + long tafsir
cross_juz_pid = repo.find_passage_by_surah_ayah(2, 142)

for theme in (LIGHT_THEME, DARK_THEME):
    app.setStyleSheet(build_stylesheet(theme))
    for pt in (16, 22, 34):
        win = ReadingWindow(fam, repo.get_total_passages())
        avail = app.primaryScreen().availableGeometry()
        win.resize(min(700, avail.width() - 20), min(500, avail.height() - 20))
        p = repo.get_passage(long_pid if pt == 22 else cross_juz_pid)
        win.set_passage(p, saved_passage_id=1, is_bookmarked=(pt == 34), font_size_pt=pt, postpone_minutes=15, status_text="متوقف اليوم" if pt == 16 else None, is_paused=(pt == 16))
        win.show()
        app.processEvents()

        assert win.layoutDirection() == Qt.LayoutDirection.RightToLeft
        assert win.quran_view.height() >= 80, f"quran_view too small: {win.quran_view.height()}"
        assert win.tafsir_view.height() >= 60, f"tafsir_view too small: {win.tafsir_view.height()}"

        # Verify pointer target floor >= 24x24 and zero clipping/overlap
        win_rect = win.rect()
        interactive = [w for w in win.findChildren(QWidget) if isinstance(w, (QPushButton, QToolButton, QComboBox)) and w.isVisible()]
        rects = []
        for w in interactive:
            top_left = w.mapTo(win, w.rect().topLeft())
            r = w.rect().translated(top_left)
            assert w.width() >= 24 and w.height() >= 24, f"Small target {w.objectName()}: {w.size()}"
            assert win_rect.contains(r), f"Clipped control {w.objectName()} rect={r} win={win_rect}"
            for prev_w, prev_r in rects:
                assert not r.intersects(prev_r), f"Overlapping controls: {w} and {prev_w}"
            rects.append((w, r))

        # Verify rendered image is non-blank
        pix = win.grab()
        img = pix.toImage()
        assert not img.isNull() and img.width() > 0 and img.height() > 0
        win.close()
        app.processEvents()
print("SCALE_OK")
"""
        root = str(Path(__file__).resolve().parents[1])
        for scale in ("1.0", "1.5", "2.0"):
            with self.subTest(scale=scale):
                env = os.environ.copy()
                env["QT_SCALE_FACTOR"] = scale
                env["QT_QPA_PLATFORM"] = "windows"
                env["PYTHONPATH"] = root
                res = subprocess.run(
                    [sys.executable, "-c", helper_code],
                    env=env,
                    capture_output=True,
                    text=True,
                    timeout=30,
                )
                self.assertEqual(
                    res.returncode,
                    0,
                    f"Scaling {scale} failed:\nSTDOUT:\n{res.stdout}\nSTDERR:\n{res.stderr}",
                )
                self.assertIn("SCALE_OK", res.stdout)


if __name__ == "__main__":
    unittest.main(verbosity=2)
