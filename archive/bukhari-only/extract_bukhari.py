"""
Take the words of the Prophet out of Sahih al-Bukhari and write data/bukhari.json.

The source (hadith-api, public domain) puts his words between quote marks. Kept from each
hadith: everything from its first to its last quote mark, with the short dialogue between
two quotes (قالوا يا رسول الله وما هن قال). The chain of narrators is left out. Hadiths without quote
marks mostly tell what he did; of those, only speech right after النبي صلى الله عليه وسلم قال is kept.

    python tools/fetch_corpora.py
    python tools/extract_bukhari.py
"""

import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
MARKS = "\u064b-\u0652"
DIALOGUE = 30  # more words than this between two quotes are narration, not dialogue

# The source has lost a letter here (it shows as two \ufffd). It is a و: the same sentence stands
# complete in hadiths 6326, 7387 and 7388.
LOST_WAW = {834}

# These phrases have no vowels in the source
VOWELLED = {
    "صلى الله عليه وسلم": "صَلَّى اللَّهُ عَلَيْهِ وَسَلَّمَ",
    "رضي الله عنه": "رَضِيَ اللَّهُ عَنْهُ",
    "رضي الله عنها": "رَضِيَ اللَّهُ عَنْهَا",
    "رضي الله عنهما": "رَضِيَ اللَّهُ عَنْهُمَا",
    "رضي الله عنهم": "رَضِيَ اللَّهُ عَنْهُمْ",
}
SAID = re.compile("(النبي|رسول الله) صلى الله عليه وسلم (أنه )?(قال|يقول|فقال)( |$)")


def bare(text):
    return re.sub(f"[{MARKS}]", "", text)


def tidy(text):
    """لاَ -> لَا, and vowels for the phrases above. Old spellings such as عَلَىَّ stay, see books.py."""
    text = re.sub("(?<![ء-ي])رضى(?![ء-ي])", "رضي", text)
    text = re.sub(f"ل([{MARKS}]*)ا([{MARKS}]+)", r"ل\1\2ا", text)
    for plain, full in VOWELLED.items():
        text = re.sub(f"(?<![ء-ي]){plain}(?![ء-ي{MARKS}])", full, text)
    return text


def speech(text):
    """
    The parts of one hadith to keep, each as a list of words. Outside the quote marks باب
    starts the title of the next chapter.
    """
    words = re.findall(f'"|[ء-ي][ء-ي{MARKS}]*', text)
    quotes = [i for i, w in enumerate(words) if w == '"']
    title = next(
        (i for i, w in enumerate(words) if w == "باب" and sum(q < i for q in quotes) % 2 == 0), len(words)
    )
    said = None
    plain = bare(" ".join(words))
    if match := SAID.search(plain):
        said = plain[: match.end()].rstrip().count(" ") + 1
    if len(quotes) % 2:  # one quote mark was forgotten
        start = quotes[0] if said is None else min(said, quotes[0])
        spans = [(start, max(title, quotes[-1]))]
    elif quotes:
        spans = [(quotes[0], quotes[1])]
        for a, b in zip(quotes[2::2], quotes[3::2]):
            if a - spans[-1][1] <= DIALOGUE and "باب" not in words[spans[-1][1] : a]:
                spans[-1] = spans[-1][0], b
            else:
                spans.append((a, b))
    else:
        spans = [(said, title)] if said is not None else []
    parts = ([w for w in words[a:b] if w != '"'] for a, b in spans)
    return [p for p in parts if p]


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    source = ROOT / "corpora/raw/hadith/ara-bukhari.json"
    out, words = [], 0
    for h in json.loads(source.read_text(encoding="utf-8"))["hadiths"]:
        text = re.sub("[\u200e\u200f\u0640\u0670]", "", h["text"])
        if h["hadithnumber"] in LOST_WAW:
            assert text.count("\ufffd\ufffd") == 1
            text = text.replace("\ufffd\ufffd", "و")
        if parts := speech(tidy(text)):
            out.append([h["hadithnumber"], *(" ".join(p) for p in parts)])
            words += sum(map(len, parts))
    data = {
        "source": "https://github.com/fawazahmed0/hadith-api, edition ara-bukhari (public domain)",
        "note": "Only the words of the Prophet, see tools/extract_bukhari.py. Not a full copy of the book.",
        "hadiths": out,
    }
    path = ROOT / "data/bukhari.json"
    lines = json.dumps(data, ensure_ascii=False, indent=0)
    path.write_text(lines, encoding="utf-8")
    print(f"{path.name}: {len(out):,} hadiths, {words:,} words, {path.stat().st_size // 1024:,} KB")


if __name__ == "__main__":
    main()
