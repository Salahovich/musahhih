"""
How well the Quran and hadith fonts notice a changed text. One mistake at a time is planted
in correct text. The Arabic font is checked too: it has to leave ayat alone.

    python tools/score_books.py            both
    python tools/score_books.py hadith     one
"""

import json
import random
import re
import sys
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from arabicproof.check import Checker  # noqa: E402

A, U, I = "\u064e", "\u064f", "\u0650"
MARKS = "\u064b-\u0652"
RAW = ROOT / "corpora/raw"


def other(vowel):
    return random.choice((A + U + I).replace(vowel, ""))


def wrong_ending(words):
    at = [i for i, w in enumerate(words) if w[-1] in A + U + I]
    if at:
        i = random.choice(at)
        return [*words[:i], words[i][:-1] + other(words[i][-1]), *words[i + 1 :]]


def wrong_inside(words):
    at = [(i, m.start()) for i, w in enumerate(words) for m in re.finditer(f"(?<=[ء-ي])[{A}{U}{I}](?=[ء-ي])", w)]
    if at:
        i, j = random.choice(at)
        return [*words[:i], words[i][:j] + other(words[i][j]) + words[i][j + 1 :], *words[i + 1 :]]


def replaced(words):
    i = random.randrange(len(words))
    return [*words[:i], random.choice(VOCABULARY), *words[i + 1 :]]


def dropped(words):
    if len(words) > 3:
        i = random.randrange(1, len(words) - 1)
        return [*words[:i], *words[i + 1 :]]


def swapped(words):
    if len(words) > 2:
        i = random.randrange(len(words) - 1)
        return [*words[:i], words[i + 1], words[i], *words[i + 2 :]]


def misspelled(words):
    at = [(i, j) for i, w in enumerate(words) for j, c in enumerate(w)
          if c in "إأآةى" or c == "ه" and not re.search("[ء-ي]", w[j + 1 :])]
    if at:
        i, j = random.choice(at)
        c = {"إ": "ا", "أ": "ا", "آ": "ا", "ة": "ه", "ى": "ي", "ه": "ة"}[words[i][j]]
        rest = words[i][j + 1 :].replace("\u0670", "")
        return [*words[:i], words[i][:j] + c + rest, *words[i + 1 :]]


def plain(text):
    return re.sub(f"[{MARKS}\u0670]", "", text)


def quran():
    """(passages as lists of words, name -> correct texts)"""
    verses = json.loads((ROOT / "data/quran_full.json").read_text(encoding="utf-8"))["verses"]
    ayat = [re.sub("[\u06d6-\u06ed]", "", v["text"]).split() for v in verses]
    texts = {"one ayah at a time": [v["text"] for v in verses]}
    texts["ten ayat together"] = [" ".join(texts["one ayah at a time"][i : i + 10]) for i in range(0, len(verses), 10)]
    texts["numbered (1)"] = [f"{a['text']} (1) {b['text']}" for a, b in zip(verses, verses[1:])]
    texts["without vowels"] = [plain(v["text"]) for v in verses]
    texts["قال تعالى: (...) [البقرة: 1]"] = [f"قال تعالى: ({t}) [البقرة: 1]" for t in texts["without vowels"]]
    for path in sorted((RAW / "quran").glob("quran-*.json")):
        surahs = json.loads(path.read_text(encoding="utf-8"))["data"]["surahs"]
        texts[path.stem] = [a["text"].strip("\ufeff\n") for s in surahs for a in s["ayahs"]]
    return ayat, texts


def hadith():
    parts, texts, quoted = [], {}, []
    for path in sorted((ROOT / "data/hadith").glob("*.json")):
        here = [p for _, *ps in json.loads(path.read_text(encoding="utf-8"))["hadiths"] for p in ps]
        texts[path.stem], parts = here, parts + here
        source = json.loads((RAW / f"hadith/ara-{path.name}").read_text(encoding="utf-8"))["hadiths"]
        whole = [h["text"] for h in source if h["text"].count('"') % 2 == 0 and "\ufffd" not in h["text"]]
        quoted += [q for text in whole for q in text.split('"')[1::2]]
    texts["without vowels"] = [plain(p) for p in parts]
    texts["قال رسول الله ... رواه مسلم"] = [
        f"قال رسول الله صلى الله عليه وسلم {p} رواه مسلم" for p in texts["without vowels"]
    ]
    texts["between quote marks in the source"] = quoted
    return [p.split() for p in parts], texts


def score(kind, checker, arabic):
    global VOCABULARY
    passages, texts = {"quran": quran, "hadith": hadith}[kind]()
    VOCABULARY = [w for p in passages for w in p]
    texts["part of a passage"] = [
        " ".join(p[i : i + random.randint(1, 8)]) for p in passages for i in [random.randrange(len(p))]
    ]
    print(f"{kind}: false alarms on correct text")
    for name, lines in texts.items():
        seen, total = Counter(), 0
        for line in lines:
            total += len(line.split())
            for at, rule in checker.hits(line):
                seen[rule, line[at:].split(" ")[0]] += 1
        print(f"  {name:36}{sum(seen.values()):6} of {total:,} words   "
              + " | ".join(f"{w} {r} {n}" for (r, w), n in seen.most_common(5)))
        if kind == "quran" and (wrong := sum(len(arabic.hits(f"﴿{line}﴾")) for line in lines)):
            print(f"  {'':36}{wrong:6} in the Arabic font")

    print("One planted mistake per passage: noticed")
    for change in (wrong_ending, wrong_inside, replaced, dropped, swapped, misspelled):
        for vowels in (True, False):
            if not vowels and change in (wrong_ending, wrong_inside):
                continue
            rows = []
            for words in random.sample(passages, 2000):
                bad = change(words)
                if bad and bad != words and (vowels or plain(" ".join(bad)) != plain(" ".join(words))):
                    rows.append(bool(checker.hits(" ".join(bad) if vowels else plain(" ".join(bad)))))
            name = change.__name__.replace("_", " ") + ("" if vowels else ", no vowels typed")
            print(f"  {name:36}{sum(rows)}/{len(rows)}  {sum(rows) / len(rows):.1%}")

    print("One word replaced, no vowels typed: noticed")
    for low, high in ((2, 3), (4, 7), (8, 15), (16, 2000)):
        some = [p for p in passages if low <= len(p) <= high]
        rows = []
        for words in random.choices(some, k=1000):
            words = [plain(w) for w in words]
            bad = [plain(w) for w in replaced(words)]
            if bad != words:
                rows.append(bool(checker.hits(" ".join(bad))))
        print(f"  {low} to {high} words".ljust(28) + f"{sum(rows) / len(rows):.1%}")


def main(kinds):
    sys.stdout.reconfigure(encoding="utf-8")
    font = ROOT / "fonts/IBMPlexSansArabic-Regular.ttf"
    arabic = Checker(font, "arabic")
    for kind in kinds or ("quran", "hadith"):
        random.seed(7)
        score(kind, Checker(font, kind), arabic)


if __name__ == "__main__":
    main(sys.argv[1:])
