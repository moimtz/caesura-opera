"""Random scores in **kern made hard in rhythm: many metres, dotted and double-dotted values, triplets, rests of every
length, whole-bar rests, ties (also across the barline), grace notes and two voices in one staff. Pitches stay near the
staff: these scores test durations, not ledger lines.

Usage: rhythmkern.py <out folder> <first seed> <count>
"""

from __future__ import annotations

import random
import sys
from fractions import Fraction
from pathlib import Path

STEPS = "cdefgab"
CLEFS = {"G2": (31, 41), "F4": (19, 29), "C3": (25, 35)}  # steps from C0 asked: about the staff itself
METRES = ["2/4", "3/4", "4/4", "2/2", "3/8", "6/8", "9/8", "12/8"]
# what may fill one beat: a quarter in simple metres, a dotted quarter in compound ones
SIMPLE = [["4"], ["8", "8"], ["16", "16", "16", "16"], ["8.", "16"], ["16", "8."], ["8", "16", "16"], ["16", "16", "8"],
          ["12", "12", "12"], ["16", "8", "16"], ["8..", "32"], ["32", "32", "32", "32", "8"], ["24", "24", "24", "8"]]
COMPOUND = [["4."], ["4", "8"], ["8", "8", "8"], ["8.", "16", "8"], ["16", "16", "16", "16", "16", "16"], ["8", "4"],
            ["16", "16", "8", "8"], ["8", "16", "16", "8"]]
# what may fill several beats at once (in beats)
LONG_SIMPLE = {2: [["2"], ["4.", "8"], ["4..", "16"], ["6", "6", "6"], ["8", "4", "8"]], 3: [["2."], ["2", "4"]],
               4: [["1"], ["2.", "4"], ["2..", "8"]], 8: [["0"]]}  # a breve: only in 4/2
LONG_COMPOUND = {2: [["2."], ["2", "4"]], 4: [["1."]]}
WHOLE_REST = {"2/4": "2r", "3/4": "2.r", "4/4": "1r", "2/2": "1r", "3/8": "4.r", "6/8": "2.r", "12/8": "1.r"}


def length(token: str) -> Fraction:
    """Quarter notes of a kern value: "8." -> 3/4, "12" -> 1/3."""
    digits = token.rstrip("r").rstrip(".")
    dots = len(token.rstrip("r")) - len(digits)
    base = Fraction(4, int(digits)) if digits != "0" else Fraction(8)
    return base * (2 - Fraction(1, 2**dots))


def kp(step: int) -> str:
    octave, k = divmod(step, 7)
    letter = STEPS[k]
    return letter * (octave - 3) if octave >= 4 else letter.upper() * (4 - octave)


def _beats(metre: str) -> tuple[int, Fraction, bool]:
    up, down = map(int, metre.split("/"))
    if metre == "4/2":
        return 8, Fraction(1), False
    if down == 8 and up % 3 == 0:
        return up // 3, Fraction(3, 2), True
    if metre == "2/2":
        return 4, Fraction(1), False  # written mostly in quarters, felt in two
    return up * 4 // down if down == 4 else up, Fraction(4, down), False


def bar(rng: random.Random, metre: str, busy: float) -> list[str]:
    """The values of one voice in one bar."""
    count, _beat, compound = _beats(metre)
    if rng.random() < 0.05 and metre in WHOLE_REST:
        return [WHOLE_REST[metre]]
    longs = LONG_COMPOUND if compound else LONG_SIMPLE
    out: list[str] = []
    left = count
    while left:
        # a value of several beats begins on a strong beat
        fits = [n for n in longs if n <= left and (count - left) % min(n, 2) == 0]
        n = rng.choice(fits) if fits and rng.random() > busy else 1
        out += rng.choice(longs[n]) if n > 1 else rng.choice(COMPOUND if compound else SIMPLE)
        left -= n
    return out


def chord(rng: random.Random, low: int, high: int, mix: float) -> list[int]:
    n = rng.choices([1, 2, 3], [1 - mix, 0.7 * mix, 0.3 * mix])[0]
    steps = {rng.randint(low, high)}
    while len(steps) < n and max(steps) < high + 2:
        steps.add(min(high + 2, max(steps) + rng.choice([2, 3, 4, 5])))
    return sorted(steps)


def _beamed(values: list[str], metre: str) -> list[str]:
    """kern beam marks (L opens, J closes) for the runs of beamable values inside each beat."""
    _count, beat, _compound = _beats(metre)
    marks = [""] * len(values)
    at, run, run_beat, run_triplet = Fraction(0), [], None, False

    def close():
        if len(run) > 1:
            marks[run[0]], marks[run[-1]] = "L", "J"
        run.clear()

    for k, v in enumerate(values):
        beamable = not v.endswith("r") and length(v) < 1 and v.rstrip(".") not in ("6",)  # quarter triplets: no beam
        here_beat = at // beat
        triplet = v.rstrip("r.").startswith(("12", "24", "6")) and v.rstrip("r.") != "64"
        # a beam keeps triplets and plain values apart: the importer would take them all for one tuplet
        if run and (not beamable or here_beat != run_beat or triplet != run_triplet):
            close()
        if beamable:
            run.append(k)
            run_beat, run_triplet = here_beat, triplet
        at += length(v)
    close()
    return marks


def score(seed: int, training: bool = False) -> str:
    """A random score. `training` adds what the benchmark leaves out (4/2 with breves, staccato dots), without changing
    the scores the benchmark is made of."""
    rng = random.Random(seed)
    staves = rng.randint(2, 7)
    bars = rng.randint(12, 24)
    metre = rng.choice(METRES)
    if training and rng.random() < 0.12:
        metre = "4/2"
    clefs = [rng.choice(list(CLEFS)) for _ in range(staves)]
    two = {s for s in range(staves) if rng.random() < 0.3}  # staves with two voices
    key = rng.choice(["", "f#", "b-", "f#c#", "b-e-", "f#c#g#", "b-e-a-"])
    mix = rng.choice([0.0, 0.2, 0.5])
    busy = rng.choice([0.4, 0.6, 0.8])
    spines = [(s, v) for s in range(staves) for v in ((1, 2) if s in two else (1,))]

    def row(tokens: dict) -> str:
        return "\t".join(tokens.get(sp, ".") for sp in spines)

    head = ["\t".join("**kern" for s in range(staves)), "\t".join(f"*clef{clefs[s]}" for s in range(staves)),
            "\t".join(f"*k[{key}]" for _ in range(staves)), "\t".join(f"*M{metre}" for _ in range(staves))]
    if metre == "2/2":
        head.append("\t".join("*met(c|)" for _ in range(staves)))
    split = "\t".join("*^" if s in two else "*" for s in range(staves))
    lines = head + ([split] if two else [])
    tied: dict[tuple[int, int], int] = {}  # a tie left open at the end of the bar before, by spine: its step
    for b in range(1, bars + 1):
        lines.append(row({sp: f"={b}" for sp in spines}))
        timed: dict[tuple[Fraction, int], dict] = {}  # (onset, 0 for grace / 1 for the note) -> tokens by spine
        for sp in spines:
            s, voice = sp
            low, high = CLEFS[clefs[s]]
            if sp[0] in two:  # the upper voice above, the lower below
                low, high = ((low + 4, high + 2) if voice == 1 else (low - 2, high - 4))
            values = bar(rng, metre, busy)
            # first what each value is (rest, or which notes, tied or not), then the beams over the notes
            what: list[tuple[str, list[int], str, str]] = []  # (value, steps, tie mark before, tie mark after)
            for v in values:
                if sp in tied and v.endswith("r"):  # a tie must end on a note
                    v = v.rstrip("r")
                if v.endswith("r") or (rng.random() < 0.1 and sp not in tied):
                    what.append((v.rstrip("r") + "r", [], "", ""))
                    continue
                if sp in tied:  # the tie ends here, on the same note
                    what.append((v, [tied.pop(sp)], "", "]"))
                    continue
                steps = chord(rng, low, high, mix if voice == 1 and s not in two else 0)
                # a tie from a value no shorter than a sixteenth, and not on the note right after one ended
                short = length(v) < Fraction(1, 4) or v.startswith(("12", "24", "6"))
                after_tie = bool(what) and what[-1][3] == "]"
                opens = len(steps) == 1 and not short and not after_tie and rng.random() < 0.08
                if opens:
                    tied[sp] = steps[0]
                what.append((v, steps, "[" if opens else "", ""))
            marks = _beamed([v for v, *_ in what], metre)
            at = Fraction(0)
            for (v, steps, before, after), mark in zip(what, marks):
                if not steps:
                    token = v
                else:
                    dot = "'" if training and rng.random() < 0.08 and not v.endswith(".") else ""
                    token = " ".join(before + v + kp(st) + dot + after + mark for st in steps)
                    if not after and rng.random() < 0.04:  # a grace note before it
                        timed.setdefault((at, 0), {})[sp] = "8q" + kp(min(high, steps[-1] + 1))
                timed.setdefault((at, 1), {})[sp] = token
                at += length(v)
        for key_ in sorted(timed):
            lines.append(row(timed[key_]))
    lines.append(row({sp: "==" for sp in spines}))
    # two voices join again one staff at a time: "*v" side by side would join all of them into one
    joined: set[int] = set()
    for s in sorted(two):
        merged = []
        for q in range(staves):
            merged += (["*v", "*v"] if q == s else ["*", "*"]) if q in two and q not in joined else ["*"]
        lines.append("\t".join(merged))
        joined.add(s)
    lines.append("\t".join("*-" for _ in range(staves)))
    return "\n".join(lines) + "\n"


if __name__ == "__main__":
    out = Path(sys.argv[1])
    out.mkdir(exist_ok=True)
    first, count = int(sys.argv[2]), int(sys.argv[3])
    for seed in range(first, first + count):
        (out / f"rhythm{seed:03d}.krn").write_text(score(seed), encoding="utf-8")
