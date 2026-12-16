"""Audio reading for the analysis tasks: ffprobe, and decoding through ffmpeg in chunks (a whole opera never sits
in memory at a high rate). The analysis does not import the engine: it has its own small copy of what it needs."""

from __future__ import annotations

import json
import os
import shutil
import subprocess
from collections.abc import Iterator
from dataclasses import dataclass
from pathlib import Path

import numpy as np

_NO_WINDOW = {"creationflags": subprocess.CREATE_NO_WINDOW} if os.name == "nt" else {}


def tool(name: str) -> str:
    folder = os.environ.get("CAESURA_FFMPEG_DIR")
    if folder:
        for candidate in (Path(folder) / name, Path(folder) / f"{name}.exe"):
            if candidate.exists():
                return str(candidate)
    found = shutil.which(name)
    if not found:
        raise RuntimeError(f"{name} not found: put it on the PATH or set CAESURA_FFMPEG_DIR")
    return found


def run_tool(cmd: list[str], **kwargs) -> subprocess.CompletedProcess:
    return subprocess.run(cmd, **_NO_WINDOW, **kwargs)


@dataclass(frozen=True)
class Probe:
    duration: float
    tags: dict[str, str]


def probe(path: Path) -> Probe:
    out = run_tool([tool("ffprobe"), "-v", "error", "-show_entries", "format=duration:format_tags", "-of", "json",
                    str(path)], capture_output=True, text=True, encoding="utf-8", check=True)
    fmt = json.loads(out.stdout).get("format", {})
    return Probe(float(fmt["duration"]), {k.lower(): v for k, v in (fmt.get("tags") or {}).items()})


def decode_file(path: str, rate: int, start: float = 0.0, duration: float | None = None) -> np.ndarray:
    cmd = [tool("ffmpeg"), "-v", "error", "-ss", f"{start:.6f}"]
    if duration is not None:
        cmd += ["-t", f"{duration:.6f}"]
    cmd += ["-i", path, "-ac", "1", "-ar", str(rate), "-f", "f32le", "-"]
    return np.frombuffer(run_tool(cmd, capture_output=True, check=True).stdout, dtype=np.float32)


def stream(files: list[dict], rate: int, chunk_seconds: float = 120.0) -> Iterator[np.ndarray]:
    """The work timeline (the files one after the other) as mono float32 chunks of about `chunk_seconds`.

    Each file takes exactly its declared duration: an MP3 decodes a few hundredths shorter than its header says, and
    over the tracks of an opera the clock would run seconds late."""
    due = given = 0
    for f in files:
        duration = float(f["duration"])
        begun = due / rate
        t = 0.0
        while t < duration - 1e-6:
            length = min(chunk_seconds, duration - t)
            t += length
            wanted = int(round((begun + t) * rate)) - given
            x = decode_file(f["path"], rate, t - length, length)[:wanted]
            yield np.pad(x, (0, wanted - len(x))) if len(x) < wanted else x
            given += wanted
        due = int(round((begun + duration) * rate))
