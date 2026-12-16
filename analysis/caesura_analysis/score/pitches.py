"""From the map of a page to what sounds in each bar.

A head's height on the staff, its clef, the key and the accidentals before it give the written note; the key an
instrument is tuned in ("Corni in Mib") gives the sounding one. Only pitch classes are kept: they are enough to follow a
recording, and an octave read wrong does no harm. Bars come from the barlines of the system.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from caesura_analysis.score.layout import PageMap, StaffMap

# the note on the first line of the staff, counted in steps from C0 (7 steps to an octave)
TOP_LINE = {"G": 5 * 7 + 3, "F": 3 * 7 + 5, "C": 4 * 7 + 4, "C4": 4 * 7 + 2, "C1": 5 * 7 + 1}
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
    if s.clef not in TOP_LINE or not s.noteheads:
        return []
    altered = {step: 0 for step in range(7)}
    for step in (SHARPS[:s.key] if s.key > 0 else SHARPS[::-1][:-s.key]):
        altered[step] = 1 if s.key > 0 else -1
    marks = [(q.box[2], q.kind, _mark_height(q.kind, q.box)) for q in s.symbols if q.kind in ALTERS]
    shift = tuning(s.tuned_in)
    out = []
    for k, (x0, x1) in enumerate(bars):
        local: dict[int, int] = {}  # accidentals hold until the barline, for their own height
        inside = sorted((n for n in s.noteheads if x0 <= n.x < x1), key=lambda n: n.x)
        pending = sorted(m for m in marks if x0 - s.spacing <= m[0] < x1)
        for n in inside:
            place = round((n.y - s.top) / (s.spacing / 2))
            for x, kind, y in pending:
                if 0 < n.x - x <= 2.2 * s.spacing and abs(y - n.y) <= 0.6 * s.spacing:
                    local[place] = ALTERS[kind]
            step = TOP_LINE[s.clef] - place
            alter = local.get(place, altered[step % 7])
            pitch = (SEMITONES[step % 7] + alter + shift) % 12
            out.append((k, (n.x - x0) / max(1, x1 - x0), pitch, n.kind))
    return out


def _mark_height(kind: str, box: tuple[int, int, int, int]) -> float:
    """The line or space an accidental stands on: a flat's is in its belly, low in its box."""
    return box[1] + (0.72 if kind == "flat" else 0.5) * (box[3] - box[1])


def bars(pm: PageMap) -> list[Bar]:
    """The bars of a page, in order, with the notes of all its staves."""
    found: list[Bar] = []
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
        spans = [(a, b) for a, b in zip(edges, edges[1:]) if b - a >= 2.5 * spacing]
        own = [Bar(pm.page, sy.index, a, b, sy.top) for a, b in spans]
        for s in staves:
            for k, place, pitch, kind in _staff_notes(s, spans):
                own[k].notes.append((round(min(0.999, max(0.0, place)), 3), pitch, kind))
        found += own
    return found
