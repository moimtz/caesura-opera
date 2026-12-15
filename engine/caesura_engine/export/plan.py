"""What an export will write: the preview tree (dry run) shown before anything is touched."""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from caesura_engine.naming import load as load_conventions
from caesura_engine.naming import name_sections, work_tags
from caesura_engine.naming.files import safe_name
from caesura_engine.project.store import plain

DEFAULTS = {"audio": True, "lrc": True, "format": "mp3", "mp3_bitrate": 320, "lrc_languages": [],
            "if_exists": "ask", "tags": True, "cover": True}


@dataclass
class Item:
    section: str
    title: str
    track: int
    start: float
    end: float
    path: Path  # absolute
    exists: bool
    action: str  # write | overwrite | skip | ask
    lrc_path: Path | None = None
    warnings: list[str] = field(default_factory=list)


@dataclass
class Plan:
    destination: Path
    options: dict[str, Any]
    tags: dict[str, str]
    items: list[Item]
    cover_path: Path | None
    warnings: list[str] = field(default_factory=list)

    def to_json(self) -> dict[str, Any]:
        return {
            "destination": str(self.destination),
            "tags": self.tags,
            "files": [
                {"section": i.section, "title": i.title, "track": i.track, "path": str(i.path), "exists": i.exists,
                 "action": i.action, "lrc": str(i.lrc_path) if i.lrc_path else None, "warnings": i.warnings}
                for i in self.items
            ],
            "cover": str(self.cover_path) if self.cover_path else None,
            "warnings": self.warnings,
        }


def options_of(project: dict[str, Any], overrides: dict[str, Any] | None = None) -> dict[str, Any]:
    return {**DEFAULTS, **project.get("export", {}), **(overrides or {})}


def suggested_tags(project: dict[str, Any]) -> dict[str, str]:
    """The work's tags: the accepted values in project['tags'], else the convention's suggestion."""
    conv = load_conventions(project["genre"], project["work"]["language"])
    t = project.get("tags", {})
    title, composer = plain(project["work"]["title"]), plain(project["work"]["composer"])
    composer = plain(t.get("composer")) or composer
    suggestion = work_tags(title, composer, plain(t.get("artist")) or "", plain(t.get("orchestra")), conv)
    return {key: plain(t.get(key)) or suggestion[key] for key in ("album", "artist", "composer", "genre")}


def _sections(project: dict[str, Any]) -> dict[str, dict[str, Any]]:
    return {s["id"]: s for a in project["acts"] for n in a["numbers"] for s in n["sections"]}


def make_plan(project: dict[str, Any], destination: Path, overrides: dict[str, Any] | None = None) -> Plan:
    options = options_of(project, overrides)
    ext = "flac" if options["format"] == "flac" else "mp3"
    sections = _sections(project)
    items: list[Item] = []
    seen: set[str] = set()
    for n in name_sections(project, ext):
        rel = n["path"]
        warnings = list(n["warnings"])
        if rel.lower() in seen:
            stem, dot, e = rel.rpartition(".")
            rel = f"{stem} ({n['track']}){dot}{e}"
            warnings.append("another section has the same name: the track number was added")
        seen.add(rel.lower())
        path = destination / rel
        exists = path.exists()
        action = ("write" if not exists else {"overwrite": "overwrite", "skip": "skip"}.get(options["if_exists"], "ask"))
        s = sections[n["section"]]
        start, end = plain(s["start"]), plain(s["end"])
        if end <= start:
            warnings.append("the section ends before it starts")
        lrc_path = path.with_suffix(".lrc") if options["lrc"] and options["lrc_languages"] and s.get("phrases") else None
        items.append(Item(n["section"], n["title"], n["track"], start, end, path, exists, action, lrc_path, warnings))

    cover_path = None
    cover = project["inputs"].get("cover")
    if options["cover"] and cover and items:
        cover_path = items[0].path.parents[1] / f"cover{Path(cover['path']).suffix.lower()}"
    plan_warnings = []
    if not items:
        plan_warnings.append("the project has no sections")
    title_folder, w = safe_name(plain(project["work"]["title"]) or "", folder=True)
    if not title_folder:
        plan_warnings.append("the work has no title")
    return Plan(destination, options, suggested_tags(project), items, cover_path, plan_warnings + w)
