"""The languages of a score: the one that is sung, and the others it may have under it (translations) or around (tempos are
nearly always Italian). Their words are data: shared/data/languages.json."""

from __future__ import annotations

import json
import re
import subprocess
from functools import lru_cache

from caesura_analysis import REPO_ROOT

USUAL = ("it", "de")  # what a score has beside its own language: Italian tempos, German translations
VOWELS = "aeiouyàáâãäåæèéêëěìíîïòóôõöőøœùúûüűůýаеёиоуыэюя"


@lru_cache(maxsize=1)
def table() -> dict[str, dict]:
    data = json.loads((REPO_ROOT / "shared" / "data" / "languages.json").read_text(encoding="utf-8"))
    return {k: {**v, "common": set(v["common"]), "short": set(v["short"])} for k, v in data.items() if not k.startswith("_")}


@lru_cache(maxsize=1)
def installed() -> set[str]:
    """The languages that this Tesseract has."""
    from caesura_analysis.score.ocr import _NO_WINDOW, tesseract

    said = subprocess.run([tesseract(), "--list-langs"], capture_output=True, text=True, encoding="utf-8", errors="replace", **_NO_WINDOW)
    return {line.strip() for line in said.stdout.splitlines()[1:]}


def code(language: str) -> str:
    """What Tesseract calls a language ("fr" -> "fra"). One that the table has not goes as it is ("fin")."""
    return table().get(language, {}).get("tesseract", language)


def page_codes(language: str) -> str:
    """The languages to read a whole page with."""
    return _joined((language, *USUAL))


def line_codes(language: str) -> tuple[str, str]:
    """The languages of the sung line, and of the lines under it."""
    return _joined((language,)), _joined((language, *USUAL))


def _joined(languages: tuple[str, ...]) -> str:
    codes = list(dict.fromkeys(code(x) for x in languages))
    missing = [c for c in codes if c not in installed()]
    if codes[0] in missing:
        raise RuntimeError(f"Tesseract has not the language {codes[0]!r}: add it with its installer")
    return "+".join(c for c in codes if c not in missing)


def words(text: str) -> list[str]:
    return re.findall(r"[^\W\d_]+'?", text.lower())


def of(text: str) -> str | None:
    """The language of a text, by its usual words; None when two are as likely or none is seen."""
    found = words(text)
    votes = {k: sum(w in v["common"] for w in found) for k, v in table().items() if k in _asked}
    best = max(votes.values(), default=0)
    first = [k for k, n in votes.items() if n == best]
    return first[0] if best and len(first) == 1 else None


def known(found: list[str]) -> int:
    """How many words are usual ones of the languages of this score."""
    return sum(any(w in table()[k]["common"] for k in _asked if k in table()) for w in found)


def is_short(word: str) -> bool:
    """Whether one or two letters are a word of the sung language."""
    return word.lower() in table().get(_asked[0], table()["it"])["short"]


_asked: tuple[str, ...] = USUAL


def use(language: str) -> None:
    """Says which language is sung in the score that is being read (each process reads one score)."""
    global _asked
    _asked = tuple(dict.fromkeys((language, *USUAL)))


def sung() -> str:
    return _asked[0]
