"""What each staff of a system plays.

A label is compared with the names and abbreviations of every known instrument, as vectors of letter groups (so
"Clarinetti", "Clar." and a badly read "Ciar." are close), forgiving the letters OCR confuses. But a musician does not
read labels alone: the clef, the order of the instruments in a score (woodwinds, brass, percussion, strings) and the
neighbours count too. The whole system is decided at once, with the best path through its staves.
"""

from __future__ import annotations

import json
import re
from collections import Counter
from dataclasses import dataclass
from functools import lru_cache
from math import sqrt

from caesura_analysis import REPO_ROOT
from caesura_analysis.score.toc import fold

VOICE = "voice"
UNKNOWN = "unknown"

NAMES_ES = {
    "piccolo": "flautín", "flute": "flauta", "oboe": "oboe", "english_horn": "corno inglés", "clarinet": "clarinete",
    "bass_clarinet": "clarinete bajo", "bassoon": "fagot", "contrabassoon": "contrafagot", "horn": "trompa",
    "trumpet": "trompeta", "trombone": "trombón", "tuba": "cimbasso / tuba", "timpani": "timbales",
    "bass_drum": "bombo", "cymbals": "platillos", "triangle": "triángulo", "snare_drum": "tambor",
    "tam_tam": "tam-tam", "bells": "campanas", "glockenspiel": "carillón", "thunder": "trueno", "celesta": "celesta",
    "harp": "arpa", "piano": "piano", "harpsichord": "clave", "organ": "órgano", "mandolin": "mandolina",
    "banda": "banda", "violin": "violín", "viola": "viola", "cello": "violonchelo",
    "cello_bass": "violonchelo y contrabajo", "double_bass": "contrabajo", VOICE: "voz", UNKNOWN: "?",
}

_KEY = re.compile(r"\bin\s*(sol|do|re|mi|fa|la|si|[a-h])(?![a-z]{2})\s*(b|♭|h|k|#|♯|is|es|s|bemolle|diesis)?\b\.?", re.IGNORECASE)
_PLAYERS = re.compile(r"\b(i{1,3}|iv|[1-4])\s*[.°º]?\s*(?:e\s*(i{1,3}|iv|[1-4])\s*[.°º]?)?(?=\s|$|\.)", re.IGNORECASE)
_SOLO = re.compile(r"\b(sol[oaie]|a\s*2|a\s*due|unis)\b\.?", re.IGNORECASE)


@dataclass
class Label:
    """A staff label taken apart: "I. Solo Clar. in Sib" -> name "Clar.", key "Sib", players "I", solo."""
    name: str
    key: str | None = None
    players: str | None = None
    solo: bool = False  # one player alone


_PITCH = r"(?:Do|Re|Mi|Fa|Sol|La|Si|[A-H])"


def parse(text: str) -> Label:
    text = re.sub(r"(?<=[a-z])in(?=" + _PITCH + r"\b)", " in ", text)  # "CorniinD"
    text = re.sub(r"\b[nm](?=[A-H]\b)", "in ", text)  # "in C" read as "nC"
    text = re.sub(r"^(\d)(?=[A-Za-z])", r"\1 ", text)  # "2Corni"
    key = None
    m = _KEY.search(text)
    if m:
        mark = (m.group(2) or "").lower()
        flat = mark in ("b", "♭", "h", "k", "bemolle", "es", "s")  # OCR reads the flat sign as b, h or k
        key = m.group(1).capitalize() + ("b" if flat else "#" if mark in ("#", "♯", "is", "diesis") else "")
        text = text[:m.start()] + " " + text[m.end():]
    solo = bool(re.search(r"\bsol[oa]\b", text, re.IGNORECASE))
    text = _SOLO.sub(" ", text)
    players = None
    m = _PLAYERS.search(text)
    if m:
        players = m.group(0).strip(" .").upper()
        text = text[:m.start()] + " " + text[m.end():]
    return Label(re.sub(r"\s+", " ", re.sub(r"[^\w\s.\-']", " ", text)).strip(" .-_"), key, players, solo)


# ------------------------------------------------------------------------------------------------ likeness

_CONFUSED = str.maketrans({"e": "c", "h": "b", "i": "l", "1": "l", "!": "l", "|": "l", "t": "l", "0": "o", "ü": "u"})


def _plain(text: str) -> str:
    return re.sub(r"[^a-z0-9!|]", "", fold(text))


def _vector(word: str) -> Counter:
    marked = f"^{word}$"
    return Counter(marked[i:i + n] for n in (1, 2, 3) for i in range(len(marked) - n + 1))


def _cosine(a: Counter, b: Counter) -> float:
    dot = sum(v * b[k] for k, v in a.items())
    return dot / (sqrt(sum(v * v for v in a.values())) * sqrt(sum(v * v for v in b.values())) or 1)


@lru_cache(maxsize=1)
def lexicon() -> list[dict]:
    data = json.loads((REPO_ROOT / "shared" / "data" / "instruments.json").read_text(encoding="utf-8"))["instruments"]
    for entry in data:
        forms = {_plain(x) for x in entry["names"] + entry["short"]}
        entry["forms"] = [(f, _vector(f), f.translate(_CONFUSED), _vector(f.translate(_CONFUSED))) for f in sorted(forms)]
        entry["long"] = [_plain(x) for x in entry["names"]]
    return data


def _abbreviates(short: str, long: str) -> bool:
    """Whether `short` is made of letters of `long`, in order, from its first one ("trbni", "tromboni")."""
    if len(short) < 3 or short[0] != long[0]:
        return False
    rest = iter(long)
    return all(c in rest for c in short)


@lru_cache(maxsize=4096)
def likeness(name: str) -> dict[str, float]:
    """How much a label looks like each instrument, 0 to 1."""
    word = _plain(name)
    out: dict[str, float] = {}
    if not word:
        return out
    vector, loose = _vector(word), word.translate(_CONFUSED)
    loose_vector = _vector(loose)
    for entry in lexicon():
        best = 0.0
        for form, v, form_loose, v_loose in entry["forms"]:
            best = max(best, 1.0 if form == word else 0.0, 0.9 if form_loose == loose else 0.0,
                       0.97 * _cosine(vector, v), 0.88 * _cosine(loose_vector, v_loose))
        if best < 0.8 and any(_abbreviates(word, long) for long in entry["long"]):
            best = 0.8
        out[entry["id"]] = best
    return out


# ------------------------------------------------------------------------------------------------ the whole system

@dataclass
class Evidence:
    """What is known of a staff before deciding."""
    label: str | None = None  # the name part of its label
    clef: str | None = None
    sung: bool = False  # it has sung text
    braced: bool = False  # a brace joins it to the staff above


def decide(staves: list[Evidence]) -> list[tuple[str, float]]:
    """The instrument (or "voice") of each staff of a system, with a confidence from 0 to 1."""
    if not staves:
        return []
    states = [e["id"] for e in lexicon()] + [VOICE, UNKNOWN]
    rank = {s: i for i, s in enumerate(states)}
    clefs = {e["id"]: e["clefs"] for e in lexicon()}
    family = {e["id"]: e["family"] for e in lexicon()}
    free = {VOICE, UNKNOWN, "banda"}  # they can be anywhere in the system

    def own(ev: Evidence, state: str) -> float:
        score = 0.0
        looks = likeness(ev.label) if ev.label else {}
        top = max(looks.values(), default=0.0)
        if state == VOICE:
            capitals = bool(ev.label) and re.sub(r"[^\w]", "", ev.label).isupper()
            letters = len(re.sub(r"[^\w]", "", ev.label or ""))
            score += (1.0 if top >= 0.85 else 3.0) if ev.sung else 0.0
            if ev.label:  # names of characters: in capitals, or like no instrument
                score += 2.2 if capitals and top < 0.85 and letters != 2 else (0.8 if top < 0.45 else -1.0)
            else:
                score -= 0.4
            if ev.clef in ("C1", "C4") and not (ev.label and top >= 0.8):
                score += 0.8  # old scores write sopranos and tenors in their own clefs
            return score - (0.6 if ev.braced else 0.0)
        if state == UNKNOWN:
            return 0.9 if ev.label else 0.35
        if ev.label:
            score += 4.0 * looks.get(state, 0.0) ** 2 - 1.0
        elif family[state] != "string":
            score -= 0.25  # only the strings can be told by clef and place alone
        clef = (ev.clef or "")[:1]  # alto, tenor and soprano are all C clefs
        if clef:
            score += 0.45 if clef == clefs[state][0] else (0.1 if clef in clefs[state] else -1.2)
        return score - ((0.5 if top >= 0.85 else 2.0) if ev.sung else 0.0)

    def step(a: str, b: str, braced: bool, last: str) -> float:
        if b in free or a in free and last in free:
            return 0.0
        before = last if a in free else a
        if (before, b) == ("cello", "double_bass"):
            return 0.4  # the pair that closes every score
        if b == before:
            return 0.25 if braced else (0.1 if a == b else -0.5)
        if rank[b] > rank[before]:
            return 0.15 - 0.02 * (rank[b] - rank[before]) - (0.15 if braced else 0.0)
        if {b, before} == {"flute", "piccolo"}:
            return 0.1  # the piccolo is written above the flute or below it
        return -1.3  # against the order of a score

    # a path remembers its last placed instrument, so that the voices in between do not hide the order
    paths: dict[tuple[str, str], tuple[float, list[str]]] = {}
    for s in states:
        paths[(s, s)] = (own(staves[0], s) - (0.0 if s in free else 0.004 * rank[s]), [s])
    for ev in staves[1:]:
        scores = {s: own(ev, s) for s in states}
        best = sorted(paths.items(), key=lambda kv: -kv[1][0])[:60]
        nxt: dict[tuple[str, str], tuple[float, list[str]]] = {}
        for (a, last), (value, path) in best:
            for s in states:
                total = value + scores[s] + step(a, s, ev.braced, last)
                key = (s, last if s in free else s)
                if key not in nxt or total > nxt[key][0]:
                    nxt[key] = (total, path + [s])
        paths = nxt
    chosen = max(paths.values(), key=lambda v: v[0])[1]
    out = []
    for ev, s in zip(staves, chosen):
        if s == VOICE:
            conf = 0.9 if ev.sung else 0.7
        elif s == UNKNOWN:
            conf = 0.0
        else:
            conf = likeness(ev.label).get(s, 0.0) if ev.label else 0.4
        out.append((s, round(conf, 2)))
    return out
