"""The score as MusicXML, so that reading it and understanding it are two separate things, and other programs can open it.

What is read well goes as it is: bars, keys, time signatures, double barlines, tempos, words, who plays, the sung text. The
notes have their pitch, as it sounds; their rhythm is NOT read: each one is put where it stands in its bar, which is near enough
to hear the harmony and to compare passages, and wrong for playing from it. The file says so.

Page and system breaks are in the file too, so every bar can be found in the picture; its exact place is in the `.places.json`
beside it."""

from __future__ import annotations

import json
import zipfile
from collections import Counter
from collections.abc import Callable
from pathlib import Path
from xml.etree import ElementTree as ET

from caesura_analysis.score import music, pitches, terms
from caesura_analysis.score.changes import Change
from caesura_analysis.score.instruments import UNKNOWN
from caesura_analysis.score.layout import PageMap, StaffMap
from caesura_analysis.score.toc import ACT_LINE, fold

DIVISIONS = 8  # of a quarter note
BEATS = {"C": (4, 4), "C|": (2, 2)}
STEPS = "CDEFGAB"
SEMITONES = [0, 2, 4, 5, 7, 9, 11]
CLEF = {"G": ("G", 2), "G8": ("G", 2), "F": ("F", 4), "C": ("C", 3), "C4": ("C", 4), "C1": ("C", 1)}
LENGTH = {"whole": 4 * DIVISIONS, "half": 2 * DIVISIONS, "filled": DIVISIONS}  # the most that each head may last
TYPES = [(32, "whole"), (16, "half"), (8, "quarter"), (4, "eighth"), (2, "16th"), (1, "32nd")]
DOCTYPE = '<!DOCTYPE score-partwise PUBLIC "-//Recordare//DTD MusicXML 4.0 Partwise//EN" "http://www.musicxml.org/dtds/partwise.dtd">\n'


def beats(time: str | None) -> tuple[int, int]:
    if not time:
        return 4, 4
    return BEATS.get(time) or tuple(int(x) for x in time.split("/"))


def _part_of(s: StaffMap, seen: Counter, who: Callable[[str | None], str | None]) -> str:
    """The part a staff belongs to: an instrument (the first of its name, the second...) or a character."""
    if s.voice:
        name = who(s.label) or "Voice"
    else:
        name = (s.instrument or UNKNOWN).replace("_", " ")
    seen[name] += 1
    return name if seen[name] == 1 else f"{name} {seen[name]}"


def _sounding(step: int, alter: int, shift: int) -> tuple[str, int, int]:
    """(letter, alteration, octave) of a written note as it sounds. An instrument in B flat or A sounds lower, not higher."""
    number = 12 * (step // 7) + SEMITONES[step % 7] + alter + (shift - 12 if shift > 6 else shift)
    if not shift:
        return STEPS[step % 7], alter, step // 7
    pc, octave = number % 12, number // 12
    if pc in SEMITONES:
        return STEPS[SEMITONES.index(pc)], 0, octave
    return STEPS[SEMITONES.index(pc - 1)], 1, octave


def _onsets(notes: list[tuple[float, int, int, str]], room: int, first: float) -> dict[int, list[tuple[int, int, str]]]:
    """The notes of a bar by where they stand in it: `first` is where the first one of the system stands."""
    out: dict[int, list[tuple[int, int, str]]] = {}
    for place, step, alter, kind in notes:
        at = int(round((place - first) / max(0.05, 0.97 - first) * room / 2)) * 2
        out.setdefault(min(room - 2, max(0, at)), []).append((step, alter, kind))
    return out


def _pieces(length: int) -> list[tuple[int, str]]:
    """A length as note values that can be written."""
    out = []
    for size, name in TYPES:
        while length >= size:
            out.append((size, name))
            length -= size
    return out


def _add(parent: ET.Element, tag: str, text: str | int | None = None, **attributes: str) -> ET.Element:
    e = ET.SubElement(parent, tag, {k.replace("_", "-"): v for k, v in attributes.items()})
    if text is not None:
        e.text = str(text)
    return e


def _rest(measure: ET.Element, length: int, lyric: str | None = None) -> None:
    for size, name in _pieces(length):
        n = _add(measure, "note")
        _add(n, "rest")
        _add(n, "duration", size)
        _add(n, "voice", 1)
        _add(n, "type", name)
        if lyric:
            _lyric(n, lyric)
            lyric = None


def _lyric(note: ET.Element, text: str) -> None:
    e = _add(note, "lyric")
    _add(e, "syllabic", "single")
    _add(e, "text", text)


def _write_notes(measure: ET.Element, notes: dict[int, list], room: int, shift: int, lyric: str | None) -> None:
    at = 0
    starts = sorted(notes)
    for start, after in zip(starts, [*starts[1:], room]):
        if start > at:
            _rest(measure, start - at)
        chord = {(_sounding(step, alter, shift)): kind for step, alter, kind in notes[start]}
        length = min(after - start, max(LENGTH[k] for k in chord.values()))
        pieces = _pieces(length)[:1]  # a tie would say more than is known
        for k, (letter, alter, octave) in enumerate(chord):
            n = _add(measure, "note")
            if k:
                _add(n, "chord")
            p = _add(n, "pitch")
            _add(p, "step", letter)
            if alter:
                _add(p, "alter", alter)
            _add(p, "octave", octave)
            _add(n, "duration", pieces[0][0])
            _add(n, "voice", 1)
            _add(n, "type", pieces[0][1])
            if not k and lyric:
                _lyric(n, lyric)
                lyric = None
        at = start + pieces[0][0]
    if at < room:
        _rest(measure, room - at, lyric)


def build(maps: list[PageMap], doubles: dict[int, list[tuple[int, int]]], changes: dict[int, list[Change]], title: str = "",
          composer: str = "", language: str = "it",
          who: Callable[[str | None], str | None] = lambda label: label,
          repeats: dict[int, list[tuple[int, int, str]]] | None = None) -> tuple[ET.Element, list[list[int]]]:
    """The score, and where each bar is: [page from 1, system from 1, left, top, right, bottom] in pixels of the page.
    `who`: the character that a label stands for; `repeats`: (system, x, "start" | "end" | "both") by page."""
    systems = []  # (page, system, staves by part, bars)
    names: dict[str, None] = {}
    where: list[list[int]] = []
    announced: dict[tuple[int, int], list[tuple[str, str]]] = {}  # an act that has a page of its own, at the music that follows
    waiting: list[tuple[str, str]] = []
    for m in maps:
        if not m.systems:
            waiting += [("act", t.text) for t in m.texts if t.role == "heading" and ACT_LINE.match(fold(t.text))]
        for y, staves, edges in pitches.spans(m):
            if waiting:
                announced[(m.page, y)], waiting = waiting, []
            seen: Counter = Counter()
            parts = {_part_of(s, seen, who): s for s in staves}
            names.update(dict.fromkeys(parts))
            systems.append((m, y, parts, edges))
            where += [[m.page + 1, y + 1, a, m.systems[y].top, b, m.systems[y].bottom] for a, b in edges]
    # an instrument stays in its part although it rests for pages; one seen in a system or two was read badly
    shown = Counter(name for _, _, parts, _ in systems for name in parts)
    kept = [n for n in names if shown[n] >= max(1, min(3, len(systems) // 20))] or list(names)
    root = ET.Element("score-partwise", version="4.0")
    work = _add(root, "work")
    _add(work, "work-title", title)
    identity = _add(root, "identification")
    if composer:
        _add(identity, "creator", composer, type="composer")
    coding = _add(identity, "encoding")
    _add(coding, "software", "caesura-opera")
    _add(coding, "encoding-description", "Read from a picture. Pitches as they sound. The rhythm was not read: notes stand where they are in the bar.")
    _add(_add(identity, "miscellaneous"), "miscellaneous-field", language, name="sung-language")
    listed = _add(root, "part-list")
    for k, name in enumerate(kept, 1):
        _add(_add(listed, "score-part", id=f"P{k}"), "part-name", name)
    voices = {name for _, _, parts, _ in systems for name, s in parts.items() if s.voice}
    for k, name in enumerate(kept, 1):
        _part(_add(root, "part", id=f"P{k}"), name, systems, doubles, changes, k == 1, name in voices, announced, repeats or {})
    return root, where


def _texts_of(m: PageMap, y: int, edges: list[tuple[int, int]]) -> dict[int, list[tuple[str, str]]]:
    """What is written over a system, by the bar it stands on: (kind, text)."""
    out: dict[int, list[tuple[str, str]]] = {}
    left = edges[0][0] if edges else 0
    width = (edges[-1][1] - left) or 1 if edges else 1
    for t in m.texts:
        if t.system != y or t.role not in ("heading", "tempo", "direction", "expression"):
            continue
        # a title in the middle of the page belongs to the whole system
        middle = t.role == "heading" and t.box[0] < left + 0.62 * width
        k = 0 if middle else max((i for i, (a, _) in enumerate(edges) if a - 12 <= t.box[0]), default=0)
        kind = "act" if t.role == "heading" and ACT_LINE.match(fold(t.text)) else t.role
        if kind in ("tempo", "direction", "expression"):
            kind = terms.kind(t.text) or ("stage" if kind == "direction" else kind)
        if (kind, t.text) not in out.get(k, []):
            out.setdefault(k, []).append((kind, t.text))
    return out


def _part(part: ET.Element, name: str, systems: list, doubles: dict, changes: dict, first: bool, sings: bool,
          announced: dict, repeats: dict) -> None:
    number, key, time, clef, last_page, shown_tempo = 0, None, None, None, None, ""
    begins = False  # a repeat begins at the barline that ended the bar before
    for m, y, parts, edges in systems:
        s = parts.get(name)
        lines = [x for q, x in doubles.get(m.page, []) if q == y]
        signs = [(x, kind) for q, x, kind in repeats.get(m.page, []) if q == y]
        new = {c.x: c for c in changes.get(m.page, []) if c.system == y and not c.courtesy}
        texts = _texts_of(m, y, edges) if first else {}
        if first and (m.page, y) in announced:
            texts[0] = announced[(m.page, y)] + texts.get(0, [])
        staves = list(parts.values())
        plain = [q.key for q in staves if not q.tuned_in]
        now = Counter(plain or [q.key for q in staves]).most_common(1)[0][0]
        printed = next((q.time for q in staves if q.time), None)
        found = pitches.written(s, edges) if s is not None else []
        if s is not None and s.clef == "G8":  # written as in a G clef, sounding an octave lower
            found = [(bar, place, step - 7, alter, kind) for bar, place, step, alter, kind in found]
        shift = pitches.tuning(s.tuned_in) if s is not None else 0
        every = [p for q in staves for p in (n[1] for n in pitches.written(q, edges))] if s is not None else []
        start = min(0.12, sorted(every)[len(every) // 50]) if every else 0.05
        sung = _sung_of(m, s, edges) if s is not None and sings else {}
        for k, (a, b) in enumerate(edges):
            number += 1
            e = _add(part, "measure", number=str(number), width=str(b - a))
            if not k:
                if m.page != last_page:
                    _add(e, "print", new_page="yes", page_number=str(m.page + 1))
                else:
                    _add(e, "print", new_system="yes")
                last_page = m.page
            change = next((c for x, c in new.items() if abs(x - a) <= 20), None)
            # a new time read at the start of the system, or after a barline in it
            fresh = change.time if change and change.time else printed if not k and printed else None
            new_key = now if not k and now != key else change.key if change and change.key is not None and change.key != key else None
            # the clef the bar's first note is read in: one written inside the staff counts from there on
            first_x = min((n.x for n in s.noteheads if a <= n.x < b), default=b) if s is not None else b
            in_force = next((c for x, c in reversed(s.clefs) if x < first_x), s.clef) if s is not None else None
            new_clef = in_force if in_force in CLEF and in_force != clef else None
            if number == 1 or new_key is not None or (fresh and fresh != time) or new_clef:
                at = _add(e, "attributes")
                if number == 1:
                    _add(at, "divisions", DIVISIONS)
                if new_key is not None or number == 1:
                    key = new_key if new_key is not None else now
                    _add(_add(at, "key"), "fifths", max(-7, min(7, key)))
                if fresh and fresh != time or number == 1:
                    time = fresh or time
                    marks = {"symbol": "common"} if time == "C" else {"symbol": "cut"} if time == "C|" else {}
                    q = _add(at, "time", **marks)
                    up, down = beats(time)
                    _add(q, "beats", up)
                    _add(q, "beat-type", down)
                if new_clef:
                    clef = new_clef
                    q = _add(at, "clef")
                    _add(q, "sign", CLEF[clef][0])
                    _add(q, "line", CLEF[clef][1])
                    if clef == "G8":  # the tenor's G clef: it sounds an octave lower
                        _add(q, "clef-octave-change", -1)
            if begins or any(abs(x - a) <= 20 and kind in ("start", "both") for x, kind in signs):
                bar = _add(e, "barline", location="left")
                _add(bar, "bar-style", "heavy-light")
                _add(bar, "repeat", direction="forward")
            begins = any(abs(x - b) <= 20 and kind in ("start", "both") for x, kind in signs)
            for kind, text in texts.get(k, []):
                if kind == "tempo":
                    plain_text = fold(text)
                    if plain_text == shown_tempo:
                        continue
                    shown_tempo = plain_text
                d = _add(e, "direction", placement="above")
                _add(_add(d, "direction-type"), "words", text, id=f"{kind}-{number}-{len(e)}")
            up, down = beats(time)
            room = 4 * DIVISIONS * up // down
            notes = [(place, step, alter, kind) for bar, place, step, alter, kind in found if bar == k]
            if notes:
                _write_notes(e, _onsets(notes, room, start), room, shift, sung.get(k))
            else:
                n = _add(e, "note")
                _add(n, "rest", measure="yes")
                _add(n, "duration", room)
                _add(n, "voice", 1)
                if sung.get(k):
                    _lyric(n, sung[k])
            if s is not None and any(q.kind == "fermata" and a <= q.box[0] < b for q in s.symbols):
                _add(_add(list(e.iter("note"))[-1], "notations"), "fermata")
            # the line that ends this bar: a repeat sign, or a double barline
            if any(abs(x - b) <= 20 and kind in ("end", "both") for x, kind in signs):
                bar = _add(e, "barline", location="right")
                _add(bar, "bar-style", "light-heavy")
                _add(bar, "repeat", direction="backward")
            elif any(abs(x - b) <= 20 for x in lines):
                _add(_add(e, "barline", location="right"), "bar-style", "light-light")


def _sung_of(m: PageMap, s: StaffMap, edges: list[tuple[int, int]]) -> dict[int, str]:
    """The sung lines of a staff, each one whole at the bar where it begins: which syllable goes under which note is not read."""
    out: dict[int, str] = {}
    for t in m.texts:
        if t.role == "lyric" and t.staff == s.index and (t.notes_under is None or t.notes_under >= 0.05):  # else, a stage direction
            k = max((i for i, (a, _) in enumerate(edges) if a - 12 <= t.box[0]), default=0)
            out[k] = (out.get(k, "") + " " + music.join_syllables(t.text)).strip()
    return out


def write(root: ET.Element, where: list[list[int]], path: Path) -> Path:
    """Keeps the score as `.mxl` (compressed) or `.musicxml`, and where its bars are beside it."""
    ET.indent(root, " ")
    text = '<?xml version="1.0" encoding="UTF-8"?>\n' + DOCTYPE + ET.tostring(root, encoding="unicode")
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.suffix == ".mxl":
        inner = path.stem + ".musicxml"
        with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as z:
            z.writestr("META-INF/container.xml", f'<?xml version="1.0" encoding="UTF-8"?>\n<container><rootfiles><rootfile full-path="{inner}" '
                                                 'media-type="application/vnd.recordare.musicxml+xml"/></rootfiles></container>')
            z.writestr(inner, text)
    else:
        path.write_text(text, encoding="utf-8")
    path.with_suffix(".places.json").write_text(json.dumps({"dpi": 300, "bars": where}), encoding="utf-8")
    return path
