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


def staves(pdf: str, page: int, dpi: int = 300) -> list[Staff]:
    """The staves of a page: groups of five long horizontal lines, top to bottom (coordinates at `dpi`)."""
    with pymupdf.open(pdf) as d:
        pix = d[page].get_pixmap(dpi=150, colorspace=pymupdf.csGRAY)
    img = np.frombuffer(pix.samples, np.uint8).reshape(pix.height, pix.width)
    dark = img < 150
    margin = pix.width // 12
    row_fill = dark[:, margin:-margin].mean(axis=1)
    rows = np.flatnonzero(row_fill > 0.45)
    # merge adjacent pixel rows into lines (a line is 1-3 px thick)
    lines: list[int] = []
    for r in rows:
        if lines and r - lines[-1] <= 2:
            lines[-1] = r
        else:
            lines.append(int(r))
    found: list[Staff] = []
    i = 0
    while i + 4 < len(lines):
        group = lines[i:i + 5]
        gaps = np.diff(group)
        if gaps.max() <= 1.5 * gaps.min() + 2 and gaps.min() >= 3:
            on_lines = dark[[y for g in group for y in (g - 1, g) if y >= 0]]  # the five lines only (1-2 px each)
            cols = np.flatnonzero(on_lines.reshape(5, -1, on_lines.shape[1]).max(axis=1).mean(axis=0) > 0.5)
            if len(cols):
                scale = dpi / 150
                found.append(Staff(int(group[0] * scale), int(group[-1] * scale), int(cols[0] * scale),
                                   int(cols[-1] * scale)))
            i += 5
        else:
            i += 1
    return found
