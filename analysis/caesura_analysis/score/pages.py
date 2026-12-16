"""Pages of a scanned score: rendering (cached) and telling music pages (with staves) from text pages."""

from __future__ import annotations

import hashlib
import os
import sys
from functools import lru_cache
from pathlib import Path

import numpy as np
import pymupdf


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


def render(pdf: str, page: int, dpi: int = 300) -> Path:
    """A page (0-based) as a grey PNG, cached."""
    out = cache_dir() / file_key(pdf) / f"p{page:04d}-{dpi}.png"
    if not out.exists():
        out.parent.mkdir(parents=True, exist_ok=True)
        with pymupdf.open(pdf) as d:
            d[page].get_pixmap(dpi=dpi, colorspace=pymupdf.csGRAY).save(out)
    return out


def page_count(pdf: str) -> int:
    with pymupdf.open(pdf) as d:
        return d.page_count


def staff_rows(pdf: str, page: int) -> int:
    """How many pixel rows look like staff lines (long dark horizontal runs) at 60 dpi."""
    with pymupdf.open(pdf) as d:
        pix = d[page].get_pixmap(dpi=60, colorspace=pymupdf.csGRAY)
    img = np.frombuffer(pix.samples, np.uint8).reshape(pix.height, pix.width)
    dark = img < 140
    margin = pix.width // 10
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
    with pymupdf.open(pdf) as d:
        pix = d[page].get_pixmap(dpi=150, colorspace=pymupdf.csGRAY)
    img = np.frombuffer(pix.samples, np.uint8).reshape(pix.height, pix.width)
    dark = img < 150
    thin = dark & (_runs(dark) <= 4)  # what is as thin as a line: beams and noteheads do not count
    margin = pix.width // 12
    either = thin.copy()
    either[:-1] |= thin[1:]  # a line a little tilted is spread over two rows
    row_fill = np.maximum(dark[:, margin:-margin].mean(axis=1), either[:, margin:-margin].mean(axis=1))
    rows = np.flatnonzero(row_fill > 0.42)
    # merge adjacent pixel rows into lines (a line is 1-3 px thick)
    groups = np.split(rows, np.flatnonzero(np.diff(rows) > 2) + 1) if len(rows) else []
    lines = [int(round(float(np.average(g, weights=row_fill[g])))) for g in groups]
    tops: list[tuple[int, int]] = []  # first and fifth line of each staff
    i = 0
    while i + 4 < len(lines):
        gaps = np.diff(lines[i:i + 5])
        if gaps.max() <= 1.5 * gaps.min() + 2 and gaps.min() >= 3:
            tops.append((lines[i], lines[i + 4]))
            i += 5
        else:
            i += 1
    if tops:
        tops += _hidden_staves(row_fill, tops)
    found: list[Staff] = []
    scale = dpi / 150
    for top, bottom in sorted(tops):
        ys = [round(top + k * (bottom - top) / 4) for k in range(5)]
        near = np.stack([dark[max(0, y - 2):y + 3].any(axis=0) for y in ys])
        span = _longest_span(near.mean(axis=0) >= 0.8, gap=12)
        if span and span[1] - span[0] > pix.width * 0.25:
            found.append(Staff(int(top * scale), int(bottom * scale), int(span[0] * scale), int(span[1] * scale)))
    return found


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
