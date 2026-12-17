"""Naming conventions per genre and language: shared/data/conventions/<genre>.<language>.yaml."""

from __future__ import annotations

from dataclasses import dataclass, field
from functools import lru_cache
from pathlib import Path
from typing import Any

import yaml

from caesura_engine import DATA_DIR

CONVENTIONS_DIR = DATA_DIR / "conventions"


@dataclass(frozen=True)
class KindRule:
    label: str | None = None
    title_only: bool = False
    singer: bool | str = False  # True, False or "duet"
    option: str | None = None
    tempo: bool = False


@dataclass(frozen=True)
class Conventions:
    genre: str
    language: str
    category_folder: str
    act_folder: str
    tags: dict[str, str]
    kinds: dict[str, KindRule]
    singer_of: str = "di {name}"
    singers_join: str = " e "
    singer_of_vowel: str | None = None  # before a vowel, where it changes ("d'{name}")
    extra: dict[str, Any] = field(default_factory=dict)

    def kind(self, kind: str) -> KindRule:
        try:
            return self.kinds[kind]
        except KeyError:
            raise KeyError(f"no convention for section kind {kind!r} ({self.genre}.{self.language})") from None


def parse(data: dict[str, Any]) -> Conventions:
    known = {"genre", "language", "category_folder", "act_folder", "tags", "kinds", "singer_of", "singers_join", "singer_of_vowel"}
    return Conventions(
        genre=data["genre"],
        language=data["language"],
        category_folder=data["category_folder"],
        act_folder=data["act_folder"],
        tags=dict(data["tags"]),
        kinds={k: KindRule(**(v or {})) for k, v in data["kinds"].items()},
        singer_of=data.get("singer_of", "di {name}"),
        singers_join=data.get("singers_join", " e "),
        singer_of_vowel=data.get("singer_of_vowel"),
        extra={k: v for k, v in data.items() if k not in known},
    )


@lru_cache(maxsize=None)
def load(genre: str, language: str, folder: Path = CONVENTIONS_DIR) -> Conventions:
    """The conventions of a language; those in English for one that has none of its own."""
    path = folder / f"{genre}.{language}.yaml"
    if not path.exists():
        path = folder / f"{genre}.en.yaml"
    if not path.exists():
        raise FileNotFoundError(f"no conventions for {genre} in {language!r}: {path.name}")
    return parse(yaml.safe_load(path.read_text(encoding="utf-8")))
