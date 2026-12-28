"""
Does the text engine of Windows see the same as HarfBuzz? Word, PowerPoint, Excel, Notepad and
most Windows programs use it; browsers use HarfBuzz. Runs only on Windows.

    python tests/test_windows.py                 the bundled font
    python tests/test_windows.py DIR_OR_FONT...  any fonts

For every program and each font:
  * the letters are drawn as in the font before, and the vowels stand at the same place
  * the same words are underlined, for correct text and for text with a planted mistake
  * every text fits in the room that Word gives; Word hides a paragraph that does not
"""

import ctypes as C
import io
import random
import re
import sys
import tempfile
from ctypes import wintypes as W
from pathlib import Path

from fontTools.ttLib import TTFont, TTLibError
from fontTools.varLib import instancer
from test_fonts import BOOK_TEXT, CORRECT, CROWDED, ROOT, WRONG, is_arabic, quran

from arabicproof.check import load, shape
from arabicproof.compiler import KINDS, FontError, convert
from arabicproof.program import rename
from arabicproof.rules import CASE, INWORD, QUOTED, SYNTAX, VOWELS

NO_ROOM = 0x8007000E


class Item(C.Structure):
    _fields_ = [("start", C.c_int), ("analysis", C.c_uint16), ("state", C.c_uint16)]


class Windows:
    """Shapes text with Uniscribe. `room` glyphs for each piece of n characters."""

    def __init__(self, path, name):
        self.gdi, self.usp = C.WinDLL("gdi32"), C.WinDLL("usp10")
        self.gdi.CreateCompatibleDC.restype = self.gdi.CreateFontW.restype = C.c_void_p
        assert self.gdi.AddFontResourceExW(str(path), 0x10, None), f"Windows cannot load {path}"
        self.dc = C.c_void_p(self.gdi.CreateCompatibleDC(None))
        font = self.gdi.CreateFontW(-100, 0, 0, 0, 400, 0, 0, 0, 1, 0, 0, 0, 0, name)
        self.gdi.SelectObject(self.dc, C.c_void_p(font))
        self.cache = C.c_void_p()
        face = C.create_unicode_buffer(64)
        self.gdi.GetTextFaceW(self.dc, 64, face)
        assert face.value == name, face.value

    def shape(self, text, room):
        """Glyph numbers in typed order, or None if a piece needs more room."""
        placed = self.place(text, room)
        return placed and [g for g, *_ in placed]

    def place(self, text, room):
        """[(glyph number, width, how far it is moved to the side and up)]"""
        items, count = (Item * (len(text) + 2))(), C.c_int()
        control, state = C.c_uint32(0), C.c_uint16(1)
        assert not self.usp.ScriptItemize(
            C.c_wchar_p(text), len(text), len(text) + 1, C.byref(control), C.byref(state), items, C.byref(count)
        )
        out = []
        for this, after in zip(items[: count.value], items[1:]):
            piece = text[this.start : after.start]
            size, n = room(len(piece)), C.c_int()
            glyphs, looks = (C.c_uint16 * size)(), (C.c_uint16 * size)()
            clusters, analysis = (C.c_uint16 * len(piece))(), (C.c_uint16 * 2)(this.analysis, this.state)
            error = self.usp.ScriptShape(
                self.dc, C.byref(self.cache), C.c_wchar_p(piece), len(piece), size,
                C.byref(analysis), glyphs, clusters, looks, C.byref(n),
            ) & 0xFFFFFFFF  # fmt: skip
            if error == NO_ROOM:
                return None
            assert not error, hex(error)
            right_to_left = this.analysis >> 10 & 1
            widths, moves = (C.c_int * size)(), (C.c_int * (2 * size))()
            if self.usp.ScriptPlace(
                self.dc, C.byref(self.cache), glyphs, n, looks, C.byref(analysis), widths, moves, (C.c_int * 3)()
            ):
                raise OSError("Windows cannot measure a glyph")
            row = list(zip(glyphs[: n.value], widths, moves[::2], moves[1::2]))
            out += row[::-1] if right_to_left else row
        return out


def texts(kind, cmap):
    good = BOOK_TEXT.get(kind, quran)(20, cmap)
    good = [re.sub("[\u06d6-\u06ed] ?", "", t) for t in good if len(t) < 2000]
    out = [x for _, *pair in QUOTED[kind] for x in pair] if kind in QUOTED else [*CORRECT, *WRONG]
    if kind == "arabic":
        out += [x for r in SYNTAX + CASE for x in (r.example, r.fixed)]
        out += [x for _, *pair in INWORD + VOWELS for x in pair]
    pick, words = random.Random(1), " ".join(good).split()
    for t in good:
        spoiled = t.split()
        spoiled[pick.randrange(len(spoiled))] = pick.choice(words)
        out += [t, re.sub("[\u064b-\u0652\u0670]", "", t), " ".join(spoiled)]
        out.append(re.sub("\u0651([\u064b-\u0650])", "\\1\u0651", t))  # shadda typed last
    out += CROWDED
    # Two vowels on one letter get a dotted circle in Windows
    return [t.strip() for t in out if not re.search("[\u064b-\u0650\u0652]{2}", t)]


def install(font, name, kind, suffix, folder):
    """The font as Windows sees it, and its bytes."""
    rename(font, name, kind)
    data = io.BytesIO()
    font.save(data)
    made = Path(folder) / (name.replace(" ", "") + suffix)
    made.write_bytes(data.getvalue())
    return Windows(made, font["name"].getDebugName(1)), data.getvalue()  # may end in Light


def check(path, kind, folder):
    number = abs(hash((path.name, kind))) % 10**8
    font = TTFont(path)
    if "fvar" in font:
        instancer.instantiateVariableFont(font, {a.axisTag: a.defaultValue for a in font["fvar"].axes}, inplace=True)
    old_names, (before, _) = font.getGlyphOrder(), install(font, f"Old {number}", kind, path.suffix, folder)
    compiler = convert(font, kind=kind)
    windows, data = install(font, f"New {number}", kind, path.suffix, folder)
    harfbuzz, names = load(data), [*compiler.base_order, *compiler.new]
    problems = []

    def lines(glyphs):
        """[(color, length)]. The line of a word is in two parts, side by side."""
        out, together = [], False
        for n in (names[g] for g in glyphs):
            if n.startswith("bar.") and "spacing" not in n:  # Windows cuts the text at "." so it
                _, color, width, *_ = n.split(".")  # cannot see the space before it
                out.append((color, int(width) + (out.pop()[1] if together else 0)))
            together = n in compiler.new and (together or n.startswith("bar.") and "spacing" not in n)
        return out

    def same(a, b):  # a line may be up to 0.2 em longer, where Windows joins لا only after calt
        near = (x[0] == y[0] and abs(x[1] - y[1]) <= 10 for x, y in zip(a, b))
        return len(a) == len(b) and all(near)

    for text in texts(kind, compiler.cmap):
        try:
            plain = before.place(text, lambda n: 16 * n + 100)
        except OSError:
            continue  # the font itself has a glyph that is too wide, often ﷽
        placed = windows.place(text, lambda n: 16 * n + 100)
        glyphs = [g for g, *_ in placed]
        letters = [(names[g], *at) for g, *at in placed if names[g] not in compiler.new]
        old = [(old_names[g], *at) for g, *at in plain]
        if letters != old and not re.search("[\u064b-\u0650]\u0651", text):  # the shadda is moved there
            problems.append(f"drawn differently: {text[:70]}")
        seen, right = lines(glyphs), lines(g[0] for g in shape(harfbuzz, text))
        if not same(seen, right):
            problems.append(f"not the same lines, {seen[:3]} for {right[:3]}: {text[:70]}")
        if windows.shape(text, lambda n: max(64, 2 * n)) is None:
            problems.append(f"no room in Word: {text[:70]}")
    return problems


def main(args):
    sys.stdout.reconfigure(encoding="utf-8")
    kinds = [k for k in KINDS if f"--{k}" in args] or KINDS  # --arabic, --quran, --hadith
    args = [a for a in args if not a.startswith("--")]
    paths = []
    for a in map(Path, args or [ROOT / "fonts/IBMPlexSansArabic-Regular.ttf"]):
        paths += sorted(p for p in a.iterdir() if p.suffix.lower() in (".ttf", ".otf")) if a.is_dir() else [a]
    failed = 0
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as folder:
        for path, kind in [(path, kind) for path in filter(is_arabic, paths) for kind in kinds]:
            try:
                problems = check(path, kind, folder)
            except (FontError, TTLibError) as e:
                print(f"SKIP {kind:8}{path.name[:34]:35} {e}")
                continue
            failed += bool(problems)
            print(f"{'FAIL' if problems else 'ok  '} {kind:8}{path.name[:34]:35} {len(problems) or ''}")
            for p in problems[:5]:
                print("       ", p)
    return failed


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
