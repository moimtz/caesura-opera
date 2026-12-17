"""The form of a piece as a tree: opera > act > number > section; movement > exposition, development, recapitulation; theme and
variations; or parts named with letters (A B A). It goes from what is printed, which is certain, to what the music does, and each
node says why it is there.

    python -m caesura_analysis form score.mxl"""

from __future__ import annotations

import re
from collections import Counter
from collections.abc import Callable
from dataclasses import asdict, dataclass, field

import numpy as np

from caesura_analysis.form import evidence, sonata
from caesura_analysis.form.reader import Measure, Piece
from caesura_analysis.form.similarity import Likeness
from caesura_analysis.score import music, wording
from caesura_analysis.score.toc import _ACT_WORDS, ACT_WORD, fold, kind_of, roman
from caesura_analysis.tasks.score_cuts.assemble import clean_incipit

APART = 5  # bars: no section is shorter
SAME = 0.72  # likeness from which two parts have the same letter
SURE_SONATA = 0.5
VARIATIONS = 3  # at least
LONG = 60  # bars: what comes before another tempo and time is a movement, not an introduction
_DANCE = re.compile(r"^\W*(tempo di )?(menuet|minuet|scherzo)")
OPERA_BARS = 600  # somebody sings for longer than a song


@dataclass
class Node:
    kind: str  # "opera", "act", "number", "section", "movement", "exposition"...
    name: str
    first: int  # bar, from 1
    last: int
    why: list[str] = field(default_factory=list)
    sure: float = 1.0
    children: list["Node"] = field(default_factory=list)

    def to_json(self) -> dict:
        return asdict(self)


def analyse(piece: Piece) -> Node:
    count = len(piece.bars)
    if not count:
        raise ValueError("the score has no bars")
    if piece.voices and (count >= OPERA_BARS or any(kind == "act" for b in piece.bars for kind, _ in b.texts)):
        return opera(piece)
    whole = Node("work", piece.title, 1, count)
    for a, b in movements(piece):
        whole.children.append(movement(piece, a, b, len(whole.children) + 1))
    return whole.children[0] if len(whole.children) == 1 else whole


# ------------------------------------------------------------------------------------------------ opera

def divisions(piece: Piece, table: np.ndarray) -> list[int]:
    """Where the sections begin (bars from 0): what is certain, and then the bars with more reasons, not too near one another."""
    worth, enough = evidence.worth(table), evidence.weights()[1]
    at = {name: k for k, name in enumerate(evidence.NAMES)}
    certain = np.flatnonzero((table[:, at["act"]] > 0) | (table[:, at["number"]] > 0))
    chosen = sorted({0, *map(int, certain)})
    for k in np.argsort(-worth):
        if worth[k] < enough:
            break
        if all(abs(int(k) - c) >= APART for c in chosen):
            chosen.append(int(k))
    return sorted(chosen)


def opera(piece: Piece) -> Node:
    table = evidence.of(piece)
    starts = divisions(piece, table)
    secco = evidence.dry(piece)
    language = piece.language or "it"
    names = wording.names_of([v for v in piece.voices if not v.lower().startswith(("voice", "unknown"))])
    numbers = [(k, text) for k, b in enumerate(piece.bars) for kind, text in b.texts if kind == "heading" and music._number_of(text)]
    values = {k: (v, text) for (k, text), v in zip(numbers, music.number_sequence([t for _, t in numbers])) if v is not None}
    root = Node("opera", piece.title, 1, len(piece.bars))
    act = 0
    for k, (a, after) in enumerate(zip(starts, [*starts[1:], len(piece.bars)])):
        printed = next((text for kind, text in piece.bars[a].texts if kind == "act"), None)
        if printed or not root.children:
            word = ACT_WORD.search(fold(printed or ""))
            act = max(act + 1, _ACT_WORDS.get(word.group(1), act + 1)) if word else act + 1
            root.children.append(Node("act", printed or f"Act {act}", a + 1, after, ["printed"] if printed else []))
        here = root.children[-1]
        here.last = after
        number = values.get(a)
        if number or not here.children:
            label = roman(number[0]) if number else ""
            here.children.append(Node("number", f"{label}. {number[1][music._number_of(number[1]).end():].strip()}".strip(". ") if number else "", a + 1, after,
                                      ["printed"] if number else []))
        here.children[-1].last = after
        here.children[-1].children.append(_section(piece, a, after, secco, language, names, evidence.why(table, a)))
    for x in root.children:  # a level with nothing printed says nothing
        x.children = [c for n in x.children for c in ([n] if n.name else n.children)]
    if len(root.children) == 1 and not root.children[0].why:
        root.children = root.children[0].children
    return root


def _section(piece: Piece, a: int, after: int, secco: np.ndarray, language: str, names: frozenset[str], why: list) -> Node:
    bars = piece.bars[a:after]
    title = next((text for kind, text in bars[0].texts if kind == "heading"), "")
    tempo = next((text for kind, text in bars[0].texts if kind == "tempo"), "")
    words = ""
    for b in bars:
        for who, text in b.sung:
            text = wording.mend(wording.without_labels(text, names, language), language, names)
            if len(text.split()) >= 2 and wording.sung(text, names, language) >= 0.3:
                words = clean_incipit(text)
                break
        if words:
            break
    singers = Counter(who for b in bars for who, _ in b.sung if not who.startswith("Voice"))
    kind = kind_of(title) or ("recitativo" if secco[a:min(after, a + 8)].mean() > 0.5 else "movement")
    said = [f"{name} +{points}" for name, points in why]
    points = sum(p for _, p in why)
    return Node(kind, words or title or tempo, a + 1, after, said, round(min(1.0, points / (2 * evidence.weights()[1])), 2) if a else 1.0,
                [Node("singer", w, a + 1, after) for w, _ in singers.most_common(3)])


# ------------------------------------------------------------------------------------------------ instrumental pieces and songs

def movements(piece: Piece) -> list[tuple[int, int]]:
    """Where each movement begins and ends: where the bars are counted from one again, or after a final barline that is not a
    repeat, when the time, the key or the tempo change."""
    cuts = [0]
    for k in range(1, len(piece.bars)):
        before, b = piece.bars[k - 1], piece.bars[k]
        new = b.new_time + b.new_key + any(kind == "tempo" for kind, _ in b.texts)
        again = b.number in ("0", "1") and before.number not in ("0", "X0")
        # some files neither count again nor draw the barline, but print what the new movement is; an introduction is shorter
        named = b.new_time and k - cuts[-1] >= LONG and any(kind == "tempo" or _DANCE.match(fold(t)) for kind, t in b.texts)
        if (again or before.ends and new or named) and k - cuts[-1] >= 8 and len(piece.bars) - k >= 8:
            cuts.append(k)
    return list(zip(cuts, [*cuts[1:], len(piece.bars)]))


def movement(piece: Piece, a: int, b: int, number: int) -> Node:
    """The form of a movement: the first of the known ones that fits it, or its parts by letters."""
    bars = piece.bars[a:b]
    tempo = next((text for x in bars[:2] for kind, text in x.texts if kind == "tempo"), "")
    node = Node("movement", f"{number}. {tempo}".strip(". ") or "Movement", a + 1, b)
    for form in (variations, minuet, sonata_form):
        found = form(piece, a, b)
        if found:
            node.kind, node.why, node.sure, node.children = found
            return node
    node.kind, node.why, node.sure, node.children = letters(piece, a, b)
    return node


Form = tuple[str, list[str], float, list[Node]]


def variations(piece: Piece, a: int, b: int) -> Form | None:
    """Theme and variations: they are announced, or there are many parts as long as the theme, with its harmony."""
    bars = piece.bars[a:b]
    named = [k for k, x in enumerate(bars) if any(re.match(r"^var(\.|iat\w*|iaz\w*)?\s*[ivx\d]*\b", fold(t)) for _, t in x.texts)]
    if len(named) >= VARIATIONS - 1:
        starts, why = sorted({0, *named}), ["the variations are announced"]
    else:
        starts = [0, *[k for k in range(1, len(bars)) if bars[k - 1].double or bars[k - 1].ends or bars[k - 1].repeat_to]]
        starts = _whole_themes(bars, starts)
        if len(starts) < VARIATIONS + 1:
            return None
        why = ["parts as long as the first one, with its harmony"]
    ends = [*starts[1:], len(bars)]
    names = ["Theme", *[f"Variation {roman(k)}" for k in range(1, len(starts))]]
    return "variations", why, 0.9 if named else 0.7, [Node("variation" if k else "theme", n, a + s + 1, a + e) for k, (n, s, e) in enumerate(zip(names, starts, ends))]


def _whole_themes(bars: list[Measure], marks: list[int]) -> list[int]:
    """Among the double barlines, those that leave parts of one length, like the first in their harmony."""
    like = Likeness(bars)
    best: list[int] = []
    for length in {m for m in marks if 8 <= m <= len(bars) // 3}:
        found = [0]
        theme = np.arange(length)
        while found[-1] + 2 * length <= len(bars) + 2:
            near = [m for m in marks if abs(m - found[-1] - length) <= 1]
            if not near:
                break
            k = near[0]
            own = np.arange(k, min(len(bars), k + length))
            harmony = np.diag(like.chroma[theme[:len(own)]] @ like.chroma[own].T).mean()
            if harmony < 0.7:
                break
            found.append(k)
        if len(found) * length > 0.7 * len(bars) and len(found) > len(best):
            best = found
    return best


def minuet(piece: Piece, a: int, b: int) -> Form | None:
    """Minuet (or scherzo, march) and trio, which is announced, and the minuet again."""
    bars = piece.bars[a:b]
    trio = next((k for k, x in enumerate(bars) if k and any(re.match(r"^\W*trio\b", fold(t)) for _, t in x.texts)), None)
    if trio is None:
        if not any(_DANCE.match(fold(t)) for x in bars[:2] for _, t in x.texts):
            return None
        return "minuet", ["it says so"], 0.9, letters(piece, a, b)[3]
    return "minuet", ["a trio is announced"], 0.9, [Node("part", "A", a + 1, a + trio), Node("part", "B (Trio)", a + trio + 1, b)]


def sonata_form(piece: Piece, a: int, b: int) -> Form | None:
    found = sonata.find(piece, a, b)
    if found is None or found.sure < SURE_SONATA:
        return None
    parts = []
    start = found.introduction
    if start > a:
        parts.append(Node("introduction", "Introduction", a + 1, start, ["a new tempo or time comes soon after"]))
    start = max(a, start)
    first = Node("exposition", "Exposition", start + 1, found.development, [], found.sure)
    if found.second and start < found.second < found.development:
        first.children = [Node("theme", "First theme and bridge", start + 1, found.second),
                          Node("theme", "Second theme", found.second + 1, found.development, [found.why["second"]], 0.6)]
    last = Node("recapitulation", "Recapitulation", found.recapitulation + 1, b, [found.why["recapitulation"]], found.sure)
    if found.second_again and found.recapitulation < found.second_again < b:
        last.children = [Node("theme", "First theme and bridge", found.recapitulation + 1, found.second_again),
                         Node("theme", "Second theme", found.second_again + 1, b, ["now in the main key"], 0.6)]
    middle = Node("development", "Development", found.development + 1, found.recapitulation, [found.why["development"]], found.sure)
    return "sonata form", ["the opening comes back" + (", and a second theme comes back in the main key" if found.second else "")], found.sure, [*parts, first, middle, last]


def letters(piece: Piece, a: int, b: int) -> Form:
    """The parts by what divides them, with the same letter for those that are alike: A B A is ternary, A B A C A a rondo."""
    part = Piece(piece.title, piece.composer, piece.language, piece.bars[a:b], piece.parts)
    like = Likeness(part.bars)
    table = evidence.of(part, like)
    worth = evidence.worth(table)
    count = b - a
    least = max(4, min(16, count // 12))
    enough = min(evidence.weights()[1], max(2.0, float(np.percentile(worth, 90))))
    starts = [0]
    for k in np.argsort(-worth):
        if worth[k] < enough or len(starts) >= 12:
            break
        if k >= least and count - k >= least and all(abs(int(k) - s) >= least for s in starts):
            starts.append(int(k))
    starts.sort()
    ends = [*starts[1:], count]
    names: list[str] = []
    for k, (s, e) in enumerate(zip(starts, ends)):
        same = next((names[i] for i in range(k) if _alike(like, (starts[i], ends[i]), (s, e)) >= SAME), None)
        names.append(same or chr(ord("A") + len(set(names))))
    shape = "".join(names)
    kind = "ternary" if re.fullmatch(r"(A+)([B-Z]+)A+", shape) else "rondo" if re.fullmatch(r"A+([B-Z]+A+){2,}[B-Z]*", shape) else "movement"
    nodes = [Node("part", n, a + s + 1, a + e, [f"{r} +{p}" for r, p in evidence.why(table, s)] if s else []) for n, s, e in zip(names, starts, ends)]
    return kind, [f"its parts are {' '.join(names)}"], 0.5, nodes


def _alike(like: Likeness, one: tuple[int, int], other: tuple[int, int]) -> float:
    """How much two parts begin alike, in the same key."""
    size = min(one[1] - one[0], other[1] - other[0], 8)
    block = like.block(np.arange(one[0], one[0] + size), np.arange(other[0], other[0] + size))
    return float(np.diag(block).mean())


def lines(node: Node, level: int = 0, say: Callable[[str], str] = str) -> list[str]:
    """The tree in plain text."""
    if node.kind == "singer":
        return []
    why = f"   [{'; '.join(node.why)}]" if node.why else ""
    out = [f"{'  ' * level}{say(node.kind)}{': ' if node.name else ''}{node.name}  ({node.first}-{node.last}){why}"]
    for c in node.children:
        out += lines(c, level + 1, say)
    return out
