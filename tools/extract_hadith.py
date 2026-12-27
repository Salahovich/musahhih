"""
Take the words of the Prophet out of the hadith books and write data/hadith/*.json.

The source (hadith-api, public domain) puts his words between quote marks. Kept from each
hadith: everything from its first to its last quote mark, with the short dialogue between
two quotes (قالوا يا رسول الله وما هن قال). The chain of narrators and the comments of the
compiler (قال أبو عيسى هذا حديث حسن) are left out. Hadiths without quote marks mostly tell what
he did. Of those, only speech right after النبي صلى الله عليه وسلم قال is kept, and only from
al-Bukhari: in the other books it is too often a comment.

    python tools/fetch_corpora.py
    python tools/extract_hadith.py
"""

import json
import re
import sys
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
BOOKS = "bukhari muslim abudawud tirmidhi nasai ibnmajah malik".split()
MARKS = "\u064b-\u0652"
LOST = "\ufffd"  # the source has lost letters here; two of these stand for one
DIALOGUE = 30  # more words than this between two quotes are narration, not dialogue

# These phrases have no vowels in the source
VOWELLED = {
    "صلى الله عليه وسلم": "صَلَّى اللَّهُ عَلَيْهِ وَسَلَّمَ",
    "رضي الله عنه": "رَضِيَ اللَّهُ عَنْهُ",
    "رضي الله عنها": "رَضِيَ اللَّهُ عَنْهَا",
    "رضي الله عنهما": "رَضِيَ اللَّهُ عَنْهُمَا",
    "رضي الله عنهم": "رَضِيَ اللَّهُ عَنْهُمْ",
}
SAID = re.compile("(النبي|رسول الله) صلى الله عليه وسلم (أنه )?(قال|يقول|فقال)( |$)")
COMMENT = re.compile(
    "(^| )(قال (أبو (داود|عيسى|عبد الرحمن|عبد الله|بكر|الحسن)|مالك|يحيى|ابن ماجه)|وفي الباب|وهذا حديث|هذا حديث|حديث حسن)( |$)"
)


def bare(text):
    return re.sub(f"[{MARKS}]", "", text)


def tidy(text):
    """لاَ -> لَا, and vowels for the phrases above. Old spellings such as عَلَىَّ stay, see books.py."""
    text = re.sub("[\u200e\u200f\u0640\u0670]", "", text)
    text = re.sub("[«»]", '"', text)
    text = re.sub("(?<![ء-ي])رضى(?![ء-ي])", "رضي", text)
    text = re.sub(f"ل([{MARKS}]*)ا([{MARKS}]+)", r"ل\1\2ا", text)
    for plain, full in VOWELLED.items():
        text = re.sub(f"(?<![ء-ي]){plain}(?![ء-ي{MARKS}])", full, text)
    return text


def speech(text, book):
    """
    The parts of one hadith to keep, each as a list of words. In al-Bukhari باب outside the
    quote marks starts the title of the next chapter.
    """
    words = re.findall(f'"|[ء-ي{LOST}][ء-ي{MARKS}{LOST}]*', text)
    quotes = [i for i, w in enumerate(words) if w == '"']
    plain = bare(" ".join(words))

    def outside(i):
        return sum(q < i for q in quotes) % 2 == 0

    if book == "bukhari":
        ends = (i for i, w in enumerate(words) if w == "باب" and outside(i))
    else:
        ends = (plain[: m.end(1) + m.start(0)].count(" ") + bool(m[1]) for m in COMMENT.finditer(plain))
        ends = (i for i in ends if quotes and i > quotes[0])
    end = next(ends, len(words))

    said = None
    if book == "bukhari" and (match := SAID.search(plain)):
        said = plain[: match.end()].rstrip().count(" ") + 1
    if len(quotes) % 2:  # one quote mark was forgotten
        if book == "bukhari":
            spans = [(quotes[0] if said is None else min(said, quotes[0]), max(end, quotes[-1]))]
        elif len(quotes) > 1:
            spans = [(quotes[0], quotes[-1])]
        else:  # without a comment behind it, nobody knows where the speech ends
            spans = [(quotes[0], end)] if end < len(words) else []
    elif quotes:
        spans = [(quotes[0], quotes[1])]
        for a, b in zip(quotes[2::2], quotes[3::2]):
            gap = words[spans[-1][1] : a]
            if len(gap) <= DIALOGUE and "باب" not in gap and not COMMENT.search(bare(" ".join(gap[1:]))):
                spans[-1] = spans[-1][0], b
            else:
                spans.append((a, b))
    else:
        spans = [(said, end)] if said is not None else []
    parts = ([w for w in words[a:b] if w != '"'] for a, b in spans)
    return [p for p in parts if p]


class Repair:
    """A damaged word is mended when the same three words stand complete in just one other way."""

    def __init__(self, texts):
        self.between = defaultdict(set)
        for words in texts:
            for a, b, c in zip(words, words[1:], words[2:]):
                if LOST not in a + b + c:
                    self.between[bare(a), bare(c)].add(b)
        self.mended = self.cut = 0

    def __call__(self, words):
        """The parts of the text that are whole."""
        parts = [[]]
        for i, w in enumerate(words):
            if LOST in w:
                w = self.mend(words, i)
                self.mended, self.cut = self.mended + bool(w), self.cut + (not w)
                if not w:
                    parts.append([])
                    continue
            parts[-1].append(w)
        return [p for p in parts if p]

    def mend(self, words, i):
        if not 0 < i < len(words) - 1:
            return None
        shape = re.sub(f"{LOST}+", "[ء-ي]?", bare(words[i]))
        forms = {w for w in self.between[bare(words[i - 1]), bare(words[i + 1])] if re.fullmatch(shape, bare(w))}
        return max(forms, key=len) if len(set(map(bare, forms))) == 1 else None


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    kept = {}
    for book in BOOKS:
        source = json.loads((ROOT / f"corpora/raw/hadith/ara-{book}.json").read_text(encoding="utf-8"))
        kept[book] = [(h["hadithnumber"], speech(tidy(h["text"]), book)) for h in source["hadiths"]]
    repair = Repair(part for hadiths in kept.values() for _, parts in hadiths for part in parts)
    folder = ROOT / "data/hadith"
    folder.mkdir(exist_ok=True)
    for book, hadiths in kept.items():
        out, words = [], 0
        for number, parts in hadiths:
            if parts := [whole for part in parts for whole in repair(part)]:
                out.append([number, *(" ".join(p) for p in parts)])
                words += sum(map(len, parts))
        data = {
            "source": f"https://github.com/fawazahmed0/hadith-api, edition ara-{book} (public domain)",
            "note": "Only the words of the Prophet, see tools/extract_hadith.py. Not a full copy of the book.",
            "hadiths": out,
        }
        path = folder / f"{book}.json"
        path.write_text(json.dumps(data, ensure_ascii=False, indent=0), encoding="utf-8")
        print(f"{book:9} {len(out):,} of {len(hadiths):,} hadiths, {words:,} words, {path.stat().st_size // 1024:,} KB")
    print(f"damaged words: {repair.mended} mended, {repair.cut} left out")


if __name__ == "__main__":
    main()
