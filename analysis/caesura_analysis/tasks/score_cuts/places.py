"""The places of the score where a section can begin, and where the cut of each one falls in the sound.

A musician cuts where the score changes: a number, a recitative after an aria, a new tempo or key. So a cut is sought only
around those places, a few hundred in an opera. For each one, every point of the sound near it is weighed with all that is
known: what changes in the score there, how far it is from where the walk puts the place (seen from afar and closely), and
how it sounds: a pause, applause that ends, a new harmony."""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np

from caesura_analysis import alignment
from caesura_analysis.tasks.audio_cuts.candidates import FEATURE_NAMES, Candidates
from caesura_analysis.tasks.audio_cuts.features import Frames
from caesura_analysis.tasks.score_cuts import follow
from caesura_analysis.tasks.score_cuts.events import Event, Score
from caesura_analysis.tasks.score_cuts.join import bar_times

STRONG = ("act", "number", "contents", "heading", "double", "forces", "tempo", "key", "scene")
WEIGHT = {"number": 4, "act": 4, "contents": 4, "double": 3.5, "forces": 3, "heading": 3, "tempo": 2, "scene": 1, "key": 1}
TOGETHER = 7.0  # seconds: events closer than this are one place
REACH = 16.0  # seconds around a place where its cut can be
RECITATIVE = ("recit", "rec.")
PLACE_NAMES = [*STRONG, "recitative_mark", "to_secco", "from_secco", "kinds", "secco_before", "secco_after",
               "staves_before", "staves_after", "since_last", "to_next", "likeness_before", "likeness_after",
               "speed_before", "speed_after", "voice_before", "voice_after", "jumped", "in_piece", "since_number",
               "dry_before", "dry_after", "played"]
# what helps to tell the second of a cut, once its place is known
ABOUT_TIME = ("number", "forces", "tempo", "double", "to_secco", "from_secco", "speed_before", "speed_after")
NAMES = [*PLACE_NAMES, "gap", "gap_close", "gap_nearest", "agreement", "dry_step", "dry_right", *FEATURE_NAMES]


@dataclass
class Place:
    time: float  # where the walk puts it
    close: float  # where it seems to be, looked at closely
    bar: int
    kinds: set[str]
    events: list[Event]
    new_meter: bool = False  # a double barline with another time signature

    @property
    def certain(self) -> bool:
        """A number, an act or an entry of the table of contents always begins a section."""
        return any(e.kind in ("number", "act", "contents") and e.sure for e in self.events)


def dry_around(heard: np.ndarray | None, t: float) -> tuple[float, float]:
    """How much it sounds like a dry recitative in the seconds before and after a moment."""
    if heard is None:
        return 0.0, 0.0
    k = int(t / follow.STEP)
    before, after = heard[max(0, k - 14):max(0, k - 1)], heard[k + 1:k + 14]
    return float(before.mean()) if len(before) else 0.0, float(after.mean()) if len(after) else 0.0


def find(score: Score, w: follow.Walk, frames: Frames, shift: int = 0,
         heard: np.ndarray | None = None) -> tuple[list[Place], np.ndarray]:
    """The places, and what the score and the walk say of each one (PLACE_NAMES)."""
    count = len(score.bars)
    starts = bar_times(w, count)
    rows = follow.score_rows(score.bars)
    loud = alignment.loudness(frames)
    events = sorted((e for e in score.events if e.kind in STRONG), key=lambda e: (starts[e.bar], e.bar))
    groups: list[list] = []
    for e in events:
        if groups and starts[e.bar] - starts[groups[-1][0].bar] <= TOGETHER:
            groups[-1].append(e)
        else:
            groups.append([e])
    sung = np.sort(np.array([starts[s.bar] for s in score.sung])) if score.sung else np.zeros(0)
    like = np.concatenate([[0], np.cumsum(w.likeness)])
    n = len(w.rows)
    mains = [max(g, key=lambda e: WEIGHT[e.kind]) for g in groups]
    times = [float(starts[e.bar]) for e in mains]
    out: list[Place] = []
    table = []
    number_kind, last_number = None, 0.0
    for k, (g, main, t) in enumerate(zip(groups, mains, times)):
        kinds = {e.kind for e in g}
        for e in g:
            if e.kind == "number":
                number_kind, last_number = e.section_kind, t
        close = follow.closely(rows, starts, main.bar, frames, loud, shift)
        close = t if close is None or abs(close - t) > 2 * REACH else close
        a, b = max(0, main.bar - 4), min(count - 1, main.bar + 4)
        s = int(np.clip(t / follow.STEP, 0, n - 1))
        before, after = max(0, s - 24), min(n, s + 24)
        texts = " ".join(e.text.lower() for e in g)
        forces = [e.text for e in g if e.kind == "forces"]
        earlier, later = sung[sung < t - 1], sung[sung >= t - 1]
        table.append([
            *[float(kind in kinds) for kind in STRONG], float(any(x in texts for x in RECITATIVE)),
            float("secco" in forces), float("orchestra" in forces), float(len(kinds)),
            float(score.secco[a]), float(score.secco[b]), float(score.staves[a]), float(score.staves[b]),
            min(300.0, t - times[k - 1]) if k else 300.0, min(300.0, times[k + 1] - t) if k + 1 < len(times) else 300.0,
            (like[s] - like[before]) / max(1, s - before), (like[after] - like[s]) / max(1, after - s),
            (w.rows[s] - w.rows[before]) / follow.COLUMNS, (w.rows[after - 1] - w.rows[s]) / follow.COLUMNS,
            float(min(60.0, t - earlier.max())) if len(earlier) else 60.0,
            float(min(60.0, later.min() - t)) if len(later) else 60.0,
            float(np.max(np.diff(w.rows[max(0, s - 6):s + 7]), initial=0) > 2 * follow.COLUMNS),
            float(number_kind in ("introduzione", "finale", "scena")), min(600.0, t - last_number),
            *dry_around(heard, t), min(60.0, float(starts[min(count - 1, main.bar + 8)] - t))])
        out.append(Place(t, close, main.bar, kinds, g, any(e.bar in score.meters for e in g)))
    return out, np.array(table, np.float32).reshape(len(out), len(PLACE_NAMES))


@dataclass
class Pairs:
    """Every place with every point of the sound near it."""
    times: np.ndarray
    place: np.ndarray  # index of the place
    features: np.ndarray  # NAMES


def pairs(found: list[Place], table: np.ndarray, sound: Candidates, heard: np.ndarray | None = None) -> Pairs:
    times, owner, rows = [], [], []
    to_dry, from_dry = PLACE_NAMES.index("to_secco"), PLACE_NAMES.index("from_secco")
    for k, p in enumerate(found):
        low, high = min(p.time, p.close) - REACH, max(p.time, p.close) + REACH
        for i in np.flatnonzero((sound.times >= low) & (sound.times <= high)):
            t = sound.times[i]
            gap, close = t - p.time, t - p.close
            times.append(t)
            owner.append(k)
            before, after = dry_around(heard, t)
            way = table[k][to_dry] - table[k][from_dry]  # the side the score says the music goes to
            rows.append(np.concatenate([table[k], [gap, close, min(abs(gap), abs(close)), abs(p.time - p.close),
                                                   after - before, way * (after - before)],
                                        sound.features[i]]))
    return Pairs(np.array(times), np.array(owner, int), np.array(rows, np.float32).reshape(len(times), len(NAMES)))


def true_times(found: list[Place], true: list[float]) -> np.ndarray:
    """For each place, the cut made by hand that it stands for (the nearest, one to one), or nan."""
    out = np.full(len(found), np.nan)
    taken: set[int] = set()
    near = sorted((min(abs(p.time - t), abs(p.close - t)), k, j) for k, p in enumerate(found) for j, t in enumerate(true)
                  if min(abs(p.time - t), abs(p.close - t)) <= REACH)
    for _, k, j in near:
        if np.isnan(out[k]) and j not in taken:
            out[k] = true[j]
            taken.add(j)
    return out
