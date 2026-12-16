"""Double barlines: two lines close together through the staves of a system. An engraver puts them where a part of the
music ends, so nearly every section of an opera begins after one, though nothing is written there."""

from __future__ import annotations

import json

import numpy as np
from PIL import Image

from caesura_analysis.score import pages
from caesura_analysis.score.layout import PageMap

VERSION = 1


def _is_double(dark: np.ndarray, staff, x: int) -> bool:
    """Whether a staff has two full lines (thin, or thin and thick) around x."""
    sp = staff.spacing
    left = max(0, int(x - 1.3 * sp))
    band = dark[staff.top + 1:staff.bottom, left:int(x + 1.3 * sp)]
    if not band.size:
        return False
    full = np.flatnonzero(band.mean(axis=0) >= 0.9)
    if len(full) < 2:
        return False
    lines = np.split(full, np.flatnonzero(np.diff(full) > 1) + 1)
    for a, b in zip(lines, lines[1:]):
        white = b[0] - a[-1] - 1
        between = band[:, a[-1] + 1:b[0]]
        # the staff lines cross the gap: more ink than them means a note or a stem, not two barlines
        if 0.15 * sp <= white <= 0.95 * sp and between.mean() < 0.45:
            return True
    return False


def on_page(pdf: str, pm: PageMap) -> list[tuple[int, int]]:
    """(system, x) of the double barlines of a page: those that at least half of the staves have."""
    if not pm.systems:
        return []
    dark = np.asarray(Image.open(pages.render(pdf, pm.page, pm.dpi)).convert("L")) < 140
    found = []
    for sy in pm.systems:
        staves = [pm.staves[i] for i in sy.staves]
        if not staves:
            continue
        for x in staves[0].barlines:
            if x - sy.left < 3 * staves[0].spacing:
                continue
            votes = sum(_is_double(dark, s, x) for s in staves)
            if votes >= max(1, 0.5 * len(staves)):
                found.append((sy.index, int(x)))
    return found


def _job(job: tuple[str, PageMap]) -> list[tuple[int, int]]:
    return on_page(*job)


def find(pdf: str, maps: list[PageMap], workers: int | None = None) -> dict[int, list[tuple[int, int]]]:
    """The double barlines of a score by page (0-based), kept on disk."""
    import os
    from concurrent.futures import ProcessPoolExecutor

    kept = pages.cache_dir() / pages.file_key(pdf) / f"doublebars-v{VERSION}.json"
    known: dict[str, list] = json.loads(kept.read_text(encoding="utf-8")) if kept.exists() else {}
    missing = [m for m in maps if str(m.page) not in known]
    if missing:
        with ProcessPoolExecutor(workers or max(1, (os.cpu_count() or 2) - 1)) as pool:
            for m, found in zip(missing, pool.map(_job, [(pdf, m) for m in missing], chunksize=8)):
                known[str(m.page)] = found
        kept.parent.mkdir(parents=True, exist_ok=True)
        kept.write_text(json.dumps(known), encoding="utf-8")
    return {m.page: [tuple(x) for x in known[str(m.page)]] for m in maps}
