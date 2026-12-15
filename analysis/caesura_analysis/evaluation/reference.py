"""A reference opera: the tracks the user cut by hand, in track order, make the work timeline, and the limits
between them are the true cuts. Nothing is copied: the reference keeps the paths of the files.

    python -m caesura_analysis reference "<library>/MOZART, Wolfgang Amadeus/Operas/Don Giovanni"

writes data/reference/<slug>.json (data/ is not in git: it has the paths of your library).
"""

from __future__ import annotations

import json
import re
import unicodedata
from pathlib import Path
from typing import Any

from caesura_analysis import REPO_ROOT
from caesura_analysis.audio import probe

AUDIO = {".mp3", ".flac", ".wav", ".m4a", ".ogg"}
REFERENCE_DIR = REPO_ROOT / "data" / "reference"


def slug(text: str) -> str:
    plain = unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode()
    return re.sub(r"[^a-z0-9]+", "_", plain.lower()).strip("_")


def _track(tags: dict[str, str]) -> int | None:
    m = re.match(r"\d+", tags.get("track", ""))
    return int(m.group()) if m else None


def build(work_folder: Path) -> dict[str, Any]:
    """The tracks of a work folder (its act subfolders included), ordered by their track tag."""
    tracks = []
    for path in sorted(work_folder.rglob("*")):
        if path.suffix.lower() not in AUDIO:
            continue
        info = probe(path)
        act = path.parent.name if path.parent != work_folder else ""
        tracks.append({"path": str(path).replace("\\", "/"), "duration": info.duration, "track": _track(info.tags),
                       "title": info.tags.get("title", path.stem), "act": act})
    if not tracks:
        raise ValueError(f"no audio files in {work_folder}")
    if any(t["track"] is None for t in tracks):
        raise ValueError("every file needs a track tag (the order of the work)")
    tracks.sort(key=lambda t: t["track"])
    offset = 0.0
    for t in tracks:
        t["offset"] = round(offset, 6)
        offset += t["duration"]
    return {
        "title": work_folder.name,
        "duration": round(offset, 6),
        "files": [{"path": t["path"], "duration": t["duration"], "offset": t["offset"]} for t in tracks],
        "sections": [{"track": t["track"], "act": t["act"], "title": t["title"], "start": t["offset"],
                      "end": round(t["offset"] + t["duration"], 6)} for t in tracks],
    }


def cuts(reference: dict[str, Any]) -> list[float]:
    """The true cuts: every section start but the first (the start of the work is not a cut)."""
    return [s["start"] for s in reference["sections"][1:]]


def save(reference: dict[str, Any], folder: Path = REFERENCE_DIR) -> Path:
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / f"{slug(reference['title'])}.json"
    path.write_text(json.dumps(reference, ensure_ascii=False, indent=1), encoding="utf-8")
    return path


def load(path: Path) -> dict[str, Any]:
    return json.loads(path.read_text(encoding="utf-8"))
