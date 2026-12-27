"""
Read what a rule underlines in ordinary text, to judge it by eye.

    python tools/try_rules.py                     hits per rule in Wikipedia, news and the Quran
    python tools/try_rules.py dual-genitive       ... and 60 random hits of that rule, in context
    python tools/try_rules.py this- --show 100    rules whose name starts with this-

Precision of a rule = the share of its hits that are real mistakes. Edited news and the Quran
should have next to none. Wikipedia has real mistakes, so read those hits one by one.
"""

import argparse
import random
import re
import sys
from collections import Counter, defaultdict
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import pyarrow.parquet as pq

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from arabicproof.check import Checker  # noqa: E402
from tools.score import clean_texts  # noqa: E402

FONT = ROOT / "fonts/IBMPlexSansArabic-Regular.ttf"
WIKI = ROOT / "corpora/raw/wiki/0000.parquet"
checker = None


def start():
    global checker
    checker = Checker(FONT)


def hits(job):
    title, lines = job
    out, words = [], 0
    for line in lines:
        words += line.count(" ") + 1
        for at, rule in checker.hits(line):
            left = max(0, line.rfind(" ", 0, max(0, at - 25)) + 1)
            out.append((rule, f"{line[left:at]}[{line[at:].split(' ')[0]}]{line[at:at + 60][len(line[at:].split(' ')[0]):]}"))
    return title, words, out


def wikipedia(words):
    """Paragraphs of random articles, always the same ones."""
    texts = pq.read_table(WIKI, columns=["text"]).column(0).to_pylist()
    random.Random(7).shuffle(texts)
    lines = []
    for t in texts:
        for line in t.split("\n"):
            if len(re.findall("[ء-ي]+", line)) > 7:
                lines.append(line[:2000])
                words -= line.count(" ") + 1
        if words < 0:
            return lines
    return lines


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("rules", nargs="*", help="start of the names of the rules to show")
    ap.add_argument("--show", type=int, default=60)
    ap.add_argument("--words", type=int, default=3_000_000, help="how much of Wikipedia to read")
    ap.add_argument("--seed", type=int, default=1)
    ap.add_argument("--jobs", type=int, default=3)
    args = ap.parse_args()

    jobs = []
    for title, lines in [*clean_texts(), ("Wikipedia", wikipedia(args.words))]:
        jobs += [(title, lines[i : i + 2000]) for i in range(0, len(lines), 2000)]
    words, found = Counter(), defaultdict(lambda: defaultdict(list))
    with ProcessPoolExecutor(args.jobs, initializer=start) as pool:
        for title, n, out in pool.map(hits, jobs):
            words[title] += n
            for rule, text in out:
                found[rule][title].append(text)
    print("words read:", ", ".join(f"{t} {n:,}" for t, n in words.items()))
    for rule in sorted(found):
        if not args.rules or rule.startswith(tuple(args.rules)):
            print(f"{rule:28}" + " | ".join(f"{t} {len(found[rule][t]):,}" for t in words))
            if args.rules:
                for title in words:
                    all_hits = found[rule][title]
                    for text in random.Random(args.seed).sample(all_hits, min(args.show, len(all_hits))):
                        print(f"    {title[:5]}  {text}")


if __name__ == "__main__":
    main()
