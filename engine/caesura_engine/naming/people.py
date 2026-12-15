"""Person names in the library's form, 'SURNAME, Given names particle' (D17), and the authority list."""

from __future__ import annotations

import difflib
import re
import unicodedata
from collections.abc import Iterable
from pathlib import Path

PARTICLES = {"von", "van", "de", "der", "den", "di", "da", "du", "del", "della", "le", "la", "ter", "zu"}
_AUTHORITY = re.compile(r"^([^,]+), (.+)$")


def fold(text: str) -> str:
    """Upper case without accents, for comparing names ('Saint-Saëns' -> 'SAINT-SAENS')."""
    decomposed = unicodedata.normalize("NFKD", text)
    return "".join(ch for ch in decomposed if not unicodedata.combining(ch)).upper()


def proposal(name: str) -> str:
    """'Herbert von Karajan' -> 'KARAJAN, Herbert von'. A name already in that form is returned as it is."""
    name = " ".join(name.split())
    if _AUTHORITY.match(name):
        return name
    words = name.split(" ")
    if len(words) == 1:
        return words[0].upper()
    surname = words[-1]
    i = len(words) - 1
    while i > 1 and words[i - 1].lower() in PARTICLES:  # keep at least one given name
        i -= 1
    given, particles = words[: i], words[i:-1]
    return f"{surname.upper()}, {' '.join(given + particles)}"


def _split(authority_name: str) -> tuple[str, str]:
    m = _AUTHORITY.match(authority_name)
    return (m.group(1), m.group(2)) if m else (authority_name, "")


def to_authority(name: str, authority: Iterable[str], min_similarity: float = 0.85) -> str:
    """The form of `name` in the authority list when it is there, else `proposal(name)`.

    A person matches by surname (accents and case ignored; a close spelling such as Rachmaninov /
    Rachmaninoff counts) when exactly one entry has that surname and the given names start with the same letter.
    """
    wanted = proposal(name)
    surname, given = _split(wanted)
    candidates = []
    for entry in authority:
        e_surname, e_given = _split(entry)
        ratio = difflib.SequenceMatcher(None, fold(surname), fold(e_surname)).ratio()
        if ratio >= min_similarity and fold(given)[:1] == fold(e_given)[:1]:
            candidates.append((ratio, entry))
    candidates.sort(reverse=True)
    if len(candidates) == 1 or (len(candidates) > 1 and candidates[0][0] > candidates[1][0]):
        return candidates[0][1]
    return wanted


def scan_library(root: Path, read_tags: bool = True) -> list[str]:
    """The authority list: the person folders at the library root ('MOZART, Wolfgang Amadeus') and, with
    `read_tags`, the `composer` and `artist` tags of its MP3 and FLAC files."""
    names: set[str] = set()
    for entry in root.iterdir():
        if entry.is_dir() and _AUTHORITY.match(entry.name):
            names.add(entry.name)
    if read_tags:
        import mutagen

        for path in root.rglob("*"):
            if path.suffix.lower() not in {".mp3", ".flac"}:
                continue
            try:
                audio = mutagen.File(path, easy=True)
            except Exception:  # a damaged file must not stop the scan
                continue
            for key in ("composer", "artist"):
                for value in (audio.get(key, []) if audio else []):
                    if _AUTHORITY.match(value):
                        names.add(value)
    return sorted(names)


_ORCHESTRA = re.compile(r"\(([^()]+)\)\s*$")


def scan_index(root: Path, read_tags: bool = True) -> dict[str, list[str]]:
    """What the library already spells: people (SURNAME, Name), orchestras (the '(...)' at the end of album
    tags) and work titles (the folders under '<person>/<category>/'). Used to complete what the user types."""
    people = set(scan_library(root, read_tags=False))
    orchestras: set[str] = set()
    works: set[str] = set()
    for person in root.iterdir():
        if person.is_dir() and _AUTHORITY.match(person.name):
            for category in (c for c in person.iterdir() if c.is_dir()):
                works.update(w.name for w in category.iterdir() if w.is_dir())
    if read_tags:
        import mutagen

        for path in root.rglob("*"):
            if path.suffix.lower() not in {".mp3", ".flac"}:
                continue
            try:
                audio = mutagen.File(path, easy=True)
            except Exception:  # a damaged file must not stop the scan
                continue
            if not audio:
                continue
            for key in ("composer", "artist"):
                people.update(v for v in audio.get(key, []) if _AUTHORITY.match(v))
            for album in audio.get("album", []):
                m = _ORCHESTRA.search(album)
                if m:
                    orchestras.add(m.group(1).strip())
    return {"people": sorted(people), "orchestras": sorted(orchestras), "works": sorted(works)}


def complete(text: str, candidates: list[str], limit: int = 8) -> list[str]:
    """Candidates that complete `text`: those starting with it first, then those with a word starting with it
    (accents and case ignored): 'kara' -> 'KARAJAN, Herbert von', 'herb' -> the same."""
    q = fold(text.strip())
    if not q:
        return []
    starts = [c for c in candidates if fold(c).startswith(q)]
    words = [c for c in candidates if c not in starts and any(w.startswith(q) for w in re.split(r"[\s,()\-]+", fold(c)))]
    return (starts + words)[:limit]
