"""The musical symbols of a page, each one named and understood by what is around it.

1. The staff lines are erased, following each line as it bends.
2. The clef, at the left of a staff, is known by how it sits on the staff (a G clef goes beyond both outer lines, an
   F clef hangs from the top line, a C clef fills the staff behind a thick bar).
3. Loose shapes (accidentals, rests, dynamics, digits, fermatas) are compared with the same symbols drawn with a music
   font (Bravura): the nearest one gives the name, if it also has the right size.
4. Noteheads are ovals one space high. Context decides: a filled head always has a stem at its side; a hollow one
   with a stem is a half note and without it a whole note; strokes across a stem are a tremolo, not notes; a head
   split by a ledger line is one head.
5. Barlines cross the whole system: a vertical line on one staff only is a stem.
"""

from __future__ import annotations

from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFont
from scipy import ndimage

from caesura_analysis.score.pages import _runs

FONT = Path(__file__).parent / "fonts" / "Bravura.otf"
GRID = 20

# name: code points in the font (SMuFL)
GLYPHS = {
    "flat": [0xE260], "natural": [0xE261], "sharp": [0xE262], "double_sharp": [0xE263],
    "rest_quarter": [0xE4E5], "rest_eighth": [0xE4E6], "rest_16th": [0xE4E7], "rest_32nd": [0xE4E8],
    "dynamic": [0xE520, 0xE521, 0xE522, 0xE524, 0xE525, 0xE52B, 0xE52C, 0xE52D, 0xE52F, 0xE536, 0xE539],
    "time": [0xE080 + k for k in range(10)] + [0xE08A, 0xE08B],
    "fermata": [0xE4C0, 0xE4C1], "accent": [0xE4A0], "trill": [0xE566],
    "clef_g": [0xE050], "clef_f": [0xE062], "clef_c": [0xE05C],
    "flag": [0xE240, 0xE241, 0xE242, 0xE243],
}


@dataclass
class Symbol:
    kind: str
    box: tuple[int, int, int, int]  # left, top, right, bottom
    score: float = 1.0  # likeness to the font's symbol

    @property
    def cx(self) -> float:
        return (self.box[0] + self.box[2]) / 2

    @property
    def cy(self) -> float:
        return (self.box[1] + self.box[3]) / 2


@dataclass
class Head:
    x: int
    y: int
    kind: str  # "filled" | "half" | "whole"


# ------------------------------------------------------------------------------------------------ staff lines

def erase_lines(dark: np.ndarray, staves) -> np.ndarray:
    """The page without its staff lines. Each line is followed in short stretches, as scans bend; only what is as
    thin as the line is erased, so the notes and stems that cross it stay whole."""
    runs = _runs(dark)
    out = dark.copy()
    height = dark.shape[0]
    for s in staves:
        reach = max(2, int(s.spacing * 0.3))
        for k in range(5):
            y0 = s.top + k * s.spacing
            for x0 in range(s.left, s.right + 1, 80):
                x1 = min(x0 + 80, s.right + 1)
                ys = np.arange(int(y0) - reach, int(y0) + reach + 1)
                ys = ys[(ys >= 0) & (ys < height)]
                if not len(ys):
                    continue
                fill = dark[ys, x0:x1].mean(axis=1)
                y = int(ys[int(np.argmax(fill))])
                if fill.max() < 0.3:
                    continue
                thick = max(2, int(np.median(runs[y, x0:x1][runs[y, x0:x1] > 0])))
                limit = min(int(thick * 1.6) + 1, int(s.spacing * 0.5))
                a, b = max(0, y - limit), min(height, y + limit + 1)
                part, part_runs = out[a:b, x0:x1], runs[a:b, x0:x1]
                touches = dark[max(0, y - 1):y + 2, x0:x1].any(axis=0)
                part &= ~((part_runs <= limit) & touches)
    return out


# ------------------------------------------------------------------------------------------------ naming shapes

def _embed(shape: np.ndarray) -> np.ndarray:
    """A shape as a vector: its picture in a small grid, softened, with norm one."""
    img = Image.fromarray((shape * 255).astype(np.uint8)).resize((GRID, GRID), Image.BILINEAR)
    v = ndimage.gaussian_filter(np.asarray(img, dtype=np.float32) / 255, 0.8).ravel()
    v = v - v.mean()
    return v / (np.linalg.norm(v) + 1e-6)


@lru_cache(maxsize=1)
def _templates() -> tuple[list[str], np.ndarray, np.ndarray]:
    """Names, vectors and sizes (height, width in staff spaces) of the font's symbols, in three weights."""
    em = 160  # in a SMuFL font a staff space is a quarter of the em
    font = ImageFont.truetype(str(FONT), em)
    names, vectors, sizes = [], [], []
    for name, codes in GLYPHS.items():
        for code in codes:
            img = Image.new("L", (em * 4, em * 6), 0)
            ImageDraw.Draw(img).text((em, em * 3), chr(code), font=font, fill=255, anchor="ls")
            base = np.asarray(img) > 127
            for weight in (-1, 0, 1):
                shape = base
                if weight:
                    change = ndimage.binary_erosion if weight < 0 else ndimage.binary_dilation
                    shape = change(base, iterations=3)
                ys, xs = np.flatnonzero(shape.any(axis=1)), np.flatnonzero(shape.any(axis=0))
                if not len(ys):
                    continue
                crop = shape[ys[0]:ys[-1] + 1, xs[0]:xs[-1] + 1]
                names.append(name)
                vectors.append(_embed(crop))
                sizes.append((crop.shape[0] / (em / 4), crop.shape[1] / (em / 4)))
    return names, np.stack(vectors), np.array(sizes)


def name_shape(shape: np.ndarray, spacing: float, least: float = 0.62) -> tuple[str, float] | None:
    """The symbol a loose shape looks like, or None."""
    names, vectors, sizes = _templates()
    size = np.array([shape.shape[0] / spacing, shape.shape[1] / spacing])
    likeness = vectors @ _embed(shape)
    wrong_size = np.abs(np.log(size / sizes)).max(axis=1)
    score = likeness - 0.35 * np.maximum(0, wrong_size - 0.12)
    score[wrong_size > 0.45] = -1
    k = int(np.argmax(score))
    return (names[k], float(score[k])) if score[k] >= least else None


def loose_symbols(clean: np.ndarray, s) -> list[Symbol]:
    """The shapes around a staff that stand alone and look like a symbol."""
    sp = s.spacing
    y0, y1 = max(0, int(s.top - 4 * sp)), min(clean.shape[0], int(s.bottom + 4 * sp))
    region = ndimage.binary_closing(clean[y0:y1, s.left:s.right + 1], structure=np.ones((3, 1)))
    labels, _ = ndimage.label(region, structure=np.ones((3, 3)))
    found = []
    for k, sl in enumerate(ndimage.find_objects(labels), 1):
        h, w = sl[0].stop - sl[0].start, sl[1].stop - sl[1].start
        if not (0.5 * sp <= h <= 9 * sp and 0.5 * sp <= w <= 4.5 * sp):
            continue
        box = (s.left + sl[1].start, y0 + sl[0].start, s.left + sl[1].stop, y0 + sl[0].stop)
        shape = labels[sl] == k
        # half and whole rests: a small solid block hanging from, or lying on, a line
        if 0.35 * sp <= h <= 0.8 * sp and 0.9 * sp <= w <= 1.8 * sp and shape.mean() > 0.85:
            if s.top <= box[1] + h / 2 <= s.bottom:
                found.append(Symbol("rest_bar", box))
            continue
        named = name_shape(shape, sp)
        if named and _in_place(named[0], box, s):
            found.append(Symbol(named[0], box, round(named[1], 2)))
    return found


def _in_place(kind: str, box: tuple[int, int, int, int], s) -> bool:
    """Whether a symbol makes sense where it is: rests and digits sit on the staff, dynamics and fermatas off it."""
    sp, cy = s.spacing, (box[1] + box[3]) / 2
    on_staff = s.top - 0.3 * sp <= cy <= s.bottom + 0.3 * sp
    if kind.startswith("rest") or kind in ("time", "clef_f", "clef_c", "clef_g"):
        return on_staff
    if kind in ("dynamic", "fermata", "trill"):
        return not on_staff
    return True


# ------------------------------------------------------------------------------------------------ clefs and keys

def clef(clean: np.ndarray, s) -> tuple[str | None, int]:
    """The clef of a staff ("G", "F", "C") and the x where it ends."""
    sp = s.spacing
    y0, y1 = max(0, int(s.top - 3 * sp)), min(clean.shape[0], int(s.bottom + 3 * sp))
    # where the bracket and the line that open the system end, at this staff
    first = max(0, int(s.left - 1.5 * sp))
    full = first + np.flatnonzero(clean[s.top:s.bottom + 1, first:int(s.left + 3 * sp)].mean(axis=0) >= 0.9)
    x0 = s.left
    if len(full):
        groups = np.split(full, np.flatnonzero(np.diff(full) > 0.5 * sp) + 1)
        if groups[0][0] <= s.left + 1.2 * sp:
            x0 = int(groups[0][-1]) + 2
    region = clean[y0:y1, x0:int(x0 + 5.0 * sp)]
    region = ndimage.binary_closing(region, structure=np.ones((3, 3)))
    labels, _ = ndimage.label(region, structure=np.ones((3, 3)))
    best = None
    for k, sl in enumerate(ndimage.find_objects(labels), 1):
        h, w = (sl[0].stop - sl[0].start) / sp, (sl[1].stop - sl[1].start) / sp
        top = (y0 + sl[0].start - s.top) / sp  # 0 = first line, 4 = fifth line
        bottom = (y0 + sl[0].stop - s.top) / sp
        if h < 2.2 or w < 1.0 or top > 2.5 or bottom < 2.0:
            continue
        if best is None or sl[1].start < best[1].start:
            best = (labels[sl] == k, sl[1], h, w, top, bottom)
    if best is None:
        return None, x0
    shape, xs, h, w, top, bottom = best
    end = x0 + xs.stop
    if h >= 5.2 and top < -0.3:
        return "G", end
    bar = shape[:, :max(2, int(1.1 * sp))].mean(axis=0).max() if shape.size else 0.0
    if bar > 0.85 and h >= 3.4:
        return "C", end
    if h <= 4.3 and top > -0.7 and bottom <= 4.0:
        return "F", end
    return None, end


def key_signature(clean: np.ndarray, symbols: list[Symbol], s, after: int) -> tuple[int, int]:
    """Sharps (positive) or flats (negative) after the clef, and the x where they end. The accidentals of a key stand
    close together, often touching, so they are counted by the width of their group."""
    sp = s.spacing
    band = clean[max(0, int(s.top - sp)):int(s.bottom + sp), after:int(after + 12 * sp)]
    ink = np.flatnonzero(band.any(axis=0))
    ink = ink[ink > 0.1 * sp] if len(ink) else ink
    if not len(ink) or ink[0] > 1.8 * sp:
        return 0, after
    gaps = np.flatnonzero(np.diff(ink) > 0.55 * sp)
    last = ink[gaps[0]] if len(gaps) else ink[-1]
    x0, x1 = after + int(ink[0]), after + int(last)
    kinds = [q.kind for q in symbols if q.kind in ("flat", "sharp") and x0 - 3 <= q.box[0] <= x1]
    if not kinds:
        return 0, after
    kind = max(set(kinds), key=kinds.count)
    count = max(len(kinds), round((x1 - x0) / sp / (0.95 if kind == "flat" else 1.05)))
    return (min(7, count) if kind == "sharp" else -min(7, count)), x1


# ------------------------------------------------------------------------------------------------ notes

def _oval(width: float, height: float) -> np.ndarray:
    a, b = width / 2, height / 2
    r = int(np.ceil(max(a, b)))
    yy, xx = np.mgrid[-r:r + 1, -r:r + 1].astype(float)
    t = np.deg2rad(-20)  # noteheads lean to the right
    u, v = xx * np.cos(t) + yy * np.sin(t), -xx * np.sin(t) + yy * np.cos(t)
    oval = (u / a) ** 2 + (v / b) ** 2 <= 1
    ys, xs = np.flatnonzero(oval.any(axis=1)), np.flatnonzero(oval.any(axis=0))
    return oval[ys[0]:ys[-1] + 1, xs[0]:xs[-1] + 1]


def _fill_heads(region: np.ndarray, printed: np.ndarray, sp: float) -> tuple[np.ndarray, np.ndarray]:
    """The region with its small holes filled (hollow heads become solid), and the holes filled. The holes are also
    sought on the page as printed: the rim of a head between two lines is erased with them."""
    filled = np.zeros_like(region)
    for picture in (region, printed):
        holes, _ = ndimage.label(~picture)
        for k, sl in enumerate(ndimage.find_objects(holes), 1):
            h, w = (sl[0].stop - sl[0].start) / sp, (sl[1].stop - sl[1].start) / sp
            if h <= 1.0 and 0.15 <= w <= 1.3:
                part = holes[sl] == k
                if part.sum() >= 0.04 * sp * sp:
                    filled[sl] |= part
    # the erased line leaves a slit through the head: closed
    slit = max(3, int(round(0.35 * sp)))
    rim = ndimage.binary_dilation(filled, structure=np.ones((5, 5))) & printed  # and its rim, given back
    return ndimage.binary_closing(region | filled | rim, structure=np.ones((slit, 1))), filled


def _stem(stems: np.ndarray, x0: int, x1: int, y: int, sp: float) -> str | None:
    """"side" when a vertical line starts at the edge of a head, "middle" when it goes through it."""
    h, w = stems.shape
    a, b = max(0, int(y - 1.2 * sp)), min(h, int(y + 1.2 * sp))
    cols = np.flatnonzero(stems[a:b, max(0, int(x0 - 0.35 * sp)):min(w, int(x1 + 0.35 * sp))].any(axis=0))
    if not len(cols):
        return None
    cols = cols + max(0, int(x0 - 0.35 * sp))
    middle, half = (x0 + x1) / 2, (x1 - x0) / 2
    return "side" if np.max(np.abs(cols - middle)) >= 0.55 * half else "middle"


def _ledger_lines(dark: np.ndarray, s, x0: int, x1: int, y: float) -> bool:
    """Off the staff, a note needs its ledger lines between it and the staff; text and marks have none."""
    sp = s.spacing
    off = max((y - s.bottom) / sp, (s.top - y) / sp)
    for n in range(1, int(off + 0.2) + 1):
        line = s.bottom + n * sp if y > s.bottom else s.top - n * sp
        a, b = max(0, int(line - 0.35 * sp)), int(line + 0.35 * sp) + 1
        band = dark[a:b, max(0, int(x0 - 0.15 * sp)):int(x1 + 0.15 * sp)]
        if not band.size or band.mean(axis=1).max() < 0.8:
            return False
    return True


def _ovals(solid: np.ndarray, sp: float) -> list[tuple[int, int, int, int]]:
    """Boxes (x0, x1, y0, y1) of the ovals as big as a head; a chord, a tower of heads, gives one for each."""
    opened = ndimage.binary_opening(solid, structure=_oval(1.0 * sp, 0.72 * sp))
    labels, _ = ndimage.label(opened)
    found = []
    for k, sl in enumerate(ndimage.find_objects(labels), 1):
        h, w = (sl[0].stop - sl[0].start) / sp, (sl[1].stop - sl[1].start) / sp
        if w > 3.2 or w < 0.85 or h < 0.6:
            continue
        shape = labels[sl] == k
        count = max(1, round((h - 0.1) / 1.0))
        for c in range(count):
            a, b = int(c * shape.shape[0] / count), int((c + 1) * shape.shape[0] / count)
            xs = np.flatnonzero(shape[a:b].any(axis=0))
            if not len(xs):
                continue
            x0, x1 = sl[1].start + int(xs[0]), sl[1].start + int(xs[-1]) + 1
            cut = [(x0, x1)] if (x1 - x0) < 2.1 * sp else [(x0, (x0 + x1) // 2), ((x0 + x1) // 2, x1)]  # a second
            found += [(p, q, sl[0].start + a, sl[0].start + b) for p, q in cut]
    return found


def noteheads(clean: np.ndarray, dark: np.ndarray, s, symbols: list[Symbol], start: int, barlines=()) -> list[Head]:
    """The heads on a staff and its ledger lines, from `start` (after the clef and key)."""
    sp = s.spacing
    y0, y1 = max(0, int(s.top - 4.5 * sp)), min(clean.shape[0], int(s.bottom + 4.5 * sp))
    region = ndimage.binary_closing(clean[y0:y1, s.left:s.right + 1], structure=np.ones((3, 1)))
    for x in barlines:
        region[:, max(0, int(x - s.left - 0.35 * sp)):max(0, int(x - s.left + 0.35 * sp))] = False
    for sym in symbols:  # what already has a name is not a note
        if sym.kind not in ("flag", "time"):
            l, t, r, b = sym.box
            region[max(0, t - y0):max(0, b - y0), max(0, l - s.left):max(0, r - s.left)] = False
    stems = _runs(region) >= 2.3 * sp
    solid, holes = _fill_heads(region, dark[y0:y1, s.left:s.right + 1], sp)
    heads: list[Head] = []

    with_heads = clean.copy()
    with_heads[y0:y1, s.left:s.right + 1] |= solid  # a ledger line can cross a hollow head

    def allowed(x0: int, x1: int, y: float) -> bool:
        return s.left + x0 >= start and _ledger_lines(with_heads, s, s.left + x0, s.left + x1, y0 + y)

    for x0, x1, a, b in _ovals(region, sp):  # black ovals: notes only when a stem leaves from their side
        y = (a + b) // 2
        if _stem(stems, x0, x1, y, sp) == "side" and allowed(x0, x1, y):
            heads.append(Head(s.left + (x0 + x1) // 2, y0 + y, "filled"))
    filled = list(heads)
    for x0, x1, a, b in _ovals(solid, sp):  # ovals that only appear when the holes are filled
        x, y = (x0 + x1) // 2, (a + b) // 2
        inside = holes[a:b, x0:x1]
        if inside.mean() <= 0.06 or not allowed(x0, x1, y):
            continue
        hole_x = float(np.flatnonzero(inside.any(axis=0)).mean()) / max(1, x1 - x0)
        if not 0.25 <= hole_x <= 0.75:
            continue  # the hole of a head is in its middle
        # the heads of one stem are all of one kind: a "hollow head" among black ones is the gap between two flags
        if any(abs(s.left + x - o.x) < 1.6 * sp and abs(y0 + y - o.y) < 4.5 * sp for o in filled):
            continue
        kind = "half" if _stem(stems, x0, x1, y, sp) == "side" else "whole"
        if kind == "half" or (x1 - x0) / sp >= 1.15:
            heads.append(Head(s.left + x, y0 + y, kind))
    heads.sort(key=lambda q: (q.x, q.y))
    out: list[Head] = []
    for q in heads:  # one head cut in two by a ledger line
        twin = next((o for o in out if abs(o.x - q.x) < 0.5 * sp and abs(o.y - q.y) < 0.65 * sp), None)
        if twin is None:
            out.append(q)
        else:
            twin.y = (twin.y + q.y) // 2
    return out


# ------------------------------------------------------------------------------------------------ barlines

def system_barlines(candidates: list[list[int]], spacing: float) -> list[int]:
    """The x of the barlines of a system from the vertical lines of each of its staves: those that at least half of
    the staves share. Double bars count once."""
    needed = max(1, int(np.ceil(len(candidates) / 2)))
    xs = sorted((x, k) for k, staff in enumerate(candidates) for x in staff)
    groups: list[list[tuple[int, int]]] = []
    for x, k in xs:
        if groups and x - groups[-1][-1][0] <= 0.4 * spacing:
            groups[-1].append((x, k))
        else:
            groups.append([(x, k)])
    lines = [int(np.median([x for x, _ in g])) for g in groups if len({k for _, k in g}) >= needed]
    out: list[int] = []
    for x in lines:
        if not out or x - out[-1] > 1.5 * spacing:
            out.append(x)
    return out
