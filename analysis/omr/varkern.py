"""Random scores in **kern for training: from plain lines to dense chords, with rests, dots, beams, slurs and ties.
Each page draws its own mix, so the network sees easy and hard music."""

import random

STEPS = "cdefgab"
CLEFS = {"G2": (28, 47), "F4": (14, 33), "C3": (22, 40), "C4": (20, 38), "C1": (24, 43)}


def kp(step):
    octave, k = divmod(step, 7)
    letter = STEPS[k]
    return letter * (octave - 3) if octave >= 4 else letter.upper() * (4 - octave)


def chord(rng, low, high, dur, mix):
    n = rng.choices([1, 2, 3, 4], [1 - mix, 0.55 * mix, 0.3 * mix, 0.15 * mix])[0]
    steps = {rng.randint(low, high)}
    while len(steps) < n:
        gap = rng.choice([1, 2, 2, 3, 4, 5, 7]) if rng.random() < mix else rng.choice([2, 3, 4, 7])
        steps.add(max(low, min(high, max(steps) + gap)))
        if len(steps) >= n or rng.random() < 0.5:
            break
    acc = rng.random() * 0.4
    return " ".join(
        f"{dur}{kp(s)}{rng.choices(['', '#', '-', 'n'], [1 - acc, acc / 3, acc / 3, acc / 3])[0]}"
        for s in sorted(steps)
    )


SYLLABLES = [
    "la",
    "mi",
    "re",
    "do",
    "ah",
    "per",
    "me",
    "ri",
    "no",
    "ne",
    "sa",
    "te",
    "cor",
    "di",
    "a-",
    "-mor",
    "ciel",
    "si",
    "fe",
    "-de",
]
BARS = {
    "4/4": [[4] * 4, [8] * 8, [2, 2], [1], ["4.", 8, 4, 4], [16] * 4 + [4, 4, 4], [2, 4, 4], ["2.", 4]],
    "3/4": [
        [4] * 3,
        [8] * 6,
        [
            "2.",
        ],
        [2, 4],
        ["4.", 8, 4],
        [16] * 4 + [4, 4],
    ],
}


def score(seed, staves=None, bars=None):
    rng = random.Random(seed)
    staves = staves or rng.randint(2, 12)
    bars = bars or rng.randint(16, 40)
    mix = rng.choice([0.0, 0.1, 0.3, 0.6, 0.9])
    meter = rng.choice(list(BARS))
    clefs = [rng.choice(list(CLEFS)) for _ in range(staves)]
    key = rng.choice(["", "f#", "b-", "f#c#g#", "b-e-a-", "f#c#", "b-e-", "f#c#g#d#", "b-e-a-d-"])
    sung = {s for s in range(staves) if rng.random() < 0.3}
    loud = {s for s in range(staves) if rng.random() < 0.3}

    def spread(kern_token, text_token="*", dyn_token="*"):
        out = []
        for s in range(staves):
            out.append(kern_token(s) if callable(kern_token) else kern_token)
            if s in sung:
                out.append(text_token)
            if s in loud:
                out.append(dyn_token)
        return "\t".join(out)

    lines = [
        spread("**kern", "**text", "**dynam"),
        spread(lambda s: f"*clef{clefs[s]}"),
        spread(f"*k[{key}]"),
        spread(f"*M{meter}"),
    ]
    widen = rng.choice([0, 2, 5])  # how far beyond the staff: ledger lines
    from fractions import Fraction

    def length(d):
        base = Fraction(4, int(str(d).rstrip(".")))
        return base * Fraction(3, 2) if str(d).endswith(".") else base

    for b in range(1, bars + 1):
        lines.append(spread(f"={b}", f"={b}", f"={b}"))
        tokens = []  # by staff: {onset: token}
        for s, c in enumerate(clefs):
            low, high = CLEFS[c]
            low, high = low + 5 - widen, high - 5 + widen
            mine, at, own = rng.choice(BARS[meter]), Fraction(0), {}
            for k, dur in enumerate(mine):
                t = f"{dur}r" if rng.random() < 0.07 else chord(rng, low, high, dur, mix)
                if str(dur) in ("8", "16") and not t.endswith("r"):
                    first = k == 0 or mine[k - 1] != dur
                    last = k == len(mine) - 1 or mine[k + 1] != dur
                    mark = "L" if first and not last else "J" if last and not first else ""
                    t = " ".join(q + mark for q in t.split(" "))
                own[at] = t
                at += length(dur)
            tokens.append(own)
        for onset in sorted({o for own in tokens for o in own}):
            row = []
            for s, own in enumerate(tokens):
                tok = own.get(onset, ".")
                row.append(tok)
                if s in sung:
                    row.append(
                        rng.choice(SYLLABLES)
                        if tok not in (".",) and not tok.endswith("r") and rng.random() < 0.8
                        else "."
                    )
                if s in loud:
                    row.append(
                        rng.choice(["p", "f", "mf", "pp", "ff", "sf"]) if tok != "." and rng.random() < 0.15 else "."
                    )
            lines.append("\t".join(row))
    lines += [spread("==", "==", "=="), spread("*-", "*-", "*-")]
    return "\n".join(lines) + "\n"
