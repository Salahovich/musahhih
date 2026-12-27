"""
How many tashkeel mistakes the font finds.

No public corpus labels these mistakes, so this changes one sign at a time in
correct, fully vowelized classical text (the Tashkeela test set) and counts how
often the font notices.
"""

import random
import re
import sys
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from arabicproof.check import Checker  # noqa: E402
from tools.score_books import MARKS, wrong_inside  # noqa: E402

A, U, I, SH, SK = "\u064e", "\u064f", "\u0650", "\u0651", "\u0652"
AN, UN, IN = "\u064b", "\u064c", "\u064d"
L, V = "[ء-ي]", f"[{A}{U}{I}]"
WORD = f"[ء-ي{A}{U}{I}{SH}{SK}]+?{L}{SH}?"
PREP = f"(?:فِي|عَلَى|إِلَى|عَنْ|مِنْ|عَنِ|مِنَ|مِنِ) "
END = "(?= )"
SAMPLES = 400

# name: (text before the sign, the sign, text after it, the wrong sign)
MISTAKES = {
    "damma after a preposition": (PREP + "ال" + WORD, I, END, lambda s: U),
    "fatha after a preposition": (PREP + "ال" + WORD, I, END, lambda s: A),
    "dammatan after a preposition": (PREP + WORD, IN, END, lambda s: UN),
    "damma after إنّ / أنّ": (f"[أإ][{A}{I}]ن(?:{SH}{A}|{A}{SH}) ال" + WORD, A, END, lambda s: U),
    "damma after لم": (f"لَمْ [يتنأ]{WORD}", SK, END, lambda s: U),
    "damma after أن": (f"أَنْ ي{WORD}", A, END, lambda s: U),
    "tanween with ال": (" ال" + WORD, V, END, lambda s: {A: AN, U: UN, I: IN}[s]),
    "no shadda on a sun letter": (" ال[ثدذرزسشصضطظن]", SH, "", lambda s: ""),
    "shadda on a moon letter": (f" ال{SK}?[بجحخعغفقكمهي]", "", f"(?={V})", lambda s: SH),
    "two vowels on one letter": (L, V, f"(?={L})", lambda s: s + random.choice((A + U + I).replace(s, ""))),
    "damma before alif": ("[بتجدرسعفقكم]", A, "(?=ا)", lambda s: U),
    "no fatha before ة": (L, A, "(?=ة)", lambda s: random.choice(U + I + SK)),
}


def inside_words(checker):
    print("Wrong vowel inside ordinary words")
    news = []
    for part in ("train", "dev", "test"):
        split = 0  # عليهم is stored as two pieces, which nobody types as words
        for line in (ROOT / "corpora/raw" / f"padt/{part}.conllu").read_text(encoding="utf-8").split("\n"):
            if m := re.match(r"\d+-(\d+)\t", line):
                split = int(m[1])
            elif not line:
                split = 0
            m = re.search(r"^(?=(\d+)\t).*Vform=([^|]+)", line)
            if not m or int(m[1]) <= split:
                continue
            if re.fullmatch(f"[ء-ي{MARKS}]{{3,}}", m[2]) and re.search(f"[{MARKS}]", m[2]):
                news.append(m[2])
    books = re.findall(f"[ء-ي][ء-ي{MARKS}]+", (ROOT / "corpora/raw" / "tashkeela/test.txt").read_text(encoding="utf-8"))
    for name, words in (("news", news), ("classical books", books)):
        clean = Counter(w for w in words if "wrong-vowel" in checker.names(w))
        rows = [b for w in random.sample(words, 6000) if (b := wrong_inside([w]))]
        found = sum("wrong-vowel" in checker.names(w) for w, in rows)
        print(f"  {name:18}found {found / len(rows):.0%}, false alarms {1000 * sum(clean.values()) / len(words):.2f} "
              f"per 1,000   {' '.join(w for w, _ in clean.most_common(8))}")


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    random.seed(1)
    checker = Checker(ROOT / "fonts/IBMPlexSansArabic-Regular.ttf")
    inside_words(checker)
    lines = (ROOT / "corpora/raw/tashkeela/test.txt").read_text(encoding="utf-8").split("\n")
    for name, (before, sign, after, wrong) in MISTAKES.items():
        rule = re.compile(f"({before})({sign}){after}")
        places = [(line, m) for line in lines for m in list(rule.finditer(line))[:2]]
        random.shuffle(places)
        places = places[:SAMPLES]
        found = 0
        for line, m in places:
            bad = line[: m.start(2)] + wrong(m.group(2)) + line[m.end(2) :]
            found += len(checker.hits(bad)) > len(checker.hits(line))
        print(f"{name:32}{found:5}/{len(places)}  {found / max(len(places), 1):.0%}")


if __name__ == "__main__":
    main()
