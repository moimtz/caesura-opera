"""The reasons to divide a piece at each bar: what is printed there and what the music does. Each reason has a weight
(shared/data/rules.json, "form"); the sum says how much a division is worth, and the reasons go with it."""

from __future__ import annotations

import json
from functools import lru_cache

import numpy as np

from caesura_analysis import REPO_ROOT
from caesura_analysis.form import signs
from caesura_analysis.form.reader import Piece
from caesura_analysis.form.similarity import Likeness
from caesura_analysis.score import music
from caesura_analysis.score.toc import fold

PRINTED = ("act", "number", "heading", "tempo", "double", "repeat", "new_time", "new_key", "double_meter")
PLAYED = ("to_secco", "from_secco", *signs.NAMES)
NAMES = (*PRINTED, *PLAYED)
DRY = 2  # players under a dry recitative


@lru_cache(maxsize=1)
def weights() -> tuple[dict[str, float], float]:
    """(points of each reason, points that make a division)."""
    found = json.loads((REPO_ROOT / "shared" / "data" / "rules.json").read_text(encoding="utf-8"))["form"]
    return {r["id"]: r["points"] for r in found["reasons"]}, found["enough"]


def dry(piece: Piece) -> np.ndarray:
    """Which bars are a dry recitative: somebody sings near, over a bass alone."""
    voices = piece.voices
    count = len(piece.bars)
    if not voices:
        return np.zeros(count, bool)
    few = np.array([len(b.playing - voices) <= DRY for b in piece.bars], float)
    sung = np.array([bool(b.sung) or bool(b.playing & voices) for b in piece.bars], float)
    wide = np.ones(7) / 7
    return (np.convolve(few, wide, "same") > 0.6) & (np.convolve(sung, wide, "same") > 0.4)


def of(piece: Piece, like: Likeness | None = None) -> np.ndarray:
    """(bars, NAMES), each from 0 to 1."""
    count = len(piece.bars)
    out = np.zeros((count, len(NAMES)))
    at = {name: k for k, name in enumerate(NAMES)}
    tempo = ""
    secco = dry(piece)
    for k, b in enumerate(piece.bars):
        for kind, text in b.texts:
            if kind == "act":
                out[k, at["act"]] = 1
            elif kind == "heading":
                out[k, at["number" if music._number_of(text) else "heading"]] = 1
            elif kind == "tempo":
                plain = fold(text)
                out[k, at["tempo"]] = float(plain != tempo)
                tempo = plain
        out[k, at["new_time"]], out[k, at["new_key"]] = b.new_time, b.new_key
        if k:
            before = piece.bars[k - 1]
            out[k, at["double"]] = before.double and not before.repeat_to
            out[k, at["repeat"]] = before.repeat_to or b.repeat_from
            out[k, at["double_meter"]] = (before.double or before.repeat_to) and b.new_time
            out[k, at["to_secco"]] = secco[k] and not secco[k - 1]
            out[k, at["from_secco"]] = secco[k - 1] and not secco[k]
    out[:, len(PRINTED) + 2:] = signs.of(piece, like)
    return out


def worth(table: np.ndarray, points: dict[str, float] | None = None) -> np.ndarray:
    """The points of each bar. A reason a bar before or after counts half: the score and the reading are not that exact."""
    own = np.array([(points or weights()[0]).get(name, 0.0) for name in NAMES])
    near = np.zeros_like(table)
    near[1:] = table[:-1]
    near[:-1] = np.maximum(near[:-1], table[1:])
    return np.maximum(table, near / 2) @ own


def why(table: np.ndarray, bar: int) -> list[tuple[str, float]]:
    """The reasons for a division at a bar, the ones that count most first, with their points."""
    points = weights()[0]
    row = np.maximum(table[bar], np.maximum(table[max(0, bar - 1)], table[min(len(table) - 1, bar + 1)]) / 2)
    said = [(name, round(points.get(name, 0.0) * float(x), 1)) for name, x in zip(NAMES, row) if x > 0]
    return sorted((s for s in said if s[1] >= 0.2), key=lambda s: -s[1])


