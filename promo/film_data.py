"""
Make the text of the film: promo/film/text-wide.png, text-tall.png and data.blood.

Bloodshot does not join Arabic letters, so each line of text is drawn here, letter shapes and
places as the font gives them, at the exact size the film shows it. The lines under mistakes are
those of the real converted fonts at every typed letter. Nothing in the film is marked by hand.

    .venv\\Scripts\\python -m pip install freetype-py numpy pillow
    .venv\\Scripts\\python promo/film_data.py
"""

import io
import math
import pickle
import sys
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import numpy as np
import uharfbuzz as hb
from fontTools.pens.boundsPen import ControlBoundsPen
from fontTools.pens.freetypePen import FreeTypePen
from fontTools.pens.transformPen import TransformPen
from fontTools.ttLib import TTFont
from fontTools.varLib.instancer import instantiateVariableFont
from PIL import Image

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from arabicproof.check import Checker, load  # noqa: E402

FILM = ROOT / "promo/film"
KINDS = ["spelling", "spacing", "grammar", "tashkeel", "book"]
PLEX = "fonts/IBMPlexSansArabic-Regular.ttf"

# name: (program, texts). Going from one text to the next deletes back to what they share and types on.
TYPED = {
    "spelling": ("arabic", ["هذه المدرسه", "هذه المدرسة"]),
    "spacing": ("arabic", ["كيف حالك ؟", "كيف حالك؟"]),
    "grammar": ("arabic", ["في المدرستان", "في المدرستين"]),
    "tashkeel": ("arabic", ["في البيتُ", "في البيتِ"]),
    "quran": ("quran", ["الحمد لله رب الناس", "الحمد لله رب العالمين"]),
    "hadith": ("hadith", ["الدين المعاملة", "الدين النصيحة"]),
}
# The opening sentence: typed once, then repaired one word at a time.
INTRO = [
    "انا احب اللغه العربيه",
    "أنا احب اللغه العربيه",
    "أنا أحب اللغه العربيه",
    "أنا أحب اللغة العربيه",
    "أنا أحب اللغة العربية",
]
ANY = "لغتنا العربيه"
FONTS = [  # file, name shown
    (PLEX, "IBM Plex Sans Arabic"),
    ("fonts/Amiri-Regular.ttf", "Amiri"),
    ("fonts/Cairo-VF.ttf", "Cairo"),
    ("corpora/fonts/ArefRuqaa-Regular.ttf", "Aref Ruqaa"),
    ("corpora/fonts/Changa-VF.ttf", "Changa"),
    ("corpora/fonts/MarkaziText-VF.ttf", "Markazi Text"),
    ("corpora/fonts/Lemonada-VF.ttf", "Lemonada"),
    ("corpora/fonts/ElMessiri-VF.ttf", "El Messiri"),
    ("corpora/fonts/ScheherazadeNew-Regular.ttf", "Scheherazade New"),
    ("corpora/fonts/Rubik-VF.ttf", "Rubik"),
    ("corpora/fonts/Lateef-Regular.ttf", "Lateef"),
]



SHAPES = {"wide": (960, 540), "tall": (540, 960)}  # points; a point is two pixels
BIG = "corpora/fonts/IBMPlexSansArabic-Bold.ttf"
# name: [(text, font, size in points wide, tall)]; the size shrinks if the text is too long
LABELS = {
    "CLAIM": [("بلا تطبيق", BIG, 104, 104), ("بلا إضافة", BIG, 104, 104), ("بلا إنترنت", BIG, 104, 104), ("الخط وحده يكفي", BIG, 118, 118)],
    "CLAIM_EN": [(t, PLEX, 28, 28) for t in ("No app", "No plug-in", "No internet", "The font is enough")],
    "NAME": [(t, BIG, 170, 170) for t in ("إملاء", "مسافات", "نحو", "تشكيل", "قرآن وحديث")],
    "NAME_EN": [(t, PLEX, 30, 30) for t in ("Spelling", "Spacing", "Grammar", "Vowel marks", "Quran and hadith")],
    "APP": [(t, PLEX, 58, 62) for t in ("Word", "PowerPoint", "Excel", "المتصفح")],
    "FACE_NAME": [(n, PLEX, 26, 26) for _, n in FONTS],
    "NOTE": [
        ("خط يكشف أخطاءك وأنت تكتب", PLEX, 34, 36),
        ("A font that finds your mistakes as you type", PLEX, 21, 22),
        ("خط القرآن", PLEX, 30, 32),
        ("خط الحديث", PLEX, 30, 32),
        ("أي خط عربي", BIG, 50, 56),
        ("Any Arabic font", PLEX, 21, 24),
        ("يعمل في", PLEX, 30, 34),
        ("حوّل خطك إلى خط يكشف الأخطاء", PLEX, 36, 34),
        ("Musahhih. Free, for any Arabic font.", PLEX, 21, 21),
    ],
    "MARK": [("مُصحِّح", BIG, 190, 190)],
}


def layout(font, text):
    """Glyphs as drawn, left to right: ([(glyph, x, y)], width) in font units."""
    buf = hb.Buffer()
    buf.add_str(text)
    buf.guess_segment_properties()
    hb.shape(font, buf)
    pen, out = 0, []
    for i, p in zip(buf.glyph_infos, buf.glyph_positions):
        out.append((i.codepoint, pen + p.x_offset, p.y_offset))
        pen += p.x_advance
    return out, pen


def strip(font, glyphs, pt):
    """(coverage, left, top): a picture two pixels per point, and its corner from the text origin."""
    scale = 2 * pt / font.face.upem
    pen, box = FreeTypePen(None), ControlBoundsPen(None)
    for out in (pen, box):
        for g, x, y in glyphs:
            font.draw_glyph_with_pen(g, TransformPen(out, (scale, 0, 0, scale, x * scale, y * scale)))
    x0, y0, x1, y1 = box.bounds
    left, low = math.floor(x0) - 2, math.floor(y0) - 2
    w, h = math.ceil(x1) + 2 - left, math.ceil(y1) + 2 - low
    cover = pen.array(width=w, height=h, transform=(1, 0, 0, 1, -left, -low))
    return (cover * 255).round().astype(np.uint8), left / 2, -(low + h) / 2


def typing(first, second):
    texts = [first]
    same = next(i for i, (a, b) in enumerate(zip(first + "\0", second + "\1")) if a != b)
    texts += [first[:i] for i in range(len(first) - 1, same - 1, -1)]
    return texts + [second[:i] for i in range(same + 1, len(second) + 1)]


def static(path):
    """Variable fonts at regular weight, the way the converter takes them."""
    out = ROOT / "promo/.cache" / Path(path).name.replace("-VF", "-Regular")
    font = TTFont(ROOT / path)
    if "fvar" in font:
        axes = {a.axisTag: a.defaultValue for a in font["fvar"].axes}
        font = instantiateVariableFont(font, axes | ({"wght": 400} if "wght" in axes else {}))
    font.save(out)
    return out


def convert(args):
    """The converted font with what the film needs of it, kept in promo/.cache (delete it after a change)."""
    path, kind = args
    kept = ROOT / f"promo/.cache/{path.stem}-{kind}.pickle"
    if not kept.exists():
        c = Checker(path, kind)
        names = [*c.compiler.base_order, *c.compiler.new]
        lines = {g: (n, KINDS.index(names[g].split(".")[1])) for g, n in c.lines.items()}
        box = next(r for n, r in c.compiler.new.items() if n.startswith("bar."))
        kept.write_bytes(pickle.dumps((c.data, lines, (box[1] / c.upem, box[3] / c.upem))))
    return kept


def job(kept, texts, limit, share):
    """Every text of one clip in both shapes: (pictures, widths, lines, sizes, line box)."""
    data, bars, box = pickle.loads(kept.read_bytes())
    font = load(data)
    em = font.face.upem
    lines, rows = [], []
    for text in texts:
        glyphs, width = layout(font, text)
        found = [
            (width - x, *bars[g])
            for g, x, _ in glyphs[::-1]
            if g in bars
        ]
        lines.append([(r / em, n / em, k) for r, n, k in found])
        rows.append(([g for g in glyphs if g[0] not in bars], width / em))
    widest = max(w for _, w in rows)
    size = {s: min(limit, share[s] * SHAPES[s][0] / widest) for s in SHAPES}
    pics = {s: [strip(font, g, size[s]) for g, _ in rows] for s in SHAPES}
    return pics, [w for _, w in rows], lines, size, box


def label(font, text, sizes):
    glyphs, width = layout(font, text)
    width /= font.face.upem
    size = {s: min(pt, 0.86 * SHAPES[s][0] / width) for s, pt in zip(SHAPES, sizes)}
    return {s: strip(font, glyphs, size[s]) for s in SHAPES}, width, size


def pack(pics, side=8192):
    """Put the pictures on one sheet, in rows: (sheet, [(x, y)])."""
    places, x, y, row = [None] * len(pics), 0, 0, 0
    for i in sorted(range(len(pics)), key=lambda i: -pics[i].shape[0]):
        h, w = pics[i].shape
        if x + w > side:
            x, y, row = 0, y + row + 2, 0
        places[i] = (x, y)
        x, row = x + w + 2, max(row, h)
    sheet = np.zeros((y + row, side), np.uint8)
    for (x, y), p in zip(places, pics):
        sheet[y : y + p.shape[0], x : x + p.shape[1]] = p
    return sheet, places


def main():
    (ROOT / "promo/.cache").mkdir(exist_ok=True)
    files = [static(p) for p, _ in FONTS]
    intro = [INTRO[0][:i] for i in range(1, len(INTRO[0]) + 1)] + INTRO[1:]
    both, fonts_fit = dict(wide=0.84, tall=0.86), dict(wide=0.56, tall=0.8)
    jobs = [(files[0], "arabic", intro, 104, both)]
    jobs += [(files[0], kind, typing(*texts), 118, both) for kind, texts in TYPED.values()]
    jobs += [(f, "arabic", [ANY], 999, fonts_fit) for f in files]
    needed = sorted({(f, kind) for f, kind, *_ in jobs})
    with ProcessPoolExecutor(4) as pool:
        kept = dict(zip(needed, pool.map(convert, needed)))
    done = [job(kept[f, kind], *rest) for f, kind, *rest in jobs]

    strips = {s: [] for s in SHAPES}  # (picture, left, top, width in points, size)
    out = ["/// Written by promo/film_data.py from the converted fonts. Do not edit.", "namespace bloodshot.musahhih", ""]
    names = ["intro", *TYPED]
    box = done[0][4]
    out += [f"pub const LINE_LO: f32 = {box[0]:.4f}", f"pub const LINE_HI: f32 = {box[1]:.4f}"]
    faces = []
    for i, (pics, widths, lines, size, box) in enumerate(done):
        first = len(strips["wide"])
        for s in SHAPES:
            strips[s] += [(*p, w * size[s], size[s]) for p, w in zip(pics[s], widths)]
        if i < len(names):
            print(names[i], {s: round(z) for s, z in size.items()}, [len(x) for x in lines])
            rows = []
            for x in lines:
                x = (x + [(0, 0, 9)] * 4)[:4]
                rows.append("    s(" + ", ".join(f"m({r:.4f}, {n:.4f}, {k}u8)" for r, n, k in x) + ")")
            out += [f"pub const {names[i].upper()}: u64 = {first}", f"pub fn {names[i]}_steps() -> Vec<Step> {{ [", *rows, "] }"]
        else:
            (r, n, _), = lines[0]
            faces.append(f"    f({r:.4f}, {n:.4f}, {box[0]:.4f}, {box[1]:.4f})")
    out += [f"pub const ANY: u64 = {len(strips['wide']) - len(FONTS)}", "pub fn font_lines() -> Vec<Face> { [", *faces, "] }"]
    plain = {p: load((ROOT / p).read_bytes()) for p in (PLEX, BIG)}
    for name, rows in LABELS.items():
        out.append(f"pub const {name}: u64 = {len(strips['wide'])}")
        for text, font, *sizes in rows:
            pics, width, size = label(plain[font], text, sizes)
            for s in SHAPES:
                strips[s].append((*pics[s], width * size[s], size[s]))
    for s in SHAPES:
        sheet, places = pack([p[0] for p in strips[s]])
        white = np.full_like(sheet, 255)
        Image.fromarray(np.dstack([white, white, white, sheet])).save(FILM / f"text-{s}.png")
        print(s, "sheet", sheet.shape[::-1])
        out += [f"pub const {s.upper()}_H: f32 = {sheet.shape[0]}.0", f"pub fn {s}_strips() -> Vec<Strip> {{ ["]
        out += [
            f"    p({x}.0, {y}.0, {pic.shape[1]}.0, {pic.shape[0]}.0, {left}, {float(top)}, {width:.3f}, {size:.3f})"
            for (pic, left, top, width, size), (x, y) in zip(strips[s], places)
        ]
        out.append("] }")
    (FILM / "data.blood").write_text("\n".join(out) + "\n", encoding="utf8", newline="\n")


if __name__ == "__main__":
    main()
