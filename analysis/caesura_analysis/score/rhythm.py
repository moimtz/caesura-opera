"""How long each note lasts: the events (notes, chords and rests) of each bar of a staff, with where each one begins in the
bar and how long it lasts, in quarter notes.

When the written values of a staff were read (score/values.py: stems, beams, flags, dots, triplets and the rests of the
network), the notes and rests of a bar follow one another, each as long as its value; grace notes take no time. A bar
is read as one voice, or as two (the upper with its stems up, the lower with its stems down, as engravers write them)
when one does not add up and two do. If they fall short of the metre, the rest of the bar is filled with rests that are
made up, not read (`read=False`); if they overrun it, the bar is read as below, and its lengths count as made up too.

Otherwise (the baseline) each note is put where it is drawn in its bar, on a grid of sixteenths, and lasts until the next
one, at most as long as its head allows (a black head a quarter, a hollow one a half, a whole note a whole), and the rests
that fill what is left are made up. A bar counts as adding up to its metre only when what was read does.
"""

from __future__ import annotations

from collections import Counter
from dataclasses import dataclass, field
from fractions import Fraction

from caesura_analysis.score import values as written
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
    value: Fraction | None = None  # its written value without dots or triplet (None: as long as it lasts)
    dots: int = 0
    tuplet: int = 0  # 3: a triplet
    grace: bool = False  # it takes no time: length 0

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


# a bar's length in quarter notes, and the time signature it most likely stands for when none is printed
# (rare metres, as 5/4, are left out: bars read with a note too many would be taken for them)
METRES = {Fraction(2): "2/4", Fraction(3): "3/4", Fraction(4): "4/4", Fraction(3, 2): "3/8", Fraction(9, 2): "9/8",
          Fraction(6): "12/8"}


def guess_time(spans: list[tuple[StaffMap, list[tuple[int, int]]]], least: float = 0.3) -> str | None:
    """The time signature of bars that print none, from what was read in them: the length that most bars with notes add
    up to, when it is a metre and at least `least` of them (and three) agree. 6/8 and 3/4 last the same: 3/4 is given."""
    totals: Counter = Counter()
    for s, edges in spans:
        if s.values is None:
            continue
        for x0, x1 in edges:
            chords = [c for c in s.values.chords if x0 <= c.x < x1 and not c.grace]
            if chords:
                totals[sum((e.value for e in [*chords, *(q for q in s.values.rests if x0 <= q.x < x1)]), Fraction(0))] += 1
    if not totals:
        return None
    length, count = totals.most_common(1)[0]
    return METRES.get(length) if count >= max(3, least * sum(totals.values())) else None


def first_place(found: list[tuple[int, float, int, int, str]]) -> float:
    """Where the first note of a bar stands, as a share of the bar, judged from all the notes of a system."""
    places = sorted(p for _bar, p, *_ in found)
    return min(0.12, places[len(places) // 50]) if places else 0.05


def _value(length: Fraction) -> Fraction:
    """The longest plain value that fits in `length`."""
    return next((v for v in VALUES if v <= length), VALUES[-1])


def _fill(length: Fraction, onset: Fraction, x: int | None = None, voice: int = 1) -> list[Event]:
    """Made-up rests for a gap, as plain values."""
    out = []
    while length >= VALUES[-1]:
        v = _value(length)
        out.append(Event(onset, v, x=x, voice=voice, read=False))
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


def _plain(e: written.Chord | written.Rest) -> Fraction:
    """A value without its dots and triplet."""
    if isinstance(e, written.Rest):
        return written.REST[e.kind]
    return written.HEAD[e.kind] if e.kind != "filled" else Fraction(1, 2 ** e.beams)


def read_bar(chords: list[written.Chord], rests: list[written.Rest], notes_of: dict[int, Note],
             room: Fraction, voice: int = 1) -> list[Event] | None:
    """The events of a bar (or of one voice of it) from the written values read in it, one after another; None when
    they overrun the bar."""
    items = sorted([*chords, *rests], key=lambda e: e.x)
    timed = [e for e in items if not (isinstance(e, written.Chord) and e.grace)]
    events: list[Event] = []
    at = Fraction(0)
    for e in items:
        if isinstance(e, written.Chord):
            notes = [notes_of[id(h)] for h in e.heads if id(h) in notes_of]
            if not notes:
                continue
            if e.grace:
                events.append(Event(at, Fraction(0), notes, x=e.x, voice=voice, value=_plain(e), grace=True))
                continue
            events.append(Event(at, e.value, notes, x=e.x, voice=voice, value=_plain(e), dots=e.dots, tuplet=e.tuplet))
        elif e.kind == "rest_whole" and len(timed) == 1:  # a whole rest alone fills the bar, whatever the metre
            events.append(Event(at, room, x=e.x, voice=voice))
        else:
            events.append(Event(at, e.value, x=e.x, voice=voice, value=_plain(e), dots=e.dots, tuplet=e.tuplet))
        at += events[-1].length
    if at > room or not any(not e.grace for e in events) or (room - at) % VALUES[-1]:
        return None  # it overruns the bar, or leaves a gap that no plain rest fills (a triplet cut short)
    if at < room:
        events += _fill(room - at, at, voice=voice)
    return events


def _exact(events: list[Event] | None) -> bool:
    return events is not None and all(e.read for e in events)


def _voices(chords: list[written.Chord], rests: list[written.Rest], middle: float, sp: float,
            room: Fraction) -> tuple[tuple[list, list], tuple[list, list]] | None:
    """The bar as two voices, as engravers write them: the upper with its stems up, the lower with its stems down; a
    rest above the middle line is the upper voice's, below it the lower's, and on it the voice's that falls short.
    None when its stems all point one way (one voice)."""
    up = [c for c in chords if c.up or (c.up is None and c.heads[0].y < middle)]
    down = [c for c in chords if not any(c is u for u in up)]
    if not any(c.up for c in up) or not any(c.up is False for c in down):
        return None
    high = [q for q in rests if q.y < middle - 0.6 * sp]
    low = [q for q in rests if q.y > middle + 0.6 * sp]

    def total(items: list) -> Fraction:
        return sum((e.value for e in items if not (isinstance(e, written.Chord) and e.grace)), Fraction(0))

    for q in rests:
        if abs(q.y - middle) <= 0.6 * sp:
            (high if total(up) + total(high) < room else low).append(q)
    return (up, high), (down, low)


def read_voices(chords: list[written.Chord], rests: list[written.Rest], notes_of: dict[int, Note], room: Fraction,
                middle: float, sp: float) -> list[Event] | None:
    """The events of a bar read as one voice or as two, whichever adds up: first one voice that adds up to the metre,
    then two that both do, then one that fits in the bar (with rests made up), then two that do; None if none fits."""
    one = read_bar(chords, rests, notes_of, room)
    if _exact(one):
        return one
    split = _voices(chords, rests, middle, sp, room)
    two = None
    if split:
        (a, ra), (b, rb) = split
        upper, lower = read_bar(a, ra, notes_of, room, 1), read_bar(b, rb, notes_of, room, 2)
        if upper is not None and lower is not None:
            two = upper + lower
    if _exact(two):
        return two
    return one if one is not None else two


def read(s: StaffMap, x0: int, x1: int, found: list[tuple[int, float, int, int, str]], room: Fraction,
         first: float) -> list[Event]:
    """The events of one bar of a staff, between x0 and x1; `found` is what `pitches.written` says of its heads."""
    heads = heads_of(s, x0, x1)
    if s.values is not None:
        notes_of = {id(h): Note(step, alter, h) for (_bar, _place, step, alter, _kind), h in zip(found, heads)}
        chords = [c for c in s.values.chords if x0 <= c.x < x1]
        rests = [q for q in s.values.rests if x0 <= q.x < x1]
        events = read_voices(chords, rests, notes_of, room, (s.top + s.bottom) / 2, s.spacing)
        if events is not None:
            return events
        guessed = bar(heads, found, room, first)
        for e in guessed:  # the values were read and do not fit: the lengths of the grid are guesses, not readings
            e.read = False
        return guessed
    return bar(heads, found, room, first)


def bars(s: StaffMap, edges: list[tuple[int, int]], found: list[tuple[int, float, int, int, str]],
         room: Fraction | list[Fraction], first: float) -> list[list[Event]]:
    """The events of each bar of a staff. `found` is `pitches.written(s, edges)`, `room` the length of a bar in quarter
    notes (or of each bar) and `first` where the first note of a bar stands (`first_place`)."""
    rooms = room if isinstance(room, list) else [room] * len(edges)
    return [read(s, x0, x1, [f for f in found if f[0] == k], rooms[k], first) for k, (x0, x1) in enumerate(edges)]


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
