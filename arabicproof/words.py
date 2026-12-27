"""Hand-written closed word classes. Everything open-ended is learned (tools/train.py)."""


def cl(words, prefixes=("", "و", "ف")):
    """Every word with each one-letter particle that may be attached to it."""
    return {p + w for w in words.split() for p in prefixes}


BWFLK = ("", "و", "ف", "ب", "ل", "ك")
NUM = ("", "و", "ب", "ل")

CLOSED = {
    # Governors of the genitive. `من` is separate because it can also be `مَن` (who).
    "PREP": cl("في إلى على عن") | {"الى", "فى", "وفى", "لدى", "منذ"},
    "MIN": cl("من"),
    "GEN": cl("كل بعض جميع غير معظم أغلب أحد", ("", "و", "ف", "ب", "ل"))
    | cl("مع عند بعد قبل تحت فوق أمام حول دون بين ضد لدى خلف نحو خلال بسبب"),
    # Genitive governors that are never transitive verbs (excludes حول خلف غير دون قبل)
    "GEN_PURE": cl("كل بعض جميع معظم أغلب أحد", ("", "و", "ف", "ب", "ل"))
    | cl("مع عند بعد تحت فوق أمام بين ضد لدى نحو خلال بسبب"),
    # Genitive governors for duals (excludes قبل, which can be the verb قَبِلَ: قبل الجانبان العرض)
    "GEN_DUAL": cl("كل بعض جميع غير معظم أغلب أحد", ("", "و", "ف", "ب", "ل"))
    | cl("مع عند بعد تحت فوق أمام حول دون بين ضد لدى خلف نحو خلال بسبب"),
    "QIBAL": {"قبل"},
    # منذ عامان is allowed beside منذ عامين
    "MUNDHU": cl("منذ"),
    # إنّ and its sisters. `لكن` is left out: لكنْ does not govern anything.
    "INNA": cl("إن أن لأن كأن لعل بأن") | {"ان", "لان", "بان", "وان", "فان"},
    # Hamza-less forms in INNA that also collide with real words (بانَ/Pan, فان/van, لانَ)
    "INNA_NO_HAMZA": {"ان", "لان", "بان", "وان", "فان"},
    # Particles before a verb
    "LAM": cl("لم") | {"ألم", "أولم", "أفلم"},
    "LAN": cl("لن"),
    "AN": cl("أن") | cl("لكي كي") | {"بأن", "لأن"},
    "LA": {"لا"},
    "SUBJ_NEG": cl("لئلا كيلا لكيلا بألا لألا"),
    "ALA": {"ألا"},
    "SUBJ_MODAL": cl(
        "يجب ينبغي يمكن يحتمل يرجى أرجو نرجو يرجو ترجو أتمنى نتمنى "
        "يفضل يستحسن يلزم يتعين يشترط يفترض شريطة بشرط"
    ),
    "INDIC": cl("الذين كانوا هم سوف قد عندما حيث إنهم لأنهم أنهم"),
    # كان and its sisters
    "KAN": cl("كان ليس أصبح يكون تكون ظل صار يصبح اصبح"),
    "KAN_MORE": cl(
        "كانت ليست أصبحت اصبحت تصبح ظلت يظل تظل صارت يصير تصير "
        "بات باتت أضحى أضحت أمسى أمست سيكون ستكون "
        "مازال مازالت مادام مادامت لايزال لاتزال"
    ),
    "MA_NEG": cl("ما"),
    "LA_NEG": cl("لا"),
    "ZAL_DAM": {"زال", "زالت", "دام", "دامت"},
    "YAZAL": {"يزال", "تزال", "زال", "زالت"},
    "KAN_JUSS": {"يزل", "تزل", "يكن", "تكن"},
    # PREDICATE words that can be feminine/broken-plural subjects (كانت أمي، أصبحت مرافق النفط)
    "PRED_FEM_SUBJ": {"أمي", "مرافق", "أحيان", "كلم"},
    "KANU": cl("كانوا ليسوا أصبحوا ظلوا صاروا يكونوا تكونوا يكونون"),
    # Demonstratives
    "DEM_M": cl("هذا", BWFLK),
    "DEM_F": cl("هذه تلك", BWFLK),
    "DEM_DM_NOM": cl("هذان"),
    "DEM_DM_ACC": cl("هذين", BWFLK),
    "DEM_DF_NOM": cl("هاتان"),
    "DEM_DF_ACC": cl("هاتين", BWFLK),
    # Relative pronouns and clause-initial triggers (leave no earlier noun to refer to)
    "REL_M": {"الذي"},
    "REL_F": {"التي"},
    "REL_HEAD": cl("لكن إنما") | {"بينما", "عندما", "إذ", "إذا", "هل", "لماذا", "أين", "متى"},
    "COP_M": cl("هو كان ليس أصبح صار ظل يكون يصبح"),
    "COP_F": cl("هي كانت ليست أصبحت صارت ظلت تكون تصبح"),
    # Numbers
    "NUM_M": cl("ثلاثة أربعة خمسة ستة سبعة ثمانية تسعة", NUM)
    | cl("اربعة ثلاثه اربعه خمسه سته سبعه ثمانيه تسعه"),
    "NUM_F": cl("ثلاث أربع خمس ست سبع ثمان ثماني تسع", NUM) | {"اربع"},
    "ELEV_M": cl("أحد احد اثنا اثني إثنا إثني", ("", "و", "ف", "ب", "ل")),
    "ELEV_F": cl("إحدى احدى اثنتا اثنتي إثنتا إثنتي", ("", "و", "ف", "ب", "ل")),
    "UNIT_M_20": cl("واحد اثنان اثنين إثنان إثنين أحد احد", ("", "و", "ف", "ب", "ل")),
    "UNIT_F_20": cl("إحدى احدى واحدة اثنتان اثنتين إثنتان إثنتين", ("", "و", "ف", "ب", "ل")),
    "TENS": {
        p + a + s
        for p in NUM
        for a in "عشر ثلاث أربع اربع خمس ست سبع ثمان تسع".split()
        for s in ("ون", "ين")
    },
    "TENS_W": {
        "و" + a + s
        for a in "عشر ثلاث أربع اربع خمس ست سبع ثمان تسع".split()
        for s in ("ون", "ين")
    },
    "ASHAR": {"عشر", "عشرة"},
    "ASHAR_M": {"عشر"},
    "ASHAR_F": {"عشرة"},
    "ILLA": {"إلا", "الا"},
    # The five nouns in the nominative with a pronoun attached
    "ABU": {
        a + s for a in ("أبو", "أخو", "ابو", "اخو") for s in ("ه", "ها", "هم", "ك", "نا", "كم")
    }
    - {"اخوه"},  # also a misspelling of إخوة
    # Three-letter nouns whose final alif is part of the word (من زِنًا)
    "SHORT_ALIF": set("زنا ربا رضا عصا معا قفا صبا سنا أذا".split()),
    "NOW": {"الآن", "الان"},
    # ال that is part of the word: form VIII nouns of roots starting with ل
    "FALSE_AL": {
        n + s
        for n in "التزام التقاء التفات التماس التحاق التباس التواء التئام التصاق التهاب "
        "التقاط التحام التفاف التهام".split()
        for s in ("", "ا", "ه", "ها", "هم", "ات", "ي")
    }
    | {"الكتروني", "الكترونيا", "الكترونية"},
    # ون that belongs to the root
    "ROOT_WN": {
        p + v
        for p in "يتن"
        for v in "تعاون تهاون عاون خون صون هون كون لون دون مون عفون تكون تدون تهون عنون نون".split()
    },
    # ن that stands for "me" or the feminine plural (أن يقتلونِ، أن يعفونَ)
    "ME_BEFORE": {"أخاف", "فأخاف", "لولا", "رب", "وربكم", "أريد"},
    "ME_VERB": {"يكذبون", "يقتلون", "تفندون", "يحضرون", "ترجمون", "يطعمون"},
    # Past verbs that start with ي
    "PAST_Y": {"يئسوا", "يأسوا", "يسروا", "يبسوا", "يتموا", "يقنوا"},
    # Phrases
    "INSHA": {"انشاء", "إنشاء", "وانشاء", "وإنشاء", "أنشاء"},
    "ALLAH": {"الله"},
    "MASHA": {"ماشاء", "وماشاء"},
    # One-letter words that must be attached to the next word
    "PROCLITIC": {"و", "ف", "ب", "ك", "ل"},
    # Verbs ending in اء + pronoun (not nouns with hamza before a pronoun)
    "HAMZA_VERB": {
        p + v + s
        for p in ("", "و", "ف")
        for v in ("جاء", "شاء", "ساء", "أضاء", "أساء", "أفاء", "أجاء", "باء", "فاء")
        for s in ("ه", "ها", "هم", "هن", "هما", "ك", "كم", "كن", "كما", "نا")
    },
    # وراء + pronoun can follow مَن ("who is behind it") in the accusative
    "HAMZA_WARA": {"وراء" + s for s in ("ه", "ها", "هم", "هن", "هما", "ك", "كم", "كن", "كما", "نا")},
    # Definite words that often follow an indefinite plural/dual without being an idafa owner
    "IDAFA_SKIP": {
        "الذي", "التي", "الذين", "اللذان", "اللتان", "اللذين", "اللتين", "اللاتي", "اللواتي", "اللائي",
        "الآن", "الان", "اليوم", "الأمس", "الامس", "الغد", "الليلة", "البارحة",
        "السبت", "الأحد", "الاحد", "الاثنين", "الإثنين", "الثلاثاء", "الأربعاء", "الاربعاء", "الخميس", "الجمعة",
    },
}

# Fixed misspellings of closed-class words (textbook lists of omitted letters)
MISSPELLED = {
    *cl("هاذا هاذه هاؤلاء هاكذا ذالك لاكن لاكنه لاكنها اللذي اللتي اللذى اللتى"),
    *cl("كذالك لذالك انشاالله انشالله شئ شيئ منذو لمذا لماذ"),
    "اللة",
}

# Sound-plural look-alikes that are really singular or broken plurals
NOT_PLURAL = set("المديون المسنون الصهيون الأذون المليون".split())

# Dual look-alikes that are really singular, plural, masdar (فعلان), or proper names
NOT_DUAL = set("مارتان ضربان الملفان".split())
