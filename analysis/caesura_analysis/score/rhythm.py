"""How long each note lasts: the events (notes, chords and rests) of each bar of a staff, with where each one begins in the
bar and how long it lasts, in quarter notes.

The rhythm is not read yet. Each note is put where it is drawn in its bar, on a grid of sixteenths, and lasts until the next
one, at most as long as its head allows (a black head a quarter, a hollow one a half, a whole note a whole). The rests that
fill what is left are made up, not read: they are marked `read=False`, so that a bar counts as adding up to its metre only
when what was read does. This is the baseline the reading of rhythm is measured against.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from fractions import Fraction

from caesura_analysis.score.layout import StaffMap
from caesura_analysis.score.symbols import Head

GRID = Fraction(1, 4)  # where a note may begin, in quarter notes
LONGEST = {"whole": Fraction(4), "half": Fraction(2), "filled": Fraction(1)}  # the most that each head may last
VALUES = [Fraction(4), Fraction(2), Fraction(1), Fraction(1, 2), Fraction(1, 4), Fraction(1, 8)]  # whole to 32nd


@dataclass
class Note:
    step: int  # counted from C0, 7 to an octave, as written
    alter: int
    head: Head


@dataclass
class Event:
    onset: Fraction  # quarter notes from the start of the bar
    length: Fraction
    notes: list[Note] = field(default_factory=list)  # none: a rest
    x: int | None = None  # where it is drawn
    voice: int = 1
    read: bool = True  # False: made up to fill the bar

    @property
    def rest(self) -> bool:
        return not self.notes


def metre_length(time: str | None) -> Fraction:
    """How many quarter notes a bar of this time signature holds: "3/4" -> 3, "C" -> 4, "6/8" -> 3."""
    if time == "C|":
        return Fraction(4)
    if not time or "/" not in time:
        return Fraction(4)
    up, down = time.split("/", 1)
    if not (up.isdigit() and down.isdigit()) or not int(down):
        return Fraction(4)
    return Fraction(4 * int(up), int(down))


def first_place(found: list[tuple[int, float, int, int, str]]) -> float:
    """Where the first note of a bar stands, as a share of the bar, judged from all the notes of a system."""
    places = sorted(p for _bar, p, *_ in found)
    return min(0.12, places[len(places) // 50]) if places else 0.05


def _value(length: Fraction) -> Fraction:
    """The longest plain value that fits in `length`."""
    return next((v for v in VALUES if v <= length), VALUES[-1])


def _fill(length: Fraction, onset: Fraction, x: int | None = None) -> list[Event]:
    """Made-up rests for a gap, as plain values."""
    out = []
    while length >= VALUES[-1]:
        v = _value(length)
        out.append(Event(onset, v, x=x, read=False))
        onset, length = onset + v, length - v
    return out


def bar(heads: list[Head], found: list[tuple[int, float, int, int, str]], room: Fraction, first: float) -> list[Event]:
    """The events of one bar: `heads` are its heads from left to right, `found` what `pitches.written` says of each."""
    by_onset: dict[Fraction, list[Note]] = {}
    for (_bar, place, step, alter, _kind), head in zip(found, heads):
        at = round(Fraction(place - first) / Fraction(max(0.05, 0.97 - first)) * room / GRID) * GRID
        at = min(room - GRID, max(Fraction(0), at))
        by_onset.setdefault(at, []).append(Note(step, alter, head))
    events: list[Event] = []
    at = Fraction(0)
    starts = sorted(by_onset)
    for start, after in zip(starts, [*starts[1:], room]):
        if start > at:
            events += _fill(start - at, at)
        notes = by_onset[start]
        length = _value(min(after - start, max(LONGEST.get(n.head.kind, Fraction(1)) for n in notes)))
        events.append(Event(start, length, notes, x=min(n.head.x for n in notes)))
        at = start + length
    if at < room:
        events += _fill(room - at, at)
    return events


def bars(s: StaffMap, edges: list[tuple[int, int]], found: list[tuple[int, float, int, int, str]],
         room: Fraction | list[Fraction], first: float) -> list[list[Event]]:
    """The events of each bar of a staff. `found` is `pitches.written(s, edges)`, `room` the length of a bar in quarter
    notes (or of each bar) and `first` where the first note of a bar stands (`first_place`)."""
    rooms = room if isinstance(room, list) else [room] * len(edges)
    return [bar(heads_of(s, x0, x1), [f for f in found if f[0] == k], rooms[k], first)
            for k, (x0, x1) in enumerate(edges)]


def heads_of(s: StaffMap, x0: int, x1: int) -> list[Head]:
    """The heads of a staff between two places, from left to right (the order `pitches.written` gives them in)."""
    return sorted((n for n in s.noteheads if x0 <= n.x < x1), key=lambda n: n.x)


def sums(events: list[Event], room: Fraction) -> bool:
    """Whether what was read in a bar adds up to its metre in every voice, with nothing made up."""
    voices: dict[int, Fraction] = {}
    for e in events:
        if not e.read:
            return False
        voices[e.voice] = voices.get(e.voice, Fraction(0)) + e.length
    return bool(voices) and all(v == room for v in voices.values())
