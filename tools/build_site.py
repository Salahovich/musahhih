"""
Make the fonts of the website: site/fonts.

    python tools/fetch_corpora.py --fonts     the open source fonts to convert
    python tools/build_site.py

The converted fonts get names of their own, because some open fonts reserve theirs.
"""

import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from fontTools import subset
from fontTools.ttLib import TTFont
from fontTools.varLib import instancer

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "site/fonts"
PLEX, AMIRI = "fonts/IBMPlexSansArabic-Regular.ttf", "fonts/Amiri-Regular.ttf"
MORE = "corpora/fonts/"
TILE = "لغتنا"  # the word on the button of each font
LAYOUT = "ccmp init medi fina rlig liga curs kern mark mkmk".split()
# file on the site: (program, source font, name)
FONTS = {
    "musahhih": ("arabic", PLEX, "Musahhih"),
    "musahhih-quran": ("quran", AMIRI, "Musahhih Quran"),
    "musahhih-hadith": ("hadith", AMIRI, "Musahhih Hadith"),
    "arabic-2": ("arabic", AMIRI, "Musahhih 2"),
    "arabic-3": ("arabic", "fonts/Cairo-VF.ttf", "Musahhih 3"),
    "arabic-4": ("arabic", MORE + "ArefRuqaa-Regular.ttf", "Musahhih 4"),
    "arabic-5": ("arabic", MORE + "Changa-VF.ttf", "Musahhih 5"),
    "arabic-6": ("arabic", MORE + "MarkaziText-VF.ttf", "Musahhih 6"),
    "arabic-7": ("arabic", MORE + "Lemonada-VF.ttf", "Musahhih 7"),
    "arabic-8": ("arabic", MORE + "ElMessiri-VF.ttf", "Musahhih 8"),
    "arabic-9": ("arabic", MORE + "ScheherazadeNew-Regular.ttf", "Musahhih 9"),
    "arabic-10": ("arabic", MORE + "Rubik-VF.ttf", "Musahhih 10"),
    "arabic-11": ("arabic", MORE + "Lateef-Regular.ttf", "Musahhih 11"),
}


def web(source, target):
    font = TTFont(source)
    font.flavor = "woff2"
    font.save(target)


def tile(source, target):
    """A tiny font with only the word on the button, cut from the original font, which has no rules."""
    font = TTFont(ROOT / source)
    if "fvar" in font:
        place = {axis.axisTag: 400 if axis.axisTag == "wght" else None for axis in font["fvar"].axes}
        instancer.instantiateVariableFont(font, place, inplace=True)
    options = subset.Options(flavor="woff2", layout_features=LAYOUT)
    options.name_IDs = [0, 13, 14]  # copyright and licence
    tool = subset.Subsetter(options)
    tool.populate(text=TILE)
    tool.subset(font)
    subset.save_font(font, target, options)


def make(item):
    file, (program, source, name) = item
    ttf, woff2 = OUT / f"{file}.ttf", OUT / f"{file}.woff2"
    if not woff2.exists():
        command = [sys.executable, f"{program}_font.py", source, "-o", str(ttf), "--name", name]
        command += ["--weight", "400"] if "-VF" in source else []
        subprocess.run(command, cwd=ROOT, check=True, capture_output=True)
        web(ttf, woff2)
        if not file.startswith("musahhih"):  # only these can be downloaded
            ttf.unlink()
    if program == "arabic":
        target = OUT / f"tile-{1 if file == 'musahhih' else file.split('-')[1]}.woff2"
        tile(source, target)
        assert target.stat().st_size < 20_000, f"{target.name} is not tiny"  # the page loads all of them at once
    print(file, woff2.stat().st_size // 1024, "KB", flush=True)


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    # The text of the page itself, not converted
    for weight in ("Regular", "Bold"):
        source = ROOT / ("fonts" if weight == "Regular" else MORE) / f"IBMPlexSansArabic-{weight}.ttf"
        web(source, OUT / f"IBMPlexSansArabic-{weight}.woff2")
    with ThreadPoolExecutor(2) as pool:
        list(pool.map(make, FONTS.items()))


if __name__ == "__main__":
    main()
