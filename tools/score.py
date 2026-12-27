"""
Score the real converted font, rule by rule.

    python tools/score.py                 held-out test sets + clean text
    python tools/score.py --train         the larger set used while writing rules
    python tools/score.py --show RULE     print that rule's disputed hits

Precision: of the words the font underlines, how many are really wrong.
Recall:    of the words that are wrong, how many the font underlines.

The gold corrections miss some mistakes. Hits that gold left alone but that break
a textbook rule are listed in data/adjudicated.json. It quotes test texts that may not
be shared, so it is not in the repository; without it the numbers are equal. Both
numbers are printed: "gold" trusts the corpus only, "checked" adds that file.
"""

import argparse
import json
import re
import sys
from collections import Counter, defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from arabicproof.check import Checker  # noqa: E402
from arabicproof.rules import CASE, SYNTAX  # noqa: E402

RAW = ROOT / "corpora/raw"
MARKS = re.compile("[\u064B-\u065F\u0670\u06D6-\u06ED\u0640]")
AR = re.compile("[\u0621-\u064A]")
FOLD = str.maketrans("أإآىة", "ااايه")
TEST = ["qalb/qalb14_test", "qalb/qalb15_L1-test", "zaebuc/dev", "zaebuc/test"]
TRAIN = ["qalb/qalb14_train", "qalb/qalb14_dev", "zaebuc/train", "qalb/qalb15_L2-train"]

# rule -> offsets, from the underlined word, of the words the rule relates
SPAN = {}
for r in SYNTAX + CASE:
    at = next(i for i, w in enumerate(r.words) if w.flag)
    SPAN[r.name] = [i - at for i in range(len(r.words))]


def labelled(name):
    """Sentences as [(typed, corrected)]."""
    row = []
    for line in (RAW / f"{name}.txt").read_text(encoding="utf-8").split("\n")[1:]:
        cells = line.split("\t")
        if len(cells) != 3:
            if row:
                yield row
            row = []
        elif cells[0]:
            row.append((cells[0], cells[1]))
    if row:
        yield row


def layout(words):
    """Join tokens the way people type: no space before punctuation."""
    text, starts = "", []
    for w in words:
        if text and not re.fullmatch("[،؛؟!.:,;?)»]+", w):
            text += " "
        starts.append(len(text))
        text += w
    return text, starts


def token_at(starts, i):
    k = 0
    while k + 1 < len(starts) and starts[k + 1] <= i:
        k += 1
    return k


def fold(w):
    return MARKS.sub("", w).translate(FOLD)


def is_wrong(row, i, rule):
    """Did the gold correction change what this rule complains about?"""
    if rule in SPAN and SPAN[rule] != [0]:
        around = [row[i + d] for d in SPAN[rule] if 0 <= i + d < len(row)]
        # a neighbour that was only respelled does not prove a grammar mistake
        return any(fold(a) != fold(b) for a, b in around)
    return row[i][0] != row[i][1]


def phrase(row, i, rule):
    span = SPAN.get(rule, [0])
    return " ".join(MARKS.sub("", row[i + d][0]) for d in span if 0 <= i + d < len(row))


def score(checker, names, adjudicated):
    right, checked, wrong = Counter(), Counter(), Counter()
    disputed = defaultdict(Counter)
    total = Counter()
    for name in names:
        for row in labelled(name):
            text, starts = layout([s for s, _ in row])
            by_word = defaultdict(set)
            for at, rule in checker.hits(text):
                if rule != "spacing":
                    by_word[token_at(starts, at)].add(rule)
            bad = {i for i, (s, t) in enumerate(row) if AR.search(s) and s != t}
            total["words"] += sum(bool(AR.search(s)) for s, _ in row)
            total["mistakes"] += len(bad)
            total["found"] += len(bad & set(by_word))
            for i, rules in by_word.items():
                verdicts = []
                for rule in rules:
                    if is_wrong(row, i, rule):
                        right[rule] += 1
                        verdicts.append("right")
                    elif phrase(row, i, rule) in adjudicated.get(rule.split(".")[0], ()):
                        checked[rule] += 1
                        verdicts.append("checked")
                    else:
                        wrong[rule] += 1
                        disputed[rule][phrase(row, i, rule)] += 1
                        verdicts.append("wrong")
                total["flagged"] += 1
                total["gold"] += "right" in verdicts
                total["checked"] += "right" in verdicts or "checked" in verdicts
    return right, checked, wrong, disputed, total


def report(title, result):
    right, checked, wrong, disputed, t = result
    print(f"\n== {title}: {t['words']:,} words, {t['mistakes']:,} mistakes")
    print(
        f"   precision {t['gold'] / t['flagged']:.1%} gold, {t['checked'] / t['flagged']:.1%} checked"
        f" | recall {t['found'] / t['mistakes']:.1%} | {t['flagged']:,} words underlined"
    )
    print(f"   {'rule':26}{'hits':>6}{'gold':>7}{'checked':>9}   hits still counted as false")
    for r in sorted({*right, *checked, *wrong}, key=lambda r: -(right[r] + checked[r] + wrong[r])):
        n = right[r] + checked[r] + wrong[r]
        ex = " | ".join(f"{p}" for p, _ in disputed[r].most_common(6))
        print(f"   {r:26}{n:6}{right[r] / n:7.0%}{(right[r] + checked[r]) / n:9.0%}   {ex}")


def clean_texts():
    data = json.loads((ROOT / "data/quran_full.json").read_text(encoding="utf-8"))
    yield "Quran (vowelized)", [v["text"] for v in data["verses"]]
    news = []
    for part in ("train", "dev", "test"):
        for line in (RAW / f"padt/{part}.conllu").read_text(encoding="utf-8").split("\n"):
            if line.startswith("# text ="):
                news.append(line[8:].strip())
    yield "Edited news (PADT)", news
    books = (RAW / "tashkeela/test.txt").read_text(encoding="utf-8").split("\n")
    yield "Classical books, vowelized (Tashkeela)", books


def clean_report(checker):
    for title, lines in clean_texts():
        words, hits, seen = 0, Counter(), defaultdict(Counter)
        for line in lines:
            words += len(line.split())
            for at, rule in checker.hits(line):
                hits[rule] += 1
                left = line.rfind(" ", 0, at) + 1
                left = line.rfind(" ", 0, max(left - 1, 0)) + 1
                seen[rule][" ".join(line[left:].split()[:3])] += 1
        n = sum(hits.values())
        print(f"\n== {title}: {words:,} words, {n} underlined ({1000 * n / words:.2f} per 1,000)")
        for r, c in hits.most_common():
            print(f"   {r:26}{c:6}   {' | '.join(p for p, _ in seen[r].most_common(6))}")


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser()
    ap.add_argument("--font", type=Path, default=ROOT / "fonts/IBMPlexSansArabic-Regular.ttf")
    ap.add_argument("--train", action="store_true")
    ap.add_argument("--no-clean", action="store_true")
    ap.add_argument("--show")
    args = ap.parse_args()
    path = ROOT / "data/adjudicated.json"
    adjudicated = json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}
    adjudicated = {k: set(v) for k, v in adjudicated.items()}
    checker = Checker(args.font)
    names = TRAIN if args.train else TEST
    if args.show:
        disputed = score(checker, names, adjudicated)[3]
        for r, c in disputed.items():
            if args.show in (r.split(".")[0], "all"):
                print(r, " | ".join(f"{p}:{n}" for p, n in c.most_common()))
        return
    for name in names if not args.train else [names]:
        group = [name] if isinstance(name, str) else name
        report(", ".join(group), score(checker, group, adjudicated))
    if not args.no_clean:
        clean_report(checker)


if __name__ == "__main__":
    main()
