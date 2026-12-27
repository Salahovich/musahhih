"""
Learn spelling rules and word classes from clean text -> data/model.json

Spelling is a noisy-channel model compiled to a decision trie:
  1. For every common word, generate the ways people mistype it (dropped hamza,
     ة/ه, ى/ي, و/وا, ض/ظ, missing space ...).
  2. A typed form is an error when it is much rarer than the word it stands for
     and never occurs in the Quran.
  3. Forms are folded into the shortest prefix (or suffix) that still separates
     errors from real words, so the rules also cover words never seen here.

Only Wikipedia and the Quran are used. QALB/ZAEBUC are for scoring only.
"""

import json
import pickle
import re
import sys
from collections import Counter, defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from arabicproof.words import CLOSED, NOT_DUAL, NOT_PLURAL, cl  # noqa: E402
from tools.morphology import DB as CAMEL_DB, KEY as CAMEL_KEY, Morphology  # noqa: E402

COUNTS = ROOT / "corpora/cache/wiki_counts.pkl"
QURAN = ROOT / "data/quran_full.json"
OUT = ROOT / "data/model.json"

MARKS = re.compile("[\u064B-\u065F\u0670\u06D6-\u06ED\u0640]")
FOLD_ALEF = str.maketrans("أإآٱ", "اااا")
AL = ("ال", "وال", "فال", "بال", "كال", "لل", "وبال", "ولل")

# Hollow verbs with و. Most others also have a form II (يزوّر) that keeps the و.
HOLLOW_W = set("كون قول عود قوم موت زول دوم فوز نوم ذوق صوم".split())

# Real words that look like a swapped letter: موقَّت، برَويّة and two names
NOT_SWAPPED = re.compile("ضاهر|موقت|روية$|القبايل")

MIN_COUNT = 30  # how common the intended word must be
RATIO = 5  # how much rarer the typed form must be
ERROR_RATE = 0.1  # assumed share of a word's uses that are mistyped
PRECISION = 0.95  # required estimated precision of every trie node
MAX_RULES = 20000
REAL_COUNT = 12  # a form this common, and no known mistake, is a real word


def skeleton(w):
    w = w.translate(FOLD_ALEF)
    if w.endswith("ة"):
        return w[:-1] + "ه"
    if w.endswith("ى"):
        return w[:-1] + "ي"
    if w.endswith("وا"):
        return w[:-1]
    return w


def typed_forms(w):
    """{typed form: (side, weight)} for the ways `w` gets mistyped."""
    out = {}
    bare = w.translate(FOLD_ALEF)

    def add(t, side, weight=1.0):
        if t != w and len(t) > 1:
            out.setdefault(t, (side, weight))

    add(bare, "prefix")
    for i, c in enumerate(w[:4]):
        if c == "أ":
            add(w[:i] + "إ" + w[i + 1 :], "prefix", 0.1)
        elif c in "إآ":
            add(w[:i] + "أ" + w[i + 1 :], "prefix", 0.1)
        elif c == "ا" and i + 1 < len(w):
            add(w[:i] + "إ" + w[i + 1 :], "prefix", 0.1)
            add(w[:i] + "أ" + w[i + 1 :], "prefix", 0.1)
    for x in (w, bare):
        if x[-1] == "ة":
            add(x[:-1] + "ه", "suffix")
        elif x[-1] == "ه":
            add(x[:-1] + "ة", "suffix")
        elif x[-1] == "ي":
            add(x[:-1] + "ى", "suffix")
        elif x[-1] == "ى":
            add(x[:-1] + "ي", "suffix")
        elif x.endswith("وا"):
            add(x[:-1], "suffix")
        elif x[-1] == "و":
            add(x + "ا", "suffix")
    return out


def swapped_forms(w):
    """Letter confusions, matched as whole words only."""
    for a, b in (("ض", "ظ"), ("ظ", "ض"), ("ؤ", "و"), ("ئ", "ي"), ("ذ", "د"), ("ث", "ت")):
        if w.count(a) == 1:
            yield w.replace(a, b)


def ratio(t, w, uni):
    """How much rarer than `w` the form `t` must be to count as a mistake of `w`."""
    if t[-1] == "ي" and w[-1] == "ى" and re.match("[وفس]?[يتنأ]", t):
        return 10**9  # يسمي and يسمى are both verbs
    if t[-1] == "ه" and w[-1] == "ة":
        owned = uni.get(t[:-1] + "ها", 0) + uni.get(t[:-1] + "هم", 0)
        if owned * 20 >= uni[w] or owned >= 0.3 * uni.get(t, 0) >= 6:
            return 10**9  # بلده can be "his town"
    if t[-1] == "ة" and w[-1] == "ه":
        bare = re.sub("^[وف]?[بلك]?", "", t)
        if max(uni.get("ال" + x, 0) for x in (t, t[1:], bare)) >= 20:
            return 10**9  # العملة exists, so لعملة is a noun and not "his work"
    if t[-1] == "ى" and w[-1] == "ي":
        if uni.get(t[:-1] + "اه", 0) + uni.get(t[:-1] + "اها", 0) >= 0.1 * uni.get(t, 0) > 1:
            return 10**9  # بناه exists, so بنى is a verb
    if sum(map(t.count, "أإآ")) >= sum(map(w.count, "أإآ")) and t[-1] == w[-1]:
        # People drop hamzas; a typed one is deliberate, except in الإنتخاب، إستخدام
        if uni.get(t, 0) >= 60 and not re.match("[وفبلك]*(ال|لل)?إ(ن|ست|.ت)", t):
            return 10**9
        return 40
    return RATIO


def learn_spelling(uni, quran):
    by_skeleton = defaultdict(list)
    for w, c in uni.items():
        if len(w) > 1:
            by_skeleton[skeleton(w)].append((c, w))

    errors = {"prefix": {}, "suffix": {}}
    for w, c in uni.items():
        if c < MIN_COUNT or len(w) < 2:
            continue
        for t, (side, weight) in typed_forms(w).items():
            if t in quran or uni.get(t, 0) * ratio(t, w, uni) >= c:
                continue
            if max(by_skeleton[skeleton(t)])[1] == w:
                errors[side][t] = c * weight
    # و + a real word is a real word: وكأن، وعلي، لأمة
    for side in errors.values():
        for t in [t for t in side if t[0] in "وفبلك" and uni.get(t, 0) >= 20]:
            rest = t[1:]
            if uni.get(rest, 0) >= 200 and not any(rest in e for e in errors.values()):
                del side[t]
    all_errors = set(errors["prefix"]) | set(errors["suffix"])

    rules, real = [], {"prefix": set(), "suffix": set()}
    for side, forms in errors.items():

        def group(t):
            return "suffix_al" if side == "suffix" and t.startswith(AL) else side

        def keys(t):
            if side == "prefix":
                s = t + "$"
                return [s[:i] for i in range(2, len(s) + 1)]
            s = "^" + t
            return [s[-i:] for i in range(2, len(s) + 1)]

        err, kinds, ok = defaultdict(float), Counter(), defaultdict(float)
        for t, m in forms.items():
            for k in keys(t):
                err[group(t), k] += m
                kinds[group(t), k] += 1
        for t, c in [*uni.items(), *((q, 1e9) for q in quran)]:
            if len(t) < 2 or t in all_errors or c < 3:
                continue
            for k in keys(t):
                if (group(t), k) in err:
                    ok[group(t), k] += c
        found = {}
        for t in forms:
            for k in keys(t):
                g = (group(t), k)
                p = ERROR_RATE * err[g] / (ERROR_RATE * err[g] + ok[g])
                if p >= PRECISION and (kinds[g] >= 2 or len(k) == len(t) + 1):
                    found[g] = err[g]
                    break
        rules += [(m, g, k) for (g, k), m in found.items()]
        # Real words that a short rule would catch by accident (التنبيه، الكره)
        for t, c in uni.items():
            if c >= REAL_COUNT and len(t) > 1 and t not in all_errors:
                if any((group(t), k) in found for k in keys(t)):
                    real[side].add(t)
    rules.sort(key=lambda r: (-r[0], r[1], r[2]))

    out = {"prefix": [], "suffix": [], "suffix_al": []}
    for _, g, k in rules[:MAX_RULES]:
        # A suffix rule that reaches the word start is a whole word
        if k.startswith("^"):
            out["prefix"].append(k[1:] + "$")
        else:
            out[g].append(k)

    out["real_prefix"], out["real_suffix"] = sorted(real["prefix"]), sorted(real["suffix"])

    swaps = {}
    for w, c in uni.items():
        if c < 200 or len(w) < 3:
            continue
        for t in swapped_forms(w):
            if t not in quran and not NOT_SWAPPED.search(t) and uni.get(t, 0) * 50 < c:
                swaps[t + "$"] = c
    out["swap"] = sorted(swaps, key=lambda t: -swaps[t])[:4000]
    return out


def learn_joined(uni, big, quran):
    """`لايوجد` for `لا يوجد`: the pair is common, the joined form is rare."""
    out = {}
    for (a, b), c in big.items():
        # مازال، مادام are commonly written as one word
        if b.startswith(("زال", "دام", "ليس")):
            continue
        if a in ("لا", "ما", "يا", "ولا", "وما") and len(b) > 2 and c >= 20:
            j = a + b
            if uni.get(j, 0) * RATIO < c and j not in quran:
                out[j + "$"] = c
    return sorted(out, key=lambda t: -out[t])[:1500]


def learn_classes(uni, big, quran, quran_tanween=frozenset()):
    after_word = defaultdict(Counter)
    for (a, b), c in big.items():
        after_word[a][b] += c

    def after(heads):
        out = Counter()
        for h in heads:
            out.update(after_word.get(h, {}))
        return out

    prep = after(CLOSED["PREP"] | CLOSED["MIN"])
    subj = after({"أن", "وأن", "لن", "ولن"})
    lam = after(CLOSED["LAM"])
    m, f = after(CLOSED["DEM_M"]), after(CLOSED["DEM_F"])
    num_m, num_f = after(CLOSED["NUM_M"]), after(CLOSED["NUM_F"])
    tens, kan = after(CLOSED["TENS"]), after(CLOSED["KAN"])
    classes = {}

    # Sound masculine plurals in the nominative: Xون exists beside Xين, and
    # writers never put Xون after a preposition.
    nom_def, nom_ind = set(), set()
    for w, c in uni.items():
        if not w.endswith("ون") or len(w) < 5 or c < 10 or w in NOT_PLURAL:
            continue
        gen = w[:-2] + "ين"
        if uni.get(gen, 0) < 10 or prep[w] > 0.01 * c + 1 or prep[gen] <= prep[w] * 8:
            continue
        if w.startswith("ال"):
            nom_def.add(w)
        elif w[0] not in "يت" and not re.match("[وف]([يت]|ال)", w):
            nom_ind.add(w)
    classes["NOM_DEF"], classes["NOM_IND"] = nom_def, nom_ind
    # ال…يون is a plural unless writers do use it after prepositions
    classes["YUN_SINGULAR"] = NOT_PLURAL | {
        w
        for w, c in uni.items()
        if re.fullmatch("ال.+يون", w) and c >= 5 and w not in nom_def and prep[w] > 0.02 * c + 1
    }

    # Verbs that lose a vowel after لم (يكون -> يكن)
    classes["LONG_VERB"] = {
        w
        for w, c in subj.items()
        if w[0] in "يتنأ"
        and len(w) >= 4
        and c >= 5
        and (w[-2] in "اي" or w[1:] in HOLLOW_W)
        and w[1:] not in ("قيم", "عين")
        and w[-1] not in "هاويىك"
        and lam[w[:-2] + w[-1]] >= 8
        and lam[w] * 10 <= lam[w[:-2] + w[-1]]
    }
    # …ِو / …ُ that is already the short form (لم يستوِ، لم يدعُ)
    classes["SHORT_W"] = {
        w for w in uni if re.fullmatch("[يتنأ].+و", w) and uni.get(w + "ي", 0) > uni[w]
    }
    classes["SHORT_VERB"] = {"يك", "تك", "أك", "نك", "يرج", "ترج", "أرج"} | {
        w
        for w, c in lam.items()
        if w[0] in "يتنأ" and len(w) >= 3 and uni.get(w + "و", 0) >= 0.5 * uni.get(w, 0)
    }

    # Gender, from هذا / هذه
    skip = set("اليوم الآن الحق الألف العين الأوجه الفطور اليد القول العمر الشعور".split())
    masc = {w for w, c in m.items() if w.startswith("ال") and c >= 8 and f[w] <= 0.02 * c}
    fem = {w for w, c in f.items() if w.startswith("ال") and c >= 8 and m[w] <= 0.02 * c}
    classes["MASC"] = masc - skip
    classes["FEM"] = {w for w in fem - skip if not w.endswith("ة")}
    classes["MASC_TA"] = set(
        "الطاغية الداعية الخليفة العلامة الرحالة النابغة الراوية الحمزة العمدة الباقية النكرة".split()
    ) | {w for w, c in m.items() if re.fullmatch("ال.+ة", w) and c >= 5 and c > 0.25 * f[w]}

    # Plurals whose singular is masculine / feminine, from the numbers 3-9
    def plural(w):
        return len(w) >= 4 and w[0] != "و" and not w.startswith(("ال", "لل")) and uni[w] > 50

    classes["PL_MASC"] = {
        w for w, c in num_m.items() if c >= 5 and num_f[w] <= 0.05 * c and plural(w)
    } - set("أمام مقابل أسود".split())
    classes["PL_MASC"] = {w for w in classes["PL_MASC"] if not w.endswith("ة")}
    classes["PL_FEM"] = {
        w
        for w, c in num_f.items()
        if c >= 5 and num_m[w] <= (0.2 if c >= 100 else 0.05) * c and plural(w)
        and (w.endswith("ات") or c >= 30)
    }

    # Singulars that need tanween-alif: عشرون يوماً، كان مهماً
    classes["TAMYIZ"] = {
        w[:-1]
        for w, c in tens.items()
        if w.endswith("ا") and len(w) > 3 and c >= 8 and tens[w[:-1]] * 6 <= c
    }
    classes["PREDICATE"] = {
        w[:-1]
        for w, c in kan.items()
        if w.endswith("ا")
        and len(w) > 3
        and c >= 20
        and w[-2] != "ه"
        and not w.startswith("ال")
        and kan[w[:-1]] * 10 <= c
        and uni.get(w[:-1], 0) > 200
    }

    # --- Camel Morph backed classes: duals, idafa sound plurals, hamza exceptions, diptotes ---
    stems_lex, suffs, bc = defaultdict(list), defaultdict(list), defaultdict(set)
    nonverb_all = set()
    sec = ""
    for line in CAMEL_DB.read_text(encoding="utf-8").splitlines():
        if line.startswith("###"):
            sec = line.strip("# ")
        elif sec == "STEMS" and "\t" in line:
            form, cat, feat = line.split("\t")[:3]
            fv = dict(x.split(":", 1) for x in feat.split(" ") if ":" in x)
            if fv.get("pos") != "verb":
                nonverb_all.add(form)
            if fv.get("source") != "wiki":
                stems_lex[form].append((cat, fv))
        elif sec == "SUFFIXES" and "\t" in line:
            form, cat, feat = line.split("\t")[:3]
            fv = dict(x.split(":", 1) for x in feat.split(" ") if ":" in x)
            suffs[cat].append((form, fv))
        elif sec == "TABLE BC" and len(line.split()) == 2:
            b, c_cat = line.split()
            bc[b].add(c_cat)

    dual_an = {
        cat for cat, items in suffs.items() for form, fv in items
        if fv.get("form_num") == "d" and fv.get("cas") == "n" and form == "ان"
    }
    dual_tan = {
        cat for cat, items in suffs.items() for form, fv in items
        if fv.get("form_num") == "d" and fv.get("cas") == "n" and form == "تان"
    }
    masc_pl_nom = {
        cat for cat, items in suffs.items() for form, fv in items
        if fv.get("form_num") == "p" and fv.get("form_gen") == "m" and fv.get("cas") == "n" and form == "ون"
    }
    masc_pl_gen = {
        cat for cat, items in suffs.items() for form, fv in items
        if fv.get("form_num") == "p" and fv.get("form_gen") == "m" and fv.get("cas") in ("g", "a") and form == "ين"
    }
    tanween_suffs = {
        cat for cat, items in suffs.items() for form, fv in items
        if form == "" and any(ch in fv.get("diac", "") for ch in "\u064b\u064c\u064d")
    }
    dip_suffs = {
        cat for cat, items in suffs.items() for form, fv in items
        if form == "" and fv.get("stt") == "i" and fv.get("cas") == "g"
        and "\u064e" in fv.get("diac", "") and "\u064d" not in fv.get("diac", "")
    }

    def is_camel_dual(bare):
        if bare.translate(CAMEL_KEY) in nonverb_all:
            return False
        if bare.endswith("تان"):
            st = bare[:-3].translate(CAMEL_KEY)
            if any(bc[cat] & dual_tan for cat, _ in stems_lex.get(st, [])):
                return True
        if bare.endswith("ان"):
            st = bare[:-2].translate(CAMEL_KEY)
            if any(bc[cat] & dual_an for cat, _ in stems_lex.get(st, [])):
                return True
        return False

    # Real duals in the nominative: Xان beside Xين and singular X, verified in Camel Morph
    ben = after({"بن", "ابن"})
    dual_def, dual_ind = set(), set()
    for w, c in uni.items():
        if not w.endswith("ان") or c < 5 or w in NOT_DUAL:
            continue
        if w.startswith("ال"):
            if len(w) < 6:
                continue
            bare = w[2:]
        elif len(w) >= 5 and w[0] not in "يت" and not re.match("[وفبلك]([يت]|ال)", w):
            bare = w
        else:
            continue
        gen_w = w[:-2] + "ين"
        if uni.get(gen_w, 0) < 5 or prep[gen_w] < 5 or prep[gen_w] <= prep[w] * 8:
            continue
        if prep[w] > (0 if c < 30 else 0.025 * c):
            continue
        if ben[w] >= 2:
            continue
        sing1 = w[:-2]
        sing2 = w[:-3] + "ة" if w.endswith("تان") else ""
        sing3 = w[:-3] if w.endswith("وان") else ""
        sing_c = max(
            uni.get(sing1, 0),
            uni.get(sing2, 0) if sing2 else 0,
            uni.get(sing3, 0) if sing3 else 0,
        )
        if sing_c < 15:
            continue
        if not w.endswith("تان") and uni.get(gen_w, 0) > sing_c * 3:
            continue
        if not w.startswith("ال") and not w.endswith("تان"):
            # Indefinite non-تان duals: avoid foreign/place names (جاهان، نيفان، جونان)
            def_sing_c = max(uni.get("ال" + sing1, 0), uni.get("ال" + sing3, 0) if sing3 else 0)
            if def_sing_c < 200:
                continue
        if is_camel_dual(bare):
            (dual_def if w.startswith("ال") else dual_ind).add(w)
    # Add common Camel Morph feminine definite duals (e.g. الطالبتان، المدرستان، الفئتان)
    for form, entries in stems_lex.items():
        for cat, fv in entries:
            if not (bc[cat] & dual_tan) or fv.get("pos") not in ("noun", "adj"):
                continue
            st = re.sub("[\u064b-\u0652\u0670#_\u0640]", "", fv.get("diac", "")).replace("ٱ", "ا")
            if len(st) < 2:
                continue
            du_def = "ال" + st + "تان"
            if du_def in NOT_DUAL or (st + "تان").translate(CAMEL_KEY) in nonverb_all:
                continue
            sg_c = uni.get("ال" + st + "ة", 0) + uni.get(st + "ة", 0)
            if sg_c >= 600 and (
                prep[du_def] <= 0.02 * uni.get(du_def, 0) + 1
                or prep[du_def[:-2] + "ين"] > prep[du_def] * 8
            ):
                dual_def.add(du_def)
    classes["DUAL_DEF"], classes["DUAL_IND"] = dual_def, dual_ind

    # Indefinite sound masculine plurals (oblique Xين) whose construct forms (Xو / Xي) are common
    tens_gen = set("عشرين ثلاثين أربعين اربعين خمسين ستين سبعين ثمانين تسعين".split())
    idafa_pl_gen = set()
    for w, c in uni.items():
        if (
            not w.endswith("ين")
            or len(w) < 5
            or c < 10
            or w in tens_gen
            or w[0] in "يت"
            or w.startswith(("ال", "وال", "فال", "بال", "كال", "لل"))
            or re.match("[وفبلك]([يت]|ال)", w)
        ):
            continue
        stem = w[:-2]
        nom_w = stem + "ون"
        if w.translate(CAMEL_KEY) in nonverb_all or nom_w.translate(CAMEL_KEY) in nonverb_all:
            continue
        if not any(bc[cat] & masc_pl_gen for cat, _ in stems_lex.get(stem.translate(CAMEL_KEY), [])):
            continue
        if uni.get(stem + "و", 0) >= 10 and uni.get(stem + "ي", 0) >= 15:
            idafa_pl_gen.add(w)
    classes["IDAFA_PL_GEN"] = idafa_pl_gen

    # Non-pronoun words ending in ائ + pronoun lookalike (سبائك، كائنا، تائه، تائها، خائنا، شائك)
    morph = Morphology()
    prons = ("ه", "ها", "هم", "هن", "هما", "ك", "كم", "كن", "كما", "نا")
    gen_ends = tuple("ائ" + p for p in prons)
    not_hamza_gen = set()
    for w, c in uni.items():
        if c < 5 or w.startswith("ال") or not w.endswith(gen_ends):
            continue
        suff_len = len(next(p for p in prons if w.endswith("ائ" + p)))
        an = morph.analyses(w)
        if any(j > len(w) - suff_len and not kind.startswith("verb") for (_, _, j, kind) in an):
            not_hamza_gen.add(w)
    classes["NOT_HAMZA_GEN"] = not_hamza_gen

    # Pure diptote broken plurals (مفاعل، مفاعيل، فواعل، أفاعل، فعائل، فعلاء ...) from Camel Morph
    diptotes = set()
    for form, entries in stems_lex.items():
        if not any(bc[cat] & dip_suffs for cat, _ in entries):
            continue
        if any(bc[cat] & tanween_suffs for cat, _ in entries):
            continue
        for cat, fv in entries:
            if not (bc[cat] & dip_suffs):
                continue
            if fv.get("num") != "p" or fv.get("pos") not in ("noun", "adj"):
                continue
            sp = re.sub("[\u064b-\u0652\u0670#_\u0640]", "", fv.get("diac", "")).replace("ٱ", "ا")
            if len(sp) < 4 or uni.get(sp, 0) < 5 or sp in quran_tanween:
                continue
            # مبادل is a plural and also "exchanging"; its feminine مبادلة shows the second use
            if re.fullmatch("م.ا..", sp) and uni.get(sp + "ة", 0) >= 0.5 * uni[sp]:
                continue
            vows = morph.vowelizations(sp)
            if not any(any(t in v for t in "\u064b\u064c\u064d") for v, *_ in vows):
                diptotes.add(sp)
    classes["DIPTOTE"] = diptotes
    # --- Agreement classes (Camel Morph MSA + Wikipedia counts) ---------------
    classes.update(_learn_agreement_classes(uni, after, classes))
    return {k: sorted(v) for k, v in classes.items()}


def _load_morph_features():
    """Functional (pos, gen, num, rat, cas, enc0, prc1, prc2) analyzer over Camel Morph MSA."""
    db = ROOT / "corpora/raw/camelmorph/camel_morph_msa_v1.0.db"
    key_map = str.maketrans("أإآٱىة", "اااايه")
    cm_marks = re.compile("[\u064b-\u0652\u0670]")
    joins = str.maketrans("", "", "#_\u0670")
    defaults = {}
    prefix, stem, suffix = defaultdict(list), defaultdict(list), defaultdict(list)
    fits = {"AB": set(), "BC": set(), "AC": set()}
    parts = {"PREFIXES": prefix, "STEMS": stem, "SUFFIXES": suffix}
    sec = ""
    for line in db.read_text(encoding="utf-8").split("\n"):
        if line.startswith("###"):
            sec = line.strip("#").strip()
        elif line.startswith("DEFAULT "):
            f = dict(x.split(":", 1) for x in line.split()[1:] if ":" in x)
            defaults[f["pos"]] = f
        elif sec in parts and line.count("\t") >= 2:
            form, cat, feats = line.split("\t")[:3]
            f = dict(x.split(":", 1) for x in feats.split(" ") if ":" in x)
            if f.get("source") == "wiki":
                continue
            parts[sec][form].append((cat, f.get("diac", "").translate(joins), f))
        elif sec.startswith("TABLE") and len(line.split()) == 2:
            fits[sec[-2:]].add(tuple(line.split()))

    cache = {}

    def feats(w):
        if w in cache:
            return cache[w]
        key, out = w.translate(key_map), set()
        for i in range(min(len(key), 7)):
            for j in range(len(key), max(i, len(key) - 9), -1):
                for pc, pd, pf in prefix.get(key[:i], ()):
                    for sc, sd, sf in stem.get(key[i:j], ()):
                        if (pc, sc) not in fits["AB"]:
                            continue
                        for xc, xd, xf in suffix.get(key[j:], ()):
                            if (sc, xc) in fits["BC"] and (pc, xc) in fits["AC"]:
                                if cm_marks.sub("", pd + sd + xd).replace("ٱ", "ا") != w:
                                    continue
                                pos = sf.get("pos", "")
                                base = dict(defaults.get(pos, {}))
                                base.update(sf)
                                for k in ("form_gen", "gen", "form_num", "num", "cas", "stt", "enc0"):
                                    if k in xf and xf[k] not in ("-", "na"):
                                        base[k] = xf[k]
                                gen = base.get("gen", "-")
                                if gen in ("-", "na"):
                                    gen = base.get("form_gen", "na")
                                num = base.get("num", "-")
                                if num in ("-", "na"):
                                    num = base.get("form_num", "na")
                                out.add((
                                    pos,
                                    gen,
                                    num,
                                    base.get("rat", "na"),
                                    base.get("cas", "na"),
                                    base.get("enc0", "0"),
                                    pf.get("prc1", "0"),
                                    pf.get("prc2", "0"),
                                ))
        cache[w] = out
        return out

    return feats


def _learn_agreement_classes(uni, after, existing):
    feats = _load_morph_features()
    m_after, f_after = after(CLOSED["DEM_M"]), after(CLOSED["DEM_F"])
    num_m, num_f = after(CLOSED["NUM_M"]), after(CLOSED["NUM_F"])
    tens = after(CLOSED["TENS"])
    ashar, ashara = after({"عشر"}), after({"عشرة"})
    masc, fem, masc_ta = existing["MASC"], existing["FEM"], existing["MASC_TA"]
    out = {}

    def bare_feats(w):
        """Analyses of `w` without attached clitics (ignores spurious سـ/كـ/بـ/لـ splits)."""
        return {
            x for x in feats(w)
            if x[5] in ("0", "na") and x[6] in ("0", "na") and x[7] in ("0", "na")
        }

    # 1. Feminine singular counted nouns (for 11-19 and 21-99 agreement)
    tamyiz_f = set()
    for w, c in (tens + ashara).items():
        if not w.endswith("ة") or w.startswith(("ال", "لل", "و", "ف", "ب", "ل")) or len(w) < 3 or c < 3:
            continue
        if w.endswith(("مائة", "مئة")) or w == "أخوة":
            continue
        fs = bare_feats(w)
        if not fs:
            continue
        if any(x[0] == "noun" and x[1] == "f" and x[2] == "s" for x in fs) and not any(
            x[0] in ("verb", "noun_num") or (x[0] == "noun" and (x[1] == "m" or x[2] != "s"))
            for x in fs
        ):
            tamyiz_f.add(w)
    out["TAMYIZ_F"] = tamyiz_f

    # 2. Masculine singular counted nouns (accusative with alif)
    # Dual-gender classical nouns that also take feminine agreement
    dual_gender_bare = {
        "ذراع", "كأس", "قدم", "إصبع", "عين", "دار", "نفس", "فرس", "منجنيق",
        "طريق", "سبيل", "حال", "سوق", "روح", "سن", "ضلع", "فخذ", "كتف",
    }
    tamyiz_m_acc = set()
    for w, c in (tens + ashar).items():
        if not w.endswith("ا") or w.startswith(("ال", "لل", "و", "ف", "ب", "ل")) or len(w) < 4 or c < 4:
            continue
        if w.endswith("ها"):
            continue
        bare = w[:-1]
        if bare in dual_gender_bare or uni.get(bare, 0) < 0.5 * uni.get(w, 0):
            continue  # excludes dual-gender nouns and adverbs like تقريبا، عندما، أحيانا
        al = "ال" + bare
        if al in fem or (f_after[al] >= 2 and f_after[al] > 0.05 * m_after[al]):
            continue
        if ashara[w] >= 2 and ashara[w] > 0.1 * max(1, ashar[w]):
            continue
        fs = bare_feats(bare)
        if not fs:
            continue
        if any(x[0] == "noun" and x[1] == "m" and x[2] == "s" for x in fs) and not any(
            x[0] == "noun_num" or (x[0] == "noun" and (x[1] == "f" or x[2] != "s"))
            for x in fs
        ):
            tamyiz_m_acc.add(w)
    out["TAMYIZ_M_ACC"] = tamyiz_m_acc

    # 3. Strictly plural counted nouns (wrong after 11-19: أحد عشر كتب -> أحد عشر كتابا)
    skip_pl = set("عشرة عشر آخرون آخرين اخرون اخرين آلاف ألف ملايين مليون مليار مليارات".split())
    pl_counted = {"كتب"}
    for w, c in (num_m + num_f).items():
        if w in skip_pl or w.startswith(("ال", "لل", "و", "ف", "ب", "ل")) or len(w) < 3 or c < 10:
            continue
        fs = bare_feats(w)
        if not fs:
            continue
        if any(x[0] == "noun" and x[2] == "p" for x in fs) and not any(
            x[0] in ("verb", "adj", "noun_num", "prep", "adv") or (x[0] == "noun" and x[2] != "p")
            for x in fs
        ):
            pl_counted.add(w)
    out["PL_COUNTED"] = pl_counted

    # 4. Definite dual nouns, by gender and case (paired ان/ين filter cuts proper-noun lookalikes)
    dual_m_nom, dual_m_acc, dual_f_nom, dual_f_acc = set(), set(), set(), set()
    for w, c in uni.items():
        if not w.startswith("ال") or c < 10 or len(w) < 6 or not w.endswith(("ان", "ين")):
            continue
        fs = bare_feats(w)
        if not fs or any(x[0] in ("pron_rel", "noun_prop", "verb") for x in fs):
            continue
        noun_fs = [x for x in fs if x[0] in ("noun", "adj")]
        if not noun_fs or {x[2] for x in noun_fs} != {"d"}:
            continue
        gens, cases = {x[1] for x in noun_fs}, {x[4] for x in noun_fs}
        if w.endswith("ان") and "n" in cases:
            acc = w[:-2] + "ين"
            if uni.get(acc, 0) < max(5, 0.3 * c):
                continue
            if gens == {"m"}:
                sing = w[:-2]
                if (
                    uni.get(sing, 0) >= 100
                    and sing not in fem
                    and sing[2:] not in dual_gender_bare
                    and not (f_after[sing] >= 2 and f_after[sing] > 0.1 * m_after[sing])
                ):
                    dual_m_nom.add(w)
            elif gens == {"f"} and w.endswith("تان"):
                sing = w[:-3] + "ة"
                if uni.get(sing, 0) >= 100:
                    dual_f_nom.add(w)
        elif w.endswith("ين") and "n" not in cases and c >= 15:
            nom = w[:-2] + "ان"
            if uni.get(nom, 0) < max(3, 0.05 * c):
                continue
            if gens == {"m"}:
                sing = w[:-2]
                if (
                    uni.get(sing, 0) >= 100
                    and sing not in fem
                    and sing[2:] not in dual_gender_bare
                    and not (f_after[sing] >= 2 and f_after[sing] > 0.1 * m_after[sing])
                ):
                    dual_m_acc.add(w)
            elif gens == {"f"} and w.endswith("تين"):
                sing = w[:-3] + "ة"
                if uni.get(sing, 0) >= 100:
                    dual_f_acc.add(w)
    out["DUAL_M_NOM"] = dual_m_nom
    out["DUAL_M_ACC"] = dual_m_acc
    out["DUAL_F_NOM"] = dual_f_nom
    out["DUAL_F_ACC"] = dual_f_acc

    # 5. Unambiguously masculine / feminine definite nouns (for relative pronoun agreement)
    rel_masc, rel_fem = [], []
    for w, c in uni.most_common(40000):
        if not w.startswith("ال") or len(w) < 5 or c < 100:
            continue
        fs = bare_feats(w)
        if not fs:
            continue
        if any(x[0] in ("noun_prop", "verb", "pron_rel", "noun_num", "adj_num") for x in fs):
            continue
        noun_fs = [x for x in fs if x[0] in ("noun", "adj")]
        if not noun_fs or not any(x[0] == "noun" for x in noun_fs):
            continue
        if (
            all(x[1] == "m" and x[2] == "s" for x in noun_fs)
            and w not in fem
            and not (f_after[w] >= 2 and f_after[w] > 0.05 * max(1, m_after[w]))
        ):
            rel_masc.append(w)
        elif (
            all((x[1] == "f" and x[2] == "s") or (x[2] == "p" and x[3] == "i") for x in noun_fs)
            and w not in masc
            and w not in masc_ta
            and not (m_after[w] >= 2 and m_after[w] > 0.05 * max(1, f_after[w]))
        ):
            rel_fem.append(w)
    out["REL_MASC"] = set(rel_masc[:1000])
    out["REL_FEM"] = set(rel_fem[:1000])
    return out


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    with open(COUNTS, "rb") as fh:
        d = pickle.load(fh)
    uni, big = d["uni"], d["big"]
    quran, quran_tanween = set(), set()
    for v in json.loads(QURAN.read_text(encoding="utf-8"))["verses"]:
        for w in v["text"].split():
            bare = MARKS.sub("", w)
            quran.add(bare)
            if any(t in w for t in "\u064b\u064c\u064d"):
                quran_tanween.add(bare)

    model = {
        "spelling": learn_spelling(uni, quran),
        "joined": learn_joined(uni, big, quran),
        "classes": learn_classes(uni, big, quran, quran_tanween),
    }
    OUT.write_text(json.dumps(model, ensure_ascii=False, indent=0), encoding="utf-8")
    for k, v in model["spelling"].items():
        print(f"spelling.{k:10} {len(v):6}  {' '.join(v[:12])}")
    print(f"joined              {len(model['joined']):6}  {' '.join(model['joined'][:12])}")
    for k, v in model["classes"].items():
        print(f"{k:19} {len(v):6}  {' '.join(sorted(v, key=lambda w: -uni.get(w, 0))[:22])}")
    print(f"{OUT.name}: {OUT.stat().st_size:,} bytes")


if __name__ == "__main__":
    main()
