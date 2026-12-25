"""The written value of each note and rest of a staff, read from what is drawn around its heads.

The network (score/headnet.py) gives the heads and the marks that stand apart: rests, augmentation dots, flags, tremolo
strokes and the 3 of triplets. What joins them is read here from the page without its staff lines:

1. The stem of a head is the long vertical stroke that leaves from its side: from its right going up, from its left going
   down. The heads that share a stem are one chord; a head on the other side of a stem (in a second) joins its chord.
2. The beams of a stem are counted at its tip: the thick strokes that leave the stem there, on either side. A flag of
   the network near the tip counts as its strokes. A black head with no beam is a quarter; a hollow one a half; a whole
   note has no stem.
3. Augmentation dots stand to the right of a head, in its space (a head on a line has its dot in the space above). Two
   in a row are a double dot.
4. A 3 near the beams of a group makes all its notes triplets; without beams, the three notes nearest it.
5. A grace head (small) takes no time of the bar.

Everything here is a possibility for the bar to weigh (score/rhythm.py): what does not add up is left for it to judge.
"""

from __future__ import annotations

from collections import Counter
from dataclasses import dataclass, field
from fractions import Fraction

import numpy as np

from caesura_analysis.score.symbols import Head, Symbol, beams

REACH = 7.0  # spaces above and below the staff where stems are followed
GRACE_SURE = 0.35  # least likelihood of a small head to be a grace note (measured on hand-checked pages)
STEM = 2.2  # least length of a stem, in spaces
SIDE = (0.2, 1.0)  # how far from a head's centre its stem may stand, in spaces
REST = {"rest_whole": Fraction(4), "rest_half": Fraction(2), "rest_quarter": Fraction(1), "rest_8th": Fraction(1, 2),
        "rest_16th": Fraction(1, 4), "rest_32nd": Fraction(1, 8)}
HEAD = {"whole": Fraction(4), "half": Fraction(2), "filled": Fraction(1)}


@dataclass
class Chord:
    heads: list[Head]
    x: int  # where its heads stand
    stem_x: int | None = None  # the stem, when it has one
    tip: int | None = None  # the y of the stem's free end
    up: bool | None = None
    beams: int = 0  # beams or flag strokes at the tip
    dots: int = 0
    tuplet: int = 0  # 3: a triplet
    group: int = -1  # the beam it shares with other chords (-1: none)

    @property
    def grace(self) -> bool:
        return all(h.grace for h in self.heads)

    @property
    def kind(self) -> str:
        return Counter(h.kind for h in self.heads).most_common(1)[0][0]

    @property
    def value(self) -> Fraction:
        """Its written value in quarter notes, with dots and triplets."""
        v = HEAD[self.kind] if self.kind != "filled" else Fraction(1, 2 ** self.beams)
        return v * (2 - Fraction(1, 2 ** self.dots)) * (Fraction(2, 3) if self.tuplet == 3 else 1)


@dataclass
class Rest:
    kind: str  # one of REST
    x: int
    y: int
    dots: int = 0
    tuplet: int = 0

    @property
    def value(self) -> Fraction:
        return REST[self.kind] * (2 - Fraction(1, 2 ** self.dots)) * (Fraction(2, 3) if self.tuplet == 3 else 1)


@dataclass
class Values:
    chords: list[Chord] = field(default_factory=list)
    rests: list[Rest] = field(default_factory=list)


def _vertical(dark: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """For each pixel, how many dark pixels run up to it (itself included) and down from it."""
    h = dark.shape[0]
    up = np.zeros(dark.shape, np.int32)
    down = np.zeros(dark.shape, np.int32)
    for y in range(h):
        up[y] = np.where(dark[y], (up[y - 1] if y else 0) + 1, 0)
    for y in range(h - 1, -1, -1):
        down[y] = np.where(dark[y], (down[y + 1] if y < h - 1 else 0) + 1, 0)
    return up, down


def _room(c, y0: int, sp: float) -> float:
    """How far from a stem's tip its beams can reach: to near its first head."""
    ys = [h.y - y0 for h in c.heads]
    return (min(ys) - c.tip if c.up else c.tip - max(ys)) - 0.9 * sp


def _stem(up: np.ndarray, down: np.ndarray, x: int, y: int, sp: float) -> tuple[int, int, bool, int] | None:
    """The stem of a head at (x, y) of the region: (its x, the y of its tip, whether it goes up, its length)."""
    h, w = up.shape
    best = None
    for going_up in (True, False):
        side = 1 if going_up else -1
        cols = range(int(x + side * SIDE[0] * sp), int(x + side * SIDE[1] * sp) + side, side)
        rows = range(max(0, int(y - 0.5 * sp)), min(h, int(y + 0.5 * sp) + 1))
        for c in cols:
            if not 0 <= c < w:
                continue
            for r in rows:
                if not up[r, c]:
                    continue
                top, bottom = r - up[r, c] + 1, r + down[r, c] - 1
                length = bottom - top + 1
                if length < STEM * sp:
                    continue
                # it has to leave the head: going up, its far end above it and its near end at the head
                if going_up and not (top < y - 1.8 * sp and bottom <= y + 0.8 * sp):
                    continue
                if not going_up and not (bottom > y + 1.8 * sp and top >= y - 0.8 * sp):
                    continue
                tip = top if going_up else bottom
                if best is None or length > best[3]:
                    best = (c, tip, going_up, length)
                break
    return best


def _tip_runs(dark: np.ndarray, stem_x: int, tip: int, going_up: bool, room: float, sp: float,
              offsets: tuple[float, ...] = (0.45, 0.65)) -> list[list[tuple[int, int]]]:
    """The dark runs (start, end) of the columns a little away from a stem, from its tip toward the heads: one list for
    each column, left side first."""
    h, w = dark.shape
    step = 1 if going_up else -1  # from the tip toward the heads
    a = tip - step * int(0.25 * sp)
    b = tip + step * int(min(room, 3.2 * sp))
    lo, hi = sorted((a, b))
    lo, hi = max(0, lo), min(h, hi + 1)
    out = []
    for side in (-1, 1):
        for off in offsets:
            c = int(stem_x + side * off * sp)
            if not 0 <= c < w:
                out.append([])
                continue
            runs = np.diff(np.concatenate([[0], dark[lo:hi, c].astype(np.int8), [0]]))
            out.append(list(zip(np.flatnonzero(runs == 1), np.flatnonzero(runs == -1))))
    return out


def beam_unit(dark: np.ndarray, stems: list[tuple[int, int, bool, float]], sp: float) -> tuple[float, float]:
    """The edition's beam, in pixels: how thick one beam is (the commonest stroke at the tips of stems) and how far one
    beam is from the next (from the tips where two stand apart). Editions differ: half a space and three quarters is
    a modern engraving, nine tenths and a whole space a dark old print. Few strokes: the modern measure."""
    thick, pitch = [], []
    for stem_x, tip, up, room in stems:
        for runs in _tip_runs(dark, stem_x, tip, up, room, sp, (0.55,)):
            runs = [(s0, e0) for s0, e0 in runs if 0.2 * sp <= e0 - s0 <= 3.0 * sp]
            thick += [e0 - s0 for s0, e0 in runs if e0 - s0 <= 1.3 * sp]
            pitch += [s1 - s0 for (s0, e0), (s1, _e1) in zip(runs, runs[1:]) if s1 - e0 <= 0.8 * sp]
    if len(thick) < 8:
        return 0.5 * sp, 0.75 * sp
    one = float(np.median(sorted(thick)[len(thick) // 4:]))  # the thin quarter are stems and hairlines brushed
    apart = float(np.median(pitch)) if len(pitch) >= 6 else one + 0.15 * sp
    return one, max(apart, one + 0.05 * sp)


def _strokes(dark: np.ndarray, stem_x: int, tip: int, going_up: bool, room: float, sp: float,
             unit: tuple[float, float] | None = None) -> int:
    """How many thick strokes leave a stem at its tip (beams or the strokes of a flag), counted on the side that has
    most, a little away from the stem; a block of beams run together counts as the beams it is thick enough for, by
    the edition's beam (`beam_unit`)."""
    one, apart = unit or (0.5 * sp, 0.75 * sp)
    columns = _tip_runs(dark, stem_x, tip, going_up, room, sp)
    longest = one + 3.3 * apart
    most = 0
    for side in (0, 2):
        # beams a scan has run together count by how many fit in their thickness: one, then one more every `apart`
        counts = [sum(max(1, round((e0 - s0 - one) / apart) + 1) for s0, e0 in runs if 0.2 * sp <= e0 - s0 <= longest)
                  for runs in columns[side:side + 2]]
        most = max(most, min(counts))
    return min(most, 4)


def read(clean: np.ndarray, s, heads: list[Head], marks: list[Symbol]) -> Values:
    """The chords and rests of a staff, with their values, from the page without staff lines."""
    sp = s.spacing
    y0, y1 = max(0, int(s.top - REACH * sp)), min(clean.shape[0], int(s.bottom + REACH * sp))
    x0, x1 = s.left, s.right + 1
    region = clean[y0:y1, x0:x1]
    up, down = _vertical(region)
    beam = beams(region, sp, longest=1.6)  # the beam of a dotted pair is short

    stems: list[tuple[int, int, bool, int] | None] = [
        _stem(up, down, h.x - x0, h.y - y0, sp) if h.kind != "whole" else None for h in heads]
    chords: list[Chord] = []
    for h, st in sorted(zip(heads, stems), key=lambda q: q[0].x):
        if st is not None:
            c, tip, going_up, _ = st
            same = next((ch for ch in chords if ch.stem_x is not None and abs(ch.stem_x - c) <= 0.25 * sp
                         and ch.up == going_up and abs(ch.tip - tip) <= 0.6 * sp), None)
            if same:
                same.heads.append(h)
                continue
            chords.append(Chord([h], h.x, c, tip, going_up))
        else:
            chords.append(Chord([h], h.x))
    # a head with no stem of its own next to a chord's stem (a second, or a head of a chord the stem passes by)
    lone = [ch for ch in chords if ch.stem_x is None and ch.kind != "whole"]
    for ch in lone:
        h = ch.heads[0]
        near = [o for o in chords if o.stem_x is not None and abs(o.stem_x + x0 - h.x) <= 1.1 * sp
                and _along(o, h.y, y0, sp)]
        if near:
            o = min(near, key=lambda o: abs(o.stem_x + x0 - h.x))
            o.heads.append(h)
            chords.remove(ch)
    # a black head left without a stem, with a beam right above its right side or below its left: its stem is short,
    # as when a beam slants toward it; the beam's far edge is its tip
    for ch in chords:
        if ch.stem_x is not None or ch.kind != "filled" or len(ch.heads) != 1:
            continue
        hx, hy = ch.heads[0].x - x0, ch.heads[0].y - y0
        for going_up in (True, False):
            c = int(hx + (0.55 if going_up else -0.55) * sp)
            a0, a1 = (int(hy - 2.6 * sp), int(hy - 0.6 * sp)) if going_up else (int(hy + 0.6 * sp), int(hy + 2.6 * sp))
            a0, a1 = max(0, a0), min(region.shape[0], a1)
            if not 0 <= c < region.shape[1] or a1 <= a0:
                continue
            rows = np.flatnonzero(beam[a0:a1, max(0, c - 1):c + 2].any(axis=1))
            if len(rows) and region[min(a0 + rows[-1], hy) if going_up else hy:
                                    hy if going_up else a0 + rows[0] + 1, c].mean() > 0.8:
                ch.stem_x, ch.up = c, going_up
                ch.tip = a0 + (rows[0] if going_up else rows[-1])
                break
    # whole notes standing together are one chord
    wholes = [ch for ch in chords if ch.stem_x is None]
    for a in wholes:
        for b in wholes:
            if a is not b and a in chords and b in chords and abs(a.x - b.x) <= 0.4 * sp:
                a.heads += b.heads
                chords.remove(b)

    # a grace note is fairly sure and stands right before a plain one; a small head that is not one is a plain note when it
    # has a stem, and a smudge taken for a head when it has none
    for ch in list(chords):
        if not ch.grace:
            continue
        if max(h.like for h in ch.heads) >= GRACE_SURE and any(not o.grace and 0 < o.x - ch.x <= 5 * sp for o in chords):
            continue
        if ch.stem_x is None:
            chords.remove(ch)
        for h in ch.heads:
            h.grace = False
    unit = None  # the edition's beam, measured on this staff once its stems are known
    flags = [m for m in marks if m.kind.startswith("flag_")]
    tremolos = [m for m in marks if m.kind.startswith("tremolo_")]
    beam_marks = [m for m in marks if m.kind.startswith("beam_")]
    for ch in chords:
        ch.x = int(round(np.median([h.x for h in ch.heads])))
        if ch.stem_x is None and ch.kind == "filled" and not ch.grace:
            # a flag where the tip of its stem would be: a flagged note whose stem was not seen (up: right and above,
            # down: from its left side and below)
            h = ch.heads[0]
            for going_up, dy in ((True, -1), (False, 1)):
                near = [f for f in flags if (0.2 <= (f.cx - h.x) / sp <= 1.8 if going_up else -0.9 <= (f.cx - h.x) / sp
                                             <= 0.9) and 1.5 <= dy * (f.cy - h.y) / sp <= 4.0]
                if near:
                    f = min(near, key=lambda f: abs(f.cx - h.x))
                    ch.stem_x = int(h.x + (0.55 if going_up else -0.55) * sp) - x0
                    ch.tip, ch.up = int(f.cy + dy * 0.5 * sp) - y0, going_up
                    break
        if ch.stem_x is None:
            continue
        ys = [h.y - y0 for h in ch.heads]
        room = (min(ys) - ch.tip if ch.up else ch.tip - max(ys)) - 0.9 * sp
        if unit is None:
            unit = beam_unit(region, [(c.stem_x, c.tip, c.up, _room(c, y0, sp)) for c in chords if c.stem_x is not None], sp)
        ch.beams = _strokes(region, ch.stem_x, ch.tip, ch.up, room, sp, unit)
        tip_y = ch.tip + y0
        flag = [f for f in flags if -0.4 * sp <= f.cx - (ch.stem_x + x0) <= 1.6 * sp and abs(f.cy - tip_y) <= 2.5 * sp]
        # the network's count of the beams at this tip (a model of 26 classes), unless a surer flag stands there
        beamed = [b for b in beam_marks if abs(b.cx - (ch.stem_x + x0)) <= 0.8 * sp and abs(b.cy - tip_y) <= 1.2 * sp]
        if beamed and (not flag or max(b.score for b in beamed) >= max(f.score for f in flag)):
            ch.beams = int(max(beamed, key=lambda b: b.score).kind[-1])
        elif flag:
            ch.beams = max(int(min(flag, key=lambda f: abs(f.cy - tip_y)).kind[-1]), 0)
        else:
            # a tremolo's slashes across the stem are not beams: the note keeps its written value
            top, bottom = sorted((min(ys) + y0 if ch.up else max(ys) + y0, tip_y))
            slashes = [t for t in tremolos if abs(t.cx - (ch.stem_x + x0)) <= 0.8 * sp
                       and top + 0.5 * sp <= t.cy <= bottom + 0.5 * sp]
            if slashes:
                ch.beams = max(0, ch.beams - max(int(t.kind[-1]) for t in slashes))
    _groups(chords, beam, sp)

    dots = [m for m in marks if m.kind == "dot"]
    for ch in chords:
        ch.dots = max(_dots(dots, h.x, h.y, sp) for h in ch.heads)

    rests = [Rest(m.kind, int(m.cx), int(m.cy)) for m in marks if m.kind in REST
             and s.top - 1.5 * sp <= m.cy <= s.bottom + 1.5 * sp]
    for q in rests:
        q.dots = _dots(dots, q.x, q.y, sp, rest=True)

    for ch in chords:  # from here on, places on the page
        if ch.stem_x is not None:
            ch.stem_x, ch.tip = ch.stem_x + x0, ch.tip + y0
    return Values(sorted(chords, key=lambda c: c.x), sorted(rests, key=lambda q: q.x))


def _along(o: Chord, y: float, y0: int, sp: float) -> bool:
    """Whether a head at height y (of the page) stands along a chord's stem: between its tip and a little beyond its
    farthest head (`y0`: the row of the region where the tip was found)."""
    tip = o.tip + y0
    ys = [q.y for q in o.heads]
    if o.up:
        return tip + 0.8 * sp <= y <= max(ys) + 1.2 * sp
    return min(ys) - 1.2 * sp <= y <= tip - 0.8 * sp


def _groups(chords: list[Chord], beam: np.ndarray, sp: float) -> None:
    """The chords joined by a beam: a stem and the next one that points the same way (another voice may stand between
    them), with a beam running between them, at their tips or a little nearer the heads (a broken outer beam leaves a
    tip beyond the beam that was found)."""
    stemmed = sorted((c for c in chords if c.stem_x is not None and c.beams), key=lambda c: c.stem_x)
    reach = max(1, int(0.3 * sp))
    for k, c in enumerate(stemmed):
        c.group = k
    for i, a in enumerate(stemmed):
        b = next((o for o in stemmed[i + 1:] if o.up == a.up), None)
        if b is None or b.stem_x - a.stem_x > 12 * sp:
            continue
        n = max(2, (b.stem_x - a.stem_x) // 2)
        xs = np.linspace(a.stem_x, b.stem_x, n).round().astype(int)
        inward = 1 if a.up else -1
        for off in np.arange(0, 1.6 * sp, 0.15 * sp):
            ys = np.linspace(a.tip, b.tip, n).round().astype(int) + int(inward * off)
            on = [beam[max(0, y - reach):y + reach + 1, x].any() for x, y in zip(xs, ys)
                  if 0 <= x < beam.shape[1] and 0 <= y < beam.shape[0]]
            if on and np.mean(on) >= 0.85:
                old = b.group
                for o in stemmed:
                    if o.group == old:
                        o.group = a.group
                break


def _dots(dots: list[Symbol], x: int, y: int, sp: float, rest: bool = False) -> int:
    """How many augmentation dots follow a head (or a rest) at (x, y)."""
    first = [d for d in dots if 0.5 * sp <= d.cx - x <= (1.8 if rest else 2.0) * sp
             and -(1.0 if rest else 0.85) * sp <= d.cy - y <= (1.0 if rest else 0.35) * sp]
    if not first:
        return 0
    d = min(first, key=lambda d: d.cx)
    second = any(0.3 * sp <= e.cx - d.cx <= 1.0 * sp and abs(e.cy - d.cy) <= 0.3 * sp for e in dots)
    return 2 if second else 1


def triplets(staves: list) -> None:
    """The 3s of a page, each read once, made triplets: of the beamed group, on any staff, whose beam it stands beyond and
    nearest; else (a bracket) of the three unbeamed notes or rests of the nearest staff that are nearest it."""
    threes: list[tuple[Symbol, object]] = []
    for s in staves:
        if s.values is None:
            continue
        for m in sorted((m for m in s.marks if m.kind == "tuplet_3"), key=lambda m: -m.score):
            if not any(abs(m.cx - o.cx) <= 0.8 * s.spacing and abs(m.cy - o.cy) <= 0.8 * s.spacing for o, _ in threes):
                threes.append((m, s))  # one 3 is found by the strips of two staves, and sometimes twice side by side
    groups: list[tuple[list[Chord], object]] = []
    for s in staves:
        if s.values is None:
            continue
        by: dict[int, list[Chord]] = {}
        for c in s.values.chords:
            if c.group >= 0 and not c.grace:
                by.setdefault(c.group, []).append(c)
        groups += [(sorted(g, key=lambda c: c.x), s) for g in by.values() if len(g) > 1]

    beamed = {id(c) for g, _ in groups for c in g}

    def beyond(g: list[Chord], t: Symbol, sp: float) -> float | None:
        """How far a 3 stands from a group's beam, when it stands beyond it (away from the heads) and over it."""
        if not g[0].x - 0.8 * sp <= t.cx <= g[-1].x + 0.8 * sp:
            return None
        ups = sum(1 for c in g if c.up) >= len(g) / 2
        tips = [c.tip for c in g]
        if not (t.cy < min(tips) + 0.5 * sp if ups else t.cy > max(tips) - 0.5 * sp):
            return None
        gap = min(abs(tip - t.cy) for tip in tips)
        return gap if gap <= 2.6 * sp else None

    for t, s0 in threes:
        sp = s0.spacing
        near = [(d, g) for g, s in groups if (d := beyond(g, t, s.spacing)) is not None]
        if near:
            g = min(near, key=lambda q: q[0])[1]
            if len(g) > 3:  # a long beam holds more than the triplet: the 3 stands over the middle of its three notes
                k = min(range(len(g) - 2), key=lambda i: abs(sum(c.x for c in g[i:i + 3]) / 3 - t.cx))
                g = g[k:k + 3]
            for c in g:
                c.tuplet = 3
            continue
        own = min((s for s in staves if s.values is not None),
                  key=lambda s: max(0.0, s.top - t.cy, t.cy - s.bottom), default=None)
        if own is None or t.score < 0.5 or max(own.top - t.cy, t.cy - own.bottom) > 3.0 * own.spacing:
            continue  # without a beam, a 3 must be sure and near its staff (an S of the text above looks like one)
        loose = sorted([c for c in own.values.chords if not c.grace and id(c) not in beamed] + own.values.rests,
                       key=lambda e: e.x)
        if len(loose) < 3:
            continue
        k = min(range(len(loose) - 2), key=lambda i: abs(sum(e.x for e in loose[i:i + 3]) / 3 - t.cx))
        if abs(loose[k + 1].x - t.cx) <= 2.5 * sp:
            for e in loose[k:k + 3]:
                e.tuplet = 3
