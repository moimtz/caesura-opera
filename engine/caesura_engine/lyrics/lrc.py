"""Phrases of one section -> blocks -> LRC text, as specified in shared/contracts/lrc.md."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field

SILENT = "-"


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


def _events(phrases: Sequence[LrcPhrase], section_start: float) -> list[tuple[float, int, LrcPhrase]]:
    events: list[tuple[float, int, LrcPhrase]] = []
    for p in phrases:
        if p.end <= p.start:
            continue
        start = max(p.start, section_start) - section_start
        end = max(p.end, section_start) - section_start
        events.append((start, 0, p))  # 0: start goes before end at the same time
        events.append((end, 1, p))
    events.sort(key=lambda e: (e[0], e[1]))
    return events


def _in_cast_order(active: Mapping[str, LrcPhrase], order: Mapping[str, int]) -> dict[str, LrcPhrase]:
    return dict(sorted(active.items(), key=lambda kv: (order.get(kv[0], len(order)), kv[0])))


def build_states(
    phrases: Sequence[LrcPhrase],
    cast: Sequence[CastMember],
    section_start: float = 0.0,
    group_ms: float = 300,
    merge_ms: float = 50,
) -> list[State]:
    """Steps 1-5 of the contract: the snapshots of active phrases."""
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
        if not active:
            continue
        if states and time - states[-1].time < merge_ms / 1000:
            states[-1].active = _in_cast_order({**states[-1].active, **active}, order)
        else:
            states.append(State(time, _in_cast_order(active, order)))
    return states


def voice_groups(states: Sequence[State], cast: Sequence[CastMember]) -> list[tuple[list[str], list[State]]]:
    """Step 6: states gathered in groups of voices; a new group opens when a character outside it sings."""
    order = {c.id: i for i, c in enumerate(cast)}
    groups: list[tuple[list[str], list[State]]] = []
    for s in states:
        if groups and set(s.active) <= set(groups[-1][0]):
            groups[-1][1].append(s)
        else:
            groups.append((list(_in_cast_order(s.active, order)), [s]))
    return groups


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
    group_ms: float = 300,
    merge_ms: float = 50,
) -> str:
    """The .lrc text of one section (steps 1-9)."""
    labels = {c.id: c.lrc_label for c in cast}
    lines: list[str] = []
    for members, states in voice_groups(build_states(phrases, cast, section_start, group_ms, merge_ms), cast):
        solo = len(members) == 1
        for i, s in enumerate(states):
            ts = timestamp(s.time)
            for char in members:
                if not solo or i == 0:
                    lines.append(f"{ts}{labels.get(char, char.upper())}:")
                phrase = s.active.get(char)
                for lang in languages:
                    text = phrase.text.get(lang) if phrase else None
                    lines.append(f"{ts}{text or SILENT}")
    return "\n".join(lines) + "\n" if lines else ""
