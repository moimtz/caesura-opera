"""A score in MusicXML as sound, to judge by ear how well it was read: wrong keys and clefs are heard at once. Plain tones that die
away, every part alike; the rhythm is that of the file, which in the scores this app reads is only near the true one."""

from __future__ import annotations

import wave
from pathlib import Path
from xml.etree import ElementTree as ET

import numpy as np

from caesura_analysis.form.reader import STEP, _root

RATE = 22050
PARTIALS = (1.0, 0.45, 0.22, 0.1, 0.05)


def notes(root: ET.Element, first: int, last: int) -> tuple[list[tuple[float, float, int]], float]:
    """(beginning, length, pitch) in quarter notes of the bars from `first` to `last` (from 1), and how long they last."""
    out, total = [], 0.0
    for part in root.iter("part"):
        divisions, move, start = 1.0, 0, 0.0
        for k, m in enumerate(part.iter("measure"), 1):
            at = last_onset = longest = 0.0
            for e in m:
                if e.tag == "attributes":
                    divisions = float(e.findtext("divisions") or divisions)
                    move = int(e.findtext("transpose/chromatic") or move)
                elif e.tag in ("backup", "forward"):
                    at += (1 if e.tag == "forward" else -1) * float(e.findtext("duration")) / divisions
                elif e.tag == "note" and e.find("grace") is None:
                    length = float(e.findtext("duration") or 0) / divisions
                    onset = last_onset if e.find("chord") is not None else at
                    p = e.find("pitch")
                    if p is not None and first <= k <= last:
                        out.append((start + onset, length, 12 * (int(p.findtext("octave")) + 1) + STEP[p.findtext("step")]
                                    + int(float(p.findtext("alter") or 0)) + move))
                    if e.find("chord") is None:
                        last_onset, at = at, at + length
                    longest = max(longest, at)
            if first <= k <= last:
                start += longest
        total = max(total, start)
    return out, total


def render(found: list[tuple[float, float, int]], total: float, tempo: float = 90.0) -> np.ndarray:
    """The sound of some notes, `tempo` quarters in a minute."""
    beat = 60.0 / tempo
    out = np.zeros(int((total * beat + 1.5) * RATE), np.float32)
    for (start, pitch), length in {(s, p): n for s, n, p in found}.items():  # two parts with the same note sound once
        size = int((length * beat + 0.25) * RATE)
        t = np.arange(size) / RATE
        hertz = 440.0 * 2 ** ((pitch - 69) / 12)
        tone = sum(a * np.sin(2 * np.pi * hertz * (k + 1) * t) for k, a in enumerate(PARTIALS) if hertz * (k + 1) < RATE / 2)
        tone *= np.exp(-t * 1.8) * np.minimum(1, t / 0.01) * np.minimum(1, (size / RATE - t) / 0.2)
        a = int(start * beat * RATE)
        out[a:a + size] += tone[:len(out) - a]
    return out / max(1e-6, float(np.abs(out).max())) * 0.9


def write(score: Path, out: Path, first: int = 1, last: int = 10 ** 6, tempo: float = 90.0) -> Path:
    found, total = notes(_root(score), first, last)
    if not found:
        raise ValueError("there are no notes in those bars")
    out.parent.mkdir(parents=True, exist_ok=True)
    with wave.open(str(out), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(RATE)
        w.writeframes((render(found, total, tempo) * 32767).astype("<i2").tobytes())
    return out
