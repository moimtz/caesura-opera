"""Changes of key and time inside a system. Their symbols stand in a column of their own right after a barline, on every
staff, so that column is read like the one that opens the system (score/header.py). The last one of a system is the courtesy
one: after the last barline, with no music behind it, it announces what the next system begins with.

The time often changes from one bar to the next, after a plain barline: every barline is looked at for a new time. A new key
is taken only after a double barline (or as a courtesy one): after a plain one, the accidentals of the notes look like one."""

from __future__ import annotations

import json
from dataclasses import asdict, dataclass

import numpy as np
from PIL import Image

from caesura_analysis.score import header, pages, symbols
from caesura_analysis.score.layout import PageMap

VERSION = 5
NATURAL = 0xE261
AGREE = 0.5  # share of the staves that must say the same
FOR_A_KEY = 3  # staves that a new key alone needs: in fewer, the accidentals of the notes look like one
EMPTY = 3.5  # spaces: after a courtesy sign there is no more than this
LONGEST = 11.0  # spaces: wider than this after the last barline, there is music in it


@dataclass
class Change:
    system: int
    x: int  # the barline before it
    end: int  # where its symbols end
    time: str | None = None
    key: int | None = None  # sharps, or flats if negative, of the strings and voices; 0 with naturals alone
    courtesy: bool = False
    sure: float = 0.0  # share of the staves that show it


def _naturals(strip: header._Strip, clef: str, x: float, old: int) -> tuple[int, float]:
    """Naturals that cancel the old key: (count, where they end)."""
    if not old:
        return 0, x
    order = header.FLATS if old < 0 else header.SHARPS
    best = (0, x)
    # all of them, or only those that are not in the new key (the last ones)
    for first in range(abs(old)):
        at, count = x, 0
        for height in order[first:abs(old)]:
            pos = height + header.SHIFT[clef]
            pos = pos if pos >= -0.6 else pos + 3.5
            value, _, b = strip.lay((NATURAL,), pos, at - 0.3, at + (1.7 if not count else 0.6), sizes=(0.95, 1.05))
            if value < 0.6:
                break
            count += 1
            at = b / strip.size - 0.35
        if count > best[0]:
            best = (count, at + 0.2)
    return best


def _column(clean: np.ndarray, staves: list, x: int, courtesy: bool) -> Change | None:
    """What stands right after a barline, when most of the staves agree."""
    if len(staves) == 1 and not courtesy or _final(clean, staves[0], x):
        return None
    if not courtesy and len(staves) > 4:  # a look at three staves is enough to leave most barlines behind
        few = [staves[0], staves[len(staves) // 2], staves[-1]]
        if _agreed(clean, few, x, False, 1) is None:
            return None
    return _agreed(clean, staves, x, courtesy, 2)


def _agreed(clean: np.ndarray, staves: list, x: int, courtesy: bool, fewest: int) -> Change | None:
    fewest = min(fewest, len(staves))
    strips = [header._Strip(clean, s, x + max(2, int(0.15 * s.spacing))) for s in staves]
    least = max(fewest, int(np.ceil(AGREE * len(staves)))) if fewest > 1 else 1
    keys: list[int | None] = []
    ends = []
    for s, strip in zip(staves, strips):
        clef = s.clef or "G"
        gone, at = _naturals(strip, clef, 0.2, s.key)
        new, after, _ = header._key(strip, clef, at)
        keys.append(new if new else 0 if gone and gone >= abs(s.key) else None)
        ends.append(after if new else at)
    read = [k is not None and k != s.key for k, s in zip(keys, staves)]
    key = None
    if sum(read) >= least and (fewest == 1 or len(staves) >= FOR_A_KEY):
        own = [k - s.key for k, s, ok in zip(keys, staves, read) if ok]
        step = int(np.median(own))  # every staff moves by the same, also the transposing ones
        if step and sum(abs(o - step) <= 1 for o in own) >= least:
            key = int(np.median([s.key for s in staves])) + step
    column = float(np.median([e for e, ok in zip(ends, read) if ok])) if key is not None else 0.2
    times = [header._time(strip, column - 0.2) for strip in strips]
    names = [t[0] for t in times if t[0]]
    time = max(set(names), key=names.count) if names else None
    agreed = names.count(time) if time else 0
    if agreed < least:
        time = None
    if time is None and key is None:
        return None
    spans = [t[2] for t in times if t[0] == time] if time else [column]
    share = max(agreed if time else 0, sum(read) if key is not None else 0) / len(staves)
    return Change(staves[0].system, int(x), int(x + float(np.median(spans)) * staves[0].spacing), time, key, courtesy, round(share, 2))


def _final(clean: np.ndarray, s, x: int) -> bool:
    """The thick line that ends a piece: nothing comes after it."""
    part = clean[s.top:s.bottom + 1, int(x - 0.5 * s.spacing):int(x + 2 * s.spacing)]
    full = np.flatnonzero(part.mean(axis=0) >= 0.9) if part.size else np.zeros(0, int)
    return len(full) > 0 and max(len(g) for g in np.split(full, np.flatnonzero(np.diff(full) > 1) + 1)) >= 0.45 * s.spacing


def on_page(pdf: str, pm: PageMap, doubles: list[tuple[int, int]] = ()) -> list[Change]:
    """The changes after the last barline of each system, where a courtesy one is, and after the double ones (`doubles`: system
    and x): a new key elsewhere is the accidentals of the notes."""
    places = []
    for sy in pm.systems:
        staves = [pm.staves[i] for i in sy.staves]
        if not staves:
            continue
        sp, start = staves[0].spacing, float(np.median([s.header_end for s in staves]))
        lines = {x for s, x in doubles if s == sy.index} | set(staves[0].barlines[-1:])
        plain = set(staves[0].barlines) - lines
        places += [(sy, staves, x, x in plain) for x in sorted(lines | plain) if x > start + sp and sy.right - x >= 1.5 * sp]
    if not places:
        return []
    dark = np.asarray(Image.open(pages.render(pdf, pm.page, pm.dpi)).convert("L")) < 140
    clean = symbols.erase_lines(dark, pm.staves)
    found = []
    for sy, staves, x, plain in places:
        sp = staves[0].spacing
        change = _column(clean, staves, x, sy.right - x <= LONGEST * sp)
        if change and plain:  # after a plain barline only a new time is believed
            change.key = None
            if change.time is None:
                continue
        if change:
            change.courtesy = change.courtesy and sy.right - change.end <= EMPTY * sp
            found.append(change)
    return found


def _job(job: tuple[str, PageMap, list[tuple[int, int]]]) -> list[Change]:
    return on_page(*job)


def find(pdf: str, maps: list[PageMap], doubles: dict[int, list[tuple[int, int]]], workers: int | None = None) -> dict[int, list[Change]]:
    """The changes of a score by page (0-based), kept on disk. `doubles`: its double barlines (score/doublebars.py)."""
    import os
    from concurrent.futures import ProcessPoolExecutor

    kept = pages.cache_dir() / pages.file_key(pdf) / f"changes-v{VERSION}.json"
    known: dict[str, list] = json.loads(kept.read_text(encoding="utf-8")) if kept.exists() else {}
    missing = [m for m in maps if str(m.page) not in known]
    if missing:
        with ProcessPoolExecutor(workers or max(1, (os.cpu_count() or 2) - 1)) as pool:
            for m, found in zip(missing, pool.map(_job, [(pdf, m, doubles.get(m.page, [])) for m in missing], chunksize=4)):
                known[str(m.page)] = [asdict(c) for c in found]
        kept.parent.mkdir(parents=True, exist_ok=True)
        kept.write_text(json.dumps(known), encoding="utf-8")
    return {m.page: [Change(**c) for c in known[str(m.page)]] for m in maps}
