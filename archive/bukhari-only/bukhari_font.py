"""
Turn any Arabic font into a font for hadiths of Sahih al-Bukhari. Everything typed in it has to
be the Prophet's words as al-Bukhari has them, and what differs is underlined. Use it for the
hadith only, not for the chain of narrators or the text around it.

An underline means "not the wording of al-Bukhari". It does not mean that the hadith is weak.

Left alone: words before a colon (قال رسول الله:), references between [ ], numbers and brackets.

    python bukhari_font.py MyFont.ttf
    python bukhari_font.py MyFont.otf -o out/Bukhari.woff2 --name "My Bukhari Font"
"""

import sys

from arabicproof.program import main

if __name__ == "__main__":
    sys.exit(main("bukhari", __doc__))
