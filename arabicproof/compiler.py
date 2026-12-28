"""
Compile the rules into a font.

How it works
------------
All detection happens at the very start of `ccmp`, before the font swaps any
glyph, so rules see one glyph per typed character and work in every font:

  1. Invisible anchors are put around each word:   [ws] ا ل ك ت ا ب [we]
  2. Anchors change state while lookups read the word's first/last letters, then
     take a tag for the word's grammatical classes.
  3. Anchors are GDEF marks in their own attachment class. A lookup that ignores
     bases and other marks sees only `ws we ws we ...`, so one short context can
     relate neighbouring words of any length.
  4. A wrong word gets an invisible marker in front of it, and every anchor is
     deleted. Correct text therefore reaches the font's own rules untouched.

At the end of `calt` the marker turns into a zero-width line as long as its word.

Word gives a text room for twice its characters (at least 64), and glyphs that are deleted
again still count. A paragraph that needs more disappears. So glyphs are changed where
possible, and few are inserted: about three for each word. See check.room().
"""

import io
import json
import unicodedata
from collections import defaultdict
from pathlib import Path

import uharfbuzz as hb
from fontTools.colorLib.builder import buildCOLR, buildCPAL
from fontTools.pens.boundsPen import BoundsPen
from fontTools.pens.t2CharStringPen import T2CharStringPen
from fontTools.pens.ttGlyphPen import TTGlyphPen
from fontTools.ttLib import TTFont, newTable
from fontTools.ttLib.tables import otTables as ot
from fontTools.varLib import instancer

from .books import BookRules
from .dictionary import DictionaryRules
from .lexicon import Lexicon
from .rules import BOOK, CASE, COLORS, INWORD, SPACING, SPELLING, STARTS, SYNTAX, TASHKEEL, W
from .words import CLOSED, MISSPELLED

MODEL = Path(__file__).resolve().parent.parent / "data" / "model.json"

F, D, K, SH, SK = "\u064e", "\u064f", "\u0650", "\u0651", "\u0652"
TF, TD, TK = "\u064b", "\u064c", "\u064d"
VOWELS = F + D + K
TANWEEN = TF + TD + TK
SUN = "تثدذرزسشصضطظلن"
MOON = "أإآابجحخعغفقكموهيء"
LETTERS = "ءآأؤإئابةتثجحخدذرزسشصضطظعغفقكلمنهوىي"

IGNORE_BASES, IGNORE_LIGS, IGNORE_MARKS, USE_MARK_SET = 0x0002, 0x0004, 0x0008, 0x0010
KINDS = ("arabic", "quran", "hadith")  # the fonts this tool makes
NO_DICTIONARY = "no dictionary"  # option of the Arabic font: no gray lines, half the size
MOST_GLYPHS = 65_535
BUCKET = 100  # rules one anchor state may hold before it is split
MAX_SUBTABLE = 40_000  # bytes, safely under the 64K offset limit
LONGEST_LINE, MOST_LETTERS = 8, 14  # how far an underline reaches, in em and in letters

# Typed vowels can change what a word is: مَن is not مِن, لِمَ is not لم.
# (class, vowel pattern, class to add or None to remove the first one).
# A tuple in a pattern is optional; "$" is the end of the word.
REVOWEL = [
    ("MIN", ["م", K], "MINK"),
    ("MIN", ["م", F], None),
    ("LAM", ["ل", K], None),
    ("LAM", ["ل", (F,), "م", "$", F], None),
    ("PREP", ["ع", (F,), "ل", K], None),
    ("PREP", ["ع", (F,), "ل", (F,), "ى", "$", SH], None),
    ("INNA", ["أإ", (F, K), "ن", "$", SK], None),
    ("INNA", ["أإ", (F, K), "ن", "$", K], None),
    ("AN", ["أ", (F,), "ن", "$", SH], None),
    ("BIAL", ["بل", K], "BIALK"),
]


class FontError(Exception):
    """The font cannot be converted; the message says why."""


# ------------------------------------------------------------------ OpenType building


def _records(pairs):
    out = []
    for position, lookup in pairs:
        r = ot.SubstLookupRecord()
        r.SequenceIndex, r.LookupListIndex = position, lookup
        out.append(r)
    return out


class Lookups:
    """A growing LookupList. Glyph classes are passed as plain sets."""

    def __init__(self, gid):
        self.gid = gid
        self.items = []
        self.features = []  # indices the feature itself runs, in order

    def add(self, kind, subtables, flag=0, feature=False):
        lookup = ot.Lookup()
        lookup.SubTable = []
        if kind == 1:  # a table of single substitutions holds about 30,000
            pairs = [list(st.mapping.items()) for st in subtables]
            subtables = [self.single_table(x[i : i + 15000]) for x in pairs for i in range(0, len(x), 15000)]
        for st in subtables:
            e = ot.ExtensionSubst()
            e.Format, e.ExtensionLookupType, e.ExtSubTable = 1, kind, st
            lookup.SubTable.append(e)
        if isinstance(flag, tuple):  # (flag, index of a set of marks to see)
            flag, lookup.MarkFilteringSet = flag
        lookup.LookupType, lookup.LookupFlag = 7, flag
        lookup.SubTableCount = len(lookup.SubTable)
        self.items.append(lookup)
        if feature:
            self.features.append(len(self.items) - 1)
        return len(self.items) - 1

    def coverage(self, glyphs):
        c = ot.Coverage()
        c.glyphs = sorted(set(glyphs), key=self.gid)
        return c

    @staticmethod
    def single_table(mapping):
        st = ot.SingleSubst()
        st.mapping = dict(mapping)
        return st

    def single(self, mapping):
        return self.add(1, [self.single_table(mapping)])

    def multiple(self, mapping, feature=False):
        pairs, subtables = list(mapping.items()), []
        for i in range(0, len(pairs), 3000):
            st = ot.MultipleSubst()
            st.mapping = {k: list(v) for k, v in pairs[i : i + 3000]}
            subtables.append(st)
        return self.add(2, subtables, feature=feature)

    def context(self, back, inp, ahead, records=()):
        """Chaining context over glyph sets, all in reading order."""
        st = ot.ChainContextSubst()
        st.Format = 3
        st.BacktrackCoverage = [self.coverage(g) for g in reversed(back)]
        st.InputCoverage = [self.coverage(g) for g in inp]
        st.LookAheadCoverage = [self.coverage(g) for g in ahead]
        st.BacktrackGlyphCount = len(back)
        st.InputGlyphCount = len(inp)
        st.LookAheadGlyphCount = len(ahead)
        st.SubstLookupRecord = _records(records)
        st.SubstCount = len(st.SubstLookupRecord)
        return st

    def backwards(self, back, old, ahead, new):
        """One glyph `old` -> `new`; a lookup of these runs from the end of the text to its start."""
        st = ot.ReverseChainSingleSubst()
        st.Format = 1
        st.Coverage = self.coverage([old])
        st.BacktrackCoverage = [self.coverage(g) for g in reversed(back)]
        st.LookAheadCoverage = [self.coverage(g) for g in ahead]
        st.BacktrackGlyphCount, st.LookAheadGlyphCount = len(back), len(ahead)
        st.GlyphCount, st.Substitute = 1, [new]
        return st

    def anchored(self, table, side, second=None):
        """
        {anchor glyph: [(glyphs, lookup)]} -> subtables matching exact strings read
        outwards from the anchor: ahead for side "start", back for side "end".
        With `second`, that glyph must follow the anchor, and it is the one changed.
        A row may have a third item: glyphs on the other side, also read outwards.
        """
        chunks, size = [[]], 0
        for g in sorted(table, key=self.gid):
            rs = ot.ChainSubRuleSet()
            rs.ChainSubRule = []
            for glyphs, lookup, *other in table[g]:
                r = ot.ChainSubRule()
                other = other[0] if other else []
                r.Backtrack = list(glyphs if side == "end" else other)
                r.Input = [second] if second else []
                r.LookAhead = list(glyphs if side == "start" else other)
                r.BacktrackGlyphCount = len(r.Backtrack)
                r.InputGlyphCount = 1 + len(r.Input)
                r.LookAheadGlyphCount = len(r.LookAhead)
                r.SubstLookupRecord = _records([] if lookup is None else [(len(r.Input), lookup)])
                r.SubstCount = len(r.SubstLookupRecord)
                rs.ChainSubRule.append(r)
            rs.ChainSubRuleCount = len(rs.ChainSubRule)
            cost = 8 + sum(18 + 2 * sum(len(x) for x in (row[0], *row[2:])) for row in table[g])
            if chunks[-1] and size + cost > MAX_SUBTABLE:
                chunks.append([])
                size = 0
            chunks[-1].append((g, rs))
            size += cost
        out = []
        for chunk in filter(None, chunks):
            st = ot.ChainContextSubst()
            st.Format = 1
            st.Coverage = self.coverage(g for g, _ in chunk)
            st.ChainSubRuleSet = [rs for _, rs in chunk]
            st.ChainSubRuleSetCount = len(chunk)
            out.append(st)
        return out


def shift_lookups(obj, by, seen):
    """Renumber every lookup reference inside an otTables tree."""
    if id(obj) in seen:
        return
    seen.add(id(obj))
    if isinstance(obj, (list, tuple)):
        for x in obj:
            shift_lookups(x, by, seen)
    elif isinstance(obj, ot.BaseTable):
        obj.ensureDecompiled()
        for name, value in list(vars(obj).items()):
            if name == "LookupListIndex":
                shifted = [v + by for v in value] if isinstance(value, list) else value + by
                setattr(obj, name, shifted)
            else:
                shift_lookups(value, by, seen)


# ---------------------------------------------------------------------- anchor states


class States:
    """
    Reading words letter by letter would need one pass per letter. Instead an
    anchor reads only as many letters as it takes to keep each rule bucket small.
    Strings read outwards from the anchor; a final "$" is the word's other end.
    """

    def __init__(self, prefix, rules, forced):
        self.rules = rules  # [(string, payload)]
        names = {""}
        for f in forced:
            names.update(f[:i] for i in range(len(f) + 1))
        todo = [("", rules)]
        while todo:
            s, inside = todo.pop()
            deeper = defaultdict(list)
            for r in inside:
                if len(r[0]) > len(s) and r[0][len(s)] != "$":
                    deeper[r[0][len(s)]].append(r)
            split = len(inside) > BUCKET and len(s) < 6
            for c, rs in deeper.items():
                if split:
                    names.add(s + c)
                if s + c in names:
                    todo.append((s + c, rs))
        self.glyphs = {s: f"{prefix}.{i}" for i, s in enumerate(sorted(names))}

    def rules_by_state(self):
        """state -> the rules a word resting in that state still has to test."""
        out = defaultdict(list)
        for text, payload in self.rules:
            if text.endswith("$"):
                body = text[:-1]
                rest = next(
                    body[:i] for i in range(len(body), -1, -1) if body[:i] in self.glyphs
                )
                out[rest].append((text, payload))
                continue
            for s in self.glyphs:
                if s.startswith(text) or (
                    text.startswith(s) and text[: len(s) + 1] not in self.glyphs
                ):
                    out[s].append((text, payload))
        return out


# ------------------------------------------------------------------------ the compiler


class Compiler(DictionaryRules, BookRules, Lexicon):
    def __init__(self, font: TTFont, kind="arabic", options=()):
        assert kind in KINDS
        self.font, self.kind, self.options = font, kind, options
        self.cmap = font.getBestCmap() or {}
        self.check()
        self.base_order = list(font.getGlyphOrder())
        self.new = {}  # glyph name -> rectangle or None, in glyph-ID order
        self.new_ids = {}
        self.markers = {}  # marker glyph -> color
        self.layers = {}  # colored bar -> [(shape, color)]
        self.mark_sets = []  # marks that some of our lookups see
        self.dictionary_anchors = set()
        self.pre = Lookups(self.gid)  # before the font's own rules
        self.post = Lookups(self.gid)  # after them
        marks = VOWELS + TANWEEN + SH + SK
        self.haraka = {c: self.cmap[ord(c)] for c in marks if ord(c) in self.cmap}
        self.can_vowel = len(self.haraka) == len(marks)
        self.attach_base = self.used_attach_classes()
        self.start_states, self.inword, self.spot = [], {}, None

    def check(self):
        font = self.font
        missing = [c for c in LETTERS if ord(c) not in self.cmap]
        if missing:
            raise FontError(f"not an Arabic font: no glyph for {' '.join(missing)}")
        if 0x20 not in self.cmap:
            raise FontError("the font has no space glyph")
        if "GSUB" not in font or not font["GSUB"].table.LookupList:
            raise FontError("the font has no GSUB rules, so its letters cannot join")
        owner = {}
        for c in LETTERS:
            other = owner.setdefault(self.cmap[ord(c)], c)
            if other != c:
                raise FontError(f"the font draws {other} and {c} with the same glyph")
        if "glyf" not in font and "CFF " not in font:
            raise FontError("only TrueType and CFF outlines are supported")
        if "COLR" in font and font["COLR"].version != 0:
            raise FontError("COLR v1 color fonts are not supported")

    # -- glyph bookkeeping

    def gid(self, name):
        i = self.new_ids.get(name)
        return self.font.getGlyphID(name) if i is None else len(self.base_order) + i

    def glyph(self, name, rect=None):
        if name not in self.new:
            self.new_ids[name] = len(self.new)
            self.new[name] = rect
        return name

    def g(self, ch):
        return self.cmap[ord(ch)]

    def gs(self, chars):
        return {self.cmap[ord(c)] for c in chars if ord(c) in self.cmap}

    # -- our two mark classes

    def used_attach_classes(self):
        gdef = self.font.get("GDEF")
        cd = getattr(gdef.table, "MarkAttachClassDef", None) if gdef else None
        return max(cd.classDefs.values(), default=0) if cd else 0

    @property
    def see_anchors(self):
        """Letters and anchors are visible; vowels and markers are not."""
        return (self.attach_base + 1) << 8

    @property
    def only_anchors(self):
        """Nothing but the stream `ws we ws we ...` (and punctuation) is visible."""
        return self.see_anchors | IGNORE_BASES | IGNORE_LIGS

    @property
    def see_markers(self):
        return (self.attach_base + 2) << 8

    def view(self, marks, flag=0):
        """A lookup flag that shows only these marks (and letters, unless `flag` hides them)."""
        gdef = self.font.get("GDEF")
        sets = getattr(gdef.table, "MarkGlyphSetsDef", None) if gdef else None
        self.mark_sets.append(set(marks))
        return flag | USE_MARK_SET, (len(sets.Coverage) if sets else 0) + len(self.mark_sets) - 1

    # -- main sequence

    def run(self):
        self.classify()
        if self.can_vowel:
            self.shadda_first()
        self.insert_anchors()
        self.run_arabic() if self.kind == "arabic" else self.run_book()
        self.remove_anchors()
        self.underlines()
        self.install_gdef()
        self.hide_from_font()
        self.install_gsub()
        self.install_glyphs()
        self.install_colors()

    def run_arabic(self):
        """Spelling, spacing, grammar and tashkeel."""
        self.model = json.loads(MODEL.read_text(encoding="utf-8"))
        if self.can_vowel:
            self.read_dictionary()
            self.protect_pronouns()
        self.read_starts()
        if self.can_vowel:
            self.apply_vowels_to_tags()
        self.read_ends()
        for rule in SYNTAX:
            self.syntax(rule)
        self.spelling_suffixes()
        if self.can_vowel:
            self.case_states()
            for rule in CASE:
                self.syntax(rule)
            self.inside_words()
        self.collect({"spelling-ending": (self.bad_end, SPELLING)}, TASHKEEL)
        self.spacing()
        if NO_DICTIONARY not in self.options:
            self.unknown_words()

    def run_book(self):
        """Everything typed must be the text of one book."""
        if not self.can_vowel:
            raise FontError("the font lacks some tashkeel signs, so it cannot check a vowelized text")
        self.read_book()
        self.start = {self.ws0: frozenset(), self.ayah_done: frozenset({"AYAH"})}
        self.end = {self.we0: ("", ""), self.bad_end: ("", "")}
        self.inside_words()
        self.collect({f"{self.kind}-ending": (self.bad_end, BOOK)}, BOOK)

    def classify(self):
        cmap = self.cmap

        def arabic(cp):
            return (
                0x0620 <= cp <= 0x064A or 0x066E <= cp <= 0x06D3 and cp != 0x0670
                or cp in (0x06D5, 0x06FA, 0x06FB, 0x06FC, 0x06FF)
            )

        self.letters = {g for cp, g in cmap.items() if arabic(cp)}
        self.space = {cmap[0x20]}
        self.marks = {
            g for cp, g in cmap.items() if unicodedata.category(chr(cp)) in ("Mn", "Me")
        } - self.letters
        # Joined shapes such as U+FE8D are outputs of the font, not typed characters
        shapes = {
            g for cp, g in cmap.items()
            if 0xFB50 <= cp <= 0xFDFF and cp not in (0xFD3E, 0xFD3F) or 0xFE70 <= cp <= 0xFEFC
        }
        self.others = set(cmap.values()) - self.letters - self.space - self.marks - shapes | {".notdef"}

    def shadda_first(self):
        """Either sign can be typed first on a letter. Browsers put the shadda first, Windows does not."""
        p, sh = self.pre, self.g(SH)
        vowels = sorted(set(self.haraka.values()) - {sh})
        to_shadda = p.single(dict.fromkeys(vowels, sh))
        subtables = [p.context([], [{v}, {sh}], [], [(0, to_shadda), (1, p.single({sh: v}))]) for v in vowels]
        p.add(6, subtables, feature=True)

    def mark_ligatures(self):
        """Glyphs that stand for several marks at once, e.g. shadda + fatha."""
        out = set()
        for lookup in self.font["GSUB"].table.LookupList.Lookup:
            for st in lookup.SubTable:
                st = getattr(st, "ExtSubTable", st)
                for first, ligatures in getattr(st, "ligatures", {}).items():
                    for lig in ligatures:
                        if self.marks.issuperset([first, *lig.Component]):
                            out.add(lig.LigGlyph)
        return out

    def insert_anchors(self):
        """
        [ws] and [we] around each word. Single letters next to each other (ا ب ت) are a list or
        initials, not words: they get only a mark that keeps the words around them apart.
        """
        self.ws0, self.we0 = self.glyph("ws.root"), self.glyph("we.root")
        self.lone = self.anchor("ws.lone")
        p, one, gap = self.pre, [self.letters], [self.space]
        long, lone = one * 2, p.multiple({g: [self.lone, g] for g in self.letters})
        for start in (True, False):
            put = p.multiple({g: [self.ws0, g] if start else [g, self.we0] for g in self.letters})
            put, single = [(0, put)], [(0, lone)] if start else []
            inside = [([], one, []), (one, [], put)]
            if start:
                inside = [(one, [], []), ([], one, put)]
            rows = [
                *inside,
                (long + gap, gap + long, put),
                (one + gap, gap + long, single),
                ([], gap + long, put),
                ([], gap + one, single),
                (long + gap, [], put),
                (one + gap, [], single),
                ([], [], put),
            ]
            p.add(6, [p.context(back, one, ahead, do) for back, ahead, do in rows], IGNORE_MARKS, feature=True)

    def protect_pronouns(self):
        """
        ه is a pronoun, not a mistyped ة, when it carries a vowel or follows one
        other than fatha. Its own end anchor keeps the whole-word rules away.
        """
        p, ha = self.pre, self.gs("ه")
        self.we_pronoun = self.glyph("we.pronoun")
        put = [(0, p.single({self.we0: self.we_pronoun}))]
        subtables = [
            p.context([self.gs(D + K + SK), ha], [{self.we0}], [], put),
            p.context([ha], [{self.we0}], [self.gs(VOWELS)], put),
        ]
        p.add(6, subtables, feature=True)

    def string(self, text):
        return [self.we0 if c == "$" else self.g(c) for c in text]

    def advance(self, states, root, side):
        """One pass per letter read; the per-letter lookups are shared by all passes."""
        glyphs = {**states.glyphs, "": root}
        for n in glyphs.values():
            self.glyph(n)
        by_letter = defaultdict(dict)
        for s, n in glyphs.items():
            if s:
                by_letter[s[-1]][glyphs[s[:-1]]] = n
        step = {c: self.pre.single(m) for c, m in sorted(by_letter.items())}
        for depth in range(1, max(map(len, glyphs)) + 1):
            table = defaultdict(list)
            for s in sorted(glyphs):
                if len(s) == depth:
                    table[glyphs[s[:-1]]].append((self.string(s), step[s[-1]]))
            self.pre.add(6, self.pre.anchored(table, side), self.see_anchors, feature=True)
        return glyphs

    # -- word starts: spelling and grammatical classes

    @staticmethod
    def start_classes(text):
        return {k for k, ps in STARTS.items() if text.startswith(ps)}

    def word_classes(self):
        classes = {**CLOSED, **{k: set(v) for k, v in self.model["classes"].items()}}

        def attached(words):
            """المسلمون -> بالمسلمون، للمسلمون؛ اللاعبان -> باللاعبان، للاعبان"""
            return {
                p + x
                for w in words
                for p in ("", "و", "ف")
                for x in ("ب" + w, ("ل" if w.startswith("الل") else "لل") + w[2:])
            }

        classes["REAL"] = set(self.model["spelling"]["real_suffix"])
        classes["BI_NOM"] = attached(classes["NOM_DEF"])
        classes["BI_SINGULAR"] = attached(classes["YUN_SINGULAR"])
        classes["BI_DUAL"] = attached(classes["DUAL_DEF"])
        words = defaultdict(set)
        for name, members in classes.items():
            for w in members:
                words[w].add(name)
        return {w: frozenset(c | self.start_classes(w)) for w, c in words.items()}

    def tag(self, classes):
        classes = frozenset(classes)
        if classes not in self.tags:
            self.tags[classes] = self.glyph(f"ws.tag{len(self.tags)}")
            self.start[self.tags[classes]] = classes
        return self.tags[classes]

    def read_starts(self):
        spelling = self.model["spelling"]
        wrong = [(t, "spelling") for t in spelling["prefix"]]
        wrong += [(t, "spelling-letter") for t in spelling["swap"]]
        wrong += [(w + "$", "spelling-list") for w in sorted(MISSPELLED)]
        wrong += [(t, "joined-words") for t in self.model["joined"]]
        words = self.word_classes()
        # The first match wins, so real words come before the prefixes that catch them
        rules = [(w + "$", ("real", "")) for w in spelling["real_prefix"]]
        rules += [(t, ("wrong", r)) for t, r in wrong]
        rules += [(w + "$", ("tag", c)) for w, c in sorted(words.items())]
        states = States("ws", rules, [p for ps in STARTS.values() for p in ps])
        glyphs = self.advance(states, self.ws0, "start")

        self.start, self.tags = {}, {}
        for c in sorted(set(words.values()), key=sorted):
            self.tag(c)
        # Words in no list are known by their first letters only
        rest = {n: self.tag(self.start_classes(t)) for t, n in glyphs.items()}
        if self.can_vowel:
            self.start[self.ayah_done] = frozenset({"AYAH"})
        for cls, _, add in REVOWEL:
            for c in list(self.start.values()):
                if cls in c:
                    self.tag(c | {add} if add else c - {cls})

        colors = {"joined-words": SPACING}
        inside, lookup = states.rules_by_state(), {}
        used = defaultdict(set)  # payload -> the states its lookup has to cover
        for t, rs in inside.items():
            for _, payload in rs:
                used[payload].add(glyphs[t])
        for payload, at in sorted(used.items(), key=lambda kv: (kv[0][0], sorted(kv[0][1]))):
            kind, arg = payload
            if kind == "real":
                continue
            lookup[payload] = (
                self.marker(arg, colors.get(arg, SPELLING), at)
                if kind == "wrong"
                else self.pre.single(dict.fromkeys(at, self.tags[arg]))
            )
        for kind in ("wrong", "tag"):
            table = {}
            for t, rs in inside.items():
                hits = [
                    (self.string(x), lookup.get(p))
                    for x, p in rs
                    if p[0] == kind or p[0] == "real" and kind == "wrong"
                ]
                if any(at is not None for _, at in hits):
                    table[glyphs[t]] = hits
            self.pre.add(6, self.pre.anchored(table, "start"), self.see_anchors, feature=True)
        self.pre.add(1, [self.pre.single_table(rest)], feature=True)
        self.start_states = list(glyphs.values())

    def apply_vowels_to_tags(self):
        p = self.pre
        particle, vowel = self.gs("وف"), set(self.haraka.values())
        for cls, pattern, add in REVOWEL:
            change = {
                g: self.tag(c | {add} if add else c - {cls})
                for g, c in list(self.start.items())
                if cls in c
            }
            put = p.single(change)
            spelled = [[]]
            for item in pattern:
                if isinstance(item, tuple):
                    spelled += [s + [self.gs(item)] for s in spelled]
                else:
                    spelled = [s + [{self.we0} if item == "$" else self.gs(item)] for s in spelled]
            subtables = [
                p.context([], [set(change)], lead + s, [(0, put)])
                for lead in ([], [particle], [particle, vowel])
                for s in spelled
            ]
            p.add(6, subtables, feature=True)

    # -- word ends

    def read_ends(self):
        spelling = self.model["spelling"]
        rules = [(t[::-1], "word") for t in spelling["suffix"]]
        rules += [(t[::-1], "al") for t in spelling["suffix_al"]]
        forced = {"ين", "ون", "ان", "ه", "م", "ن", "ى"}
        for rule in SYNTAX + CASE:
            for w in [w for seq in (rule.words, *rule.unless) for w in seq]:
                forced.update(w.ends + w.not_ends)
        self.end_states = States("we", rules, [f[::-1] for f in forced])
        self.end_glyphs = self.advance(self.end_states, self.we0, "end")
        # glyph -> (known suffix, final haraka)
        self.end = {n: (s[::-1], "") for s, n in self.end_glyphs.items()}
        if self.can_vowel:
            self.end[self.we_pronoun] = ("ه", "")

    def spelling_suffixes(self):
        p, plain = self.pre, list(self.end_glyphs.values())
        self.bad_end = self.glyph("we.bad")
        # Words with the article have their own suffix rules, so they get own states
        with_al = {n: self.glyph(f"{n}.al") for n in plain}
        al = {g for g, c in self.start.items() if c & {"AL", "AL_JOINED", "BIAL"}}
        gate = p.single(with_al)
        p.add(6, [p.context([al], [set(plain)], [], [(0, gate)])], self.only_anchors, feature=True)
        put = p.single(dict.fromkeys([*plain, *with_al.values()], self.bad_end))
        table = defaultdict(list)
        for s, rs in self.end_states.rules_by_state().items():
            n = self.end_glyphs[s]
            for text, kind in rs:
                table[n if kind == "word" else with_al[n]].append((self.string(text), put))
        p.add(6, p.anchored(table, "end"), self.see_anchors, feature=True)
        self.end |= {a: self.end[n] for n, a in with_al.items()}
        self.end[self.bad_end] = ("", "")

    def case_states(self):
        """Replace the end anchor by the final haraka of the word."""
        p, h = self.pre, {c: {g} for c, g in self.haraka.items()}
        suffix = {g: s for g, (s, _) in self.end.items() if g != self.bad_end}
        every = set(suffix)

        def ending(*ends):
            return {g for g, s in suffix.items() if s.endswith(ends)}

        put = {}
        for k in ("u", "hu", "un", "an", "in", "a", "nn"):
            self.end[self.glyph(f"we.{k}")] = ("", k)
            put[k] = p.single(dict.fromkeys(every, f"we.{k}"))
        subtables = [
            p.context([self.gs("أإا"), *v, self.gs("ن")], [ending("ن")], [h[SH]], [(0, put["nn"])])
            for v in ([], [self.gs(VOWELS)])
        ]
        subtables.append(p.context([h[TF], self.gs("ا")], [every], [], [(0, put["an"])]))
        for k, inp, mark in (
            ("un", every, TD),
            ("in", every, TK),
            ("an", every - ending("ى"), TF),
            ("hu", ending("ه", "م"), D),
            ("u", every - ending("ه", "م"), D),
            ("a", every - ending("ين", "ون", "ان"), F),
        ):
            for lead in ([], [h[SH]]):
                subtables.append(p.context([], [inp], [*lead, h[mark]], [(0, put[k])]))
        p.add(6, subtables, feature=True)

    # -- rules over neighbouring words

    def anchors(self, w: W):
        """The start and end anchor glyphs that a word description matches."""
        start = {
            g
            for g, c in self.start.items()
            if (not w.has or c & set(w.has)) and not c & set(w.no)
        }
        end = {
            g
            for g, (suffix, haraka) in self.end.items()
            if (not w.ends or suffix.endswith(w.ends))
            and not (w.not_ends and suffix.endswith(w.not_ends))
            and (not w.haraka or haraka in w.haraka)
            and haraka not in w.no_haraka
        }
        return start, end

    def marker(self, rule, color, at=None):
        """Lookup that puts the rule's invisible marker behind a start anchor."""
        mk = self.glyph(f"mk.{rule}")
        self.markers[mk] = color
        return self.pre.multiple({g: [g, mk] for g in at or self.start})

    def syntax(self, rule):
        put = self.marker(rule.name, rule.color)
        subtables = []
        for seq, records in [*((u, ()) for u in rule.unless), (rule.words, [(0, put)])]:
            at = 2 * next(i for i, w in enumerate(seq) if w.flag)
            stream = [glyphs for w in seq for glyphs in self.anchors(w)]
            assert all(stream), f"rule {rule.name} can never match"
            subtables.append(
                self.pre.context(stream[:at], [stream[at]], stream[at + 1 :], records)
            )
        self.pre.add(6, subtables, self.only_anchors, feature=True)

    # -- vowel signs that cannot stand where they were typed

    def inside_words(self):
        p, h = self.pre, {c: {g} for c, g in self.haraka.items()}
        ws, letters = set(self.start), self.gs(LETTERS)
        vowel, any_mark = self.gs(VOWELS), set(self.haraka.values())
        not_shadda = any_mark - h[SH]
        sun, moon = self.gs(SUN) - self.gs("ت"), self.gs(MOON)
        # Where the article can start. الت… is left out of the sun letters because
        # in التَزم and الْتقى the lam is a root letter.
        lead, al = self.gs("وفبك"), [self.gs("ا"), self.gs("ل")]
        article = [[ws, *x, *al] for x in ([], [lead], [lead, any_mark])]
        before_alif = letters - self.gs("و")
        contexts = {
            "two-vowels": [([], [not_shadda], [not_shadda])],
            "tanween-inside": [([], [self.gs(TANWEEN)], [letters - self.gs("اىو")])],
            "sukun-first": [([ws, letters - self.gs("بل")], [h[SK]], [])],
            "ta-marbuta-vowel": [([], [self.gs(D + K + SK)], [self.gs("ة")])],
            "damma-alif": [
                ([before_alif, *x], [h[D]], [self.gs("ا")]) for x in ([], [h[SH]])
            ],
            "sun-letter-shadda": [(a, [sun], [vowel]) for a in article],
            "lam-sukun-sun": [(a, [h[SK]], [sun - self.gs("ز")]) for a in article],  # الْزَمْ is a verb
            "moon-letter-shadda": [
                (a + x, [moon], [h[SH]]) for a in article for x in ([], [h[SK]])
            ],
        }
        assert set(contexts) == {name for name, *_ in INWORD}
        for name, rows in contexts.items():
            hit = self.inword[name] = self.glyph(f"ap.{name}")
            put = p.multiple({g: [g, hit] for g in letters | any_mark})
            p.add(6, [p.context(b, i, a, [(0, put)]) for b, i, a in rows], feature=True)

    def collect(self, hits, color):
        """Turn hits found inside or at the end of a word into a marker at its start."""
        p = self.pre
        if self.can_vowel:
            p.multiple({late: [hit] for late, hit in self.late_hits.items()}, feature=True)
            for hit in self.late_hits.values():
                self.inword[hit.removeprefix("ap.")] = hit
        hits |= {name: (g, color) for name, g in self.inword.items()}
        ours = self.kind != "arabic"
        for name, (g, color) in hits.items():
            put = self.marker(name, color)
            skip = {"REAL"} if name == "spelling-ending" else set()
            start = {g for g, c in self.start.items() if ("AYAH" in c) == ours and not c & skip}
            # Marks on the last letter come after the end anchor
            ahead = [[{g}]] if color == SPELLING else [[{g}], [set(self.end), {g}]]
            subtables = [p.context([], [start], x, [(0, put)]) for x in ahead]
            view = self.only_anchors
            if color == SPELLING:  # one line is enough: الى is a wrong word with a wrong ending
                marked = set(self.markers) - {f"mk.{name}"}
                subtables.insert(0, p.context([], [start], [marked]))
                view = self.view({g, *marked, *self.start, *self.end}, IGNORE_BASES | IGNORE_LIGS)
            p.add(6, subtables, view, feature=True)

    def spacing(self):
        p, sp, letters = self.pre, self.space, self.letters
        no_space_before, space_after = self.gs("،؛؟!.:"), self.gs("،؛؟!")
        latin = self.gs("?,;")
        self.spot = self.glyph("ms.spacing")
        put = p.multiple({g: [self.spot, g] for g in sp | no_space_before | space_after | latin})
        one, two = [(0, put)], [(1, put), (0, put)]
        particle = {g for g, c in self.start.items() if "PROCLITIC" in c}
        p.add(
            6,
            [p.context([particle, letters, set(self.end)], [sp], [set(self.start)], one)],
            self.see_anchors,
            feature=True,
        )
        # Nothing is skipped here, so the pause signs of the Quran (word ۖ word)
        # do not look like two spaces in a row.
        word_end = letters | self.marks | set(self.end) | set(self.inword.values())
        word_start = {self.lone, *self.start, *self.markers}
        dot = self.gs(".")
        subtables = [
            p.context([word_end], [sp, dot], [dot]),  # a gap in a quotation: كلمة ... كلمة
            p.context([word_end], [sp, no_space_before], [], two),
            p.context([word_end], [sp, sp], [word_start], two),
            p.context([word_end], [latin], [], one),
            p.context([], [latin | space_after], [word_start], one),
        ]
        p.add(6, subtables, feature=True)

    def remove_anchors(self):
        """
        Leave only the letters and the markers. The first letter of a word was split into
        [anchor, letter], and Windows puts a vowel, a dot or a hamza at the right place only if the
        letter comes first. So the two change places, and markers end up behind the first letter.
        In a marked word the anchor stays, as `side`: underlines() needs two glyphs.
        """
        p, ws0, letters = self.pre, self.ws0, sorted(self.letters)
        p.add(1, [p.single_table(dict.fromkeys([self.lone, *self.start], ws0))], feature=True)
        p.multiple({g: [] for g in [*self.end, *self.inword.values()]}, feature=True)
        back = {}
        for first in [ws0, *self.markers.keys() & {"mk.unknown"}]:  # that one replaced its anchor
            copy = {g: self.pooled(len(back) + i) for i, g in enumerate(letters)}
            back |= {c: g for g, c in copy.items()}
            table = {first: [((g,), p.single({first: c})) for g, c in copy.items()]}
            moved = p.context([self.letters], [{first}], [])  # behind a leading و, see lexicon.py
            p.add(6, [moved, *p.anchored(table, "start")], self.view({first}), feature=True)
            put = p.single(dict.fromkeys(letters, first))
            p.add(6, [p.context([set(copy.values())], [self.letters], [], [(0, put)])],
                  self.view({first, *copy.values()}), feature=True)  # fmt: skip
        p.add(1, [p.single_table(back)], feature=True)
        self.side = self.glyph("ms.side")
        if "mk.unknown" in self.markers:
            p.multiple({"mk.unknown": ["mk.unknown", self.side]}, feature=True)
        put = p.single({ws0: self.side})
        p.add(6, [p.context([set(self.markers)], [{ws0}], [], [(0, put)])], feature=True)
        p.multiple({ws0: []}, feature=True)

    # -- drawing

    def underlines(self):
        """
        A marker and `side` stand behind the first letter. They turn into two lines: `side` into one that
        goes to the right, under that letter, and the marker into one that goes to the left. That one reads
        the other letters one after the other: a letter of width w replaces the line by one that is w longer.
        """
        font, p = self.font, self.post
        upem, hmtx = font["head"].unitsPerEm, font["hmtx"].metrics
        thick, lap, step = round(upem * 0.065), round(upem * 0.02), upem / 50
        bottom = max(round(upem * -0.33), font["hhea"].descent)
        # Windows cannot measure glyphs of an OTF font that are wider than 6 em
        longest = round((LONGEST_LINE if "glyf" in font else 6) * upem / step)
        gdef = font["GDEF"].table if "GDEF" in font else None
        classes = getattr(gdef, "GlyphClassDef", None)
        classes = classes.classDefs if classes else {}
        skip = self.marks | self.space | self.others | {".notdef"}
        body = [g for g in self.base_order if g not in skip and classes.get(g) != 3]

        def by_width(glyphs):
            out = defaultdict(set)
            for g in glyphs:
                width = max(0, self.widths.get(g, hmtx[g][0]))
                out[min(round(width / step), longest)].add(g)
            return sorted(out.items())

        # Numbered in one row, so that "w longer" is the same step for all of them
        used = [c for c in COLORS if c in self.markers.values() or c == SPACING and self.spot]
        rects = [(-round(w * step) - lap, bottom, lap, bottom + thick) for w in range(longest + 1)]
        line = {c: [self.glyph(f"bar.{c}.{w}", rect) for w, rect in enumerate(rects)] for c in used}
        for c in used:
            for w, rect in enumerate(rects):
                self.layers[line[c][w]] = [(self.glyph(f"ap.w{w}", rect), c)]
        lines = {g for row in line.values() for g in row}

        only = set(self.markers)  # if several rules marked the word, one line is enough
        hide = p.single(dict.fromkeys(only, self.ws0))
        p.add(6, [p.context([only | {self.ws0}], [only], [], [(0, hide)])], self.view({*only, self.ws0}), feature=True)
        subtables, right = [], {c: {} for c in used}
        for w, glyphs in by_width(body):
            rect = (-lap, bottom, round(w * step) + lap, bottom + thick)
            wide = self.glyph(f"ms.side.{w}")
            subtables.append(p.context([glyphs, only], [{self.side}], [], [(0, p.single({self.side: wide}))]))
            for c in used:
                right[c][wide] = self.glyph(f"bar.{c}.{w}.first", rect)
                self.layers[right[c][wide]] = [(self.glyph(f"ap.f{w}", rect), c)]
        p.add(6, subtables, self.see_markers, feature=True)
        subtables = [
            p.context([{m for m, x in self.markers.items() if x == c}], [set(row)], [], [(0, p.single(row))])
            for c, row in right.items()
            if c in self.markers.values()
        ]
        p.add(6, subtables, self.see_markers, feature=True)

        first, rest = [], []
        markers = self.markers | ({self.spot: SPACING} if self.spot else {})
        for w, glyphs in by_width(self.space | self.gs("،؛؟!.:?,;")) if self.spot else ():
            first.append(p.context([], [{self.spot}], [glyphs], [(0, p.single({self.spot: line[SPACING][w]}))]))
        for w, glyphs in by_width(body):
            put = p.single({m: line[c][w] for m, c in markers.items()})
            first.append(p.context([], [set(self.markers)], [glyphs], [(0, put)]))
            if w:
                put = p.single({row[i]: row[i + w] for row in line.values() for i in range(longest + 1 - w)})
                rest.append((glyphs, put))
        see = self.view({*markers, *lines})  # not `side`, which stands between them and the next letter
        p.add(6, first, see, feature=True)
        p.multiple({g: [] for g in markers}, feature=True)
        for n in range(1, MOST_LETTERS):
            before = [set(body)] * n
            subtables = [p.context([], [lines], [*before, glyphs], [(0, put)]) for glyphs, put in rest]
            p.add(6, subtables, see, feature=True)

    # -- writing the tables

    def install_gdef(self):
        font = self.font
        if "GDEF" not in font:
            font["GDEF"] = newTable("GDEF")
            t = font["GDEF"].table = ot.GDEF()
            t.Version = 0x00010000
            t.GlyphClassDef = t.AttachList = t.LigCaretList = t.MarkAttachClassDef = None
        t = font["GDEF"].table
        fresh = getattr(t, "GlyphClassDef", None) is None
        if fresh:
            t.GlyphClassDef = ot.GlyphClassDef()
            t.GlyphClassDef.classDefs = dict.fromkeys(self.base_order, 1)
        classes = t.GlyphClassDef.classDefs
        for g in self.letters | self.space:
            if classes.get(g) not in (1, 2, 3):  # 3: some fonts class the tatweel as a mark
                classes[g] = 1
        marks = self.marks | self.mark_ligatures() if fresh else {*self.haraka.values(), *self.gs("\u0670")}
        classes.update(dict.fromkeys(marks, 3))
        # Unclassified glyphs are never skipped by a lookup, so punctuation, digits
        # and Latin letters stop a rule from reaching across them.
        for g in self.others:
            if classes.get(g) != 3:
                classes.pop(g, None)
        if getattr(t, "MarkAttachClassDef", None) is None:
            t.MarkAttachClassDef = ot.MarkAttachClassDef()
            t.MarkAttachClassDef.classDefs = {}
        attach = t.MarkAttachClassDef.classDefs
        anchors = {*self.start_states, *self.start, *self.end, *self.inword.values()}
        anchors |= self.dictionary_anchors
        for name in self.new:
            classes[name] = 3
            if name in anchors:
                attach[name] = self.attach_base + 1
            elif name.startswith(("mk.", "bar.", "ms.")):
                attach[name] = self.attach_base + 2

    def hide_from_font(self):
        """
        Make the font's own rules look through our glyphs, so that kerning and
        joining stay the same in an underlined word. Rules that already skip some
        marks skip ours too; the others get a filter that keeps only the old marks.
        """
        gdef = self.font["GDEF"].table
        old = [g for g in self.base_order if gdef.GlyphClassDef.classDefs.get(g) == 3]
        if getattr(gdef, "MarkGlyphSetsDef", None) is None:
            gdef.MarkGlyphSetsDef = sets = ot.MarkGlyphSetsDef()
            sets.MarkSetTableFormat, sets.Coverage = 1, []
        sets = gdef.MarkGlyphSetsDef
        gdef.Version = max(gdef.Version, 0x00010002)
        for marks in [*self.mark_sets, old]:
            sets.Coverage.append(self.pre.coverage(marks))
        sets.MarkSetCount = len(sets.Coverage)
        for tag in ("GSUB", "GPOS"):
            table = self.font[tag].table if tag in self.font else None
            for lookup in table.LookupList.Lookup if table and table.LookupList else ():
                if not lookup.LookupFlag & (0xFF00 | USE_MARK_SET | IGNORE_MARKS):
                    lookup.LookupFlag |= USE_MARK_SET
                    lookup.MarkFilteringSet = sets.MarkSetCount - 1

    def install_gsub(self):
        gsub = self.font["GSUB"].table
        lookups = gsub.LookupList
        first, last = len(self.pre.items), len(self.pre.items) + len(lookups.Lookup)
        shift_lookups(gsub, first, set())
        shift_lookups(self.post.items, last, set())
        lookups.Lookup = [*self.pre.items, *lookups.Lookup, *self.post.items]
        lookups.LookupCount = len(lookups.Lookup)
        self.add_arabic_script(gsub)
        self.wire(gsub, "ccmp", self.pre.features)
        self.wire(gsub, "calt", [i + last for i in self.post.features])

    @staticmethod
    def add_arabic_script(gsub):
        records = gsub.ScriptList.ScriptRecord
        if any(r.ScriptTag == "arab" for r in records):
            return
        base = next((r.Script.DefaultLangSys for r in records if r.ScriptTag == "DFLT"), None)
        r = ot.ScriptRecord()
        r.ScriptTag, r.Script = "arab", ot.Script()
        r.Script.DefaultLangSys = Compiler.langsys(base)
        r.Script.LangSysRecord, r.Script.LangSysCount = [], 0
        gsub.ScriptList.ScriptRecord = sorted([*records, r], key=lambda r: r.ScriptTag)
        gsub.ScriptList.ScriptCount = len(gsub.ScriptList.ScriptRecord)

    @staticmethod
    def langsys(source=None):
        ls = ot.DefaultLangSys()
        ls.LookupOrder = None
        ls.ReqFeatureIndex = source.ReqFeatureIndex if source else 0xFFFF
        ls.FeatureIndex = list(source.FeatureIndex) if source else []
        ls.FeatureCount = len(ls.FeatureIndex)
        return ls

    @staticmethod
    def wire(gsub, tag, lookups):
        """Add lookups to a feature in every script and language."""
        records = gsub.FeatureList.FeatureRecord
        done, created = set(), None
        for sr in gsub.ScriptList.ScriptRecord:
            script = sr.Script
            if script.DefaultLangSys is None:
                script.DefaultLangSys = Compiler.langsys()
            for ls in [script.DefaultLangSys, *(r.LangSys for r in script.LangSysRecord)]:
                own = [i for i in ls.FeatureIndex if records[i].FeatureTag == tag]
                for i in set(own) - done:
                    f = records[i].Feature
                    f.LookupListIndex = sorted({*f.LookupListIndex, *lookups})
                    f.LookupCount = len(f.LookupListIndex)
                    done.add(i)
                if own:
                    continue
                if created is None:
                    r = ot.FeatureRecord()
                    r.FeatureTag, r.Feature = tag, ot.Feature()
                    r.Feature.FeatureParams = None
                    r.Feature.LookupListIndex = list(lookups)
                    r.Feature.LookupCount = len(lookups)
                    created = len(records)
                    records.append(r)
                    done.add(created)
                    gsub.FeatureList.FeatureCount = len(records)
                ls.FeatureIndex = [*ls.FeatureIndex, created]
                ls.FeatureCount = len(ls.FeatureIndex)

    def install_glyphs(self):
        font = self.font
        order = [*self.base_order, *self.new]
        if len(order) > MOST_GLYPHS:
            raise FontError("the font has too many glyphs to add the rules")
        cff = font["CFF "].cff.topDictIndex[0] if "glyf" not in font else None
        hmtx = font["hmtx"].metrics
        vmtx = font["vmtx"].metrics if "vmtx" in font else None
        for name, rect in self.new.items():
            pen = T2CharStringPen(0, None) if cff else TTGlyphPen(None)
            if rect:
                x0, y0, x1, y1 = rect
                pen.moveTo((x0, y0))
                for point in ((x0, y1), (x1, y1), (x1, y0)):
                    pen.lineTo(point)
                pen.closePath()
            if cff:
                self.add_charstring(cff, name, pen)
            else:
                font["glyf"].glyphs[name] = pen.glyph()
            hmtx[name] = (0, rect[0] if rect else 0)
            if vmtx is not None:
                vmtx[name] = (0, 0)
        if cff:
            cff.charset = order
        else:
            font["glyf"].glyphOrder = order
        font.setGlyphOrder(order)
        for tag in ("hdmx", "LTSH", "VDMX", "DSIG"):
            if tag in font:
                del font[tag]
        font["post"].formatType = 3.0

    @staticmethod
    def add_charstring(top, name, pen):
        strings = top.CharStrings
        private = top.FDArray[0].Private if hasattr(top, "FDArray") else top.Private
        cs = pen.getCharString(private=private, globalSubrs=top.GlobalSubrs)
        if hasattr(top, "FDSelect"):
            top.FDSelect.append(0)
        strings.charStrings[name] = len(strings.charStringsIndex)
        strings.charStringsIndex.append(cs)

    def install_colors(self):
        font = self.font
        ours = [(*(v / 255 for v in rgb), 1.0) for rgb in COLORS.values()]
        palettes, layers, first = [[]], {}, 0
        if "COLR" in font and "CPAL" in font:
            palettes = [
                [(c.red / 255, c.green / 255, c.blue / 255, c.alpha / 255) for c in p]
                for p in font["CPAL"].palettes
            ]
            first = len(palettes[0])
            layers = {
                g: [(x.name, x.colorID) for x in ls] for g, ls in font["COLR"].ColorLayers.items()
            }
        slot = {c: first + i for i, c in enumerate(COLORS)}
        layers |= {g: [(s, slot[c]) for s, c in ls] for g, ls in self.layers.items()}
        font["COLR"] = buildCOLR(layers, version=0)
        font["CPAL"] = buildCPAL([p + ours for p in palettes])


def reserve_blank_glyph(font):
    """
    Windows draws glyph 1 wherever a color glyph stands, assuming that it is blank.
    When it is not (often it is "A"), insert a blank glyph there. Every table is
    read first, because glyph numbers become names only while reading.
    """
    order = font.getGlyphOrder()
    pen = BoundsPen(font.getGlyphSet())
    font.getGlyphSet()[order[1]].draw(pen)
    if pen.bounds is None:
        return
    font.ensureDecompiled(recurse=True)
    order = [order[0], "ap.blank", *order[1:]]
    if "glyf" in font:
        font["glyf"].glyphs["ap.blank"] = TTGlyphPen(None).glyph()
        font["glyf"].glyphOrder = order
    else:
        top = font["CFF "].cff.topDictIndex[0]
        strings = top.CharStrings
        private = top.FDArray[0].Private if hasattr(top, "FDArray") else top.Private
        blank = T2CharStringPen(0, None).getCharString(private=private, globalSubrs=top.GlobalSubrs)
        for name, i in strings.charStrings.items():
            strings.charStrings[name] = i + (i > 0)
        strings.charStrings["ap.blank"] = 1
        index = strings.charStringsIndex
        index.items = [index[i] for i in range(len(index))]
        index.items.insert(1, blank)
        if hasattr(top, "FDSelect"):
            top.FDSelect.gidArray.insert(1, 0)
        top.charset = order
    font["hmtx"].metrics["ap.blank"] = (0, 0)
    if "vmtx" in font:
        font["vmtx"].metrics["ap.blank"] = (0, 0)
    font.setGlyphOrder(order)


def real_widths(font):
    """
    glyph -> how far it moves the pen inside a word. Many fonts pull letters together there, and
    calligraphic ones by a lot, so this shapes real words and takes the middle value.
    """
    data = io.BytesIO()
    font.save(data)
    order, shaper = font.getGlyphOrder(), hb.Font(hb.Face(hb.Blob(data.getvalue())))
    seen = defaultdict(list)
    for word in sorted(json.loads(MODEL.with_name("vowels.json").read_text(encoding="utf-8")).values()):
        for w in word.split()[:3]:
            buf = hb.Buffer()
            buf.add_str(w)
            buf.guess_segment_properties()
            hb.shape(shaper, buf)
            for info, position in zip(buf.glyph_infos, buf.glyph_positions):
                seen[order[info.codepoint]].append(position.x_advance)
    return {g: sorted(widths)[len(widths) // 2] for g, widths in seen.items()}


def convert(font: TTFont, axes=None, kind="arabic", options=()) -> Compiler:
    """
    Add the checker for one of KINDS to `font` in place. A variable font is frozen first, at its
    default style or at `axes` ({"wght": 700}), because underlines have fixed widths.
    For hadith, `options` can hold a list of books; see books.HADITH_BOOKS. For the Arabic font
    it can hold NO_DICTIONARY.
    """
    if "fvar" in font:
        place = {a.axisTag: a.defaultValue for a in font["fvar"].axes} | (axes or {})
        instancer.instantiateVariableFont(font, place, inplace=True)
    compiler = Compiler(font, kind, options)
    reserve_blank_glyph(font)
    compiler.base_order = list(font.getGlyphOrder())
    compiler.widths = real_widths(font)
    compiler.run()
    return compiler
