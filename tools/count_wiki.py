"""Count words, and words that follow a function word, in the Wikipedia shard."""

import pickle
import re
from collections import Counter
from pathlib import Path

import pyarrow.parquet as pq

ROOT = Path(__file__).resolve().parent.parent
SRC = ROOT / "corpora/raw/wiki/0000.parquet"
OUT = ROOT / "corpora/cache/wiki_counts.pkl"

MARKS = re.compile("[\u064B-\u065F\u0670\u0640]")
# Words, or any other single character that is not a space
TOKEN = re.compile("[\u0621-\u063A\u0641-\u064A]+|[^\\s]")
AR = re.compile("^[\u0621-\u063A\u0641-\u064A]+$")

NUMBERS = (
    "ثلاثة أربعة خمسة ستة سبعة ثمانية تسعة عشرة ثلاث أربع خمس ست سبع ثمان ثماني تسع عشر "
    "عشرون عشرين ثلاثون ثلاثين أربعون أربعين خمسون خمسين ستون ستين سبعون سبعين "
    "ثمانون ثمانين تسعون تسعين"
).split()
FUNCTION = (
    "هذا هذه ذلك تلك لم لن كي لكي أن إن لأن كأن لعل ليت كانوا ليسوا أصبحوا ظلوا سوف لا ما يا "
    "كان ليس أصبح يكون في إلى على عن من بين ضد منذ خلال"
).split()
EXTRA_HEADS = {p + w for p in ("", "و", "ف", "ب", "ل", "ك") for w in NUMBERS + FUNCTION}


def main():
    uni = Counter()
    # pass 1: unigrams
    pf = pq.ParquetFile(SRC)
    texts = []
    for batch in pf.iter_batches(columns=["text"], batch_size=2000):
        for t in batch.column(0).to_pylist():
            texts.append(MARKS.sub("", t))
    for t in texts:
        uni.update(w for w in TOKEN.findall(t) if AR.match(w))
    print("tokens", sum(uni.values()), "types", len(uni))
    # pass 2: bigrams whose first word is common enough to be a function word
    heads = {w for w, c in uni.most_common(1500)} | EXTRA_HEADS
    big = Counter()
    for t in texts:
        toks = TOKEN.findall(t)
        for a, b in zip(toks, toks[1:]):
            if a in heads and AR.match(b):
                big[(a, b)] += 1
    print("bigrams", len(big))
    OUT.parent.mkdir(exist_ok=True)
    with open(OUT, "wb") as f:
        pickle.dump({"uni": uni, "big": big}, f)


if __name__ == "__main__":
    main()
