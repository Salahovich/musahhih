"""
Download the corpora used to learn from (TRAINING) and only to score with (SCORING).

Fonts contain data learned from TRAINING, so every source there must allow that.
SCORING sources keep stricter licences (research or non-commercial only, GPL):
never learn from them, and keep `corpora/` out of any public repository.

    python tools/fetch_corpora.py
    python tools/fetch_corpora.py --fonts     only the open source fonts of the website
"""

import sys
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
RAW = ROOT / "corpora" / "raw"

GEC = "https://raw.githubusercontent.com/CAMeL-Lab/arabic-gec/master/data/"
ARETA = GEC + "areta_tags/wo_camelira/"
QALB = GEC + "gec/QALB-0.9.1-Dec03-2021-SharedTasks/"
TASHKEELA = "https://raw.githubusercontent.com/AliOsm/arabic-text-diacritization/master/dataset/"
PADT = "https://raw.githubusercontent.com/UniversalDependencies/UD_Arabic-PADT/master/"
CAMEL_MORPH = (
    "https://github.com/CAMeL-Lab/camel_morph/raw/main/official_releases/"
    "lrec-coling2024_release/databases/camel-morph-msa/camel_morph_msa_v1.0.db"
)
HADITH = "https://raw.githubusercontent.com/fawazahmed0/hadith-api/1/editions/"
EDITIONS = "https://api.alquran.cloud/v1/quran/"
WIKI = (
    "https://huggingface.co/datasets/wikimedia/wikipedia/resolve/"
    "refs%2Fconvert%2Fparquet/20231101.ar/train/0000.parquet"
)

TRAINING = {
    # Every legal vowelization of a word (CC BY 4.0, New York University Abu Dhabi)
    "camelmorph/camel_morph_msa_v1.0.db": CAMEL_MORPH,
    # Vowelized hadith books (public domain, The Unlicense)
    **{
        f"hadith/ara-{b}.json": f"{HADITH}ara-{b}.json"
        for b in "bukhari muslim abudawud tirmidhi nasai ibnmajah malik nawawi qudsi".split()
    },
    # One Arabic Wikipedia shard, to count words (CC BY-SA)
    "wiki/0000.parquet": WIKI,
}
SCORING = {
    # Real learner/native writing with a gold error label on every word
    "qalb/LICENSE.txt": QALB + "LICENSE.txt",
    "qalb/README.txt": QALB + "README.txt",
    "qalb/qalb14_train.txt": ARETA + "qalb14/qalb14_train.areta+.txt",
    "qalb/qalb14_dev.txt": ARETA + "qalb14/qalb14_dev.areta+.txt",
    "qalb/qalb14_test.txt": ARETA + "qalb14/qalb14_test.areta+.txt",
    "qalb/qalb15_L1-test.txt": ARETA + "qalb15/qalb15_L1-test.areta+.txt",
    "qalb/qalb15_L2-train.txt": ARETA + "qalb15/qalb15_train.areta+.txt",
    "qalb/qalb15_L2-dev.txt": ARETA + "qalb15/qalb15_dev.areta+.txt",
    "qalb/qalb15_L2-test.txt": ARETA + "qalb15/qalb15_L2-test.areta+.txt",
    "zaebuc/train.txt": ARETA + "zaebuc/zaebuc_train.areta+.txt",
    "zaebuc/dev.txt": ARETA + "zaebuc/zaebuc_dev.areta+.txt",
    "zaebuc/test.txt": ARETA + "zaebuc/zaebuc_test.areta+.txt",
    # Vowelized classical text (cleaned Tashkeela subset, GPL)
    "tashkeela/test.txt": TASHKEELA + "test.txt",
    # Parsed newswire: case, gender, number and part of speech
    "padt/train.conllu": PADT + "ar_padt-ud-train.conllu",
    "padt/dev.conllu": PADT + "ar_padt-ud-dev.conllu",
    "padt/test.conllu": PADT + "ar_padt-ud-test.conllu",
    # Quranic Arabic Corpus morphology
    "quran/morphology.txt": "https://raw.githubusercontent.com/mustafa0x/quran-morphology/master/quran-morphology.txt",
    # The Quran in other spellings, to test for false alarms
    **{
        f"quran/quran-{e}.json": f"{EDITIONS}quran-{e}"
        for e in ("uthmani", "uthmani-min", "simple-enhanced", "simple-min", "simple-clean")
    },
}

# Fonts under the SIL Open Font License, for tools/build_site.py
GOOGLE_FONTS = "https://raw.githubusercontent.com/google/fonts/main/ofl/"
FONTS = {
    "../fonts/ArefRuqaa-Regular.ttf": "arefruqaa/ArefRuqaa-Regular.ttf",
    "../fonts/Changa-VF.ttf": "changa/Changa%5Bwght%5D.ttf",
    "../fonts/ElMessiri-VF.ttf": "elmessiri/ElMessiri%5Bwght%5D.ttf",
    "../fonts/IBMPlexSansArabic-Bold.ttf": "ibmplexsansarabic/IBMPlexSansArabic-Bold.ttf",
    "../fonts/Lateef-Regular.ttf": "lateef/Lateef-Regular.ttf",
    "../fonts/Lemonada-VF.ttf": "lemonada/Lemonada%5Bwght%5D.ttf",
    "../fonts/MarkaziText-VF.ttf": "markazitext/MarkaziText%5Bwght%5D.ttf",
    "../fonts/Rubik-VF.ttf": "rubik/Rubik%5Bwght%5D.ttf",
    "../fonts/ScheherazadeNew-Regular.ttf": "scheherazadenew/ScheherazadeNew-Regular.ttf",
}
FONTS = {name: GOOGLE_FONTS + url for name, url in FONTS.items()}


def main() -> int:
    failed = 0
    wanted = FONTS if "--fonts" in sys.argv else {**TRAINING, **SCORING, **FONTS}
    for name, url in wanted.items():
        dest = RAW / name
        if dest.exists() and dest.stat().st_size:
            print(f"have  {name}")
            continue
        dest.parent.mkdir(parents=True, exist_ok=True)
        part = dest.with_suffix(dest.suffix + ".part")
        try:
            with urllib.request.urlopen(url, timeout=120) as r, open(part, "wb") as f:
                while chunk := r.read(1 << 20):
                    f.write(chunk)
            part.replace(dest)
            print(f"saved {name} ({dest.stat().st_size:,} bytes)")
        except OSError as e:
            failed += 1
            print(f"FAIL  {name}: {e}")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
