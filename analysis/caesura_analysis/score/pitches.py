"""From the map of a page to what sounds in each bar.

A head's height on the staff, its clef, the key and the accidentals before it give the written note; the key an
instrument is tuned in ("Corni in Mib") gives the sounding one. Only pitch classes are kept: they are enough to follow a
recording, and an octave read wrong does no harm. Bars come from the barlines of the system.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from caesura_analysis.score import symbols
from caesura_analysis.score.layout import PageMap, StaffMap

# the note on the first line of the staff, counted in steps from C0 (7 steps to an octave)
# the tenor's G clef ("G8") is read as written, like a G clef: that it sounds an octave lower is said in MusicXML
TOP_LINE = {"G": 5 * 7 + 3, "G8": 5 * 7 + 3, "F": 3 * 7 + 5, "C": 4 * 7 + 4, "C4": 4 * 7 + 2, "C1": 5 * 7 + 1}
SEMITONES = [0, 2, 4, 5, 7, 9, 11]  # C D E F G A B
SHARPS = [3, 0, 4, 1, 5, 2, 6]  # F C G D A E B, as steps
TUNING = {"do": 0, "c": 0, "re": 2, "d": 2, "mi": 4, "e": 4, "fa": 5, "f": 5, "sol": 7, "g": 7, "la": 9, "a": 9,
          "si": 11, "b": 10, "h": 11}
ALTERS = {"flat": -1, "sharp": 1, "natural": 0, "double_sharp": 2}


@dataclass
class Bar:
    page: int
    system: int
    x0: int
    x1: int
    top: int = 0  # of its system
    notes: list[tuple[float, int, str]] = field(default_factory=list)  # (place in the bar 0..1, pitch class, kind)


def tuning(name: str | None) -> int:
    """Semitones from the written note to the sounding one, within an octave: "Sib" -> 10, "Mib" -> 3."""
    if not name:
        return 0
    plain = name.strip().lower()
    flat = plain.endswith("b") and plain not in ("b",)
    sharp = plain.endswith("#")
    base = TUNING.get(plain.rstrip("b#") or "b", 0)
    return (base - int(flat) + int(sharp)) % 12


def _staff_notes(s: StaffMap, bars: list[tuple[int, int]]) -> list[tuple[int, float, int, str]]:
    """(bar, place, pitch class, kind) of the notes of a staff."""
    shift = tuning(s.tuned_in)
    return [(k, place, (SEMITONES[step % 7] + alter + shift) % 12, kind) for k, place, step, alter, kind in written(s, bars)]


def written(s: StaffMap, bars: list[tuple[int, int]]) -> list[tuple[int, float, int, int, str]]:
    """(bar, place, step, alteration, kind) of the notes of a staff as they are written. Steps count from C0, 7 to an octave."""
    if s.clef not in TOP_LINE or not s.noteheads:
        return []
    altered = {step: 0 for step in range(7)}
    for step in (SHARPS[:s.key] if s.key > 0 else SHARPS[::-1][:-s.key]):
        altered[step] = 1 if s.key > 0 else -1
    sp = s.spacing
    owned: dict[int, str] = {}  # each accidental belongs to one head: the one right after it, at its height
    for x, kind, y in sorted((q.box[2], q.kind, symbols.mark_height(q)) for q in s.symbols if q.kind in ALTERS):
        near = [(abs(y - n.y) / sp + 0.25 * (n.x - x) / sp, id(n)) for n in s.noteheads
                if 0 < n.x - x <= 2.2 * sp and abs(y - n.y) <= 0.6 * sp]
        if near:
            owned[min(near)[1]] = kind
    out = []
    for k, (x0, x1) in enumerate(bars):
        local: dict[int, int] = {}  # accidentals hold until the barline, for their own height
        inside = sorted((n for n in s.noteheads if x0 <= n.x < x1), key=lambda n: n.x)
        for n in inside:
            place = round((n.y - s.top) / (sp / 2))
            if id(n) in owned:
                local[place] = ALTERS[owned[id(n)]]
            clef = next((name for x, name in reversed(s.clefs) if x <= n.x), s.clef)  # a clef inside the staff
            step = TOP_LINE.get(clef, TOP_LINE[s.clef]) - place
            alter = local.get(place, altered[step % 7])
            out.append((k, (n.x - x0) / max(1, x1 - x0), step, alter, n.kind))
    return out


def spans(pm: PageMap) -> list[tuple[int, list[StaffMap], list[tuple[int, int]]]]:
    """The bars of each system of a page: (system, its staves, where each bar begins and ends)."""
    found = []
    for sy in pm.systems:
        staves = [pm.staves[i] for i in sy.staves]
        if not staves:
            continue
        spacing = staves[0].spacing
        ends = sorted(s.header_end for s in staves if s.header_end)
        start = ends[len(ends) // 2] if ends else sy.left
        lines = [x for x in staves[0].barlines if x > start + spacing]
        edges = [int(start - 0.3 * spacing), *lines]
        if not lines or sy.right - lines[-1] > 4 * spacing:
            edges.append(sy.right)
        found.append((sy.index, staves, [(a, b) for a, b in zip(edges, edges[1:]) if b - a >= 2.5 * spacing]))
    return found


def bars(pm: PageMap) -> list[Bar]:
    """The bars of a page, in order, with the notes of all its staves."""
    found: list[Bar] = []
    for system, staves, edges in spans(pm):
        own = [Bar(pm.page, system, a, b, pm.systems[system].top) for a, b in edges]
        for s in staves:
            for k, place, pitch, kind in _staff_notes(s, edges):
                own[k].notes.append((round(min(0.999, max(0.0, place)), 3), pitch, kind))
        found += own
    return found
