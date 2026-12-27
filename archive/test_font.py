"""
Comprehensive HarfBuzz test suite & latency benchmark for Arabic Proof v2:
  1. All 11 Generalized Official Arabic Orthography Laws (zero word lists!)
  2. Official Closed Textbook Sets (10 Hamza-Wasl nouns, omitted alif, preposition merges)
  3. Category 2 Proclitics (`و، ف، ب، ك، ل`), Spacing & Punctuation Laws
  4. Complete 114-Surah Quran Ghost Autocomplete (tested across early, middle & late surahs!)
     + Exact 5-word GPOS tashkeel coordinate verification
  5. Shaping Latency Benchmark (ms per sentence)
"""

import sys
import time
from pathlib import Path
import uharfbuzz as hb

sys.stdout.reconfigure(encoding="utf-8")

BASE_FONT_PATH = Path("fonts/IBMPlexSansArabic-Regular.ttf")
BUILT_FONT_PATH = Path("dist/ArabicProof.ttf")


def load_hb_font(path: Path) -> hb.Font:
    return hb.Font(hb.Face(hb.Blob(path.read_bytes())))


def shape_detailed(font: hb.Font, text: str, features: dict | None = None):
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


def has_suffix(glyphs: list[str], suffix: str) -> bool:
    return any(g.endswith(suffix) for g in glyphs)


def main():
    base_hb = load_hb_font(BASE_FONT_PATH)
    built_hb = load_hb_font(BUILT_FONT_PATH)

    # Note: `post` format 3.0 omits glyph name strings in the binary TTF, so HarfBuzz
    # returns `gidNNNN`. We inspect glyph names via fontTools' GlyphOrder for `.err`/`.warn`/`.ghost`
    # OR load the glyph order map directly! Wait: let's check both!
    from fontTools.ttLib import TTFont
    built_tt = TTFont(BUILT_FONT_PATH)
    colr = built_tt["COLR"].ColorLayers
    gdef_cd = built_tt["GDEF"].table.GlyphClassDef.classDefs

    # Map glyph ID -> category based on COLR palette slot!
    #   slot 0 = .err (Red), slot 1 = .warn (Amber), slot 2 = .ghost (Quran)
    gid_cat: dict[int, str] = {}
    gid_to_base_gid: dict[int, int] = {}
    for gname, layers in colr.items():
        gid = built_tt.getGlyphID(gname)
        slots = [lr.colorID for lr in layers]
        if 0 in slots:
            gid_cat[gid] = "err"
        elif 1 in slots:
            gid_cat[gid] = "warn"
        elif 2 in slots:
            gid_cat[gid] = "ghost"
            gid_to_base_gid[gid] = built_tt.getGlyphID(layers[0].name)

    # Empty `space.ghost` has no COLR layer; detect by advanceWidth matching space & GID in ghost range
    base_tt = TTFont(BASE_FONT_PATH)
    base_glyph_count = len(base_tt.getGlyphOrder())
    space_adv = built_tt["hmtx"]["space"][0]

    def shape_gids(font: hb.Font, text: str, features: dict | None = None):
        buf = hb.Buffer()
        buf.add_str(text)
        buf.guess_segment_properties()
        hb.shape(font, buf, features or {})
        items = [
            (i.codepoint, p.x_advance, p.x_offset, p.y_offset)
            for i, p in zip(buf.glyph_infos, buf.glyph_positions)
        ]
        if buf.direction == "rtl":
            items.reverse()
        return items

    def cats_in(text: str, features: dict | None = None) -> set[str]:
        return {gid_cat[gid] for gid, *_ in shape_gids(built_hb, text, features) if gid in gid_cat}

    passed = 0
    total = 0

    def check(ok: bool, label: str, detail: str = ""):
        nonlocal passed, total
        total += 1
        if ok:
            passed += 1
            print(f"[PASS] {label}")
        else:
            print(f"[FAIL] {label}")
            if detail:
                print(f"       {detail}")

    print("=== 1. Generalized Official Arabic Orthography Laws (Cat-1 Red) ===")
    law_flag_cases = [
        # Law 1: Ta Marbuta mid-word
        ("مدرسةنا كبيرة", "Law 1 (ة mid-word): مدرسةنا"),
        ("رأيت شجرةاً", "Law 1 (ة + alif): شجرةاً"),
        ("فكرةك رائعة", "Law 1 (ة + suffix): فكرةك"),
        # Law 2: Alif Maqsura mid-word
        ("مستشفىنا قريب", "Law 2 (ى mid-word): مستشفىنا"),
        ("اللغة العربىة", "Law 2 (ى instead of ي mid-word): العربىة"),
        ("كتاب كبىر", "Law 2 (ى instead of ي mid-word): كبىر"),
        ("نظرت إلىك", "Law 2 (ى + suffix): إلىك"),
        # Law 3: Alif Layyinah after ي
        ("هذه الدنيى", "Law 3 (ي+ى): الدنيى"),
        ("أهم القضايى", "Law 3 (ي+ى): القضايى"),
        ("مجموعة هدايى", "Law 3 (ي+ى): هدايى"),
        # Law 4: Tanween-Fath forbidden Alif
        ("مساءاً جميلاً", "Law 4 (ا+ء+ا): مساءاً"),
        ("بناءا على ذلك", "Law 4 (ا+ء+ا unvowelized): بناءا"),
        ("رأيت سماءاً", "Law 4 (ا+ء+ا): سماءاً"),
        ("كان خطأاً كبيراً", "Law 4 (أ+ا): خطأاً"),
        ("مبدأا مهماً", "Law 4 (أ+ا): مبدأا"),
        # Law 5: Tanween after connectable + ء
        ("لا أعرف شيءاً", "Law 5 (connectable+ء+ا): شيءاً"),
        ("حمل عبءاً ثقيلاً", "Law 5 (connectable+ء+ا): عبءاً"),
        ("شعرت دفءاً", "Law 5 (connectable+ء+ا): دفءاً"),
        ("سار بطيءاً", "Law 5 (connectable+ء+ا): بطيءاً"),
        # Law 6: Terminal Hamza after long vowel
        ("كوب مليئ", "Law 6 (ي+ئ): مليئ"),
        ("عمل بطيئ", "Law 6 (ي+ئ): بطيئ"),
        ("هناك ضوئ", "Law 6 (و+ئ): ضوئ"),
        ("في هدوئ", "Law 6 (و+ئ): هدوئ"),
        ("تحت سمائ صافية", "Law 6 (ا+ئ): سمائ"),
        ("بناأ جديد", "Law 6 (ا+أ): بناأ"),
        # Law 7: Vowelized Medial Hamza (Strength of Vowels)
        ("هذِهِ فِأَةٌ", "Law 7 (kasra + أ): فِأَةٌ"),
        ("سُأِلَ الطالب", "Law 7 (أ + kasra): سُأِلَ"),
        ("رَؤِيسُ القسم", "Law 7 (ؤ + kasra): رَؤِيسُ"),
        ("مُأْمِنٌ صادق", "Law 7 (damma + أ + sukun): مُأْمِنٌ"),
        ("مَسْأُولٌ عن العمل", "Law 7 (sukun + أ + damma): مَسْأُولٌ"),
        # Law 8: Hamza Below (`إ`) mid-root
        ("سإل الطالب", "Law 8 (إ mid-root): سإل"),
        ("مسإلة صعبة", "Law 8 (إ mid-root): مسإلة"),
        ("رإيس الفريق", "Law 8 (إ mid-root): رإيس"),
        # Law 9: Three consecutive Lams (`للل`)
        ("ذهبت للليل", "Law 9 (للل): للليل"),
        ("حب لللغة", "Law 9 (للل): لللغة"),
        ("وقت لللعب", "Law 9 (للل): لللعب"),
        # Law 10: Form VIII & X Hamza Wasl prefixes
        ("إستخدام الخط", "Law 10 (إستـ): إستخدام"),
        ("الإستخدام السهل", "Law 10 (الإستـ): الإستخدام"),
        ("بإستخدام الخط", "Law 10 (بإستـ): بإستخدام"),
        ("إحترام الآخرين", "Law 10 (إحتـ ت+ر lig): إحترام"),
        ("إلتزام كامل", "Law 10 (إلتـ ت+ز lig): إلتزام"),
        ("إضطرار شديد", "Law 10 (إضطـ): إضطرار"),
        ("إصطدام قوي", "Law 10 (إصطـ): إصطدام"),
        ("إزدهار اقتصادي", "Law 10 (إزدـ): إزدهار"),
        ("إنقسام واضح", "Law 10 (إنقـ): إنقسام"),
        ("إنفجار ضخم", "Law 10 (إنفـ): إنفجار"),
        # Official Closed Sets
        ("إسم الطالب", "Closed Set (10 nouns): إسم"),
        ("هاذا لاكن ذالك", "Closed Set (omitted alif): هاذا / لاكن / ذالك"),
        ("انشاء الله", "Closed Set: انشاء الله"),
        ("عن ما تتحدث", "Closed Set (preposition merge): عن ما"),
        ("من ما يسبب", "Closed Set (preposition merge): من ما"),
        ("لأن لا يحدث", "Closed Set (particle merge): لأن لا"),
    ]
    for text, label in law_flag_cases:
        c = cats_in(text)
        check("err" in c, f"Flag: {label}", f"cats={c}")

    law_clean_cases = [
        ("مدرستنا كبيرة وشجرةً جميلة", "Clean Law 1: مدرستنا / شجرةً"),
        ("مستشفانا قريب واللغة العربية كبيرة", "Clean Law 2: مستشفانا / العربية"),
        ("يحيى طالب في الدنيا وقضايا مهمة", "Clean Law 3: يحيى exception + دنيا / قضايا"),
        ("مساءً جميلاً وسماءان وبناءان وخطأً", "Clean Law 4: مساءً / سماءان / بناءان / خطأً"),
        ("شيئاً وجزءاً وبدءاً وضوءاً وهدوءاً", "Clean Law 5: شيئاً + non-connectable جزءاً/ضوءاً"),
        ("مليء وبطيء وضوء وسماء وسماؤه", "Clean Law 6: مليء / ضوء / سماء / medial سماؤه"),
        ("فِئَةٌ وسُئِلَ ورَئِيسٌ ومُؤْمِنٌ ومَسْؤُولٌ وسَأَلَ", "Clean Law 7: all valid vowelized medial hamzas"),
        ("إنسان وإن فإن بإذن كإنسان لإنسان الإسلام والإسلام أإله", "Clean Law 8: all valid proclitics before إ"),
        ("لليل وللغة وللعب", "Clean Law 9: two lams valid"),
        ("استخدام وإنتاج وإسترليني وإستونيا والإستراتيجية وإمتاع والإفتاء وإنقاذ وإنفاق وإنكار وإنعاش", "Clean Law 10: all Form IV & loanword exceptions"),
        ("اسم وابن وهذا ولكن وإن شاء الله وعما ومما وفيما ولئلا", "Clean Closed Sets"),
    ]
    for text, label in law_clean_cases:
        c = cats_in(text)
        check("err" not in c, f"Clean: {label}", f"unexpected err in {c}")

    print("\n=== 2. Category 2 — Proclitics, Spacing & Punctuation Laws (Amber) ===")
    cat2_flag = [
        ("و كتب الدرس", "Law 11 (`و `): و كتب"),
        ("ف ذهب سريعاً", "Law 11 (`ف `): ف ذهب"),
        ("ب القلم", "Law 11 (`ب `): ب القلم"),
        ("ك الشمس", "Law 11 (`ك `): ك الشمس"),
        ("ل العلم نور", "Law 11 (`ل `): ل العلم"),
        ("مرحبا ؟", "Space before ؟"),
        ("مرحبا،كيف حالك", "Missing space after ،"),
        ("كيف حالك?", "English ? after Arabic"),
        ("أحمد,علي", "English , in Arabic"),
        ("كتب  الدرس", "Double space"),
        ("ماشاء الله", "Joined: ماشاء الله"),
    ]
    for text, label in cat2_flag:
        c = cats_in(text)
        check("warn" in c, f"Flag: {label}", f"cats={c}")

    cat2_clean = [
        ("أو كتب وصف جديد وكتب درساً وملك عادل وقال أحمد", "Clean Law 11: words ending in و/ف/ب/ك/ل"),
        ("مرحبا، كيف حالك؟ hello, world? 1,000.", "Clean punctuation (Arabic & English)"),
    ]
    for text, label in cat2_clean:
        c = cats_in(text)
        check("warn" not in c, f"Clean: {label}", f"unexpected warn in {c}")

    print("\n=== 3. Complete 114-Surah Quran Autocomplete + Exact 5-Word GPOS ===")
    quran_spans = [
        # Across the FULL 6,236-ayat Quran, `بسم ` shares `اللَّهِ` across 1:1, 11:41, and 27:30!
        ("بسم ", "اللَّهِ", None, "Surah 1/11/27 shared 1-word `بسم ` -> اللَّهِ"),
        ("بسم الله الرحمن ", "الرَّحِيمِ", None, "Surah 1 (Al-Fatihah 1:1)"),
        ("صراط الذين ", "أَنْعَمْتَ عَلَيْهِمْ غَيْرِ الْمَغْضُوبِ عَلَيْهِمْ", {"rlig": False}, "Surah 1 (Al-Fatihah 1:7, 5 words)"),
        ("الحي القيوم ", "لَا تَأْخُذُهُ سِنَةٌ وَلَا نَوْمٌ", None, "Surah 2 (Ayat al-Kursi 2:255, 5 words)"),
        ("تبارك الذي بيده ", "الْمُلْكُ وَهُوَ عَلَىٰ كُلِّ شَيْءٍ", {"rlig": False}, "Surah 67 (Al-Mulk 67:1, 5 words)"),
        ("سلام هي حتى ", "مَطْلَعِ الْفَجْرِ", None, "Surah 97 (Al-Qadr 97:5)"),
        ("قل هو الله ", "أَحَدٌ", None, "Surah 112 (Al-Ikhlas 112:1)"),
    ]
    for trigger, expected_phrase, base_feats, label in quran_spans:
        built_items = shape_gids(built_hb, trigger)
        # Filter to ghost glyphs (and internal ghost spaces between ghost glyphs)
        first_ghost_idx = next((idx for idx, (gid, *_) in enumerate(built_items) if gid_cat.get(gid) == "ghost"), None)
        if first_ghost_idx is None:
            check(False, f"Quran {label}", f"no ghost glyphs produced for {trigger!r}")
            continue

        ghost_slice = built_items[first_ghost_idx:]
        mapped_ghost = []
        for gid, adv, dx, dy in ghost_slice:
            if gid in gid_to_base_gid:
                mapped_ghost.append((gid_to_base_gid[gid], adv, dx, dy))
            elif adv == space_adv and gid >= base_glyph_count:
                # `space.ghost` -> maps to base `space` GID
                mapped_ghost.append((base_tt.getGlyphID("space"), adv, dx, dy))
            else:
                mapped_ghost.append((gid, adv, dx, dy))

        base_items = shape_gids(base_hb, expected_phrase, base_feats)
        check(
            mapped_ghost == base_items,
            f"Quran exact 5-word GPOS: {label} (`{trigger}`)",
            f"base ={base_items[:10]}\n       ghost={mapped_ghost[:10]}",
        )

    # Disappearance, stopword & word-boundary safety checks
    check("ghost" not in cats_in("من "), "Stopword `من ` -> no ghost")
    check("ghost" not in cats_in("إله إلا هو "), "Word-boundary guard: `إله إلا هو ` must NOT false-match `له إلا هو`")
    check("ghost" not in cats_in("إنا أنزلناه في ليلة "), "Ambiguous across Surah 44:3 & 97:1 -> no wrong guess")
    check("ghost" not in cats_in("بسم الله الرحمن الرحيم"), "Complete ayah -> no ghost in middle")
    check("ghost" not in cats_in("بسم ا"), "Started typing next word -> ghost vanishes")
    check("ghost" not in cats_in("بسم ", {"liga": False}), "`liga: 0` disables Quran autocomplete")
    check("err" not in cats_in("مدرسةنا", {"calt": False}), "`calt: 0` disables orthography laws")

    print("\n=== 4. HarfBuzz Shaping Latency Benchmark ===")
    # Benchmark 100 normal Arabic paragraphs + 100 trailing-space Quran triggers
    sample_para = "إن استخدام اللغة العربية السليمة يساعد الكاتب على التعبير بدقة ووضوح، ولا يحتاج إلى أدوات خارجية."
    t_start = time.perf_counter()
    for _ in range(100):
        shape_gids(built_hb, sample_para)
    ms_para = (time.perf_counter() - t_start) * 1000 / 100

    t_start = time.perf_counter()
    for _ in range(100):
        shape_gids(built_hb, "تبارك الذي بيده ")
    ms_quran = (time.perf_counter() - t_start) * 1000 / 100

    print(f"Normal 95-char Arabic paragraph : {ms_para:.3f} ms/run")
    print(f"Whole-Quran trailing-space match: {ms_quran:.3f} ms/run")
    check(ms_para < 10.0 and ms_quran < 15.0, "Shaping latency fast (<10ms para, <15ms whole-Quran match)")

    print(f"\nResult: {passed}/{total} tests passed.")
    if passed != total:
        sys.exit(1)


if __name__ == "__main__":
    main()
