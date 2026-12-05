import json
import time
from pathlib import Path
import requests

RAW_DIR = Path(r"C:\VCS Projects\Zakerni\data\raw")
RAW_DIR.mkdir(parents=True, exist_ok=True)


def get_json(url: str, session: requests.Session) -> dict:
    for attempt in range(4):
        try:
            r = session.get(url, timeout=25)
            r.raise_for_status()
            return r.json()
        except Exception as e:
            if attempt == 3:
                raise
            time.sleep(1.0 * (attempt + 1))
    raise RuntimeError(f"Failed {url}")


def main():
    s = requests.Session()
    s.headers.update({"User-Agent": "ZakerniDatasetBuilder/1.0"})

    # 1. Chapters
    chapters_path = RAW_DIR / "chapters.json"
    if not chapters_path.exists():
        data = get_json("https://api.quran.com/api/v4/chapters?language=ar", s)
        chapters_path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    print("Chapters OK")

    # 2. Tanzil Uthmani
    tanzil_path = RAW_DIR / "tanzil_uthmani.txt"
    if not tanzil_path.exists():
        r = s.get("https://tanzil.net/pub/download/index.php?quranType=uthmani&outType=txt-2&agree=true", timeout=30)
        r.raise_for_status()
        tanzil_path.write_text(r.text, encoding="utf-8")
    print("Tanzil OK")

    # 3. QuranEnc arabic_moyassar (all 114 surahs)
    qe_dir = RAW_DIR / "quranenc_moyassar"
    qe_dir.mkdir(exist_ok=True)
    for sura in range(1, 115):
        p = qe_dir / f"{sura:03d}.json"
        if not p.exists():
            data = get_json(f"https://quranenc.com/api/v1/translation/sura/arabic_moyassar/{sura}", s)
            p.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    print("QuranEnc arabic_moyassar OK (114 surahs)")

    # 4. Quran.com verses metadata + text_uthmani + ruku/page/juz
    qc_verses_dir = RAW_DIR / "qurancom_verses"
    qc_verses_dir.mkdir(exist_ok=True)
    for sura in range(1, 115):
        p = qc_verses_dir / f"{sura:03d}.json"
        if not p.exists():
            all_verses = []
            page = 1
            while True:
                data = get_json(
                    f"https://api.quran.com/api/v4/verses/by_chapter/{sura}"
                    f"?language=ar&words=false&fields=text_uthmani,text_uthmani_simple,page_number,juz_number,hizb_number,ruku_number&per_page=50&page={page}",
                    s,
                )
                all_verses.extend(data.get("verses", []))
                pag = data.get("pagination", {})
                if not pag.get("next_page"):
                    break
                page = pag["next_page"]
            p.write_text(json.dumps({"verses": all_verses}, ensure_ascii=False), encoding="utf-8")
    print("Quran.com verses OK (114 surahs)")

    # 5. Quran.com tafsir 16 (Al-Tafsir al-Muyassar) for cross-check
    qc_tafsir_dir = RAW_DIR / "qurancom_tafsir16"
    qc_tafsir_dir.mkdir(exist_ok=True)
    for sura in range(1, 115):
        p = qc_tafsir_dir / f"{sura:03d}.json"
        if not p.exists():
            all_tafsirs = []
            page = 1
            while True:
                data = get_json(
                    f"https://api.quran.com/api/v4/tafsirs/16/by_chapter/{sura}?per_page=50&page={page}",
                    s,
                )
                all_tafsirs.extend(data.get("tafsirs", []))
                pag = data.get("pagination", {})
                if not pag.get("next_page"):
                    break
                page = pag["next_page"]
            p.write_text(json.dumps({"tafsirs": all_tafsirs}, ensure_ascii=False), encoding="utf-8")
    print("Quran.com tafsir 16 OK (114 surahs)")


if __name__ == "__main__":
    main()
