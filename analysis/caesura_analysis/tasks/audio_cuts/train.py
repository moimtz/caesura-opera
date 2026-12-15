"""Training and honest evaluation of the audio cuts on the references (operas cut by hand).

Leave one opera out: train on the others, measure on it, for each one. The threshold of the scores is chosen on
the training operas (the best F at 3 s)."""

from __future__ import annotations

import os
import sys
from pathlib import Path
from typing import Any

import numpy as np

from caesura_analysis.evaluation import metrics, reference
from caesura_analysis.tasks.audio_cuts import candidates, features
from caesura_analysis.tasks.audio_cuts.ranker import Model, choose, fit, labels  # noqa: F401


def model_path() -> Path:
    """Where the trained model is kept: the user's data (it comes from their library), never in git."""
    if os.environ.get("CAESURA_MODEL_DIR"):
        return Path(os.environ["CAESURA_MODEL_DIR"]) / "audio_cuts.pkl"
    base = os.environ.get("LOCALAPPDATA") if sys.platform == "win32" else None
    return Path(base or Path.home() / ".local" / "share") / "caesura-opera" / "models" / "audio_cuts.pkl"


def dataset(ref: dict[str, Any]) -> tuple[candidates.Candidates, np.ndarray, list[float]]:
    cands = candidates.find(features.compute(ref["files"]))
    true = reference.cuts(ref)
    return cands, labels(cands.times, true), true


def coverage(cands: candidates.Candidates, true: list[float]) -> dict[str, float]:
    """The ceiling: share of true cuts with a candidate within 1 s / 3 s."""
    err = metrics.nearest_errors(true, cands.times)
    return {"candidates": len(cands.times), "covered_1s": float(np.mean(err <= 1)), "covered_3s": float(np.mean(err <= 3))}


def pick(model: Model, cands: candidates.Candidates, duration: float) -> list[tuple[float, float]]:
    """How many cuts: as many as the typical section length allows in this duration, above a low threshold."""
    limit = max(1, int(round(duration / model.section_length)) - 1)
    return choose(cands.times, model.score(cands.features), model.threshold, limit=limit)


def _best_threshold(model: Model, data, durations: list[float]) -> float:
    best, best_f = 0.05, -1.0
    for thr in np.linspace(0.02, 0.9, 45):
        model.threshold = float(thr)
        fs = [metrics.evaluate(true, [t for t, _ in pick(model, cands, dur)])["f@3.0"]
              for (cands, _, true), dur in zip(data, durations)]
        if np.mean(fs) > best_f:
            best, best_f = float(thr), float(np.mean(fs))
    return best


def train(refs: list[dict[str, Any]], data=None) -> Model:
    data = data or [dataset(r) for r in refs]
    x = np.vstack([d[0].features for d in data])
    y = np.concatenate([d[1] for d in data])
    model = fit(x, y)
    model.section_length = float(sum(r["duration"] for r in refs) / sum(len(r["sections"]) for r in refs))
    model.threshold = _best_threshold(model, data, [r["duration"] for r in refs])
    model.trained_on = [r["title"] for r in refs]
    return model


def predict(model: Model, files: list[dict]) -> list[tuple[float, float]]:
    f = features.compute(files)
    return pick(model, candidates.find(f), f.duration)


def crossval(refs: list[dict[str, Any]]) -> list[dict[str, Any]]:
    data = [dataset(r) for r in refs]
    out = []
    for i, ref in enumerate(refs):
        train_refs = [r for j, r in enumerate(refs) if j != i]
        model = train(train_refs, [d for j, d in enumerate(data) if j != i])
        cands, _, true = data[i]
        picked = [t for t, _ in pick(model, cands, ref["duration"])]
        out.append({"opera": ref["title"], "threshold": model.threshold, **coverage(cands, true),
                    **metrics.evaluate(true, picked)})
    return out


def crossval_adaptive(refs: list[dict[str, Any]], confirmed: float = 0.3, weight: float = 3.0) -> list[dict[str, Any]]:
    """What learning from the user's confirmations would give: for each opera, train on the others plus the first
    `confirmed` share of this one (as if the user had confirmed those cuts; their examples weigh `weight` times
    more), then measure only on the rest of the opera."""
    data = [dataset(r) for r in refs]
    out = []
    for i, ref in enumerate(refs):
        cands, y, true = data[i]
        split = ref["duration"] * confirmed
        seen = cands.times < split
        others = [d for j, d in enumerate(data) if j != i]
        x = np.vstack([d[0].features for d in others] + [cands.features[seen]])
        yy = np.concatenate([d[1] for d in others] + [y[seen]])
        w = np.concatenate([np.ones(sum(len(d[1]) for d in others)), np.full(int(seen.sum()), weight)])
        model = fit(x, yy, w)
        train_refs = [r for j, r in enumerate(refs) if j != i]
        model.section_length = float(sum(r["duration"] for r in train_refs) / sum(len(r["sections"]) for r in train_refs))
        model.threshold = _best_threshold(model, others, [r["duration"] for r in train_refs])
        rest = ~seen
        rest_c = candidates.Candidates(cands.times[rest], cands.features[rest], [k for k, s in zip(cands.kinds, rest) if s])
        rest_true = [t for t in true if t >= split]
        picked = [t for t, _ in pick(model, rest_c, ref["duration"] - split)]
        out.append({"opera": ref["title"], **metrics.evaluate(rest_true, picked)})
    return out
