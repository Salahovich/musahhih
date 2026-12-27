"""
HarfBuzz automated test suite for Arabic Proof MVP + 1-to-5-Word Quran Ghost Autocomplete.
Verifies:
  1. All `و ` proofreading positive & negative cases
  2. 1-word, 2-word, and 3-word Quran triggers suggesting up to 5 vowelized words
  3. Stopword protection (everyday words like `من `, `في `, `الله ` do NOT trigger)
  4. Ghost disappearance & mid-sentence guards
  5. Exact GPOS (x_advance, x_offset, y_offset) coordinate equality across full 5-word suggestions
  6. Independent CSS feature toggles (`calt` vs `liga`)
"""

import sys
from pathlib import Path
import uharfbuzz as hb

from build_mvp import shape_logical_glyphs

sys.stdout.reconfigure(encoding="utf-8")

BASE_FONT_PATH = Path("fonts/IBMPlexSansArabic-Regular.ttf")
BUILT_FONT_PATH = Path("dist/ArabicProofMVP.ttf")


def load_hb_font(path: Path) -> hb.Font:
    return hb.Font(hb.Face(hb.Blob(path.read_bytes())))


def shape_detailed(font: hb.Font, text: str, features: dict | None = None):
    """Return list of (glyph_name, x_advance, x_offset, y_offset) in logical order."""
    buf = hb.Buffer()
    buf.add_str(text)
    buf.guess_segment_properties()
    hb.shape(font, buf, features or {})
    items = [
        (font.glyph_to_string(i.codepoint), p.x_advance, p.x_offset, p.y_offset)
        for i, p in zip(buf.glyph_infos, buf.glyph_positions)
    ]
    if buf.direction == "rtl":
        items.reverse()
    return items


def shape_names(font: hb.Font, text: str, features: dict | None = None) -> list[str]:
    return [name for name, *_ in shape_detailed(font, text, features)]


def main():
    base_hb = load_hb_font(BASE_FONT_PATH)
    built_hb = load_hb_font(BUILT_FONT_PATH)

    passed = 0
    total = 0

    def check(ok: bool, label: str, detail: str = ""):
        nonlocal passed, total
        total += 1
        status = "PASS" if ok else "FAIL"
        if ok:
            passed += 1
        print(f"[{status}] {label}")
        if detail and not ok:
            print(f"       {detail}")

    print("=== 1. Proofreading MVP (`و ` rule) ===")
    waw_cases = [
        ("و كتب", 1, "Start of line: و كتب"),
        ("ذهب و عاد", 1, "Mid-sentence: ذهب و عاد"),
        ("و لكن و من", 2, "Multiple: و لكن و من"),
        ("وَ كتب", 1, "With fatha tashkeel: وَ كتب"),
        ("(و كتب)", 1, "After parenthesis: (و كتب)"),
        ("و لا", 1, "Followed by لا ligature: و لا"),
        ("هو كتب", 0, "Ignore joined waw: هو كتب"),
        ("أو كتب", 0, "Ignore isolated waw at word end: أو كتب"),
        ("ذو علم", 0, "Ignore isolated waw at word end: ذو علم"),
        ("عدو قديم", 0, "Ignore isolated waw at word end: عدو قديم"),
        ("يدعو الناس", 0, "Ignore verb ending in waw: يدعو الناس"),
        ("وكتب", 0, "Correct Arabic: وكتب"),
        ("و.", 0, "Waw + period: و."),
        ("و hello", 0, "Waw + Latin: و hello"),
    ]
    for text, expected, label in waw_cases:
        glyphs = shape_names(built_hb, text)
        ok = glyphs.count("uni0648.warn") == expected and glyphs.count("space.warn") == expected
        check(ok, label, f"glyphs={glyphs}")

    print("\n=== 2. 1-Word & Multi-Word Quran Autocomplete (Up to 5 Words + Tashkeel) ===")
    quran_cases = [
        # 1-word triggers -> immediate up to 5-word suggestion!
        ("بسم ", "اللَّهِ الرَّحْمَٰنِ الرَّحِيمِ", "1-word `بسم ` -> 3 words"),
        ("الحمد ", "لِلَّهِ رَبِّ الْعَالَمِينَ", "1-word `الحمد ` -> 3 words"),
        ("مالك ", "يَوْمِ الدِّينِ", "1-word `مالك ` -> 2 words"),
        ("إياك ", "نَعْبُدُ وَإِيَّاكَ نَسْتَعِينُ", "1-word `إياك ` -> 3 words"),
        ("اياك ", "نَعْبُدُ وَإِيَّاكَ نَسْتَعِينُ", "1-word bare-alif `اياك ` -> 3 words"),
        ("اهدنا ", "الصِّرَاطَ الْمُسْتَقِيمَ", "1-word `اهدنا ` -> 2 words"),
        ("صراط ", "الَّذِينَ أَنْعَمْتَ عَلَيْهِمْ غَيْرِ الْمَغْضُوبِ", "1-word `صراط ` -> 5 words!"),
        ("تبت ", "يَدَا أَبِي لَهَبٍ وَتَبَّ", "1-word `تبت ` -> 4 words"),
        # Progressive narrowing as you keep typing!
        ("بسم الله ", "الرَّحْمَٰنِ الرَّحِيمِ", "2-word `بسم الله ` -> 2 words"),
        ("بسم الله الرحمن ", "الرَّحِيمِ", "3-word `بسم الله الرحمن ` -> 1 word"),
        ("بِسْمِ ", "اللَّهِ الرَّحْمَٰنِ الرَّحِيمِ", "1-word typed WITH tashkeel `بِسْمِ ` -> 3 words"),
        ("الله لا ", "إِلَٰهَ إِلَّا هُوَ الْحَيُّ الْقَيُّومُ", "2-word `الله لا ` -> 5 words!"),
        ("قل هو ", "اللَّهُ أَحَدٌ", "2-word `قل هو ` -> 2 words"),
        ("قل أعوذ ", "بِرَبِّ", "2-word shared prefix `قل أعوذ ` -> longest common `بِرَبِّ`"),
        ("لم يلد ", "وَلَمْ يُولَدْ", "2-word `لم يلد ` -> 2 words"),
    ]
    for typed, expected_phrase, label in quran_cases:
        actual_glyphs = shape_names(built_hb, typed)
        ghost_only = [g[:-6] for g in actual_glyphs if g.endswith(".ghost")]
        expected_glyphs = shape_logical_glyphs(
            base_hb, expected_phrase, features={"rlig": False}, keep_only_lam_alef=True
        )
        check(
            ghost_only == expected_glyphs,
            label,
            f"expected={expected_glyphs}\n       got={ghost_only}",
        )

    print("\n=== 3. Stopword & Disappearance Guards ===")
    guard_cases = [
        ("من ", "Generic stopword `من ` -> NO ghost"),
        ("في ", "Generic stopword `في ` -> NO ghost"),
        ("على ", "Generic stopword `على ` -> NO ghost"),
        ("الله ", "Generic stopword `الله ` -> NO ghost"),
        ("قل ", "Generic/ambiguous stopword `قل ` -> NO ghost"),
        ("بسم", "No trailing space yet -> NO ghost"),
        ("بسم ا", "User started typing next letter -> ghost vanishes"),
        ("بسم الله الرحمن الرحيم", "Complete ayah -> zero ghost glyphs in middle"),
    ]
    for typed, label in guard_cases:
        glyphs = shape_names(built_hb, typed)
        has_ghost = any(g.endswith(".ghost") for g in glyphs)
        check(not has_ghost, label, f"unexpected ghost in {glyphs}")

    print("\n=== 4. Exact 5-Word GPOS Tashkeel Coordinate Verification ===")
    for trigger, expected_5w, base_feats in [
        ("صراط ", "الَّذِينَ أَنْعَمْتَ عَلَيْهِمْ غَيْرِ الْمَغْضُوبِ", {"rlig": False}),
        ("الله لا ", "إِلَٰهَ إِلَّا هُوَ الْحَيُّ الْقَيُّومُ", None),
    ]:
        base_detail = shape_detailed(base_hb, expected_5w, base_feats)
        built_detail = shape_detailed(built_hb, trigger)
        ghost_detail = [
            (g[:-6], adv, dx, dy) for g, adv, dx, dy in built_detail if g.endswith(".ghost")
        ]
        check(
            ghost_detail == base_detail,
            f"GPOS 5-word exact match: `{trigger}` -> `{expected_5w}`",
            f"base ={base_detail}\n       ghost={ghost_detail}",
        )

    base_wa = shape_detailed(base_hb, "وَ")[1][1:]
    built_wa = shape_detailed(built_hb, "وَ كتب")[1][1:]
    check(built_wa == base_wa, "GPOS exact match: fatha preserved on `uni0648.warn` in `وَ كتب`")

    print("\n=== 5. Independent CSS Feature Toggles (`calt` vs `liga`) ===")
    check(not any(g.endswith(".ghost") for g in shape_names(built_hb, "بسم ", {"liga": False})), "`liga: 0` disables Quran autocomplete")
    check("uni0648.warn" in shape_names(built_hb, "و كتب", {"liga": False}), "`liga: 0` keeps `و ` proofreading ON")
    check("uni0648.warn" not in shape_names(built_hb, "و كتب", {"calt": False}), "`calt: 0` disables `و ` proofreading")
    check(any(g.endswith(".ghost") for g in shape_names(built_hb, "بسم ", {"calt": False})), "`calt: 0` keeps Quran autocomplete ON")

    print(f"\nResult: {passed}/{total} tests passed.")
    if passed != total:
        sys.exit(1)


if __name__ == "__main__":
    main()
