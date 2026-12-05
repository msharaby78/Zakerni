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
class TafsirBlock:
    """One verbatim Al-Tafsir al-Muyassar explanation, possibly covering several verses."""

    id: int
    surah_id: int
    start_ayah: int
    end_ayah: int
    text_muyassar: str


@dataclass(frozen=True)
class VerseDetail:
    """One Quran verse and its complete, unsplit Muyassar explanation."""

    id: int
    surah_id: int
    surah_name_ar: str
    ayah_number: int
    juz_number: int
    text_uthmani: str
    tafsir_block: TafsirBlock


class QuranRepository:
    """Immutable read-only repository over assets/data/quran.db.

    Application reading state is keyed only by ``verses.id``. Ruku/passage rows
    are consulted solely by ``get_legacy_passage_start_verse_map`` to migrate a
    pre-verse saved position once; they are not reading units at runtime.
    """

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

    def get_total_verses(self) -> int:
        with self._connect() as conn:
            row = conn.execute("SELECT COUNT(*) FROM verses").fetchone()
        return int(row[0])

    def get_surahs(self) -> list[Surah]:
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT id, name_ar, name_simple, revelation_place, verses_count "
                "FROM surahs ORDER BY id"
            ).fetchall()
        return [Surah(*r) for r in rows]

    def get_verse(self, verse_id: int) -> VerseDetail:
        """Fetch exactly one verse and its whole tafsir block, without splitting it."""
        with self._connect() as conn:
            row = conn.execute(
                """
                SELECT v.id, v.surah_id, s.name_ar, v.ayah_number, v.juz_number,
                       v.text_uthmani, tb.id, tb.surah_id, tb.start_ayah,
                       tb.end_ayah, tb.text_muyassar
                FROM verses v
                JOIN surahs s ON s.id = v.surah_id
                JOIN tafsir_blocks tb ON tb.id = v.tafsir_block_id
                WHERE v.id = ?
                """,
                (verse_id,),
            ).fetchone()
        if row is None:
            raise KeyError(f"Verse {verse_id} not found")

        tafsir = TafsirBlock(
            id=row[6],
            surah_id=row[7],
            start_ayah=row[8],
            end_ayah=row[9],
            text_muyassar=row[10],
        )
        return VerseDetail(
            id=row[0],
            surah_id=row[1],
            surah_name_ar=row[2],
            ayah_number=row[3],
            juz_number=row[4],
            text_uthmani=row[5],
            tafsir_block=tafsir,
        )

    def get_verse_summaries(self, verse_ids: list[int]) -> list[VerseDetail]:
        """Fetch verse details in the same order as the provided saved verse IDs."""
        out: list[VerseDetail] = []
        for verse_id in verse_ids:
            try:
                out.append(self.get_verse(verse_id))
            except KeyError:
                continue
        return out

    def find_verse_by_surah_ayah(self, surah_id: int, ayah_number: int) -> int:
        """Return the canonical global verse position for a surah/ayah pair."""
        with self._connect() as conn:
            row = conn.execute(
                "SELECT id FROM verses WHERE surah_id = ? AND ayah_number = ?",
                (surah_id, ayah_number),
            ).fetchone()
        if row is None:
            raise KeyError(f"Verse {surah_id}:{ayah_number} not found")
        return int(row[0])

    def get_legacy_passage_start_verse_map(self) -> dict[int, int]:
        """Map old passage bookmark IDs to their first verse for a one-time migration.

        This method exists only for schema-v2 state conversion. New state stores
        and all runtime reading logic use verse IDs exclusively.
        """
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT passage_id, MIN(id) FROM verses GROUP BY passage_id ORDER BY passage_id"
            ).fetchall()
        return {int(passage_id): int(verse_id) for passage_id, verse_id in rows}
