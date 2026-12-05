"""Build the immutable local Quran + Al-Tafsir al-Muyassar SQLite database."""

import json
import sqlite3
from pathlib import Path

ROOT = Path(r"C:\VCS Projects\Zakerni")
RAW = ROOT / "data" / "raw"
DB_PATH = ROOT / "assets" / "data" / "quran.db"

# Verified 30-Juz start table (surah, ayah)
JUZ_STARTS = [
    (1, 1, 1), (2, 2, 142), (3, 2, 253), (4, 3, 93), (5, 4, 24),
    (6, 4, 148), (7, 5, 82), (8, 6, 111), (9, 7, 88), (10, 8, 41),
    (11, 9, 93), (12, 11, 6), (13, 12, 53), (14, 15, 1), (15, 17, 1),
    (16, 18, 75), (17, 21, 1), (18, 23, 1), (19, 25, 21), (20, 27, 56),
    (21, 29, 46), (22, 33, 31), (23, 36, 28), (24, 39, 32), (25, 41, 47),
    (26, 46, 1), (27, 51, 31), (28, 58, 1), (29, 67, 1), (30, 78, 1),
]

RUKU_SPLIT_QURAN_CHARS = 1900


def compute_juz(surah_id: int, ayah_number: int) -> int:
    juz = 1
    for j, js, ja in JUZ_STARTS:
        if (surah_id, ayah_number) >= (js, ja):
            juz = j
    return juz


def build() -> None:
    DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    if DB_PATH.exists():
        DB_PATH.unlink()

    chapters = json.loads((RAW / "chapters.json").read_text(encoding="utf-8"))["chapters"]
    assert len(chapters) == 114, f"Expected 114 chapters, got {len(chapters)}"

    # 1. Assemble atomic shared-tafsir blocks in canonical order
    atomic_blocks = []
    for s in range(1, 115):
        qe_rows = json.loads((RAW / "quranenc_moyassar" / f"{s:03d}.json").read_text(encoding="utf-8"))["result"]
        qc_rows = json.loads((RAW / "qurancom_verses" / f"{s:03d}.json").read_text(encoding="utf-8"))["verses"]
        assert len(qe_rows) == len(qc_rows), f"Surah {s} count mismatch: {len(qe_rows)} vs {len(qc_rows)}"

        cur = None
        for q, v in zip(qe_rows, qc_rows):
            ayah = int(q["aya"])
            assert v["verse_key"] == f"{s}:{ayah}", f"Key mismatch: {v['verse_key']} vs {s}:{ayah}"
            tafsir_text = q["translation"].strip()
            assert tafsir_text, f"Empty tafsir at {s}:{ayah}"
            uthmani = v["text_uthmani"].strip()
            assert uthmani, f"Empty uthmani at {s}:{ayah}"
            juz = compute_juz(s, ayah)
            assert juz == v["juz_number"], f"Juz mismatch at {s}:{ayah}: {juz} vs {v['juz_number']}"

            verse_rec = {
                "surah_id": s,
                "ayah_number": ayah,
                "juz_number": juz,
                "page_number": int(v["page_number"]),
                "ruku_number": int(v["ruku_number"]),
                "text_uthmani": uthmani,
            }
            if cur is not None and cur["tafsir"] == tafsir_text:
                cur["end_ayah"] = ayah
                cur["verses"].append(verse_rec)
            else:
                if cur is not None:
                    atomic_blocks.append(cur)
                cur = {
                    "surah_id": s,
                    "start_ayah": ayah,
                    "end_ayah": ayah,
                    "tafsir": tafsir_text,
                    "verses": [verse_rec],
                }
        if cur is not None:
            atomic_blocks.append(cur)

    # 2. Group atomic blocks by (surah_id, ruku_number), splitting oversized rukus cleanly
    rukus = []
    cur_ruku = None
    cur_key = None
    for blk in atomic_blocks:
        k = (blk["surah_id"], blk["verses"][0]["ruku_number"])
        if cur_ruku is None:
            cur_ruku = [blk]
            cur_key = k
        elif k == cur_key:
            cur_ruku.append(blk)
        else:
            rukus.append(cur_ruku)
            cur_ruku = [blk]
            cur_key = k
    if cur_ruku:
        rukus.append(cur_ruku)

    passages = []
    for rk in rukus:
        sub = None
        for blk in rk:
            blk_chars = sum(len(v["text_uthmani"]) for v in blk["verses"])
            if sub is None:
                sub = [blk]
            elif sum(sum(len(v["text_uthmani"]) for v in b["verses"]) for b in sub) + blk_chars <= RUKU_SPLIT_QURAN_CHARS:
                sub.append(blk)
            else:
                passages.append(sub)
                sub = [blk]
        if sub:
            passages.append(sub)

    # 3. Write immutable SQLite database
    conn = sqlite3.connect(DB_PATH)
    cur = conn.cursor()
    cur.executescript(
        """
        CREATE TABLE meta (
            key TEXT PRIMARY KEY,
            value TEXT NOT NULL
        );

        CREATE TABLE surahs (
            id INTEGER PRIMARY KEY,
            name_ar TEXT NOT NULL,
            name_simple TEXT NOT NULL,
            revelation_place TEXT NOT NULL,
            verses_count INTEGER NOT NULL
        );

        CREATE TABLE passages (
            id INTEGER PRIMARY KEY,
            surah_id INTEGER NOT NULL REFERENCES surahs(id),
            start_ayah INTEGER NOT NULL,
            end_ayah INTEGER NOT NULL,
            juz_start INTEGER NOT NULL,
            juz_end INTEGER NOT NULL,
            verse_count INTEGER NOT NULL
        );

        CREATE TABLE tafsir_blocks (
            id INTEGER PRIMARY KEY,
            passage_id INTEGER NOT NULL REFERENCES passages(id),
            surah_id INTEGER NOT NULL REFERENCES surahs(id),
            start_ayah INTEGER NOT NULL,
            end_ayah INTEGER NOT NULL,
            text_muyassar TEXT NOT NULL
        );

        CREATE TABLE verses (
            id INTEGER PRIMARY KEY,
            surah_id INTEGER NOT NULL REFERENCES surahs(id),
            ayah_number INTEGER NOT NULL,
            passage_id INTEGER NOT NULL REFERENCES passages(id),
            tafsir_block_id INTEGER NOT NULL REFERENCES tafsir_blocks(id),
            juz_number INTEGER NOT NULL,
            page_number INTEGER NOT NULL,
            ruku_number INTEGER NOT NULL,
            text_uthmani TEXT NOT NULL,
            UNIQUE(surah_id, ayah_number)
        );

        CREATE INDEX idx_verses_passage ON verses(passage_id, ayah_number);
        CREATE INDEX idx_verses_surah_ayah ON verses(surah_id, ayah_number);
        CREATE INDEX idx_tafsir_passage ON tafsir_blocks(passage_id, start_ayah);
        CREATE INDEX idx_passages_surah ON passages(surah_id, start_ayah);
        """
    )

    meta_items = {
        "schema_version": "1",
        "quran_text_source": "النص القرآني بالرسم العثماني (رواية حفص عن عاصم) — مجمع الملك فهد لطباعة المصحف الشريف عبر Quran Foundation (Quran.com API v4)",
        "tafsir_source": "التفسير الميسر — إعداد نخبة من العلماء بإشراف مجمع الملك فهد لطباعة المصحف الشريف (موسوعة القرآن الكريم QuranEnc — arabic_moyassar، ومُطابق مع Quran.com)",
        "font_credit": "خط أميري قرآن (Amiri Quran) — رخصة الخطوط المفتوحة SIL OFL 1.1",
        "passage_count": str(len(passages)),
    }
    cur.executemany("INSERT INTO meta (key, value) VALUES (?, ?)", meta_items.items())

    for ch in chapters:
        cur.execute(
            "INSERT INTO surahs (id, name_ar, name_simple, revelation_place, verses_count) VALUES (?, ?, ?, ?, ?)",
            (
                int(ch["id"]),
                ch["name_arabic"].strip(),
                ch["name_simple"].strip(),
                ch["revelation_place"].strip(),
                int(ch["verses_count"]),
            ),
        )

    verse_id = 0
    block_id = 0
    juz_crossings = 0
    for p_idx, p_blocks in enumerate(passages, start=1):
        all_verses = [v for b in p_blocks for v in b["verses"]]
        surah_id = p_blocks[0]["surah_id"]
        start_ayah = all_verses[0]["ayah_number"]
        end_ayah = all_verses[-1]["ayah_number"]
        juz_start = all_verses[0]["juz_number"]
        juz_end = all_verses[-1]["juz_number"]
        if juz_start != juz_end:
            juz_crossings += 1

        cur.execute(
            "INSERT INTO passages (id, surah_id, start_ayah, end_ayah, juz_start, juz_end, verse_count) VALUES (?, ?, ?, ?, ?, ?, ?)",
            (p_idx, surah_id, start_ayah, end_ayah, juz_start, juz_end, len(all_verses)),
        )

        for blk in p_blocks:
            block_id += 1
            cur.execute(
                "INSERT INTO tafsir_blocks (id, passage_id, surah_id, start_ayah, end_ayah, text_muyassar) VALUES (?, ?, ?, ?, ?, ?)",
                (block_id, p_idx, surah_id, blk["start_ayah"], blk["end_ayah"], blk["tafsir"]),
            )
            for v in blk["verses"]:
                verse_id += 1
                cur.execute(
                    """
                    INSERT INTO verses (id, surah_id, ayah_number, passage_id, tafsir_block_id, juz_number, page_number, ruku_number, text_uthmani)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        verse_id,
                        v["surah_id"],
                        v["ayah_number"],
                        p_idx,
                        block_id,
                        v["juz_number"],
                        v["page_number"],
                        v["ruku_number"],
                        v["text_uthmani"],
                    ),
                )

    conn.commit()
    conn.close()
    print(f"Built {DB_PATH}: 114 surahs, {verse_id} verses, {block_id} tafsir blocks, {len(passages)} passages ({juz_crossings} cross Juz boundaries).")


if __name__ == "__main__":
    build()
