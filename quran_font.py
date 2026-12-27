"""
Turn any Arabic font into a font for ayat. Everything typed in it has to be Quran, and what
differs from the mushaf is underlined. Use it for the ayah only, not for the text around it.

Left alone: words before a colon (قال تعالى:), references between [ ], numbers and brackets.

    python quran_font.py MyFont.ttf
    python quran_font.py MyFont.otf -o out/Quran.woff2 --name "My Quran Font"
"""

import sys

from arabicproof.program import main

if __name__ == "__main__":
    sys.exit(main("quran", __doc__))
