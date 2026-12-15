"""Writes an export plan: cuts with ffmpeg, tags with mutagen, cover and .lrc files."""

from __future__ import annotations

import os
import shutil
from collections.abc import Callable
from pathlib import Path
from typing import Any

from caesura_engine.audio import pieces, run_tool, tool
from caesura_engine.export.plan import Plan
from caesura_engine.lyrics.lrc import CastMember, LrcPhrase, render_lrc
from caesura_engine.project.store import plain

Progress = Callable[[int, int, str], None]


class ExportError(RuntimeError):
    pass


def cut(audio: list[dict], start: float, end: float, out: Path, fmt: str = "mp3", bitrate: int = 320) -> None:
    """Writes [start, end) of the work timeline to `out`, joining files when the span crosses one."""
    parts = pieces(audio, start, end)
    if not parts:
        raise ExportError(f"nothing to cut between {start} and {end}")
    cmd = [tool("ffmpeg"), "-hide_banner", "-loglevel", "error", "-y"]
    for p in parts:
        cmd += ["-ss", f"{p.start:.6f}", "-t", f"{p.end - p.start:.6f}", "-i", p.path]
    if len(parts) == 1:
        cmd += ["-map", "0:a"]
    else:
        joined = "".join(f"[{i}:a]" for i in range(len(parts)))
        cmd += ["-filter_complex", f"{joined}concat=n={len(parts)}:v=0:a=1[a]", "-map", "[a]"]
    cmd += ["-vn", "-map_metadata", "-1"]
    cmd += ["-c:a", "flac"] if fmt == "flac" else ["-c:a", "libmp3lame", "-b:a", f"{bitrate}k"]
    cmd.append(str(out))
    result = run_tool(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace")
    if result.returncode != 0:
        raise ExportError(f"ffmpeg failed for {out.name}: {result.stderr.strip()[-500:]}")


def write_tags(path: Path, tags: dict[str, str], title: str, track: int, cover: Path | None) -> None:
    """Only the tags of the conventions (D17): no disc, year or albumartist; the encoder tag is removed."""
    image = cover.read_bytes() if cover else None
    mime = "image/png" if cover and cover.suffix.lower() == ".png" else "image/jpeg"
    if path.suffix.lower() == ".flac":
        from mutagen.flac import FLAC, Picture

        f = FLAC(path)
        f.delete()
        f.clear_pictures()
        for key, v in {"title": title, "album": tags["album"], "artist": tags["artist"],
                       "composer": tags["composer"], "genre": tags["genre"], "tracknumber": str(track)}.items():
            if v:
                f[key] = v
        if image:
            pic = Picture()
            pic.type, pic.mime, pic.data = 3, mime, image
            f.add_picture(pic)
        f.save()
        return
    from mutagen.id3 import APIC, ID3, TALB, TCOM, TCON, TIT2, TPE1, TRCK, ID3NoHeaderError

    try:
        ID3(path).delete()
    except ID3NoHeaderError:
        pass
    id3 = ID3()
    id3.add(TIT2(encoding=3, text=title))
    for frame, key in ((TALB, "album"), (TPE1, "artist"), (TCOM, "composer"), (TCON, "genre")):
        if tags.get(key):
            id3.add(frame(encoding=3, text=tags[key]))
    id3.add(TRCK(encoding=3, text=str(track)))
    if image:
        id3.add(APIC(encoding=3, mime=mime, type=3, desc="Cover", data=image))
    id3.save(path, v2_version=3)


def _lrc_text(project: dict[str, Any], section: dict[str, Any], languages: list[str]) -> str:
    cast = [CastMember(c["id"], c["lrc_label"]) for c in project["cast"]]
    phrases = [
        LrcPhrase(p["character"], plain(p["start"]), plain(p["end"]), {k: plain(v) for k, v in p["text"].items()})
        for p in section.get("phrases", [])
    ]
    return render_lrc(phrases, cast, languages, plain(section["start"]))


def run(project: dict[str, Any], plan: Plan, decisions: dict[str, str] | None = None,
        progress: Progress | None = None, cover_image: Path | None = None) -> list[dict[str, Any]]:
    """Writes the plan. `decisions` resolves the 'ask' items: section id -> 'overwrite' | 'skip'. `cover_image`
    is the project's cover as a file (store.cover_file), embedded in each file and copied next to the acts."""
    decisions = decisions or {}
    undecided = [i.section for i in plan.items if i.action == "ask" and i.section not in decisions]
    if undecided:
        raise ExportError(f"{len(undecided)} files already exist: choose overwrite or skip for them")
    sections = {s["id"]: s for a in project["acts"] for n in a["numbers"] for s in n["sections"]}
    opts = plan.options
    cover_src = cover_image if plan.cover_path else None
    results = []
    todo = [i for i in plan.items if (decisions.get(i.section) or i.action) in ("write", "overwrite")]
    for k, item in enumerate(todo, 1):
        if progress:
            progress(k, len(todo), item.title)
        item.path.parent.mkdir(parents=True, exist_ok=True)
        part = item.path.with_name(item.path.stem + ".part" + item.path.suffix)
        try:
            if opts["audio"]:
                cut(project["inputs"]["audio"], item.start, item.end, part, opts["format"], opts["mp3_bitrate"])
                if opts["tags"]:
                    write_tags(part, plan.tags, item.title, item.track, cover_src if opts["cover"] else None)
                os.replace(part, item.path)
            if item.lrc_path:
                item.lrc_path.write_text(_lrc_text(project, sections[item.section], opts["lrc_languages"]),
                                         encoding="utf-8", newline="\n")
        finally:
            part.unlink(missing_ok=True)
        results.append({"section": item.section, "path": str(item.path), "lrc": str(item.lrc_path) if item.lrc_path else None})
    if plan.cover_path and cover_src and not plan.cover_path.exists():
        plan.cover_path.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(cover_src, plan.cover_path)
    return results
