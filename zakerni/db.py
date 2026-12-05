"""Read-only SQLite access to the bundled Quran + Al-Tafsir al-Muyassar database."""

from contextlib import closing
from dataclasses import dataclass
from pathlib import Path
import sqlite3

from zakerni.paths import quran_db_path


@dataclass(frozen=True)
class Surah:
    id: int
    name_ar: str
    name_simple: str
    revelation_place: str
    verses_count: int


@dataclass(frozen=True)
class Verse:
    id: int
    surah_id: int
    ayah_number: int
    passage_id: int
    tafsir_block_id: int
    juz_number: int
    text_uthmani: str


@dataclass(frozen=True)
class TafsirBlock:
    id: int
    passage_id: int
    surah_id: int
    start_ayah: int
    end_ayah: int
    text_muyassar: str


@dataclass(frozen=True)
class PassageDetail:
    id: int
    surah_id: int
    surah_name_ar: str
    start_ayah: int
    end_ayah: int
    juz_start: int
    juz_end: int
    verse_count: int
    verses: tuple[Verse, ...]
    tafsir_blocks: tuple[TafsirBlock, ...]


class QuranRepository:
    """Immutable read-only repository over assets/data/quran.db."""

    def __init__(self, db_path: Path | None = None) -> None:
        self.db_path = Path(db_path) if db_path else quran_db_path()
        if not self.db_path.exists():
            raise FileNotFoundError(f"Quran database not found: {self.db_path}")

    def _connect(self):
        return closing(sqlite3.connect(f"file:{self.db_path}?mode=ro", uri=True))

    def get_meta(self) -> dict[str, str]:
        with self._connect() as conn:
            rows = conn.execute("SELECT key, value FROM meta").fetchall()
        return dict(rows)

    def get_total_passages(self) -> int:
        with self._connect() as conn:
            row = conn.execute("SELECT COUNT(*) FROM passages").fetchone()
        return int(row[0])

    def get_surahs(self) -> list[Surah]:
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT id, name_ar, name_simple, revelation_place, verses_count FROM surahs ORDER BY id"
            ).fetchall()
        return [Surah(*r) for r in rows]

    def get_passage(self, passage_id: int) -> PassageDetail:
        with self._connect() as conn:
            row = conn.execute(
                """
                SELECT p.id, p.surah_id, s.name_ar, p.start_ayah, p.end_ayah,
                       p.juz_start, p.juz_end, p.verse_count
                FROM passages p
                JOIN surahs s ON s.id = p.surah_id
                WHERE p.id = ?
                """,
                (passage_id,),
            ).fetchone()
            if row is None:
                raise KeyError(f"Passage {passage_id} not found")

            v_rows = conn.execute(
                """
                SELECT id, surah_id, ayah_number, passage_id, tafsir_block_id, juz_number, text_uthmani
                FROM verses
                WHERE passage_id = ?
                ORDER BY ayah_number
                """,
                (passage_id,),
            ).fetchall()

            t_rows = conn.execute(
                """
                SELECT id, passage_id, surah_id, start_ayah, end_ayah, text_muyassar
                FROM tafsir_blocks
                WHERE passage_id = ?
                ORDER BY start_ayah
                """,
                (passage_id,),
            ).fetchall()

        return PassageDetail(
            id=row[0],
            surah_id=row[1],
            surah_name_ar=row[2],
            start_ayah=row[3],
            end_ayah=row[4],
            juz_start=row[5],
            juz_end=row[6],
            verse_count=row[7],
            verses=tuple(Verse(*vr) for vr in v_rows),
            tafsir_blocks=tuple(TafsirBlock(*tr) for tr in t_rows),
        )

    def get_passage_summaries(self, passage_ids: list[int]) -> list[PassageDetail]:
        """Fetch ordered PassageDetail objects for a list of passage IDs."""
        out: list[PassageDetail] = []
        for pid in passage_ids:
            try:
                out.append(self.get_passage(pid))
            except KeyError:
                continue
        return out

    def find_passage_by_surah_ayah(self, surah_id: int, ayah_number: int) -> int:
        with self._connect() as conn:
            row = conn.execute(
                "SELECT passage_id FROM verses WHERE surah_id = ? AND ayah_number = ?",
                (surah_id, ayah_number),
            ).fetchone()
        if row is None:
            raise KeyError(f"Verse {surah_id}:{ayah_number} not found")
        return int(row[0])
