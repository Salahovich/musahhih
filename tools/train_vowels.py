"""
Learn which vowels each letter of a word may carry -> data/vowels.json

For every common word, collect all its vowelizations from vowelized books
(hadith, Quran) and from a morphological database (Camel Morph MSA). All of
them may be used in a published font, see README. A vowel that no
vowelization has at that letter is a mistake. The last letter is left out,
because its vowel depends on grammar.

Words with the same limits share one profile, so the font stays small.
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

RAW = ROOT / "corpora/raw"
A, U, I, SH, SK, AN = "\u064e", "\u064f", "\u0650", "\u0651", "\u0652", "\u064b"
VOWELS = AN + "\u064c\u064d" + A + U + I + SK
MARKS = VOWELS + SH
SUN = set("تثدذرزسشصضطظلن")
ANY = "*"

COMMON = 30  # words that Wikipedia has this often are looked up
SEEN = 10  # or that vowelized books have this often
TRUSTED = 20  # a word that the database lacks has to be in the books this often
SMALL = ("prep", "conj", "part", "pron", "adv")  # words such as في, من and هو
SETTLED = 200  # so many of them are in the books that the books have all their vowels
SHARE = 0.002  # a vowelization rarer than this is a typo in the book
MISSING = "يَأْمُلُ تَأْمُلُ نَأْمُلُ آمُلُ كَمًّا أُبَيٌّ أُبَيَّ".split()  # correct, but not in the database
ATTESTED = 50  # a word seen this often in books is no command if they never have it


def letters(word):
    """[(letter, vowel or "", has shadda)]"""
    out = []
    for m in re.finditer(f"([ء-ي])([{MARKS}]*)", word):
        vowel = next((c for c in m[2] if c in VOWELS), "")
        out.append((m[1], vowel, SH in m[2]))
    return out


def explicit(cells):
    """Books leave out obvious vowels: fatha before alif, sukun on a long vowel."""
    out = []
    for j, (c, v, s) in enumerate(cells):
        after = cells[j + 1][0] if j + 1 < len(cells) else ""
        if not v:
            if after and after in "اى":
                v = A
            elif c in "وي" and 0 < j < len(cells) - 1:
                v = SK
            else:
                v = ANY
        out.append((v, s))
    return out


def derived(cells, start, end):
    """
    Regular forms that the database leaves out: the other participle (معتبَر / معتبِر),
    the noun of one action (طَلْقة), the plurals قُدُرات / قُدَرات / قُدْرات and خَطَوات.
    Yields {letter index: vowel}, the changes to make in the known form.
    """
    last = end - 1
    vowel = [v for _, v, _ in cells]
    ending = "".join(c for c, *_ in cells[end:])
    if cells[start][0] == "م" and vowel[start] == U and last - 1 > start:
        yield {last - 1: A}
        yield {last - 1: I}
    elif end - start == 3:
        plural = ending.startswith("ات")
        if vowel[start] in (U, I):
            for v in (vowel[start], SK, A) if plural else (U, SK) if vowel[start] == U else ():
                yield {start + 1: v}
        elif plural and vowel[start] == A:
            yield {start + 1: A}
        if ending[:1] in ("ة", "ت"):
            yield {start: A, start + 1: SK}


def limits(word, seen, forms, sure=()):
    """
    Per letter: (allowed vowels or None, may it carry a shadda,
                 {vowel: vowels allowed on the next letter} where that is stricter)
    """
    readings = Counter()
    for form, start, end, kind in forms:
        cells = letters(form)
        known = explicit(cells)
        readings[tuple(known)] = 1
        if end > start and not kind.startswith("verb"):
            for change in derived(cells, start, end):
                readings[tuple((change.get(j, v), s) for j, (v, s) in enumerate(known))] = 1
    total = sum(seen.values())
    least = max(1, SHARE * total)
    # A book typo must not add a reading, but rare readings that agree on a vowel count together
    pairs = Counter()
    single, doubled = Counter(), Counter()
    readings.update(tuple(explicit(letters(w))) for w in sure)
    for form, n in [*((r, least) for r in readings), *((explicit(letters(w)), n) for w, n in seen.items())]:
        for j, (v, s) in enumerate(form):
            single[j, v] += n
            doubled[j] += n * s
            if j + 1 < len(form):
                pairs[j, v, form[j + 1][0]] += n
    out, last = [], len(word) - 1
    vowels = [{v for v in VOWELS + ANY if single[j, v] >= least} for j in range(len(word))]
    for j, c in enumerate(word):
        if j == last - 1 and word[-1] in "اى":
            vowels[j].add(AN)  # كتابًا is also typed with the tanween on this letter
        if j == last - 1 and word[-1] == "ى":
            vowels[j].add(I)  # Egyptian print writes أبِى for أبِي
        free = c == "ا" or ANY in vowels[j] or j == last  # اِعتبر، اَلبيت: any typed vowel is fine
        allowed = None if free else vowels[j]
        after_article = c in SUN and j and word[j - 1] == "ل"
        nisba = c in "يى" and j and I in vowels[j - 1]  # الحاليّين
        then = {}
        if j < last - 1 and allowed:
            for v in sorted(allowed):
                after = {x for x in VOWELS + ANY if pairs[j, v, x] >= least}
                if j == last - 2 and word[-1] in "اى":
                    after.add(AN)
                if after and ANY not in after and after < vowels[j + 1]:
                    then[v] = after
        out.append((allowed, doubled[j] >= least or after_article or nisba, then))
    return out


def write_profile(limits):
    """fatha/damma on this letter, no shadda, and only kasra after fatha: `َُ!,َِ`"""
    return " ".join(
        ("*" if vowels is None else "".join(sorted(vowels)))
        + ("" if shadda else "!")
        + "".join(f",{v}{''.join(sorted(after))}" for v, after in then.items())
        for vowels, shadda, then in limits
    )


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    word = re.compile(f"[ء-ي][ء-ي{MARKS}]*")
    seen = defaultdict(Counter)
    texts = []
    for path in sorted((RAW / "hadith").glob("ara-*.json")):
        hadiths = json.loads(path.read_text(encoding="utf-8"))["hadiths"]
        texts.append("\n".join(h["text"] for h in hadiths).translate({0x670: None, 0x640: None, 0x671: "ا"}))
    verses = json.loads((ROOT / "data/quran_full.json").read_text(encoding="utf-8"))["verses"]
    texts.append(re.sub("[\u06d6-\u06ed\u0670\u0640]", "", "\n".join(v["text"] for v in verses)))
    quran = set(word.findall(texts[-1]))
    for text in texts:
        for w in word.findall(text):
            if re.search(f"[{MARKS}]", w):
                seen[re.sub(f"[{MARKS}]", "", w)][w] += 1
    with open(ROOT / "corpora/cache/wiki_counts.pkl", "rb") as fh:
        uni = pickle.load(fh)["uni"]
    common = [w for w, n in uni.items() if n >= COMMON and re.fullmatch("[ء-ي]+", w)]
    vocabulary = {*common, *(w for w, c in seen.items() if sum(c.values()) >= SEEN)}

    certain = defaultdict(set)
    for w in quran:
        certain[re.sub(f"[{MARKS}]", "", w)].add(w)

    for w in MISSING:
        certain[re.sub(f"[{MARKS}]", "", w)].add(w)

    db = Morphology()
    profiles = defaultdict(list)
    for w in sorted(w for w in vocabulary if 2 <= len(w) <= 14):
        # على typed as علي looks the same in many books, so the font reads them as one word
        spellings = [w]
        if w[-1] == "ي" and w[:-1] + "ى" not in vocabulary:
            spellings.append(w[:-1] + "ى")
        forms = {k: v for s in spellings for k, v in db.vowelizations(s).items()}
        books = sum((seen.get(s, Counter()) for s in spellings), Counter())
        sightings = sum(books.values())
        if sightings < TRUSTED and all(forms.values()) or "ميرك" in w:
            continue  # unknown, or a foreign name with no fixed vowels
        if sightings >= SETTLED and any(k[3].startswith(SMALL) for k in forms):
            forms = {}  # the database also has rare names and commands: فَي, مُنَّ
        elif sightings >= ATTESTED:
            forms = {k: v for k, v in forms.items() if k[3] != "verbc"}
        sure = set().union(*(certain.get(s, ()) for s in spellings))
        profile = write_profile(limits(w, books, forms, sure))
        profiles[profile].append(w)
    out = {p: " ".join(ws) for p, ws in sorted(profiles.items())}
    path = ROOT / "data/vowels.json"
    path.write_text(json.dumps(out, ensure_ascii=False, indent=0), encoding="utf-8")
    print(f"{sum(map(len, profiles.values())):,} words, {len(out):,} profiles, "
          f"{path.stat().st_size:,} bytes")


if __name__ == "__main__":
    main()
