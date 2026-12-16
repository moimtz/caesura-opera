"""Cuts copied from one recording to another: the clock of many files, and the path that may skip."""

import numpy as np

from caesura_analysis import alignment, audio
from caesura_analysis.tasks.audio_cuts.features import HOP, Frames
from caesura_analysis.tasks.template_cuts import transfer


def test_short_files_do_not_make_the_clock_run_late(monkeypatch):
    """MP3 files decode a little shorter than they say."""
    monkeypatch.setattr(audio, "decode_file", lambda path, rate, start, length: np.ones(int(length * rate) - 300, np.float32))
    files = [{"path": f"{k}.mp3", "duration": 10.0123} for k in range(70)]
    total = sum(len(x) for x in audio.stream(files, 8000, 4.0))
    assert abs(total / 8000 - 70 * 10.0123) < 0.01


def _music(seconds: float, seed: int) -> np.ndarray:
    """Chroma of a made-up piece: a new chord every half second."""
    rng = np.random.default_rng(seed)
    chords = rng.dirichlet(np.full(12, 0.25), int(seconds * 2))
    return np.repeat(chords, int(0.5 / HOP), axis=0)


def _frames(chroma: np.ndarray, quiet: np.ndarray | None = None) -> Frames:
    n = len(chroma)
    level = np.full(n, -20.0, np.float32)
    if quiet is not None:
        level[quiet] = -90
    rng = np.random.default_rng(5)
    bands = ((chroma @ np.random.default_rng(1).normal(0, 1, (12, 8))) + rng.normal(0, 0.05, (n, 8))).astype(np.float32)
    return Frames(HOP, level, np.full(n, 0.02, np.float32), chroma.astype(np.float32), bands)


def _slower(chroma: np.ndarray, factor: float) -> np.ndarray:
    return chroma[(np.arange(int(len(chroma) * factor)) / factor).astype(int)]


def test_sections_are_found_in_another_performance(monkeypatch):
    """Slower, with applause after the first number, the third one left out, and a semitone lower."""
    parts = [_music(60, 1), _music(50, 2), _music(40, 3), _music(60, 4)]
    old = _frames(np.concatenate(parts))
    noise = np.random.default_rng(9).dirichlet(np.ones(12) * 30, int(15 / HOP))
    played = [_slower(parts[0], 1.1), noise, _slower(parts[1], 0.95), _slower(parts[3], 1.08)]
    new = _frames(np.roll(np.concatenate(played), -1, axis=1))
    starts = np.cumsum([0] + [len(p) for p in played]) * HOP
    template = {"files": ["old"], "sections": [
        {"title": t, "start": a, "end": b} for t, a, b in (("one", 0, 60), ("two", 60, 110), ("three", 110, 150),
                                                           ("four", 150, 210))]}
    monkeypatch.setattr(transfer.features, "compute", lambda files: old if files == ["old"] else new)
    result = transfer.transfer(template, ["new"])
    found = {s["title"]: s for s in result["sections"]}
    assert result["shift"] == 1
    assert [s["found"] for s in result["sections"]] == [True, True, False, True]
    assert abs(found["one"]["start"]) < 0.5
    assert abs(found["two"]["start"] - starts[2]) < 0.5  # after the applause, not before it
    assert abs(found["four"]["start"] - starts[3]) < 0.5
    assert all(alignment.COARSE <= s["end"] - s["start"] for s in result["sections"] if s["found"])
