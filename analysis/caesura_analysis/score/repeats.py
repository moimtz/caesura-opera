"""Repeat signs: a thick and a thin barline with two dots in the middle spaces of every staff. The dots before the lines end
a repeated passage (play it again from its start); after them they begin one. A barline with dots on both sides does both.

A musician checks three things, and so does this: the thick line, which crosses the staff and is wider than a stem; the
two dots, round, one in the second space and one in the third, beside the lines; and that most staves of the system have
them, since a dot alone may be a staccato and a thick line alone the end of a piece.
"""

from __future__ import annotations

import json

import numpy as np
from PIL import Image
from scipy import ndimage

from caesura_analysis.score import pages
from caesura_analysis.score.layout import PageMap

VERSION = 1

THICK = 0.28  # least width of the thick line, in spaces
SHARE = 0.6  # of the staves that must show the sign


def _thick_line(dark: np.ndarray, s, x: int) -> tuple[int, int] | None:
    """The columns of a thick line through the whole staff near x, if there is one."""
    sp = s.spacing
    a, b = max(0, int(x - 1.5 * sp)), min(dark.shape[1], int(x + 1.5 * sp))
    full = dark[s.top:s.bottom + 1, a:b].mean(axis=0) >= 0.92
    cols = np.flatnonzero(full)
    if not len(cols):
        return None
    for run in np.split(cols, np.flatnonzero(np.diff(cols) > 1) + 1):
        if len(run) >= THICK * sp:
            return a + int(run[0]), a + int(run[-1])
    return None


def _dots(dark: np.ndarray, s, x0: int, x1: int) -> bool:
    """Two round dots, one in the second space from the top and one in the third, between x0 and x1."""
    sp = s.spacing
    if x1 - x0 < 2:
        return False
    piece = dark[s.top:s.bottom + 1, max(0, x0):x1].copy()
    piece[:, piece.mean(axis=0) >= 0.85] = False  # the barlines are not dots
    for k in range(5):  # nor the staff lines
        y = int(round(k * sp))
        piece[max(0, y - 1):y + 2] = False
    labels, _ = ndimage.label(piece)
    found: dict[int, float] = {}
    for n, sl in enumerate(ndimage.find_objects(labels), 1):
        shape = labels[sl] == n
        h, w = shape.shape
        if shape.sum() < 0.04 * sp * sp or h <= 0.2 * sp:
            continue  # a speck, or what is left of a staff line
        cy = (sl[0].start + sl[0].stop) / 2 / sp
        space = next((k for k, middle in ((2, 1.5), (3, 2.5)) if abs(cy - middle) <= 0.3), None)
        dot = 0.3 * sp <= h <= 0.8 * sp and 0.2 * sp <= w <= 0.8 * sp and 0.5 <= shape.mean() <= 0.92  # round, not square
        if dot and space is not None:
            found[space] = (sl[1].start + sl[1].stop) / 2
        elif 1.2 <= cy <= 2.8:
            return False  # other ink in the middle of the staff: the digits of a time, a clef
    return set(found) == {2, 3} and abs(found[2] - found[3]) <= 0.35 * sp


def at_barline(dark: np.ndarray, staves: list, x: int) -> str | None:
    """"end", "start" or "both" if a system's barline at x is a repeat sign, else None."""
    ends = starts = seen = 0
    for s in staves:
        line = _thick_line(dark, s, x)
        if line is None:
            continue
        seen += 1
        sp = s.spacing
        # the thin line is beside the thick one: the dots lie beyond both
        before = _dots(dark, s, int(line[0] - 1.5 * sp), int(line[0] - 0.15 * sp))
        after = _dots(dark, s, int(line[1] + 0.15 * sp), int(line[1] + 1.5 * sp))
        ends += before
        starts += after
    need = max(1, SHARE * len(staves))
    end, start = ends >= need, starts >= need
    if end and start:
        return "both"
    return "end" if end else "start" if start else None


def on_page(dark: np.ndarray, pm: PageMap) -> list[tuple[int, int, str]]:
    """(system, x, kind) of the repeat signs of a page."""
    found = []
    for sy in pm.systems:
        staves = [pm.staves[i] for i in sy.staves]
        if not staves:
            continue
        opening = max((s.header_end for s in staves), default=0)
        for x in staves[0].barlines:
            if x < opening:
                continue  # the bracket and the clefs that open the system
            kind = at_barline(dark, staves, x)
            if kind:
                found.append((sy.index, int(x), kind))
    return found


def _job(job: tuple[str, PageMap]) -> list[tuple[int, int, str]]:
    pdf, pm = job
    if not pm.systems:
        return []
    dark = np.asarray(Image.open(pages.render(pdf, pm.page, pm.dpi)).convert("L")) < 140
    return on_page(dark, pm)


def find(pdf: str, maps: list[PageMap], workers: int | None = None) -> dict[int, list[tuple[int, int, str]]]:
    """The repeat signs of a score by page (0-based), kept on disk."""
    import os
    from concurrent.futures import ProcessPoolExecutor

    kept = pages.cache_dir() / pages.file_key(pdf) / f"repeats-v{VERSION}.json"
    known: dict[str, list] = json.loads(kept.read_text(encoding="utf-8")) if kept.exists() else {}
    missing = [m for m in maps if str(m.page) not in known]
    if missing:
        with ProcessPoolExecutor(workers or max(1, (os.cpu_count() or 2) - 1)) as pool:
            for m, found in zip(missing, pool.map(_job, [(pdf, m) for m in missing], chunksize=8)):
                known[str(m.page)] = found
        kept.parent.mkdir(parents=True, exist_ok=True)
        kept.write_text(json.dumps(known), encoding="utf-8")
    return {m.page: [tuple(x) for x in known[str(m.page)]] for m in maps}
