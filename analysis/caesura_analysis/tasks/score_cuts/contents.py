"""The table of contents, when a score has one in the language that is sung: it names every section with its first words and
its page, so each one is looked for on that page."""

from __future__ import annotations

import difflib
import re
from collections import Counter
from dataclasses import dataclass
from typing import Any

from caesura_analysis.score.layout import PageMap
from caesura_analysis.score.toc import fold

FAR = 45  # pages after the last one found where an entry without a page is sought
LEAST = 0.4  # share of its entries that must be found in the sung text: else it is in another language


@dataclass
class Entry:
    bar: int  # where its first words are sung
    act: int
    number: str | None
    kind: str
    incipit: str
    tempo: str | None
    singers: list[str]
    sure: float  # likeness of its words with the sung text


def _letters(text: str) -> str:
    return re.sub(r"[^a-z]", "", fold(text))


def page_offset(maps: list[PageMap]) -> int | None:
    """Pages of the file before the printed page 0, as most pages say."""
    votes = Counter(m.page + 1 - int(m.number) for m in maps if m.number and m.number.isdigit())
    if not votes:
        return None
    best, count = votes.most_common(1)[0]
    return best if count >= 3 else None


def likeness(words: str, line: str, begin: int | None = None) -> float:
    """How well the beginning of a section is in a line of sung text (letters only). `begin`: they start before that letter."""
    best = 0.0
    last = max(1, len(line) - min(len(words), 7) + 1)
    for k in range(0, last if begin is None else max(1, min(last, begin))):
        piece = line[k:k + len(words)]
        share = len(piece) / len(words)
        if share < 0.4:
            break
        ratio = difflib.SequenceMatcher(None, words[:len(piece)], piece, autojunk=False).ratio()
        best = max(best, ratio * (0.75 + 0.25 * min(1.0, share)))
    return best


def locate(structure: dict[str, Any], maps: list[PageMap], sung: list, bars: list) -> list[Entry]:
    """The entries of the table of contents with their bars, in order; none if it does not match the sung text."""
    offset = page_offset(maps)
    if offset is None:
        return []
    last = bars[-1].page if bars else 0
    lines = [(s.bar, bars[s.bar].page, _letters(s.text)) for s in sung]
    out: list[Entry] = []
    asked = matched = 0
    page = None
    for act in structure["acts"]:
        for number in act["numbers"]:
            for s in number["sections"]:
                if not out and s["kind"] in ("overture", "prelude"):  # the music opens with it
                    out.append(Entry(0, act["index"], number["label"], s["kind"], "", None, [], 1.0))
                    continue
                # a page that the file has not, or that goes back, was misread ("812" for 312)
                told = s["printed_page"] + offset - 1 if s["printed_page"] else None
                if told is not None and not (page or 0) - 1 <= told <= last:
                    told = None
                words = _letters(s["incipit"])[:20]
                if len(words) < 5 or told is None and page is None:
                    continue
                asked += 1
                low, high = (told, told + 2) if told is not None else (page, page + FAR)
                best, at = 0.0, None
                for bar, where, line in lines:
                    if low <= where <= high and len(line) >= 4:
                        like = likeness(words, line) - 0.004 * (where - low)
                        if like > best:
                            best, at = like, bar
                if best < (0.62 if told is not None else 0.75):
                    continue  # not seen on its page: the score says nothing of it
                matched += 1
                page = bars[at].page
                out.append(Entry(at, act["index"], number["label"], s["kind"], s["incipit"], s["tempo_marking"],
                                 list(s.get("characters") or []), best))
    if asked < 8 or matched < LEAST * asked:
        return []
    kept: list[Entry] = []
    for e in out:  # in the order of the score: an entry that goes back was misplaced
        if not kept or e.bar >= kept[-1].bar:
            kept.append(e)
        elif e.sure > kept[-1].sure:
            while kept and kept[-1].bar > e.bar and kept[-1].sure < e.sure:
                kept.pop()
            kept.append(e)
    return kept
