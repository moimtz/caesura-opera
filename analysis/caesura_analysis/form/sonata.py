"""Sonata form, found by what defines it and not by examples: the opening comes back in its key (recapitulation), and what was
heard in another key in the first part comes back in the main one (second theme). Follows Hepokoski and Darcy's terms."""

from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np

from caesura_analysis.form.reader import Piece
from caesura_analysis.form.similarity import Likeness, novelty, passage

OPENING = 8  # bars of the beginning that must come back
FIRST, LAST = 0.42, 0.9  # of the piece: where the recapitulation can begin
LEAST_BARS = 24
BREATH, LATER, WITHIN = 0.4, 0.3, 0.25  # of a second theme (see `caesura`)
LEFT = 0.15  # of the recapitulation, at least, after the second theme begins


@dataclass
class Sonata:
    development: int  # bar, from 0
    recapitulation: int
    second: int | None  # second theme in the exposition...
    second_again: int | None  # ...and in the recapitulation
    moved: int | None  # semitones from one to the other
    sure: float
    introduction: int = 0  # bars before the exposition
    why: dict[str, str] = field(default_factory=dict)


def opening_returns(like: Likeness, count: int, opening: int = OPENING) -> np.ndarray:
    """How much each bar begins a passage like the beginning of the piece, in the same key."""
    size = min(opening, count // 4)
    block = like.block(np.arange(size), np.arange(count))
    weight = np.linspace(1.3, 0.7, size)
    out = np.zeros(count)
    for k in range(size, count - size // 2):
        own = min(size, count - k)
        out[k] = float(np.mean([weight[i] * block[i, k + i] for i in range(own)]))
    return out


def introduction(bars: list) -> int:
    """Bars of a slow introduction: the first part, when a new tempo or time comes soon."""
    for k in range(2, int(0.3 * len(bars))):
        if bars[k].new_time or any(kind == "tempo" for kind, _ in bars[k].texts):
            return k
    return 0


def caesura(bars: list, like: Likeness, first: int, last: int) -> int:
    """Where a second theme begins in some bars: after a breath of everybody, with something new."""
    new = novelty(like)
    spots = np.arange(first, max(first + 1, last))
    breath = np.array([k > 0 and bars[k - 1].last_onset <= 0.67 for k in spots], float)
    score = new[spots] / (new.max() + 1e-6) + BREATH * breath - LATER * (spots - first) / max(1, last - first)
    return int(spots[int(np.argmax(score))])


def find(piece: Piece, first: int = 0, last: int | None = None) -> Sonata | None:
    """The sonata form of a piece, or of some of its bars; None when the opening does not come back where it should."""
    bars = piece.bars[first:last]
    slow = introduction(bars)
    first, bars = first + slow, bars[slow:]
    count = len(bars)
    if count < LEAST_BARS:
        return None
    like = Likeness(bars)
    back = opening_returns(like, count)
    lo, hi = int(FIRST * count), int(LAST * count)
    usual = float(np.median(back[lo:hi]))
    repeats = [k + 1 for k in range(count - 1) if bars[k].repeat_to and 0.15 * count < k < 0.7 * count]
    doubles = [k + 1 for k in range(count - 1) if bars[k].double and 0.15 * count < k < 0.7 * count]
    low = max(lo, int(repeats[0] + 0.05 * count)) if repeats else lo
    if low >= hi:
        return None
    recap = low + int(np.argmax(back[low:hi]))
    strength = float(back[recap] - usual)
    why = {"recapitulation": f"the opening comes back in its key (likeness {back[recap]:.2f}, usual {usual:.2f})"}
    second = again = moved = None
    if recap < count - 6:
        best = 0.0
        rows = np.arange(min(recap, int(0.75 * count)))
        for shift in (5, 7, 3, 4, 8, 9, 2, 10):  # from the dominant, the relative major, the mediants...
            i, j, size, worth = passage(like.block(np.arange(recap, count - int(LEFT * (count - recap))), rows, shift), 0.7)
            if size >= 4 and worth * (1.25 if shift == 5 else 1.0) > best:
                best, second, again, moved = worth * (1.25 if shift == 5 else 1.0), j, recap + i, shift
        if second is not None:
            # the bridge may already be in the other key: the theme is where the music breathes
            begin = caesura(bars, like, second, min(second + max(2, int(WITHIN * (repeats[0] if repeats else recap) - 0)), recap - 2))
            second, again = begin, again + begin - second
            if count - again < LEFT * (count - recap):  # nothing is left for the theme
                second = again = moved = None
        if second is not None:
            why["second"] = f"it comes back {moved} semitones away at bar {first + again + 1}"
    if repeats:
        end = repeats[0]
        why["development"] = "the repeat sign ends the exposition"
    elif doubles:
        end = doubles[0]
        why["development"] = "a double barline ends the exposition"
    else:
        new = novelty(like)
        a, b = max((second or 0) + 4, int(0.2 * count)), max((second or 0) + 5, recap - 3)
        # the exposition ends as long after its second theme as the recapitulation does
        expected = second + (count - again) if second is not None else int(0.38 * count)
        spots = np.arange(a, max(a + 1, b))
        rest = np.array([bars[k - 1].last_onset < 0.7 for k in spots], float)
        score = new[spots] / (new.max() + 1e-6) + 0.35 * rest - np.abs(spots - expected) / (0.15 * count)
        end = int(spots[int(np.argmax(score))])
        why["development"] = "the closing bars of the exposition are over, and the music changes"
    sure = float(np.clip(strength / 0.35, 0, 1)) * (1.0 if second is not None else 0.6)
    return Sonata(first + end, first + recap, None if second is None else first + second, None if again is None else first + again,
                  moved, round(sure, 2), first if slow else 0, why)
