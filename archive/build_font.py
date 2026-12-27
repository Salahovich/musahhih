"""
Arabic Proof v2 — Law-First Official Arabic Orthography + Whole-Quran Autocomplete
===================================================================================
Compiles TWO zero-JS OpenType engines into IBM Plex Sans Arabic:

1. `calt` (ON by default) — Official Arabic Orthography Engine (Law-First, No Ad-Hoc Word Lists):
   Category 1 (Red underline, CPAL slot 0) — 10 Generalized Official Laws + 3 Closed Textbook Sets:
     • Law 1:  Ta Marbuta (`ة`) forbidden mid-word (`ة` + Arabic letter -> `مدرسةنا`, `شجرةاً`)
     • Law 2:  Alif Maqsura (`ى`) forbidden mid-word (`ى` + Arabic letter -> `مستشفىنا`, `العربىة`)
     • Law 3:  Alif Layyinah after `ي` in 4+ letter words (`دنيى`, `قضايى` -> `ا`, exc. `يحيى`)
     • Law 4:  Tanween-Fath forbidden Alif (`سماءاً`, `مساءا`, `خطأاً`, ignoring dual `سماءان`)
     • Law 5:  Tanween after connectable letter + `ء` (`شيءاً`, `عبءاً`, `دفءاً` -> `ئاً`)
     • Law 6:  Terminal Hamza after long vowel (`مليئ`, `ضوئ`, `سمائ`, `سماؤ`, `سماأ` -> `ء`)
     • Law 7:  Vowelized Medial Hamza — Strength of Vowels (قاعدة أقوى الحركات: Kasra > Damma > Fatha)
     • Law 8:  Hamza Below (`إ`) forbidden mid-root (allowed only at start or after proclitics/ال)
     • Law 9:  Three consecutive Lams (`للل`) forbidden (`للليل`, `لللغة`, `لللعب`)
     • Law 10: Form VIII & X Hamza Wasl prefixes (22 patterns × 3 forms + ligatures + allowlists)
     • Official Closed Sets: 10 Hamza-Wasl Nouns, Omitted-Alif particles, Preposition merges

   Category 2 (Amber underline, CPAL slot 1) — Official Spacing, Proclitics & Punctuation Laws:
     • Law 11: All 5 single-letter proclitics (`و، ف، ب، ك، ل`) cannot have a space after them
     • Space before punctuation (` ،`, ` ؟`, ` ؛`, ` !`, ` .`, ` :`)
     • Missing space after Arabic punctuation (`،`, `؛`, `؟`, `!`)
     • English punctuation (`?`, `,`, `;`) adjacent to Arabic letters
     • Double spaces between Arabic words + joined vocative/phrase spacing

2. `liga` (ON by default) — COMPLETE QURAN (114 Surahs / 6,236 Ayat) Ghost Autocomplete:
   • ~50,000 triggers (1-word, 2-word, 3-word) suggesting up to 5 vowelized words ahead
     in semi-transparent RGBA ghost text (CPAL slot 2) with exact GPOS tashkeel anchors!
   • Uses a Base-210 Radix OpenType Compiler (direct `otTables` + Type 7 Extension subtables)
     to encode ~44,000 unique 5-word Quran continuations in ONLY ~220 GSUB lookups!

Outputs:
  dist/arabic_laws.fea    <- human-readable `.fea` for all official Arabic orthography laws
  dist/ArabicProof.ttf    <- installable desktop font ("Arabic Proof")
  dist/ArabicProof.woff2  <- compressed web font
"""

import copy
import json
import math
import re
import time
from collections import defaultdict
from pathlib import Path

import uharfbuzz as hb
from fontTools.colorLib.builder import buildCOLR, buildCPAL
from fontTools.feaLib.builder import addOpenTypeFeaturesFromString
from fontTools.pens.ttGlyphPen import TTGlyphPen
from fontTools.ttLib import TTFont
from fontTools.ttLib.tables import otTables
from fontTools.ttLib.tables._g_l_y_f import Glyph, GlyphComponent

BASE_FONT_PATH = Path("fonts/IBMPlexSansArabic-Regular.ttf")
RULES_PATH = Path("data/rules.json")
QURAN_DATA_PATH = Path("data/quran_full.json")
DIST_DIR = Path("dist")
DIST_DIR.mkdir(exist_ok=True)

UNDERLINE_Y_BOTTOM = -330
UNDERLINE_Y_TOP = -265
UNDERLINE_OVERLAP = 20

# CPAL Palettes (3 semantic slots):
#   slot 0: Category 1 — Official Spelling & Hamza Laws (Red)
#   slot 1: Category 2 — Official Spacing, Proclitics & Punctuation Laws (Amber)
#   slot 2: Whole-Quran Ghost Autocomplete (RGBA semi-transparent)
PALETTES = [
    [(0.898, 0.282, 0.302, 1.0), (0.961, 0.620, 0.043, 1.0), (0.580, 0.639, 0.722, 0.48)],
    [(0.937, 0.267, 0.267, 1.0), (0.918, 0.702, 0.031, 1.0), (0.180, 0.780, 0.480, 0.55)],
    [(0.863, 0.149, 0.149, 1.0), (0.976, 0.451, 0.086, 1.0), (0.376, 0.647, 0.980, 0.55)],
]

MAX_SUGGESTION_WORDS = 5

GENERIC_1WORD_STOPWORDS = {
    "من", "في", "على", "إلى", "الى", "عن", "مع", "ما", "لا", "لم", "لن",
    "إن", "ان", "أن", "أو", "او", "ثم", "بل", "قد", "هل", "إذ", "إذا", "اذا",
    "هو", "هي", "هم", "هن", "أنت", "انت", "أنا", "انا", "نحن",
    "هذا", "هذه", "ذلك", "تلك", "الذي", "التي", "الذين",
    "له", "لها", "لهم", "به", "بها", "بهم", "فيه", "فيها", "فيهم",
    "عليه", "عليها", "عليهم", "منه", "منها", "منهم", "إليه", "إليهم",
    "كان", "كانت", "كانوا", "قال", "قالوا", "قل", "كل", "غير", "ولا", "وما",
    "ومن", "وفي", "وعلى", "وإن", "وأن", "فإن", "بما", "مما", "عما", "كما",
    "الله", "لله", "رب", "يوم", "بين", "بعد", "قبل", "عند", "تحت", "فوق",
    "شيء", "أحد", "احد", "ناس", "الناس", "الأرض", "الارض", "السماء", "الدنيا",
    "يا", "أيها", "ايها", "لك", "لكم", "لنا", "لي", "بكم", "عليكم", "إلا", "الا",
    "وهو", "وهم", "فلا", "فما", "ألا", "ولم", "ولن", "وقد", "فقد",
}

# Dual-joining (connectable to the left) Arabic letters for Law 5 (`@CONNECTABLE + ء + ا`)
CONNECTABLE_ARABIC_CHARS = "بتثجحخسشصضطظعغفقكلمنهيئ"

TASHKEEL_RE = re.compile(r"[\u064B-\u065F\u0670\u06D6-\u06ED]")

LAM_ALEF_PAIRS = {
    ("uniFEDF", "uniFE82"): "uniFEF5",
    ("uniFEE0", "uniFE82"): "uniFEF6",
    ("uniFEDF", "uniFE84"): "uniFEF7",
    ("uniFEE0", "uniFE84"): "uniFEF8",
    ("uniFEDF", "uniFE88"): "uniFEF9",
    ("uniFEE0", "uniFE88"): "uniFEFA",
    ("uniFEDF", "uniFE8E"): "uniFEFB",
    ("uniFEE0", "uniFE8E"): "uniFEFC",
}


def strip_tashkeel(text: str) -> str:
    return TASHKEEL_RE.sub("", text)


def strip_hamza_alef(text: str) -> str:
    return text.replace("أ", "ا").replace("إ", "ا").replace("آ", "ا")


# ---------------------------------------------------------------------------
# STEP 1: HarfBuzz Shaping Helpers
# ---------------------------------------------------------------------------
def make_hb_font(font_path: Path) -> hb.Font:
    return hb.Font(hb.Face(hb.Blob(font_path.read_bytes())))


def shape_logical_glyphs(
    hb_font: hb.Font,
    text: str,
    features: dict | None = None,
    keep_only_lam_alef: bool = False,
) -> list[str]:
    buf = hb.Buffer()
    buf.add_str(text)
    buf.guess_segment_properties()
    hb.shape(hb_font, buf, features or {})
    names = [hb_font.glyph_to_string(info.codepoint) for info in buf.glyph_infos]
    if buf.direction == "rtl":
        names.reverse()

    if not keep_only_lam_alef:
        return names

    out: list[str] = []
    i = 0
    while i < len(names):
        if names[i] in ("uniFEDF", "uniFEE0"):
            j = i + 1
            between_marks = []
            while j < len(names) and len(names[j]) >= 7 and names[j].startswith(
                ("uni064B", "uni064C", "uni064D", "uni064E", "uni064F",
                 "uni0650", "uni0651", "uni0652", "uni0653", "uni0670")
            ):
                between_marks.append(names[j])
                j += 1
            if j < len(names) and (names[i], names[j]) in LAM_ALEF_PAIRS:
                out.append(LAM_ALEF_PAIRS[(names[i], names[j])])
                out.extend(between_marks)
                i = j + 1
                continue
        out.append(names[i])
        i += 1
    return out


# ---------------------------------------------------------------------------
# STEP 2: Glyph Discovery Helpers
# ---------------------------------------------------------------------------
def collect_arabic_letter_glyphs(font: TTFont) -> list[str]:
    cmap = font.getBestCmap()
    gdef_classes = font["GDEF"].table.GlyphClassDef.classDefs
    arabic_punct = {0x060C, 0x061B, 0x061F, 0x0640}

    seed = set()
    for cp, gname in cmap.items():
        if (0x0621 <= cp <= 0x063A) or (0x0641 <= cp <= 0x064A) or (0x0671 <= cp <= 0x06D3):
            if cp not in arabic_punct and gdef_classes.get(gname, 1) != 3:
                seed.add(gname)

    letters = set(seed)
    gsub = font["GSUB"].table
    changed = True
    while changed:
        changed = False
        for lookup in gsub.LookupList.Lookup:
            for st in lookup.SubTable:
                if lookup.LookupType == 1:
                    for src, dst in st.mapping.items():
                        if src in letters and dst not in letters and gdef_classes.get(dst, 1) != 3:
                            letters.add(dst)
                            changed = True
                elif lookup.LookupType == 4:
                    for first_glyph, ligs in st.ligatures.items():
                        if first_glyph in letters:
                            for lig in ligs:
                                if all(c in letters for c in lig.Component):
                                    if lig.LigGlyph not in letters and gdef_classes.get(lig.LigGlyph, 1) != 3:
                                        letters.add(lig.LigGlyph)
                                        changed = True
    return sorted(letters)


def forms_of_char(font: TTFont, ch: str) -> list[str]:
    """Return all shaped glyph forms (isol/init/medi/fina) of a single Arabic character."""
    cmap = font.getBestCmap()
    base = cmap[ord(ch)]
    forms = {base}
    gsub = font["GSUB"].table
    # Walk init/medi/fina/isol SingleSubst lookups
    for fr in gsub.FeatureList.FeatureRecord:
        if fr.FeatureTag in ("isol", "init", "medi", "fina"):
            for idx in fr.Feature.LookupListIndex:
                lk = gsub.LookupList.Lookup[idx]
                if lk.LookupType == 1:
                    for st in lk.SubTable:
                        if base in st.mapping:
                            forms.add(st.mapping[base])
    return sorted(forms)


def ligatures_starting_with(font: TTFont, first_g: str) -> list[str]:
    found = set()
    for lk in font["GSUB"].table.LookupList.Lookup:
        if lk.LookupType == 4:
            for st in lk.SubTable:
                if first_g in st.ligatures:
                    for lig in st.ligatures[first_g]:
                        found.add(lig.LigGlyph)
    return sorted(found)


# ---------------------------------------------------------------------------
# STEP 3: Extract Whole-Quran Triggers (All 6,236 Ayat -> Up to 5 Words)
# ---------------------------------------------------------------------------
def _longest_common_prefix(seqs: list[tuple[str, ...]]) -> tuple[str, ...]:
    if not seqs:
        return ()
    prefix = list(seqs[0])
    for seq in seqs[1:]:
        limit = min(len(prefix), len(seq))
        k = 0
        while k < limit and prefix[k] == seq[k]:
            k += 1
        prefix = prefix[:k]
        if not prefix:
            break
    return tuple(prefix)


def extract_quran_triggers(quran_path: Path, max_words: int = MAX_SUGGESTION_WORDS) -> list[tuple[str, str]]:
    """
    Extract pruned 1-word, 2-word, and 3-word unambiguous triggers across ALL 6,236 ayat:
      - Strips non-word Quranic ornaments (`۞`, `۩`)
      - Prunes 2-word triggers whose 1-word suffix already emits the exact same continuation
      - Adds 3-word disambiguations wherever 3 words unlock a longer continuation than 2 words
      - Adds bare-alif keyboard convenience aliases for 1-word & 2-word triggers if unambiguous
      - Sorted longest-first (3-word -> 2-word -> 1-word)
    """
    data = json.loads(quran_path.read_text(encoding="utf-8"))
    ctx: dict[int, dict[tuple[str, ...], list[tuple[str, ...]]]] = {
        1: defaultdict(list),
        2: defaultdict(list),
        3: defaultdict(list),
    }

    for v in data["verses"]:
        raw_words = [w.strip("۞۩ ") for w in v["text"].split()]
        words = [w for w in raw_words if strip_tashkeel(w)]
        plain = [strip_tashkeel(w) for w in words]
        for i in range(1, len(words)):
            cont = tuple(words[i : i + max_words])
            for n in (1, 2, 3):
                if i >= n:
                    ctx[n][tuple(plain[i - n : i])].append(cont)

    c1: dict[str, str] = {}
    for k1, conts in ctx[1].items():
        if k1[0] in GENERIC_1WORD_STOPWORDS or strip_hamza_alef(k1[0]) in GENERIC_1WORD_STOPWORDS:
            continue
        lcp = _longest_common_prefix(conts)
        if lcp:
            c1[k1[0]] = " ".join(lcp)

    c2: dict[str, str] = {}
    c2_lcp_cache: dict[tuple[str, str], tuple[str, ...]] = {}
    for k2, conts in ctx[2].items():
        lcp = _longest_common_prefix(conts)
        c2_lcp_cache[k2] = lcp
        if lcp:
            val = " ".join(lcp)
            # Prune redundant 2-word triggers already predicted identically by 1-word suffix
            if c1.get(k2[1]) != val:
                c2[" ".join(k2)] = val

    c3: dict[str, str] = {}
    for k3, conts in ctx[3].items():
        lcp = _longest_common_prefix(conts)
        if lcp and len(lcp) > len(c2_lcp_cache.get(k3[1:], ())):
            c3[" ".join(k3)] = " ".join(lcp)

    triggers: dict[str, str] = {}
    triggers.update(c1)
    triggers.update(c2)
    triggers.update(c3)

    # Add safe bare-alif aliases (e.g. `اياك` -> `إياك`, `اهدنا`, `انعمت`)
    alias_candidates: dict[str, set[str]] = defaultdict(set)
    for phrase, target in triggers.items():
        bare = strip_hamza_alef(phrase)
        if bare != phrase and bare not in triggers:
            if len(bare.split()) == 1 and bare in GENERIC_1WORD_STOPWORDS:
                continue
            alias_candidates[bare].add(target)
    for bare, targets in alias_candidates.items():
        if len(targets) == 1:
            triggers[bare] = next(iter(targets))

    return sorted(triggers.items(), key=lambda kv: (-len(kv[0].split()), -len(kv[0]), kv[0]))


# ---------------------------------------------------------------------------
# STEP 4: Glyph Geometry & Registration Helpers
# ---------------------------------------------------------------------------
def make_rect_glyph(x0: int, y0: int, x1: int, y1: int) -> Glyph:
    pen = TTGlyphPen(None)
    pen.moveTo((x0, y0))
    pen.lineTo((x0, y1))
    pen.lineTo((x1, y1))
    pen.lineTo((x1, y0))
    pen.closePath()
    return pen.glyph()


def make_composite_glyph(component_names: list[str]) -> Glyph:
    g = Glyph()
    g.numberOfContours = -1
    g.components = []
    for name in component_names:
        comp = GlyphComponent()
        comp.glyphName = name
        comp.x = 0
        comp.y = 0
        comp.flags = 0x0002
        g.components.append(comp)
    return g


def register_glyphs_bulk(font: TTFont, new_glyphs: list[tuple[str, Glyph, int, int, int]]):
    """Fast O(N) bulk glyph registration (writes directly to underlying dicts to avoid O(N^2) list scan)."""
    glyf_dict = font["glyf"].glyphs
    hmtx_dict = font["hmtx"].metrics
    gdef_cd = font["GDEF"].table.GlyphClassDef.classDefs
    order = font.getGlyphOrder()
    order_set = set(order)

    for name, glyph, adv_width, lsb, gdef_class in new_glyphs:
        glyf_dict[name] = glyph
        hmtx_dict[name] = (adv_width, lsb)
        gdef_cd[name] = gdef_class
        if name not in order_set:
            order.append(name)
            order_set.add(name)

    font["glyf"].glyphOrder = order
    font.setGlyphOrder(order)
    font.getReverseGlyphMap(rebuild=True)


def add_underlined_variants(
    font: TTFont, bases: set[str], suffix: str
) -> tuple[dict[str, str], dict[str, str]]:
    """Create deduplicated `bar.wNNN` glyphs + `<base>.<suffix>` variants."""
    to_add: list[tuple[str, Glyph, int, int, int]] = []
    bar_created: set[str] = set(font["glyf"].keys())
    gdef_cd = font["GDEF"].table.GlyphClassDef.classDefs
    var_map: dict[str, str] = {}
    bar_map: dict[str, str] = {}

    for base in sorted(bases):
        adv_width, lsb = font["hmtx"][base]
        bar_name = f"bar.w{adv_width}"
        if bar_name not in bar_created:
            x0 = -UNDERLINE_OVERLAP
            x1 = adv_width + UNDERLINE_OVERLAP
            to_add.append((bar_name, make_rect_glyph(x0, UNDERLINE_Y_BOTTOM, x1, UNDERLINE_Y_TOP), adv_width, x0, 1))
            bar_created.add(bar_name)

        var_name = f"{base}.{suffix}"
        if var_name not in font["glyf"]:
            orig_class = gdef_cd.get(base, 1)
            if font["glyf"][base].numberOfContours == 0:
                fallback = make_composite_glyph([bar_name])
            else:
                fallback = make_composite_glyph([base, bar_name])
            to_add.append((var_name, fallback, adv_width, lsb, orig_class))

        var_map[base] = var_name
        bar_map[base] = bar_name

    if to_add:
        register_glyphs_bulk(font, to_add)
    return var_map, bar_map


def add_ghost_variants(font: TTFont, bases: set[str]) -> dict[str, str]:
    """Create `<base>.ghost` glyphs (promoting class-2 ligatures to class-1 Base for GPOS safety)."""
    to_add: list[tuple[str, Glyph, int, int, int]] = []
    gdef_cd = font["GDEF"].table.GlyphClassDef.classDefs
    ghost_map: dict[str, str] = {}

    for base in sorted(bases):
        gname = f"{base}.ghost"
        if gname not in font["glyf"]:
            adv_width, lsb = font["hmtx"][base]
            orig_class = gdef_cd.get(base, 1)
            gdef_class = 3 if orig_class == 3 else 1
            glyph = Glyph() if font["glyf"][base].numberOfContours == 0 else make_composite_glyph([base])
            to_add.append((gname, glyph, adv_width, lsb, gdef_class))
        ghost_map[base] = gname

    if to_add:
        register_glyphs_bulk(font, to_add)
    return ghost_map


# ---------------------------------------------------------------------------
# STEP 5: Copy GPOS Anchors & Kerning onto All Variant Glyphs
# ---------------------------------------------------------------------------
def _append_coverage_records(font: TTFont, coverage, records: list, base_to_variants: dict[str, list[str]]):
    additions = []
    existing = set(coverage.glyphs)
    for orig, rec in zip(coverage.glyphs, records):
        for var in base_to_variants.get(orig, ()):
            if var not in existing:
                additions.append((font.getGlyphID(var), var, copy.deepcopy(rec)))
                existing.add(var)
    additions.sort(key=lambda item: item[0])
    for _, var, rec_copy in additions:
        coverage.glyphs.append(var)
        records.append(rec_copy)


def copy_gpos_for_variants(
    font: TTFont,
    all_variants: dict[str, list[str]],
    underline_variants: dict[str, list[str]],
    ghost_variants: dict[str, list[str]],
):
    if "GPOS" not in font:
        return
    gpos = font["GPOS"].table
    for lookup in gpos.LookupList.Lookup:
        for st in lookup.SubTable:
            if lookup.LookupType == 2:
                if st.Format == 1:
                    new_firsts = []
                    for orig_first, pair_set in zip(st.Coverage.glyphs, st.PairSet):
                        for var_first in all_variants.get(orig_first, ()):
                            suffix = var_first[len(orig_first) :]
                            new_ps = copy.deepcopy(pair_set)
                            new_pvrs = []
                            for pvr in pair_set.PairValueRecord:
                                for cand in (pvr.SecondGlyph + suffix, pvr.SecondGlyph):
                                    if cand == pvr.SecondGlyph or cand in all_variants.get(pvr.SecondGlyph, ()):
                                        pvr_copy = copy.deepcopy(pvr)
                                        pvr_copy.SecondGlyph = cand
                                        new_pvrs.append((font.getGlyphID(cand), pvr_copy))
                            if new_pvrs:
                                seen_gids = set()
                                deduped = []
                                for gid, rec in sorted(new_pvrs, key=lambda x: x[0]):
                                    if gid not in seen_gids:
                                        seen_gids.add(gid)
                                        deduped.append(rec)
                                new_ps.PairValueRecord = deduped
                                new_ps.PairValueCount = len(deduped)
                                new_firsts.append((font.getGlyphID(var_first), var_first, new_ps))
                    new_firsts.sort(key=lambda item: item[0])
                    for _, var_first, new_ps in new_firsts:
                        st.Coverage.glyphs.append(var_first)
                        st.PairSet.append(new_ps)
                    st.PairSetCount = len(st.PairSet)
                elif st.Format == 2:
                    for orig, vars_list in all_variants.items():
                        if orig in st.ClassDef1.classDefs:
                            c1 = st.ClassDef1.classDefs[orig]
                            for v in vars_list:
                                st.ClassDef1.classDefs[v] = c1
                        if orig in st.ClassDef2.classDefs:
                            c2 = st.ClassDef2.classDefs[orig]
                            for v in vars_list:
                                st.ClassDef2.classDefs[v] = c2
                    cov_add = []
                    existing = set(st.Coverage.glyphs)
                    for orig in st.Coverage.glyphs:
                        for v in all_variants.get(orig, ()):
                            if v not in existing:
                                cov_add.append((font.getGlyphID(v), v))
                                existing.add(v)
                    cov_add.sort(key=lambda item: item[0])
                    st.Coverage.glyphs.extend(v for _, v in cov_add)

            elif lookup.LookupType == 4 and st.Format == 1:
                _append_coverage_records(font, st.MarkCoverage, st.MarkArray.MarkRecord, all_variants)
                st.MarkArray.MarkCount = len(st.MarkArray.MarkRecord)
                _append_coverage_records(font, st.BaseCoverage, st.BaseArray.BaseRecord, all_variants)
                st.BaseArray.BaseCount = len(st.BaseArray.BaseRecord)

            elif lookup.LookupType == 5 and st.Format == 1:
                _append_coverage_records(font, st.LigatureCoverage, st.LigatureArray.LigatureAttach, underline_variants)
                st.LigatureArray.LigatureCount = len(st.LigatureArray.LigatureAttach)

                mark_set = set(st.MarkCoverage.glyphs)
                target_mbp = None
                for other_lk in gpos.LookupList.Lookup:
                    if other_lk.LookupType == 4:
                        for ost in other_lk.SubTable:
                            if ost.Format == 1 and mark_set.issubset(set(ost.MarkCoverage.glyphs)):
                                target_mbp = ost
                                break
                    if target_mbp is not None:
                        break
                if target_mbp is not None:
                    lig_additions = []
                    existing = set(target_mbp.BaseCoverage.glyphs)
                    for orig_lig, lig_attach in zip(st.LigatureCoverage.glyphs, st.LigatureArray.LigatureAttach):
                        if not lig_attach.ComponentRecord:
                            continue
                        comp0 = lig_attach.ComponentRecord[0]
                        for var in ghost_variants.get(orig_lig, ()):
                            if var not in existing:
                                base_rec = otTables.BaseRecord()
                                base_rec.BaseAnchor = copy.deepcopy(comp0.LigatureAnchor)
                                lig_additions.append((font.getGlyphID(var), var, base_rec))
                                existing.add(var)
                    lig_additions.sort(key=lambda item: item[0])
                    for _, var, base_rec in lig_additions:
                        target_mbp.BaseCoverage.glyphs.append(var)
                        target_mbp.BaseArray.BaseRecord.append(base_rec)
                    target_mbp.BaseArray.BaseCount = len(target_mbp.BaseArray.BaseRecord)

            elif lookup.LookupType == 6 and st.Format == 1:
                _append_coverage_records(font, st.Mark1Coverage, st.Mark1Array.MarkRecord, all_variants)
                st.Mark1Array.MarkCount = len(st.Mark1Array.MarkRecord)
                _append_coverage_records(font, st.Mark2Coverage, st.Mark2Array.Mark2Record, all_variants)
                st.Mark2Array.Mark2Count = len(st.Mark2Array.Mark2Record)


# ---------------------------------------------------------------------------
# STEP 6: Low-Level OpenType GSUB Builders (Direct `otTables` for Whole Quran!)
# ---------------------------------------------------------------------------
def _make_coverage(font: TTFont, glyphs: list[str]) -> otTables.Coverage:
    cov = otTables.Coverage()
    cov.glyphs = sorted(set(glyphs), key=font.getGlyphID)
    return cov


def _wrap_extension(ext_type: int, subtables: list) -> otTables.Lookup:
    """Wrap subtables in OpenType Lookup Type 7 (ExtensionSubst -> 32-bit offsets)."""
    ext_subs = []
    for st in subtables:
        ext = otTables.ExtensionSubst()
        ext.Format = 1
        ext.ExtensionLookupType = ext_type
        ext.ExtSubTable = st
        ext_subs.append(ext)
    lk = otTables.Lookup()
    lk.LookupType = 7
    lk.LookupFlag = 0
    lk.SubTable = ext_subs
    lk.SubTableCount = len(ext_subs)
    return lk


def _make_single_subst_lookup(mapping: dict[str, str], flag: int = 0) -> otTables.Lookup:
    st = otTables.SingleSubst()
    st.mapping = dict(mapping)
    lk = otTables.Lookup()
    lk.LookupType = 1
    lk.LookupFlag = flag
    lk.SubTable = [st]
    lk.SubTableCount = 1
    return lk


def _make_multiple_subst_lookup(mapping: dict[str, list[str]], max_bytes: int = 42_000, flag: int = 0) -> otTables.Lookup:
    """
    Build a Type 7 Extension -> Type 2 MultipleSubst lookup chunked by exact
    byte budget (< 42 KB per subtable) so fontTools NEVER triggers slow repacking!
    """
    subtables = []
    cur: dict[str, list[str]] = {}
    est = 16
    for k, seq in mapping.items():
        cost = 8 + 2 * len(seq)
        if cur and est + cost > max_bytes:
            st = otTables.MultipleSubst()
            st.mapping = cur
            subtables.append(st)
            cur = {}
            est = 16
        cur[k] = seq
        est += cost
    if cur:
        st = otTables.MultipleSubst()
        st.mapping = cur
        subtables.append(st)
    lk = _wrap_extension(2, subtables)
    lk.LookupFlag = flag
    return lk


def _make_ligature_subst_lookup(
    font: TTFont, lig_map: dict[str, list[tuple[list[str], str]]], max_bytes: int = 42_000, flag: int = 0
) -> otTables.Lookup:
    """Build Type 7 Extension -> Type 4 LigatureSubst lookup chunked strictly under 42 KB."""
    first_glyphs = sorted(lig_map.keys(), key=font.getGlyphID)
    subtables = []
    cur: dict[str, list] = {}
    est = 16
    for fg in first_glyphs:
        lig_objs = []
        fg_cost = 8
        for comps, lig_glyph in lig_map[fg]:
            lig = otTables.Ligature()
            lig.Component = list(comps)
            lig.CompCount = len(comps) + 1
            lig.LigGlyph = lig_glyph
            lig_objs.append(lig)
            fg_cost += 6 + 2 * len(comps)
        if cur and est + fg_cost > max_bytes:
            st = otTables.LigatureSubst()
            st.ligatures = cur
            subtables.append(st)
            cur = {}
            est = 16
        cur[fg] = lig_objs
        est += fg_cost
    if cur:
        st = otTables.LigatureSubst()
        st.ligatures = cur
        subtables.append(st)
    lk = _wrap_extension(4, subtables)
    lk.LookupFlag = flag
    return lk


def build_whole_quran_gsub_lookups(
    font: TTFont,
    ar_letter_any: list[str],
    shaped_quran: list[tuple[str, str, list[str], list[str]]],
) -> list[int]:
    """
    Compile ALL ~50,000 whole-Quran triggers (up to 5 vowelized words each) into
    ONLY ~220 GSUB lookups using a Base-R Radix Compiler:

      Pass 1 (`hide_mid_space`):
        `space` followed by `@AR_LETTER_ANY` or `space` -> `space.mid`
        (so mid-sentence spaces NEVER touch the Quran matcher!)
      Pass 2 (`expand_trailing_space`):
        Remaining trailing `space` -> `[space, qd.init, qd.init]`
      Pass 3 (`quran_match`, Format-1 Extension subtables bucketed by `gLast`!):
        Match `[Backtrack..., gLast, space, qd.init, qd.init]` and stamp
        `(qd.<hi>, qd.<lo>)` using just `R` tiny SingleSubst lookups (`R ≈ 215`)!
      Pass 4 (`combine_digits`, LigatureSubst Extension):
        Collapse `[qd.<hi>, qd.<lo>]` -> `qt.<id>`
      Pass 5 (`expand_quran_verse`, MultipleSubst Extension):
        Expand `qt.<id>` -> `[up to 5 vowelized .ghost words]`
      Pass 6 (`cleanup_unmatched`, LigatureSubst):
        Collapse unmatched `[space, qd.init, qd.init]` -> `space`
      Pass 7 (`restore_mid_space`, SingleSubst):
        Restore `space.mid` -> `space`

    Returns the list of top-level LookupList indices to wire into `liga`.
    """
    # 1. Deduplicate unique 5-word target glyph tuples -> assign compact integer IDs 0..M-1
    target_to_id: dict[tuple[str, ...], int] = {}
    id_to_ghost_seq: list[list[str]] = []
    indexed_rules: list[tuple[list[str], int]] = []

    for _phrase, _target, trig_g, targ_g in shaped_quran:
        if not trig_g:
            continue
        key = tuple(targ_g)
        tid = target_to_id.get(key)
        if tid is None:
            tid = len(id_to_ghost_seq)
            target_to_id[key] = tid
            id_to_ghost_seq.append([f"{g}.ghost" for g in targ_g])
        indexed_rules.append((trig_g, tid))

    num_targets = len(id_to_ghost_seq)
    radix = math.isqrt(num_targets) + 1
    while radix * radix < num_targets:
        radix += 1

    print(
        f"Whole-Quran Radix Compiler: {len(indexed_rules):,} triggers -> "
        f"{num_targets:,} unique 5-word continuations (radix={radix}, capacity={radix*radix:,})"
    )

    # 2. Bulk-register synthetic empty glyphs:
    #    - `space.mid`, `qd.init`, `qd.0..qd.{R-1}`, `qt.0..qt.{M-1}`
    #    - `<g>.ws` (word-start tag for first glyph of every trigger -> 100% exact word boundaries!)
    first_trigger_glyphs = sorted({trig_g[0] for trig_g, _ in indexed_rules}, key=font.getGlyphID)
    ws_map = {g: f"{g}.ws" for g in first_trigger_glyphs}
    ws_restore_map = {f"{g}.ws": g for g in first_trigger_glyphs}

    space_adv = font["hmtx"]["space"][0]
    synth_glyphs: list[tuple[str, Glyph, int, int, int]] = [
        ("space.mid", Glyph(), space_adv, 0, 1),
        ("qd.init", Glyph(), 0, 0, 1),
    ]
    for g in first_trigger_glyphs:
        adv, lsb = font["hmtx"][g]
        orig_cls = font["GDEF"].table.GlyphClassDef.classDefs.get(g, 1)
        synth_glyphs.append((f"{g}.ws", Glyph(), adv, lsb, orig_cls))
    for d in range(radix):
        synth_glyphs.append((f"qd.{d}", Glyph(), 0, 0, 1))
    for tid in range(num_targets):
        synth_glyphs.append((f"qt.{tid}", Glyph(), 0, 0, 1))

    register_glyphs_bulk(font, synth_glyphs)

    orig_gsub = font["GSUB"].table
    lookups = orig_gsub.LookupList.Lookup

    def add_lookup(lk: otTables.Lookup) -> int:
        idx = len(lookups)
        lookups.append(lk)
        return idx

    # Helper lookup: `space -> space.mid`
    lk_to_mid = add_lookup(_make_single_subst_lookup({"space": "space.mid"}))
    # Helper lookup: tag first letter of every word (`g -> g.ws`)
    lk_to_ws = add_lookup(_make_single_subst_lookup(ws_map))

    # Pass 1: Hide mid-sentence spaces (`space` followed by Arabic letter or another space)
    st_hide = otTables.ChainContextSubst()
    st_hide.Format = 3
    st_hide.BacktrackCoverage = []
    st_hide.BacktrackGlyphCount = 0
    st_hide.InputCoverage = [_make_coverage(font, ["space"])]
    st_hide.InputGlyphCount = 1
    st_hide.LookAheadCoverage = [_make_coverage(font, ar_letter_any + ["space"])]
    st_hide.LookAheadGlyphCount = 1
    rec_hide = otTables.SubstLookupRecord()
    rec_hide.SequenceIndex = 0
    rec_hide.LookupListIndex = lk_to_mid
    st_hide.SubstLookupRecord = [rec_hide]
    st_hide.SubstCount = 1
    lk_obj_hide = _wrap_extension(6, [st_hide])
    lk_obj_hide.LookupFlag = 0x0008  # IgnoreMarks
    lk_pass1_hide = add_lookup(lk_obj_hide)

    # Pass 1b: Tag word-start letters (`g -> g.ws`) ONLY when NOT preceded by an Arabic letter!
    #   Subtable 0 (ignore): @AR_LETTER_PLUS_WS @FIRST_TRIG' (no action -> skip mid-word glyphs!)
    #   Subtable 1 (match):  @FIRST_TRIG' -> lk_to_ws
    ar_plus_ws = ar_letter_any + list(ws_map.values())
    st_ws_ignore = otTables.ChainContextSubst()
    st_ws_ignore.Format = 3
    st_ws_ignore.BacktrackCoverage = [_make_coverage(font, ar_plus_ws)]
    st_ws_ignore.BacktrackGlyphCount = 1
    st_ws_ignore.InputCoverage = [_make_coverage(font, first_trigger_glyphs)]
    st_ws_ignore.InputGlyphCount = 1
    st_ws_ignore.LookAheadCoverage = []
    st_ws_ignore.LookAheadGlyphCount = 0
    st_ws_ignore.SubstLookupRecord = []
    st_ws_ignore.SubstCount = 0

    st_ws_apply = otTables.ChainContextSubst()
    st_ws_apply.Format = 3
    st_ws_apply.BacktrackCoverage = []
    st_ws_apply.BacktrackGlyphCount = 0
    st_ws_apply.InputCoverage = [_make_coverage(font, first_trigger_glyphs)]
    st_ws_apply.InputGlyphCount = 1
    st_ws_apply.LookAheadCoverage = []
    st_ws_apply.LookAheadGlyphCount = 0
    rec_ws = otTables.SubstLookupRecord()
    rec_ws.SequenceIndex = 0
    rec_ws.LookupListIndex = lk_to_ws
    st_ws_apply.SubstLookupRecord = [rec_ws]
    st_ws_apply.SubstCount = 1

    lk_obj_ws = _wrap_extension(6, [st_ws_ignore, st_ws_apply])
    lk_obj_ws.LookupFlag = 0x0008  # IgnoreMarks
    lk_pass1b_tag_ws = add_lookup(lk_obj_ws)

    # Pass 2: Expand every remaining trailing `space` -> `[space, qd.init, qd.init]`
    lk_pass2_expand_space = add_lookup(
        _make_multiple_subst_lookup({"space": ["space", "qd.init", "qd.init"]})
    )

    # Helper lookups: `set_digit[d]` maps `qd.init -> qd.<d>` (ONLY `radix` tiny lookups!)
    digit_lookup_indices = [
        add_lookup(_make_single_subst_lookup({"qd.init": f"qd.{d}"})) for d in range(radix)
    ]

    # Pass 3: Format-1 ChainContextSubst bucketed by `gLast` (last glyph of trigger before `space`)
    #   - Every mid-phrase `space` is `space.mid` (from Pass 1)
    #   - The FIRST glyph of every word in the trigger (index 0, and every glyph right after `space`)
    #     is tagged `<g>.ws` (from Pass 1b) -> 100% immune to substring matches like `إله` vs `له`!
    buckets: dict[str, list[tuple[list[str], int]]] = defaultdict(list)
    for trig_g, tid in indexed_rules:
        transformed = []
        for pos, g in enumerate(trig_g):
            if g == "space":
                transformed.append("space.mid")
            elif (pos == 0 or trig_g[pos - 1] == "space") and g in ws_map:
                transformed.append(ws_map[g])
            else:
                transformed.append(g)
        g_last = transformed[-1]
        backtrack_rev = list(reversed(transformed[:-1]))
        buckets[g_last].append((backtrack_rev, tid))

    # Pack buckets into Format-1 Extension subtables with strict < 42 KB byte budget per subtable!
    MAX_SUBTABLE_BYTES = 42_000
    pass3_subtables = []

    def _emit_format1_chunk(g_last_glyph: str, chunk: list[tuple[list[str], int]]):
        st = otTables.ChainContextSubst()
        st.Format = 1
        st.Coverage = _make_coverage(font, [g_last_glyph])
        rset = otTables.ChainSubRuleSet()
        subrules = []
        for backtrack_rev, tid in chunk:
            hi, lo = divmod(tid, radix)
            rule = otTables.ChainSubRule()
            rule.Backtrack = backtrack_rev
            rule.BacktrackGlyphCount = len(backtrack_rev)
            rule.Input = ["space", "qd.init", "qd.init"]
            rule.InputGlyphCount = 4
            rule.LookAhead = []
            rule.LookAheadGlyphCount = 0

            r_hi = otTables.SubstLookupRecord()
            r_hi.SequenceIndex = 2
            r_hi.LookupListIndex = digit_lookup_indices[hi]

            r_lo = otTables.SubstLookupRecord()
            r_lo.SequenceIndex = 3
            r_lo.LookupListIndex = digit_lookup_indices[lo]

            rule.SubstLookupRecord = [r_hi, r_lo]
            rule.SubstCount = 2
            subrules.append(rule)
        rset.ChainSubRule = subrules
        rset.ChainSubRuleCount = len(subrules)
        st.ChainSubRuleSet = [rset]
        st.ChainSubRuleSetCount = 1
        pass3_subtables.append(st)

    for g_last in sorted(buckets.keys(), key=font.getGlyphID):
        cur_chunk: list[tuple[list[str], int]] = []
        est = 24
        for backtrack_rev, tid in buckets[g_last]:
            # Exact binary size of ChainSubRule + 2-byte offset in ChainSubRuleSet:
            # 2 (offset) + 2 (btCnt) + 2*bt + 2 (inCnt) + 6 (3 inputs) + 2 (laCnt) + 2 (subCnt) + 8 (2 records)
            cost = 24 + 2 * len(backtrack_rev)
            if cur_chunk and est + cost > MAX_SUBTABLE_BYTES:
                _emit_format1_chunk(g_last, cur_chunk)
                cur_chunk = []
                est = 24
            cur_chunk.append((backtrack_rev, tid))
            est += cost
        if cur_chunk:
            _emit_format1_chunk(g_last, cur_chunk)

    lk_obj_match = _wrap_extension(6, pass3_subtables)
    lk_obj_match.LookupFlag = 0x0008  # IgnoreMarks!
    lk_pass3_match = add_lookup(lk_obj_match)

    # Pass 4: Combine `[qd.<hi>, qd.<lo>]` -> `qt.<tid>` (LigatureSubst Extension)
    lig_digits: dict[str, list[tuple[list[str], str]]] = defaultdict(list)
    for tid in range(num_targets):
        hi, lo = divmod(tid, radix)
        lig_digits[f"qd.{hi}"].append(([f"qd.{lo}"], f"qt.{tid}"))
    lk_pass4_combine = add_lookup(_make_ligature_subst_lookup(font, lig_digits))

    # Pass 5: Expand `qt.<tid>` -> `[up to 5 vowelized .ghost words]` (MultipleSubst Extension)
    verse_map = {f"qt.{tid}": seq for tid, seq in enumerate(id_to_ghost_seq)}
    lk_pass5_expand_verse = add_lookup(_make_multiple_subst_lookup(verse_map))

    # Pass 6: Collapse any unmatched `[space, qd.init, qd.init]` back to `space`
    lk_pass6_cleanup = add_lookup(
        _make_ligature_subst_lookup(font, {"space": [(["qd.init", "qd.init"], "space")]})
    )

    # Pass 7: Restore `space.mid` -> `space` and every `<g>.ws` -> `<g>`
    restore_all = {"space.mid": "space", **ws_restore_map}
    lk_pass7_restore = add_lookup(_make_single_subst_lookup(restore_all))

    print(
        f"Whole-Quran GSUB built: {len(pass3_subtables)} Format-1 subtables across {len(buckets)} gLast buckets, "
        f"{len(first_trigger_glyphs)} word-start tags, {radix + 9} lookups total",
        flush=True,
    )
    return [
        lk_pass1_hide,
        lk_pass1b_tag_ws,
        lk_pass2_expand_space,
        lk_pass3_match,
        lk_pass4_combine,
        lk_pass5_expand_verse,
        lk_pass6_cleanup,
        lk_pass7_restore,
    ]


# ---------------------------------------------------------------------------
# STEP 7: Append `.fea` Laws into GSUB (`calt`)
# ---------------------------------------------------------------------------
def _shift_sublookup_indices(lookup, offset: int):
    for st in lookup.SubTable:
        target = st.ExtSubTable if lookup.LookupType == 7 else st
        for rec in getattr(target, "SubstLookupRecord", []):
            rec.LookupListIndex += offset
        for rset in getattr(target, "ChainSubRuleSet", []) or []:
            if rset:
                for rule in rset.ChainSubRule:
                    for rec in rule.SubstLookupRecord:
                        rec.LookupListIndex += offset
        for cset in getattr(target, "ChainSubClassSet", []) or []:
            if cset:
                for rule in cset.ChainSubClassRule:
                    for rec in rule.SubstLookupRecord:
                        rec.LookupListIndex += offset


def append_fea_to_gsub(font: TTFont, fea_code: str, feature_tag: str = "calt"):
    tmp = TTFont()
    tmp.setGlyphOrder(font.getGlyphOrder())
    tmp["GDEF"] = font["GDEF"]
    addOpenTypeFeaturesFromString(tmp, fea_code)

    new_gsub = tmp["GSUB"].table
    orig_gsub = font["GSUB"].table
    base_lookup_count = len(orig_gsub.LookupList.Lookup)

    for lookup in new_gsub.LookupList.Lookup:
        _shift_sublookup_indices(lookup, base_lookup_count)

    orig_gsub.LookupList.Lookup.extend(new_gsub.LookupList.Lookup)

    new_indices = []
    for fr in new_gsub.FeatureList.FeatureRecord:
        if fr.FeatureTag == feature_tag:
            for idx in fr.Feature.LookupListIndex:
                shifted = idx + base_lookup_count
                if shifted not in new_indices:
                    new_indices.append(shifted)

    for fr in orig_gsub.FeatureList.FeatureRecord:
        if fr.FeatureTag == feature_tag:
            fr.Feature.LookupListIndex.extend(new_indices)

    print(f"Wired feature `{feature_tag}` -> appended {len(new_indices)} law lookups: {new_indices}")


def wire_feature_lookups(font: TTFont, feature_tag: str, lookup_indices: list[int]):
    orig_gsub = font["GSUB"].table
    for fr in orig_gsub.FeatureList.FeatureRecord:
        if fr.FeatureTag == feature_tag:
            fr.Feature.LookupListIndex.extend(lookup_indices)
    print(f"Wired feature `{feature_tag}` -> appended {len(lookup_indices)} lookups: {lookup_indices}")


def rename_font(font: TTFont, family: str, subfamily: str = "Regular"):
    ps_name = f"{family.replace(' ', '')}-{subfamily}"
    replacements = {
        1: family,
        2: subfamily,
        3: f"2.000;ARPROOF;{ps_name}",
        4: f"{family} {subfamily}",
        6: ps_name,
        16: family,
        17: subfamily,
    }
    for rec in font["name"].names:
        if rec.nameID in replacements:
            rec.string = replacements[rec.nameID]


# ---------------------------------------------------------------------------
# MAIN BUILD PIPELINE
# ---------------------------------------------------------------------------
def main():
    t0 = time.perf_counter()
    print(f"Loading base font: {BASE_FONT_PATH}")
    font = TTFont(BASE_FONT_PATH)
    hb_font = make_hb_font(BASE_FONT_PATH)
    cmap = font.getBestCmap()

    if "DSIG" in font:
        del font["DSIG"]

    rules_data = json.loads(RULES_PATH.read_text(encoding="utf-8"))
    ar_letters = collect_arabic_letter_glyphs(font)
    ar_letter_set = set(ar_letters)
    print(f"Collected {len(ar_letters)} Arabic letter glyphs for @AR_LETTER")

    def g_char(ch: str) -> str:
        return cmap[ord(ch)]

    # --- Collect Exact Glyph Classes for All 11 Official Arabic Laws ---
    # Law 1: Ta Marbuta (`ة`)
    ta_marbuta_forms = forms_of_char(font, "ة")
    # Law 2: Alif Maqsura (`ى`)
    alif_maqsura_forms = forms_of_char(font, "ى")
    # Law 3: Alif Layyinah after `ي`
    ya_forms = forms_of_char(font, "ي")
    # Law 4 & 5 & 6: Hamza, Alif, Waw forms
    alef_forms = forms_of_char(font, "ا")
    hamza_line = [g_char("ء")]
    alef_hamza_above = forms_of_char(font, "أ")
    alef_hamza_below = forms_of_char(font, "إ")
    waw_forms = forms_of_char(font, "و")
    waw_hamza_forms = forms_of_char(font, "ؤ")
    yeh_hamza_forms = forms_of_char(font, "ئ")
    lam_forms = forms_of_char(font, "ل")
    # Connectable Arabic letters (dual-joining) + any GSUB ligature ending in a connectable letter
    # (e.g. `uniFCFE` = `شـ+ـي` in `شيءاً`!)
    connectable_set = {g for ch in CONNECTABLE_ARABIC_CHARS for g in forms_of_char(font, ch)}
    for lk in font["GSUB"].table.LookupList.Lookup:
        if lk.LookupType == 4:
            for st in lk.SubTable:
                for ligs in st.ligatures.values():
                    for lig in ligs:
                        if lig.Component and lig.Component[-1] in connectable_set:
                            connectable_set.add(lig.LigGlyph)
    connectable_glyphs = sorted(connectable_set)

    # Auto-discover IBM Plex ligatures relevant to Laws 2, 3, and 6:
    #   - Law 2: any ligature starting with `ى` (e.g. `alefMaksura_rehar.fina` in `كبىر`)
    #   - Law 3: any `ي + ى` ligature (`uniFC59`, `uniFC95` in `الدنيى`, `قضايى`)
    #   - Law 6: any `ي + ئ` ligature (`uni064A0626.fina` in `مليئ`, `بطيئ`)
    alif_maqsura_set = set(alif_maqsura_forms)
    ya_set = set(ya_forms)
    yeh_hamza_set = set(yeh_hamza_forms)

    maqsura_start_ligs = sorted({lg for g in alif_maqsura_forms for lg in ligatures_starting_with(font, g)})
    ya_maqsura_ligs_set = set()
    ya_yeh_hamza_ligs_set = set()
    for lk in font["GSUB"].table.LookupList.Lookup:
        if lk.LookupType == 4:
            for st in lk.SubTable:
                for fg, ligs in st.ligatures.items():
                    if fg in ya_set:
                        for lig in ligs:
                            if len(lig.Component) == 1:
                                if lig.Component[0] in alif_maqsura_set:
                                    ya_maqsura_ligs_set.add(lig.LigGlyph)
                                elif lig.Component[0] in yeh_hamza_set:
                                    ya_yeh_hamza_ligs_set.add(lig.LigGlyph)
    ya_maqsura_ligs = sorted(ya_maqsura_ligs_set)
    ya_yeh_hamza_ligs = sorted(ya_yeh_hamza_ligs_set)

    # Law 7: Tashkeel mark glyphs for Vowelized Medial Hamza (Strength of Vowels)
    kasra_g = g_char("\u0650")       # ِ
    damma_g = g_char("\u064F")       # ُ
    fatha_g = g_char("\u064E")       # َ
    sukun_g = g_char("\u0652")       # ْ
    tanween_fath_g = g_char("\u064B")  # ً
    shadda_kasra = shape_logical_glyphs(hb_font, "بِّ")[1]  # uni06510650
    shadda_damma = shape_logical_glyphs(hb_font, "بُّ")[1]  # uni0651064F
    shadda_fatha = shape_logical_glyphs(hb_font, "بَّ")[1]  # uni0651064E
    kasra_marks = sorted({kasra_g, shadda_kasra})
    damma_marks = sorted({damma_g, shadda_damma})
    fatha_sukun_marks = sorted({fatha_g, sukun_g, shadda_fatha})

    # Law 8: Valid letters allowed immediately before `إ` (`و، ف، ب، ك، ل، أ` + `الـ`)
    valid_before_hamza_below = sorted(
        {g for ch in ("و", "ف", "ب", "ك", "ل", "أ") for g in forms_of_char(font, ch)}
    )
    invalid_before_hamza_below = sorted(ar_letter_set - set(valid_before_hamza_below))

    # Law 10: Attached proclitics (`بـ`, `فـ`, `كـ`) for Hamza Wasl prefixes
    attach_proclitics = [
        shape_logical_glyphs(hb_font, "بإ")[0],
        shape_logical_glyphs(hb_font, "فإ")[0],
        shape_logical_glyphs(hb_font, "كإ")[0],
    ]

    # Law 11 & Category 2 Punctuation/Spacing glyphs
    proclitic_isol_glyphs = [g_char(c) for c in rules_data["generalized_laws"]["proclitics_no_space"]]
    punct_no_space_before = [g_char(c) for c in ("،", "؛", "؟", "!", ".", ":")]
    punct_need_space_after = [g_char(c) for c in ("،", "؛", "؟", "!")]
    latin_punct_in_ar = [g_char(c) for c in ("?", ",", ";")]

    # --- Determine Exact Glyphs Needing `.err` (Red), `.warn` (Amber), `.ghost` (Quran) ---
    err_bases: set[str] = set()
    warn_bases: set[str] = set()
    ghost_bases: set[str] = set()

    # Add all glyphs touched by Generalized Laws 1..9
    err_bases.update(ta_marbuta_forms)
    err_bases.update(alif_maqsura_forms)
    err_bases.update(ya_forms)
    err_bases.update(alef_forms)
    err_bases.update(hamza_line)
    err_bases.update(alef_hamza_above)
    err_bases.update(alef_hamza_below)
    err_bases.update(waw_forms)
    err_bases.update(waw_hamza_forms)
    err_bases.update(yeh_hamza_forms)
    err_bases.update(lam_forms)
    err_bases.update(connectable_glyphs)
    err_bases.update(maqsura_start_ligs)
    err_bases.update(ya_maqsura_ligs)
    err_bases.update(ya_yeh_hamza_ligs)

    # Law 3 exceptions (`يحيى`, `محيى`)
    alif_layyinah_exceptions = [
        shape_logical_glyphs(hb_font, ex)
        for ex in rules_data["generalized_laws"]["alif_layyinah_after_ya"]["exceptions"]
    ]

    # Law 10: 22 Hamza Wasl prefixes (standalone + الـ + بـ/فـ/كـ + ligatures like `ت+ر`)
    prefix_compiled = []
    for pr in rules_data["hamza_wasl_prefixes"]:
        standalone_g = shape_logical_glyphs(hb_font, pr["wrong"] + "ب")[:-1]
        al_g = shape_logical_glyphs(hb_font, "ال" + pr["wrong"] + "ب")[:-1]
        attached_g = shape_logical_glyphs(hb_font, "ب" + pr["wrong"] + "ب")[1:-1]
        last_g = standalone_g[-1]
        last_ligs = ligatures_starting_with(font, last_g)

        err_bases.update(standalone_g)
        err_bases.update(al_g[1:])
        err_bases.update(attached_g)
        err_bases.update(last_ligs)

        valid_last = {last_g} | set(last_ligs)
        exc_standalone = []
        exc_al = []
        for ex in pr.get("exceptions", []):
            ex_g = shape_logical_glyphs(hb_font, ex)
            if len(ex_g) >= len(standalone_g) and ex_g[: len(standalone_g) - 1] == standalone_g[:-1] and ex_g[len(standalone_g) - 1] in valid_last:
                exc_standalone.append(ex_g)
            elif len(ex_g) >= len(al_g) and ex_g[: len(al_g) - 1] == al_g[:-1] and ex_g[len(al_g) - 1] in valid_last:
                exc_al.append(ex_g)

        prefix_compiled.append({
            "wrong": pr["wrong"],
            "standalone": standalone_g,
            "al": al_g,
            "attached": attached_g,
            "last_ligs": last_ligs,
            "exc_standalone": exc_standalone,
            "exc_al": exc_al,
        })

    # Official Closed Sets
    closed = rules_data["official_closed_sets"]
    cat1_closed_phrases = sorted(
        closed["ten_hamza_wasl_nouns"]
        + closed["omitted_alif_words"]
        + closed["preposition_particle_merges"],
        key=lambda s: (-len(s.split()), -len(s), s),
    )
    cat1_closed_shaped = []
    for phrase in cat1_closed_phrases:
        g = shape_logical_glyphs(hb_font, phrase)
        if ".notdef" not in g:
            cat1_closed_shaped.append((phrase, g))
            err_bases.update(g)

    cat2_closed_shaped = []
    for phrase in sorted(closed["joined_spacing_phrases"], key=lambda s: (-len(s.split()), -len(s))):
        g = shape_logical_glyphs(hb_font, phrase)
        if ".notdef" not in g:
            cat2_closed_shaped.append((phrase, g))
            warn_bases.update(g)

    # Category 2 structural bases
    warn_bases.update(proclitic_isol_glyphs)
    warn_bases.add("space")
    warn_bases.update(punct_no_space_before)
    warn_bases.update(punct_need_space_after)
    warn_bases.update(latin_punct_in_ar)

    # --- Extract & Shape Whole Quran (All 6,236 Ayat!) ---
    print(f"Extracting triggers from complete Quran: {QURAN_DATA_PATH} ...")
    quran_triggers = extract_quran_triggers(QURAN_DATA_PATH)
    shaped_quran: list[tuple[str, str, list[str], list[str]]] = []

    # Cache single-word shaping for blazing-fast shaping across 50,000 triggers!
    phrase_shape_cache: dict[str, list[str]] = {}
    target_shape_cache: dict[str, list[str]] = {}

    for phrase, target_phrase in quran_triggers:
        trig_g = phrase_shape_cache.get(phrase)
        if trig_g is None:
            trig_g = shape_logical_glyphs(hb_font, phrase)
            phrase_shape_cache[phrase] = trig_g

        targ_g = target_shape_cache.get(target_phrase)
        if targ_g is None:
            targ_g = shape_logical_glyphs(
                hb_font, target_phrase, features={"rlig": False}, keep_only_lam_alef=True
            )
            target_shape_cache[target_phrase] = targ_g

        if ".notdef" in trig_g or ".notdef" in targ_g:
            continue
        shaped_quran.append((phrase, target_phrase, trig_g, targ_g))
        ghost_bases.update(targ_g)

    print(
        f"Shaped {len(shaped_quran):,} whole-Quran triggers using ONLY {len(ghost_bases)} unique ghost glyphs "
        f"({time.perf_counter() - t0:.1f}s)"
    )

    # --- Create Variant Glyphs (`.err`, `.warn`, `.ghost`) + COLR/CPAL + GPOS ---
    err_map, err_bars = add_underlined_variants(font, err_bases, "err")
    warn_map, warn_bars = add_underlined_variants(font, warn_bases, "warn")
    ghost_map = add_ghost_variants(font, ghost_bases)

    all_variants: dict[str, list[str]] = defaultdict(list)
    underline_variants: dict[str, list[str]] = defaultdict(list)
    ghost_variants: dict[str, list[str]] = defaultdict(list)
    colr_layers: dict[str, list[tuple[str, int]]] = {}

    err_letter_variants = []
    warn_letter_variants = []

    for base, var_name in err_map.items():
        all_variants[base].append(var_name)
        underline_variants[base].append(var_name)
        if base in ar_letter_set:
            err_letter_variants.append(var_name)
        bar_name = err_bars[base]
        if font["glyf"][base].numberOfContours == 0:
            colr_layers[var_name] = [(bar_name, 0)]
        else:
            colr_layers[var_name] = [(base, 0xFFFF), (bar_name, 0)]

    for base, var_name in warn_map.items():
        all_variants[base].append(var_name)
        underline_variants[base].append(var_name)
        if base in ar_letter_set:
            warn_letter_variants.append(var_name)
        bar_name = warn_bars[base]
        if font["glyf"][base].numberOfContours == 0:
            colr_layers[var_name] = [(bar_name, 1)]
        else:
            colr_layers[var_name] = [(base, 0xFFFF), (bar_name, 1)]

    for base, ghost_name in ghost_map.items():
        all_variants[base].append(ghost_name)
        ghost_variants[base].append(ghost_name)
        if font["glyf"][base].numberOfContours != 0:
            colr_layers[ghost_name] = [(base, 2)]

    copy_gpos_for_variants(font, all_variants, underline_variants, ghost_variants)
    font["COLR"] = buildCOLR(colr_layers, version=0)
    font["CPAL"] = buildCPAL(PALETTES)

    # -----------------------------------------------------------------------
    # Generate Readable `.fea` for All Official Arabic Orthography Laws (`calt`)
    # -----------------------------------------------------------------------
    ar_letter_any = sorted(ar_letter_set | set(err_letter_variants) | set(warn_letter_variants))

    mark_err_lines = [f"    sub {g} by {g}.err;" for g in sorted(err_bases)]
    mark_warn_lines = [f"    sub {g} by {g}.warn;" for g in sorted(warn_bases)]

    # Law 3 exception lines (`يحيى`, `محيى` — handle both non-ligated `ي ى` and ligated `uniFC95`/`uniFC59`)
    law3_exc_lines = []
    for ex_g in alif_layyinah_exceptions:
        if ex_g[-1] in ya_maqsura_ligs_set and len(ex_g) >= 2:
            back = " ".join(ex_g[:-1])
            law3_exc_lines.append(f"    ignore sub {back} {ex_g[-1]}';")
        elif len(ex_g) >= 3:
            back = " ".join(ex_g[:-2])
            law3_exc_lines.append(f"    ignore sub {back} {ex_g[-2]}' {ex_g[-1]}';")

    # Law 10 prefix lines
    prefix_lines = []
    for pr in prefix_compiled:
        sg, ag, bg, last_ligs = pr["standalone"], pr["al"], pr["attached"], pr["last_ligs"]
        lig_cls = f"[{' '.join(last_ligs)}]" if last_ligs else None
        prefix_lines.append(f"    # Hamza Wasl Prefix: {pr['wrong']}ـ")

        for ex_g in pr["exc_standalone"]:
            head = " ".join(f"{g}'" for g in ex_g[: len(sg)])
            tail = " ".join(ex_g[len(sg) :])
            prefix_lines.append(f"    ignore sub {head} {tail};" if tail else f"    ignore sub {head};")
        sg_m = " ".join(f"{g}'" for g in sg)
        sg_s = " ".join(f"{g}' lookup mark_err" for g in sg)
        prefix_lines.append(f"    ignore sub @AR_LETTER_ANY {sg_m};")
        prefix_lines.append(f"    sub {sg_s} @AR_LETTER_ANY;")
        if lig_cls:
            h_m = " ".join(f"{g}'" for g in sg[:-1])
            h_s = " ".join(f"{g}' lookup mark_err" for g in sg[:-1])
            prefix_lines.append(f"    ignore sub @AR_LETTER_ANY {h_m} {lig_cls}';")
            prefix_lines.append(f"    sub {h_s} {lig_cls}' lookup mark_err;")

        for ex_g in pr["exc_al"]:
            head = " ".join(f"{g}'" for g in ex_g[1 : len(ag)])
            tail = " ".join(ex_g[len(ag) :])
            prefix_lines.append(f"    ignore sub {ex_g[0]} {head} {tail};" if tail else f"    ignore sub {ex_g[0]} {head};")
        ag_m = " ".join(f"{g}'" for g in ag[1:])
        ag_s = " ".join(f"{g}' lookup mark_err" for g in ag[1:])
        prefix_lines.append(f"    ignore sub @AR_LETTER_ANY {ag[0]} {ag_m};")
        prefix_lines.append(f"    sub {ag[0]} {ag_s} @AR_LETTER_ANY;")
        if lig_cls:
            h_m = " ".join(f"{g}'" for g in ag[1:-1])
            h_s = " ".join(f"{g}' lookup mark_err" for g in ag[1:-1])
            prefix_lines.append(f"    ignore sub @AR_LETTER_ANY {ag[0]} {h_m} {lig_cls}';")
            prefix_lines.append(f"    sub {ag[0]} {h_s} {lig_cls}' lookup mark_err;")

        bg_m = " ".join(f"{g}'" for g in bg)
        bg_s = " ".join(f"{g}' lookup mark_err" for g in bg)
        prefix_lines.append(f"    ignore sub @AR_LETTER_ANY @PROCLITIC_ATTACH {bg_m};")
        prefix_lines.append(f"    sub @PROCLITIC_ATTACH {bg_s} @AR_LETTER_ANY;")
        if lig_cls:
            h_m = " ".join(f"{g}'" for g in bg[:-1])
            h_s = " ".join(f"{g}' lookup mark_err" for g in bg[:-1])
            prefix_lines.append(f"    ignore sub @AR_LETTER_ANY @PROCLITIC_ATTACH {h_m} {lig_cls}';")
            prefix_lines.append(f"    sub @PROCLITIC_ATTACH {h_s} {lig_cls}' lookup mark_err;")

    # Official Closed Sets lines
    cat1_closed_lines = []
    for phrase, glyphs in cat1_closed_shaped:
        marked = " ".join(f"{g}'" for g in glyphs)
        sub_call = " ".join(f"{g}' lookup mark_err" for g in glyphs)
        cat1_closed_lines.append(f"    # {phrase}")
        cat1_closed_lines.append(f"    ignore sub @AR_LETTER_ANY {marked};")
        cat1_closed_lines.append(f"    ignore sub {marked} @AR_LETTER_ANY;")
        cat1_closed_lines.append(f"    sub {sub_call};")

    cat2_closed_lines = []
    for phrase, glyphs in cat2_closed_shaped:
        marked = " ".join(f"{g}'" for g in glyphs)
        sub_call = " ".join(f"{g}' lookup mark_warn" for g in glyphs)
        cat2_closed_lines.append(f"    # {phrase}")
        cat2_closed_lines.append(f"    ignore sub @AR_LETTER_ANY {marked};")
        cat2_closed_lines.append(f"    ignore sub {marked} @AR_LETTER_ANY;")
        cat2_closed_lines.append(f"    sub {sub_call};")

    fea_laws = f"""# Official Arabic Orthography Engine (Law-First — Zero Ad-Hoc Word Lists)
# Sources: مجمع اللغة العربية بالقاهرة ودمشق، وقواعد الإملاء لعبد السلام هارون

@AR_LETTER_ANY = [{' '.join(ar_letter_any)}];
@TA_MARBUTA = [{' '.join(ta_marbuta_forms)}];
@ALIF_MAQSURA = [{' '.join(alif_maqsura_forms)}];
@MAQSURA_LIG = [{' '.join(maqsura_start_ligs)}];
@YA = [{' '.join(ya_forms)}];
@YA_MAQSURA_LIG = [{' '.join(ya_maqsura_ligs)}];
@YA_YEH_HAMZA_LIG = [{' '.join(ya_yeh_hamza_ligs)}];
@ALEF = [{' '.join(alef_forms)}];
@HAMZA_LINE = [{' '.join(hamza_line)}];
@ALEF_HAMZA_ABOVE = [{' '.join(alef_hamza_above)}];
@ALEF_HAMZA_BELOW = [{' '.join(alef_hamza_below)}];
@WAW = [{' '.join(waw_forms)}];
@WAW_HAMZA = [{' '.join(waw_hamza_forms)}];
@YEH_HAMZA = [{' '.join(yeh_hamza_forms)}];
@LAM = [{' '.join(lam_forms)}];
@CONNECTABLE = [{' '.join(connectable_glyphs)}];
@INVALID_BEFORE_HAMZA_BELOW = [{' '.join(invalid_before_hamza_below)}];
@PROCLITIC_ATTACH = [{' '.join(attach_proclitics)}];
@PROCLITIC_ISOL = [{' '.join(proclitic_isol_glyphs)}];
@PUNCT_NO_SPACE_BEFORE = [{' '.join(punct_no_space_before)}];
@PUNCT_NEED_SPACE_AFTER = [{' '.join(punct_need_space_after)}];
@LATIN_PUNCT_IN_AR = [{' '.join(latin_punct_in_ar)}];

@KASRA_MARKS = [{' '.join(kasra_marks)}];
@DAMMA_MARKS = [{' '.join(damma_marks)}];
@FATHA_SUKUN_MARKS = [{' '.join(fatha_sukun_marks)}];

lookup mark_err {{
{chr(10).join(mark_err_lines)}
}} mark_err;

lookup mark_warn {{
{chr(10).join(mark_warn_lines)}
}} mark_warn;

# ---------------------------------------------------------------------------
# CATEGORY 1A: GENERALIZED OFFICIAL ARABIC SPELLING LAWS (Zero Word Lists!)
# ---------------------------------------------------------------------------
lookup law_general_orthography useExtension {{
    lookupflag IgnoreMarks;

    # Law 1: Ta Marbuta (`ة`) can NEVER appear before another Arabic letter (`مدرسةنا`, `شجرةاً`)
    sub @TA_MARBUTA' lookup mark_err @AR_LETTER_ANY;

    # Law 2: Alif Maqsura (`ى`) can NEVER appear before another Arabic letter (`مستشفىنا`, `العربىة`, `كبىر`)
    sub @ALIF_MAQSURA' lookup mark_err @AR_LETTER_ANY;
    sub @MAQSURA_LIG' lookup mark_err;

    # Law 3: Alif Layyinah after `ي` in 4+ letter words must be tall `ا` (exc. `يحيى`)
{chr(10).join(law3_exc_lines)}
    ignore sub @AR_LETTER_ANY @YA' @ALIF_MAQSURA' @AR_LETTER_ANY;
    sub @AR_LETTER_ANY @YA' lookup mark_err @ALIF_MAQSURA' lookup mark_err;
    ignore sub @AR_LETTER_ANY @YA_MAQSURA_LIG' @AR_LETTER_ANY;
    sub @AR_LETTER_ANY @YA_MAQSURA_LIG' lookup mark_err;

    # Law 4a: Tanween-Fath forbidden Alif after `ا + ء` at word end (`سماءاً`, `مساءا`, ignoring `سماءان`)
    ignore sub @ALEF' @HAMZA_LINE' @ALEF' @AR_LETTER_ANY;
    sub @ALEF' lookup mark_err @HAMZA_LINE' lookup mark_err @ALEF' lookup mark_err;

    # Law 4b: Tanween-Fath forbidden Alif after `أ` at word end (`خطأاً`, `مبدأا`)
    ignore sub @ALEF_HAMZA_ABOVE' @ALEF' @AR_LETTER_ANY;
    sub @ALEF_HAMZA_ABOVE' lookup mark_err @ALEF' lookup mark_err;

    # Law 5: Tanween after connectable letter + `ء` must turn `ء` into `ئـ` (`شيءاً`, `عبءاً` -> `شيئاً`)
    ignore sub @CONNECTABLE' @HAMZA_LINE' @ALEF' @AR_LETTER_ANY;
    sub @CONNECTABLE' lookup mark_err @HAMZA_LINE' lookup mark_err @ALEF' lookup mark_err;

    # Law 6: Terminal Hamza after long vowel (`ا`, `و`, `ي`) must sit on the line `ء`
    ignore sub @YA' @YEH_HAMZA' @AR_LETTER_ANY;
    sub @YA' lookup mark_err @YEH_HAMZA' lookup mark_err;
    ignore sub @YA_YEH_HAMZA_LIG' @AR_LETTER_ANY;
    sub @YA_YEH_HAMZA_LIG' lookup mark_err;

    ignore sub @WAW' @YEH_HAMZA' @AR_LETTER_ANY;
    sub @WAW' lookup mark_err @YEH_HAMZA' lookup mark_err;

    ignore sub @ALEF' @YEH_HAMZA' @AR_LETTER_ANY;
    sub @ALEF' lookup mark_err @YEH_HAMZA' lookup mark_err;

    ignore sub @ALEF' @ALEF_HAMZA_ABOVE' @AR_LETTER_ANY;
    sub @ALEF' lookup mark_err @ALEF_HAMZA_ABOVE' lookup mark_err;

    ignore sub @ALEF' @WAW_HAMZA' @AR_LETTER_ANY;
    sub @ALEF' lookup mark_err @WAW_HAMZA' lookup mark_err;

    # Law 8: Hamza Below (`إ`) forbidden mid-root (only allowed after start, ال, or proclitics و/ف/ب/ك/ل/أ)
    sub @INVALID_BEFORE_HAMZA_BELOW @ALEF_HAMZA_BELOW' lookup mark_err;

    # Law 9: Three consecutive Lams (`للل`) forbidden (`للليل`, `لللغة`, `لللعب`)
    sub @LAM' lookup mark_err @LAM' lookup mark_err @LAM' lookup mark_err;
}} law_general_orthography;

# ---------------------------------------------------------------------------
# CATEGORY 1B: LAW 7 — VOWELIZED MEDIAL HAMZA (Strength of Vowels, NO IgnoreMarks!)
# ---------------------------------------------------------------------------
lookup law_medial_hamza_vowels useExtension {{
    # Kasra (strongest) before `أ` / `ؤ` is ALWAYS wrong anywhere in Arabic (`فِأَةٌ`, `شاطِأ`)
    sub @KASRA_MARKS @ALEF_HAMZA_ABOVE' lookup mark_err;
    sub @KASRA_MARKS @WAW_HAMZA' lookup mark_err;
    # Kasra ON `أ` / `ؤ` inside a word (followed by Arabic letter) -> must be `ئ` (`سُأِلَ`, `رَؤِيسُ`)
    sub @ALEF_HAMZA_ABOVE' lookup mark_err @KASRA_MARKS @AR_LETTER_ANY;
    sub @WAW_HAMZA' lookup mark_err @KASRA_MARKS @AR_LETTER_ANY;

    # Damma beats Fatha/Sukun on `أ` inside a word -> must be `ؤ` (`مُأْمِنٌ`, `مَسْأُولٌ`)
    sub @DAMMA_MARKS @ALEF_HAMZA_ABOVE' lookup mark_err @FATHA_SUKUN_MARKS @AR_LETTER_ANY;
    sub @FATHA_SUKUN_MARKS @ALEF_HAMZA_ABOVE' lookup mark_err @DAMMA_MARKS @AR_LETTER_ANY;
}} law_medial_hamza_vowels;

# ---------------------------------------------------------------------------
# CATEGORY 1C: LAW 10 — FORM VIII & X HAMZA WASL PREFIXES
# ---------------------------------------------------------------------------
lookup law_hamza_wasl_prefixes useExtension {{
    lookupflag IgnoreMarks;
{chr(10).join(prefix_lines)}
}} law_hamza_wasl_prefixes;

# ---------------------------------------------------------------------------
# CATEGORY 1D: OFFICIAL CLOSED TEXTBOOK SETS (10 Nouns, Omitted Alif, Preposition Merges)
# ---------------------------------------------------------------------------
lookup law_official_closed_sets useExtension {{
    lookupflag IgnoreMarks;
{chr(10).join(cat1_closed_lines)}
}} law_official_closed_sets;

# ---------------------------------------------------------------------------
# CATEGORY 2: OFFICIAL SPACING, PROCLITICS & PUNCTUATION LAWS (Amber)
# ---------------------------------------------------------------------------
lookup cat2_closed_spacing useExtension {{
    lookupflag IgnoreMarks;
{chr(10).join(cat2_closed_lines)}
}} cat2_closed_spacing;

lookup cat2_structural_laws useExtension {{
    lookupflag IgnoreMarks;

    # Law 11: All 5 single-letter proclitics (`و، ف، ب، ك، ل`) cannot have a space after them
    ignore sub @AR_LETTER_ANY @PROCLITIC_ISOL' space';
    sub @PROCLITIC_ISOL' lookup mark_warn space' lookup mark_warn @AR_LETTER_ANY;

    # Space before punctuation after an Arabic letter
    sub @AR_LETTER_ANY space' lookup mark_warn @PUNCT_NO_SPACE_BEFORE' lookup mark_warn;

    # Missing space after Arabic punctuation before an Arabic letter
    sub @PUNCT_NEED_SPACE_AFTER' lookup mark_warn @AR_LETTER_ANY;

    # English punctuation (`?`, `,`, `;`) adjacent to Arabic letters
    sub @AR_LETTER_ANY @LATIN_PUNCT_IN_AR' lookup mark_warn;
    sub @LATIN_PUNCT_IN_AR' lookup mark_warn @AR_LETTER_ANY;

    # Double spaces between Arabic words
    sub @AR_LETTER_ANY space' lookup mark_warn space' lookup mark_warn @AR_LETTER_ANY;
}} cat2_structural_laws;

feature calt {{
    lookup law_general_orthography;
    lookup law_medial_hamza_vowels;
    lookup law_hamza_wasl_prefixes;
    lookup law_official_closed_sets;
    lookup cat2_closed_spacing;
    lookup cat2_structural_laws;
}} calt;
"""

    fea_path = DIST_DIR / "arabic_laws.fea"
    fea_path.write_text(fea_laws, encoding="utf-8")
    print(f"Wrote readable official laws `.fea`: {fea_path}")

    # Compile & append Official Arabic Orthography Laws into `calt`
    append_fea_to_gsub(font, fea_laws, feature_tag="calt")

    # Build & wire COMPLETE 6,236-ayat Quran Autocomplete into `liga` (direct binary otTables!)
    quran_lookup_indices = build_whole_quran_gsub_lookups(font, ar_letter_any, shaped_quran)
    wire_feature_lookups(font, "liga", quran_lookup_indices)

    # Use `post` format 3.0 so 44,000 synthetic `qt.*` glyph names don't bloat the TTF
    font["post"].formatType = 3.0

    rename_font(font, family="Arabic Proof", subfamily="Regular")

    ttf_path = DIST_DIR / "ArabicProof.ttf"
    woff2_path = DIST_DIR / "ArabicProof.woff2"

    print("Saving TTF ...", flush=True)
    font.flavor = None
    font.save(ttf_path)
    print(f"Saved TTF ({ttf_path.stat().st_size:,} bytes) at {time.perf_counter() - t0:.1f}s. Saving WOFF2 ...", flush=True)

    font.flavor = "woff2"
    font.save(woff2_path)

    dt = time.perf_counter() - t0
    print(f"Done in {dt:.1f}s!")
    print(f"Total glyphs:       {len(font.getGlyphOrder()):,} / 65,535")
    print(f"Total GSUB lookups: {len(font['GSUB'].table.LookupList.Lookup):,} / 65,535")
    print(f"Built desktop font: {ttf_path} ({ttf_path.stat().st_size:,} bytes)")
    print(f"Built web font:     {woff2_path} ({woff2_path.stat().st_size:,} bytes)")


if __name__ == "__main__":
    main()
