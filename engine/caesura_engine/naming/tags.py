"""Suggested tags (D17): album, artist, composer, genre, title and track."""

from __future__ import annotations

from collections.abc import Sequence

from caesura_engine.naming.conventions import Conventions


def album(title: str, composer: str, orchestra: str | None, conv: Conventions) -> str:
    template = conv.tags["album"] if orchestra else conv.tags["album_without_orchestra"]
    return template.format(title=title, composer=composer, orchestra=orchestra or "")


def work_tags(title: str, composer: str, artist: str, orchestra: str | None, conv: Conventions) -> dict[str, str]:
    return {
        "album": album(title, composer, orchestra, conv),
        "artist": artist,
        "composer": composer,
        "genre": conv.tags["genre"],
    }


def tracks(sections_per_act: Sequence[int], first: int = 1) -> list[list[int]]:
    """Track numbers run across the whole work (D20): [[1..42], [43..76]] for 42 and 34 sections."""
    out, n = [], first
    for count in sections_per_act:
        out.append(list(range(n, n + count)))
        n += count
    return out
