"""
Fonts for quotations: all text typed in them must be one book, word by word.

Every word of the book gets its own glyph (see dictionary.py). Then a typed word must
exist in the book, follow its neighbours somewhere in it, and carry no vowel that
contradicts it. The first word that does not is underlined.

Signs such as brackets, commas and numbers end a passage; the next one may come from
anywhere in the book. Words before a colon (قال تعالى:) and between [ ] (a reference) are
left alone.
"""

import json
import re
from collections import Counter, defaultdict

from .dictionary import A, AN, DAGGER, DATA, I, IN, SH, SK, U, UN, VOWELS, WASLA, bare, cells
from .rules import BOOK

UTHMANI = "".join(map(chr, [*range(0x0653, 0x0656), *range(0x06DF, 0x06E9), *range(0x06EA, 0x06EE), *range(0x08F0, 0x08F3)]))


MOST_WORDS = 32_500  # the text engine of Windows cannot use a set of more than 32,767 glyphs


class Book:
    """
    runs    texts whose words follow each other, as lists of vowelized words
    before  phrases that may stand before any part of the book, as tuples of bare words
    after   the same for phrases after it
    spell   word -> other spellings that are just as good
    glyph   word -> the word whose glyph it uses, nearly always itself
    sparse  a letter without a vowel in the book means that the vowel is not known, and any word
            may end in a sukun, as a speaker would stop on it. (In the Quran neither is so.)
    """

    def __init__(self, runs, before, after, spell, sparse=False):
        self.sparse, stop = sparse, {SK} if sparse else set()
        seen = defaultdict(set)
        for run in runs:
            for w in run:
                seen[bare(w)].add(w)
        self.before, self.after = before, after
        self.spelled = {
            w: spell(w) | {bare(re.sub(f"ا(?=[ء-ي][{VOWELS}]*{SH})", "آ", f)) for f in forms}
            for w, forms in seen.items()
        }
        self.dagger = {w for w, forms in seen.items() if any(DAGGER in f for f in forms)}
        self.limits = {w: self.limit(w, {tuple(cells(f)) for f in forms}) for w, forms in seen.items()}
        self.last = {w: {cells(f)[-1][1] for f in forms} | stop for w, forms in seen.items()}
        self.glyph = self.share_glyphs(Counter(bare(w) for run in runs for w in run))
        self.next = defaultdict(lambda: defaultdict(set))  # word -> next word -> its last vowels
        self.third = defaultdict(set)  # (word, next word) -> the words after them
        for run in runs:
            plain = [self.glyph[bare(w)] for w in run]
            for a, b, form in zip(plain, plain[1:], run[1:]):
                self.next[a][b] |= {cells(form)[-1][1]} | stop
            for a, b, c in zip(plain, plain[1:], plain[2:]):
                self.third[a, b].add(c)
        # A quotation may leave out the و or ف it begins with. Inside a passage that is still
        # noticed, because the word before does not fit.
        for a in [a for a in self.next if a[0] in "وف" and a[1:] in seen]:
            short = self.glyph[a[1:]]
            for b, last in list(self.next[a].items()):
                self.next[short][b] |= last
                self.third[short, b] |= self.third[a, b]

    def share_glyphs(self, count):
        """
        In a book with too many different words, some words that occur only once share a glyph, two
        by two. One would then be accepted in the place of the other, so they are words of one
        length that nobody mixes up. Only vowels that are wrong in both are still noticed.
        """
        glyph, groups = {w: w for w in count}, defaultdict(list)
        for w in sorted(count, key=lambda w: (repr(sorted(map(repr, self.limits[w][0]))), w)):
            # Each hadith is there twice, see modern()
            if count[w] <= 2 and w[0] not in "وف" and all(len(o) == len(w) for o in self.spelled[w]):
                groups[len(w), w in self.dagger].append(w)
        spare = len(glyph) - MOST_WORDS
        for words in groups.values():
            single = []
            for w in words:
                if spare <= 0:
                    return glyph
                other = next((x for x in single if sum(a == b for a, b in zip(w, x)) <= 1), None)
                if other is None:
                    single.append(w)
                    continue
                single.remove(other)
                glyph[w] = other
                (limits, plain), (limits2, plain2) = self.limits[w], self.limits[other]
                both = {(j, x & y) for j, x in limits for i, y in limits2 if i == j and x & y}
                self.limits[w] = self.limits[other] = frozenset(both), plain & plain2
                self.last[w] = self.last[other] = self.last[other] | self.last[w]
                spare -= 1
        assert spare <= 0, "too many different words"
        return glyph

    def limit(self, word, forms):
        limits, plain = set(), set()
        for j, c in enumerate(word):
            allowed = {f[j][1] for f in forms}
            if "" in allowed:
                allowed |= set(VOWELS) if c in "اآى" or self.sparse else {SK}
            if self.sparse and j == len(word) - 1:
                allowed.add(SK)
            if j == len(word) - 2 and word[-1] in "اى":
                allowed.add(AN)
            forbidden = frozenset(VOWELS) - allowed
            if forbidden:
                limits.add((j, forbidden))
            doubled = any(f[j][2] or c == "ا" and j and f[j - 1][2] for f in forms)
            merged = j and (word[j - 1] == c or word[j - 1] + c in ("دت", "قك", "طت"))
            if self.sparse and any(not f[j][1] for f in forms):
                continue
            if merged:  # عَاهَدتُّمْ and يُدْرِككُّمُ in editions that write the merging
                continue
            if j and not doubled:  # a first letter may be doubled by the word before (مِن رَّبِّهِمْ)
                plain.add(j)
        return frozenset(limits), frozenset(plain)


# ----------------------------------------------------------------------------- Quran


def quran():
    verses = json.loads((DATA / "quran_full.json").read_text(encoding="utf-8"))["verses"]
    basmala = verses[0]["text"]
    between = [  # a surah may be typed with its basmala or without it
        f"{basmala} {v['text']}" if v["ayah"] == 1 and v["surah"] not in (1, 9) else v["text"]
        for v in verses
    ]
    runs = [" ".join(v["text"] for v in verses), " ".join(between)]
    runs = [re.sub("[\u06d6-\u06ed\u0640]", "", run).split() for run in runs]
    vocabulary = {bare(w) for w in runs[0]}

    def respell(word):  # رحمة for رحمت; and أنى for أني where the font cannot see it is a typo
        w = bare(word)
        if w.endswith("ت") and w[:-1] + "ة" in vocabulary:
            return re.sub("ت(?=[^ء-ي]*$)", "ة", word)
        if w.endswith("ي") and w[:-1] + "ى" in vocabulary:
            return re.sub("ي(?=[^ء-ي]*$)", "ى", word)
        return word

    runs.append([respell(w) for w in runs[0]])

    # What a writer adds to an ayah
    said = ["قَالَ", "وَقَالَ", "فَقَالَ", "يَقُولُ", "وَيَقُولُ", "كَقَوْلِهِ", *(p + f"قَوْل{v}ه{v}" for p in ("", "وَ") for v in (U, I))]
    said += [p + "قَوْلَهُ" for p in ("", "وَ")]
    before = [f"{s} تَعَالَى" for s in said]
    before += [f"{s} {name} تَعَالَى" for s in said[:5] for name in ("اللَّهُ", "رَبُّنَا")]
    before += [f"{s} {name} وَجَلَّ" for s in said[:5] for name in ("عَزَّ", "اللَّهُ عَزَّ")]
    before += ["أَعُوذُ بِاللَّهِ مِنَ الشَّيْطَانِ الرَّجِيمِ", basmala]
    plain = str.maketrans({WASLA: "ا", "\u06e1": SK, "\u0653": None, "\u0640": None})
    names = {v["surah_name"].translate(plain) for v in verses}
    after = ["صَدَقَ اللَّهُ الْعَظِيمُ"]
    surahs = [re.sub("^(سُورَة)ُ", rf"\1{v}", n) for n in names for v in (A, U, I)]
    runs += [x.split() for x in before + after + surahs]
    before, after = ({tuple(map(bare, x.split())) for x in phrases} for phrases in (before, after))
    return Book(runs, before, after, mushaf_spellings)


def mushaf_spellings(word):
    """
    Other correct ways to write the word: فى for في and مآ for ما, as printed copies
    do, and رؤوف، مسؤول، مئة، يستحي، السموات for رءوف، مسئول، مائة، يستحيي، السماوات.
    """
    modern = re.sub("[ءئ]و", "ؤو", word).replace("مائة", "مئة")
    modern = re.sub("يي$", "ي", modern)
    out = set()
    for w in {word, modern, modern.replace("ؤو", "ؤ")}:
        for form in (w, w.replace("سماوات", "سموات")):
            out |= _printed(form)
    return out


def _printed(word):
    madda = re.sub("ا(?=[ءأؤئ]|$)", "آ", word)
    forms = {madda, re.sub("ا(?=[ءأؤئ])", "آ", word), re.sub("ا$", "آ", word)}
    return {re.sub("ي$", "ى", f) for f in forms} | forms


# ----------------------------------------------------------------------------- hadith

HADITH_BOOKS = {  # name of the file -> the author as a writer names him after رواه
    "bukhari": "الْبُخَارِيُّ",
    "muslim": "مُسْلِمٌ",
    "abudawud": "أَبُو دَاوُدَ",
    "tirmidhi": "التِّرْمِذِيُّ",
    "nasai": "النَّسَائِيُّ",
    "ibnmajah": "ابْنُ مَاجَهْ",
    "malik": "مَالِكٌ",
}


def hadith(names=None):
    """The words of the Prophet in these books (default: all), see tools/extract_hadith.py."""
    names = names or list(HADITH_BOOKS)
    runs = []
    for name in names:
        data = json.loads((DATA / f"hadith/{name}.json").read_text(encoding="utf-8"))
        runs += [part.split() for _, *parts in data["hadiths"] for part in parts]

    def modern(word):  # عَلَيَّ for عَلَىَّ and شَيْءٍ for شَىْءٍ
        word = re.sub(f"ى(?=[{VOWELS}{SH}]*[ء-ي]|[{U}{I}{UN}{IN}{SK}{SH}{A}])", "ي", word)
        return re.sub(f"(?<={I})ى", "ي", word)

    runs += [[modern(w) for w in run] for run in runs]
    blessing = ["", " صَلَّى اللَّهُ عَلَيْهِ وَسَلَّمَ", " عَلَيْهِ الصَّلَاةُ وَالسَّلَامُ"]
    said = [p + v for p in ("", "وَ", "فَ") for v in ("قَالَ", "يَقُولُ")] + ["عَنِ", "سَمِعْتُ", "أَنَّ"]
    before = [f"{s} {name}{b}" for s in said for name in ("رَسُولُ اللَّهِ", "النَّبِيُّ") for b in blessing]
    before += [f"{b[1:]} {s}" for b in blessing[1:] for s in ("قَالَ", "يَقُولُ", "أَنَّهُ قَالَ")]
    told = [f"{verb} {HADITH_BOOKS[x]}" for verb in ("رَوَاهُ", "أَخْرَجَهُ") for x in names]
    after = told + [f"{x} وَ{HADITH_BOOKS[y]}" for x in told for y in HADITH_BOOKS if y not in x]
    after += ["مُتَّفَقٌ عَلَيْهِ", "صَحِيحُ الْبُخَارِيِّ", "صَحِيحُ مُسْلِمٍ"]
    # Their last vowels depend on the sentence, so they are left out
    runs += [[*w[:-1], bare(w[-1])] for w in (x.split() for x in before + after)]
    before, after = ({tuple(map(bare, x.split())) for x in phrases} for phrases in (before, after))
    return Book(runs, before, after, mushaf_spellings, sparse=True)


BOOKS = {"quran": quran, "hadith": hadith}


# ----------------------------------------------------------------------------- rules


class BookRules:
    """Part of Compiler. Runs right after the anchors are in place."""

    def read_book(self):
        from .compiler import IGNORE_BASES, IGNORE_LIGS

        p, ws0, we0 = self.pre, self.ws0, self.we0
        bases, letters = IGNORE_BASES | IGNORE_LIGS, self.letters
        self.ayah_done = self.anchor("ws.done")
        book = BOOKS[self.kind](*self.options)
        free, skip = self.skip_words()

        known = self.anchor("ws.known")
        p.add(1, [p.single_table({ws0: known})], feature=True)

        # Number the words
        own = {w for w, other in book.glyph.items() if w == other}
        by_limits = sorted(own, key=lambda w: (repr(sorted(map(repr, book.limits[w][0]))), w))
        number = {w: self.anchor(f"word.{i}") for i, w in enumerate(by_limits)}
        number = {w: number[other] for w, other in book.glyph.items()}
        target = {other: g for w, g in number.items() for other in book.spelled[w] - set(number)} | number
        waw = self.anchor("ws.waw")
        states = self.look_up(known, {"و": waw} | target)
        in_book, unknown = set(number.values()), self.anchor("ws.unknown")
        words = {*in_book, unknown, free, skip, self.lone}
        p.add(1, [p.single_table(dict.fromkeys(states, unknown))], feature=True)
        view = self.view({*words, waw, we0}, bases)
        put = [(0, p.single({waw: unknown}))], [(0, p.single({waw: free}))]
        # "و لم" has a space too many, but in "﴾ و﴿" the و is a word of the writer
        p.add(6, [p.context([], [{waw}], [{we0}, words], put[0]), p.context([], [{waw}], [], put[1])], view, feature=True)

        # Uthmani spelling: ءامنوا is آمنوا, and كِتَٰب is كِتَاب
        put = [(0, p.single(dict.fromkeys({*in_book, unknown}, free)))]
        hamza = [self.gs("ء"), self.gs("ا")]
        subtables = [p.context([], [{unknown}], [*[letters] * n, *hamza], put) for n in range(4)]
        p.add(6, subtables, self.view({*words, we0}), feature=True)
        if dagger := self.gs(DAGGER):
            odd = {unknown, *(g for w, g in number.items() if w not in book.dagger)}
            subtables = [p.context([], [odd], x, put) for x in ([dagger], [{we0}, dagger])]
            p.add(6, subtables, self.view({*words, we0, *dagger}, bases), feature=True)

        # The end anchor of each word of the book becomes a flag that says whether the next words
        # may follow it. "more" means that a word of the book comes next.
        self.flag = {n: self.anchor(f"we.{n}") for n in ("ok", "more", "broken", "later")}
        put = [(0, p.single({we0: self.flag["ok"]}))]
        p.add(6, [p.context([in_book], [{we0}], [], put)], self.only_anchors, feature=True)
        self.compare(book, number, words, bases)

        # Vowels and shaddas that no reading of the word has. A spelling with fewer letters
        # (السموات) shifts the letters after it, so those are left out.
        def countable(w):
            shared_part = [
                next((i for i, (x, y) in enumerate(zip(w, o)) if x != y), min(len(w), len(o)))
                for o in book.spelled[w]
                if len(o) != len(w)
            ]
            upto = min(shared_part, default=len(w))
            limits, no_shadda = book.limits[w]
            return {x for x in limits if x[0] + len(x) - 2 < upto}, {j for j in no_shadda if j < upto}

        self.check_vowels(f"{self.kind}-vowel", {g: countable(w) for w, g in number.items()})
        self.check_words(book, number, in_book, unknown, {free, skip})

    def skip_words(self):
        """Give words that are not a quotation in normal spelling an anchor of their own."""
        from .compiler import IGNORE_BASES, IGNORE_LIGS

        p, ws0, we0, only = self.pre, self.ws0, self.we0, self.only_anchors
        free, skip = self.anchor("ws.free"), self.anchor("ws.skip")

        # قال تعالى: and [البقرة: 255]. The shaper mirrors brackets in Arabic text, so a
        # typed [ arrives as the glyph of ].
        opening, ends = self.gs("]"), [self.gs(":"), self.gs("[")]
        subtables = [p.backwards([], ws0, [{we0}, x], skip) for x in (*ends, {skip}) if x]
        p.add(8, subtables, only, feature=True)
        put = [(0, p.single({ws0: skip}))]
        if opening:
            p.add(6, [p.context(x, [{ws0}], [], put) for x in ([opening], [{skip}, {we0}])], only, feature=True)

        # Uthmani script is spelled differently: skip that word and its neighbours.
        # (Some fonts draw ۡ with the glyph of the normal sukun; then it proves nothing.)
        put = [(0, p.single({ws0: free}))]
        signs = self.gs(UTHMANI) - self.gs(VOWELS + SH + DAGGER)
        if signs:
            view = self.view({ws0, we0, *signs}, IGNORE_BASES | IGNORE_LIGS)
            p.add(6, [p.context([], [{ws0}], x, put) for x in ([signs], [{we0}, signs])], view, feature=True)
        if wasla := self.gs(WASLA) - self.gs("ا"):
            subtables = [p.context([], [{ws0}], [*[self.letters] * n, wasla], put) for n in range(3)]
            p.add(6, subtables, self.see_anchors, feature=True)
        word = [{we0}, {ws0}]
        p.add(6, [p.context([], [{ws0}], [*word * n, {we0}, {free}], put) for n in range(4)], only, feature=True)
        subtables = [p.context([{free}, {we0}, *[self.others] * n], [{ws0}], [], put) for n in range(4)]
        p.add(6, subtables, only, feature=True)

        # In "ـ رضي الله عنه ـ" the ـ is a dash
        if dash := self.gs("ـ"):
            subtables = [p.context([], [{ws0}], [*[dash] * n, {we0}], put) for n in (1, 2, 3)]
            p.add(6, subtables, self.see_anchors, feature=True)
        return free, skip

    def compare(self, book, number, words, bases):
        """
        Any three words in a row must stand together somewhere in the book. When
        word 2 is always followed by the same words, checking words 1 and 2 is enough.
        The answer goes into the flag at the end of word 1.
        """
        p, flag, ayat = self.pre, self.flag, set(number.values())
        ok, more = flag["ok"], flag["more"]
        view = self.view({*words, *flag.values()}, bases)
        put = [(0, p.single({ok: more}))]
        p.add(6, [p.context([], [{ok}], [ayat], put)], view, feature=True)

        later, broken = (p.single({more: flag[n]}) for n in ("later", "broken"))
        table = defaultdict(list)
        for a, following in book.next.items():
            rows = table[number[a]]
            for b in sorted(following):
                third = book.third[a, b]
                if third == set(book.next.get(b, ())):
                    rows.append(([number[b]], None))
                    continue
                rows.extend(([number[b], more, number[c]], None) for c in sorted(third))
                rows += [([number[b], ok], None), ([number[b]], later)]
        subtables, part = [], 1200  # rows of one word that surely fit in one subtable
        for i in range(0, max(map(len, table.values())), part):
            rows = {g: rows[i : i + part] for g, rows in table.items() if rows[i:]}
            subtables += p.anchored(rows, "start", second=more)
        subtables.append(p.context([], [ayat, {more}], [], [(1, broken)]))
        p.add(6, subtables, view, feature=True)
        p.add(1, [p.single_table({more: ok})], feature=True)

        # Any part of the book may follow قال تعالى, and stand before صدق الله العظيم
        any_flag = set(flag.values())
        clear = p.single({flag[n]: flag["ok"] for n in ("broken", "later")})
        subtables = []
        for phrase in sorted(book.before, key=len, reverse=True):
            *lead, last, after = [x for w in phrase for x in ({number[w]}, any_flag)]
            subtables.append(p.context(lead[:-1], [lead[-1], last, after], [], [(0, clear), (2, clear)]))
        for phrase in sorted(book.after):
            ahead = [x for w in phrase for x in ({number[w]}, any_flag)][:-1]
            subtables.append(p.context([], [any_flag, words, any_flag], ahead, [(0, clear), (2, clear)]))
            subtables.append(p.context([], [any_flag], ahead, [(0, clear)]))
        p.add(6, subtables, view, feature=True)

    def check_words(self, book, number, ayat, unknown, free):
        p, we0, only = self.pre, self.we0, self.only_anchors
        flag = self.flag

        # The end anchor of a word also takes a note for the next word: which last vowels that one
        # may have here. Later it takes the last vowel typed on its own word too.
        holding = {n: {flag[n]} for n in flag}  # flag -> the anchors that hold it, with any note
        notes, table = {}, defaultdict(list)
        for a, following in book.next.items():
            for b, last in sorted(following.items()):
                if "" not in last and last < book.last[b]:
                    last = frozenset(last)
                    if last not in notes:
                        note = self.anchor(f"we.note{len(notes)}")
                        both = {g: self.anchor(f"{note}.{n}") for n, g in flag.items()}
                        for n, g in flag.items():
                            holding[n].add(both[g])
                        add = [(1, p.single(both))]
                        notes[last] = note, p.add(6, [p.context([], [ayat, set(both)], [], add)], only)
                    table[number[a]].append(([number[b]], notes[last][1]))
        subtables = p.anchored(table, "start")
        p.add(6, subtables, self.view({*ayat, unknown, *free, self.lone}, 0x0006), feature=True)

        # Now the word itself may show what its flag says
        broken, broken_later, wrong = (self.anchor(f"aya.{n}") for n in ("broken", "broken2", "wrong"))
        good = ayat
        every = good | {broken, broken_later}
        subtables = [
            p.context([], [ayat], [holding[n]], [(0, p.single(dict.fromkeys(ayat, g)))])
            for n, g in (("broken", broken), ("later", broken_later))
        ]
        p.add(6, subtables, only, feature=True)
        plain = {g: we0 if g in flag.values() else g.rsplit(".", 1)[0] for gs in holding.values() for g in gs}
        p.add(1, [p.single_table(plain)], feature=True)

        # The last vowel typed on each word, against the note left for it
        we_ayah = self.anchor("we.ayah")
        p.add(6, [p.context([every], [{we0}], [], [(0, p.single({we0: we_ayah}))])], only, feature=True)
        blank = [we_ayah, *(note for note, _ in notes.values())]
        typed = {c: {g: self.anchor(f"{g}.{i}") for g in blank} for i, c in enumerate(VOWELS)}
        subtables = [
            p.context([], [set(blank)], [*lead, {self.g(c)}], [(0, p.single(states))])
            for c, states in typed.items()
            for lead in ([], [{self.g(SH)}])
        ]
        p.add(6, subtables, feature=True)
        bad = {g: self.anchor(f"{g}.bad") for g in blank}
        put = p.single({states[g]: bad[g] for states in typed.values() for g in blank})
        subtables = [
            p.context(
                [{note, bad[note], *(states[note] for states in typed.values())}, every],
                [{g for c in VOWELS if c not in last for g in typed[c].values()}],
                [],
                [(0, put)],
            )
            for last, (note, _) in notes.items()
        ]
        p.add(6, subtables, only, feature=True)

        # Mark the wrong word. The words after it look wrong too, so only the first counts.
        # A wrong first word shows when words 2 and 3 agree.
        end = {*blank, *bad.values(), *(g for states in typed.values() for g in states.values())}
        put = [(0, p.single(dict.fromkeys(every, wrong)))]
        subtables = [
            p.context([{broken}, end], [every], [], put),
            p.context([{broken_later}, end, every, end], [every], [], put),
            p.context([{*every, wrong, unknown, *free}, {*end, we0}], [{broken}], []),
            p.context([], [{broken}], [end, good, end, every], put),
        ]
        p.add(6, subtables, only, feature=True)

        # While someone types, and at a new line, a browser gives the font only the text after
        # the last place that no rule looked across. This rule changes nothing but looks across
        # every space, so a whole line is always given. It has to reach the first letter:
        # the anchors are gone at the end, and what the browser reads with them.
        everything = {*every, wrong, unknown, *free}
        subtables = [p.context([{*end, we0}, *[self.space] * n], [everything], [self.letters]) for n in (1, 2, 3)]
        p.add(6, subtables, self.see_anchors, feature=True)

        p.features.append(self.marker(self.kind, BOOK, {wrong, unknown}))
        done = dict.fromkeys({*every, wrong, unknown}, self.ayah_done) | dict.fromkeys(free, self.ws0)
        p.add(1, [p.single_table(done)], feature=True)
        self.bad_end = self.anchor("we.badword")
        plain = dict.fromkeys(end, we0) | dict.fromkeys(bad.values(), self.bad_end)
        p.add(1, [p.single_table(plain)], feature=True)
