"""What the audio files already say about the work: their tags and cover, read before a project is created, so
the app can show them as editable values (a metadata editor) with suggestions in the library's form."""

from __future__ import annotations

import hashlib
import re
import tempfile
from pathlib import Path
from typing import Any

from caesura_engine.audio import probe
from caesura_engine.naming.people import to_authority

COVER_NAMES = ("cover", "folder", "front", "album", "portada")
_LIBRARY_ALBUM = re.compile(r"^(?P<title>.+?) - (?P<composer>[^,()]+, [^()]+?)(?: \((?P<orchestra>[^()]+)\))?$")


def embedded_cover(path: Path, out_dir: Path) -> Path | None:
    """The front cover stored inside an audio file (ID3 APIC, FLAC/Vorbis picture, MP4 covr), saved as a file."""
    import mutagen

    try:
        audio = mutagen.File(path)
    except Exception:  # an unreadable file has no cover
        return None
    if audio is None:
        return None
    data, ext = None, ".jpg"
    pictures = getattr(audio, "pictures", None)
    if pictures:
        front = next((p for p in pictures if p.type == 3), pictures[0])
        data, ext = front.data, ".png" if front.mime == "image/png" else ".jpg"
    elif audio.tags is not None:
        for key in list(audio.tags.keys()):
            if str(key).startswith("APIC"):
                frame = audio.tags[key]
                data, ext = frame.data, ".png" if frame.mime == "image/png" else ".jpg"
                break
            if key == "covr":
                data = bytes(audio.tags[key][0])
                break
    if not data:
        return None
    out_dir.mkdir(parents=True, exist_ok=True)
    out = out_dir / (hashlib.sha1(data).hexdigest()[:16] + ext)
    if not out.exists():
        out.write_bytes(data)
    return out


def folder_cover(path: Path) -> Path | None:
    """A cover image next to the audio file (cover.jpg, folder.png...)."""
    for name in COVER_NAMES:
        for ext in (".jpg", ".jpeg", ".png"):
            candidate = path.parent / f"{name}{ext}"
            if candidate.exists():
                return candidate
    return None


def inspect_audio(paths: list[Path], authority: list[str] | None = None) -> dict[str, Any]:
    """Tags of the first file (title, composer, artist, orchestra, album), the total duration, a cover, and the
    library form of each person as a suggestion."""
    authority = authority or []
    total, tags = 0.0, {}
    for p in paths:
        info = probe(p)
        total += info.duration
        tags = tags or info.tags
    album = tags.get("album", "")
    m = _LIBRARY_ALBUM.match(album)
    values = {
        "title": m.group("title") if m else album.split(" - ")[0].strip(),
        "composer": tags.get("composer", "") or (m.group("composer") if m else ""),
        "artist": tags.get("artist", "") or tags.get("album_artist", ""),
        "orchestra": (m.group("orchestra") or "") if m else "",
        "album": album,
    }
    suggestions = {}
    for key in ("composer", "artist"):
        if values[key]:
            form = to_authority(values[key], authority)
            if form != values[key]:
                suggestions[key] = form
    cover = None
    if paths:
        cover = embedded_cover(paths[0], Path(tempfile.gettempdir()) / "caesura-opera" / "covers") or folder_cover(paths[0])
    return {"values": values, "suggestions": suggestions, "duration": total, "files": len(paths),
            "cover": str(cover).replace("\\", "/") if cover else None}
