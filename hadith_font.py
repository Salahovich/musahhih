"""
Turn any Arabic font into a font for hadiths. Everything typed in it has to be the Prophet's words
as one of these books has them, and what differs is underlined: Sahih al-Bukhari, Sahih Muslim,
Sunan Abi Dawud, Jami' at-Tirmidhi, Sunan an-Nasa'i, Sunan Ibn Majah and Muwatta Malik.
Use it for the hadith only, not for the chain of narrators or the text around it.

An underline means "not the wording of these books". It does not mean that the hadith is weak, and
no underline does not mean that it is sound: some of the books hold weak hadiths too.

Left alone: words before a colon (قال رسول الله:), references between [ ], numbers and brackets.

    python hadith_font.py MyFont.ttf
    python hadith_font.py MyFont.ttf --books bukhari muslim --name "My Sahihayn Font"
"""

import sys

from arabicproof.program import main

if __name__ == "__main__":
    sys.exit(main("hadith", __doc__))
