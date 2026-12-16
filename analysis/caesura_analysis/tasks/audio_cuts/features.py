"""Frame features of a whole work, computed in chunks: level, spectral flatness (applause is noise-like), chroma
(harmony) and band energies (timbre). One row every HOP seconds. Cached by the files' paths and durations."""

from __future__ import annotations

import hashlib
import json
import os
import sys
from dataclasses import dataclass
from pathlib import Path

import numpy as np

from caesura_analysis.audio import stream

RATE = 8000
HOP = 0.05  # seconds between frames
N_FFT = 1024
VERSION = 2  # raise when the features change, so old caches are not used


@dataclass
class Frames:
    hop: float
    level: np.ndarray  # dB (RMS), per frame
    flatness: np.ndarray  # 0..1: 1 = white noise (applause), low = tones
    chroma: np.ndarray  # (frames, 12), each row sums to 1
    bands: np.ndarray  # (frames, 8) log energies of octave bands

    @property
    def duration(self) -> float:
        return len(self.level) * self.hop


def _cache_dir() -> Path:
    if os.environ.get("CAESURA_CACHE_DIR"):
        return Path(os.environ["CAESURA_CACHE_DIR"]) / "analysis"
    base = os.environ.get("LOCALAPPDATA") if sys.platform == "win32" else None
    return Path(base or Path.home() / ".cache") / "caesura-opera" / "cache" / "analysis"


def _key(files: list[dict]) -> str:
    text = json.dumps([[f["path"], round(float(f["duration"]), 3)] for f in files]) + f"v{VERSION}"
    return hashlib.sha1(text.encode()).hexdigest()[:16]


def _maps() -> tuple[np.ndarray, np.ndarray]:
    """Pitch class of each FFT bin (55 Hz..2 kHz, else -1) and octave band of each bin (8 bands from 31 Hz)."""
    freqs = np.fft.rfftfreq(N_FFT, 1 / RATE)
    pitch = np.full(len(freqs), -1)
    ok = (freqs >= 55) & (freqs <= 2000)
    pitch[ok] = np.round(12 * np.log2(freqs[ok] / 440.0) + 9).astype(int) % 12
    band = np.clip(np.floor(np.log2(np.maximum(freqs, 1) / 31.25)).astype(int), -1, 7)
    band[freqs < 31.25] = -1
    return pitch, band


def _chunk_features(x: np.ndarray) -> tuple[np.ndarray, ...]:
    hop = int(RATE * HOP)
    n = max(0, (len(x) - N_FFT) // hop + 1)
    if n == 0:
        return (np.zeros(0),) * 2 + (np.zeros((0, 12)), np.zeros((0, 8)))
    idx = np.arange(N_FFT)[None, :] + hop * np.arange(n)[:, None]
    frames = x[idx] * np.hanning(N_FFT).astype(np.float32)
    rms = np.sqrt(np.mean(np.square(x[idx]), axis=1))
    level = 20 * np.log10(rms + 1e-7)
    power = np.abs(np.fft.rfft(frames, axis=1)) ** 2 + 1e-12
    useful = power[:, 4:400]  # ~30 Hz .. 3 kHz
    flatness = np.exp(np.mean(np.log(useful), axis=1)) / np.mean(useful, axis=1)
    pitch, band = _maps()
    chroma = np.stack([power[:, pitch == k].sum(axis=1) for k in range(12)], axis=1)
    chroma /= chroma.sum(axis=1, keepdims=True) + 1e-12
    bands = np.log10(np.stack([power[:, band == k].sum(axis=1) for k in range(8)], axis=1) + 1e-9)
    return level, flatness, chroma, bands


def compute(files: list[dict], use_cache: bool = True) -> Frames:
    """The features of the work timeline (the files one after the other)."""
    path = _cache_dir() / f"frames-{_key(files)}.npz"
    if use_cache and path.exists():
        z = np.load(path)
        return Frames(float(z["hop"]), z["level"], z["flatness"], z["chroma"], z["bands"])
    parts = []
    carry = np.zeros(0, np.float32)
    for chunk in stream(files, RATE):
        x = np.concatenate([carry, chunk])
        hop = int(RATE * HOP)
        n = max(0, (len(x) - N_FFT) // hop + 1)
        parts.append(_chunk_features(x))
        carry = x[n * hop:]  # the samples not yet covered by a whole hop start
    level, flatness, chroma, bands = (np.concatenate([p[i] for p in parts]) for i in range(4))
    frames = Frames(HOP, level.astype(np.float32), flatness.astype(np.float32), chroma.astype(np.float32),
                    bands.astype(np.float32))
    if use_cache:
        path.parent.mkdir(parents=True, exist_ok=True)
        np.savez_compressed(path, hop=HOP, level=frames.level, flatness=frames.flatness, chroma=frames.chroma,
                            bands=frames.bands)
    return frames
