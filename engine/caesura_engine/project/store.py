"""The work project on disk: one file, <name>.csra, with everything inside (project/container.py): `project.json` (validated
by project.schema.json), the recording and the score as they were given, the cover (`cover.jpg` or `cover.png`) and
`score_map.json`, which bar of the score sounds at each moment.

The programs that play and analyse need files with a path: the original ones while they are where they were, else those taken
out of the project into the user's cache folder. What can be computed again from the audio (the energy overview, the spectrogram
tiles) lives only there, keyed by the audio's hashes.
"""

from __future__ import annotations

import hashlib
import json
import os
import sys
from functools import lru_cache
from pathlib import Path
from typing import Any

from jsonschema import Draft202012Validator

from caesura_engine import CONTRACTS_DIR
from caesura_engine.audio import probe, sha256, sound_only
from caesura_engine.project import container
from caesura_engine.project.container import InvalidProject

PROJECT_EXT = ".csra"
PROJECT_ENTRY = "project.json"
MAP_ENTRY = "score_map.json"
CATALOGUE_ENTRY = "catalogue.json"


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


def _read(path: Path) -> dict[str, Any]:
    """The project as it was written."""
    try:
        return json.loads(container.entries(path, PROJECT_ENTRY)[PROJECT_ENTRY].decode("utf-8"))
    except KeyError as e:
        raise InvalidProject(f"{path.name} is not a caesura-opera project") from e


def read_cover(path: Path) -> tuple[str, bytes] | None:
    """The cover kept in a project: (entry name such as 'cover.jpg', bytes), or None."""
    found = container.entries(project_path(path), "cover.*")
    return next(iter(found.items()), None)


def read_score_map(path: Path) -> dict[str, Any] | None:
    """Which bar of the score sounds at each moment: {"score": sha256, "bars": [...], "edits": [...]} (project/bars.py), if the
    recording has been followed."""
    found = container.entries(project_path(path), MAP_ENTRY)
    return json.loads(found[MAP_ENTRY].decode("utf-8")) if found else None


def save_score_map(path: Path, score_map: dict[str, Any]) -> None:
    """Keeps the bars without touching the project, so whoever is editing it is not disturbed."""
    path = convert(project_path(path))
    with container.opened(path, write=True) as db:
        container.put(db, MAP_ENTRY, _packed(score_map))


def read_catalogue(path: Path) -> dict[str, Any] | None:
    """What a catalogue says of the work (caesura_engine/catalogue.py): {"title", "composer", "works": [...]}."""
    found = container.entries(project_path(path), CATALOGUE_ENTRY)
    return json.loads(found[CATALOGUE_ENTRY].decode("utf-8")) if found else None


def save_catalogue(path: Path, catalogue: dict[str, Any]) -> None:
    with container.opened(convert(project_path(path)), write=True) as db:
        container.put(db, CATALOGUE_ENTRY, json.dumps(catalogue, ensure_ascii=False).encode())


def _packed(score_map: dict[str, Any]) -> bytes:
    return json.dumps(score_map, separators=(",", ":")).encode()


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
        a = sound_only(a, cache_root() / "media")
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


def _files(project: dict[str, Any]) -> list[dict[str, Any]]:
    """The recording and the score: what goes inside the project."""
    return [*project["inputs"]["audio"], *([project["inputs"]["score"]] if project["inputs"].get("score") else [])]


def load(path: Path) -> dict[str, Any]:
    """The project, with its files where they can be read: where they were or, if they are gone, taken out of the project."""
    path = project_path(path)
    project = _read(path)
    validate(project)
    inside = container.sizes(path)
    for ref in _files(project):
        name, size = inside.get(ref["sha256"], (None, None))
        here = Path(ref["path"])
        if name is None or here.is_file() and here.stat().st_size == size:
            continue
        out = cache_root() / "media" / ref["sha256"][:16] / name
        if not out.is_file() or out.stat().st_size != size:
            container.extract(path, ref["sha256"], out)
        ref["path"] = str(out).replace("\\", "/")
    return project


def convert(path: Path) -> Path:
    """Makes a project of the first kind (a ZIP without the recording) one with everything inside. It is written beside, read
    again, and only then takes the place of the old one."""
    path = project_path(path)
    if not container.is_zip(path):
        return path
    old = container.entries(path)
    beside = path.with_name(path.name + ".new")
    beside.unlink(missing_ok=True)
    container.new(beside)
    with container.opened(beside, write=True) as db:
        for name, data in old.items():
            container.put(db, name, data)
        _embed(db, json.loads(old[PROJECT_ENTRY]))
    if container.entries(beside) != old:
        beside.unlink()
        raise InvalidProject(f"{path.name} could not be converted: it stays as it was")
    os.replace(beside, path)
    return path


def _embed(db: Any, project: dict[str, Any]) -> bool:
    """Puts inside the files that are not yet, and takes away those no longer used (then True). A file that is not where it was
    stays outside."""
    for ref in _files(project):
        if not container.holds(db, ref["sha256"]) and Path(ref["path"]).is_file():
            container.embed(db, Path(ref["path"]), ref["sha256"])
    return container.keep_only(db, {ref["sha256"] for ref in _files(project)})


_KEEP = object()


def save(path: Path, project: dict[str, Any], expected_revision: int | None, cover: Any = _KEEP,
         score_map: dict[str, Any] | None = None) -> dict[str, Any]:
    """Validates and writes the project file, raising its revision. With `expected_revision`, refuses to
    overwrite a newer save (optimistic locking, as in api.md). `cover`: keep the stored one (default), a new
    (entry name, bytes), or None to remove it. `score_map`: a new one (else the stored one stays). All is kept at once or not at all."""
    path = project_path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    fresh = not path.exists()
    target = path.with_name(path.name + ".new") if fresh else convert(path)
    if fresh:
        target.unlink(missing_ok=True)
        container.new(target)
    with container.opened(target, write=True) as db:
        row = db.execute("SELECT data FROM entries WHERE name = ?", (PROJECT_ENTRY,)).fetchone()
        revision = json.loads(row[0]).get("revision", 0) if row else None
        if revision is not None and expected_revision is not None and revision != expected_revision:
            raise RevisionConflict(f"the project is at revision {revision}, not {expected_revision}")
        if cover is _KEEP:
            entry = db.execute("SELECT name, data FROM entries WHERE name GLOB 'cover.*'").fetchone()
        else:
            entry = cover
            db.execute("DELETE FROM entries WHERE name GLOB 'cover.*'")
            if entry:
                container.put(db, *entry)
        project = {**project, "revision": project.get("revision", 0) if revision is None else revision + 1,
                   "inputs": {k: v for k, v in project["inputs"].items() if k != "cover"}}
        if entry:
            project["inputs"]["cover"] = _cover_ref(entry)
        validate(project)
        container.put(db, PROJECT_ENTRY, (json.dumps(project, ensure_ascii=False, indent=1) + "\n").encode())
        if score_map:
            container.put(db, MAP_ENTRY, _packed(score_map))
        left = _embed(db, project)
    if left:
        container.shrink(target)
    if fresh:
        os.replace(target, path)
    return project


def set_cover(path: Path, image: Path | None) -> dict[str, Any]:
    """Stores a new cover in the project (or removes it with None)."""
    project = load(path)
    return save(path, project, project["revision"], cover=_cover_entry(image) if image else None)
