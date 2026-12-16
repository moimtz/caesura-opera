"""The work project on disk: one file, <name>.csra (like an Audacity project).

A .csra file is a ZIP archive with `project.json` (validated by project.schema.json) and, when there is one, the
cover (`cover.jpg` or `cover.png`) and `score_map.json`, which bar of the score sounds at each moment. Everything that can be computed again from the audio (the energy overview,
the spectrogram tiles) lives in the user's cache folder, keyed by the audio's hashes, not in the project.
"""

from __future__ import annotations

import hashlib
import json
import os
import sys
import zipfile
from functools import lru_cache
from pathlib import Path
from typing import Any

from jsonschema import Draft202012Validator

from caesura_engine import CONTRACTS_DIR
from caesura_engine.audio import probe, sha256

PROJECT_EXT = ".csra"
PROJECT_ENTRY = "project.json"
MAP_ENTRY = "score_map.json"


class InvalidProject(ValueError):
    pass


class RevisionConflict(RuntimeError):
    pass


@lru_cache(maxsize=1)
def _validator() -> Draft202012Validator:
    schema = json.loads((CONTRACTS_DIR / "project.schema.json").read_text(encoding="utf-8"))
    return Draft202012Validator(schema)


def validate(project: dict[str, Any]) -> None:
    errors = sorted(_validator().iter_errors(project), key=lambda e: list(e.absolute_path))
    if errors:
        lines = [f"{'/'.join(map(str, e.absolute_path)) or '(root)'}: {e.message}" for e in errors[:10]]
        raise InvalidProject("invalid project:\n" + "\n".join(lines))


def value(v: Any, source: str = "default", confidence: float | None = None, detail: str | None = None) -> dict:
    out: dict[str, Any] = {"value": v, "source": source}
    if confidence is not None:
        out["confidence"] = confidence
    if detail:
        out["detail"] = detail
    return out


def plain(v: Any) -> Any:
    """The plain value of a {value, source} object (or the value itself)."""
    return v.get("value") if isinstance(v, dict) and "source" in v else v


def _file_ref(path: Path) -> dict[str, Any]:
    return {"path": str(path.resolve()).replace("\\", "/"), "sha256": sha256(path)}


def cache_root() -> Path:
    """The user's cache folder for caesura-opera (CAESURA_CACHE_DIR, else %LOCALAPPDATA% or ~/.cache)."""
    if os.environ.get("CAESURA_CACHE_DIR"):
        return Path(os.environ["CAESURA_CACHE_DIR"])
    base = os.environ.get("LOCALAPPDATA") if sys.platform == "win32" else None
    return Path(base or Path.home() / ".cache") / "caesura-opera" / "cache"


def project_path(path: Path) -> Path:
    """The path with the .csra extension."""
    return path if path.suffix.lower() == PROJECT_EXT else path.with_name(path.name + PROJECT_EXT)


def _read_zip(path: Path) -> tuple[dict[str, Any], tuple[str, bytes] | None]:
    """The project and its cover (entry name, bytes) from a .csra file."""
    try:
        with zipfile.ZipFile(path) as z:
            project = json.loads(z.read(PROJECT_ENTRY).decode("utf-8"))
            names = [n for n in z.namelist() if n.startswith("cover.")]
            cover = (names[0], z.read(names[0])) if names else None
    except (zipfile.BadZipFile, KeyError) as e:
        raise InvalidProject(f"{path.name} is not a caesura-opera project") from e
    return project, cover


def read_cover(path: Path) -> tuple[str, bytes] | None:
    """The cover kept in a project: (entry name such as 'cover.jpg', bytes), or None."""
    return _read_zip(path)[1]


def read_score_map(path: Path) -> dict[str, Any] | None:
    """Which bar of the score sounds at each moment ({"score": sha256, "bars": [...]}), if it has been followed."""
    with zipfile.ZipFile(project_path(path)) as z:
        return json.loads(z.read(MAP_ENTRY).decode("utf-8")) if MAP_ENTRY in z.namelist() else None


def cover_file(path: Path) -> Path | None:
    """The project's cover as a file in the cache folder (for ffmpeg/mutagen and for copying), or None."""
    found = read_cover(path)
    if not found:
        return None
    name, data = found
    out = cache_root() / "covers" / f"{hashlib.sha1(data).hexdigest()[:16]}{Path(name).suffix}"
    if not out.exists():
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_bytes(data)
    return out


def _cover_entry(image: Path) -> tuple[str, bytes]:
    data = image.read_bytes()
    return f"cover{'.png' if image.suffix.lower() == '.png' else '.jpg'}", data


def _cover_ref(entry: tuple[str, bytes]) -> dict[str, Any]:
    return {"path": entry[0], "sha256": hashlib.sha256(entry[1]).hexdigest(), "embedded": True}


def create(
    path: Path,
    audio: list[Path],
    *,
    genre: str = "opera",
    language: str = "it",
    score: Path | None = None,
    cover: Path | None = None,
    title: str | None = None,
    composer: str | None = None,
    artist: str | None = None,
    orchestra: str | None = None,
) -> dict[str, Any]:
    """A new project file from its inputs: hashes, durations and the audio's own tags as starting values. The
    cover is stored inside the project, so it stays even if the original image moves."""
    path = project_path(path)
    if path.exists():
        raise FileExistsError(f"there is already a project {path}")
    inputs: dict[str, Any] = {"audio": []}
    offset = 0.0
    first_tags: dict[str, str] = {}
    for a in audio:
        p = probe(a)
        first_tags = first_tags or p.tags
        inputs["audio"].append({**_file_ref(a), "duration": round(p.duration, 6), "offset": round(offset, 6)})
        offset += p.duration
    if score:
        inputs["score"] = {**_file_ref(score), "format": "musicxml" if score.suffix.lower() in {".xml", ".musicxml", ".mxl"} else "pdf", "kind": "full_score"}
    entry = _cover_entry(cover) if cover else None
    if entry:
        inputs["cover"] = _cover_ref(entry)

    def start(given: str | None, tag: str | None) -> dict:
        if given:
            return value(given, "manual", 1)
        if tag:
            return value(tag, "tags", 0.5)
        return value("", "default")

    album_tag = first_tags.get("album", "").split(" - ")[0] or None
    project = {
        "schema_version": 1,
        "genre": genre,
        "revision": 0,
        "work": {"title": start(title, album_tag), "composer": start(composer, first_tags.get("composer")), "language": language},
        "inputs": inputs,
        "cast": [],
        "acts": [],
        "naming": {},
        "tags": {"first_track": 1, **({"artist": value(artist, "manual", 1)} if artist else {}),
                 **({"orchestra": value(orchestra, "manual", 1)} if orchestra else {})},
        "export": {},
    }
    return save(path, project, expected_revision=None, cover=entry)


def load(path: Path) -> dict[str, Any]:
    project, _ = _read_zip(project_path(path))
    validate(project)
    return project


_KEEP = object()


def save(path: Path, project: dict[str, Any], expected_revision: int | None, cover: Any = _KEEP,
         score_map: dict[str, Any] | None = None) -> dict[str, Any]:
    """Validates and writes the project file, raising its revision. With `expected_revision`, refuses to
    overwrite a newer save (optimistic locking, as in api.md). `cover`: keep the stored one (default), a new
    (entry name, bytes), or None to remove it. `score_map`: a new one (else the stored one stays). The file is replaced at once, never left half written."""
    path = project_path(path)
    kept = None
    if path.exists():
        current, kept = _read_zip(path)
        score_map = score_map or read_score_map(path)
        if expected_revision is not None and current.get("revision", 0) != expected_revision:
            raise RevisionConflict(f"the project is at revision {current.get('revision', 0)}, not {expected_revision}")
        project = {**project, "revision": current.get("revision", 0) + 1}
    else:
        project = {**project, "revision": project.get("revision", 0)}
    entry = kept if cover is _KEEP else cover
    project = {**project, "inputs": {k: v for k, v in project["inputs"].items() if k != "cover"}}
    if entry:
        project["inputs"]["cover"] = _cover_ref(entry)
    validate(project)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    with zipfile.ZipFile(tmp, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr(PROJECT_ENTRY, json.dumps(project, ensure_ascii=False, indent=1) + "\n")
        if entry:
            z.writestr(entry[0], entry[1], compress_type=zipfile.ZIP_STORED)
        if score_map:
            z.writestr(MAP_ENTRY, json.dumps(score_map, separators=(",", ":")))
    os.replace(tmp, path)
    return project


def set_cover(path: Path, image: Path | None) -> dict[str, Any]:
    """Stores a new cover in the project (or removes it with None)."""
    project = load(path)
    return save(path, project, project["revision"], cover=_cover_entry(image) if image else None)
