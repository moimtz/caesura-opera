"""A piece as a list of bars, from MusicXML: what sounds in each one, what is written over it, who plays and who sings."""

from __future__ import annotations

import re
import zipfile
from dataclasses import dataclass, field
from pathlib import Path
from xml.etree import ElementTree as ET

import numpy as np

from caesura_analysis.score import terms
from caesura_analysis.score.toc import ACT_LINE, fold, kind_of

GRID = 12  # parts of a bar for its rhythm: good for bars of two, three and four
STEP = {"C": 0, "D": 2, "E": 4, "F": 5, "G": 7, "A": 9, "B": 11}


@dataclass
class Measure:
    number: str
    start: float  # quarter notes from the beginning
    length: float
    chroma: np.ndarray = field(default_factory=lambda: np.zeros(12))  # how long each note of the scale sounds
    bass: np.ndarray = field(default_factory=lambda: np.zeros(12))  # the same, of the lowest notes
    top: list[tuple[float, int]] = field(default_factory=list)  # (place in the bar, pitch) of the highest line
    onsets: np.ndarray = field(default_factory=lambda: np.zeros(GRID))
    notes: int = 0
    last_onset: float = 0.0  # of the bar, as a share of it
    playing: set[str] = field(default_factory=set)
    key: int = 0
    time: str = "4/4"
    new_key: bool = False
    new_time: bool = False
    double: bool = False  # a double barline ends it
    ends: bool = False  # the barline that ends a piece
    repeat_from: bool = False
    repeat_to: bool = False
    fermata: bool = False
    texts: list[tuple[str, str]] = field(default_factory=list)  # (kind, text)
    sung: list[tuple[str, str]] = field(default_factory=list)  # (part, words)
    page: int | None = None


@dataclass
class Piece:
    title: str
    composer: str
    language: str
    bars: list[Measure]
    parts: list[str]

    @property
    def voices(self) -> set[str]:
        return {who for b in self.bars for who, _ in b.sung}

    def chroma(self) -> np.ndarray:
        return np.array([b.chroma for b in self.bars])


def _root(path: Path) -> ET.Element:
    if path.suffix.lower() != ".mxl":
        return ET.parse(path).getroot()
    with zipfile.ZipFile(path) as z:
        container = ET.fromstring(z.read("META-INF/container.xml"))
        inner = next(e.get("full-path") for e in container.iter() if e.tag.endswith("rootfile"))
        return ET.fromstring(z.read(inner))


def _kind(element_id: str, text: str) -> str:
    """What some words over the music are: this app writes it in their id; of other programs, it is found out."""
    if re.match(r"^(act|heading|tempo|change|character|dynamics|technique|players|place|stage|form|expression)-", element_id):
        return element_id.split("-")[0]
    plain = fold(text)
    if ACT_LINE.match(plain):
        return "act"
    if re.match(r"^(var(\.|iation|iatio|iazione)?\b|thema|tema|theme|trio|coda|minore|maggiore|menuetto|minuetto|fine)", plain):
        return "heading"
    return terms.kind(text) or ("heading" if kind_of(text) else "words")


def read(path: str | Path) -> Piece:
    root = _root(Path(path))
    if root.tag != "score-partwise":
        raise ValueError("only MusicXML scores written part by part (score-partwise) can be read")
    title = root.findtext("work/work-title") or root.findtext("movement-title") or Path(path).stem
    composer = next((c.text or "" for c in root.iter("creator") if c.get("type") == "composer"), "")
    language = next((m.text or "" for m in root.iter("miscellaneous-field") if m.get("name") == "sung-language"), "")
    names = {p.get("id"): p.findtext("part-name") or p.get("id") for p in root.iter("score-part")}
    bars: list[Measure] = []
    lowest: list[dict[float, int]] = []
    highest: list[dict[float, int]] = []
    for number, part in enumerate(root.iter("part")):
        _read_part(part, names.get(part.get("id"), "?"), not number, bars, lowest, highest)
    start = 0.0
    for b, low, high in zip(bars, lowest, highest):
        b.start, start = start, start + b.length
        for pitch in low.values():
            b.bass[pitch % 12] += 1
        for at in high:
            b.onsets[min(GRID - 1, int(GRID * at / max(b.length, 0.25)))] = 1
        b.last_onset = max(high, default=0.0) / max(b.length, 0.25)
        b.top = sorted((round(at / max(b.length, 0.25), 3), p) for at, p in high.items())
    return Piece(title, composer, language, bars, list(names.values()))


def _read_part(part: ET.Element, name: str, first: bool, bars: list[Measure], lowest: list, highest: list) -> None:
    divisions, key, time, move, page = 1.0, 0, (4, 4), 0, None
    for k, m in enumerate(part.iter("measure")):
        if first or k >= len(bars):
            bars.append(Measure(m.get("number") or str(k + 1), 0.0, 0.0))
            lowest.append({})
            highest.append({})
        b = bars[k]
        at = last = longest = 0.0
        for e in m:
            if e.tag == "attributes":
                divisions = float(e.findtext("divisions") or divisions)
                if e.find("transpose") is not None:
                    move = int(e.findtext("transpose/chromatic") or 0)
                if e.find("key/fifths") is not None and first:
                    new = int(e.findtext("key/fifths"))
                    b.new_key, key = k > 0 and new != key, new
                if e.find("time/beats") is not None:
                    new_time = (sum(int(x) for x in e.findtext("time/beats").split("+")), int(e.findtext("time/beat-type")))
                    b.new_time = b.new_time or k > 0 and first and new_time != time
                    time = new_time
            elif e.tag == "print" and e.get("page-number") and first:
                page = int(e.get("page-number"))
            elif e.tag == "backup":
                at -= float(e.findtext("duration")) / divisions
            elif e.tag == "forward":
                at += float(e.findtext("duration")) / divisions
            elif e.tag == "direction":
                for w in e.iter("words"):
                    text = " ".join((w.text or "").split())
                    if text and not any(text == t for _, t in b.texts):
                        b.texts.append((_kind(w.get("id") or "", text), text))
            elif e.tag == "barline":
                style, repeat = e.findtext("bar-style") or "", e.find("repeat")
                left = e.get("location") == "left"
                if repeat is not None:
                    b.repeat_from |= repeat.get("direction") == "forward"
                    b.repeat_to |= repeat.get("direction") == "backward"
                if style in ("light-light", "light-heavy", "heavy-light", "heavy-heavy"):
                    if left and k:
                        bars[k - 1].double = True
                    elif not left:
                        b.double = True
                        b.ends |= style == "light-heavy" and repeat is None
            elif e.tag == "note":
                if e.find("grace") is not None:
                    continue
                duration = float(e.findtext("duration") or 0) / divisions
                onset = last if e.find("chord") is not None else at
                words = " ".join(x.findtext("text") or "" for x in e.iter("lyric") if (x.get("number") or "1") == "1").strip()
                if words:
                    _sing(b, name, words, e)
                b.fermata |= next(e.iter("fermata"), None) is not None
                pitch = e.find("pitch")
                if pitch is not None and not any(t.get("type") == "stop" for t in e.iter("tie")):
                    midi = 12 * (int(pitch.findtext("octave")) + 1) + STEP[pitch.findtext("step")] + int(float(pitch.findtext("alter") or 0)) + move
                    b.chroma[midi % 12] += min(duration, 4.0)
                    b.notes += 1
                    b.playing.add(name)
                    spot = round(onset, 3)
                    lowest[k][spot] = min(lowest[k].get(spot, 999), midi)
                    highest[k][spot] = max(highest[k].get(spot, -1), midi)
                if e.find("chord") is None:
                    last, at = at, at + duration
                longest = max(longest, at)
        b.length = max(b.length, longest)
        if first:
            b.key, b.time, b.page = key, f"{time[0]}/{time[1]}", page


def _sing(b: Measure, name: str, words: str, note: ET.Element) -> None:
    """Syllables joined to the words already sung in the bar by the same part."""
    syllabic = note.findtext("lyric/syllabic") or "single"
    joins = syllabic in ("middle", "end")
    for k, (who, text) in enumerate(b.sung):
        if who == name:
            b.sung[k] = (who, text + ("" if joins else " ") + words)
            return
    b.sung.append((name, words))
