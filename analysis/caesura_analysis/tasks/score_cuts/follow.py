"""Following a recording on its score: which bar sounds at each moment.

The score is a list of bars with the pitch classes that sound in each part of them; the recording, a chroma for each
half second. The follower walks along both: at every step the music stays in the same place of the score, goes on at
about the speed it had, or, at a price, jumps forward to the start of a system (a number left out). Applause and
silence are like nothing, so the walk waits while they last.
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np
from scipy import ndimage

from caesura_analysis import alignment
from caesura_analysis.score.pitches import Bar
from caesura_analysis.tasks.audio_cuts.features import Frames

COLUMNS = 4  # parts of a bar
STEP = 0.5  # seconds
EAR = 0.35  # weight of hearing a recitative beside the harmony
BAND = 0.3  # the walk stays this near (share of the score) to an even pace
WEIGHT = {"filled": 1.0, "half": 1.2, "whole": 1.4}


@dataclass
class Walk:
    rows: np.ndarray  # for each step of the recording, the row of the score (bar * COLUMNS + part)
    likeness: np.ndarray  # how much they sound alike at each step


def score_rows(bars: list[Bar]) -> np.ndarray:
    """A chroma for each part of each bar. Notes sound on a little; what the rest of the bar has counts too, since the
    places of the notes inside a bar are not their times exactly."""
    out = np.zeros((len(bars) * COLUMNS, 12), np.float32)
    for k, bar in enumerate(bars):
        for place, pitch, kind in bar.notes:
            first = int(place * COLUMNS)
            last = COLUMNS if kind == "whole" else min(COLUMNS, first + (2 if kind == "half" else 1))
            out[k * COLUMNS + first:k * COLUMNS + last, pitch] += WEIGHT.get(kind, 1.0)
    out = np.sqrt(out)
    whole = out.reshape(len(bars), COLUMNS, 12).mean(axis=1).repeat(COLUMNS, axis=0)
    mixed = 0.6 * out + 0.6 * whole
    centred = mixed - mixed.mean(axis=1, keepdims=True)
    return centred / (np.linalg.norm(centred, axis=1, keepdims=True) + 1e-6) * (mixed.max(axis=1, keepdims=True) > 0)


def audio_rows(frames: Frames, shift: int = 0) -> np.ndarray:
    """A chroma for each step of the recording; silence and applause are zero."""
    group = int(round(STEP / frames.hop))
    n = len(frames.level) // group
    chroma = np.sqrt(np.roll(frames.chroma[:n * group], shift, axis=1)).reshape(n, group, 12).mean(axis=1)
    chroma = ndimage.gaussian_filter1d(chroma, 0.8, axis=0)
    centred = chroma - chroma.mean(axis=1, keepdims=True)
    out = centred / (np.linalg.norm(centred, axis=1, keepdims=True) + 1e-6)
    second = int(1.0 / frames.hop)
    soft = ndimage.maximum_filter1d(frames.level, second // 2) < alignment.loudness(frames) - alignment.SILENCE
    noise = ndimage.median_filter(frames.flatness, second) >= alignment.NOISE
    out[(soft | noise)[:n * group].reshape(n, group).mean(axis=1) > 0.5] = 0
    return out.astype(np.float32)


def walk(score: np.ndarray, audio: np.ndarray, entries: np.ndarray, reach: int = 6, hurry: float = 0.03,
         jump: float = 8.0, dry_rows: np.ndarray | None = None, dry_heard: np.ndarray | None = None,
         ear: float = EAR, words: dict[int, list[tuple[int, int, float]]] | None = None) -> Walk:
    """The best walk. `dry_rows`: which rows are dry recitative in the score; `dry_heard`: how much each step sounds like
    one (score_cuts/dry.py); `ear`: how much that counts beside the harmony. `entries`: rows where a jump may land (starts of systems).
    `words`: at some steps, the rows where what is being sung is written, and how much it counts (score_cuts/words.py)."""
    rows, steps = len(score), len(audio)
    expected = rows / max(1, steps)
    # usual for random pairs: so that a place that sounds like nothing in particular earns nothing
    likeness = audio @ score.T if rows * steps < 5e7 else None
    silent = ~audio.any(axis=1)
    entry = np.zeros(rows, bool)
    entry[entries] = True
    places = np.flatnonzero(entry)
    back = np.zeros((steps, rows), np.int8)
    landed = np.zeros((steps, len(places)), np.int32)
    total = np.full(rows, -1e9, np.float32)
    total[0] = 0.0
    total[places] = np.where(places == 0, 0.0, -jump)
    cost = [hurry * abs(k - expected) for k in range(reach + 1)]
    side = np.where(dry_rows, 1.0, -1.0).astype(np.float32) if dry_rows is not None and dry_heard is not None else None
    numbers = np.arange(rows)
    for t in range(steps):
        # far from an even pace nothing is worth trying
        lo = max(0, int((t / steps - BAND) * rows))
        hi = min(rows, int((t / steps + BAND) * rows) + reach + 1)
        gain = likeness[t, lo:hi] if likeness is not None else score[lo:hi] @ audio[t]
        if side is not None:
            gain = gain + ear * (dry_heard[t] - 0.5) * side[lo:hi]
        for first, last, worth in (words or {}).get(t, ()):
            if last > lo and first < hi:
                gain = gain.copy()
                gain[max(0, first - lo):last - lo] += worth
        here = total[lo:hi]
        best = here - (0.0 if silent[t] else cost[0])
        move = np.zeros(hi - lo, np.int8)
        if not silent[t]:
            for k in range(1, reach + 1):
                came = total[max(0, lo - k):hi - k] - cost[k]
                at = max(0, k - lo)
                better = came > best[at:]
                best[at:][better] = came[better]
                move[at:][better] = k
        top = np.maximum.accumulate(here)
        where = np.maximum.accumulate(np.where(here >= top, numbers[lo:hi], 0))
        landing = np.flatnonzero((places > lo) & (places < hi))
        if len(landing):
            at = places[landing]
            leap = top[at - 1 - lo] - jump
            better = leap > best[at - lo]
            best[at[better] - lo] = leap[better]
            move[at[better] - lo] = -1
            landed[t, landing] = where[at - 1 - lo]
        total = np.full(rows, -1e9, np.float32)
        total[lo:hi] = best + (0.0 if silent[t] else gain)
        back[t, lo:hi] = move
    tail = np.arange(rows)
    at = int(np.argmax(total - 0.0005 * (rows - 1 - tail)))
    path = np.zeros(steps, int)
    index = {int(p): k for k, p in enumerate(places)}
    for t in range(steps - 1, -1, -1):
        path[t] = at
        step = back[t, at]
        at = int(landed[t, index[at]]) if step == -1 else at - int(step)
        at = max(0, at)
    return Walk(path, np.einsum("ij,ij->i", score[path], audio))


def time_of(w: Walk, row: int) -> float | None:
    """When the walk reaches a row; None if it was jumped over."""
    k = int(np.searchsorted(w.rows, row))
    if k >= len(w.rows) or w.rows[k] > row + 3 * COLUMNS:
        return None
    return k * STEP


CLOSE = 0.25  # seconds of a row when a place is looked at closely


def _close_audio(frames: Frames, start: float, end: float, loud: float, shift: int) -> np.ndarray:
    a, b = max(0, int(start / frames.hop)), int(end / frames.hop)
    group = int(round(CLOSE / frames.hop))
    n = max(0, (min(b, len(frames.level)) - a) // group)
    chroma = np.sqrt(np.roll(frames.chroma[a:a + n * group], shift, axis=1))
    chroma = ndimage.uniform_filter1d(chroma, 9, axis=0).reshape(n, group, 12).mean(axis=1) if n else np.zeros((0, 12))
    centred = chroma - chroma.mean(axis=1, keepdims=True)
    out = centred / (np.linalg.norm(centred, axis=1, keepdims=True) + 1e-6)
    second = int(1.0 / frames.hop)
    soft = ndimage.maximum_filter1d(frames.level[a:a + n * group], second // 2) < loud - alignment.SILENCE
    noise = ndimage.median_filter(frames.flatness[a:a + n * group], second) >= alignment.NOISE
    out[(soft | noise).reshape(n, group).mean(axis=1) > 0.5] = 0
    return out.astype(np.float32)


def closely(rows: np.ndarray, starts: np.ndarray, bar: int, frames: Frames, loud: float, shift: int = 0,
            before: int = 5, after: int = 8, around: float = 16.0) -> float | None:
    """When a bar begins, looking only around it: the bars before it and after it, at the pace they are played, are
    laid on the sound, which may have applause or a pause in between. None when they do not fit."""
    count = len(starts)
    first, last = max(0, bar - before), min(count, bar + after)

    def pace(a: int, b: int) -> float:
        steps = np.diff(starts[max(0, a):min(count, b)])
        steps = steps[(steps > 0.3) & (steps < 12)]
        return float(np.median(steps)) if len(steps) else 2.0

    pieces, of_bar = [], []
    for k in range(first, last):
        long = max(2, int(round((pace(bar - 8, bar) if k < bar else pace(bar + 1, bar + 9)) / CLOSE)))
        columns = np.minimum(COLUMNS - 1, np.arange(long) * COLUMNS // long)
        pieces.append(rows[k * COLUMNS + columns])
        of_bar += [k] * long
    a = np.concatenate(pieces)
    begin = max(0.0, starts[first] - around)
    b = _close_audio(frames, begin, starts[last - 1] + around, loud, shift)
    if len(b) < len(a) // 3:
        return None
    path = alignment.align(a, b, 0.3, skip=0.03, free_ends=True)
    of_bar = np.array(of_bar)[path.a] if len(path.a) else np.zeros(0, int)
    here = np.flatnonzero((of_bar >= bar) & (of_bar < bar + 3))
    if len(here) < 3:
        return None
    k = here[0]
    inside = path.a[k] - sum(len(p) for p in pieces[:bar - first])
    return float(begin + (path.b[k] - min(inside, 8)) * CLOSE)
