"""
Wrong vowels inside a word (the Arabic font), and what every font needs to look up words.

Every known word gets a glyph of its own. To keep that cheap, its start anchor first reads
a few letters (States); the r-th word below a state then uses shared lookup r, which maps
the state to that glyph.

Here such a glyph stands for a vowel profile: which vowels each letter may carry
(data/vowels.json). Words with equal limits share one, and only words with vowels are read.
"""

import json
import re
from collections import defaultdict
from pathlib import Path

DATA = Path(__file__).resolve().parent.parent / "data"
A, U, I, SH, SK = "\u064e", "\u064f", "\u0650", "\u0651", "\u0652"
AN, UN, IN = "\u064b", "\u064c", "\u064d"
VOWELS = A + U + I + AN + UN + IN + SK
OPEN, CLOSE = "\ufd3f", "\ufd3e"
WASLA, DAGGER = "\u0671", "\u0670"


def cells(word):
    """[(letter, vowel or "", has shadda)]"""
    out = []
    for m in re.finditer(f"([ء-ي])([{VOWELS}{SH}{DAGGER}]*)", word):
        out.append((m[1], next((c for c in m[2] if c in VOWELS), ""), SH in m[2]))
    return out


def bare(word):
    return re.sub(f"[{VOWELS}{SH}{DAGGER}]", "", word)


def profiles():
    """
    word -> (vowel limits, letters that take no shadda), as sets of
    (letter index, forbidden vowels) and (letter index, vowel, forbidden vowels after it)
    """
    out = {}
    for text, words in json.loads((DATA / "vowels.json").read_text(encoding="utf-8")).items():
        limits, plain = set(), set()
        for j, cell in enumerate(text.split(" ")):
            own, *pairs = cell.split(",")
            if own.endswith("!"):
                plain.add(j)
            own = own.rstrip("!")
            if own != "*":
                limits.add((j, frozenset(VOWELS) - set(own)))
            for pair in pairs:
                limits.add((j, pair[0], frozenset(VOWELS) - set(pair[1:])))
        for w in words.split():
            out[w] = (frozenset(limits), frozenset(plain))
    return out


class DictionaryRules:
    """Part of Compiler. Runs right after the anchors are in place."""

    def read_dictionary(self):
        """Vowels that no reading of a word has."""
        from .compiler import IGNORE_BASES, IGNORE_LIGS

        p, ws0 = self.pre, self.ws0
        self.ayah_done = self.anchor("ws.done")
        self.skip_ayat()

        # Only words with a vowel sign are looked up
        known, signs = self.anchor("ws.known"), {self.g(c) for c in VOWELS + SH}
        view = self.view({ws0, self.we0, *signs}, IGNORE_BASES | IGNORE_LIGS)
        put = p.single({ws0: known})
        subtables = [p.context([], [{ws0}], x, [(0, put)]) for x in ([signs], [{self.we0}, signs])]
        p.add(6, subtables, view, feature=True)

        book, shared = profiles(), {}
        for limits in book.values():
            if limits not in shared:
                shared[limits] = self.pooled(len(shared))
        self.look_up(known, {w: shared[limits] for w, limits in book.items()}, unknown=ws0)
        self.check_vowels("wrong-vowel", {g: limits for limits, g in shared.items()})
        p.add(1, [p.single_table(dict.fromkeys(shared.values(), ws0))], feature=True)

    def skip_ayat(self):
        """
        Text between ﴿ and ﴾ is Quran, often in its own spelling, so rules leave it alone.
        Up to 3 signs (...) may stand between words. A line can hold only one of the two
        brackets, so the words are followed from both.
        """
        p, ws0, we0, only = self.pre, self.ws0, self.we0, self.only_anchors
        opening, closing, done = self.gs(OPEN), self.gs(CLOSE), self.ayah_done
        if (opening | closing) & {g for ch, g in self.cmap.items() if chr(ch) not in OPEN + CLOSE}:
            opening = closing = set()  # some fonts draw ﴿ ﴾ with the glyphs of ( )
        self.can_quran = bool(opening and closing)
        if not self.can_quran:
            return
        between = [[self.others - opening - closing] * n for n in range(4)]
        put = [(0, p.single({ws0: done}))]
        subtables = [p.context([*x, *gap], [{ws0}], [], put) for x in ([opening], [{done}, {we0}]) for gap in between]
        p.add(6, subtables, only, feature=True)
        subtables = [p.backwards([], ws0, [{we0}, *gap, x], done) for x in (closing, {done}) for gap in between]
        p.add(8, subtables, only, feature=True)

    def look_up(self, known, target, unknown=None):
        """
        Turn the start anchor of each word in `target` into its glyph. Other words get the glyph
        `unknown`; without it they keep those of the states, which are returned.
        """
        from .compiler import States

        p = self.pre
        states = States("wk", [(w + "$", g) for w, g in sorted(target.items())], [])
        if unknown:
            states.glyphs = {s: self.pooled(i) for i, s in enumerate(states.glyphs)}
        glyphs = self.advance(states, known, "start")
        self.dictionary_anchors.update(glyphs.values())
        table, rows = {}, defaultdict(dict)
        for s, inside in states.rules_by_state().items():
            for r, (_, g) in enumerate(inside):
                rows[r][glyphs[s]] = g
        row = {r: p.single(m) for r, m in rows.items()}
        for s, inside in states.rules_by_state().items():
            table[glyphs[s]] = [(self.string(t), row[r]) for r, (t, _) in enumerate(inside)]
        subtables = p.anchored(table, "start")
        if unknown:
            put = p.single(dict.fromkeys(glyphs.values(), unknown))
            subtables.append(p.context([], [set(glyphs.values())], [], [(0, put)]))
        p.add(6, subtables, self.see_anchors, feature=True)
        return set(glyphs.values())

    def check_vowels(self, name, words):
        """
        `words`: glyph -> (vowel limits, letters that take no shadda), see profiles().

        First each vowel gets the number of the letter it stands on. Vowels already numbered are
        out of sight, so the number is simply how many letters stand before the next one.
        """
        from .compiler import IGNORE_BASES, IGNORE_LIGS

        p, letters, start = self.pre, self.letters, set(words)
        hit = self.glyph(f"late.{name}")
        self.late_hits = {hit: self.glyph(f"ap.{name}")}
        where = defaultdict(lambda: defaultdict(set))  # letter -> (vowel before, wrong signs) -> words
        for g, (limits, no_shadda) in words.items():
            for j, *seen, wrong in limits:
                where[j + len(seen)][*seen, wrong].add(g)
            for j in no_shadda:
                where[j][(frozenset(SH),)].add(g)
        size, numbered = max(where) + 1, {}
        for signs in (VOWELS, SH):
            subtables = []
            for j in range(size):
                numbered |= {(c, j): self.glyph(f"on{j}.{ord(c):x}") for c in signs}
                put = p.single({self.g(c): numbered[c, j] for c in signs})
                subtables.append(p.context([start, *[letters] * (j + 1)], [self.gs(signs)], [], [(0, put)]))
            p.add(6, subtables, self.view(start | self.gs(signs)), feature=True)

        put = p.multiple({g: [g, hit] for g in numbered.values()})
        for j, rows in sorted(where.items()):
            groups = defaultdict(list)  # what a lookup has to see besides the words -> its rules
            for (*seen, wrong), at in sorted(rows.items(), key=lambda kv: repr(sorted(map(str, kv[0])))):
                see = [(c, j) for c in (SH if SH in wrong else VOWELS)] + [(c, j - 1) for c in VOWELS if seen]
                rule = p.context(
                    [at, *({numbered[v, j - 1]} for v in seen)], [{numbered[c, j] for c in wrong}], [], [(0, put)]
                )
                groups[tuple(see)].append(rule)
            for see, subtables in groups.items():
                view = self.view(start | {numbered[x] for x in see}, IGNORE_BASES | IGNORE_LIGS)
                p.add(6, subtables, view, feature=True)
        p.add(1, [p.single_table({g: self.g(c) for (c, _), g in numbered.items()})], feature=True)

    def pooled(self, i):
        """
        Glyphs for the many states of one step. The next step uses the same ones for something else,
        because a font has no room for all of them at once, so a step may not leave any behind.
        """
        return self.anchor(f"any.{i}")

    def anchor(self, name):
        self.dictionary_anchors.add(name)
        return self.glyph(name)
