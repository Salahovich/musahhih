"""
Learn which words exist -> data/words.txt

Camel Morph MSA knows about 45,000 stems and how prefixes and suffixes join them. That makes more
than a hundred million written forms, so they are not listed. They are folded into the smallest
machine that reads a word letter by letter and says whether it is a word.

  1. Stems: those that occur in Arabic Wikipedia. The rest would only make the font bigger.
  2. Names and new words that the database lacks: those that Wikipedia has often enough, without
     the ones that look like a mistyped common word.
  3. Every word of the Quran, and those the hadith books have a few times.

A leading و or ف is not stored. The font steps over it, see arabicproof/lexicon.py.
Each line of the file is a state: * if a word may end there, then letters with the line they lead to.
The first three lines are where a word starts: any word, after و, after ف.
"""

import json
import pickle
import re
import sys
from collections import Counter, defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from tools.morphology import Morphology  # noqa: E402
from tools.train import skeleton  # noqa: E402

COUNTS = ROOT / "corpora/cache/wiki_counts.pkl"
OUT = ROOT / "data/words.txt"
LETTERS = "ءآأؤإئابةتثجحخدذرزسشصضطظعغفقكلمنهوىي"
MARKS = re.compile("[\u064b-\u065f\u0670\u0640\u06d6-\u06ed]")
WORD = re.compile(f"[{LETTERS}]+")
CONJUNCTIONS = "وف"

SEEN = 3  # rarer words of Wikipedia are not looked at
NAME = 20  # how often Wikipedia must have a word that the database lacks
MISTYPED = 10  # a word with a letter missing is a typo if the right one is so much more common
SWAPPED = 100  # the same for two letters that changed places


class Parts:
    """The written prefixes, stems and suffixes of the database, and which of them fit together."""

    def __init__(self, db):
        def written(entries):
            out = defaultdict(set)
            for forms in entries.values():
                for category, form, _ in forms:
                    out[MARKS.sub("", form).replace("ٱ", "ا")].add(category)
            return dict(out)

        self.prefixes, self.stems, self.suffixes = map(written, (db.prefix, db.stem, db.suffix))
        self.stems_after, self.suffixes_after, self.ends = (defaultdict(set) for _ in range(3))
        for a, b in db.fits["AB"]:
            self.stems_after[a].add(b)
        for b, c in db.fits["BC"]:
            self.suffixes_after[b].add(c)
        for a, c in db.fits["AC"]:
            self.ends[a].add(c)
        self.longest = [max(map(len, x)) for x in (self.prefixes, self.stems, self.suffixes)]

    def fit(self, prefix, stem, suffix):
        ends = self.suffixes[suffix]
        return any(
            b in self.stems_after[a] and ends & self.suffixes_after[b] & self.ends[a]
            for a in self.prefixes[prefix]
            for b in self.stems[stem]
        )

    def stem(self, word):
        """The longest stem that explains the word, or None."""
        found = None
        for i in range(min(len(word), self.longest[0]) + 1):
            if word[:i] not in self.prefixes:
                continue
            for j in range(max(i, len(word) - self.longest[2]), len(word) + 1):
                stem, suffix = word[i:j], word[j:]
                if stem in self.stems and suffix in self.suffixes and len(stem) > len(found or ""):
                    if self.fit(word[:i], stem, suffix):
                        found = stem
        return found


def mistyped(word, count, real):
    """Is this a much more common word with a letter missing, or with two letters swapped?"""
    if len(word) < 6:
        return False
    whole = (word[:i] + c + word[i:] for i in range(len(word) + 1) for c in LETTERS)
    turned = (word[:i] + word[i + 1] + word[i] + word[i + 2 :] for i in range(len(word) - 1))
    return max(real[w] for w in whole) >= MISTYPED * count or max(real[w] for w in turned) >= SWAPPED * count


def vocabulary(parts):
    """(stems in use, words to add)"""
    with open(COUNTS, "rb") as fh:
        counts = pickle.load(fh)["uni"]
    stems, real, common, unknown = set(), Counter(), Counter(), {}
    for word, n in counts.items():
        if n < SEEN or len(word) < 2 or not WORD.fullmatch(word):
            continue
        if stem := parts.stem(word):
            stems.add(stem)
            real[word] = n
            common[skeleton(word)] = max(common[skeleton(word)], n)
        else:
            unknown[word] = n
    names = {
        w for w, n in unknown.items()
        if n >= NAME and common[skeleton(w)] < 3 * n and not mistyped(w, n, real)
    }
    names -= {w for w in names if w[0] in "وفبل" and w[1:] in names}
    verses = json.loads((ROOT / "data/quran_full.json").read_text(encoding="utf-8"))["verses"]
    quran = set(WORD.findall(MARKS.sub("", " ".join(v["text"] for v in verses))))
    hadith = Counter()
    for path in (ROOT / "data/hadith").glob("*.json"):
        hadith.update(WORD.findall(MARKS.sub("", path.read_text(encoding="utf-8"))))
    print(f"{len(stems):,} stems, {len(names):,} names and new words")
    added = {p + w for w in names for p in ("", "ب", "ل")} | quran | {w for w, n in hadith.items() if n >= 3}
    return stems, added


def tree(items):
    """[({letter: node}, what ends here)]; a node comes after the one it hangs on"""
    nodes = [({}, set())]
    for word, value in items:
        at = 0
        for c in word:
            if c not in nodes[at][0]:
                nodes[at][0][c] = len(nodes)
                nodes.append(({}, set()))
            at = nodes[at][0][c]
        nodes[at][1].update(value)
    return nodes


def below(nodes):
    """What ends at each node or after it."""
    out = [frozenset()] * len(nodes)
    for i in range(len(nodes) - 1, -1, -1):
        after, here = nodes[i]
        out[i] = frozenset(here.union(*(out[m] for m in after.values())))
    return out


class Machine:
    """
    States with the same future are one state.

    Which prefix goes with which suffix is not kept (كاتبه is fine, so الكاتبه is too). It would
    make the machine a third bigger and find almost nothing more: other rules know such endings.
    """

    def __init__(self, parts, stems, added):
        self.rows, self.known = [], {}
        self.after = parts.suffixes_after
        self.prefixes = tree(
            (p, {b for a in cats for b in parts.stems_after[a]})
            for p, cats in sorted(parts.prefixes.items())
            if not (p and p[0] in CONJUNCTIONS or len(p) > 1 and p[0] == "أ")  # the أ of a question
        )
        self.stems = tree((s, parts.stems[s]) for s in sorted(stems))
        self.suffixes = tree((s, parts.suffixes[s]) for s in sorted(parts.suffixes))
        self.added = tree((w, {1}) for w in sorted(added))
        self.stems_below, self.suffixes_below = below(self.stems), below(self.suffixes)
        self.memo, self.joined = {}, {}
        whole = self.read(self.enter(0, {}, {}, 0))
        # After و the rest may be any word, or the rest of a word that begins with it: وقت
        first, self.memo = dict(self.rows[whole][1]), {}
        starts = [self.join(frozenset({whole, first[c]})) for c in CONJUNCTIONS]
        alone = {c: m for c, m in first.items() if c not in CONJUNCTIONS}
        self.starts = [self.state(False, alone), *starts]

    def state(self, final, arrows):
        row = (final, tuple(sorted(arrows.items())))
        if row not in self.known:
            self.known[row] = len(self.rows)
            self.rows.append(row)
        return self.known[row]

    def enter(self, prefix, stems, suffixes, added):
        """Everything the letters read so far can be. A prefix or stem may end here."""
        if prefix is not None and (fit := frozenset(self.prefixes[prefix][1]) & self.stems_below[0]):
            stems[0] = stems.get(0, frozenset()) | fit
        done = {b for node, allowed in stems.items() for b in allowed & self.stems[node][1]}
        if done and (fit := frozenset().union(*(self.after[b] for b in done)) & self.suffixes_below[0]):
            suffixes[0] = suffixes.get(0, frozenset()) | fit
        return prefix, frozenset(stems.items()), frozenset(suffixes.items()), added

    def read(self, at):
        if at in self.memo:
            return self.memo[at]
        prefix, stems, suffixes, added = at
        nodes = [self.stems[n][0] for n, _ in stems] + [self.suffixes[n][0] for n, _ in suffixes]
        nodes += [tree[n][0] for tree, n in ((self.prefixes, prefix), (self.added, added)) if n is not None]
        arrows = {}
        for c in {c for node in nodes for c in node}:

            def step(nodes, some, under):
                out = {}
                for n, allowed in some:
                    m = nodes[n][0].get(c)
                    if m is not None and (left := allowed & under[m]):
                        out[m] = left
                return out

            arrows[c] = self.read(self.enter(
                None if prefix is None else self.prefixes[prefix][0].get(c),
                step(self.stems, stems, self.stems_below),
                step(self.suffixes, suffixes, self.suffixes_below),
                None if added is None else self.added[added][0].get(c),
            ))
        final = any(allowed & self.suffixes[n][1] for n, allowed in suffixes)
        final = final or added is not None and bool(self.added[added][1])
        arrows = {c: m for c, m in arrows.items() if self.rows[m] != (False, ())}
        self.memo[at] = self.state(final, arrows)
        return self.memo[at]

    def join(self, states):
        """One state that does what several do."""
        if states not in self.memo:
            arrows = defaultdict(set)
            for s in states:
                for c, m in self.rows[s][1]:
                    arrows[c].add(m)
            arrows = {c: self.join(frozenset(m)) for c, m in arrows.items()}
            self.memo[states] = self.state(any(self.rows[s][0] for s in states), arrows)
        return self.memo[states]

    def write(self, path):
        """In the order a reader meets them, so that the file is the same every time."""
        order = dict.fromkeys(self.starts)
        assert len(order) == 3
        todo = list(order)
        for s in todo:
            for _, m in self.rows[s][1]:
                if m not in order:
                    order[m] = None
                    todo.append(m)
        number = {s: i for i, s in enumerate(order)}
        lines = ["*" * self.rows[s][0] + "".join(f"{c}{number[m]}" for c, m in self.rows[s][1]) for s in order]
        path.write_text("\n".join(lines), encoding="utf-8", newline="\n")
        widest, here = 0, set(self.starts)
        while here:
            widest = max(widest, len(here))
            here = {m for s in here for _, m in self.rows[s][1]}
        print(f"{len(lines):,} states, at most {widest:,} for one letter, {path.stat().st_size:,} bytes")


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    parts = Parts(Morphology())
    Machine(parts, *vocabulary(parts)).write(OUT)


if __name__ == "__main__":
    main()
