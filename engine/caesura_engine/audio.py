"""Audio files: ffmpeg/ffprobe, hashes, and the work timeline (the input files played one after the other)."""

from __future__ import annotations

import hashlib
import json
import os
import shutil
import subprocess
from dataclasses import dataclass
from pathlib import Path


class ToolMissing(RuntimeError):
    pass


# Windows: ffmpeg and ffprobe run without opening a console window (the engine itself has none under pythonw).
_NO_WINDOW = {"creationflags": subprocess.CREATE_NO_WINDOW} if os.name == "nt" else {}


def run_tool(cmd: list[str], **kwargs) -> subprocess.CompletedProcess:
    """subprocess.run for ffmpeg/ffprobe, never showing a window."""
    return subprocess.run(cmd, **_NO_WINDOW, **kwargs)


def tool(name: str) -> str:
    """Path of ffmpeg or ffprobe: the folder in CAESURA_FFMPEG_DIR, else the PATH."""
    folder = os.environ.get("CAESURA_FFMPEG_DIR")
    if folder:
        for candidate in (Path(folder) / name, Path(folder) / f"{name}.exe"):
            if candidate.exists():
                return str(candidate)
    found = shutil.which(name)
    if not found:
        raise ToolMissing(f"{name} not found: put it on the PATH or set CAESURA_FFMPEG_DIR")
    return found


def sha256(path: Path, chunk: int = 1 << 20) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        while block := f.read(chunk):
            h.update(block)
    return h.hexdigest()


@dataclass(frozen=True)
class Probe:
    duration: float
    tags: dict[str, str]


def probe(path: Path) -> Probe:
    """Duration and container tags (lower-case keys) of an audio file."""
    out = run_tool(
        [tool("ffprobe"), "-v", "error", "-show_entries", "format=duration:format_tags", "-of", "json", str(path)],
        capture_output=True, text=True, encoding="utf-8", check=True,
    )
    fmt = json.loads(out.stdout).get("format", {})
    tags = {k.lower(): v for k, v in (fmt.get("tags") or {}).items()}
    return Probe(float(fmt["duration"]), tags)


@dataclass(frozen=True)
class Piece:
    path: str
    start: float  # seconds inside the file
    end: float


def pieces(audio: list[dict], start: float, end: float) -> list[Piece]:
    """The parts of the input files that make the span [start, end) of the work timeline."""
    out: list[Piece] = []
    offset = 0.0
    for f in audio:
        f_start = f.get("offset", offset)
        f_end = f_start + f["duration"]
        lo, hi = max(start, f_start), min(end, f_end)
        if hi - lo > 1e-6:
            out.append(Piece(f["path"], lo - f_start, hi - f_start))
        offset = f_end
    return out


def total_duration(audio: list[dict]) -> float:
    last = audio[-1]
    return last.get("offset", sum(f["duration"] for f in audio[:-1])) + last["duration"]
