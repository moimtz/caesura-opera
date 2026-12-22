"""Pages of a scanned score: rendering (cached) and telling music pages (with staves) from text pages."""

from __future__ import annotations

import hashlib
import os
import sys
from functools import lru_cache
from pathlib import Path

import numpy as np
import pymupdf
from scipy import ndimage
from PIL import Image


def cache_dir() -> Path:
    if os.environ.get("CAESURA_CACHE_DIR"):
        return Path(os.environ["CAESURA_CACHE_DIR"]) / "score"
    base = os.environ.get("LOCALAPPDATA") if sys.platform == "win32" else None
    return Path(base or Path.home() / ".cache") / "caesura-opera" / "cache" / "score"


@lru_cache(maxsize=8)
def file_key(pdf: str) -> str:
    h = hashlib.sha1()
    with open(pdf, "rb") as f:
        while block := f.read(1 << 20):
            h.update(block)
    return h.hexdigest()[:16]


@lru_cache(maxsize=4096)
def tilt(pdf: str, page: int) -> float:
    """How many degrees a scanned page leans: the turn that makes its rows of ink sharpest. 0 when it is straight."""
    out = cache_dir() / file_key(pdf) / f"p{page:04d}-tilt.txt"
    if out.exists():
        return float(out.read_text())
    with pymupdf.open(pdf) as d:
        pix = d[page].get_pixmap(dpi=100, colorspace=pymupdf.csGRAY)
    dark = np.frombuffer(pix.samples, np.uint8).reshape(pix.height, pix.width) < 150
    ys, xs = np.nonzero(dark)
    best, angle = 0.0, 0.0
    if len(ys) > 500:
        for degrees in np.arange(-2.0, 2.001, 0.05):
            rows = np.round(ys + np.tan(np.deg2rad(degrees)) * (xs - pix.width / 2)).astype(int) + 80
            profile = np.bincount(np.clip(rows, 0, pix.height + 160), minlength=pix.height + 161).astype(float)
            sharp = float((np.diff(profile) ** 2).sum())
            if sharp > best * (1.02 if abs(degrees) > abs(angle) else 1.0):
                best, angle = sharp, float(degrees)
    angle = round(angle, 2) if abs(angle) >= 0.09 else 0.0
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(str(angle))
    return angle


def mark(pdf: str, page: int) -> str:
    """What tells the cached files of a straightened page from those of the page as scanned."""
    return "-straight" if tilt(pdf, page) else ""


def picture(pdf: str, page: int, dpi: int) -> Image.Image:
    """A page (0-based) in greys, straightened."""
    with pymupdf.open(pdf) as d:
        pix = d[page].get_pixmap(dpi=dpi, colorspace=pymupdf.csGRAY)
    img = Image.frombytes("L", (pix.width, pix.height), pix.samples)
    angle = tilt(pdf, page)
    return img.rotate(-angle, resample=Image.BICUBIC, fillcolor=255) if angle else img


def render(pdf: str, page: int, dpi: int = 300) -> Path:
    """A page (0-based) as a grey PNG, straightened and cached."""
    out = cache_dir() / file_key(pdf) / f"p{page:04d}-{dpi}{mark(pdf, page)}.png"
    if not out.exists():
        out.parent.mkdir(parents=True, exist_ok=True)
        half = out.with_name(f"{out.stem}-{os.getpid()}.part")  # never seen half written by the app
        picture(pdf, page, dpi).save(half, format="PNG")
        half.replace(out)
    return out


def page_count(pdf: str) -> int:
    with pymupdf.open(pdf) as d:
        return d.page_count


def staff_rows(pdf: str, page: int) -> int:
    """How many pixel rows look like staff lines (long dark horizontal runs) at 60 dpi."""
    dark = np.asarray(picture(pdf, page, 60)) < 140
    margin = dark.shape[1] // 10
    return int(np.sum(dark[:, margin:-margin].mean(axis=1) > 0.55))


def is_music(pdf: str, page: int) -> bool:
    """A page with staves (a system has 5 lines; a page of full score has dozens)."""
    return staff_rows(pdf, page) >= 10


from dataclasses import dataclass  # noqa: E402


@dataclass
class Staff:
    top: int  # first line, pixels at the asked dpi
    bottom: int  # fifth line
    left: int
    right: int

    @property
    def spacing(self) -> float:
        return (self.bottom - self.top) / 4


def _runs(dark: np.ndarray) -> np.ndarray:
    """For each dark pixel, the height of the vertical dark run it belongs to."""
    h, w = dark.shape
    up = np.zeros((h, w), np.int32)
    down = np.zeros((h, w), np.int32)
    for y in range(h):
        up[y] = np.where(dark[y], (up[y - 1] if y else 0) + 1, 0)
    for y in range(h - 1, -1, -1):
        down[y] = np.where(dark[y], (down[y + 1] if y < h - 1 else 0) + 1, 0)
    return np.where(dark, up + down - 1, 0)


def _longest_span(filled: np.ndarray, gap: int) -> tuple[int, int] | None:
    """Start and end of the longest stretch of filled columns, forgiving short gaps. The text at the left of a
    staff (its label) is another, shorter, stretch."""
    cols = np.flatnonzero(filled)
    if not len(cols):
        return None
    groups = np.split(cols, np.flatnonzero(np.diff(cols) > gap) + 1)
    best = max(groups, key=lambda g: g[-1] - g[0])
    return int(best[0]), int(best[-1])


def staves(pdf: str, page: int, dpi: int = 300) -> list[Staff]:
    """The staves of a page: groups of five long horizontal lines, top to bottom (coordinates at `dpi`)."""
    img = np.asarray(picture(pdf, page, 150))
    height, width = img.shape
    dark = img < 150
    thin = dark & (_runs(dark) <= 4)  # what is as thin as a line: beams and noteheads do not count
    margin = width // 12
    either = thin.copy()
    either[:-1] |= thin[1:]  # a line a little tilted is spread over two rows
    row_fill = np.maximum(dark[:, margin:-margin].mean(axis=1), either[:, margin:-margin].mean(axis=1))
    rows = np.flatnonzero(row_fill > 0.42)
    # merge adjacent pixel rows into lines (a line is 1-3 px thick)
    groups = np.split(rows, np.flatnonzero(np.diff(rows) > 2) + 1) if len(rows) else []
    thin_fill = either[:, margin:-margin].mean(axis=1)

    def staff_tops(groups: list[np.ndarray]) -> list[tuple[int, int]]:
        """First and fifth line of each staff, from the bands of rows that are lines."""
        lines = [int(round(float(np.average(g, weights=row_fill[g])))) for g in groups]

        def even(i: int) -> bool:
            gaps = np.diff(lines[i:i + 5])
            return len(gaps) == 4 and gaps.max() <= 1.5 * gaps.min() + 2 and gaps.min() >= 3

        def thin(i: int) -> float:
            """How much the five lines from i are as thin as staff lines (a beam along a line is thick)."""
            return min(float(thin_fill[max(0, y - 1):y + 2].max()) for y in lines[i:i + 5])
        found: list[tuple[int, int]] = []
        i = 0
        while i + 4 < len(lines):
            if even(i):
                if i + 5 < len(lines) and even(i + 1) and thin(i + 1) > thin(i) + 0.1:
                    i += 1  # the first of the five was a beam over the staff
                found.append((lines[i], lines[i + 4]))
                i += 5
            else:
                i += 1
        return found

    tops = staff_tops(groups)
    gaps = np.diff([float(np.mean(g)) for g in groups if len(g) <= 4]) if groups else np.zeros(0)
    gaps = gaps[gaps < 20]
    if len(gaps) >= 8:  # staves whose lines the notes ran together, found again with those lines cut apart
        step = float(np.median(gaps))
        more = staff_tops([part for g in groups for part in _split_lines(g, row_fill, step)])
        tops += [(a, b) for a, b in more if not any(a <= d + 2 and b >= c - 2 for c, d in tops)]
        tops.sort()
    if tops:
        tops += _hidden_staves(row_fill, tops)
        tops = _even(tops, thin_fill, row_fill)
    found: list[Staff] = []
    scale = dpi / 150
    for top, bottom in sorted(tops):
        ys = [round(top + k * (bottom - top) / 4) for k in range(5)]
        near = np.stack([dark[max(0, y - 2):y + 3].any(axis=0) for y in ys])
        span = _longest_span(near.mean(axis=0) >= 0.8, gap=12)
        if span and span[1] - span[0] > width * 0.25:
            found.append(Staff(int(top * scale), int(bottom * scale), int(span[0] * scale), int(span[1] * scale)))
    return found


def _split_lines(rows: np.ndarray, fill: np.ndarray, step: float) -> list[np.ndarray]:
    """A band of rows as tall as the space between two lines (`step`, the page's own) is two lines run together by the
    notes between them: it is cut where it is least filled, when that dips well below the lines on both sides and the
    two parts stand a space apart."""
    if len(rows) < 5 or rows[-1] - rows[0] < 0.8 * step:
        return [rows]
    k = min(range(1, len(rows) - 1), key=lambda i: fill[rows[i]])
    low, left, right = fill[rows[k]], fill[rows[:k]].max(), fill[rows[k + 1:]].max()
    a, b = rows[:k], rows[k + 1:]
    centre = lambda g: float(np.average(g, weights=fill[g]))  # noqa: E731
    if low > 0.8 * min(left, right) or abs(centre(b) - centre(a) - step) > 0.3 * step:
        return [rows]
    return [a, b]


def exact(s: Staff, dark: np.ndarray) -> Staff:
    """The staff with its first and fifth lines where they are on the page at full size: they are found at half size, where a
    pixel is two, and a small staff has only five or six pixels from a line to a space."""
    sp = s.spacing
    reach = max(3, int(0.35 * sp))
    left, right = s.left + (s.right - s.left) // 10, s.right - (s.right - s.left) // 10
    found = []
    for k in (0, 4):
        y = int(round(s.top + k * sp))
        ys = np.arange(max(0, y - reach), min(dark.shape[0], y + reach + 1))
        fill = dark[ys, left:right].mean(axis=1)
        line = fill >= 0.5 * fill.max()
        if fill.max() < 0.3 or not line.any():
            return s
        found.append(float(np.average(ys[line], weights=fill[line])))
    top, bottom = int(round(found[0])), int(round(found[1]))
    return Staff(top, bottom, s.left, s.right) if abs((bottom - top) / 4 - sp) < 0.15 * sp else s


def _even(tops: list[tuple[int, int]], thin_fill: np.ndarray, row_fill: np.ndarray) -> list[tuple[int, int]]:
    """The staves of a page have one size. One wider or narrower took a beam for a line, or lost one: its five lines are
    laid again with the page's own spacing where they are fullest (thin and dark both count: a beam along a line hides how
    thin it is)."""
    if len(tops) < 3:
        return tops
    size = float(np.median([b - t for t, b in tops]))
    out = []
    for top, bottom in tops:
        if abs((bottom - top) - size) <= 1.5:
            out.append((top, bottom))
            continue
        best, at = (-1.0, -1.0), top
        for t in range(int(top - 0.5 * size), int(top + 0.5 * size) + 1):
            rows = [round(t + k * size / 4) for k in range(5)]
            if rows[0] < 1 or rows[-1] + 2 > len(thin_fill):
                continue
            if any(t <= b + 2 and rows[-1] >= a - 2 for a, b in tops if (a, b) != (top, bottom)):
                continue  # on the lines of another staff
            fill = [float(thin_fill[y - 1:y + 2].max()) for y in rows]
            dark = [float(row_fill[y - 1:y + 2].max()) for y in rows]
            exact = float(sum(thin_fill[y] + row_fill[y] for y in rows))  # a tie: the lines fall on the rows themselves
            if min(dark) > 0.3 and (sum(fill) + sum(dark), exact) > best:
                best, at = (sum(fill) + sum(dark), exact), t
        out.append((at, int(round(at + size))) if best[0] >= 0 else (top, bottom))
    return out


def _hidden_staves(row_fill: np.ndarray, known: list[tuple[int, int]]) -> list[tuple[int, int]]:
    """Staves whose lines are half covered by beams: places between the known staves where five lines with the
    page's own spacing fit, though each line alone is weak."""
    size = float(np.median([b - t for t, b in known]))
    found = []
    free = sorted(known)
    for (_, above), (below, _) in zip(free, free[1:]):
        best, best_top = 0.0, None
        for top in range(int(above + size * 0.5), int(below - size * 1.5)):
            fills = [row_fill[max(0, round(top + k * size / 4) - 1):round(top + k * size / 4) + 2].max() for k in range(5)]
            between = [row_fill[round(top + (k + 0.5) * size / 4)] for k in range(4)]
            score = float(np.mean(fills) - np.mean(between))
            if min(fills) > 0.22 and np.mean(fills) > 0.35 and score > best:
                best, best_top = score, top
        if best_top is not None and best > 0.2:
            found.append((best_top, int(round(best_top + size))))
    return found


BEND_STEP = 64  # pixels: a staff's lines are followed in stretches this wide


def bends(staves: list[Staff], dark: np.ndarray) -> list[np.ndarray]:
    """How far each staff's lines are from where its first and fifth lines were measured, at every x (in pixels, down is
    positive). A page that was not flat on the scanner bends its staves by most of a space from one end to the other.
    In each stretch the five lines are laid where they gather most ink; a stretch with no clear lines (a brace, text)
    takes its neighbours' shift."""
    width = dark.shape[1]
    out = []
    for s in staves:
        sp = (s.bottom - s.top) / 4
        reach = max(2, int(0.8 * sp))
        centres, shifts = [], []
        for x0 in range(max(0, s.left), min(width, s.right) - BEND_STEP // 2, BEND_STEP):
            a, b = int(s.top - reach - 2), int(s.bottom + reach + 3)
            if a < 0 or b > dark.shape[0]:
                continue
            # the rows' ink, softened, is read between rows: a shift of a quarter of a pixel counts
            fill = ndimage.gaussian_filter1d(dark[a:b, x0:x0 + BEND_STEP].mean(axis=1).astype(np.float32), 1.0)
            ds = np.arange(-reach, reach + 0.01, 0.25)
            lines = np.array([s.top + k * sp for k in range(5)]) - a
            values = np.interp(lines[None, :] + ds[:, None], np.arange(len(fill)), fill).mean(axis=1)
            k = int(np.argmax(values))
            best, at = float(values[k]), float(ds[k])
            if best >= 0.4:
                centres.append(x0 + BEND_STEP / 2)
                shifts.append(at)
        if len(shifts) < 3:
            out.append(np.zeros(width, np.float32))
            continue
        # a stretch full of beams can pull its lines a space off: each shift is checked against its neighbours
        kept = np.array(shifts, np.float32)
        smooth = np.array([np.median(kept[max(0, k - 2):k + 3]) for k in range(len(kept))], np.float32)
        out.append(np.interp(np.arange(width), centres, smooth).astype(np.float32))
    return out


def straighten(picture: np.ndarray, staves: list[Staff], shifts: list[np.ndarray]) -> np.ndarray:
    """The page with its staff lines made straight: each column moved up or down by the bend of the staves around it,
    and between two staves by a mix of both."""
    if not staves or not any(np.abs(s).max() >= 1 for s in shifts):
        return picture
    h, w = picture.shape
    middles = np.array([(s.top + s.bottom) / 2 for s in staves], np.float32)
    table = np.stack(shifts)  # staff, x
    rows = np.arange(h, dtype=np.float32)
    k = np.clip(np.searchsorted(middles, rows) - 1, 0, len(staves) - 1)
    k2 = np.clip(k + 1, 0, len(staves) - 1)
    span = np.maximum(middles[k2] - middles[k], 1)
    t = np.clip((rows - middles[k]) / span, 0, 1)[:, None]
    field = (1 - t) * table[k] + t * table[k2]  # rows, x
    source = np.clip(np.round(rows[:, None] + field).astype(np.int32), 0, h - 1)
    return picture[source, np.arange(w)[None, :]]
