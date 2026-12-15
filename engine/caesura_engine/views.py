"""Pictures of the audio for the app: the energy overview of the whole work and image tiles per zoom level
(log-frequency spectrogram C1-C8, waveform). Cached in the project's cache folder, keyed by the audio's hashes."""

from __future__ import annotations

import hashlib
import json
import struct
import zlib
from pathlib import Path

import numpy as np

from caesura_engine.audio import pieces, run_tool, tool, total_duration

TILE_WIDTH = 512
SPECTRO_ROWS = 168  # 7 octaves x 24 rows (quarter tones), C1 .. C8
C1 = 32.7032
WAVE_HEIGHT = 128
ZOOMS = (2, 8, 30, 120, 600, 2400)  # seconds per tile (the last ones show a whole act or work)
OVERVIEW_HOP = 0.5
LAYERS = ("spectrogram", "waveform")


def _audio_key(audio: list[dict]) -> str:
    return hashlib.sha1("".join(f["sha256"] for f in audio).encode()).hexdigest()[:16]


def decode(audio: list[dict], start: float, end: float, rate: int) -> np.ndarray:
    """Mono float32 samples of [start, end) of the work timeline (zeros past the end)."""
    chunks = []
    for p in pieces(audio, max(0.0, start), end):
        out = run_tool(
            [tool("ffmpeg"), "-v", "error", "-ss", f"{p.start:.6f}", "-t", f"{p.end - p.start:.6f}", "-i", p.path,
             "-ac", "1", "-ar", str(rate), "-f", "f32le", "-"],
            capture_output=True, check=True,
        )
        chunks.append(np.frombuffer(out.stdout, dtype=np.float32))
    samples = np.concatenate(chunks) if chunks else np.zeros(0, np.float32)
    want = int(round((end - start) * rate))
    if len(samples) < want:
        samples = np.pad(samples, (0, want - len(samples)))
    return samples[:want]


# ---------------------------------------------------------------------------------------------- overview

def overview(audio: list[dict], cache: Path, hop: float = OVERVIEW_HOP) -> dict:
    """RMS energy (0-1) every `hop` seconds over the whole work: {"hop", "duration", "rms"}."""
    path = cache / f"overview-{_audio_key(audio)}-{hop}.json"
    if path.exists():
        return json.loads(path.read_text(encoding="utf-8"))
    rate = 2000  # energy only: a low rate keeps 3 hours in memory (~90 MB)
    total = total_duration(audio)
    samples = decode(audio, 0.0, total, rate)
    n = int(rate * hop)
    count = max(1, len(samples) // n)
    frames = samples[: count * n].reshape(count, n)
    rms = np.sqrt(np.mean(np.square(frames), axis=1))
    peak = float(rms.max()) or 1.0
    data = {"hop": hop, "duration": total, "rms": [round(float(v / peak), 4) for v in rms]}
    cache.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data), encoding="utf-8")
    return data


# ---------------------------------------------------------------------------------------------- tiles

def _lut() -> np.ndarray:
    """256 colours from black through purple and orange to pale yellow (magma-like)."""
    anchors = np.array([[0, 0, 4], [40, 11, 84], [101, 21, 110], [159, 42, 99], [212, 72, 66],
                        [245, 125, 21], [250, 193, 39], [252, 253, 191]], dtype=float)
    x = np.linspace(0, 1, len(anchors))
    t = np.linspace(0, 1, 256)
    return np.stack([np.interp(t, x, anchors[:, c]) for c in range(3)], axis=1).astype(np.uint8)


LUT = _lut()


def png(rgb: np.ndarray) -> bytes:
    """A PNG file from an (h, w, 3) uint8 array."""
    h, w, _ = rgb.shape
    raw = b"".join(b"\x00" + rgb[y].tobytes() for y in range(h))

    def chunk(kind: bytes, data: bytes) -> bytes:
        return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data) & 0xFFFFFFFF)

    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 2, 0, 0, 0))
            + chunk(b"IDAT", zlib.compress(raw, 6)) + chunk(b"IEND", b""))


def spectrogram(samples: np.ndarray, rate: int, frames: int, n_fft: int = 8192) -> np.ndarray:
    """(SPECTRO_ROWS, frames) levels 0-255: magnitude in dB on a log-frequency axis, low notes at the bottom."""
    hop = (len(samples) - n_fft) / max(1, frames - 1)
    window = np.hanning(n_fft).astype(np.float32)
    starts = (np.arange(frames) * hop).astype(int)
    stack = np.stack([samples[s:s + n_fft] * window for s in starts])
    mag = np.abs(np.fft.rfft(stack, axis=1))
    freqs = np.fft.rfftfreq(n_fft, 1 / rate)
    rows = C1 * 2 ** (np.arange(SPECTRO_ROWS) / 24)
    db = 20 * np.log10(np.maximum(mag, 1e-9) / (n_fft / 4))
    grid = np.stack([np.interp(rows, freqs, frame) for frame in db], axis=1)  # (rows, frames)
    level = np.clip((grid + 80) / 80, 0, 1)
    return (level[::-1] * 255).astype(np.uint8)


def tile(audio: list[dict], cache: Path, layer: str, zoom: int, index: int) -> bytes:
    """One PNG tile: `zoom` seconds of audio from index * zoom, TILE_WIDTH pixels wide."""
    if layer not in LAYERS or zoom not in ZOOMS or index < 0:
        raise ValueError("unknown layer, zoom or index")
    path = cache / "tiles" / _audio_key(audio) / layer / str(zoom) / f"{index}.png"
    if path.exists():
        return path.read_bytes()
    start = index * zoom
    if layer == "spectrogram":
        rate, n_fft = (22050, 8192) if zoom <= 120 else (11025, 4096)  # far zooms: less detail, much less work
        pad = n_fft / 2 / rate
        samples = decode(audio, start - pad, start + zoom + pad, rate) if start >= pad else np.concatenate(
            [np.zeros(int(round((pad - start) * rate)), np.float32), decode(audio, 0.0, start + zoom + pad, rate)])
        levels = spectrogram(samples, rate, TILE_WIDTH, n_fft)
        rgb = LUT[levels]
    else:
        rate = 8000 if zoom <= 120 else 1000
        samples = decode(audio, start, start + zoom, rate)
        cols = samples.reshape(TILE_WIDTH, -1) if len(samples) % TILE_WIDTH == 0 else \
            np.resize(samples, (TILE_WIDTH, max(1, len(samples) // TILE_WIDTH)))
        lo, hi = cols.min(axis=1), cols.max(axis=1)
        y = np.arange(WAVE_HEIGHT)[:, None]
        mid = WAVE_HEIGHT / 2
        top = (mid - hi[None, :] * mid).clip(0, WAVE_HEIGHT - 1)
        bottom = (mid - lo[None, :] * mid).clip(0, WAVE_HEIGHT - 1)
        mask = (y >= np.floor(top)) & (y <= np.ceil(bottom))
        rgb = np.zeros((WAVE_HEIGHT, TILE_WIDTH, 3), np.uint8)
        rgb[mask] = (120, 190, 200)
    data = png(np.ascontiguousarray(rgb))
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data)
    return data
