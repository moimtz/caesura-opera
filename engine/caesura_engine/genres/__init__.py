"""Genres: one module per genre (opera first).

The list of genres and which ones are active is data, in `shared/data/genres.json`, read by the engine and the app.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path

from caesura_engine import DATA_DIR


@dataclass(frozen=True)
class Genre:
    id: str
    active: bool


def load_genres(path: Path | None = None) -> list[Genre]:
    """The genres in `shared/data/genres.json`, in their display order."""
    data = json.loads((path or DATA_DIR / "genres.json").read_text(encoding="utf-8"))
    return [Genre(id=g["id"], active=bool(g["active"])) for g in data["genres"]]
