"""Section -> title (the `title` tag): "<number>. <incipit> - <suffix>"."""

from __future__ import annotations

import unicodedata
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field

from caesura_engine.naming.conventions import Conventions

ROMAN = [(1000, "M"), (900, "CM"), (500, "D"), (400, "CD"), (100, "C"), (90, "XC"),
         (50, "L"), (40, "XL"), (10, "X"), (9, "IX"), (5, "V"), (4, "IV"), (1, "I")]


def roman(n: int) -> str:
    if n < 1:
        raise ValueError(f"no Roman numeral for {n}")
    out = []
    for value, letters in ROMAN:
        count, n = divmod(n, value)
        out.append(letters * count)
    return "".join(out)


@dataclass(frozen=True)
class Character:
    id: str
    name: str
    possessive: str | None = None


@dataclass(frozen=True)
class NamingOptions:
    recitative_suffix: bool = True
    duet_characters: bool = False
    max_title_length: int = 60


@dataclass(frozen=True)
class SectionInfo:
    """What the title depends on (taken from the project's Section and its Number)."""

    kind: str
    number: str | None = None  # "IV", "Xb"; None for an unnumbered piece
    incipit: str | None = None
    tempo_marking: str | None = None
    characters: Sequence[str] = field(default_factory=tuple)


def _singers(ids: Sequence[str], cast: Mapping[str, Character], conv: Conventions) -> str:
    people = [cast[i] for i in ids if i in cast]
    if not people:
        return ""
    name = people[0].name
    vowel = unicodedata.normalize("NFKD", name[:1]).lower()[:1] in tuple("aeiouyhœ")
    of = conv.singer_of_vowel if conv.singer_of_vowel and vowel else conv.singer_of
    first = people[0].possessive or of.format(name=name)
    rest = [p.name for p in people[1:]]
    return conv.singers_join.join([first, *rest])


def suffix(info: SectionInfo, cast: Mapping[str, Character], options: NamingOptions, conv: Conventions) -> str | None:
    rule = conv.kind(info.kind)
    if rule.tempo:
        return info.tempo_marking or None
    if rule.label is None:
        return None
    if rule.option and not getattr(options, rule.option):
        return None
    name_singers = rule.singer is True or (rule.singer == "duet" and options.duet_characters)
    singers = _singers(info.characters, cast, conv) if name_singers else ""
    return f"{rule.label} {singers}".strip()


def title(info: SectionInfo, cast: Mapping[str, Character], options: NamingOptions, conv: Conventions) -> str:
    """The full title, with all its punctuation (D19: the `title` tag keeps '?')."""
    rule = conv.kind(info.kind)
    prefix = f"{info.number}. " if info.number else ""
    if rule.title_only:
        return f"{prefix}{rule.label}"
    body = (info.incipit or "").strip()
    end = suffix(info, cast, options, conv)
    if not body:  # a section just cut, without its incipit yet: "I.", "I. Aria di Leporello"
        return f"{prefix}{end}".strip() if end else prefix.strip()
    return f"{prefix}{body}" + (f" - {end}" if end else "")
