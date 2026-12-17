"""A piece compared with itself: which bars are like which others, in the same key or moved to another one. Passages that come
back are lines beside the diagonal; a new idea is a place where what comes after is unlike what came before."""

from __future__ import annotations

import numpy as np

from caesura_analysis.form.reader import GRID, Measure

HARMONY, MELODY, RHYTHM = 0.45, 0.35, 0.2
LEAST = 0.55  # two bars less alike than this have nothing to do with each other


def _melody(b: Measure) -> np.ndarray:
    """The highest line at each part of the bar (a note goes on until the next one); -1 where nothing sounds yet."""
    out = np.full(GRID, -1)
    for at, pitch in b.top:
        out[min(GRID - 1, int(at * GRID)):] = pitch % 12
    return out


class Likeness:
    """How alike the bars of a piece are. Keeps what it needs of each one, and computes only what is asked."""

    def __init__(self, bars: list[Measure]):
        chroma = np.sqrt(np.array([b.chroma for b in bars], np.float32).reshape(len(bars), 12))
        self.empty = chroma.sum(axis=1) == 0
        self.chroma = chroma / (np.linalg.norm(chroma, axis=1, keepdims=True) + 1e-6)
        self.melody = np.array([_melody(b) for b in bars]).reshape(len(bars), GRID)
        self.onsets = np.array([b.onsets for b in bars], np.float32).reshape(len(bars), GRID)

    def block(self, rows: np.ndarray, columns: np.ndarray, moved: int = 0) -> np.ndarray:
        """Likeness of some bars with others moved up by some semitones: (rows, columns), from 0 to 1."""
        harmony = self.chroma[rows] @ np.roll(self.chroma[columns], moved, axis=1).T
        a, b = self.melody[rows], self.melody[columns]
        b = np.where(b >= 0, (b + moved) % 12, -2)
        melody = np.zeros_like(harmony)
        for k in range(GRID):
            melody += a[:, k, None] == b[None, :, k]
        melody /= GRID
        ra, rb = self.onsets[rows], self.onsets[columns]
        both = ra @ rb.T
        rhythm = 2 * both / (ra.sum(axis=1)[:, None] + rb.sum(axis=1)[None] + 1e-6)
        out = HARMONY * harmony + MELODY * melody + RHYTHM * rhythm
        out[self.empty[rows]] = 0
        out[:, self.empty[columns]] = 0
        return out


def runs(block: np.ndarray, least: float = LEAST, gap: float = 0.6) -> np.ndarray:
    """The best passage that ends at each pair of bars, going on in both at once: the sum of how much more alike than `least`
    they are. A bar that differs costs, but does not end it."""
    out = np.zeros_like(block)
    gain = np.where(block >= least, block - least, (block - least) * (1 + gap))
    for i in range(block.shape[0]):
        before = np.zeros(block.shape[1])
        if i:
            before[1:] = out[i - 1, :-1]
        out[i] = np.maximum(0, before + gain[i])
    return out


def passage(block: np.ndarray, least: float = LEAST) -> tuple[int, int, int, float]:
    """The longest and most alike passage of a block: (first row, first column, bars, worth)."""
    total = runs(block, least)
    if not total.size or total.max() <= 0:
        return 0, 0, 0, 0.0
    i, j = np.unravel_index(int(np.argmax(total)), total.shape)
    worth, count = float(total[i, j]), 0
    while i >= 0 and j >= 0 and total[i, j] > 0:
        i, j, count = i - 1, j - 1, count + 1
    return int(i + 1), int(j + 1), count, worth


def novelty(like: Likeness, around: int = 8) -> np.ndarray:
    """How much the music changes at the beginning of each bar: what comes next is alike, what came before is alike, and they are
    not like each other (Foote's measure)."""
    count = len(like.chroma)
    out = np.zeros(count)
    weight = np.exp(-((np.arange(around) / (around / 2)) ** 2))
    both = weight[:, None] * weight[None]
    for k in range(2, count - 1):
        a, b = np.arange(max(0, k - around), k)[::-1], np.arange(k, min(count, k + around))
        wa, wb, wab = both[:len(a), :len(a)], both[:len(b), :len(b)], both[:len(a), :len(b)]
        inside = ((like.block(a, a) * wa).sum() / wa.sum() + (like.block(b, b) * wb).sum() / wb.sum()) / 2
        out[k] = max(0.0, inside - (like.block(a, b) * wab).sum() / wab.sum())
    return out
