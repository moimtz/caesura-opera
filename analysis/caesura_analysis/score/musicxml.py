"""The score as MusicXML, so that reading it and understanding it are two separate things, and other programs can open it.

What is read well goes as it is: bars, keys, time signatures, double barlines, tempos, words, who plays, the sung text. The
notes have their pitch, as it sounds, and their written value as read by score/values.py: type, dots, triplets, grace notes;
rests are read too. A bar whose values do not add up to its metre has its notes where they stand in it (near enough to hear
the harmony) and rests made up to fill it; two voices on one staff are not told apart yet. The file says so. When no time
signature is printed before the first bar, the one most bars add up to is taken.

Page and system breaks are in the file too, so every bar can be found in the picture; its exact place is in the `.places.json`
beside it."""

from __future__ import annotations

import json
import zipfile
from collections import Counter
from collections.abc import Callable
from fractions import Fraction
from pathlib import Path
from xml.etree import ElementTree as ET

from caesura_analysis.score import music, pitches, rhythm, terms
from caesura_analysis.score.changes import Change
from caesura_analysis.score.instruments import UNKNOWN
from caesura_analysis.score.layout import PageMap, StaffMap
from caesura_analysis.score.toc import ACT_LINE, fold

DIVISIONS = 24  # of a quarter note: a 32nd and a triplet 32nd are whole numbers
BEATS = {"C": (4, 4), "C|": (2, 2)}
STEPS = "CDEFGAB"
SEMITONES = [0, 2, 4, 5, 7, 9, 11]
CLEF = {"G": ("G", 2), "G8": ("G", 2), "F": ("F", 4), "C": ("C", 3), "C4": ("C", 4), "C1": ("C", 1)}
TYPES = [(96, "whole"), (48, "half"), (24, "quarter"), (12, "eighth"), (6, "16th"), (3, "32nd")]
NAMES = dict(TYPES)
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


def _rest(measure: ET.Element, length: int, lyric: str | None = None, voice: int = 1) -> None:
    for size, name in _pieces(length):
        n = _add(measure, "note")
        _add(n, "rest")
        _add(n, "duration", size)
        _add(n, "voice", voice)
        _add(n, "type", name)
        if lyric:
            _lyric(n, lyric)
            lyric = None


def _lyric(note: ET.Element, text: str) -> None:
    e = _add(note, "lyric")
    _add(e, "syllabic", "single")
    _add(e, "text", text)


def _written(n: ET.Element, e: rhythm.Event, size: int) -> None:
    """The type, dots and triplet of a note or rest, from its written value (else from how long it lasts)."""
    _add(n, "type", NAMES[int(e.value * DIVISIONS)] if e.value is not None else NAMES[size])
    for _ in range(e.dots):
        _add(n, "dot")
    if e.tuplet == 3:
        m = _add(n, "time-modification")
        _add(m, "actual-notes", 3)
        _add(m, "normal-notes", 2)


def _write_events(measure: ET.Element, events: list[rhythm.Event], shift: int, lyric: str | None) -> None:
    """The events of a bar, voice after voice: a backup to the start of the bar before each voice but the first."""
    voice, done = events[0].voice if events else 1, 0
    for e in events:
        size = int(e.length * DIVISIONS)
        if e.voice != voice:
            _add(_add(measure, "backup"), "duration", done)
            voice, done = e.voice, 0
        done += size
        if e.rest:
            if e.value is None and size not in NAMES:
                _rest(measure, size, voice=e.voice)
                continue
            n = _add(measure, "note")
            _add(n, "rest")
            _add(n, "duration", size)
            _add(n, "voice", e.voice)
            _written(n, e, size)
            continue
        chord = {(_sounding(n.step, n.alter, shift)): n.head.kind for n in e.notes}
        for k, (letter, alter, octave) in enumerate(chord):
            n = _add(measure, "note")
            if e.grace:
                _add(n, "grace", slash="yes")
            if k:
                _add(n, "chord")
            p = _add(n, "pitch")
            _add(p, "step", letter)
            if alter:
                _add(p, "alter", alter)
            _add(p, "octave", octave)
            if not e.grace:
                _add(n, "duration", size)
            _add(n, "voice", e.voice)
            _written(n, e, size)
            if not k and lyric and not e.grace:
                _lyric(n, lyric)
                lyric = None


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
    _add(coding, "encoding-description", "Read from a picture. Pitches as they sound. A bar whose written values do not add up to its metre has its notes "
         "where they stand in it, and rests made up to fill it.")
    misc = _add(identity, "miscellaneous")
    _add(misc, "miscellaneous-field", language, name="sung-language")
    listed = _add(root, "part-list")
    for k, name in enumerate(kept, 1):
        _add(_add(listed, "score-part", id=f"P{k}"), "part-name", name)
    voices = {name for _, _, parts, _ in systems for name, s in parts.items() if s.voice}
    # the time of every bar: printed at the start of a system or after a barline, carried, or shown by the bars themselves
    before = []
    for _, _, parts, edges in systems:
        if any(s.time for s in parts.values()):
            break
        before += [(s, edges) for s in parts.values()]
    printed, seen, places = [], [], []
    for m, y, parts, edges in systems:
        staves = list(parts.values())
        new = [c for c in changes.get(m.page, []) if c.system == y and not c.courtesy and c.time]
        for k, (a, _b) in enumerate(edges):
            after = next((c.time for c in new if abs(c.x - a) <= 20), None)
            printed.append(after or (next((q.time for q in staves if q.time), None) if not k else None))
            places.append((m.page, y, k))
        seen += rhythm.evidence(staves, edges)
    times, reasons = rhythm.metres(rhythm.guess_time(before) if before else None, printed, seen)
    bar_time = dict(zip(places, times))
    for reason in reasons:
        _add(misc, "miscellaneous-field", reason, name="time-inferred")
    for k, name in enumerate(kept, 1):
        _part(_add(root, "part", id=f"P{k}"), name, systems, doubles, changes, k == 1, name in voices, announced, repeats or {},
              bar_time)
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
          announced: dict, repeats: dict, bar_time: dict | None = None) -> None:
    """`bar_time`: the time of each bar, by (page, system, bar), as `rhythm.metres` gives it."""
    number, key, time, clef, last_page, shown_tempo = 0, None, None, None, None, ""
    carried: dict[str, str] = {}  # a "col celli" in force from the systems before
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
        source = rhythm.source_of(s, staves, rhythm.doubling(s, carried)) if s is not None else None  # "Col Celli"
        theirs = pitches.written(source, edges) if source is not None else []
        if s is not None and s.clef == "G8":  # written as in a G clef, sounding an octave lower
            found = [(bar, place, step - 7, alter, kind) for bar, place, step, alter, kind in found]
        shift = pitches.tuning(s.tuned_in) if s is not None else 0
        start = rhythm.first_place([w for q in staves for w in pitches.written(q, edges)]) if s is not None else 0.05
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
            fresh = (bar_time or {}).get((m.page, y, k)) or (change.time if change and change.time else
                                                              printed if not k and printed else None)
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
            notes = [f for f in found if f[0] == k]
            doubled = [f for f in theirs if f[0] == k] if not notes else []
            if notes:
                events = rhythm.read(s, a, b, notes, Fraction(room, DIVISIONS), start)
                _write_events(e, events, shift, sung.get(k))
            elif doubled:
                events = rhythm.read(source, a, b, doubled, Fraction(room, DIVISIONS), start)
                _write_events(e, events, shift, sung.get(k))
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
