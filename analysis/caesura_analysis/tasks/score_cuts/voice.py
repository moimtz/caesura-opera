"""The words that are sung, as a speech recogniser hears them (Whisper, on this computer). Over a harpsichord or a few quiet
instruments it understands most of them; under an orchestra, few. They are kept with their seconds: what matters is not a
faithful text, but finding in the score which line is being sung (score_cuts/words.py)."""

from __future__ import annotations

import json
import os
from collections.abc import Callable
from typing import Any

import numpy as np

from caesura_analysis.audio import stream
from caesura_analysis.tasks.audio_cuts import features

RATE = 16000
MODEL = "base"
PIECE = 28.0  # seconds given to the recogniser at once
VERSION = 1


def available() -> bool:
    try:
        import faster_whisper  # noqa: F401
    except ImportError:
        return False
    return not os.environ.get("CAESURA_NO_VOICE")


def _cut(spans: list[tuple[float, float]]) -> list[tuple[float, float]]:
    out = []
    for a, b in spans:
        count = max(1, int(np.ceil((b - a) / PIECE)))
        out += [(a + (b - a) * k / count, a + (b - a) * (k + 1) / count) for k in range(count)]
    return out


def hear(files: list[dict[str, Any]], spans: list[tuple[float, float]], language: str, model: str = MODEL,
         report: Callable[[float], None] = lambda share: None) -> list[tuple[float, float, str]]:
    """The words heard in some stretches of the recording: (start, end, word). What was heard once is kept."""
    kept = features._cache_dir() / f"voice-v{VERSION}-{model}-{language}-{features._key(files)}.json"
    known: dict[str, list] = json.loads(kept.read_text(encoding="utf-8")) if kept.exists() else {}
    pieces = [(round(a, 1), round(b, 1)) for a, b in _cut(spans)]
    missing = sorted(p for p in pieces if f"{p[0]}-{p[1]}" not in known)
    if missing:
        from faster_whisper import WhisperModel

        ear = WhisperModel(model, device="cpu", compute_type="int8", cpu_threads=max(1, (os.cpu_count() or 4) // 2))
        held, base, done = np.zeros(0, np.float32), 0, 0
        wanted = iter(missing)
        now = next(wanted, None)
        for chunk in stream(files, RATE):  # one way through the recording, keeping only what is needed
            held = np.concatenate([held, chunk])
            while now and (base + len(held)) / RATE >= now[1]:
                known[f"{now[0]}-{now[1]}"] = _words(ear, held[int(now[0] * RATE) - base:int(now[1] * RATE) - base], now[0], language)
                done += 1
                report(done / len(missing))
                if done % 20 == 0:
                    _keep(kept, known)
                now = next(wanted, None)
            first = int(now[0] * RATE) if now else base + len(held)
            drop = max(0, min(len(held), first - base))
            held, base = held[drop:], base + drop
            if now is None:
                break
        _keep(kept, known)
    return sorted(tuple(w) for p in pieces for w in known.get(f"{p[0]}-{p[1]}", []))


def _keep(path, known: dict[str, list]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    half = path.with_suffix(".part")
    half.write_text(json.dumps(known, ensure_ascii=False), encoding="utf-8")
    half.replace(path)


def _words(ear, sound: np.ndarray, start: float, language: str) -> list[list]:
    if len(sound) < RATE:
        return []
    found, _ = ear.transcribe(sound.astype(np.float32), language=language, word_timestamps=True, beam_size=1, temperature=0.0,
                              condition_on_previous_text=False)
    out = []
    for s in found:
        if s.compression_ratio > 2.4 or s.no_speech_prob > 0.8:  # the same words again and again: it hears music, not a voice
            continue
        out += [[round(start + w.start, 2), round(start + w.end, 2), w.word.strip()] for w in s.words or []]
    return out
