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
