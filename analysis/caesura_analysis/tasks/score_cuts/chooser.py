"""Which places of the score are cuts, and the second of each one: two choosers learnt from operas cut by hand.

The first looks at the score (what changes there) and the second at the sound near the place. A number, an act or an entry of
the table of contents needs no choosing: it is a section for sure."""

from __future__ import annotations

import pickle
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np

from caesura_analysis.tasks.score_cuts import reasons
from caesura_analysis.tasks.score_cuts.places import ABOUT_TIME, NAMES, PLACE_NAMES, Pairs, Place, true_times

APART = 5.0  # seconds: no section is shorter
EXACT = 0.75  # seconds: a point of the sound this close to the cut made by hand is the right one
PLAYED = PLACE_NAMES.index("played")
TIME_COLUMNS = [*range(len(PLACE_NAMES), len(NAMES)), *(NAMES.index(x) for x in ABOUT_TIME)]
METER = 0.6  # a double barline with another time signature: a new section more often than not, whatever was learnt
NEAR = 4.0  # seconds: a cut farther than this from where the walk puts its place needs better reasons in the sound
SPARSE = 180.0  # seconds: an opera has at least a section for each stretch like this
MANY_ENTRIES = 20  # with a table of contents this full, the score has little to add to it


@dataclass
class Cut:
    time: float
    sure: float
    place: Place
    why: list[tuple[str, float]] = field(default_factory=list)  # the rules that speak of it, and how often each is right


@dataclass
class Example:
    """An opera cut by hand, as the choosers see it."""
    places: list[Place]
    table: np.ndarray
    pairs: Pairs
    true: list[float]


@dataclass
class Chooser:
    where: object  # which places
    when: list  # which second, two kinds of trees that vote together
    ear: object = None  # hears dry recitatives (dry.py)
    threshold: float = 0.4
    rules: reasons.Reasons | None = None  # say why; they do not choose
    trained_on: list[str] = field(default_factory=list)
    names: list[str] = field(default_factory=lambda: list(NAMES))

    def cuts(self, found: list[Place], table: np.ndarray, near: Pairs) -> list[Cut]:
        if not found:
            return []
        sure = self.where.predict_proba(table)[:, 1]
        true = reasons.spoken(found, table, near)
        sure = np.array([max(s, METER) if p.new_meter else s for p, s in zip(found, sure)])
        votes = sum(m.predict_proba(near.features[:, TIME_COLUMNS])[:, 1] for m in self.when) / len(self.when)
        votes = votes * _nearness(found, near)
        listed = sum("contents" in p.kinds for p in found) >= MANY_ENTRIES
        chosen: list[Cut] = []
        order = sorted(range(len(found)), key=lambda k: (not found[k].certain, -sure[k]))
        # the choosers learnt from operas in numbers; in one that goes on without them nothing looks so sure, and the best places
        # are taken anyway until the sections have a usual length
        enough = max(p.time for p in found) / SPARSE
        for k in order:
            p = found[k]
            if table[k][PLAYED] < 1.5:  # its bars take no time: the recording leaves it out
                continue
            least = max(self.threshold, 0.55) if listed else self.threshold
            if not p.certain and sure[k] < least and len(chosen) >= enough:
                continue
            own = np.flatnonzero(near.place == k)
            best = own[int(np.argmax(votes[own]))] if len(own) else None
            time = float(near.times[best]) if best is not None else p.time
            exact = float(votes[best]) if best is not None else 0.2
            if time > 2.0 and all(abs(time - c.time) >= APART for c in chosen):
                share = max(0.75, float(sure[k])) if p.certain else float(sure[k])
                chosen.append(Cut(time, round(float(np.sqrt(share * exact)), 3), p, self.rules.why(true[k]) if self.rules else []))
        return sorted(chosen, key=lambda c: c.time)

    def save(self, path: Path) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(pickle.dumps(self))

    @staticmethod
    def load(path: Path) -> "Chooser":
        found = pickle.loads(path.read_bytes())
        if found.names != NAMES:
            raise ValueError("the app learnt to cut with other signs: run train-score again")
        return found


def _nearness(found: list[Place], near: Pairs) -> np.ndarray:
    """How believable each point of the sound is by its distance to its place: the sound alone is drawn to any great pause."""
    walk = np.array([p.time for p in found])[near.place]
    close = np.array([p.close for p in found])[near.place]
    far = np.minimum(np.abs(near.times - walk), np.abs(near.times - close))
    return 0.1 + 0.9 * np.exp(-((far / NEAR) ** 2) / 2)


def learn(examples: list[Example], trained_on: list[str] | None = None, ear: object = None) -> Chooser:
    from sklearn.ensemble import ExtraTreesClassifier, HistGradientBoostingClassifier

    stands = [true_times(e.places, e.true) for e in examples]
    where = ExtraTreesClassifier(800, min_samples_leaf=3, max_features=0.4, class_weight="balanced", random_state=0, n_jobs=-1)
    where.fit(np.vstack([e.table for e in examples]), np.concatenate([~np.isnan(t) for t in stands]))
    x, y = [], []
    for e, t in zip(examples, stands):
        right = t[e.pairs.place]
        known = ~np.isnan(right)
        x.append(e.pairs.features[known][:, TIME_COLUMNS])
        y.append(np.abs(e.pairs.times[known] - right[known]) <= EXACT)
    x, y = np.vstack(x), np.concatenate(y)
    weight = np.where(y, (len(y) - y.sum()) / max(1, y.sum()), 1.0)
    when = [
        HistGradientBoostingClassifier(max_iter=120, learning_rate=0.05, max_leaf_nodes=8, min_samples_leaf=15,
                                       l2_regularization=3, random_state=0).fit(x, y, sample_weight=weight),
        ExtraTreesClassifier(600, min_samples_leaf=2, max_features=0.4, random_state=0, n_jobs=-1).fit(x, y, sample_weight=weight)]
    rules = reasons.learn([reasons.spoken(e.places, e.table, e.pairs) for e in examples], [~np.isnan(t) for t in stands])
    return Chooser(where, when, ear, rules=rules, trained_on=trained_on or [])
