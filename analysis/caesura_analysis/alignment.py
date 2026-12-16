"""Laying one recording of a work along another: which moment of the second is each moment of the first.

Two performances differ in tempo, pitch, sound, applause and pauses, and one of them may leave a number out. So the
path between them may also **skip**: what sounds alike is matched, and what exists in one only (applause, a cut aria, an
improvised interlude) is stepped over. First the whole work at one row per second, then each place of interest closely.
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np
from scipy import ndimage

from caesura_analysis.tasks.audio_cuts.features import Frames

COARSE = 1.0  # seconds of a row of the whole-work path
FINE = 0.1  # seconds of a row when a place is looked at closely

SKIP_A, SKIP_B, BOTH, TWO_A, TWO_B = 1, 2, 3, 4, 5


@dataclass
class Path:
    """Matched pairs of rows, in order; what is missing between them was skipped."""
    a: np.ndarray
    b: np.ndarray
    gain: np.ndarray  # how alike each pair is, over the threshold
    score: float


SILENCE = 38.0  # dB under the loud passages: what is softer is the hall, not the music
NOISE = 0.24  # spectral flatness of applause (music stays under 0.15)


def loudness(frames: Frames) -> float:
    """Level of the loud passages of a whole recording, dB."""
    return float(np.percentile(frames.level, 95))


def describe(frames: Frames, step: float, shift: int = 0, loud: float | None = None) -> np.ndarray:
    """One vector per `step` seconds: harmony (chroma, moved by `shift` semitones), its attacks, and the shape of the
    spectrum against its own surroundings (so that two microphones compare). Rows have norm one; silence
    and applause are zero, so they are like nothing. `loud`: the loudness of the recording, when `frames` is a piece."""
    group = max(1, int(round(step / frames.hop)))
    n = len(frames.level) // group
    chroma = np.sqrt(np.roll(frames.chroma[:n * group], shift, axis=1))
    harmony = chroma.reshape(n, group, 12).mean(axis=1)
    rise = np.maximum(0, np.diff(ndimage.uniform_filter1d(chroma, 3, axis=0), axis=0, prepend=chroma[:1]))
    attacks = rise.reshape(n, group, 12).mean(axis=1)
    bands = frames.bands[:n * group].reshape(n, group, 8).mean(axis=1)
    bands = bands - bands.mean(axis=1, keepdims=True)
    around = ndimage.uniform_filter1d(bands, max(3, int(120 / step)), axis=0)

    def unit(x: np.ndarray) -> np.ndarray:
        return x / (np.linalg.norm(x, axis=1, keepdims=True) + 1e-6)

    harmony = harmony - harmony.mean(axis=1, keepdims=True)
    attacks = attacks - attacks.mean(axis=1, keepdims=True)
    out = np.concatenate([0.8 * unit(harmony), 0.4 * unit(attacks), 0.45 * unit(bands - around)], axis=1)
    second = max(1, int(1.0 / frames.hop))
    soft = ndimage.maximum_filter1d(frames.level, max(1, second // 2)) < (loudness(frames) if loud is None else loud) - SILENCE
    noise = ndimage.median_filter(frames.flatness, second) >= NOISE
    out[(soft | noise)[:n * group].reshape(n, group).mean(axis=1) > 0.5] = 0
    return (out / np.sqrt(0.8 ** 2 + 0.4 ** 2 + 0.45 ** 2)).astype(np.float32)


def chance(a: np.ndarray, b: np.ndarray, quantile: float = 0.9) -> float:
    """The likeness two moments taken at random reach only one time in ten: less than this is no match."""
    rng = np.random.default_rng(0)
    i, j = rng.integers(0, len(a), 20000), rng.integers(0, len(b), 20000)
    return float(np.quantile(np.einsum("ij,ij->i", a[i], b[j]), quantile))


def align(a: np.ndarray, b: np.ndarray, least: float, skip: float = 0.02, free_ends: bool = False) -> Path:
    """The best path through both. Matching a pair earns its likeness over `least`; skipping a row costs `skip`. With
    `free_ends` the beginning and the end of `b` can be left out for nothing. Solved diagonal by diagonal."""
    n, m = len(a), len(b)
    moves = np.zeros((n + 1, m + 1), np.uint8)
    worst = -1e9
    edge = 0.0 if free_ends else skip

    def row(d: int) -> np.ndarray:
        return np.full(n + 1, worst, np.float32)

    before = [row(-3), row(-2), row(-1)]  # diagonals d-3, d-2, d-1, indexed by i
    for d in range(0, n + m + 1):
        now = row(d)
        lo, hi = max(0, d - m), min(n, d)
        if d == 0:
            now[0] = 0.0
            before = [before[1], before[2], now]
            continue
        i = np.arange(lo, hi + 1)
        j = d - i
        d3, d2, d1 = before
        best = np.full(len(i), worst, np.float32)
        move = np.zeros(len(i), np.uint8)
        up = i >= 1
        cost = np.where(j[up] == 0, skip, skip)
        best[up] = d1[i[up] - 1] - cost
        move[up] = SKIP_A
        left = j >= 1
        value = np.full(len(i), worst, np.float32)
        value[left] = d1[i[left]] - np.where((i[left] == 0) | (i[left] == n), edge, skip)
        better = value > best
        best[better], move[better] = value[better], SKIP_B
        both = (i >= 1) & (j >= 1)
        if both.any():
            ii, jj = i[both], j[both]
            gain = np.einsum("ij,ij->i", a[ii - 1], b[jj - 1]) - least
            for delta_i, delta_j, source, code, weight in ((1, 1, d2, BOTH, 1.0), (2, 1, d3, TWO_A, 1.25),
                                                           (1, 2, d3, TWO_B, 1.25)):
                ok = (ii >= delta_i) & (jj >= delta_j)
                value = np.full(len(i), worst, np.float32)
                inner = np.full(len(ii), worst, np.float32)
                inner[ok] = source[ii[ok] - delta_i] + weight * gain[ok]
                value[both] = inner
                better = value > best
                best[better], move[better] = value[better], code
        now[lo:hi + 1] = best
        moves[i, j] = move
        before = [d2, d1, now]
    score = float(before[2][n])
    pairs = []
    i, j = n, m
    while i > 0 or j > 0:
        step = moves[i, j]
        if step == SKIP_A:
            i -= 1
        elif step == SKIP_B:
            j -= 1
        else:
            pairs.append((i - 1, j - 1))
            i, j = i - (2 if step == TWO_A else 1), j - (2 if step == TWO_B else 1)
    pairs.reverse()
    ia = np.array([p[0] for p in pairs], int)
    ib = np.array([p[1] for p in pairs], int)
    gain = np.einsum("ij,ij->i", a[ia], b[ib]) - least if len(pairs) else np.zeros(0)
    return Path(ia, ib, gain, score)


def pitch_shift(a: Frames, b: Frames) -> int:
    """Semitones that bring `b` to the pitch of `a` (old pitch, or a speed change): the best of -2..2, at low detail."""
    left = describe(a, 5.0)
    results = {}
    for shift in (0, -1, 1, -2, 2):
        right = describe(b, 5.0, shift)
        results[shift] = align(left, right, chance(left, right)).score
    best = max(results, key=results.get)
    return best if results[best] > 1.15 * results[0] else 0
