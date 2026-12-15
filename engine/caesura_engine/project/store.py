"""The work project on disk: <name>.caesura/project.json (+ cache/), validated by project.schema.json."""

from __future__ import annotations

import json
import os
from functools import lru_cache
from pathlib import Path
from typing import Any

from jsonschema import Draft202012Validator

from caesura_engine import CONTRACTS_DIR
from caesura_engine.audio import probe, sha256

PROJECT_FILE = "project.json"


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


def create(
    folder: Path,
    audio: list[Path],
    *,
    genre: str = "opera",
    language: str = "it",
    score: Path | None = None,
    cover: Path | None = None,
    title: str | None = None,
    composer: str | None = None,
) -> dict[str, Any]:
    """A new project from its inputs: hashes, durations and the audio's own tags as starting values."""
    if (folder / PROJECT_FILE).exists():
        raise FileExistsError(f"there is already a project in {folder}")
    inputs: dict[str, Any] = {"audio": []}
    offset = 0.0
    first_tags: dict[str, str] = {}
    for path in audio:
        p = probe(path)
        first_tags = first_tags or p.tags
        inputs["audio"].append({**_file_ref(path), "duration": round(p.duration, 6), "offset": round(offset, 6)})
        offset += p.duration
    if score:
        inputs["score"] = {**_file_ref(score), "format": "musicxml" if score.suffix.lower() in {".xml", ".musicxml", ".mxl"} else "pdf", "kind": "full_score"}
    if cover:
        inputs["cover"] = _file_ref(cover)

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
        "tags": {"first_track": 1},
        "export": {},
    }
    save(folder, project, expected_revision=None)
    return project


def load(folder: Path) -> dict[str, Any]:
    project = json.loads((folder / PROJECT_FILE).read_text(encoding="utf-8"))
    validate(project)
    return project


def save(folder: Path, project: dict[str, Any], expected_revision: int | None) -> dict[str, Any]:
    """Validates and writes the project, raising its revision. With `expected_revision`, refuses to overwrite a
    newer save (optimistic locking, as in api.md)."""
    path = folder / PROJECT_FILE
    if path.exists():
        current = json.loads(path.read_text(encoding="utf-8")).get("revision", 0)
        if expected_revision is not None and current != expected_revision:
            raise RevisionConflict(f"the project is at revision {current}, not {expected_revision}")
        project = {**project, "revision": current + 1}
    else:
        project = {**project, "revision": project.get("revision", 0)}
    validate(project)
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "cache").mkdir(exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(project, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    os.replace(tmp, path)
    return project
