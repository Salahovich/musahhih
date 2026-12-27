"""
Turn any Arabic font into one that underlines mistakes in standard Arabic (fusha):
spelling, spacing, grammar and tashkeel. Text between ﴿ and ﴾ is left alone.

    python arabic_font.py MyFont.ttf
    python arabic_font.py MyFont.otf -o out/Smart.woff2 --name "My Smart Font"
"""

import sys

from arabicproof.program import main

if __name__ == "__main__":
    sys.exit(main("arabic", __doc__))
