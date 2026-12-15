"""Phrases of one section -> blocks -> LRC text, as specified in shared/contracts/lrc.md."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field

SILENT = "-"
GROUP_MS = 50
MIN_STATE_MS = 150


@dataclass(frozen=True)
class LrcPhrase:
    character: str
    start: float
    end: float
    text: Mapping[str, str] = field(default_factory=dict)


@dataclass(frozen=True)
class CastMember:
    id: str
    lrc_label: str


@dataclass
class State:
    time: float
    active: dict[str, LrcPhrase]  # character id -> phrase, in cast order
    duration: float = 0.0
    names: bool = True  # set by blocks(): whether the block rewrites the names


def _events(phrases: Sequence[LrcPhrase], section_start: float) -> list[tuple[float, int, LrcPhrase]]:
    events: list[tuple[float, int, LrcPhrase]] = []
    for p in phrases:
        if p.end <= p.start:
            continue
        events.append((max(p.start, section_start) - section_start, 0, p))  # 0: start before end at the same time
        events.append((max(p.end, section_start) - section_start, 1, p))
    events.sort(key=lambda e: (e[0], e[1]))
    return events


def raw_states(
    phrases: Sequence[LrcPhrase], cast: Sequence[CastMember], section_start: float = 0.0, group_ms: float = GROUP_MS
) -> list[State]:
    """Steps 1-3: one state after each group of events (empty states included), with its duration."""
    order = {c.id: i for i, c in enumerate(cast)}
    groups: list[tuple[float, list[tuple[float, int, LrcPhrase]]]] = []
    for e in _events(phrases, section_start):
        if groups and e[0] - groups[-1][0] <= group_ms / 1000:
            groups[-1][1].append(e)
        else:
            groups.append((e[0], [e]))

    active: dict[str, LrcPhrase] = {}
    states: list[State] = []
    for time, group in groups:
        for _, kind, p in group:
            if kind == 0:
                active[p.character] = p
            elif active.get(p.character) is p:
                del active[p.character]
        if states:
            states[-1].duration = time - states[-1].time
        ordered = dict(sorted(active.items(), key=lambda kv: (order.get(kv[0], len(order)), kv[0])))
        states.append(State(time, ordered))
    return states


def blocks(
    phrases: Sequence[LrcPhrase],
    cast: Sequence[CastMember],
    section_start: float = 0.0,
    group_ms: float = GROUP_MS,
    min_state_ms: float = MIN_STATE_MS,
) -> list[State]:
    """Steps 4-6: the states written to the file, each marked with whether it rewrites the names."""
    kept: list[State] = []
    for s in raw_states(phrases, cast, section_start, group_ms):
        if not s.active:  # silence: no block, and it does not change the state
            continue
        if s.duration <= min_state_ms / 1000:  # too short: omitted, the previous block stays
            continue
        if kept and _same(kept[-1], s):  # nothing changed (e.g. after an omitted state)
            continue
        s.names = not kept or set(kept[-1].active) != set(s.active)
        kept.append(s)
    return kept


def _same(a: State, b: State) -> bool:
    return a.active.keys() == b.active.keys() and all(a.active[k] is b.active[k] for k in a.active)


def timestamp(seconds: float) -> str:
    """[m:ss.mmm], rounded to the millisecond first."""
    ms = round(seconds * 1000)
    minutes, ms = divmod(ms, 60_000)
    return f"[{minutes}:{ms // 1000:02d}.{ms % 1000:03d}]"


def render_lrc(
    phrases: Sequence[LrcPhrase],
    cast: Sequence[CastMember],
    languages: Sequence[str],
    section_start: float = 0.0,
    group_ms: float = GROUP_MS,
    min_state_ms: float = MIN_STATE_MS,
) -> str:
    """The .lrc text of one section (steps 1-8)."""
    labels = {c.id: c.lrc_label for c in cast}
    lines: list[str] = []
    for s in blocks(phrases, cast, section_start, group_ms, min_state_ms):
        ts = timestamp(s.time)
        for char, phrase in s.active.items():
            if s.names:
                lines.append(f"{ts}{labels.get(char, char.upper())}:")
            for lang in languages:
                lines.append(f"{ts}{phrase.text.get(lang) or SILENT}")
    return "\n".join(lines) + "\n" if lines else ""
