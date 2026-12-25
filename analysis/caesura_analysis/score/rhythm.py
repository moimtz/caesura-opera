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
from dataclasses import dataclass, field, replace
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
    borrowed: bool = False  # its length is that of a note in the same column of another staff (`same_column`)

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


RARE = {Fraction(3, 2), Fraction(9, 2), Fraction(6)}  # 3/8, 9/8, 12/8: guessed only when most bars say so


def guess_time(spans: list[tuple[StaffMap, list[tuple[int, int]]]], least: float = 0.3) -> str | None:
    """The time signature of bars that print none, from what was read in them: the length the staves of most bars agree
    on (`evidence`, one bar of a system at a time), when it is a metre and at least `least` of those bars (and three)
    say so (or twice as many as say any other length), half of them for a rare metre; when too few bars tell, the same
    from each staff's bars on their own. 6/8 and
    3/4 last the same: 3/4 is given."""
    systems: dict[tuple, list[StaffMap]] = {}
    for s, edges in spans:
        systems.setdefault(tuple(edges), []).append(s)
    columns: Counter = Counter(q for edges, staves in systems.items() for q in evidence(staves, list(edges))
                               if q is not None)
    staves: Counter = Counter()  # when the staves seldom agree, each staff's bars on their own
    for s, edges in spans:
        for x0, x1 in edges:
            total = staff_total(s, x0, x1)
            if total is not None:
                staves[total] += 1
    for totals in (columns, staves):
        if not totals:
            continue
        (length, count), *rest = totals.most_common(2)
        second = rest[0][1] if rest else 0
        share = 0.5 if length in RARE else least
        clear = count >= 2 * second and length not in RARE  # far ahead of any other length
        if count >= 3 and (count >= share * sum(totals.values()) or clear) and length in METRES:
            return METRES[length]
    return None


def _total(items: list) -> Fraction:
    return sum((e.value for e in items if not (isinstance(e, written.Chord) and e.grace)), Fraction(0))


def staff_total(s: StaffMap, x0: int, x1: int) -> Fraction | None:
    """How long what was read in one bar of a staff lasts: as one voice, or as two voices that agree; None without notes."""
    chords = [c for c in s.values.chords if x0 <= c.x < x1] if s.values is not None else []
    if not any(not c.grace for c in chords):
        return None
    rests = [q for q in s.values.rests if x0 <= q.x < x1]
    one = _total([*chords, *rests])
    split = _voices(chords, rests, (s.top + s.bottom) / 2, s.spacing, one)
    if split:
        (a, ra), (b, rb) = split
        if _total([*a, *ra]) == _total([*b, *rb]):
            return _total([*a, *ra])
    return one


def evidence(staves: list[StaffMap], edges: list[tuple[int, int]]) -> list[Fraction | None]:
    """For each bar of a system, the length that most of its staves with notes add up to (at least half of them, and two;
    one when the system has one staff); None when they do not agree."""
    out: list[Fraction | None] = []
    for x0, x1 in edges:
        totals = [t for t in (staff_total(s, x0, x1) for s in staves) if t is not None]
        if not totals:
            out.append(None)
            continue
        length, count = Counter(totals).most_common(1)[0]
        out.append(length if count >= max(min(2, len(staves)), len(totals) / 2) else None)
    return out


def metres(time: str | None, printed: list[str | None], seen: list[Fraction | None],
           run: int = 3) -> tuple[list[str | None], list[str]]:
    """The time of each bar of a stretch of bars: the one printed at it, else the one before; and a change that no sign
    shows when `run` bars in a row (those that tell) add up to another common metre. With the reasons for those."""
    out: list[str | None] = []
    reasons: list[str] = []
    for k, (sign, length) in enumerate(zip(printed, seen)):
        ahead = [q for q in seen[k:] if q is not None][:run]
        agreed = ahead[0] if len(ahead) == run and len(set(ahead)) == 1 and ahead[0] in METRES else None
        if sign:
            time = sign
            if agreed is not None and agreed != metre_length(sign):  # a sign misread: 2/4 taken for 4/4
                time = _like(sign, agreed)
                reasons.append(f"bar {k + 1}: the sign reads {sign}, but {run} bars in a row add up to {time}")
        elif length is not None and length != metre_length(time) and agreed == length:
            reasons.append(f"bar {k + 1}: {METRES[length]} with no sign: {run} bars in a row add up to it, not to {time}")
            time = METRES[length]
        out.append(time)
    return out, reasons


def _like(sign: str, length: Fraction) -> str:
    """A time of this length written as near the sign as can be: with its lower number when it allows it."""
    down = int(sign.split("/")[1]) if "/" in sign and sign.split("/")[1].isdigit() else 4
    up = length * down / 4
    return f"{up}/{down}" if up.denominator == 1 else METRES[length]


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
        elif e.kind in ("rest_whole", "rest_half") and len(timed) == 1:
            # a whole rest alone fills the bar, whatever the metre; a half rest alone in a longer bar is one too, read
            # by its look (the two differ only by the line they hang from or sit on)
            events.append(Event(at, room, x=e.x, voice=voice))
        else:
            events.append(Event(at, e.value, x=e.x, voice=voice, value=_plain(e), dots=e.dots, tuplet=e.tuplet))
        at += events[-1].length
    if at > room or not any(not e.grace for e in events) or (room - at) % VALUES[-1]:
        return None  # it overruns the bar, or leaves a gap that no plain rest fills (a triplet cut short)
    if at < room:
        events += _fill(room - at, at, voice=voice)
    return events


# where the centre of each rest stands in a staff of one voice, in spaces below the middle line (measured on the benches)
REST_HOME = {"rest_whole": -1.0, "rest_half": -0.5, "rest_quarter": 0.0, "rest_8th": 0.0, "rest_16th": 0.5,
             "rest_32nd": 0.0}


def _exact(events: list[Event] | None) -> bool:
    return events is not None and all(e.read for e in events)


def _shared(chords: list[written.Chord]) -> tuple[list[written.Chord], dict[int, bool]]:
    """Chords whose heads on one stem are hollow and black are two voices sharing the stem: each is split in two, one
    for each kind of head; the part whose heads stand higher is the upper voice's. Returns the chords and, for each
    part, whether it is the upper one."""
    out: list[written.Chord] = []
    upper: dict[int, bool] = {}
    for c in chords:
        kinds = {h.kind for h in c.heads if not h.grace}
        if c.stem_x is None or not {"half", "filled"} <= kinds:
            out.append(c)
            continue
        parts = [replace(c, heads=[h for h in c.heads if h.kind == k]) for k in ("half", "filled")]
        high = min(parts, key=lambda p: sum(h.y for h in p.heads) / len(p.heads))
        for p in parts:
            upper[id(p)] = p is high
            out.append(p)
    return out, upper


def _voices(chords: list[written.Chord], rests: list[written.Rest], middle: float, sp: float,
            room: Fraction) -> tuple[tuple[list, list], tuple[list, list]] | None:
    """The bar as two voices, as engravers write them: the upper with its stems up, the lower with its stems down; a
    rest above the middle line is the upper voice's, below it the lower's, and on it the voice's that falls short.
    Two voices only when the bar shows them: two stems at one place, one up and one down, or a rest set above or below
    where a rest of one voice stands (`REST_HOME`), or two values at one place: hollow and black heads on one stem
    (`_shared`), or a whole note beside a stemmed chord (the higher of the two is the upper voice). Else (stems that turn
    with the pitch) None: one voice."""
    chords, shared = _shared(chords)
    stems = [c for c in chords if c.stem_x is not None and not c.grace]
    wholes = [c for c in chords if c.stem_x is None and c.kind == "whole"]
    beside = {id(w): min(h.y for c in stems if abs(c.x - w.x) <= 1.4 * sp for h in c.heads)
              for w in wholes if any(abs(c.x - w.x) <= 1.4 * sp for c in stems)}

    def upper(c: written.Chord) -> bool:
        if id(c) in shared:
            return shared[id(c)]
        if id(c) in beside:
            return min(h.y for h in c.heads) < beside[id(c)]
        return bool(c.up) or (c.up is None and c.heads[0].y < middle)

    up = [c for c in chords if upper(c)]
    down = [c for c in chords if not upper(c)]
    facing = bool(shared) or bool(beside) or any(
        a.up and b.up is False and abs(a.x - b.x) <= 1.4 * sp for a in stems for b in stems)
    def off(q: written.Rest) -> float:
        """How far a rest stands from where it stands in a staff of one voice, in spaces (down is more)."""
        return (q.y - middle) / sp - REST_HOME.get(q.kind, 0.0)

    aside = any(abs(off(q)) >= 0.9 for q in rests) and any(not c.grace for c in chords)
    if not (facing or aside) or not up or not down:
        return None
    high = [q for q in rests if off(q) <= -0.5]
    low = [q for q in rests if off(q) >= 0.5]

    def total(items: list) -> Fraction:
        return sum((e.value for e in items if not (isinstance(e, written.Chord) and e.grace)), Fraction(0))

    for q in rests:
        if -0.5 < off(q) < 0.5:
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


@dataclass
class SystemBars:
    """The bars of one system as read: its staves, where its bars are, the time of each, and each staff's events by bar."""
    system: int
    staves: list[StaffMap]
    edges: list[tuple[int, int]]
    times: list[str | None]
    events: dict[int, list[list[Event]]]  # by staff index


def read_page(pdf: str, pm, time: str | None = None,
              carried: dict[str, str] | None = None) -> tuple[list[SystemBars], str | None, list[str]]:
    """Every bar of a page read, with the time of each: printed at the start of its system or after its barline, else the
    one before (`time`, from the page before), else the one its bars show (`metres`); before any, the length most bars of
    the page add up to. Also the time in force at its end and the reasons for the times that no sign gave. `carried`: the
    "col celli" still in force from the systems before (`doubling`), kept up to date for the next page."""
    carried = {} if carried is None else carried
    from caesura_analysis.score import changes, pitches

    spans = list(pitches.spans(pm))
    new = [c for c in changes.on_page(pdf, pm) if c.time and not c.courtesy]
    printed: list[str | None] = []
    seen: list[Fraction | None] = []
    for y, members, edges in spans:
        for k, (x0, _x1) in enumerate(edges):
            at_start = next((s.time for s in members if s.time), None) if not k else None
            after = next((c.time for c in new if c.system == y and abs(c.x - x0) <= 20), None)
            printed.append(after or at_start)
        seen += evidence(members, edges)
    time = time or guess_time([(s, edges) for _, members, edges in spans for s in members])
    times, reasons = metres(time, printed, seen)
    out, at = [], 0
    for y, members, edges in spans:
        found = {s.index: pitches.written(s, edges) for s in members}
        first = first_place([w for f in found.values() for w in f])
        here = times[at:at + len(edges)]
        at += len(edges)
        rooms = [metre_length(q) for q in here]
        events = {s.index: bars(s, edges, found[s.index], rooms, first) for s in members}
        same_column(members, edges, found, rooms, events)
        for s in members:  # "col celli": its empty bars play what the staff it names plays
            source = source_of(s, members, doubling(s, carried))
            if source is not None:
                events[s.index] = [theirs if not any(not e.rest for e in mine) else mine
                                   for mine, theirs in zip(events[s.index], events[source.index])]
        out.append(SystemBars(y, members, edges, here, events))
    return out, (times[-1] if times else time), reasons


def same_column(members: list[StaffMap], edges: list[tuple[int, int]], found: dict, rooms: list[Fraction],
                events: dict[int, list[list[Event]]]) -> None:
    """A bar of a staff that does not add up takes the lengths of a staff of the same system whose bar does, when both
    have as many notes and rests, standing in the same columns: notes that stand one above the other begin together,
    so the same places make the same rhythm. One note or rest more or less, and nothing is taken."""
    for k, ((x0, x1), room) in enumerate(zip(edges, rooms)):
        donors = [s for s in members if sums(events[s.index][k], room)
                  and all(e.voice == 1 for e in events[s.index][k])]
        for s in members:
            if sums(events[s.index][k], room) or s.values is None:
                continue
            heads = heads_of(s, x0, x1)
            notes_of = {id(h): Note(step, alter, h) for (bar_, _p, step, alter, _k), h in
                        zip((f for f in found[s.index] if f[0] == k), heads)}
            mine = sorted([c for c in s.values.chords if x0 <= c.x < x1 and not c.grace and
                           any(id(h) in notes_of for h in c.heads)] +
                          [q for q in s.values.rests if x0 <= q.x < x1], key=lambda e: e.x)
            if not mine:
                continue
            for d in donors:
                theirs = [e for e in events[d.index][k] if not e.grace and e.x is not None]
                if len(theirs) != len(mine) or any(abs(a.x - b.x) > 0.8 * s.spacing for a, b in zip(mine, theirs)):
                    continue
                beamed = Counter(c.group for c in s.values.chords if c.group >= 0)
                if not all(_may_take(a, b, beamed) for a, b in zip(mine, theirs)):
                    continue
                out = []
                for item, e in zip(mine, theirs):
                    notes = [notes_of[id(h)] for h in item.heads if id(h) in notes_of] \
                        if isinstance(item, written.Chord) else []
                    out.append(Event(e.onset, e.length, notes, x=item.x, value=e.value, dots=e.dots, tuplet=e.tuplet,
                                     borrowed=True))
                events[s.index][k] = out
                break


def _may_take(item: written.Chord | written.Rest, theirs: Event, beamed: Counter) -> bool:
    """Whether a note or rest as read may take the length of the one in its column on another staff. Rests are read
    well: a rest must be the same. What reading misses (beams, flag strokes, a dot, a 3) makes a note look longer, so a
    note may become shorter, keeping a dot that was seen; it may become longer only under a beam (a slur along a beam
    is taken for one more), never a note with a flag of its own."""
    if isinstance(item, written.Rest):
        return theirs.rest and theirs.length == item.value
    if theirs.rest or theirs.dots < item.dots:
        return False
    return theirs.length <= item.value or beamed.get(item.group, 0) > 1


def doubling(s: StaffMap, carried: dict[str, str]) -> str | None:
    """The "col celli" in force on a staff: written on it, or written on the same instrument's staff in a system before,
    as long as it has had no music of its own since (slashes say "as before"). `carried` is kept up to date."""
    key = s.instrument if s.instrument not in (None, "unknown", "voice") else s.label
    if key is None:
        return s.doubles
    if s.doubles is not None:
        carried[key] = s.doubles
        return s.doubles
    if key in carried and s.values is not None and any(c.stem_x is not None or c.kind != "filled"
                                                       for c in s.values.chords):
        del carried[key]  # music of its own: the doubling is over
    return carried.get(key)


def source_of(s: StaffMap, members: list[StaffMap], doubles: str | None = None) -> StaffMap | None:
    """The staff whose notes an empty staff plays ("Col Celli" on it, `StaffMap.doubles`, or `doubles` carried from
    before): the nearest above of the instrument it names, else the nearest above with notes."""
    doubles = s.doubles if doubles is None else doubles
    if doubles is None:
        return None
    above = [m for m in members if m.top < s.top and m.noteheads]
    named = [m for m in above if doubles and m.instrument == doubles]
    return max(named or above, key=lambda m: m.top, default=None)

