"""What the words around the music mean: a glossary (shared/data/terms.json) read with the mistakes of OCR and the abbreviations
of the engravers. "And'e maestos0" is a tempo, "con dolore" a character, "fuori scena" a place, "a due" who plays."""

from __future__ import annotations

import json
import re
from dataclasses import dataclass
from difflib import SequenceMatcher
from functools import lru_cache

from caesura_analysis import REPO_ROOT
from caesura_analysis.score.toc import fold

KINDS = ("tempo", "change", "character", "dynamics", "technique", "players", "place", "stage", "form")
LIKE = 0.8  # likeness from which a word read badly is a term
SURE = {"tempo", "change"}


@dataclass(frozen=True)
class Term:
    kind: str  # one of KINDS
    name: str  # as the glossary writes it
    means: str
    like: float = 1.0


@lru_cache(maxsize=1)
def glossary() -> dict[tuple[str, ...], Term]:
    """The terms by their words, abbreviations too."""
    data = json.loads((REPO_ROOT / "shared" / "data" / "terms.json").read_text(encoding="utf-8"))
    out = {_words(name): Term(kind, name, means) for kind in KINDS for name, means in data[kind].items()}
    named = {t.name: t for t in out.values()}
    out.update({_words(short): named[full] for short, full in data["short"].items()})
    return out


def _words(text: str) -> tuple[str, ...]:
    plain = fold(text).replace("’", "'").replace("°", "o").replace("º", "o")
    plain = re.sub(r"(?<=[a-z])0|0(?=[a-z])", "o", plain)
    plain = re.sub(r"\b(all|and)['°]?\s?(o|e|te)\b", lambda m: "allo" if m.group(1) == "all" else "andte", plain)
    return tuple(re.findall(r"[a-z]+(?:'[a-z]+)?|\d+", plain))


@lru_cache(maxsize=20_000)
def _one(word: str) -> Term | None:
    """A single word of the glossary, also when a letter or two were read badly."""
    table = glossary()
    if (word,) in table:
        return table[(word,)]
    if len(word) < 5:
        return None
    best, like = None, LIKE
    for key, term in table.items():
        if len(key) == 1 and abs(len(key[0]) - len(word)) <= 2 and key[0][0] == word[0]:
            ratio = SequenceMatcher(None, word, key[0], autojunk=False).ratio()
            if ratio > like:
                best, like = term, ratio
    return Term(best.kind, best.name, best.means, round(like, 2)) if best else None


def read(text: str) -> list[Term]:
    """The terms in a text, in order; the longest ones first ("con sordina", not "con")."""
    found, words, k = [], _words(text), 0
    table = glossary()
    while k < len(words):
        for size in (4, 3, 2):
            term = table.get(words[k:k + size]) if k + size <= len(words) else None
            if term:
                found.append(term)
                k += size
                break
        else:
            term = _one(words[k])
            if term:
                found.append(term)
            k += 1
    return found


def kind(text: str) -> str | None:
    """What a text is, when the glossary knows most of it. A tempo with its character is a tempo: "Allegro con brio"."""
    words, found = _words(text), read(text)
    if not found or not words:
        return None
    covered = sum(len(_words(t.name)) if t.name in fold(text) else 1 for t in found)
    if covered < 0.5 * len([w for w in words if not w.isdigit()]):
        return None
    kinds = [t.kind for t in found]
    # "Più mosso" or "a tempo" alone change the tempo that there was; "Allegro" is a new one
    return next((k for k in ("tempo", "change") if k in kinds), kinds[0])
