"""Proofreading a score: what a musician corrects without looking at the picture again, because it cannot be so. A key holds
until another one is printed, the violas do not play in the tenor clef, the flutes have the key of the strings.

Each rule has a weight: how often the recording sounds more like the corrected notes than like the ones that were read. It
was measured on operas with a recording (data/rules.json); a rule under one half is not applied, only told."""

from __future__ import annotations

import json
from collections import Counter, defaultdict
from dataclasses import dataclass
from functools import lru_cache
from statistics import median

from caesura_analysis import REPO_ROOT
from caesura_analysis.score.layout import PageMap, StaffMap

# the clef that an instrument always has, and the one it usually has (its low or high passages may change it)
ALWAYS = {"violin": "G", "viola": "C", "double_bass": "F", "cello_bass": "F", "flute": "G", "piccolo": "G", "oboe": "G",
          "clarinet": "G", "english_horn": "G", "trumpet": "G", "tuba": "F", "timpani": "F"}
USUALLY = {"cello": "F", "bassoon": "F", "horn": "G"}
MAY = {("viola", "G"), ("cello_bass", "C4")}  # seldom, but they do
AS_WRITTEN = {"voice", "violin", "viola", "cello", "cello_bass", "double_bass", "flute", "piccolo", "oboe", "bassoon"}
# fifths between the key of the strings and the one that an instrument tuned in another note reads
FIFTHS = {"do": 0, "c": 0, "sib": 2, "bb": 2, "b": 2, "la": -3, "a": -3, "mib": 3, "eb": 3, "es": 3, "fa": 1, "f": 1,
          "sol": -1, "g": -1, "re": -2, "d": -2, "mi": -4, "e": -4, "lab": 4, "ab": 4, "as": 4}
NO_KEY = {"horn", "trumpet", "timpani", "trombone"}  # older scores write their accidentals one by one
RIGHT, SHORT, WRONG = -0.1, -2.6, -4.6  # how likely a staff is read well, with accidentals missing, or as anything else
TOGETHER = 0.7  # the staves of a system are read badly together now and then
CHANGE, ANNOUNCED = 5.0, 1.5  # what a new key costs, and after a double barline or a sign that announces it
BLANK = -3.0  # nothing printed where a piece begins: most likely it has no key
ENOUGH = 20  # systems that show a habit of the edition
LEFT_OUT = 0.35  # a key is seen this much less where it is left out
SHORT_BARS = {"2/4", "3/8", "3/4", "6/8"}  # a whole note is longer than these bars
LONG_NOTES = 0.3  # share of the staves with one that is no accident of the reading


@dataclass
class Mark:
    """Something that cannot be so, and what was done about it."""
    rule: str
    page: int  # 0-based
    system: int
    staff: int | None
    was: str | int | None
    now: str | int | None
    done: bool = True  # False: only told


@lru_cache(maxsize=1)
def weights() -> dict[str, float | None]:
    found = json.loads((REPO_ROOT / "shared" / "data" / "rules.json").read_text(encoding="utf-8"))
    return {r["id"]: r["weight"] for r in found["reading"]}


def proofread(maps: list[PageMap], doubles: dict[int, list[tuple[int, int]]] | None = None, changes: dict | None = None,
              only: set[str] | None = None) -> list[Mark]:
    """Corrects the maps in place and tells what was corrected. `doubles` and `changes`: where a new key may be expected
    (score/doublebars.py, score/changes.py). `only`: these rules, whatever they weigh."""
    applied = only if only is not None else {name for name, w in weights().items() if w and w >= 0.5}
    systems = [(m, [m.staves[i] for i in y.staves], y.index) for m in sorted(maps, key=lambda m: m.page) for y in m.systems if y.staves]
    marks: list[Mark] = []
    _clefs(systems, marks, applied)
    _keys(systems, marks, applied, doubles or {}, changes or {})
    _times(systems, marks, changes or {})
    return marks


def _clefs(systems, marks: list[Mark], applied: set[str]) -> None:
    sings: dict[str, Counter] = defaultdict(Counter)
    for _, staves, _ in systems:
        for s in staves:
            if s.voice and s.label and s.clef:
                sings[s.label][s.clef] += 1
    for m, staves, y in systems:
        for s in staves:
            rule, clef = "clef_missing", None
            if s.clef is None:
                clef = ALWAYS.get(s.instrument) or USUALLY.get(s.instrument)
                if clef is None and s.voice and s.label in sings:
                    usual, n = sings[s.label].most_common(1)[0]
                    clef = usual if n >= 0.8 * sum(sings[s.label].values()) else None
            elif s.clef != ALWAYS.get(s.instrument, s.clef) and (s.instrument, s.clef) not in MAY:
                rule, clef = "clef_of_instrument", ALWAYS[s.instrument]
            if clef:
                marks.append(Mark(rule, m.page, y, s.index, s.clef, clef, rule in applied))
                if rule in applied:
                    s.clef = clef


def _times(systems, marks: list[Mark], changes: dict) -> None:
    """A whole note does not fit in a bar of three: when several staves have one, the time signature that holds is not the
    one that was read last, and another one was missed on the way."""
    time = None
    for m, staves, y in systems:
        time = next((s.time for s in staves if s.time), time)
        long = {k for s in staves for k in [s.index] if any(n.kind == "whole" for n in s.noteheads)}
        if time in SHORT_BARS and len(long) >= max(3, LONG_NOTES * len(staves)):
            marks.append(Mark("note_too_long", m.page, y, None, time, None, False))
        time = next((c.time for c in reversed(changes.get(m.page, [])) if c.system == y and c.time), time)


def _likely(read: int, key: int) -> float:
    if read == key:
        return RIGHT
    return SHORT if abs(read) < abs(key) and read * key >= 0 else WRONG


def _place(m: PageMap, y: int) -> tuple[int, bool]:
    """Left or right page, and whether it is the first system of it."""
    return m.page % 2, y == 0


def left_out(systems) -> set[tuple[int, bool]]:
    """The places of the book where this edition does not print the key: some old ones only do at the top of the left pages."""
    shown: dict[tuple[int, bool], list[bool]] = defaultdict(list)
    for m, staves, y in systems:
        shown[_place(m, y)].append(int(median(s.key for s in staves)) != 0)
    share = {p: sum(own) / len(own) for p, own in shown.items() if len(own) >= ENOUGH}
    most = max(share.values(), default=0.0)
    return {p for p, x in share.items() if x <= LEFT_OUT * most}


def keys_in_force(systems, doubles: dict, changes: dict, omitted: set[tuple[int, bool]] = frozenset()) -> list[int]:
    """The key of the strings in each system: all the systems are decided together, for a key holds until another is printed.
    `omitted`: where no key printed does not mean that there is none."""
    states = range(-7, 8)
    total = {k: 0.0 for k in states}
    back: list[dict[int, int]] = []
    before: tuple[int, int] | None = None
    dry_before = False
    for m, staves, y in systems:
        dry = len(staves) <= 4 and any(s.voice for s in staves)
        begins = before is None or dry != dry_before or any(s == before[1] for s, _ in doubles.get(before[0], [])) or any(
            t.role == "heading" and t.system == y for t in m.texts)
        told = begins or any(c.system == before[1] and c.key is not None for c in changes.get(before[0], []))
        cost = ANNOUNCED if told else CHANGE
        own = [s.key for s in staves if s.instrument in AS_WRITTEN and s.clef]
        if _place(m, y) in omitted and own and 2 * sum(r == 0 for r in own) >= len(own):
            seen = {k: BLANK if k and begins else 0.0 for k in states}  # a piece shows its key where it begins
        else:
            seen = {k: TOGETHER * sum(_likely(r, k) for r in own) for k in states}
        best = max(total, key=total.get)
        came = {k: k if total[k] >= total[best] - cost else best for k in states}
        total = {k: (total[k] if came[k] == k else total[best] - cost) + seen[k] for k in states}
        back.append(came)
        before, dry_before = (m.page, y), dry
    if not systems:
        return []
    at = max(total, key=total.get)
    out = []
    for came in reversed(back):
        out.append(at)
        at = came[at]
    return out[::-1]


def _keys(systems, marks: list[Mark], applied: set[str], doubles: dict, changes: dict) -> None:
    omitted = left_out(systems)
    keys = keys_in_force(systems, doubles, changes, omitted)
    usual: dict[tuple, Counter] = defaultdict(Counter)  # how far the key of a transposing instrument is
    for (_, staves, _), key in zip(systems, keys):
        for s in staves:
            if s.tuned_in and s.key:
                usual[(s.instrument, s.tuned_in)][s.key - key] += 1
    for (m, staves, y), key in zip(systems, keys):
        own = [s for s in staves if s.instrument in AS_WRITTEN]
        agree = sum(s.key == key for s in own)
        for s in staves:
            now = _key_of(s, key, usual)
            if now is None or now == s.key:
                continue
            # one staff against the others of its system, or a whole system against the ones around it
            rule = "key_of_system" if 2 * agree > len(own) else "key_holds"
            if s.key == 0 and not agree and _place(m, y) in omitted:
                rule = "key_left_out"
            elif s.instrument not in AS_WRITTEN:
                rule = "key_of_transposing"
            marks.append(Mark(rule, m.page, y, s.index, s.key, now, rule in applied))
            if rule in applied:
                s.key = now


def _key_of(s: StaffMap, key: int, usual: dict[tuple, Counter]) -> int | None:
    """The key that a staff must have, or None when it is not known."""
    if s.instrument in AS_WRITTEN:
        return key
    step = FIFTHS.get((s.tuned_in or "").strip().lower())
    if step is None or abs(key + step) > 7:
        return None
    if s.key == key + step or (s.key == 0 and s.instrument in NO_KEY):
        return s.key
    seen = usual[(s.instrument, s.tuned_in)]
    return key + step if seen and seen.most_common(1)[0][0] == step else None


def copy_into(corrected: list[PageMap], others: list[PageMap]) -> None:
    """The clefs and keys of the corrected maps in other maps of the same pages."""
    known = {m.page: m for m in corrected}
    for m in others:
        for s, o in zip(m.staves, known[m.page].staves):
            s.clef, s.key = o.clef, o.key
