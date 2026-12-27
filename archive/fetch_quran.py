"""
Fetch the complete verified Tanzil `quran-simple` text (all 114 surahs, 6,236 ayat)
from api.alquran.cloud and save locally to `data/quran_full.json`.
"""

import json
import sys
import urllib.request
from pathlib import Path

sys.stdout.reconfigure(encoding="utf-8")

URL = "https://api.alquran.cloud/v1/quran/quran-simple"
BASMALAH_PREFIX = "بِسْمِ اللَّهِ الرَّحْمَٰنِ الرَّحِيمِ "


def main():
    Path("data").mkdir(exist_ok=True)
    print(f"Downloading full verified Tanzil quran-simple from {URL} ...")
    req = urllib.request.Request(URL, headers={"User-Agent": "ArabicProofFont/1.0"})
    with urllib.request.urlopen(req, timeout=60) as resp:
        raw = json.loads(resp.read().decode("utf-8"))

    verses = []
    for surah in raw["data"]["surahs"]:
        s_num = surah["number"]
        s_name = surah["name"]
        for ayah in surah["ayahs"]:
            txt = ayah["text"].lstrip("\ufeff").strip()
            # Tanzil prepends Basmalah to ayah 1 of surahs > 1 (except Surah 9)
            if s_num > 1 and s_num != 9 and ayah["numberInSurah"] == 1 and txt.startswith(BASMALAH_PREFIX):
                txt = txt[len(BASMALAH_PREFIX) :].strip()
            verses.append(
                {
                    "surah": s_num,
                    "surah_name": s_name,
                    "ayah": ayah["numberInSurah"],
                    "text": txt,
                }
            )

    out = {
        "source": "Tanzil quran-simple (complete 114 surahs) via api.alquran.cloud",
        "surah_count": len(raw["data"]["surahs"]),
        "ayah_count": len(verses),
        "verses": verses,
    }
    out_path = Path("data/quran_full.json")
    out_path.write_text(json.dumps(out, ensure_ascii=False), encoding="utf-8")
    print(
        f"Saved {out['surah_count']} surahs / {out['ayah_count']} ayat "
        f"to {out_path} ({out_path.stat().st_size:,} bytes)"
    )


if __name__ == "__main__":
    main()
