"""Where the words that were heard are written in the score. What the recogniser understands is full of mistakes, and so is what was
read from the page, so they are compared by their letters, in phrases of a few words; a phrase that is like several places
counts a little in each, and the walk, that knows where the music comes from, decides."""

from __future__ import annotations

from collections import Counter
from difflib import SequenceMatcher

import numpy as np

from caesura_analysis.tasks.score_cuts.contents import _letters
from caesura_analysis.tasks.score_cuts.follow import COLUMNS, STEP

PHRASE = 16  # letters at least
SILENCE = 1.2  # seconds without words that end a phrase
LIKE = 0.62  # likeness from which a place counts
WORTH = 8.0  # how much a phrase understood without mistakes counts beside the harmony of a step (1 at most)
PLACES = 3  # for each phrase


def phrases(heard: list[tuple[float, float, str]]) -> list[list[tuple[float, float, str]]]:
    """Words one after another, in pieces of at least PHRASE letters."""
    out: list[list[tuple[float, float, str]]] = []
    now: list[tuple[float, float, str]] = []
    for w in heard:
        if now and (w[0] - now[-1][1] > SILENCE or sum(len(_letters(x[2])) for x in now) >= PHRASE):
            out.append(now)
            now = []
        now.append(w)
    if now:
        out.append(now)
    return [p for p in out if sum(len(_letters(x[2])) for x in p) >= PHRASE]


class Text:
    """All that is sung in the score, letter by letter, with the bar of each one (the letters of a line spread evenly on it)."""

    def __init__(self, sung: list):
        letters, bars = [], []
        for s in sorted(sung, key=lambda s: (s.bar, s.last)):
            own = _letters(s.text)
            letters.append(own)
            bars.append(np.linspace(s.bar, s.last + 0.99, len(own)) if own else np.zeros(0))
        self.letters = "".join(letters)
        self.bars = np.concatenate(bars) if bars else np.zeros(0)
        self.index: dict[str, list[int]] = {}
        for k in range(len(self.letters) - 2):
            self.index.setdefault(self.letters[k:k + 3], []).append(k)

    def find(self, phrase: str) -> list[tuple[float, float, float]]:
        """The places most like a phrase: (bar where it begins, bar where it ends, likeness)."""
        votes: Counter[int] = Counter()
        for k in range(len(phrase) - 2):
            for at in self.index.get(phrase[k:k + 3], ()):
                votes[(at - k) // 8] += 1
        out: list[tuple[float, float, float]] = []
        for near, n in votes.most_common(8):
            if n + votes[near + 1] < max(2, len(phrase) // 8):
                continue
            start = max(0, near * 8 - 2)
            piece = self.letters[start:start + len(phrase) + 12]
            match = SequenceMatcher(None, phrase, piece, autojunk=False)
            blocks = [b for b in match.get_matching_blocks() if b.size >= 2]
            if not blocks:
                continue
            first = max(0, blocks[0].b - blocks[0].a)
            own = piece[first:first + len(phrase)]
            like = SequenceMatcher(None, phrase, own, autojunk=False).ratio()
            if like >= LIKE and all(abs(self.bars[start + first] - o[0]) > 1 for o in out):
                last = min(len(self.bars) - 1, start + first + len(own) - 1)
                out.append((float(self.bars[start + first]), float(self.bars[last]), like))
        return sorted(out, key=lambda o: -o[2])[:PLACES]


def evidence(sung: list, heard: list[tuple[float, float, str]]) -> dict[int, list[tuple[int, int, float]]]:
    """What the words tell the walk: for a step of the recording, the rows of the score where it may be, and their worth."""
    text = Text(sung)
    out: dict[int, list[tuple[int, int, float]]] = {}
    for phrase in phrases(heard):
        places = text.find("".join(_letters(w[2]) for w in phrase))
        for first, last, like in places:
            worth = WORTH * (like - LIKE + 0.1) / (1.1 - LIKE) / len(places)
            for moment, bar in ((phrase[0][0], first), (phrase[-1][1], last)):
                out.setdefault(int(moment / STEP), []).append((int((bar - 0.75) * COLUMNS), int((bar + 1.75) * COLUMNS), worth))
    return out
