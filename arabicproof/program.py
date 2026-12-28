"""What the converter programs share: read a font, convert it, name it and save it."""

import argparse
import io
import sys
import time
from pathlib import Path

from fontTools.ttLib import TTFont, TTLibError

from .books import HADITH_BOOKS
from .check import load, room
from .compiler import NO_DICTIONARY, FontError, convert

# Every converted font contains data from these sources, and their licences ask for credit
WIKIPEDIA = "word statistics from Arabic Wikipedia (https://ar.wikipedia.org), CC BY-SA"
TANZIL = "the Tanzil Quran text (https://tanzil.net), CC BY 3.0"
CAMEL = (
    "Camel Morph MSA v1.0 (https://github.com/CAMeL-Lab/camel_morph), (c) 2024 New York "
    "University Abu Dhabi, CC BY 4.0, https://creativecommons.org/licenses/by/4.0/"
)
HADITH = "the hadith books of hadith-api (https://github.com/fawazahmed0/hadith-api), public domain"
SOURCES = {"arabic": (CAMEL, TANZIL, HADITH, WIKIPEDIA), "quran": (TANZIL,), "hadith": (HADITH,)}


# Ordinary sentences to see if Word has room for the font, see check.room
SENTENCES = [
    "ذهبت إلى المدرسة في الصباح وكتبت الدرس ثم عدت إلى البيت مع أخي",
    "الحمد لله رب العالمين الرحمن الرحيم مالك يوم الدين إياك نعبد وإياك نستعين",
    "لا يؤمن أحدكم حتى يحب لأخيه ما يحب لنفسه",
]


def fits_word(font):
    """Fonts that build letters from separate dots may need more room than Microsoft Word gives."""
    data = io.BytesIO()
    font.save(data)
    shaper = load(data.getvalue())
    return all(used <= given for used, given in (room(shaper, t) for t in SENTENCES))


def credits(kind):
    return (
        f"Contains data derived from {'; from '.join(SOURCES[kind])}. "
        "The data was changed. Its authors do not endorse this font."
    )


def rename(font, name, kind):
    """Give the converted font its own name so it installs beside the original."""
    names = font["name"]
    family = names.getBestFamilyName() or "Font"
    new = name or f"{family} {kind.title()} Proof"
    ps_old, ps_new = family.replace(" ", ""), new.replace(" ", "")
    for r in names.names:
        text = r.toUnicode(errors="replace")
        if r.nameID in (1, 3, 4, 16, 18, 21):
            r.string = text.replace(family, new) if family in text else f"{text} {new}"
        elif r.nameID in (6, 20, 25):
            r.string = text.replace(ps_old, ps_new) if ps_old in text else f"{text}-{ps_new}"
    old = names.getDebugName(10)
    names.setName(f"{old} {credits(kind)}" if old else credits(kind), 10, 3, 1, 0x409)
    return new


def main(kind, about):
    """Run the program that makes fonts of this kind. `about` is its help text."""
    sys.stdout.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser(description=about, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("font", type=Path, help="any Arabic font: ttf, otf, ttc, woff or woff2")
    ap.add_argument("-o", "--output", type=Path, help="default: a .ttf and a .woff2 in dist")
    ap.add_argument("--name", help=f'name of the new font (default: "<old name> {kind.title()} Proof")')
    ap.add_argument("--index", type=int, default=0, help="which font of a .ttc collection")
    ap.add_argument("--weight", type=int, help="weight to take from a variable font, e.g. 700")
    if kind == "hadith":
        ap.add_argument(
            "--books", nargs="+", choices=HADITH_BOOKS, metavar="BOOK",
            help=f"only these books (default: all): {', '.join(HADITH_BOOKS)}",
        )  # fmt: skip
    if kind == "arabic":
        ap.add_argument(
            "--no-dictionary", action="store_true",
            help="no gray lines under unknown words; the font is half as big",
        )  # fmt: skip
    args = ap.parse_args()
    started = time.perf_counter()
    try:
        font = TTFont(args.font, fontNumber=args.index)
        axes = {}
        if "fvar" in font:
            tags = {a.axisTag for a in font["fvar"].axes}
            axes = {"wght": args.weight} if args.weight and "wght" in tags else {}
            print(f"Variable font: frozen at {f'weight {args.weight}' if axes else 'its default style'}.")
        if font["OS/2"].fsType & 0x0002:
            print("Warning: this font is marked as restricted. Check its licence before sharing.")
        options = ()
        if kind == "hadith":
            options = (args.books,)
        elif kind == "arabic" and args.no_dictionary:
            options = (NO_DICTIONARY,)
        compiler = convert(font, axes, kind, options)
    except (FontError, TTLibError, OSError) as e:
        print(f"Cannot convert {args.font.name}: {e}")
        return 1
    family = rename(font, args.name, kind)
    fits = fits_word(font)

    if args.output:
        outputs = [args.output]
    else:
        stem = args.name.replace(" ", "") if args.name else f"{args.font.stem}-{kind.title()}Proof"
        outputs = [Path("dist") / (stem + ext) for ext in (".otf" if "CFF " in font else ".ttf", ".woff2")]
    for path in outputs:
        path.parent.mkdir(parents=True, exist_ok=True)
        flavor = path.suffix.lower().lstrip(".")
        font.flavor = flavor if flavor in ("woff", "woff2") else None
        font.save(path)
        print(f"{path}  {path.stat().st_size / 1024:,.0f} KB")
    if not compiler.can_vowel:
        print("Note: this font lacks some tashkeel signs, so tashkeel rules were left out.")
    if kind == "arabic" and not options and not compiler.has_lexicon:
        print("Note: this font has too many glyphs of its own, so unknown words get no gray line.")
    if not fits:
        print("Warning: Microsoft Word may hide whole paragraphs in this font. PowerPoint, Excel and browsers do not.")
    print(f'"{family}": +{len(compiler.new):,} glyphs, {time.perf_counter() - started:.1f}s')
    return 0
