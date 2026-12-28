"""
The grammar, written once and compiled into GSUB by compiler.py.

A sentence is seen as a stream of words. Each word has
  * a start tag: the classes of the whole word (words.py, data/model.json) and
    of its first letters (STARTS below)
  * an end tag: its last letters, and its final haraka when one was typed

`W(...)` describes one word. A Rule is a sequence of adjacent words, with
nothing but spaces between them; words marked `flag=True` get underlined.
"""

from dataclasses import dataclass

# Underline colours = CPAL slots
SPELLING, SPACING, GRAMMAR, TASHKEEL = "spelling", "spacing", "grammar", "tashkeel"
BOOK = "book"  # text that differs from the book it quotes
UNKNOWN = "unknown"  # a word that no dictionary has
COLORS = {
    SPELLING: (0xE5, 0x48, 0x4D),
    SPACING: (0xF5, 0x9E, 0x0B),
    GRAMMAR: (0x3B, 0x82, 0xF6),
    TASHKEEL: (0x8B, 0x5C, 0xF6),
    BOOK: (0xDB, 0x27, 0x77),
    UNKNOWN: (0x9A, 0xA1, 0xAD),
}

# Classes decided by the first letters alone, for words in no list
STARTS = {
    "AL": ("ال",),
    "AL_JOINED": ("وال", "فال", "كال"),
    "BIAL": ("بال", "وبال", "فبال", "لل", "ولل", "فلل"),
    "LI_BI_PREF": ("ل", "بأ", "بإ", "بآ", "كأ", "كإ", "كآ"),
    "VERB_Y": ("ي",),
    "VERB_T": ("ت",),
    "VERB_1": ("ن", "أ"),
}


@dataclass(frozen=True)
class W:
    has: tuple = ()  # start classes, any of
    no: tuple = ()  # start classes, none of
    ends: tuple = ()  # last letters, any of
    not_ends: tuple = ()
    haraka: tuple = ()  # final vowel state, any of (see HARAKA)
    no_haraka: tuple = ()
    flag: bool = False


@dataclass(frozen=True)
class Rule:
    name: str
    color: str
    words: tuple
    example: str  # must be flagged
    fixed: str  # must stay clean
    unless: tuple = ()  # longer word sequences that are correct


VERB = ("VERB_Y", "VERB_T", "VERB_1")
NOM = ("NOM_DEF", "NOM_IND")
DUAL = ("DUAL_DEF", "DUAL_IND")
PRONS = ("ه", "ها", "هم", "هن", "هما", "ك", "كم", "كن", "كما", "نا")
HAMZA_NOM = tuple("اؤ" + p for p in PRONS)
HAMZA_ACC = tuple("اء" + p for p in PRONS)
HAMZA_GEN = tuple("ائ" + p for p in PRONS)
PLURAL_V = W(("VERB_Y", "VERB_T"), no=("ROOT_WN",), ends=("ون",), flag=True)
YUN = W(("AL",), no=("YUN_SINGULAR",), ends=("يون",), flag=True)
NOMW = W(NOM, flag=True)
INNA_H = W(("INNA",), no=("INNA_NO_HAMZA",))
DUALW = W(DUAL, flag=True)
HAMZA_NON_GEN = W(no=("AL", "AL_JOINED", "BIAL", "HAMZA_VERB"), ends=HAMZA_NOM + HAMZA_ACC, flag=True)
HAMZA_MIN_W = W(no=("AL", "AL_JOINED", "BIAL", "HAMZA_VERB", "HAMZA_WARA"), ends=HAMZA_NOM + HAMZA_ACC, flag=True)
HAMZA_NOMW = W(no=("AL", "AL_JOINED", "BIAL"), ends=HAMZA_NOM, flag=True)
HAMZA_GENW = W(no=("AL", "AL_JOINED", "BIAL", "NOT_HAMZA_GEN", "LI_BI_PREF"), ends=HAMZA_GEN, flag=True)
PRED_SAFE = W(("PREDICATE",), no=("PRED_FEM_SUBJ",), flag=True)


def al(*haraka):
    return W(("AL",), no=("FALSE_AL",), haraka=haraka, flag=True)


def both(name, color, head, tails, example, fixed, unless=()):
    """One rule per alternative second word."""
    return [
        Rule(f"{name}.{i}" if len(tails) > 1 else name, color, (head, t), example, fixed, unless)
        for i, t in enumerate(tails)
    ]


SYNTAX = [
    # --- نحو: visible in the letters, no tashkeel needed ------------------------
    *both(
        "genitive-plural", GRAMMAR, W(("PREP", "GEN")), (NOMW, YUN),
        "في المسلمون", "في المسلمين",
    ),
    *both(
        "min-plural", GRAMMAR, W(("MIN",)), (NOMW, YUN), "من المسلمون", "من المسلمين",
    ),
    Rule("attached-prep-plural", GRAMMAR, (W(("BI_NOM",), flag=True),),
         "مرحبا بالمسلمون", "مرحبا بالمسلمين"),
    Rule("attached-prep-plural.1", GRAMMAR,
         (W(("BIAL",), no=("BI_SINGULAR",), ends=("يون",), flag=True),),
         "مرحبا بالمصريون", "مرحبا بالمصريين"),
    *both(
        "inna-plural", GRAMMAR, W(("INNA",)), (NOMW, YUN), "إن المسلمون", "إن المسلمين",
        unless=((W(("INNA",)), NOMW, W(("ILLA",))),),
    ),
    Rule("genitive-dual", GRAMMAR, (W(("PREP", "GEN_DUAL"), no=("MUNDHU",)), DUALW),
         "في المدرستان", "في المدرستين"),
    Rule("qibal-dual", GRAMMAR, (W(("MIN",)), W(("QIBAL",)), DUALW),
         "من قبل اللاعبان", "من قبل اللاعبين"),
    Rule("min-dual", GRAMMAR, (W(("MIN",)), DUALW),
         "من المدرستان", "من المدرستين"),
    Rule("attached-prep-dual", GRAMMAR, (W(("BI_DUAL",), flag=True),),
         "بالطالبتان وللاعبان", "بالطالبتين وللاعبين"),
    Rule("inna-dual", GRAMMAR, (INNA_H, DUALW),
         "إن المهندسان", "إن المهندسين",
         unless=((INNA_H, DUALW, W(("ILLA",))),)),
    Rule("idafa-plural", GRAMMAR,
         (W(("PREP", "MIN", "GEN", "INNA")), W(("IDAFA_PL_GEN",), flag=True),
          W(("AL",), no=("FALSE_AL", "IDAFA_SKIP"))),
         "مع مهندسين الشركة", "مع مهندسي الشركة"),
    Rule("hamza-genitive", GRAMMAR, (W(("PREP", "GEN_PURE")), HAMZA_NON_GEN),
         "في أبناءه", "في أبنائه"),
    Rule("hamza-qibal", GRAMMAR, (W(("MIN",)), W(("QIBAL",)), HAMZA_NON_GEN),
         "من قبل أبناءه", "من قبل أبنائه"),
    Rule("hamza-min", GRAMMAR, (W(("MIN",)), HAMZA_MIN_W),
         "من أبناءه", "من أبنائه"),
    Rule("hamza-inna", GRAMMAR, (INNA_H, HAMZA_NOMW),
         "إن أبناؤه", "إن أبناءه",
         unless=((INNA_H, W(flag=True), W(("ILLA",))),)),
    Rule("hamza-inna-gen", GRAMMAR, (INNA_H, HAMZA_GENW),
         "إن أبنائه", "إن أبناءه"),
    Rule("lam-verb-plural", GRAMMAR,
         (W(("LAM",)), W(("VERB_Y",), no=("ROOT_WN",), ends=("ون",), flag=True)),
         "لم يذهبون", "لم يذهبوا"),
    Rule("lan-verb-plural", GRAMMAR, (W(("LAN",)), PLURAL_V), "لن يذهبون", "لن يذهبوا"),
    Rule("an-verb-plural", GRAMMAR, (W(("AN",)), PLURAL_V), "أن يذهبون", "أن يذهبوا",
         unless=((W(("ME_BEFORE",)), W(("AN",)), W(("ME_VERB",), flag=True)),)),
    Rule("an-la-verb-plural", GRAMMAR,
         (W(("AN",)), W(("LA",)), PLURAL_V),
         "أن لا تذهبون", "أن لا تذهبوا"),
    Rule("ala-verb-plural", GRAMMAR,
         (W(("SUBJ_NEG",)), PLURAL_V),
         "لئلا يذهبون", "لئلا يذهبوا"),
    Rule("ala-verb-plural.1", GRAMMAR,
         (W(("PREP", "SUBJ_MODAL")), W(("ALA",)), PLURAL_V),
         "أرجو ألا تذهبون", "أرجو ألا تذهبوا"),
    Rule("lam-long-vowel", GRAMMAR, (W(("LAM",)), W(("LONG_VERB",), flag=True)),
         "لم يكون", "لم يكن"),
    Rule("lam-final-alif", GRAMMAR,
         (W(("LAM",)), W(VERB, ends=("ى",), not_ends=("نى",), flag=True)),
         "لم يبقى", "لم يبق"),
    Rule("lam-final-ya", GRAMMAR,
         (W(("LAM",)), W(("VERB_Y", "VERB_1"), ends=("ي",), not_ends=("ني", "يعي", "يحي"), flag=True)),
         "لم يأتي", "لم يأت"),
    Rule("lam-final-waw", GRAMMAR,
         (W(("LAM",)), W(VERB, no=("SHORT_W",), ends=("و",), flag=True)),
         "لم يدعو", "لم يدع"),
    Rule("indicative-verb", GRAMMAR,
         (W(("INDIC",)), W(("VERB_Y",), no=("PAST_Y",), ends=("وا",), flag=True)),
         "الذين يذهبوا", "الذين يذهبون"),
    Rule("this-feminine", GRAMMAR,
         (W(("DEM_M",), flag=True), W(("AL",), no=("MASC_TA",), ends=("ة",))),
         "هذا المدرسة", "هذه المدرسة"),
    Rule("this-feminine-list", GRAMMAR, (W(("DEM_M",), flag=True), W(("FEM",))),
         "هذا الحرب", "هذه الحرب"),
    Rule("this-masculine", GRAMMAR, (W(("DEM_F",), flag=True), W(("MASC",))),
         "هذه الكتاب", "هذا الكتاب"),
    Rule("dual-dem-case.0", GRAMMAR,
         (W(("DEM_DM_NOM", "DEM_DF_NOM")), W(("DUAL_M_ACC", "DUAL_F_ACC"), flag=True)),
         "هذان الرجلين", "هذان الرجلان"),
    Rule("dual-dem-case.1", GRAMMAR,
         (W(("DEM_DM_ACC", "DEM_DF_ACC")), W(("DUAL_M_NOM", "DUAL_F_NOM"), flag=True)),
         "هذين الرجلان", "هذين الرجلين"),
    Rule("dual-dem-gender.0", GRAMMAR,
         (W(("DEM_DM_NOM", "DEM_DM_ACC"), flag=True), W(("DUAL_F_NOM", "DUAL_F_ACC"))),
         "هذين الدولتين", "هاتين الدولتين"),
    Rule("dual-dem-gender.1", GRAMMAR,
         (W(("DEM_DF_NOM", "DEM_DF_ACC"), flag=True), W(("DUAL_M_NOM", "DUAL_M_ACC"))),
         "هاتين الكتابين", "هذين الكتابين"),
    Rule("rel-feminine.0", GRAMMAR,
         (W(("INNA", "REL_HEAD", "COP_F")), W(("REL_FEM",)), W(("REL_M",), flag=True)),
         "إن المدرسة الذي", "إن المدرسة التي"),
    Rule("rel-feminine.1", GRAMMAR,
         (W(("INNA", "REL_HEAD", "COP_F")), W(("DEM_F",)), W(("REL_FEM",)), W(("REL_M",), flag=True)),
         "إن هذه المدرسة الذي", "إن هذه المدرسة التي"),
    Rule("rel-masculine.0", GRAMMAR,
         (W(("INNA", "REL_HEAD", "COP_M")), W(("REL_MASC",)), W(("REL_F",), flag=True)),
         "إن النظام التي", "إن النظام الذي"),
    Rule("rel-masculine.1", GRAMMAR,
         (W(("INNA", "REL_HEAD", "COP_M")), W(("DEM_M",)), W(("REL_MASC",)), W(("REL_F",), flag=True)),
         "إن هذا النظام التي", "إن هذا النظام الذي"),
    Rule("number-feminine", GRAMMAR, (W(("NUM_M",), flag=True), W(("PL_FEM",))),
         "ثلاثة سنوات", "ثلاث سنوات"),
    Rule("number-masculine", GRAMMAR, (W(("NUM_F",), flag=True), W(("PL_MASC",))),
         "ثلاث أيام", "ثلاثة أيام"),
    Rule("teen-fem-ashar", GRAMMAR, (W(("NUM_F",), flag=True), W(("ASHAR_M",))),
         "خمس عشر", "خمس عشرة"),
    Rule("eleven-twelve-gender.0", GRAMMAR, (W(("ELEV_M",), flag=True), W(("ASHAR_F",))),
         "أحد عشرة", "إحدى عشرة"),
    Rule("eleven-twelve-gender.1", GRAMMAR, (W(("ELEV_F",), flag=True), W(("ASHAR_M",))),
         "إحدى عشر", "أحد عشر"),
    Rule("teen-feminine-noun", GRAMMAR,
         (W(("NUM_M", "ELEV_M"), flag=True), W(("ASHAR_M",)), W(("TAMYIZ_F",))),
         "خمسة عشر طالبة", "خمس عشرة طالبة"),
    Rule("teen-masculine-noun", GRAMMAR,
         (W(("NUM_F", "ELEV_F"), flag=True), W(("ASHAR_F",)), W(("TAMYIZ_M_ACC",))),
         "خمس عشرة يوما", "خمسة عشر يوما"),
    Rule("teen-plural.0", GRAMMAR,
         (W(("NUM_M", "ELEV_M")), W(("ASHAR_M",)), W(("PL_COUNTED",), flag=True)),
         "أحد عشر كتب", "أحد عشر كتابا"),
    Rule("teen-plural.1", GRAMMAR,
         (W(("NUM_F", "ELEV_F")), W(("ASHAR_F",)), W(("PL_COUNTED",), flag=True)),
         "خمس عشرة سنوات", "خمس عشرة سنة"),
    Rule("compound-number-feminine", GRAMMAR,
         (W(("NUM_M", "UNIT_M_20"), flag=True), W(("TENS_W",)), W(("TAMYIZ_F",))),
         "خمسة وعشرون سنة", "خمس وعشرون سنة"),
    Rule("compound-number-masculine", GRAMMAR,
         (W(("NUM_F", "UNIT_F_20"), flag=True), W(("TENS_W",)), W(("TAMYIZ_M_ACC",))),
         "خمس وعشرون يوما", "خمسة وعشرون يوما"),
    Rule("tens-accusative", GRAMMAR, (W(("TENS",)), W(("TAMYIZ",), flag=True)),
         "عشرون يوم", "عشرون يوما"),
    Rule("kana-predicate", GRAMMAR, (W(("KAN",)), W(("PREDICATE",), flag=True)),
         "كان مهم", "كان مهما",
         unless=((W(("KAN",)), W(("PREDICATE",), flag=True), W(("AL", "BIAL"))),)),
    Rule("kana-sister-predicate", GRAMMAR, (W(("KAN_MORE",)), PRED_SAFE),
         "أصبحت مهم", "أصبحت مهما",
         unless=((W(("KAN_MORE",)), PRED_SAFE, W(("AL", "BIAL"))),)),
    Rule("kana-ma-predicate", GRAMMAR,
         (W(("MA_NEG",)), W(("ZAL_DAM",)), PRED_SAFE),
         "ما زال مهم", "ما زال مهما",
         unless=((W(("MA_NEG",)), W(("ZAL_DAM",)), PRED_SAFE, W(("AL", "BIAL"))),)),
    Rule("kana-la-predicate", GRAMMAR,
         (W(("LA_NEG",)), W(("YAZAL",)), PRED_SAFE),
         "لا يزال مهم", "لا يزال مهما",
         unless=((W(("LA_NEG",)), W(("YAZAL",)), PRED_SAFE, W(("AL", "BIAL"))),)),
    Rule("kana-lam-predicate", GRAMMAR,
         (W(("LAM",)), W(("KAN_JUSS",)), PRED_SAFE),
         "لم يكن مهم", "لم يكن مهما",
         unless=((W(("LAM",)), W(("KAN_JUSS",)), PRED_SAFE, W(("AL", "BIAL"))),)),
    Rule("kanu-plural", GRAMMAR, (W(("KANU",)), W(("NOM_IND",), flag=True)),
         "كانوا مسلمون", "كانوا مسلمين"),
    Rule("verb-before-plural", GRAMMAR, (W(ends=("وا",), flag=True), W(("NOM_DEF",))),
         "قالوا المسلمون", "قال المسلمون"),
    Rule("five-nouns", GRAMMAR, (W(("PREP", "GEN", "INNA")), W(("ABU",), flag=True)),
         "على أبوك", "على أبيك"),
    # --- Fixed phrases -------------------------------------------------------------
    Rule("in-sha-allah", SPELLING, (W(("INSHA",), flag=True), W(("ALLAH",))),
         "إنشاء الله", "إن شاء الله"),
    Rule("ma-sha-allah", SPACING, (W(("MASHA",), flag=True), W(("ALLAH",))),
         "ماشاء الله", "ما شاء الله"),
    Rule("detached-particle", SPACING, (W(("PROCLITIC",), flag=True), W()),
         "و ذهب", "وذهب"),
]

# --- إعراب: needs the final haraka, so it runs after the haraka states are set ---
HARAKA = {
    "u": "damma, last letter is not ه/م (a pronoun may carry the damma)",
    "hu": "damma on ه/م",
    "un": "dammatan",
    "an": "fathatan, last letter is not ى",
    "in": "kasratan",
    "a": "fatha, word does not end in ين/ون/ان",
    "nn": "shadda on final ن (إنّ and sisters)",
}
CASE = [
    Rule("prep-damma", TASHKEEL, (W(("PREP", "MINK")), al("u", "hu", "un")),
         "في البيتُ", "في البيتِ"),
    Rule("prep-fatha", TASHKEEL, (W(("PREP", "MINK")), W(("AL",), no=("FALSE_AL", "NOW"), haraka=("a",), flag=True)),
         "في البيتَ", "في البيتِ",
         unless=((W(("PREP", "MINK")), W(("AL",), haraka=("a",), flag=True), W(("ASHAR",))),)),
    Rule("prep-dammatan", TASHKEEL, (W(("PREP", "MINK")), W(haraka=("un",), flag=True)),
         "في بيتٌ", "في بيتٍ"),
    Rule("prep-fathatan", TASHKEEL, (W(("PREP", "MINK")), W(no=("SHORT_ALIF",), haraka=("an",), flag=True)),
         "في بيتًا", "في بيتٍ"),
    Rule("bial-damma", TASHKEEL, (W(("BIALK",), haraka=("u", "hu", "un"), flag=True),),
         "بِالبيتُ", "بِالبيتِ"),
    Rule("inna-damma", TASHKEEL, (W(("INNA",), haraka=("nn",)), al("u", "hu", "un")),
         "إنَّ البيتُ", "إنَّ البيتَ"),
    Rule("inna-dammatan", TASHKEEL, (W(("INNA",), haraka=("nn",)), W(haraka=("un",), flag=True)),
         "إنَّ بيتٌ", "إنَّ بيتًا"),
    Rule("lam-damma", TASHKEEL, (W(("LAM",)), W(VERB, no=("SHORT_VERB",), haraka=("u",), flag=True)),
         "لم يذهبُ", "لم يذهبْ"),
    Rule("lan-damma", TASHKEEL, (W(("LAN",)), W(VERB, haraka=("u",), flag=True)),
         "لن يذهبُ", "لن يذهبَ"),
    Rule("an-damma", TASHKEEL, (W(("AN",), no_haraka=("nn",)), W(("VERB_Y",), haraka=("u",), flag=True)),
         "أن يذهبُ", "أن يذهبَ"),
    Rule("al-tanween", TASHKEEL, (al("un", "an", "in"),), "البيتٌ", "البيتُ"),
    Rule("diptote-tanween", TASHKEEL, (W(("DIPTOTE",), haraka=("un", "in", "an"), flag=True),),
         "في مدارسٍ كثيرة", "في مدارسَ كثيرة"),
]

# --- Tashkeel that is impossible inside any Arabic word ------------------------------
# (name, example, fixed); patterns live in compiler.py because they are glyph-level
INWORD = [
    ("two-vowels", "كَِتب", "كَتب"),
    ("tanween-inside", "كتابٌنا", "كتابُنا"),
    ("sukun-first", "كْتاب", "كِتاب"),
    ("ta-marbuta-vowel", "مدرسِة", "مدرسَة"),
    ("damma-alif", "كُاتب", "كَاتب"),
    ("sun-letter-shadda", "الشَمس", "الشَّمس"),
    ("lam-sukun-sun", "الْشمس", "الشمس"),
    ("moon-letter-shadda", "القَّمر", "القَمر"),
]

# --- Vowels that no reading of a word has (dictionary.py) -------------------------------
VOWELS = [
    ("wrong-vowel", "العِلمَاءُ", "العُلَمَاءُ"),
    ("wrong-vowel", "مِدرَسَةٌ", "مَدرَسَةٌ"),
]

# --- Text that differs from the book it quotes (books.py): one list for each font --------
QUOTED = {
    "quran": [
        ("quran", "قل هو الله واحد", "قل هو الله أحد"),
        ("quran", "وقولوا للناس خيرا", "وقولوا للناس حسنا"),
        ("quran", "الحمد لله رب العلمين الرحيم", "الحمد لله رب العالمين"),
        ("quran", "إنا أعطيناك الكثير فصل لربك وانحر", "إنا أعطيناك الكوثر فصل لربك وانحر"),
        ("quran", "الرب لله رب العالمين", "رب العالمين ٢ الرحمن الرحيم (٣)"),
        ("quran", "قل هو الله أحد و لم يكن", "﴿الحمد لله﴾ و﴿قل هو الله أحد﴾"),
        ("quran", "قال تعالى: (إن مع العسر عسرا)", "قال تعالى: (إن مع العسر يسرا) [الشرح: 6]"),
        ("quran", "إن الله تعالى يحب المحسنين", "قال تعالى إن الله يحب المحسنين صدق الله العظيم"),
        ("quran-vowel", "الحُمدُ لله", "الحَمدُ لله"),
        ("quran-vowel", "قُلْ هَُوَ اللَّهُ أَحَدٌ", "قُلْ هُوَ اللَّهُ أَحَدٌ"),
        ("quran-ending", "قُلْ هُوَ اللَّهَ أَحَدٌ", "بِسْمِ اللَّهِ الرَّحْمَٰنِ الرَّحِيمِ قُلْ هُوَ اللَّهُ أَحَدٌ"),
    ],
    "hadith": [
        ("hadith", "إنما الأعمال بالإخلاص", "إنما الأعمال بالنيات، وإنما لكل امرئ ما نوى"),
        ("hadith", "المسلم من سلم المؤمنون من لسانه ويده", "المسلم من سلم المسلمون من لسانه ويده"),
        ("hadith", "لا يؤمن أحدكم حتى يحب لجاره ما يحب لنفسه", "لا يؤمن أحدكم حتى يحب لأخيه ما يحب لنفسه"),
        ("hadith", "يسرو ولا تعسروا", "قال رسول الله صلى الله عليه وسلم يسروا ولا تعسروا رواه البخاري"),
        ("hadith", "من كذب علي متعمدا فليتبوأ مكانه من النار", "قال ﷺ: «من كذب علي متعمدا فليتبوأ مقعده من النار» [البخاري: 110]"),
        ("hadith", "من عمل عملا ليس عليه أمري فهو رد", "من عمل عملا ليس عليه أمرنا فهو رد رواه مسلم"),
        ("hadith", "الدين النصيحة قلنا لمين", "الدين النصيحة قلنا لمن"),
        ("hadith-vowel", "إِنَّمَا الأُعْمَالُ بِالنِّيَّاتِ", "إِنَّمَا الأَعْمَالُ بِالنِّيَّاتْ"),
        ("hadith-ending", "بُنِيَ الإِسْلاَمَ عَلَى خَمْسٍ", "بُنِيَ الإِسْلاَمُ عَلَى خَمْسٍ"),
    ],
}
