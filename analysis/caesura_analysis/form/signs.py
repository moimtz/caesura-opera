"""What tells a musician that something ends or begins at a bar, apart from what is printed over it."""

from __future__ import annotations

import numpy as np

from caesura_analysis.form.reader import Piece
from caesura_analysis.form.similarity import Likeness, novelty

NAMES = ("novelty", "breath", "silence", "fermata", "cadence", "forces", "thins", "singer", "back")


def cadence(piece: Piece) -> np.ndarray:
    """Whether the music has just closed at the beginning of each bar: the bar before has the chord of some key over its bass, and
    the one before that (or its first half) the dominant of it. The key signature makes its own tonic likelier."""
    count = len(piece.bars)
    out = np.zeros(count)
    for k in range(2, count):
        last, before = piece.bars[k - 1], piece.bars[k - 2]
        if not last.notes or not before.notes or not last.bass.any() or not before.bass.any():
            continue
        tonic = int(np.argmax(last.bass))
        chroma = last.chroma / (last.chroma.sum() + 1e-6)
        closed = chroma[tonic] + chroma[(tonic + 7) % 12] + max(chroma[(tonic + 4) % 12], chroma[(tonic + 3) % 12])
        dominant = before.bass[(tonic + 7) % 12] / before.bass.sum()
        leading = before.chroma[(tonic + 11) % 12] / (before.chroma.sum() + 1e-6)
        major = (last.key * 7) % 12
        home = 1.0 if tonic in (major, (major + 9) % 12) else 0.7 if tonic in ((major + 7) % 12, (major + 5) % 12) else 0.45
        out[k] = home * closed * min(1.0, dominant + 3 * leading)
    return out


def of(piece: Piece, like: Likeness | None = None) -> np.ndarray:
    """Every sign at the beginning of every bar: (bars, NAMES), each from 0 to 1."""
    bars, count = piece.bars, len(piece.bars)
    like = like or Likeness(bars)
    new = novelty(like)
    out = np.zeros((count, len(NAMES)))
    out[:, 0] = np.clip(new / (np.percentile(new, 98) + 1e-6), 0, 1)
    voices = piece.voices
    players = [b.playing - voices for b in bars]
    out[:, 4] = cadence(piece)
    usual = float(np.median([b.notes for b in bars if b.notes] or [1]))
    before: set[str] = set()
    for k in range(1, count):
        b, p = bars[k], bars[k - 1]
        out[k, 1] = 1 - p.last_onset if p.notes else 1.0
        out[k, 2] = float(not p.notes)
        out[k, 3] = float(p.fermata)
        a = set().union(*players[max(0, k - 3):k])
        c = set().union(*players[k:k + 3])
        out[k, 5] = 1 - len(a & c) / max(1, len(a | c))
        near = np.mean([x.notes for x in bars[max(0, k - 4):k]]), np.mean([x.notes for x in bars[k:k + 4]])
        out[k, 6] = abs(near[0] - near[1]) / (near[0] + near[1] + usual)
        who = {w for w, _ in b.sung}
        out[k, 7] = float(bool(who) and not who & before)
        before = who or before
    out[:, 8] = returns(like)
    return out


def returns(like: Likeness, size: int = 6, reach: int = 400) -> np.ndarray:
    """How much a passage that was heard before begins again at each bar, in the same key: alike from here on, and not before."""
    count = len(like.chroma)
    out = np.zeros(count)
    for k in range(size, count - size):
        first = max(0, k - reach)
        rows = np.arange(max(0, k - 2), k + size)
        columns = np.arange(first, k)
        block = like.block(rows, columns)
        lead = k - rows[0]
        own = np.zeros(len(columns))
        for i in range(size):
            own[:len(columns) - i] += block[lead + i, i:]
        own = own[:max(1, len(columns) - size)] / size
        j = int(np.argmax(own))
        ahead = np.mean([block[lead - 1 - i, j - 1 - i] for i in range(lead) if j - 1 - i >= 0] or [0.5])
        out[k] = np.clip((own[j] - 0.6) * 2.5, 0, 1) * np.clip(1.3 - ahead, 0, 1)
    return out
