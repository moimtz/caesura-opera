"""The parts of an opera as a catalogue lists them (MusicBrainz, asked by the engine), found in the score by their first words.
A catalogue has no pages and may be of another version, so all its parts are laid on the sung text together, in order: the
words that are not there are passed over, and a list that hardly fits is not believed."""

from __future__ import annotations

import re
from collections import Counter
from difflib import SequenceMatcher
from typing import Any

import numpy as np

from caesura_analysis.score.toc import fold, kind_of, roman
from caesura_analysis.tasks.score_cuts.contents import Entry, _letters, likeness
from caesura_analysis.tasks.score_cuts.events import Score, _add_contents

LIKE = 0.6  # likeness from which a line of the score can be the first words of a part
LETTERS = 22  # of the first words: longer ones go on in the next line
NEAREST = 24  # lines looked at closely for each part
OWN_NUMBERS = 3  # printed in the score: with them, the divisions of the catalogue are only proposals
FITS = 0.35  # share of the parts that must be found
CROWD = re.compile(r"^(tutti|coro|chor|choeur|chorus|all\b|i |gli |le |die |les |the )")  # nobody in particular


def _grams(text: str) -> set[str]:
    return {text[k:k + 3] for k in range(len(text) - 2)}


def _seen(words: str, lines: list[tuple[int, str, set[str], int]]) -> list[tuple[int, float]]:
    """The lines where some words may be, and how well: (line, likeness)."""
    own = _grams(words)
    common = sorted(((len(own & grams), k) for k, (_, _, grams, _) in enumerate(lines)), reverse=True)[:NEAREST]
    # they begin in the line itself: what follows it is only there for words that go on in the next one
    found = [(k, likeness(words, lines[k][1], lines[k][3] - 3)) for n, k in common if n >= max(1, len(own) // 6)]
    return [(k, like) for k, like in found if like >= LIKE]


def locate(parts: list[dict[str, Any]], sung: list) -> list[Entry]:
    """The parts with the bar where their first words are sung, in order; none if the list does not fit the score."""
    lines = []
    for k, s in enumerate(sung):
        text = _letters(s.text)
        after = next((_letters(o.text) for o in sung[k + 1:k + 6] if o.singer == s.singer and o.bar > s.bar), "")
        if len(text) >= 4:
            lines.append((s.bar, text + after[:12], _grams(text + after[:12]), len(text)))
    asked = [(p, _letters(p["incipit"])[:LETTERS]) for p in parts]
    asked = [(p, words) for p, words in asked if len(words) >= 5]
    if not lines or not asked:
        return []
    # best[i, j]: the most that the first i parts give in the first j lines, in order
    best = np.zeros((len(asked) + 1, len(lines) + 1))
    gains: list[dict[int, float]] = []
    for i, (_, words) in enumerate(asked, 1):
        here = {k: (like - LIKE + 0.1) * min(1.0, len(words) / 12) for k, like in _seen(words, lines)}  # short words are easily like others
        gains.append(here)
        row = best[i - 1].copy()
        for k, gain in here.items():
            row[k + 1] = max(row[k + 1], best[i - 1, k] + gain)
        best[i] = np.maximum.accumulate(row)
    out: list[Entry] = []
    j = len(lines)
    for i in range(len(asked), 0, -1):
        if best[i, j] <= best[i - 1, j] + 1e-12:
            continue  # this part is not in the score, or not in its place
        k = next(k for k in sorted(gains[i - 1]) if k < j and best[i - 1, k] + gains[i - 1][k] >= best[i, j] - 1e-12)
        part, words = asked[i - 1]
        out.append(Entry(lines[k][0], part.get("act") or 0, _number(part.get("number")), kind_of(part.get("kind") or "") or "",
                         part["incipit"], None, list(part.get("singers") or []), dict(_seen(words, lines))[k]))
        j = k
    out.reverse()
    return out if len(out) >= max(3, FITS * len(asked)) else []


def add(score: Score, works: list[dict[str, Any]]) -> None:
    """Gives the score what a catalogue knows of it: the work whose parts fit it best. Where the score has no table of contents of its
    own, the parts take its place; and they tell how the first words and the characters are spelt. A catalogue often divides more
    finely than the score, so when the score has numbers its parts are not sections for certain."""
    best: list[Entry] = []
    for w in works:
        found = locate(w["parts"], score.sung)
        if len(found) > len(best):
            best, score.parts = found, w["parts"]
    if best and not any(e.kind == "contents" for e in score.events):
        numbered = sum(e.kind == "number" for e in score.events) >= OWN_NUMBERS
        _add_contents(score.events, best, score.sung)
        for e in score.events:
            e.sure = e.kind != "contents" or not numbered
        score.events.sort(key=lambda e: e.bar)


def spelt(words: str, parts: list[dict[str, Any]]) -> str:
    """First words as the catalogue writes them, when it has some like them."""
    own = _letters(words)
    if len(own) < 5:
        return words
    best, like = words, 0.7
    for p in parts:
        other = _letters(p["incipit"])
        size = min(len(own), len(other), LETTERS)
        if size >= 5:
            ratio = SequenceMatcher(None, own[:size], other[:size], autojunk=False).ratio()
            if ratio > like:
                best, like = p["incipit"], ratio
    return best


def cast(parts: list[dict[str, Any]]) -> list[str]:
    """The characters that the parts name, those that sing more first."""
    found = Counter(s for p in parts for s in p.get("singers") or [])
    return [s[:1].upper() + s[1:] for s, _ in found.most_common() if not CROWD.match(fold(s))]


def _number(text: str | None) -> str | None:
    """"12a" -> "XIIa"."""
    digits = re.match(r"\d+", text or "")
    return roman(int(digits.group())) + text[digits.end():] if digits else None
