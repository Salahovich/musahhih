"""
Convert fonts and prove that the result is still the same font.

    python tests/test_fonts.py                 the bundled font
    python tests/test_fonts.py DIR_OR_FONT...  any fonts; the ones without Arabic are skipped

For every program and each font:
  * correct text is drawn exactly as before: same glyphs, widths and positions
  * wrong text keeps its letters too, and only gains zero-width underlines
  * every rule flags its example and stays quiet on the corrected one
  * the Arabic font is silent about ayat
  * no text needs more room than Word gives, or it would disappear there
  * a browser always gives a book font the whole passage, also while someone types
"""

import io
import json
import re
import sys
import time
from pathlib import Path

from fontTools.ttLib import TTFont, TTLibError

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from arabicproof.check import Checker, fresh_starts, load, room, shape  # noqa: E402
from arabicproof.compiler import KINDS, FontError  # noqa: E402
from arabicproof.rules import CASE, INWORD, QUOTED, SYNTAX, VOWELS  # noqa: E402

CORRECT = [
    "ذهب الطلاب إلى المدرسة صباحاً، ثم عادوا إلى بيوتهم.",
    "إن المسلمين في كل مكان يصومون شهر رمضان، ولم ينسوا صلاتهم!",
    "هل قرأت هذا الكتاب؟ نعم، قرأته في ثلاثة أيام.",
    "السعر 1,250.50 دولار (تقريباً) — أي ٣٤٪ من الراتب: لا أكثر.",
    "كلمة English وسط الجملة، و﴿قل هو الله أحد﴾ آية.",
    "ـــ تطويـــل ـــ لله الحمد، والله أكبر: صلى الله عليه وسلم.",
    "وجد الولد وقتا، ففتح كتابه وقرأ عن فلسطين وباريس وسيكتبونها غدا.",
    "أ ب و ف، و(ثم) وَصَلَ فَرِيقُنَا.",
    "زرت مدينة پاريس في الصيف.",
]
WRONG = [
    "ذهبت الي المدرسه و كتبت الدرس ، ثم  عدت .",
    "انا احب اللغه العربيه,لاكن لم يكون هذا المدرسة قريبة من بيتى",
    "لا إله إلا الله، في المسلمون الى الله",
    "النواصل بين الناس مهم",
    "وَالنَّوَاصِلُ والقوانيين وفالمدرسةة",
]


UNKNOWN_WORDS = [("unknown", *x.split()) for x in ("النواصل التواصل", "القوانيين القوانين", "وفهمتةا وفهمتها")]

# Many mistakes or many short words
CROWDED = [
    " ".join("ابتثجحخدذرزسشصضطظعغفقكلمنهوي"),
    "الي المدرسه لاكن " * 8,
    "الى " * 12,
    "من ما في لا هو ان قد لم " * 6,
    "انا احب اللغه العربيه لاكن لم يكون هذا المدرسة قريبة من بيتى الى ان او " * 2,
]


def quran(step, cmap):
    """Fully vowelized verses, without the signs this font cannot draw."""
    data = json.loads((ROOT / "data/quran_full.json").read_text(encoding="utf-8"))
    texts = ("".join(c for c in v["text"] if ord(c) in cmap) for v in data["verses"][::step])
    return [" ".join(t.split()) for t in texts]


def hadith(step, cmap):
    out = []
    for path in sorted((ROOT / "data/hadith").glob("*.json")):
        hadiths = json.loads(path.read_text(encoding="utf-8"))["hadiths"]
        out += [part for _, *parts in hadiths[:: step * 3] for part in parts]
    return out


BOOK_TEXT = {"quran": quran, "hadith": hadith}

# The Arabic font leaves ayat alone
AYAT = ["﴿ذهبت الي المدرسه﴾", "﴿إِيَّاكَ نَعْبُدُ﴾", "﴿أُولَٰئِكَ عَلَىٰ هُدًى مِّن رَّبِّهِمْ﴾"]


def check(path, kind):
    try:
        c = Checker(path, kind)
    except (FontError, TTLibError) as e:
        return None, str(e)
    before = load(c.original)
    new = len(c.compiler.base_order)
    problems = []

    def original(text):
        return [(g + c.shift * (g > 0), *rest) for g, *rest in shape(before, text)]

    correct = [x for _, _, x in QUOTED[kind]] if kind in QUOTED else CORRECT
    if ord("پ") not in c.compiler.cmap:  # not every Arabic font has the Persian letters
        correct = [x for x in correct if "پ" not in x]
    for text in [*correct, *BOOK_TEXT.get(kind, quran)(40, c.compiler.cmap)]:
        if original(text) != shape(c.font, text):
            problems.append(f"drawn differently: {text[:60]} {c.hits(text)[:3]}")
    if kind == "arabic" and c.compiler.can_vowel and c.compiler.can_quran:
        problems += [f"an ayah: {text} {c.hits(text)}" for text in AYAT if c.names(text)]
    wrong = [x for _, x, _ in QUOTED[kind]] if kind in QUOTED else WRONG
    for text in wrong:
        after = shape(c.font, text)
        if original(text) != [g for g in after if g[0] < new]:
            problems.append(f"letters moved: {text}")
        for start in {at for at, rule in c.hits(text) if rule != "spacing"}:
            end = min([i for i in range(start, len(text)) if text[i] in " ,،)"] or [len(text)])
            width = sum(g[2] for g in after if start <= g[1] < end)
            reach = max((c.line_width(g[0]) for g in after if g[1] == start), default=0)
            if abs(reach - width) > 0.15 * width + c.upem / 10:
                problems.append(f"line of {reach} under a word of {width}: {text[start:end]}")
        if not c.hits(text):
            problems.append(f"nothing found: {text}")
        if any(g[2] for g in after if g[0] >= new):
            problems.append(f"underline has a width: {text}")
    if kind in QUOTED:
        examples = QUOTED[kind]
        for text in BOOK_TEXT[kind](400, c.compiler.cmap):
            text = re.sub("[\u06d6-\u06ed] ?", "", text)
            if len(starts := fresh_starts(c.font, text)) > 1:
                problems.append(f"may be cut before {starts[1:3]}: {text[:60]}")
    else:
        examples = [(r.name, r.example, r.fixed) for r in SYNTAX]
        if c.compiler.can_vowel:
            examples += [(r.name, r.example, r.fixed) for r in CASE] + INWORD + VOWELS
        if c.compiler.has_lexicon:
            examples += UNKNOWN_WORDS
    vowelled = BOOK_TEXT.get(kind, quran)(40, c.compiler.cmap)
    plain = [re.sub("[\u064b-\u0652\u0670\u06d6-\u06ed]", "", t) for t in vowelled]
    for text in [*correct, *wrong, *vowelled, *plain, *(" ".join([w] * 3) for w in wrong), *CROWDED]:
        used, given = room(c.font, text.strip())
        if used > given:
            problems.append(f"Word would hide it, {used} glyphs of {given}: {text[:60]}")
    for name, example, fixed in examples:
        found = {n.split(".")[0] for n in c.names(example)}
        same = {name.split(".")[0]} | ({"wrong-vowel"} if (name, example, fixed) in INWORD else set())
        if not same & found:  # the word list may catch the same vowel first
            problems.append(f"{name} missed: {example}")
        if c.names(fixed):
            problems.append(f"false alarm {c.names(fixed)}: {fixed}")
    return c, problems


def is_arabic(path):
    try:
        cmap = TTFont(path, fontNumber=0, lazy=True).getBestCmap() or {}
    except Exception:
        return False
    return 0x0628 in cmap and 0x0627 in cmap


def main(args):
    sys.stdout.reconfigure(encoding="utf-8")
    kinds = [k for k in KINDS if f"--{k}" in args] or KINDS  # --arabic, --quran, --hadith
    args = [a for a in args if not a.startswith("--")]
    paths = []
    for a in map(Path, args or [ROOT / "fonts/IBMPlexSansArabic-Regular.ttf"]):
        paths += sorted(p for p in a.iterdir() if p.suffix.lower() in (".ttf", ".otf")) if a.is_dir() else [a]
    failed = 0
    for path, kind in [(path, kind) for path in filter(is_arabic, paths) for kind in kinds]:
        started = time.perf_counter()
        c, problems = check(path, kind)
        name = f"{kind:8}{path.name[:34]}"
        if c is None:
            print(f"SKIP {name:43} {problems}")
            continue
        failed += bool(problems)
        grown = (len(c.data) - len(c.original)) // 1024
        vowels = "" if c.compiler.can_vowel else ", no tashkeel rules"
        print(f"{'FAIL' if problems else 'ok  '} {name:43} +{grown} KB, "
              f"{time.perf_counter() - started:.0f}s{vowels}")
        for p in problems[:6]:
            print("       ", p)
    return failed


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
