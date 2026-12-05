"""Automated integrity checks for the Quran + Al-Tafsir al-Muyassar DB and bundled font."""

import sqlite3
import sys
import unittest
from pathlib import Path
from fontTools.ttLib import TTFont
from PySide6.QtCore import Qt
from PySide6.QtGui import QFont, QFontDatabase, QTextLayout, QTextOption
from PySide6.QtWidgets import QApplication

ROOT = Path(__file__).resolve().parents[1]
DB_PATH = ROOT / "assets" / "data" / "quran.db"
FONT_PATH = ROOT / "assets" / "fonts" / "AmiriQuran-Regular.ttf"

JUZ_STARTS = [
    (1, 1, 1), (2, 2, 142), (3, 2, 253), (4, 3, 93), (5, 4, 24),
    (6, 4, 148), (7, 5, 82), (8, 6, 111), (9, 7, 88), (10, 8, 41),
    (11, 9, 93), (12, 11, 6), (13, 12, 53), (14, 15, 1), (15, 17, 1),
    (16, 18, 75), (17, 21, 1), (18, 23, 1), (19, 25, 21), (20, 27, 56),
    (21, 29, 46), (22, 33, 31), (23, 36, 28), (24, 39, 32), (25, 41, 47),
    (26, 46, 1), (27, 51, 31), (28, 58, 1), (29, 67, 1), (30, 78, 1),
]


def expected_juz(surah_id: int, ayah: int) -> int:
    res = 1
    for j, js, ja in JUZ_STARTS:
        if (surah_id, ayah) >= (js, ja):
            res = j
    return res


class DatasetIntegrityTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.conn = sqlite3.connect(f"file:{DB_PATH}?mode=ro", uri=True)
        cls.qt_app = QApplication.instance() or QApplication(sys.argv)

    @classmethod
    def tearDownClass(cls) -> None:
        cls.conn.close()

    def test_surah_and_verse_completeness(self) -> None:
        surahs = self.conn.execute("SELECT id, verses_count FROM surahs ORDER BY id").fetchall()
        self.assertEqual(len(surahs), 114)
        self.assertEqual([s[0] for s in surahs], list(range(1, 115)))
        self.assertEqual(sum(s[1] for s in surahs), 6236)

        verses = self.conn.execute(
            "SELECT id, surah_id, ayah_number, passage_id, tafsir_block_id, juz_number, text_uthmani "
            "FROM verses ORDER BY id"
        ).fetchall()
        self.assertEqual(len(verses), 6236)

        # Canonical contiguous order 1:1 .. 114:6
        idx = 0
        for surah_id, count in surahs:
            for ayah in range(1, count + 1):
                vid, vs, va, pid, tid, juz, text = verses[idx]
                self.assertEqual(vid, idx + 1)
                self.assertEqual((vs, va), (surah_id, ayah))
                self.assertEqual(juz, expected_juz(surah_id, ayah))
                self.assertTrue(len(text) > 0)
                # Confirm layout-only guards (U+2060 / U+00A0) are NEVER stored in DB
                self.assertNotIn("\u2060", text)
                self.assertNotIn("\u00a0", text)
                idx += 1

    def test_passages_and_tafsir_blocks(self) -> None:
        passages = self.conn.execute(
            "SELECT id, surah_id, start_ayah, end_ayah, juz_start, juz_end, verse_count "
            "FROM passages ORDER BY id"
        ).fetchall()
        self.assertEqual(len(passages), 599)
        self.assertEqual([p[0] for p in passages], list(range(1, 600)))
        self.assertEqual(sum(p[6] for p in passages), 6236)

        boundary_crossings = sum(1 for p in passages if p[4] != p[5])
        self.assertEqual(boundary_crossings, 17)

        for pid, sid, sa, ea, js, je, vcount in passages:
            self.assertEqual(vcount, ea - sa + 1)
            self.assertEqual(js, expected_juz(sid, sa))
            self.assertEqual(je, expected_juz(sid, ea))
            blocks = self.conn.execute(
                "SELECT start_ayah, end_ayah, text_muyassar FROM tafsir_blocks WHERE passage_id=? ORDER BY start_ayah",
                (pid,),
            ).fetchall()
            self.assertTrue(len(blocks) >= 1)
            self.assertEqual(blocks[0][0], sa)
            self.assertEqual(blocks[-1][1], ea)
            for b_idx, (bs, be, t_txt) in enumerate(blocks):
                self.assertTrue(len(t_txt.strip()) > 0)
                if b_idx > 0:
                    self.assertEqual(bs, blocks[b_idx - 1][1] + 1)

        # Check metadata credits exist
        meta = dict(self.conn.execute("SELECT key, value FROM meta").fetchall())
        self.assertIn("quran_text_source", meta)
        self.assertIn("tafsir_source", meta)
        self.assertIn("font_credit", meta)

    def test_font_glyph_coverage_and_harfbuzz_shaping(self) -> None:
        self.assertTrue(FONT_PATH.exists())
        tt = TTFont(FONT_PATH)
        cmap = tt.getBestCmap()
        dc_name = cmap.get(0x25CC)
        dc_gid = tt.getGlyphID(dc_name) if dc_name else None

        texts = [r[0] for r in self.conn.execute("SELECT text_uthmani FROM verses").fetchall()]
        all_chars = set("٠١٢٣٤٥٦٧٨٩﴿﴾۝ ")
        for t in texts:
            all_chars.update(t)
        missing_cmap = [c for c in all_chars if ord(c) not in cmap]
        self.assertEqual(missing_cmap, [])

        fid = QFontDatabase.addApplicationFont(str(FONT_PATH))
        self.assertNotEqual(fid, -1)
        family = QFontDatabase.applicationFontFamilies(fid)[0]
        font = QFont(family, 22)

        for idx, t in enumerate(texts):
            layout = QTextLayout(f"{t}\u00a0\u2060\u06dd١", font)
            opt = QTextOption()
            opt.setTextDirection(Qt.LayoutDirection.RightToLeft)
            layout.setTextOption(opt)
            layout.beginLayout()
            while True:
                ln = layout.createLine()
                if not ln.isValid():
                    break
                ln.setLineWidth(480)
            layout.endLayout()
            for run in layout.glyphRuns():
                gids = run.glyphIndexes()
                self.assertNotIn(0, gids, f".notdef glyph found at verse index {idx + 1}")
                if dc_gid is not None:
                    self.assertNotIn(dc_gid, gids, f"Dotted circle fallback found at verse index {idx + 1}")


if __name__ == "__main__":
    unittest.main(verbosity=2)
