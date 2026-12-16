"""Which candidates are cuts: gradient-boosted trees (scikit-learn) on the candidates' features, trained on operas
cut by hand (and later on the user's confirmations), then a greedy choice of the best ones, apart from each other.
The trees are kept with pickle in the user's data folder (they come from the user's library)."""

from __future__ import annotations

import json
import pickle
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np

from caesura_analysis.tasks.audio_cuts.candidates import FEATURE_NAMES

LABEL_TOLERANCE = 0.75  # seconds: a candidate this close to a true cut is a positive example
MIN_GAP = 6.0  # seconds: two cuts are never closer than this


@dataclass
class Model:
    classifier: object  # sklearn HistGradientBoostingClassifier
    threshold: float = 0.5
    trained_on: list[str] = field(default_factory=list)
    section_length: float = 150.0  # seconds: the typical section length seen in training (sets how many cuts)
    features: list[str] = field(default_factory=lambda: list(FEATURE_NAMES))

    def score(self, x: np.ndarray) -> np.ndarray:
        if len(x) == 0:
            return np.zeros(0)
        return self.classifier.predict_proba(x)[:, 1]

    def save(self, path: Path) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        with open(path, "wb") as f:
            pickle.dump(self, f)
        path.with_suffix(".json").write_text(json.dumps(
            {"trained_on": self.trained_on, "threshold": self.threshold, "section_length": self.section_length,
             "features": self.features}, indent=1), encoding="utf-8")

    @staticmethod
    def load(path: Path, names: list[str] | None = None) -> "Model":
        with open(path, "rb") as f:
            model = pickle.load(f)
        if model.features != (names or FEATURE_NAMES):
            raise ValueError("the model was trained with other features: train it again")
        return model


def labels(times: np.ndarray, true_cuts: list[float], tolerance: float = LABEL_TOLERANCE) -> np.ndarray:
    if len(times) == 0 or not true_cuts:
        return np.zeros(len(times))
    t = np.asarray(true_cuts)
    return (np.min(np.abs(times[:, None] - t[None, :]), axis=1) <= tolerance).astype(float)


def fit(x: np.ndarray, y: np.ndarray, sample_weight: np.ndarray | None = None) -> Model:
    """Gradient-boosted trees; positives weighted as much as all the negatives together."""
    from sklearn.ensemble import HistGradientBoostingClassifier

    pos = max(1.0, float(y.sum()))
    w = np.where(y > 0, (len(y) - pos) / pos, 1.0) * (sample_weight if sample_weight is not None else 1.0)
    clf = HistGradientBoostingClassifier(max_iter=300, learning_rate=0.05, max_leaf_nodes=15, min_samples_leaf=20,
                                         l2_regularization=1.0, random_state=0)
    clf.fit(x, y, sample_weight=w)
    return Model(clf)


def choose(times: np.ndarray, scores: np.ndarray, threshold: float, min_gap: float = MIN_GAP,
           limit: int | None = None) -> list[tuple[float, float]]:
    """The best candidates first, skipping any closer than min_gap to one already chosen: [(time, score)]."""
    chosen: list[tuple[float, float]] = []
    for i in np.argsort(-scores):
        if scores[i] < threshold or (limit is not None and len(chosen) >= limit):
            break
        if all(abs(times[i] - t) >= min_gap for t, _ in chosen):
            chosen.append((float(times[i]), float(scores[i])))
    return sorted(chosen)
