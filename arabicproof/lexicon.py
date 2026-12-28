"""
Words that no dictionary has (the Arabic font).

data/words.txt is a machine that reads a word letter by letter, see tools/train_words.py. Its
states become glyphs, and the start anchor of a word turns from one into the next. Step n reads
letter n of every word, so the states of one step never meet those of another. They share their
glyphs, and only the widest step has to fit into the font.

The line is gray: it says that the font does not know the word, not that the word is wrong.
"""

import re
from collections import defaultdict

from .dictionary import DATA
from .rules import UNKNOWN

# Tried group by group, common letters first, so that few rules are tried for each word
GROUPS = "ايل نرم توب ةدع سقف كحج هشأى طخصضإ زثغذءظئآؤ".split()
CONJUNCTIONS = "وف"  # stepped over; the words are stored without them


def machine():
    """[(may a word end here, {letter: next state})]; the first three: any word, after و, after ف"""
    lines = (DATA / "words.txt").read_text(encoding="utf-8").split("\n")
    return [(x.startswith("*"), {c: int(n) for c, n in re.findall(r"([ء-ي])(\d+)", x)}) for x in lines]


def steps(rows):
    """The states of each step: {state: number of its glyph}, equal letters side by side."""
    here = {0: 0, 1: 1, 2: 2}
    while here:
        yield here
        after = {}
        for c in "".join(GROUPS):
            for s in here:
                if (m := rows[s][1].get(c)) is not None:
                    after.setdefault(m, len(after))
        here = after


class Lexicon:
    """Part of Compiler. Runs last, on words that no other rule has marked."""

    has_lexicon = False

    def unknown_words(self):
        from .compiler import IGNORE_BASES, IGNORE_LIGS, MOST_GLYPHS

        rows = machine()
        path = list(steps(rows))
        states = [f"lex.{i}" for i in range(max(map(len, path)))]
        # The underlines still need some room too
        if len(self.base_order) + len(self.new) + len(states) > MOST_GLYPHS - 3000:
            return
        self.has_lexicon = True
        p, letters, ends, see = self.pre, self.letters, set(self.end), self.see_anchors
        for name in states:
            self.anchor(name)
        ask, good, bad = (self.anchor(f"lex.{x}") for x in ("ask", "good", "bad"))

        def turn(glyphs, new):
            return [(0, p.single(dict.fromkeys(glyphs, new)))]

        starts = {g for g, c in self.start.items() if "AYAH" not in c}
        view = self.view({*self.markers, *self.start, *ends}, IGNORE_BASES | IGNORE_LIGS)
        marked = p.context([set(self.markers)], [starts], [])
        p.add(6, [marked, p.context([], [starts], [], turn(starts, ask))], view, feature=True)

        # The anchor changes places with a leading و, and back again if the word is unknown
        there, back = [], []
        for i, c in enumerate(CONJUNCTIONS, 1):
            g = self.g(c)
            there.append(p.context([], [{ask}, {g}], [letters], [*turn([ask], g), (1, p.single({g: states[i]}))]))
            back.append(p.context([], [{g}, {bad}], [], [*turn([g], bad), (1, p.single({bad: g}))]))
        one_letter = p.context([], [{ask}], [letters, ends], turn([ask], good))
        p.add(6, [one_letter, *there, p.context([], [{ask}], [], turn([ask], states[0]))], see, feature=True)

        foreign = letters - self.gs("".join(GROUPS))  # Persian letters, the tatweel
        for n, here in enumerate(path):
            after = path[n + 1] if n + 1 < len(path) else {}
            alive, gap, subtables = set(states[: len(here)]), [letters] * n, []
            to_good, to_bad = turn(alive, good), turn(alive, bad)
            for group in GROUPS:
                inside = []
                for c in group:
                    if arrows := {states[i]: states[after[rows[s][1][c]]] for s, i in here.items() if c in rows[s][1]}:
                        inside.append(p.context([], [set(arrows)], [*gap, {self.g(c)}], [(0, p.single(arrows))]))
                if inside:
                    nested = p.add(6, [*inside, p.context([], [alive], [], to_bad)], see)
                    subtables.append(p.context([], [alive], [*gap, self.gs(group)], [(0, nested)]))
            if final := {states[i] for s, i in here.items() if rows[s][0]}:
                subtables.append(p.context([], [final], [*gap, ends], to_good))
            if foreign:
                subtables.append(p.context([], [alive], [*gap, foreign], to_good))
            subtables.append(p.context([], [alive], [*gap, letters | ends], to_bad))
            p.add(6, subtables, see, feature=True)
        p.add(6, back, see, feature=True)

        mark = self.glyph("mk.unknown")
        self.markers[mark] = UNKNOWN
        rest = dict.fromkeys([ask, good, *states], self.ws0)
        p.add(1, [p.single_table({bad: mark, **rest})], feature=True)
        p.multiple({self.ws0: []}, feature=True)
