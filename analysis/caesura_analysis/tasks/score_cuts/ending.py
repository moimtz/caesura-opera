"""The exact moment of a cut, decided as a listener does once the place is known: is there applause? Then the cut goes where
it ends. If not, just after the last chord has died away, inside the pause and before the next sound."""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np

from caesura_analysis.tasks.audio_cuts.candidates import _moving_median, _regions, _smooth
from caesura_analysis.tasks.audio_cuts.features import Frames

QUIET = 12.0  # dB under the surroundings: the chord has died away
SHORTEST = 0.2  # seconds of quiet that make a pause
AFTER = 1.0  # seconds after the chord, if the pause is that long
BEFORE = 0.2  # seconds kept free before the next sound
NEAR = 0.75  # seconds: how far a pause can be from the place to be its own
CLAPPING = 2.5  # seconds of noise-like sound that are applause
LASTS = 25.0  # seconds: longer applause is not looked through
BREATH = 1.5  # seconds of less noise that do not end the applause


@dataclass
class Sound:
    """What is needed of a recording: its pauses and its applause, as (start, end) in seconds."""
    pauses: np.ndarray
    applause: np.ndarray


def _joined(spans: list[tuple[float, float]], gap: float) -> list[tuple[float, float]]:
    out: list[tuple[float, float]] = []
    for a, b in spans:
        if out and a - out[-1][1] <= gap:
            out[-1] = (out[-1][0], b)
        else:
            out.append((a, b))
    return out


def hear(frames: Frames) -> Sound:
    hop = frames.hop
    level = _smooth(frames.level, int(0.25 / hop))
    quiet = level < _moving_median(level, hop, 15.0) - QUIET
    flat = _smooth(frames.flatness, int(1.0 / hop))
    noisy = (flat > max(0.12, 3 * float(np.median(frames.flatness)))) & ~quiet
    pauses = [(a * hop, b * hop) for a, b in _regions(quiet) if (b - a) * hop >= SHORTEST]
    claps = [(a, b) for a, b in _joined([(a * hop, b * hop) for a, b in _regions(noisy)], BREATH) if b - a >= CLAPPING]
    return Sound(np.array(pauses).reshape(-1, 2), np.array(claps).reshape(-1, 2))


def _in_pause(sound: Sound, t: float, near: float = NEAR) -> float | None:
    """The moment of the pause at (or beside) a time, or None without one."""
    if not len(sound.pauses):
        return None
    start, end = sound.pauses[:, 0], sound.pauses[:, 1]
    away = np.maximum(0.0, np.maximum(start - t, t - end))
    k = int(np.argmin(away))
    if away[k] > near:
        return None
    a, b = float(start[k]), float(end[k])
    return max((a + b) / 2, b - BEFORE) if b - a < AFTER + BEFORE else a + AFTER


def moment(sound: Sound, t: float) -> float:
    """Where the cut goes, for a place found at `t`."""
    for a, b in sound.applause:
        if a - NEAR <= t < b and b - a <= LASTS:
            return float(_in_pause(sound, b, 0.5) or b)
    found = _in_pause(sound, t)
    return t if found is None else found
