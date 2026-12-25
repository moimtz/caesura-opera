"""Training pages: random scores engraved by Verovio in several music fonts, degraded like scans, at 300 dpi; with the
centre of every symbol the network learns, and every staff. Usage: gentrain.py <out folder> <first seed> <count>

Even seeds are dense scores (`varkern.py`: chords, seconds, ledger lines, accidentals), odd ones are hard in rhythm
(`rhythmkern.py` with its training extras: two voices, triplets, dots, rests of every length, grace notes, breves,
staccato dots that are not augmentation dots). Some notes get tremolo strokes, put in the MEI before engraving.
A symbol's centre is the centre of its glyph's box, from the font's own metrics."""

import io
import json
import random
import re
import sys
from functools import lru_cache
from pathlib import Path
from xml.etree import ElementTree as ET

import numpy as np
import resvg_py
import verovio
from PIL import Image, ImageFilter
from scipy import ndimage

sys.path.insert(0, str(Path(__file__).parent))
import rhythmkern  # noqa: E402
import varkern  # noqa: E402

SVG = "{http://www.w3.org/2000/svg}"
HREF = "{http://www.w3.org/1999/xlink}href"
MEI_NS = "http://www.music-encoding.org/ns/mei"
MEI = "{%s}" % MEI_NS
FONTS = ["Leipzig", "Bravura", "Gootville", "Leland"]
# what the network finds, by channel; the SMuFL glyphs that are each of them
CLASSES = ["filled", "half", "whole", "sharp", "flat", "natural", "breve", "grace", "rest_whole", "rest_half",
           "rest_quarter", "rest_8th", "rest_16th", "rest_32nd", "dot", "flag_1", "flag_2", "flag_3", "tremolo_1",
           "tremolo_2", "tremolo_3", "tuplet_3", "beam_1", "beam_2", "beam_3", "beam_4"]
GLYPHS = {"E0A4": "filled", "E0A3": "half", "E0A2": "whole", "E0A0": "breve", "E0A1": "breve", "E262": "sharp",
          "E260": "flat", "E261": "natural", "E4E3": "rest_whole", "E4E4": "rest_half", "E4E5": "rest_quarter",
          "E4E6": "rest_8th", "E4E7": "rest_16th", "E4E8": "rest_32nd", "E240": "flag_1", "E241": "flag_1",
          "E242": "flag_2", "E243": "flag_2", "E244": "flag_3", "E245": "flag_3", "E220": "tremolo_1",
          "E221": "tremolo_2", "E222": "tremolo_3", "E883": "tuplet_3"}


def nums(s):
    return [float(v) for v in re.findall(r"[-\d.]+", s)]


@lru_cache(maxsize=None)
def boxes(font: str) -> dict[str, tuple[float, float]]:
    """The centre of each glyph's box in a font, in thousandths of an em from its origin (y up). In Verovio's svg a
    glyph is drawn in those units times its scale (0.72 for a glyph of normal size: an em is four spaces of 180)."""
    root = ET.parse(Path(verovio.__file__).parent / "data" / f"{font}.xml").getroot()
    per_em = float(root.get("units-per-em"))
    out = {}
    for g in root.iter("g"):
        x, y, w, h = (float(g.get(k)) for k in ("x", "y", "w", "h"))
        out[g.get("c")] = ((x + w / 2) * 1000 / per_em, (y + h / 2) * 1000 / per_em)
    return out


def with_tremolos(mei: str, rng: random.Random, share: float) -> str:
    """Some quarter, half and whole notes and chords of the MEI with 1 to 3 tremolo strokes."""
    ET.register_namespace("", MEI_NS)
    root = ET.fromstring(mei)
    for layer in root.iter(f"{MEI}layer"):
        for k, child in enumerate(list(layer)):
            tag = child.tag.replace(MEI, "")
            if tag not in ("note", "chord") or child.get("grace") or child.get("dur") not in ("4", "2", "1"):
                continue
            if rng.random() >= share:
                continue
            trem = ET.Element(f"{MEI}bTrem", {"unitdur": rng.choice(["8", "16", "32"])})
            layer.remove(child)
            trem.append(child)
            layer.insert(k, trem)
    return ET.tostring(root, encoding="unicode")


def beams_of(staff, tx: float, ty: float, index: int) -> list:
    """The beams at the tip of each beamed stem of a staff, as marks at the tip (x, y, "beam_<n>", staff, 1.0): the
    beam polygons that cross the stem near its tip."""
    polygons = []
    for g in staff.iter(f"{SVG}g"):
        if g.get("class") == "beam":
            for q in g.findall(f"{SVG}polygon"):
                pts = nums(q.get("points").replace(",", " "))
                xs, ys = pts[0::2], pts[1::2]
                polygons.append((min(xs), max(xs), min(ys), max(ys)))
    if not polygons:
        return []
    out = []
    for g in staff.iter(f"{SVG}g"):
        if g.get("class") != "beam":
            continue
        for stem in g.iter(f"{SVG}g"):
            if stem.get("class") != "stem" or stem.find(f"{SVG}path") is None:
                continue
            path = stem.find(f"{SVG}path")
            x, y0, _x, y1 = nums(path.get("d").replace("M", " ").replace("L", " "))[:4]
            width = float(path.get("stroke-width") or 18)
            crossing = [b for b in polygons if b[0] - width <= x <= b[1] + width]
            if not crossing:
                continue
            middle = sum((b[2] + b[3]) / 2 for b in crossing) / len(crossing)
            tip = y0 if abs(y0 - middle) < abs(y1 - middle) else y1
            near = [b for b in crossing if min(abs(b[2] - tip), abs(b[3] - tip)) <= 3 * (b[3] - b[2]) * 4]
            n = min(4, len(near))
            if n:
                out.append([x + tx, tip + ty, f"beam_{n}", index, 1.0])
    return out


def marks_of(svg: str, font: str) -> tuple[list, list, float, float, list]:
    """Staves (top, bottom) and marks (x, y, class, staff) in svg units, the viewBox width, the page width in px at 96
    dpi."""
    root = ET.fromstring(svg)
    vb = nums(root.find(f"{SVG}svg").get("viewBox"))
    width = float(root.get("width")[:-2])
    margin = root.find(f".//{SVG}g[@class='page-margin']")
    tx, ty = nums(margin.get("transform"))[:2]
    box = boxes(font)
    staves, marks = [], []
    for st in margin.iter(f"{SVG}g"):
        if "staff" not in (st.get("class") or "").split():
            continue
        lines = [nums(q.get("d"))[1] for q in st.findall(f"{SVG}path")][:5]
        if len(lines) < 5:
            continue
        top, bottom = min(lines) + ty, max(lines) + ty
        staves.append([top, bottom])
        index = len(staves) - 1
        for g in st.iter(f"{SVG}g"):
            cls = g.get("class") or ""
            if cls == "dots":
                for e in g.findall(f"{SVG}ellipse"):
                    marks.append([float(e.get("cx")) + tx, float(e.get("cy")) + ty, "dot", index])
                continue
            if cls not in ("notehead", "accid", "rest", "mRest", "flag", "bTrem", "tupletNum"):
                continue
            for u in g.findall(f"{SVG}use"):
                code = u.get(HREF)[1:5]
                kind = GLYPHS.get(code)
                if kind is None:
                    continue
                t = u.get("transform")
                x, y = nums(t)[:2]
                scale = nums(t[t.index("scale"):])[0] if "scale" in t else 1.0
                cx, cy = box.get(code, (0.0, 0.0))
                marks.append([x + tx + cx * scale, y + ty - cy * scale, kind, index, scale])
        marks += beams_of(st, tx, ty, index)
    # a black head smaller than the page's usual one is a grace note
    usual = np.median([m[4] for m in marks if m[2] == "filled"]) if any(m[2] == "filled" for m in marks) else 1.0
    for m in marks:
        if m[2] == "filled" and m[4] < 0.9 * usual:
            m[2] = "grace"
    marks = [m[:4] for m in marks]
    return staves, marks, vb[2], width, vb


LETTERS = "aabcdeeefgiilllmnnooprrsstttuuvz"


def words(img: Image.Image, staves: list, sx: float, rng: random.Random) -> None:
    """Words of random letters near the staves and now and then over them, as the text of a real score (names, sung
    text, directions): no mark is made of them, so that the network learns to leave letters alone."""
    from PIL import ImageDraw, ImageFont

    draw = ImageDraw.Draw(img)
    for top, bottom in rng.sample(staves, min(len(staves), rng.randint(2, 8))):
        sp = (bottom - top) / 4 * sx
        font = ImageFont.load_default(size=max(8, int(sp * rng.uniform(1.0, 2.4))))
        for _ in range(rng.randint(1, 6)):
            text = "".join(rng.choice(LETTERS) for _ in range(rng.randint(2, 9)))
            if rng.random() < 0.3:
                text = text.capitalize() + rng.choice(["", ".", "!", ":"])
            x = rng.uniform(0.05, 0.9) * img.width
            y = rng.choice([top * sx - rng.uniform(1.5, 4) * sp, bottom * sx + rng.uniform(0.8, 3) * sp,
                            top * sx + rng.uniform(0, 3) * sp])  # above, below, or on the staff
            draw.text((x, y), text, fill=0, font=font)


def scanned(a: np.ndarray, rng: random.Random, seed: int) -> np.ndarray:
    """A page as a worn scan makes it (grey values at 600 dpi, after the blur): ink stronger here and fainter there,
    strokes broken by white specks, dust. Nothing moves: the centres of the marks stay true."""
    g = np.random.default_rng(seed)
    ink = 255 - a
    if rng.random() < 0.5:  # uneven ink, over a few centimetres
        field = g.uniform(0.6, 1.3, (max(2, a.shape[0] // 400), max(2, a.shape[1] // 400)))
        ink = ink * ndimage.zoom(field, (a.shape[0] / field.shape[0], a.shape[1] / field.shape[1]), order=1)[
            : a.shape[0], : a.shape[1]]
    if rng.random() < 0.4:  # white specks that break strokes
        specks = g.random(a.shape) < rng.uniform(0.002, 0.01)
        ink[ndimage.binary_dilation(specks, iterations=rng.randint(1, 2))] *= 0.2
    if rng.random() < 0.4:  # dust
        dust = g.random(a.shape) < rng.uniform(0.00005, 0.0003)
        ink[ndimage.binary_dilation(dust, iterations=rng.randint(1, 3))] = 255
    return 255 - np.clip(ink, 0, 255)


def pages(seed, out):
    rng = random.Random(seed)
    tk = verovio.toolkit()
    font = rng.choice(FONTS)
    tk.setOptions(
        {
            "pageWidth": 2100,
            "pageHeight": 2970,
            "scale": rng.randint(18, 34),
            "adjustPageHeight": False,
            "footer": "none",
            "header": "none",
            "font": font,
            "pageMarginLeft": 120,
            "pageMarginRight": 80,
            "spacingStaff": rng.choice([4, 5, 7, 9]),
            "spacingSystem": rng.choice([6, 10, 14]),
            "spacingLinear": rng.choice([0.08, 0.12, 0.2]),
            "spacingNonLinear": rng.choice([0.4, 0.5, 0.6]),
            "staffLineWidth": rng.choice([0.15, 0.2, 0.26, 0.3]),
            "stemWidth": rng.choice([0.15, 0.24, 0.3]),
            "justifyVertically": False,
        }
    )
    kern = varkern.score(seed) if seed % 2 == 0 else rhythmkern.score(seed, training=True)
    tk.loadData(kern)
    tremolos = rng.choice([0.0, 0.0, 0.05, 0.15])
    if tremolos:
        tk.loadData(with_tremolos(tk.getMEI(), rng, tremolos))
    found = []
    for p in range(1, min(3, tk.getPageCount()) + 1):
        svg = tk.renderToSVG(p)
        staves, marks, vb_width, width, _vb = marks_of(svg, font)
        dpi = 600
        img = Image.open(
            io.BytesIO(bytes(resvg_py.svg_to_bytes(svg_string=svg, width=int(width / 96 * dpi), background="white")))
        ).convert("L")
        sx = img.width / vb_width
        if rng.random() < 0.6:
            words(img, staves, sx, rng)
        a = np.asarray(img.filter(ImageFilter.GaussianBlur(rng.uniform(0.5, 1.4))), np.float32)
        a = scanned(a, rng, seed * 10 + p + 7)
        a = a + np.random.default_rng(seed * 10 + p).normal(0, rng.uniform(8, 28), a.shape)
        small = np.asarray(
            Image.fromarray(np.clip(a, 0, 255).astype(np.uint8)).resize(
                (img.width // 2, img.height // 2), Image.BILINEAR
            )
        )
        dark = small < rng.uniform(115, 175)
        r = rng.random()
        if r < 0.3:
            dark = ndimage.binary_dilation(dark)  # heavy print, as in old scores
        elif r < 0.45:
            dark = ndimage.binary_erosion(dark, structure=np.ones((2, 2)))  # thin print
        Image.fromarray((~dark).astype(np.uint8) * 255).convert("1").save(out / f"p{seed:04d}-{p}.png")
        k = sx / 2  # svg units -> pixels at 300 dpi
        found.append(
            {
                "file": f"p{seed:04d}-{p}.png",
                "staves": [[a_ * k, b_ * k] for a_, b_ in staves],
                "marks": [[x * k, y * k, kind, s] for x, y, kind, s in marks],
            }
        )
    return found


if __name__ == "__main__":
    out = Path(sys.argv[1])
    out.mkdir(exist_ok=True)
    first, count = int(sys.argv[2]), int(sys.argv[3])
    for seed in range(first, first + count):
        try:
            for f in pages(seed, out):
                (out / f["file"]).with_suffix(".json").write_text(json.dumps(f))
        except Exception as e:
            print("seed", seed, "failed:", e)
