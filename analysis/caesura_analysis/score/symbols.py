"""The musical symbols of a page, each one named and understood by what is around it.

1. The staff lines are erased, following each line as it bends.
2. Clef, key and time are read in their own column (score/header.py); notes are sought after it.
3. Loose shapes (accidentals, rests, dynamics, digits, fermatas) are compared with the same symbols drawn with a music
   font (Bravura): the nearest one gives the name, if it also has the right size.
4. Noteheads are ovals one space high. Context decides: a filled head always has a stem at its side; a hollow one
   with a stem is a half note and without it a whole note; slanted strokes across a stem, or over a whole note, are a
   tremolo; beams are set apart first, so their corners are not heads; a head split by a ledger line is one head;
   and every head must look much like the font's head of its kind: tremolo strokes, short beams, rests and flags
   come close, but not that close.
5. An accidental often touches its note, a slur or a ledger line, so it is not alone: it is then sought from each
   head, just left of it, with the head's line through its middle.
6. Barlines cross the whole system: a vertical line on one staff only is a stem.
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
    like: float = 1.0  # likeness with the font's head of its kind
    grace: bool = False  # a small head before a note, that takes no time of the bar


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


# ------------------------------------------------------------------------------------------------ notes

LIKE_BLACK, LIKE_HOLLOW = 0.45, 0.5  # least likeness with the font's head
LIKE_SURE = 0.68  # a head this like the font's is one on any page
BELOW_PAGE = 0.2  # and how far below the usual likeness of the page's black heads a head may be
LIKE_STROKES = 0.58  # and with its tremolo strokes
REACH = 7.0  # spaces above and below a staff where its notes are sought: their ledger lines tell which are its own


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
                # the hole of a head is an oval; a square between two lines and two stems is not
                if part.sum() >= 0.04 * sp * sp and part.mean() <= 0.88:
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


def beams(region: np.ndarray, sp: float, longest: float = 2.6) -> np.ndarray:
    """The thick long strokes, flat or slanted, that join the stems. Each slope is tried by shearing the picture, at
    half size, and keeping what is at least `longest` spaces long and a third of a space thick."""
    h, w = region.shape
    small = region[:h // 2 * 2, :w // 2 * 2].reshape(h // 2, 2, w // 2, 2).mean(axis=(1, 3)) >= 0.5
    half = sp / 2
    long, thick = max(3, int(longest * half)), max(2, int(round(0.32 * half)))
    out = np.zeros_like(small)
    xs = np.arange(small.shape[1])
    pad = int(0.6 * long) + 2
    for slope in (-0.5, -0.36, -0.24, -0.12, 0.0, 0.12, 0.24, 0.36, 0.5):
        # each block of columns as long as a beam is sheared on its own, so the shift stays small
        for phase in (0, long):
            shift = np.round(((xs + phase) % (2 * long) - long) * slope).astype(int)
            reach = int(np.abs(shift).max()) + pad
            tall = np.zeros((small.shape[0] + 2 * reach, small.shape[1]), np.uint8)
            rows = np.arange(small.shape[0])[:, None]
            tall[rows + reach + shift[None, :], xs[None, :]] = small
            kept = ndimage.minimum_filter1d(ndimage.minimum_filter1d(tall, long, axis=1), thick, axis=0)
            kept = ndimage.maximum_filter1d(ndimage.maximum_filter1d(kept, long, axis=1, origin=-1 if long % 2 == 0 else 0),
                                            thick, axis=0, origin=-1 if thick % 2 == 0 else 0)
            out |= kept[rows + reach + shift[None, :], xs[None, :]] > 0
    full = np.zeros_like(region)
    full[:h // 2 * 2, :w // 2 * 2] = np.repeat(np.repeat(out, 2, axis=0), 2, axis=1)
    return ndimage.binary_dilation(full, structure=np.ones((5, 3))) & region


_STROKES = {1: 0xE220, 2: 0xE221, 3: 0xE222, 4: 0xE223}


def _parallel(box: np.ndarray, count: int, sp: float) -> bool:
    """Whether a picture is `count` thin slanted strokes with white between them (the heads of a chord are twice as
    thick, and touch)."""
    h, w = box.shape
    xs = np.arange(w)
    xs = xs[(np.abs(xs - w / 2) > 0.14 * sp) & (xs > 0.12 * w) & (xs < 0.88 * w)]  # not the stem, nor the tips
    if not len(xs):
        return False

    def profile(slope: float) -> np.ndarray:
        rows = np.arange(h)[:, None] - np.round((xs - w / 2) * slope).astype(int)[None, :]
        inside = (rows >= 0) & (rows < h)
        ink = np.where(inside, box[np.clip(rows, 0, h - 1), xs[None, :]], False)
        return ink.sum(axis=1) / np.maximum(1, inside.sum(axis=1))

    if count == 1 and profile(0.0).max() >= 0.75:
        return False  # flat: a ledger line or a beam
    for slope in (0.35, 0.45, 0.55, 0.65, 0.75, 0.85):
        line = profile(slope)
        dark = np.flatnonzero(line >= 0.6)
        if not len(dark):
            continue
        strokes = np.split(dark, np.flatnonzero(np.diff(dark) > 1) + 1)
        strokes = [g for g in strokes if len(g) >= 0.15 * sp]
        gaps = [line[a[-1] + 1:b[0]].min() for a, b in zip(strokes, strokes[1:])]
        if len(strokes) == count and all(len(g) <= 0.72 * sp for g in strokes) and all(g <= 0.5 for g in gaps):
            return True
    return False


def tremolos(clean: np.ndarray, s, heads: list[Head], symbols: list[Symbol]) -> list[Symbol]:
    """The slanted strokes of the tremolos, sought only where they can be: across the stem of a note, or above or
    below a whole note."""
    from caesura_analysis.score.header import _picture

    sp = s.spacing
    y0, y1 = max(0, int(s.top - 6 * sp)), min(clean.shape[0], int(s.bottom + 6 * sp))
    region = clean[y0:y1, s.left:s.right + 1]
    stems = _runs(region) >= 2.3 * sp
    free = region & ~beams(region, sp)
    for q in symbols:
        if q.score >= 0.75 or q.kind in ("flat", "sharp", "natural"):
            free[max(0, q.box[1] - y0):max(0, q.box[3] - y0), max(0, q.box[0] - s.left):max(0, q.box[2] - s.left)] = False
    soft = ndimage.gaussian_filter(free.astype(np.float32), 0.08 * sp)
    bare = free.copy()  # without the heads: one stroke alone is easily taken for a note of a chord
    for n in heads:
        x, y = n.x - s.left, n.y - y0
        bare[max(0, int(y - 0.55 * sp)):int(y + 0.55 * sp), max(0, int(x - 0.8 * sp)):int(x + 0.8 * sp)] = False
    bare_soft = ndimage.gaussian_filter(bare.astype(np.float32), 0.08 * sp)
    found: list[Symbol] = []
    for n in heads:
        hx, hy = n.x - s.left, n.y - y0
        if n.kind == "whole":
            lines = [(hx, hy - int(5 * sp), hy - int(0.7 * sp)), (hx, hy + int(0.7 * sp), hy + int(5 * sp))]
        else:
            lines = []
            for side in (-1, 1):
                c0 = int(hx + side * 0.62 * sp - 0.3 * sp)
                band = stems[max(0, int(hy - 5 * sp)):int(hy + 5 * sp), max(0, c0):c0 + int(0.6 * sp) + 1]
                if band.any() and band.any(axis=1).sum() >= 2.3 * sp:
                    x = max(0, c0) + int(np.argmax(band.sum(axis=0)))
                    ys = max(0, int(hy - 5 * sp)) + np.flatnonzero(band.any(axis=1))
                    up, down = hy - ys[0], ys[-1] - hy
                    lines.append((x, int(ys[0]), int(hy - 0.5 * sp)) if up > down else (x, int(hy + 0.5 * sp), int(ys[-1])))
            lines.append((hx, int(hy - 2.2 * sp), int(hy + 2.2 * sp)))  # or this "head" is itself a group of strokes
        best = (0.0, 0, (0, 0, 0, 0))
        for k, (x, a, b) in enumerate(lines):
            itself = n.kind != "whole" and k == len(lines) - 1
            for count, code in _STROKES.items():
                if itself and count < 3:
                    continue
                for size in (round(sp * 0.95), round(sp * 1.1)):
                    picture, _ = _picture((code,), max(6, int(size)))
                    h, w = picture.shape
                    if b - a < h * 0.75:
                        continue
                    left = int(x - w / 2 - 0.25 * sp)
                    top, bottom = max(0, a - int(0.2 * sp)), min(soft.shape[0], b + int(0.2 * sp))
                    piece = (soft if count > 2 else bare_soft)[top:bottom, max(0, left):left + w + int(0.5 * sp)]
                    if piece.shape[0] < h or piece.shape[1] < w:
                        continue
                    windows = np.lib.stride_tricks.sliding_window_view(piece, (h, w))
                    t = picture - picture.mean()
                    mean = windows.mean(axis=(2, 3))
                    power = np.sqrt(np.maximum((windows ** 2).sum(axis=(2, 3)) - mean ** 2 * h * w, 1e-6))
                    score = np.einsum("ijkl,kl->ij", windows, t) / (power * np.linalg.norm(t) + 1e-6)
                    i, j = np.unravel_index(int(np.argmax(score)), score.shape)
                    # a single stroke looks like many things: it has to be clearer
                    value = float(score[i, j]) - {1: 0.08, 2: 0.04}.get(count, 0.0)
                    if value > best[0]:
                        shape = free if count > 2 else bare
                        c0 = max(0, left) + int(j)
                        if not _parallel(shape[top + int(i):top + int(i) + h, c0:c0 + w], count, sp):
                            continue
                        row = bare[top + int(i):top + int(i) + h]
                        arm = max(2, int(0.3 * sp))
                        if count < 3 and not (row[:, max(0, x - 2 * arm):max(0, x - arm // 2)].any(axis=0).mean() > 0.7
                                              and row[:, x + arm // 2:x + 2 * arm].any(axis=0).mean() > 0.7):
                            continue  # it has to cross the stem: the short beam of a dotted figure does not
                        x0, t0 = s.left + max(0, left) + int(j), y0 + top + int(i)
                        best = (value, count, (x0, t0, x0 + w, t0 + h))
        if best[0] >= LIKE_STROKES and not any(abs(q.cx - (best[2][0] + best[2][2]) / 2) < sp
                                               and abs(q.cy - (best[2][1] + best[2][3]) / 2) < sp for q in found):
            found.append(Symbol(f"tremolo_{best[1]}", best[2], round(best[0], 2)))
    return found


_HEADS = {"filled": 0xE0A4, "half": 0xE0A3, "whole": 0xE0A2}


def _like_head(patch_of, x: float, y: float, kind: str, sp: float) -> float:
    """Likeness of the picture around (x, y) with the font's head of a kind."""
    from caesura_analysis.score.header import _picture

    best = 0.0
    for size in (int(round(sp * 0.95)), int(round(sp * 1.08))):
        picture, _ = _picture((_HEADS[kind],), max(6, size))
        h, w = picture.shape
        t = picture - picture.mean()
        reach = max(1, int(0.2 * sp))
        piece = patch_of(int(y - h / 2) - reach, int(x - w / 2) - reach, h + 2 * reach, w + 2 * reach)
        windows = np.lib.stride_tricks.sliding_window_view(piece, (h, w))
        mean = windows.mean(axis=(2, 3))
        power = np.sqrt(np.maximum((windows ** 2).sum(axis=(2, 3)) - mean ** 2 * h * w, 1e-6))
        best = max(best, float((np.einsum("ijkl,kl->ij", windows, t) / (power * np.linalg.norm(t) + 1e-6)).max()))
    return best


_ACCIDENTALS = {"flat": 0xE260, "natural": 0xE261, "sharp": 0xE262}
LIKE_ACCIDENTAL = 0.65  # least likeness with the font's accidental


def accidentals(clean: np.ndarray, s, heads: list[Head], known: list[Symbol]) -> list[Symbol]:
    """The accidentals before the heads that were not found standing alone: one often touches its note, a slur, a
    beam or a ledger line. Each is sought where it has to be: just left of a head, with the head's line through its
    middle (through the belly of a flat)."""
    from caesura_analysis.score.header import _picture

    sp = s.spacing
    y0, y1 = max(0, int(s.top - (REACH + 3) * sp)), min(clean.shape[0], int(s.bottom + (REACH + 3) * sp))
    region = ndimage.binary_closing(clean[y0:y1, s.left:s.right + 1], structure=np.ones((3, 1)))
    for n in heads:  # a neighbour's head is no accidental
        region[max(0, int(n.y - y0 - 0.45 * sp)):int(n.y - y0 + 0.45 * sp),
               max(0, int(n.x - s.left - 0.55 * sp)):int(n.x - s.left + 0.55 * sp)] = False
    ink = ndimage.gaussian_filter(region.astype(np.float32), 0.08 * sp)
    glyphs = []
    for kind, code in _ACCIDENTALS.items():
        for k in (0.95, 1.05):
            picture, origin = _picture((code,), max(6, int(round(sp * k))))
            rows, cols = np.flatnonzero((picture > 0.3).any(axis=1)), np.flatnonzero((picture > 0.3).any(axis=0))
            t = picture - picture.mean()
            glyphs.append((kind, t, np.linalg.norm(t), origin, (cols[0], rows[0], cols[-1] + 1, rows[-1] + 1)))
    found: list[Symbol] = []
    for n in heads:
        if any(q.kind in ALTERATIONS and 0 < n.x - q.box[2] <= 2.4 * sp and abs(mark_height(q) - n.y) <= 0.6 * sp
               for q in known + found):
            continue
        best = (LIKE_ACCIDENTAL, "", (0, 0, 0, 0))
        for kind, t, norm, origin, (c0, r0, c1, r1) in glyphs:
            h, w = t.shape
            reach = max(1, int(0.25 * sp))
            top = int(n.y - y0) - origin - reach
            # the right edge of its ink between 2.4 and 0.45 spaces left of the head's middle
            left = int(n.x - s.left - 2.4 * sp) - c1
            right = int(n.x - s.left - 0.45 * sp) - c1
            if top < 0 or left < 0 or top + h + 2 * reach > ink.shape[0] or right <= left:
                continue
            piece = ink[top:top + h + 2 * reach, left:right + w]
            windows = np.lib.stride_tricks.sliding_window_view(piece, (h, w))
            mean = windows.mean(axis=(2, 3))
            power = np.sqrt(np.maximum((windows ** 2).sum(axis=(2, 3)) - mean ** 2 * h * w, 1e-6))
            score = np.einsum("ijkl,kl->ij", windows, t) / (power * norm + 1e-6)
            i, j = np.unravel_index(int(np.argmax(score)), score.shape)
            if score[i, j] > best[0]:
                x, y = s.left + left + int(j), y0 + top + int(i)
                best = (float(score[i, j]), kind, (int(x + c0), int(y + r0), int(x + c1), int(y + r1)))
        if best[1]:
            found.append(Symbol(best[1], best[2], round(best[0], 2)))
    return found


ALTERATIONS = ("flat", "natural", "sharp", "double_sharp")


def keep_likely(staves) -> None:
    """Each engraving draws its heads its own way, so how much a head must look like the font's is measured on the page:
    tremolo strokes, short beams, rests and flags come close to a head, but less than the page's own heads do."""
    likes = sorted(n.like for s in staves for n in s.noteheads if n.kind == "filled")
    if len(likes) < 30:
        return
    usual = likes[len(likes) // 2]
    black = min(LIKE_SURE, max(LIKE_BLACK, usual - BELOW_PAGE))
    hollow = max(LIKE_HOLLOW, black - 0.07)
    for s in staves:
        s.noteheads = [n for n in s.noteheads if n.like >= (black if n.kind == "filled" else hollow)]


def mark_height(q: Symbol) -> float:
    """The line or space an accidental stands on: a flat's is in its belly, low in its box."""
    return q.box[1] + (0.72 if q.kind == "flat" else 0.5) * (q.box[3] - q.box[1])




def _without_ledgers(region: np.ndarray, s, y0: int) -> np.ndarray:
    """The picture around a staff without its ledger lines: what is thin and lies where a ledger line has to be (a
    whole number of spaces above or below the staff). A head on a ledger line then looks like a head."""
    sp = s.spacing
    out = region.copy()
    runs = _runs(region)
    thin = max(2, int(round(0.3 * sp)))
    reach = max(1, int(round(0.15 * sp)))
    for k in range(1, int(REACH) + 1):
        for line in (s.top - k * sp, s.bottom + k * sp):
            r = int(round(line - y0))
            a, b = max(0, r - reach), min(out.shape[0], r + reach + 1)
            if b > a:
                out[a:b] &= ~(runs[a:b] <= thin)
    return out


def noteheads(clean: np.ndarray, dark: np.ndarray, s, symbols: list[Symbol], start: int, barlines=()) -> list[Head]:
    """The heads on a staff and its ledger lines, from `start` (after the clef and key)."""
    sp = s.spacing
    y0, y1 = max(0, int(s.top - REACH * sp)), min(clean.shape[0], int(s.bottom + REACH * sp))
    region = ndimage.binary_closing(clean[y0:y1, s.left:s.right + 1], structure=np.ones((3, 1)))
    for x in barlines:
        region[:, max(0, int(x - s.left - 0.35 * sp)):max(0, int(x - s.left + 0.35 * sp))] = False
    for sym in symbols:  # what already has a name is not a note
        if sym.kind not in ("flag", "time"):
            l, t, r, b = sym.box
            region[max(0, t - y0):max(0, b - y0), max(0, l - s.left):max(0, r - s.left)] = False
    stems = _runs(region) >= 2.3 * sp
    region &= ~beams(region, sp)
    region = _without_ledgers(region, s, y0)  # a head on a ledger line then looks like a head
    solid, holes = _fill_heads(region, dark[y0:y1, s.left:s.right + 1], sp)
    heads: list[Head] = []

    # the heads as they look: hollow ones with their rim given back and their hole open
    looks = ndimage.gaussian_filter((solid & ~holes).astype(np.float32), 0.08 * sp)

    def patch_of(top: int, left: int, height: int, width: int) -> np.ndarray:
        out = np.zeros((height, width), np.float32)
        a, b = max(0, top), min(looks.shape[0], top + height)
        c, d = max(0, left), min(looks.shape[1], left + width)
        if b > a and d > c:
            out[a - top:b - top, c - left:d - left] = looks[a:b, c:d]
        return out

    with_heads = clean.copy()
    with_heads[y0:y1, s.left:s.right + 1] |= solid  # a ledger line can cross a hollow head

    def allowed(x0: int, x1: int, y: float) -> bool:
        return s.left + x0 >= start and _ledger_lines(with_heads, s, s.left + x0, s.left + x1, y0 + y)

    for x0, x1, a, b in _ovals(region, sp):  # black ovals: notes only when a stem leaves from their side
        y = (a + b) // 2
        if _stem(stems, x0, x1, y, sp) == "side" and allowed(x0, x1, y):
            like = _like_head(patch_of, (x0 + x1) / 2, y, "filled", sp)
            if like >= LIKE_BLACK:
                heads.append(Head(s.left + (x0 + x1) // 2, y0 + y, "filled", round(like, 3)))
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
            like = _like_head(patch_of, x, y, kind, sp)
            if like >= LIKE_HOLLOW:
                heads.append(Head(s.left + x, y0 + y, kind, round(like, 3)))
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
