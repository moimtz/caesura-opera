"""Names of every section of a work project (the data of GET /projects/<p>/naming)."""

from __future__ import annotations

from typing import Any

from caesura_engine.naming import conventions as conventions_mod
from caesura_engine.naming.files import section_path
from caesura_engine.naming.titles import Character, NamingOptions, SectionInfo, title


def _v(value: Any) -> Any:
    """The plain value of a {value, source, confidence} object (or the value itself)."""
    return value.get("value") if isinstance(value, dict) and "source" in value else value


def name_sections(project: dict[str, Any], ext: str = "mp3") -> list[dict[str, Any]]:
    conv = conventions_mod.load(project["genre"], project["work"]["language"])
    cast = {c["id"]: Character(c["id"], c["name"], c.get("possessive")) for c in project["cast"]}
    opts = project.get("naming", {})
    options = NamingOptions(
        recitative_suffix=opts.get("recitative_suffix", True),
        duet_characters=opts.get("duet_characters", False),
        max_title_length=opts.get("max_title_length", 60),
    )
    composer = _v(project["work"]["composer"])
    work_title = _v(project["work"]["title"])
    track = project.get("tags", {}).get("first_track", 1)

    out = []
    for act in project["acts"]:
        for number in act["numbers"]:
            for s in number["sections"]:
                info = SectionInfo(
                    kind=_v(s["kind"]),
                    number=_v(number["label"]),
                    incipit=_v(s.get("incipit")),
                    tempo_marking=_v(s.get("tempo_marking")),
                    characters=tuple(_v(s.get("characters")) or ()),
                )
                t = _v(s.get("title")) or title(info, cast, options, conv)
                pending = []
                if not _v(s.get("title")) and not conv.kind(info.kind).title_only and not (info.incipit or "").strip():
                    pending.append("the section has no incipit yet")
                path, warnings = section_path(composer, work_title, act["index"], t or f"Track {track}", conv, ext,
                                              _v(act.get("label")))
                warnings = pending + warnings
                if len(t) > options.max_title_length:
                    warnings.append(f"title longer than {options.max_title_length} characters")
                out.append({"section": s["id"], "title": t, "path": path, "track": track, "warnings": warnings})
                track += 1
    return out
