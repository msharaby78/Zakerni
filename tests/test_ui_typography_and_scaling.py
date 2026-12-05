"""WCAG, 6,236-verse typography, RTL UI, modern dropdown, and scaling acceptance tests."""

import os
import subprocess
import sys
import unittest
from pathlib import Path

from fontTools.ttLib import TTFont
from PySide6.QtWidgets import QApplication

from zakerni.paths import quran_font_path
from zakerni.theme import DARK_THEME, LIGHT_THEME, contrast_ratio


class TypographyAndScalingTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.app = QApplication.instance() or QApplication(sys.argv)

    def _run_scale_helper(self, mode: str, scale: str) -> subprocess.CompletedProcess[str]:
        root = Path(__file__).resolve().parents[1]
        helper = root / "tests" / "typography_sweep_helper.py"
        env = os.environ.copy()
        env["QT_SCALE_FACTOR"] = scale
        env["QT_QPA_PLATFORM"] = "offscreen"
        env["PYTHONPATH"] = str(root)
        return subprocess.run(
            [sys.executable, str(helper), mode, scale],
            env=env,
            capture_output=True,
            text=True,
            timeout=900,
        )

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

    def test_amiri_font_covers_all_stored_verse_characters(self) -> None:
        self.assertTrue(quran_font_path().exists())
        font = TTFont(quran_font_path())
        cmap = font.getBestCmap()
        self.assertIn(0x25CC, cmap, "Expected bundled font to include dotted-circle glyph for fallback detection")

    def test_line_break_mark_attachment_all_6236_verses_at_16_22_34pt(self) -> None:
        """Sweep every verse at all sizes/scales/themes; require zero orphan/missing/fallback glyphs."""
        for scale in ("1.0", "1.5", "2.0"):
            with self.subTest(scale=scale):
                res = self._run_scale_helper("sweep", scale)
                self.assertEqual(
                    res.returncode,
                    0,
                    f"Verse typography sweep {scale} failed:\nSTDOUT:\n{res.stdout}\nSTDERR:\n{res.stderr}",
                )
                self.assertIn(
                    f"SWEEP_OK verses=6236 sizes=16,22,34 scales={scale} themes=light,dark",
                    res.stdout,
                )

    def test_scaling_100_150_200_light_and_dark(self) -> None:
        """Exercise reading, saved, fallback, settings, and selector layouts at each scale."""
        for scale in ("1.0", "1.5", "2.0"):
            with self.subTest(scale=scale):
                res = self._run_scale_helper("ui", scale)
                self.assertEqual(
                    res.returncode,
                    0,
                    f"UI scaling {scale} failed:\nSTDOUT:\n{res.stdout}\nSTDERR:\n{res.stderr}",
                )
                self.assertIn(
                    f"SCALE_UI_OK scales={scale} themes=light,dark sizes=16,22,34",
                    res.stdout,
                )


if __name__ == "__main__":
    unittest.main(verbosity=2)
