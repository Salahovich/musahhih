"""
Arabic Proof MVP + Quran 1-Word Ghost Autocomplete (with Full Tashkeel)
=======================================================================
Builds an OpenType color font (`Arabic Proof MVP`) from IBM Plex Sans Arabic
containing TWO zero-JS features that work across browsers and OS apps:

  1. `calt` (default ON) — Proofreading MVP:
       Flags standalone `و` + space + Arabic letter (e.g., "و كتب")
       with a colored underline while ignoring words ending in `و`
       ("أو كتب", "ذو علم", "هو كتب", "يدعو الناس").

  2. `liga` (default ON) — Quran 1-Word Ghost Autocomplete (with Tashkeel):
       Loads verified Tanzil verses from `data/quran_subset.json`, extracts
       unambiguous 2-word / 3-word prefixes -> next single vowelized word,
       and shows that next word in semi-transparent ghost text when you type
       a trailing space (e.g., "بسم الله " -> faded "الرَّحْمَٰنِ").
       As soon as you type the next letter, the ghost suggestion vanishes!

Output files:
  dist/arabic_proof_mvp.fea  <- human-readable OpenType rules we compiled
  dist/ArabicProofMVP.ttf    <- installable desktop font (Windows / macOS)
  dist/ArabicProofMVP.woff2  <- compressed web font (browsers)
"""

import copy
import json
import re
from collections import defaultdict
from pathlib import Path

import uharfbuzz as hb
from fontTools.colorLib.builder import buildCOLR, buildCPAL
from fontTools.feaLib.builder import addOpenTypeFeaturesFromString
from fontTools.pens.ttGlyphPen import TTGlyphPen
from fontTools.ttLib import TTFont
from fontTools.ttLib.tables._g_l_y_f import Glyph, GlyphComponent

BASE_FONT_PATH = Path("fonts/IBMPlexSansArabic-Regular.ttf")
QURAN_DATA_PATH = Path("data/quran_subset.json")
DIST_DIR = Path("dist")
DIST_DIR.mkdir(exist_ok=True)

# Underline geometry in font units (IBM Plex Sans Arabic: UPM=1000, waw yMin=-240)
UNDERLINE_Y_BOTTOM = -330
UNDERLINE_Y_TOP = -265
UNDERLINE_OVERLAP = 20

# CPAL color palettes — each palette has 2 slots:
#   slot 0: Proofreading underline color
#   slot 1: Quran ghost-text suggestion color (supports full RGBA transparency!)
PALETTES = [
    [(0.898, 0.282, 0.302, 1.0), (0.580, 0.639, 0.722, 0.48)],  # 0: Red + Soft Slate ghost
    [(0.961, 0.620, 0.043, 1.0), (0.180, 0.780, 0.480, 0.55)],  # 1: Amber + Emerald ghost
    [(0.231, 0.510, 0.965, 1.0), (0.376, 0.647, 0.980, 0.55)],  # 2: Blue + Sky ghost
]

MAX_SUGGESTION_WORDS = 5

# Generic everyday single Arabic words that should NOT trigger Quran autocomplete
# on their own (they still work as part of 2-word or 3-word triggers!).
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
    "وهو", "وهم", "فلا", "فما", "ألا", "الا", "ولم", "ولن", "وقد", "فقد",
}

TASHKEEL_RE = re.compile(r"[\u064B-\u065F\u0670\u06D6-\u06ED]")


def strip_tashkeel(text: str) -> str:
    return TASHKEEL_RE.sub("", text)


def strip_hamza_alef(text: str) -> str:
    return text.replace("أ", "ا").replace("إ", "ا").replace("آ", "ا")


# ---------------------------------------------------------------------------
# STEP 1: Shape Arabic strings with HarfBuzz on the base font
# ---------------------------------------------------------------------------
def make_hb_font(font_path: Path) -> hb.Font:
    blob = hb.Blob(font_path.read_bytes())
    return hb.Font(hb.Face(blob))


# Mandatory Arabic lam-alef ligatures (keep these in ghost suggestions;
# avoid optional presentation ligatures like `يـر` inside MultipleSubst so
# every letter keeps its own Base anchor for pixel-perfect tashkeel!).
LAM_ALEF_PAIRS = {
    ("uniFEDF", "uniFE82"): "uniFEF5",  # لـ + ـآ -> لآ (isol)
    ("uniFEE0", "uniFE82"): "uniFEF6",  # ـلـ + ـآ -> ـلآ (fina)
    ("uniFEDF", "uniFE84"): "uniFEF7",  # لـ + ـأ -> لأ (isol)
    ("uniFEE0", "uniFE84"): "uniFEF8",  # ـلـ + ـأ -> ـلأ (fina)
    ("uniFEDF", "uniFE88"): "uniFEF9",  # لـ + ـإ -> لإ (isol)
    ("uniFEE0", "uniFE88"): "uniFEFA",  # ـلـ + ـإ -> ـلإ (fina)
    ("uniFEDF", "uniFE8E"): "uniFEFB",  # لـ + ـا -> لا (isol)
    ("uniFEE0", "uniFE8E"): "uniFEFC",  # ـلـ + ـا -> ـلا (fina)
}


def shape_logical_glyphs(
    hb_font: hb.Font,
    text: str,
    features: dict | None = None,
    keep_only_lam_alef: bool = False,
) -> list[str]:
    """Return exact shaped glyph names in logical (typing) order."""
    buf = hb.Buffer()
    buf.add_str(text)
    buf.guess_segment_properties()
    hb.shape(hb_font, buf, features or {})
    names = [hb_font.glyph_to_string(info.codepoint) for info in buf.glyph_infos]
    if buf.direction == "rtl":
        names.reverse()

    if not keep_only_lam_alef:
        return names

    # Re-apply ONLY mandatory lam-alef ligatures (even if marks sit between lam and alef!)
    out: list[str] = []
    i = 0
    while i < len(names):
        if names[i] in ("uniFEDF", "uniFEE0"):
            # Look ahead past any tashkeel marks between lam and the following alef
            j = i + 1
            between_marks = []
            while j < len(names) and names[j].startswith("uni06") and names[j] not in (
                "uni0627", "uni0623", "uni0625", "uni0622"
            ):
                # Check if it's a combining mark (064B..0670 or shadda ligature uni0651xxxx)
                if len(names[j]) >= 7 and (
                    names[j].startswith(("uni064B", "uni064C", "uni064D", "uni064E", "uni064F",
                                         "uni0650", "uni0651", "uni0652", "uni0653", "uni0670"))
                ):
                    between_marks.append(names[j])
                    j += 1
                else:
                    break
            if j < len(names) and (names[i], names[j]) in LAM_ALEF_PAIRS:
                out.append(LAM_ALEF_PAIRS[(names[i], names[j])])
                out.extend(between_marks)
                i = j + 1
                continue
        out.append(names[i])
        i += 1
    return out


# ---------------------------------------------------------------------------
# STEP 2: Collect all Arabic letter glyphs (for word-boundary guards)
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


# ---------------------------------------------------------------------------
# STEP 3: Extract 1-word / 2-word / 3-word -> up to 5-word Quran triggers
# ---------------------------------------------------------------------------
def _longest_common_prefix(seqs: list[tuple[str, ...]]) -> tuple[str, ...]:
    """Return the longest common leading word tuple shared by all continuations."""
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
    Read verified Tanzil verses and build a clean, deterministic list of
    (plain_trigger_phrase, next_up_to_5_vowelized_words) pairs:
      - Supports 1-word triggers (e.g. `بسم ` -> `اللَّهِ الرَّحْمَٰنِ الرَّحِيمِ`)
        whenever distinctive (not a generic stopword) and unambiguous!
      - Supports 2-word and 3-word triggers for disambiguation & smooth word-by-word
        chaining as the user keeps typing.
      - If a prefix matches multiple verses that still share leading word(s)
        (e.g. `قل أعوذ ` -> `بِرَبِّ`), suggests their longest common word prefix.
      - Adds bare-alif keyboard aliases (e.g. `اياك ` for `إياك `) if unambiguous.
      - Sorted longest-first (3-word -> 2-word -> 1-word) so specific triggers win.
    """
    data = json.loads(quran_path.read_text(encoding="utf-8"))
    ctx: dict[int, dict[tuple[str, ...], list[tuple[str, ...]]]] = {
        1: defaultdict(list),
        2: defaultdict(list),
        3: defaultdict(list),
    }

    for v in data["verses"]:
        words = v["text"].split()
        plain = [strip_tashkeel(w) for w in words]
        for i in range(1, len(words)):
            continuation = tuple(words[i : i + max_words])
            for n in (1, 2, 3):
                if i >= n:
                    key = tuple(plain[i - n : i])
                    ctx[n][key].append(continuation)

    triggers: dict[str, str] = {}

    # 1. Add 1-word triggers (skip generic everyday Arabic stopwords)
    for k1, conts in ctx[1].items():
        if k1[0] in GENERIC_1WORD_STOPWORDS or strip_hamza_alef(k1[0]) in GENERIC_1WORD_STOPWORDS:
            continue
        lcp = _longest_common_prefix(conts)
        if lcp:
            triggers[k1[0]] = " ".join(lcp)

    # 2. Add 2-word triggers (either new, or giving a longer/more specific continuation than 1-word)
    for k2, conts in ctx[2].items():
        lcp = _longest_common_prefix(conts)
        if lcp:
            triggers[" ".join(k2)] = " ".join(lcp)

    # 3. Add 3-word triggers whenever the 2-word suffix was ambiguous or shorter
    for k3, conts in ctx[3].items():
        lcp = _longest_common_prefix(conts)
        if not lcp:
            continue
        parent_lcp = _longest_common_prefix(ctx[2][k3[1:]])
        if len(lcp) > len(parent_lcp):
            triggers[" ".join(k3)] = " ".join(lcp)

    # 4. Add bare-alif keyboard convenience aliases (e.g., `اياك` -> `إياك`, `انعمت` -> `أنعمت`)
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

    # Sort longest triggers first (3-word -> 2-word -> 1-word) so longer matches win!
    return sorted(triggers.items(), key=lambda kv: (-len(kv[0].split()), -len(kv[0]), kv[0]))


# ---------------------------------------------------------------------------
# STEP 4: Glyph geometry helpers (underline bars + monochrome fallbacks)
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
        comp.flags = 0x0002  # ARGS_ARE_XY_VALUES
        g.components.append(comp)
    return g


def register_glyph(font: TTFont, name: str, glyph: Glyph, adv_width: int, lsb: int, gdef_class: int):
    font["glyf"][name] = glyph
    font["hmtx"][name] = (adv_width, lsb)
    order = font.getGlyphOrder()
    if name not in order:
        order.append(name)
        font.setGlyphOrder(order)
    font["GDEF"].table.GlyphClassDef.classDefs[name] = gdef_class


def add_underlined_variant(font: TTFont, base_glyph: str, variant_name: str, bar_name: str):
    adv_width, lsb = font["hmtx"][base_glyph]
    bar_x0 = -UNDERLINE_OVERLAP
    bar_x1 = adv_width + UNDERLINE_OVERLAP

    register_glyph(
        font,
        bar_name,
        make_rect_glyph(bar_x0, UNDERLINE_Y_BOTTOM, bar_x1, UNDERLINE_Y_TOP),
        adv_width,
        bar_x0,
        gdef_class=1,
    )
    if font["glyf"][base_glyph].numberOfContours == 0:
        fallback = make_composite_glyph([bar_name])
    else:
        fallback = make_composite_glyph([base_glyph, bar_name])
    register_glyph(font, variant_name, fallback, adv_width, lsb, gdef_class=1)


def add_ghost_variant(font: TTFont, base_glyph: str) -> str:
    """
    Create `<base_glyph>.ghost` preserving exact advanceWidth and lsb.
    Note: Any GDEF class-2 Ligature (like `لا` `uniFEFB`) is promoted to class 1
    (Base) for `.ghost` so HarfBuzz never pulls marks from later words in a
    MultipleSubst expansion back onto the ligature!
    """
    ghost_name = f"{base_glyph}.ghost"
    if ghost_name in font["glyf"]:
        return ghost_name

    adv_width, lsb = font["hmtx"][base_glyph]
    orig_class = font["GDEF"].table.GlyphClassDef.classDefs.get(base_glyph, 1)
    gdef_class = 3 if orig_class == 3 else 1  # Keep Marks as 3; Bases & Ligatures as 1

    if font["glyf"][base_glyph].numberOfContours == 0:
        glyph = Glyph()
    else:
        glyph = make_composite_glyph([base_glyph])

    register_glyph(font, ghost_name, glyph, adv_width, lsb, gdef_class=gdef_class)
    return ghost_name


# ---------------------------------------------------------------------------
# STEP 5: Copy GPOS anchors & kerning to variant glyphs (pixel-perfect tashkeel!)
# ---------------------------------------------------------------------------
def _append_coverage_records(font: TTFont, coverage, records: list, base_to_variants: dict[str, list[str]]):
    """Append variant glyphs + deep-copied parallel records in ascending GID order."""
    additions = []
    for orig, rec in zip(coverage.glyphs, records):
        for var in base_to_variants.get(orig, ()):
            additions.append((font.getGlyphID(var), var, copy.deepcopy(rec)))
    additions.sort(key=lambda item: item[0])
    for _, var, rec_copy in additions:
        coverage.glyphs.append(var)
        records.append(rec_copy)


def copy_gpos_for_variants(font: TTFont, base_to_variants: dict[str, list[str]]):
    """
    Duplicate GPOS positioning (PairPos kerning, MarkBasePos, MarkLigPos, MarkMarkPos)
    from original glyphs onto their `.warn` and `.ghost` variants.
    This guarantees Arabic tashkeel (fatha, shadda, sukun, dagger alif) lands on the
    exact same (x, y) pixel offsets as normal Arabic text!
    """
    if "GPOS" not in font:
        return

    gpos = font["GPOS"].table
    for lookup in gpos.LookupList.Lookup:
        for st in lookup.SubTable:
            # Type 2: PairPos (kerning)
            if lookup.LookupType == 2:
                if st.Format == 1:
                    # First, mirror SecondGlyph entries inside existing PairSets if needed,
                    # and create matching PairSets for variant FirstGlyphs (for ghost+ghost pairs)
                    new_firsts = []
                    for orig_first, pair_set in zip(st.Coverage.glyphs, st.PairSet):
                        for var_first in base_to_variants.get(orig_first, ()):
                            # Match suffix so `.ghost` kerns with `.ghost`
                            suffix = var_first[len(orig_first) :]
                            new_ps = copy.deepcopy(pair_set)
                            new_pvrs = []
                            for pvr in pair_set.PairValueRecord:
                                cand = pvr.SecondGlyph + suffix
                                if cand in base_to_variants.get(pvr.SecondGlyph, ()):
                                    pvr_copy = copy.deepcopy(pvr)
                                    pvr_copy.SecondGlyph = cand
                                    new_pvrs.append((font.getGlyphID(cand), pvr_copy))
                            if new_pvrs:
                                new_pvrs.sort(key=lambda item: item[0])
                                new_ps.PairValueRecord = [p for _, p in new_pvrs]
                                new_ps.PairValueCount = len(new_ps.PairValueRecord)
                                new_firsts.append((font.getGlyphID(var_first), var_first, new_ps))
                    new_firsts.sort(key=lambda item: item[0])
                    for _, var_first, new_ps in new_firsts:
                        st.Coverage.glyphs.append(var_first)
                        st.PairSet.append(new_ps)
                    st.PairSetCount = len(st.PairSet)
                elif st.Format == 2:
                    # Class-based kerning: copy class assignments & extend Coverage
                    for orig, vars_list in base_to_variants.items():
                        if orig in st.ClassDef1.classDefs:
                            c1 = st.ClassDef1.classDefs[orig]
                            for v in vars_list:
                                st.ClassDef1.classDefs[v] = c1
                        if orig in st.ClassDef2.classDefs:
                            c2 = st.ClassDef2.classDefs[orig]
                            for v in vars_list:
                                st.ClassDef2.classDefs[v] = c2
                    cov_add = []
                    for orig in st.Coverage.glyphs:
                        for v in base_to_variants.get(orig, ()):
                            cov_add.append((font.getGlyphID(v), v))
                    cov_add.sort(key=lambda item: item[0])
                    st.Coverage.glyphs.extend(v for _, v in cov_add)

            # Type 4: MarkBasePos (tashkeel marks on Arabic base letters)
            elif lookup.LookupType == 4 and st.Format == 1:
                _append_coverage_records(font, st.MarkCoverage, st.MarkArray.MarkRecord, base_to_variants)
                st.MarkArray.MarkCount = len(st.MarkArray.MarkRecord)
                _append_coverage_records(font, st.BaseCoverage, st.BaseArray.BaseRecord, base_to_variants)
                st.BaseArray.BaseCount = len(st.BaseArray.BaseRecord)

            # Type 5: MarkLigPos — promote ComponentRecord[0] of ghost lam-alef ligatures
            # into the matching MarkBasePos (Lookup 2) so they behave cleanly as Base glyphs!
            elif lookup.LookupType == 5 and st.Format == 1:
                from fontTools.ttLib.tables import otTables

                # Find the MarkBasePos lookup with matching MarkCoverage (Lookup 2 in IBM Plex)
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
                    for orig_lig, lig_attach in zip(st.LigatureCoverage.glyphs, st.LigatureArray.LigatureAttach):
                        if not lig_attach.ComponentRecord:
                            continue
                        comp0 = lig_attach.ComponentRecord[0]
                        for var in base_to_variants.get(orig_lig, ()):
                            if var not in target_mbp.BaseCoverage.glyphs:
                                base_rec = otTables.BaseRecord()
                                base_rec.BaseAnchor = copy.deepcopy(comp0.LigatureAnchor)
                                lig_additions.append((font.getGlyphID(var), var, base_rec))
                    lig_additions.sort(key=lambda item: item[0])
                    for _, var, base_rec in lig_additions:
                        target_mbp.BaseCoverage.glyphs.append(var)
                        target_mbp.BaseArray.BaseRecord.append(base_rec)
                    target_mbp.BaseArray.BaseCount = len(target_mbp.BaseArray.BaseRecord)

            # Type 6: MarkMarkPos (stacked marks like fatha + dagger alif in `الرَّحْمَٰنِ`)
            elif lookup.LookupType == 6 and st.Format == 1:
                _append_coverage_records(font, st.Mark1Coverage, st.Mark1Array.MarkRecord, base_to_variants)
                st.Mark1Array.MarkCount = len(st.Mark1Array.MarkRecord)
                _append_coverage_records(font, st.Mark2Coverage, st.Mark2Array.Mark2Record, base_to_variants)
                st.Mark2Array.Mark2Count = len(st.Mark2Array.Mark2Record)


# ---------------------------------------------------------------------------
# STEP 6: Compile .fea and APPEND lookups to existing GSUB safely
# ---------------------------------------------------------------------------
def _shift_sublookup_indices(lookup, offset: int):
    """Shift nested SubstLookupRecord indices inside Type 6 / Type 7 (Extension) lookups."""
    for st in lookup.SubTable:
        target = st.ExtSubTable if lookup.LookupType == 7 else st
        for rec in getattr(target, "SubstLookupRecord", []):
            rec.LookupListIndex += offset
        # Format 1 & 2 ChainContextSubst store records inside ChainSubRuleSet / ChainSubClassSet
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


def append_fea_to_gsub(font: TTFont, fea_code: str, feature_tags: tuple[str, ...] = ("calt", "liga")):
    """Compile `fea_code` on a dummy font and append lookups into the real font's GSUB."""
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

    for tag in feature_tags:
        new_indices = []
        for fr in new_gsub.FeatureList.FeatureRecord:
            if fr.FeatureTag == tag:
                for idx in fr.Feature.LookupListIndex:
                    shifted = idx + base_lookup_count
                    if shifted not in new_indices:
                        new_indices.append(shifted)
        for fr in orig_gsub.FeatureList.FeatureRecord:
            if fr.FeatureTag == tag:
                fr.Feature.LookupListIndex.extend(new_indices)
        print(f"Wired feature `{tag}` -> appended lookup indices: {new_indices}")

    print(
        f"Total GSUB lookups: {len(orig_gsub.LookupList.Lookup)} "
        f"(base {base_lookup_count} + added {len(new_gsub.LookupList.Lookup)})"
    )


def rename_font(font: TTFont, family: str, subfamily: str = "Regular"):
    ps_name = f"{family.replace(' ', '')}-{subfamily}"
    replacements = {
        1: family,
        2: subfamily,
        3: f"0.200;MVP;{ps_name}",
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
    print(f"Loading base font: {BASE_FONT_PATH}")
    font = TTFont(BASE_FONT_PATH)
    hb_font = make_hb_font(BASE_FONT_PATH)

    if "DSIG" in font:
        del font["DSIG"]

    # 1. Collect Arabic letter glyphs for word-boundary guards
    ar_letters = collect_arabic_letter_glyphs(font)
    print(f"Collected {len(ar_letters)} Arabic letter glyphs for @AR_LETTER")

    # 2. Extract verified 1-word Quran autocomplete triggers
    quran_triggers = extract_quran_triggers(QURAN_DATA_PATH)
    print(f"Extracted {len(quran_triggers)} unambiguous Quran triggers from {QURAN_DATA_PATH}")

    # Shape all triggers & target words through HarfBuzz on the base font
    shaped_rules: list[tuple[str, str, list[str], list[str]]] = []
    needed_ghost_bases: set[str] = set()
    for phrase, target_word in quran_triggers:
        trig_glyphs = shape_logical_glyphs(hb_font, phrase)
        # Shape target suggestion with `rlig: False` + mandatory lam-alef ligatures only,
        # so every letter keeps clean Base mark anchors inside MultipleSubst!
        targ_glyphs = shape_logical_glyphs(
            hb_font, target_word, features={"rlig": False}, keep_only_lam_alef=True
        )
        if ".notdef" in trig_glyphs or ".notdef" in targ_glyphs:
            continue
        shaped_rules.append((phrase, target_word, trig_glyphs, targ_glyphs))
        needed_ghost_bases.update(targ_glyphs)

    print(f"Prepared {len(shaped_rules)} shaped Quran rules using {len(needed_ghost_bases)} unique ghost glyphs")

    # 3. Create new glyphs:
    #    - Proofreading underlined variants: uni0648.warn, space.warn
    #    - Ghost autocomplete variants: <g>.ghost for every base/ligature/mark glyph used in suggestions
    base_to_variants: dict[str, list[str]] = defaultdict(list)

    add_underlined_variant(font, "uni0648", "uni0648.warn", "bar.waw")
    add_underlined_variant(font, "space", "space.warn", "bar.space")
    base_to_variants["uni0648"].append("uni0648.warn")

    colr_layers: dict[str, list[tuple[str, int]]] = {
        "uni0648.warn": [("uni0648", 0xFFFF), ("bar.waw", 0)],
        "space.warn": [("bar.space", 0)],
    }

    for g in sorted(needed_ghost_bases):
        ghost_name = add_ghost_variant(font, g)
        base_to_variants[g].append(ghost_name)
        # Palette index 1 = semi-transparent ghost color (RGBA)
        if font["glyf"][g].numberOfContours != 0:
            colr_layers[ghost_name] = [(g, 1)]

    # Rebuild fontTools' cached glyphName->GID map before sorting GPOS coverage arrays
    font.getReverseGlyphMap(rebuild=True)

    # 4. Copy GPOS anchors & kerning onto `.warn` and `.ghost` glyphs
    copy_gpos_for_variants(font, base_to_variants)

    # 5. Build COLR v0 + CPAL color tables
    font["COLR"] = buildCOLR(colr_layers, version=0)
    font["CPAL"] = buildCPAL(PALETTES)

    # 6. Generate human-readable OpenType `.fea` code
    #    Deduplicate MultipleSubst lookups by target glyph tuple!
    target_to_lookup: dict[tuple[str, ...], str] = {}
    ghost_lookup_blocks: list[str] = []
    quran_rule_lines: list[str] = []

    for phrase, target_word, trig_glyphs, targ_glyphs in shaped_rules:
        key = tuple(targ_glyphs)
        if key not in target_to_lookup:
            lk_name = f"ghost_{len(target_to_lookup)}"
            target_to_lookup[key] = lk_name
            ghost_seq = " ".join(f"{g}.ghost" for g in targ_glyphs)
            ghost_lookup_blocks.append(
                f"lookup {lk_name} {{\n"
                f"    # -> {target_word}\n"
                f"    sub space by space {ghost_seq};\n"
                f"}} {lk_name};"
            )

        lk_name = target_to_lookup[key]
        trig_seq = " ".join(trig_glyphs)
        # Word-boundary guard before the first trigger word, then expand trailing space
        quran_rule_lines.append(f"    # {phrase} -> {target_word}")
        quran_rule_lines.append(f"    ignore sub @AR_LETTER {trig_seq} space';")
        quran_rule_lines.append(f"    sub {trig_seq} space' lookup {lk_name};")

    ar_class_str = " ".join(ar_letters)
    ghost_lookups_str = "\n\n".join(ghost_lookup_blocks)
    quran_rules_str = "\n".join(quran_rule_lines)

    fea_code = f"""# Auto-generated OpenType Feature File for Arabic Proof MVP + Quran Autocomplete
# - Feature `calt` (ON by default): Proofreading rule (`و ` spacing underline)
# - Feature `liga` (ON by default): Quran 1-word ghost-text autocomplete with tashkeel

@AR_LETTER = [{ar_class_str}];

# ---------------------------------------------------------------------------
# PART 1: Proofreading MVP (`و ` spacing rule)
# ---------------------------------------------------------------------------
lookup mark_warn {{
    sub uni0648 by uni0648.warn;
    sub space by space.warn;
}} mark_warn;

lookup rule_waw_space {{
    lookupflag IgnoreMarks;
    ignore sub @AR_LETTER uni0648' space';
    sub uni0648' lookup mark_warn space' lookup mark_warn @AR_LETTER;
}} rule_waw_space;

# ---------------------------------------------------------------------------
# PART 2: Quran 1-Word Ghost Autocomplete (MultipleSubst targets)
# ---------------------------------------------------------------------------
{ghost_lookups_str}

# Only triggers on a `space` glyph (O(1) skip on all Arabic letters!)
# and immediately exits if another Arabic letter already follows the space.
lookup quran_autocomplete useExtension {{
    lookupflag IgnoreMarks;
    ignore sub space' @AR_LETTER;
{quran_rules_str}
}} quran_autocomplete;

feature calt {{
    lookup rule_waw_space;
}} calt;

feature liga {{
    lookup quran_autocomplete;
}} liga;
"""

    fea_path = DIST_DIR / "arabic_proof_mvp.fea"
    fea_path.write_text(fea_code, encoding="utf-8")
    print(f"Wrote readable OpenType rules to: {fea_path} ({len(target_to_lookup)} unique target words)")

    # 7. Append compiled GSUB lookups into the font
    append_fea_to_gsub(font, fea_code, feature_tags=("calt", "liga"))

    # 8. Rename font & export TTF + WOFF2
    rename_font(font, family="Arabic Proof MVP", subfamily="Regular")

    ttf_path = DIST_DIR / "ArabicProofMVP.ttf"
    woff2_path = DIST_DIR / "ArabicProofMVP.woff2"

    font.flavor = None
    font.save(ttf_path)

    font.flavor = "woff2"
    font.save(woff2_path)

    print(f"Total glyphs:       {len(font.getGlyphOrder())} / 65,535")
    print(f"Built desktop font: {ttf_path} ({ttf_path.stat().st_size:,} bytes)")
    print(f"Built web font:     {woff2_path} ({woff2_path.stat().st_size:,} bytes)")


if __name__ == "__main__":
    main()
