"""From the sections of a recording cut by hand to the same sections in another recording."""

from __future__ import annotations

from typing import Any

import numpy as np

from caesura_analysis import alignment
from caesura_analysis.alignment import COARSE, FINE
from caesura_analysis.tasks.audio_cuts import features
from caesura_analysis.tasks.audio_cuts.features import Frames

FINE_QUANTILE = 0.85
DOUBT = 0.4  # confidence under which a cut should be looked at (another cast seldom passes 0.6)
FOUND = 0.3  # least share of a section that must sound in the new recording
EXTRA = 20.0  # seconds of music in the new recording with no place in the template worth telling


def _piece(frames: Frames, start: float, end: float) -> Frames:
    a, b = max(0, int(start / frames.hop)), max(0, int(end / frames.hop))
    return Frames(frames.hop, frames.level[a:b], frames.flatness[a:b], frames.chroma[a:b], frames.bands[a:b])


def _closely(old: Frames, new: Frames, start: float, guess: float, shift: int, length: float,
             loud: tuple[float, float], around: float = 14.0) -> tuple[float, float] | None:
    """The moment of the new recording where the section that begins at `start` begins, and how sure. Only what comes
    after the cut is matched, so applause or a pause before it stays with the section before."""
    body = min(30.0, max(6.0, length))
    a = alignment.describe(_piece(old, start, start + body), FINE, loud=loud[0])
    first = max(0.0, guess - around)
    b = alignment.describe(_piece(new, first, guess + body * 1.4 + around), FINE, shift, loud[1])
    if len(a) < 20 or len(b) < 20:
        return None
    path = alignment.align(a, b, alignment.chance(a, b, FINE_QUANTILE), skip=0.05, free_ends=True)
    if len(path.a) < 0.3 * len(a):
        return None
    early = path.a < max(20, len(a) // 2)
    if early.sum() < 5:
        return None
    # the pairs of the first seconds draw a line; it is followed back to the cut
    pa, pb = path.a[early] * FINE, path.b[early] * FINE
    if pa[0] <= 1.0:
        at = pb[0] - pa[0]
    else:
        slope = float(np.clip(np.polyfit(pa, pb, 1)[0], 0.75, 1.35))
        at = pb[0] - slope * pa[0]
    return first + max(0.0, float(at)), float(len(path.a) / len(a))


def transfer(template: dict[str, Any], files: list[dict[str, Any]]) -> dict[str, Any]:
    old, new = features.compute(template["files"]), features.compute(files)
    shift = alignment.pitch_shift(old, new)
    loud = alignment.loudness(old), alignment.loudness(new)
    a, b = alignment.describe(old, COARSE), alignment.describe(new, COARSE, shift)
    path = alignment.align(a, b, alignment.chance(a, b))
    sections = []
    for s in template["sections"]:
        start, end = float(s["start"]), float(s["end"])
        inside = (path.a * COARSE >= start - 0.5) & (path.a * COARSE < end)
        share = float(len(np.unique(path.a[inside])) / max(1.0, (end - start) / COARSE))
        entry = {"title": s["title"], "found": share >= FOUND, "confidence": 0.0, "start": None, "end": None,
                 "share": round(share, 2)}
        if entry["found"]:
            k = int(np.flatnonzero(inside)[0])
            guess = max(0.0, path.b[k] * COARSE - (path.a[k] * COARSE - start))
            close = _closely(old, new, start, guess, shift, end - start, loud)
            at, sure = close if close else (guess, 0.3)
            entry["start"], entry["confidence"] = at, round(min(1.0, share) * sure, 2)
        sections.append(entry)
    _in_order(sections, new.duration)
    used = np.zeros(int(new.duration / COARSE) + 2, bool)
    used[path.b] = True
    return {"sections": sections, "extra": _unmatched(used, new), "shift": shift}


def _in_order(sections: list[dict[str, Any]], duration: float) -> None:
    """Starts never go back, and each section ends where the next one found begins."""
    found = [s for s in sections if s["found"]]
    for before, s in zip(found, found[1:]):
        if s["start"] < before["start"] + 0.5:
            s["start"], s["confidence"] = before["start"] + 0.5, min(0.1, s["confidence"])
    for s, after in zip(found, [*found[1:], None]):
        s["end"] = round(after["start"] if after else duration, 3)
        s["start"] = round(s["start"], 3)


def _unmatched(used: np.ndarray, new: Frames) -> list[dict[str, float]]:
    """Long stretches of the new recording that sound and are not in the template."""
    out = []
    free = np.flatnonzero(~used)
    for g in np.split(free, np.flatnonzero(np.diff(free) > 3) + 1) if len(free) else []:
        start, end = float(g[0] * COARSE), float(min(new.duration, (g[-1] + 1) * COARSE))
        if end - start >= EXTRA:
            out.append({"start": round(start, 1), "end": round(end, 1)})
    return out
