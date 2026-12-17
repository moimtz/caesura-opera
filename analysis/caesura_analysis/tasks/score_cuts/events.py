"""What the score says at each bar that can start a section: an act, a number, a heading, a tempo, a scene, a new key,
a change in who plays, a voice that comes in."""

from __future__ import annotations

import re
from dataclasses import dataclass, field

import numpy as np

from caesura_analysis.score import music
from caesura_analysis.score.changes import Change
from caesura_analysis.score.layout import PageMap
from caesura_analysis.score.pitches import Bar
from caesura_analysis.score.pitches import bars as bars_of
from caesura_analysis.score.toc import _ACT_WORDS, ACT_LINE, ACT_WORD, fold, kind_of, roman
from caesura_analysis.tasks.score_cuts import contents

KINDS = ("act", "number", "contents", "heading", "double", "tempo", "scene", "key", "forces", "voice")
SYLLABLES = 0.05  # share of the words of a line with a note above them: a stage direction has none
_SCENE = re.compile(r"^(scena|scene|auftritt)\s+(prima|ultima|[ivxlu]+|\d+)\b", re.IGNORECASE)


@dataclass
class Event:
    bar: int
    kind: str  # one of KINDS
    text: str = ""
    value: str | None = None  # the number's label ("IV"), the act's index
    section_kind: str | None = None
    entry: contents.Entry | None = None  # from the table of contents
    sure: bool = True  # a section for certain, if it is of a kind that is


@dataclass
class Sung:
    """A sung line and the bar where it begins."""
    bar: int
    text: str
    singer: str | None
    language: str
    words: int = 0
    last: int = 0  # the bar where the line ends


@dataclass
class Score:
    bars: list[Bar]
    events: list[Event]
    sung: list[Sung]
    entries: np.ndarray  # first bar of each system
    staves: np.ndarray  # staves in the system of each bar
    secco: np.ndarray  # whether each bar looks like a dry recitative: voices over a bass alone
    cast: list[str] = field(default_factory=list)  # as the score lists it, if it does
    sheets: dict[int, tuple[int, int, dict[int, tuple[int, int]]]] = field(default_factory=dict)
    # ^ of each page: its width, its height, and the top and bottom of its systems
    parts: list[dict] = field(default_factory=list)  # as a catalogue lists them (score_cuts/known.py)
    meters: set[int] = field(default_factory=set)  # bars that begin, after a double barline, with a new time signature
    announced: set[tuple[int, int, int]] = field(default_factory=set)
    # ^ page, system and x of the courtesy signs (score/changes.py): what follows that barline is not a bar


def from_the_music(maps: list[PageMap]) -> list[PageMap]:
    """The pages from where the music begins: a cover or a list of instruments may have lines that look like staves, but
    not three pages in a row."""
    maps = sorted(maps, key=lambda m: m.page)
    for k, m in enumerate(maps):
        run = maps[k:k + 3]
        if len(run) == min(3, len(maps)) and all(x.staves for x in run):
            return maps[k:]
    return [m for m in maps if m.staves]


def read(maps: list[PageMap], doubles: dict[int, list[tuple[int, int]]] | None = None,
         structure: dict | None = None) -> Score:
    """The score from its page maps, its double barlines (score/doublebars.py) and its table of contents
    (score/structure.py), when it has one."""
    maps = from_the_music(maps)
    first_music = maps[0].page if maps else 0
    bars: list[Bar] = [b for m in maps for b in bars_of(m)]
    starts: dict[tuple[int, int], list[int]] = {}
    for k, b in enumerate(bars):
        starts.setdefault((b.page, b.system), []).append(k)
    page_first = {}
    for k, b in enumerate(bars):
        page_first.setdefault(b.page, k)

    def bar_at(page: int, system: int | None, x: int | None) -> int | None:
        own = starts.get((page, system if system is not None else 0))
        if not own:
            later = [k for p, k in page_first.items() if p >= page]
            return min(later) if later else None
        if x is None:
            return own[0]
        inside = [k for k in own if bars[k].x0 - 12 <= x]
        return inside[-1] if inside else own[0]

    events: list[Event] = []
    sung: list[Sung] = []
    numbers: list[tuple[int, str, str | None]] = []
    last_tempo = ""
    staves_of: dict[tuple[int, int], int] = {}
    secco_of: dict[tuple[int, int], bool] = {}
    systems: list[tuple[tuple[int, int], int]] = []
    for m in maps:
        if not m.staves and m.page < first_music:
            continue
        for t in sorted(m.texts, key=lambda t: (t.system if t.system is not None else -1, t.box[1])):
            left = m.systems[t.system].left if t.system is not None and t.system < len(m.systems) else 0
            width = (m.systems[t.system].right - left) if t.system is not None and t.system < len(m.systems) else m.width
            # a title in the middle of the page belongs to the whole system; beyond it, to the bar under it
            x = t.box[0] if t.box[0] > left + 0.62 * width else None
            if t.role == "heading":
                at = bar_at(m.page, t.system, None if t.zone == "top" else x)
                if at is None:
                    continue
                low = fold(t.text)
                if ACT_LINE.match(low):
                    events.append(Event(at, "act", t.text))
                elif music._number_of(t.text):
                    numbers.append((at, t.text, kind_of(t.text[music._number_of(t.text).end():])))
                elif _SCENE.match(low):
                    events.append(Event(at, "scene", t.text))
                elif kind_of(t.text):
                    events.append(Event(at, "heading", t.text, section_kind=kind_of(t.text)))
            elif t.role == "tempo" and t.zone in ("top", "above_system"):
                key = re.sub(r"[^a-z ]", "", fold(t.text)).strip()
                if key and key != last_tempo:
                    at = bar_at(m.page, t.system, t.box[0] if t.box[0] > left + 0.15 * width else None)
                    if at is not None:
                        events.append(Event(at, "tempo", t.text))
                last_tempo = key or last_tempo
            elif t.role == "lyric" and t.staff is not None:
                s = m.staves[t.staff]
                at = bar_at(m.page, s.system, t.box[0])
                text = music.join_syllables(t.text)
                under = t.notes_under is None or t.notes_under >= SYLLABLES
                if at is not None and under and sum(c.isalpha() for c in text) >= 3:
                    end = bar_at(m.page, s.system, t.box[2])
                    sung.append(Sung(at, text, s.label, music.language(text), len(text.split()), max(at, end or at)))
        for sy in m.systems:
            ss = [m.staves[i] for i in sy.staves]
            voices = sum(s.voice for s in ss)
            staves_of[(m.page, sy.index)] = len(ss)
            secco_of[(m.page, sy.index)] = 0 < voices and len(ss) - voices <= 2 and len(ss) <= 5
            if (m.page, sy.index) in starts:
                systems.append(((m.page, sy.index), int(np.median([s.key for s in ss]))))
    # a key read in one system only is a misreading: it counts when the next system has it too
    keys = [k for _, k in systems]
    now = keys[0] if keys else 0
    for k in range(1, len(systems)):
        own = starts[systems[k][0]][0]
        if keys[k] != now and (k + 1 == len(keys) or keys[k + 1] == keys[k]):
            events.append(Event(own, "key", f"{now} -> {keys[k]}"))
            now = keys[k]
        if secco_of[systems[k][0]] != secco_of[systems[k - 1][0]]:
            events.append(Event(own, "forces", "secco" if secco_of[systems[k][0]] else "orchestra"))
    values = music.number_sequence([text for _, text, _ in numbers])
    for (at, text, kind), value in zip(numbers, values):
        if value is not None:
            found = music._number_of(text)
            letter = found.group(2) if found.re is music._NUMBER else None
            events.append(Event(at, "number", text, roman(value) + (letter or "").lower(), kind))
    for page, found in (doubles or {}).items():
        for system, x in found:
            own = starts.get((page, system), [])
            after = [k for k in own if bars[k].x0 >= x - 20]
            at = after[0] if after else (own[-1] + 1 if own else None)
            if at is not None and at < len(bars):
                events.append(Event(at, "double"))
    sung.sort(key=lambda s: s.bar)
    if structure:
        _add_contents(events, contents.locate(structure, maps, sung, bars), sung)
    last = -100
    for s in sung:
        if s.bar - last > 6:
            events.append(Event(s.bar, "voice", s.text))
        last = max(last, s.bar)
    act = 1
    for e in sorted((e for e in events if e.kind == "act" and e.value is None), key=lambda e: e.bar):
        word = ACT_WORD.search(fold(e.text))
        act = _ACT_WORDS.get(word.group(1), act + 1) if word else act + 1
        e.value = str(act)
    events.sort(key=lambda e: e.bar)
    entries = np.array(sorted(own[0] for own in starts.values()), int)
    return Score(bars, events, sung, entries,
                 np.array([staves_of.get((b.page, b.system), 0) for b in bars]),
                 np.array([secco_of.get((b.page, b.system), False) for b in bars]),
                 [c["name"] for c in (structure or {}).get("cast", [])],
                 {m.page: (m.width, m.height, {y.index: (y.top, y.bottom) for y in m.systems}) for m in maps if m.staves})


def new_meters(maps: list[PageMap], bars: list[Bar], doubles: dict[int, list[tuple[int, int]]],
               changes: dict[int, list[Change]]) -> set[int]:
    """The bars where a double barline comes with a time signature, inside a system or at the start of the next one."""
    own: dict[tuple[int, int], list[int]] = {}
    for k, b in enumerate(bars):
        own.setdefault((b.page, b.system), []).append(k)
    printed = {(m.page, y.index): any(m.staves[i].time for i in y.staves) for m in maps for y in m.systems}
    found = set()
    for page, lines in doubles.items():
        for system, x in lines:
            here = own.get((page, system), [])
            after = next((k for k in here if bars[k].x0 >= x - 20), here[-1] + 1 if here else len(bars))
            if after >= len(bars):
                continue
            told = any(c.time and c.system == system and abs(c.x - x) <= 20 for c in changes.get(page, []))
            next_line = (bars[after].page, bars[after].system)
            if told or next_line != (page, system) and printed.get(next_line):
                found.add(after)
    return found


def _add_contents(events: list[Event], entries: list[contents.Entry], sung: list[Sung]) -> None:
    """The sections of the table of contents as events. Their words may come after an introduction of the orchestra, so each
    one begins where the score last changed before them, but never before something else that is sung: nobody sings in an
    introduction. A number whose heading could not be read is taken from here."""
    solid = sorted({e.bar for e in events if e.kind in ("double", "forces", "tempo", "number", "heading", "act")})
    read_numbers = {e.value for e in events if e.kind == "number"}
    before, label, act = -1, None, 1
    has_acts = any(e.kind == "act" for e in events)
    for entry in entries:
        # a recitative is sung at once; an aria may wait for its introduction
        back = 3 if entry.kind.startswith("recitativo") else 40
        ended = max((min(s.last, entry.bar - 1) for s in sung if entry.bar - back <= s.bar < entry.bar), default=-1)
        earlier = [b for b in solid if max(before, entry.bar - back - 1, ended - 1) < b <= entry.bar + 1]
        at = earlier[-1] if earlier else entry.bar
        events.append(Event(at, "contents", entry.incipit, entry.number, entry.kind, entry))
        if entry.number and entry.number != label and entry.number not in read_numbers:
            events.append(Event(at, "number", entry.number, entry.number, entry.kind, entry))
        if entry.act > act and not has_acts:
            events.append(Event(at, "act", f"act {entry.act}", str(entry.act)))
        before, label, act = at, entry.number or label, max(act, entry.act)
