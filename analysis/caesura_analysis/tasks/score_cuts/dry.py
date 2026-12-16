"""Hearing a dry recitative: a voice over a few chords of the harpsichord does not sound like an orchestra. Learnt from the
titles of operas cut by hand ("... - Recitativo"), it tells the walk on which side of a change of forces the music is."""

from __future__ import annotations

import re
from typing import Any

import numpy as np
from scipy import ndimage

from caesura_analysis import alignment
from caesura_analysis.tasks.audio_cuts.features import Frames
from caesura_analysis.tasks.score_cuts.follow import STEP

_DRY = re.compile(r"recitativo\b(?!.*(accompagnat|strumentat|ed aria|e aria))", re.IGNORECASE)


def table(frames: Frames) -> np.ndarray:
    """What each step of the recording sounds like, over a few seconds: how loud and how even, how thick, how noisy."""
    group = int(round(STEP / frames.hop))
    n = len(frames.level) // group
    level = np.maximum(frames.level[:n * group] - alignment.loudness(frames), -60).reshape(n, group)
    bands = frames.bands[:n * group].reshape(n, group, 8).mean(axis=1)
    shape = bands - bands.mean(axis=1, keepdims=True)
    chroma = frames.chroma[:n * group].reshape(n, group, 12).mean(axis=1)
    chroma = chroma / (chroma.sum(axis=1, keepdims=True) + 1e-9)
    thick = -(chroma * np.log(chroma + 1e-9)).sum(axis=1)
    base = np.column_stack([level.mean(axis=1), level.max(axis=1), level.min(axis=1), level.std(axis=1), thick,
                            np.log(frames.flatness[:n * group].reshape(n, group).mean(axis=1) + 1e-4), shape])
    short = int(6 / STEP)
    mean = ndimage.uniform_filter1d(base, short, axis=0)
    spread = np.sqrt(np.maximum(0, ndimage.uniform_filter1d(base ** 2, short, axis=0) - mean ** 2))
    return np.hstack([mean, spread, ndimage.uniform_filter1d(base, int(20 / STEP), axis=0)]).astype(np.float32)


def titles(ref: dict[str, Any], count: int) -> np.ndarray:
    """1 where the user's title says recitative, 0 elsewhere, for each step."""
    out = np.zeros(count, bool)
    for s in ref["sections"]:
        if _DRY.search(s["title"]):
            out[int(s["start"] / STEP):int(s["end"] / STEP)] = True
    return out


def learn(refs: list[dict[str, Any]], heard: list[Frames]):
    """The ear: None when no opera has dry recitatives."""
    from sklearn.ensemble import HistGradientBoostingClassifier

    x, y = [], []
    for ref, frames in zip(refs, heard):
        rows = table(frames)
        own = titles(ref, len(rows))
        x.append(rows[::2])
        y.append(own[::2])
    x, y = np.vstack(x), np.concatenate(y)
    if y.mean() < 0.02:
        return None
    weight = np.where(y, (len(y) - y.sum()) / y.sum(), 1.0)
    return HistGradientBoostingClassifier(max_iter=150, learning_rate=0.06, max_leaf_nodes=12, min_samples_leaf=80,
                                          l2_regularization=2, random_state=0).fit(x, y, sample_weight=weight)


def hear(ear, frames: Frames) -> np.ndarray | None:
    """How much each step sounds like a dry recitative, 0 to 1."""
    return None if ear is None else ear.predict_proba(table(frames))[:, 1].astype(np.float32)
