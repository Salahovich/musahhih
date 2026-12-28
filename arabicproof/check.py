"""Ask a converted font, through HarfBuzz, which words it marks and why."""

import io

import uharfbuzz as hb
from fontTools.ttLib import TTFont

from .compiler import convert


def load(data):
    return hb.Font(hb.Face(hb.Blob(data)))


def shape(hb_font, text, features=None):
    """[(glyph id, character index, x advance, x offset, y offset)] in typed order."""
    buf = hb.Buffer()
    buf.add_str(text)
    buf.guess_segment_properties()
    hb.shape(hb_font, buf, features or {})
    if not len(buf):
        return []
    out = [
        (i.codepoint, i.cluster, p.x_advance, p.x_offset, p.y_offset)
        for i, p in zip(buf.glyph_infos, buf.glyph_positions)
    ]
    return out[::-1] if buf.direction == "rtl" else out


def fresh_starts(hb_font, text):
    """The words where a browser may start shaping again without the text before them."""
    buf = hb.Buffer()
    buf.add_str(text)
    buf.guess_segment_properties()
    hb.shape(hb_font, buf)
    bound = {i.cluster for i in buf.glyph_infos if i.flags & hb.GlyphFlags.UNSAFE_TO_BREAK}
    starts = [0, *(i + 1 for i, c in enumerate(text) if c == " ")]
    return [text[i:].split(" ")[0] for i in starts if i not in bound]


def room(hb_font, text):
    """
    The room a text takes in Word, and the room Word gives. It counts the characters and every
    glyph that a rule inserts, even if it is deleted again. Word gives twice the characters,
    at least 64; a paragraph that needs more disappears.
    """
    buf = hb.Buffer()
    buf.add_str(text)
    buf.guess_segment_properties()
    count = [len(text), len(text)]  # used, glyphs now

    def watch(message):
        if message.startswith("end lookup"):
            now = len(buf.glyph_infos)
            count[:] = count[0] + max(0, now - count[1]), now
        return True

    buf.set_message_func(watch)
    hb.shape(hb_font, buf)
    return count[0], max(64, 2 * len(text))


class Checker:
    def __init__(self, path, kind="arabic"):
        font = TTFont(path)
        self.original = path.read_bytes()
        self.compiler = c = convert(font, kind=kind)
        out = io.BytesIO()
        font.save(out)
        self.data = out.getvalue()
        self.font = load(self.data)
        self.rules = {c.gid(m): m.split(".", 1)[1] for m in (*c.markers, c.spot) if m}
        # Converted glyph numbers are one higher when a blank glyph was inserted
        self.shift = int(c.base_order[1] == "ap.blank")
        self.colors = {m.split(".", 1)[1]: col for m, col in c.markers.items()}

        self.upem = font["head"].unitsPerEm
        rects = {c.gid(n): r for n, r in c.new.items() if n.startswith("bar.")}
        self.lines = {g: max(-r[0], r[2]) for g, r in rects.items()}

    def line_width(self, glyph):
        """How far an underline reaches; 0 for other glyphs."""
        return self.lines.get(glyph, 0)

    def hits(self, text):
        """[(character index, rule name)]: `calt` off leaves the markers in place."""
        return [
            (at, self.rules[g])
            for g, at, *_ in shape(self.font, text, {"calt": False})
            if g in self.rules
        ]

    def names(self, text):
        return {r for _, r in self.hits(text)}
