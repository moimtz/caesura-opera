"""The quiet moment nearest to a time: a cut made on the score, whose bars are timed to half a second, falls in the pause."""

from __future__ import annotations

import numpy as np

from caesura_engine.views import decode

RATE = 8000
HOP = 0.05
REACH = 1.5  # seconds to each side
QUIET = 8.0  # dB under what sounds around


def settle(audio: list[dict], time: float) -> float:
    """The middle of the quietest moment around a time, or the same time when the music does not pause."""
    start = max(0.0, time - REACH)
    samples = decode(audio, start, time + REACH, RATE)
    step = int(RATE * HOP)
    count = len(samples) // step
    if count < 10:
        return time
    level = 20 * np.log10(np.sqrt(np.mean(samples[:count * step].reshape(count, step) ** 2, axis=1)) + 1e-6)
    smooth = np.convolve(level, np.ones(4) / 4, mode="valid")
    least = float(smooth.min())
    if least > float(np.median(level)) - QUIET:
        return time
    low = np.flatnonzero(smooth <= least + 2)
    own = low[int(np.argmin(np.abs(start + (low + 2) * HOP - time)))]
    return round(start + (float(own) + 2) * HOP, 3)
