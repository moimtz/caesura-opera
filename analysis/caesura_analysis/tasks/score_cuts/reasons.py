"""Why a place is a cut: rules that a musician would give, each one with the weight that operas cut by hand give it.

The trees of the chooser see more, but cannot say why. These rules can: a double barline with another time signature, a dry
recitative that begins, applause that ends. Each one says how often a place like that was a cut, and how much it adds or
takes when several are true at once. They do not choose: joined with the trees, in any share, the cuts were no better."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field

import numpy as np

from caesura_analysis.tasks.audio_cuts.candidates import FEATURE_NAMES
from caesura_analysis.tasks.score_cuts.places import NAMES, PLACE_NAMES, Pairs, Place

_AT = {name: k for k, name in enumerate(PLACE_NAMES)}
_SOUND = len(NAMES) - len(FEATURE_NAMES)
NEAR = 6.0  # seconds: the sound that belongs to a place
Row = dict[str, float]  # what is known of a place: PLACE_NAMES, and the best of the sound near it

RULES: dict[str, Callable[[Place, Row], bool]] = {
    "act": lambda p, r: "act" in p.kinds,
    "number": lambda p, r: "number" in p.kinds,
    "contents": lambda p, r: "contents" in p.kinds,
    "double_meter": lambda p, r: p.new_meter,
    "double": lambda p, r: "double" in p.kinds and not p.new_meter,
    "heading": lambda p, r: "heading" in p.kinds,
    "scene": lambda p, r: "scene" in p.kinds,
    "to_secco": lambda p, r: r["to_secco"] > 0,
    "from_secco": lambda p, r: r["from_secco"] > 0,
    "tempo": lambda p, r: "tempo" in p.kinds,
    "key": lambda p, r: "key" in p.kinds,
    "dry_changes": lambda p, r: abs(r["dry_after"] - r["dry_before"]) >= 0.35,
    "applause": lambda p, r: r["is_applause_end"] > 0,
    "pause": lambda p, r: r["pause_length"] >= 0.8 and not r["is_applause_end"],
    "phrase_goes_on": lambda p, r: r["voice_before"] <= 2.5 and r["voice_after"] <= 2.5,
    "just_begun": lambda p, r: r["since_last"] < 15,
}


def facts(found: list[Place], table: np.ndarray, near: Pairs) -> list[Row]:
    out = []
    sound = near.features[:, _SOUND:]
    for k, p in enumerate(found):
        row = {name: float(table[k][i]) for name, i in _AT.items()}
        own = np.flatnonzero((near.place == k) & (np.minimum(np.abs(near.times - p.time), np.abs(near.times - p.close)) <= NEAR))
        for name in ("pause_length", "is_applause_end"):
            row[name] = float(sound[own, FEATURE_NAMES.index(name)].max()) if len(own) else 0.0
        out.append(row)
    return out


def spoken(found: list[Place], table: np.ndarray, near: Pairs) -> np.ndarray:
    """Which rules are true of each place: (places, rules)."""
    rows = facts(found, table, near)
    return np.array([[float(rule(p, r)) for rule in RULES.values()] for p, r in zip(found, rows)], np.float32).reshape(len(found), len(RULES))


@dataclass
class Reasons:
    share: dict[str, float]  # how often a place where the rule is true was a cut
    points: dict[str, float]  # what the rule adds to a cut, or takes from it
    seen: dict[str, int] = field(default_factory=dict)  # places it was measured on

    def why(self, true: np.ndarray) -> list[tuple[str, float]]:
        """The rules that speak for a cut at a place, the ones that count most first, with how often each one is right."""
        own = [r for r, x in zip(RULES, true) if x and self.points[r] > 0]
        return [(r, round(self.share[r], 2)) for r in sorted(own, key=lambda r: -self.points[r])]


def learn(true: list[np.ndarray], cuts: list[np.ndarray]) -> Reasons:
    """From the rules that are true of the places of each opera, and which of those places are cuts."""
    from sklearn.linear_model import LogisticRegression

    x, y = np.vstack(true), np.concatenate(cuts)
    # an opera with more places does not count more than the others
    weight = np.concatenate([np.full(len(c), len(y) / len(cuts) / max(1, len(c))) for c in cuts])
    model = LogisticRegression(alpha=1.0, max_iter=1000).fit(x, y, sample_weight=weight)
    names, usual = list(RULES), float(np.average(y, weights=weight))
    seen = {r: int(x[:, k].sum()) for k, r in enumerate(names)}
    # a rule seen a few times is taken to be like any place
    share = {r: float((weight[x[:, k] > 0] @ y[x[:, k] > 0] + 3 * usual) / (weight[x[:, k] > 0].sum() + 3)) for k, r in enumerate(names)}
    return Reasons(share, dict(zip(names, map(float, model.coef_[0]))), seen)
