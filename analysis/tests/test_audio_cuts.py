"""Audio cuts: candidates on synthetic sound, the choice of the best ones, and a model trained and kept."""

import numpy as np
import pytest

from caesura_analysis.tasks.audio_cuts import candidates
from caesura_analysis.tasks.audio_cuts.features import HOP, Frames
from caesura_analysis.tasks.audio_cuts.ranker import Model, choose, fit, labels


def _frames(levels_db: list[tuple[float, float]], noise_from: float | None = None) -> Frames:
    """Frames from (seconds, dB) pieces; optional applause-like noise (high flatness) from a time on."""
    level = np.concatenate([np.full(int(s / HOP), db, np.float32) for s, db in levels_db])
    n = len(level)
    flat = np.full(n, 0.02, np.float32)
    if noise_from is not None:
        flat[int(noise_from / HOP):] = 0.5
    rng = np.random.default_rng(0)
    chroma = rng.dirichlet(np.ones(12), n).astype(np.float32)
    bands = rng.normal(0, 0.1, (n, 8)).astype(np.float32)
    return Frames(HOP, level, flat, chroma, bands)


def test_the_sound_coming_back_after_a_pause_is_a_candidate():
    f = _frames([(30, -20), (2, -60), (30, -20)])  # music, 2 s of silence, music: the cut is at 32 s
    c = candidates.find(f)
    assert c.features.shape == (len(c.times), len(candidates.FEATURE_NAMES))
    near = [k for t, k in zip(c.times, c.kinds) if abs(t - 32.0) <= 0.5]
    assert near and any({"rise", "dip_end"} & k for k in near)


def test_the_end_of_applause_is_a_candidate():
    f = _frames([(30, -20), (10, -25), (30, -20)], noise_from=30)  # applause from 30 s to 40 s
    f.flatness[int(40 / HOP):] = 0.02
    c = candidates.find(f)
    assert any(abs(t - 40.0) <= 0.5 and "applause_end" in k for t, k in zip(c.times, c.kinds))


def test_choose_keeps_the_best_apart():
    times = np.array([10.0, 12.0, 30.0, 31.0, 50.0])
    scores = np.array([0.9, 0.95, 0.4, 0.8, 0.1])
    assert choose(times, scores, threshold=0.3, min_gap=6) == [(12.0, 0.95), (31.0, 0.8)]
    assert len(choose(times, scores, threshold=0.0, min_gap=6, limit=1)) == 1


def test_labels_and_a_model_kept_and_loaded(tmp_path):
    rng = np.random.default_rng(1)
    x = rng.normal(size=(400, len(candidates.FEATURE_NAMES)))
    y = (x[:, 0] + 0.2 * rng.normal(size=400) > 1).astype(float)
    model = fit(x, y)
    assert np.mean((model.score(x) > 0.5) == y) > 0.9
    path = tmp_path / "audio_cuts.pkl"
    model.save(path)
    assert np.allclose(Model.load(path).score(x[:5]), model.score(x[:5]))
    assert labels(np.array([9.5, 20.0]), [10.0]).tolist() == [1.0, 0.0]


def test_a_model_with_other_features_is_refused(tmp_path):
    rng = np.random.default_rng(2)
    model = fit(rng.normal(size=(100, len(candidates.FEATURE_NAMES))), (rng.random(100) > 0.8).astype(float))
    model.features = ["old"]
    model.save(tmp_path / "m.pkl")
    with pytest.raises(ValueError):
        Model.load(tmp_path / "m.pkl")
