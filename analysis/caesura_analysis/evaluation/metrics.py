"""How far proposed cuts are from the true ones.

- For every true cut, the distance to the nearest proposed cut: median, 95th percentile, share within 1 s and 3 s
  (what the user feels: how much each cut must be moved).
- Hit rate at a tolerance (the usual measure of boundary detection in music research): a proposed cut is a hit
  when it is within the tolerance of a true cut not already taken; precision = hits / proposed, recall = hits /
  true, F = their harmonic mean.
"""

from __future__ import annotations

from collections.abc import Sequence

import numpy as np


def nearest_errors(true: Sequence[float], proposed: Sequence[float]) -> np.ndarray:
    if not len(true):
        return np.zeros(0)
    if not len(proposed):
        return np.full(len(true), np.inf)
    p = np.sort(np.asarray(proposed, float))
    t = np.asarray(true, float)
    i = np.clip(np.searchsorted(p, t), 1, len(p) - 1) if len(p) > 1 else np.zeros(len(t), int)
    left = np.abs(t - p[np.maximum(i - 1, 0)])
    right = np.abs(t - p[i])
    return np.minimum(left, right)


def hits(true: Sequence[float], proposed: Sequence[float], tolerance: float) -> int:
    """Greedy one-to-one matching, closest pairs first."""
    pairs = sorted((abs(t - p), ti, pi) for ti, t in enumerate(true) for pi, p in enumerate(proposed)
                   if abs(t - p) <= tolerance)
    used_t, used_p, n = set(), set(), 0
    for _, ti, pi in pairs:
        if ti not in used_t and pi not in used_p:
            used_t.add(ti)
            used_p.add(pi)
            n += 1
    return n


def evaluate(true: Sequence[float], proposed: Sequence[float]) -> dict[str, float]:
    err = nearest_errors(true, proposed)
    finite = err[np.isfinite(err)]
    out: dict[str, float] = {
        "true_cuts": len(true),
        "proposed_cuts": len(proposed),
        "median_error": float(np.median(finite)) if len(finite) else float("inf"),
        "p95_error": float(np.percentile(finite, 95)) if len(finite) else float("inf"),
        "within_1s": float(np.mean(err <= 1.0)) if len(err) else 0.0,
        "within_3s": float(np.mean(err <= 3.0)) if len(err) else 0.0,
    }
    for tol in (0.5, 3.0):
        h = hits(true, proposed, tol)
        precision = h / len(proposed) if proposed else 0.0
        recall = h / len(true) if true else 0.0
        f = 2 * precision * recall / (precision + recall) if precision + recall else 0.0
        out[f"precision@{tol}"], out[f"recall@{tol}"], out[f"f@{tol}"] = precision, recall, f
    return out
