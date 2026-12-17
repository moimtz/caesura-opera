"""From the chosen cuts and the score to sections with a name: act, number, kind, first phrase, tempo, singers."""

from __future__ import annotations

import re
from collections import Counter
from difflib import SequenceMatcher
from typing import Any

from caesura_analysis.score import wording
from caesura_analysis.score.toc import fold
from caesura_analysis.tasks.score_cuts import follow, known
from caesura_analysis.tasks.score_cuts.chooser import Cut
from caesura_analysis.tasks.score_cuts.events import Event, Score, Sung
from caesura_analysis.tasks.score_cuts.join import bar_times

SOLO = {"aria", "cavatina", "cabaletta", "canzonetta", "ballata", "romanza", "arioso"}
PIECES = {"introduzione", "finale", "scena", None}
NOT_NAMES = re.compile(r"^(tutti|soli|solo|coro|cori|chor|banda|interna|scena|scene|atto|statua|viol\w*|corn\w*|clar\w*)\b",
                       re.IGNORECASE)


def cast_of(score: Score) -> list[str]:
    """The characters: the score's own list, or the labels printed in full at least twice ("RIGOLETTO" -> "Rigoletto"). A
    name much like a more frequent one is the same, read badly ("Schiccri" -> "Schicchi")."""
    if score.cast:
        return list(score.cast)
    listed = known.cast(score.parts)
    if len(listed) >= 3:
        return listed
    found: Counter[str] = Counter()
    for s in score.sung:
        for word in _names(s.singer):
            if len(word) >= 4 and word.isupper():
                found[word] += 1
    names: list[str] = []
    for w, n in found.most_common():
        if n >= 2 and not NOT_NAMES.match(w) and not any(_same_name(w, other) for other in names):
            names.append(w)
    return [w.title() for w in names]


def _same_name(a: str, b: str) -> bool:
    """Whether two labels are one name: its beginning, or a letter or two read badly."""
    a, b = fold(a), fold(b)
    short, long = sorted((a, b), key=len)
    if len(short) >= 4 and long.startswith(short):
        return True
    return SequenceMatcher(None, a, b, autojunk=False).ratio() >= (0.75 if a[0] == b[0] else 0.85)


def _names(label: str | None) -> list[str]:
    """The names in a label; an edition in two languages prints them twice: "FIGARO FIGARO"."""
    return list(dict.fromkeys(re.findall(r"[A-ZÀ-Ý][A-Za-zÀ-ÿ]+", label or "")))


def singer_of(label: str | None, cast: list[str]) -> str | None:
    """The character a label stands for: "RIGOLETTO", "Rig.", "R."."""
    plain = re.sub(r"[^a-z]", "", fold(label or ""))
    if not plain:
        return None
    for c in cast:
        own = re.sub(r"[^a-z ]", "", fold(c))
        short = re.sub(r"^(donna|don) ", "d", own)  # "D. Anna"
        if any(x.replace(" ", "").startswith(plain) or len(x) >= 4 and plain.startswith(x.replace(" ", ""))
               for x in (own, short, own.split(" ")[-1])):
            return c
    return None


def clean_incipit(text: str, words: int = 8) -> str:
    """The first phrase, as a title begins: up to its stop, or a few words."""
    text = re.sub(r"[()\[\]{}<>|/\\_=*+~^\"“”„«»•·]", " ", text)  # nothing that is sung
    text = re.sub(r"\s*[-–—]+(?=\s|$)|(?<=\s)[-–—]+", " ", text)  # what joined two syllables
    text = re.sub(r"\.{2,}(?=\s*[a-zà-ÿ])", " ", text)  # the dots of a held syllable
    text = re.sub(r"([!?.,;:])(?:\s*[.,;:])+", r"\1", text)
    text = re.sub(r"^[^A-Za-zÀ-ÿ]+", "", re.sub(r"\s+", " ", text)).strip()
    text = re.sub(r"\s+([,.;:!?])", r"\1", text)
    text = re.sub(r"([,;])(?=[A-Za-zÀ-ÿ0])", r"\1 ", text)
    text = re.sub(r"(?<= )0(?= )", "o", text)
    stop = re.search(r"(?<=[a-zàèéìòù])\s*([!?]|\.{2,}|[.;:])", text)
    if stop and len(text[:stop.start()].split()) >= 2:
        text = text[:stop.start()] + (stop.group(1) if stop.group(1) in "!?" else "")
    text = " ".join(text.split()[:words]).rstrip(" ,;:-.")
    return text[:1].upper() + text[1:]


SUNG = 0.15  # a line that reads less like sung text than this is a name or a stage direction
TRIED = 6  # lines


def first_words(lines: list[Sung], language: str, names: frozenset[str]) -> str:
    """What is sung first: the first line that is sung, without the names printed in it and with its words apart."""
    own = [s for s in lines if s.language in (language, "?") and s.words >= 2] or lines
    for s in own[:TRIED]:
        text = wording.mend(wording.without_labels(s.text, names, language), language, names)
        if wording.sung(text, names, language) >= SUNG:
            return text
    return own[0].text if own else ""


SHORT_TEMPOS = ((r"^all[°º'’o]*\.?\s*(?=[a-z]|$)", "allegro "), (r"^and(?:te|[°º'’]*e|[°º'’.])\s*(?=[a-z]|$)", "andante "),
                (r"\bme[mn]uetto\b", "minuetto"), (r"\bmod(?:to|\.)(?=\s|$)", "moderato"))


def tidy_tempo(text: str | None) -> str | None:
    """A tempo as a title writes it: "All°assai" -> "Allegro assai", "And'e maestoso, 3/4" -> "Andante maestoso"."""
    text = re.sub(r"[(\[].*$|[♩♪=\d/].*$", "", (text or "").strip()).lower()
    for pattern, full in SHORT_TEMPOS:
        if not re.match(r"^(allegr|andant)", text) or not pattern.startswith("^"):
            text = re.sub(pattern, full, text)
    text = re.sub(r"[^a-zà-ÿ' ]", " ", text)
    text = re.sub(r"\s+", " ", text).strip()
    words = text.split()
    while len(words) > 1 and len(words[-1]) <= 2:  # what was left of the metronome: "Andante sostenuto j"
        words.pop()
    return " ".join(words).capitalize() if words and len(words[0]) > 2 else None


def sections(score: Score, w: follow.Walk, cuts: list[Cut], duration: float, language: str = "it") -> dict[str, Any]:
    """{"acts": [{"index", "numbers": [{"label", "heading", "sections": [...]}]}], "cast": [names]}"""
    count = len(score.bars)
    starts = bar_times(w, count)
    cast = cast_of(score)
    names = wording.names_of(cast)
    opening = [e for e in score.events if starts[e.bar] <= 4.0]
    parts: list[tuple[float, float, int, list[Event], list]] = [(0.0, 1.0, 0, opening, [])]
    parts += [(c.time, c.sure, c.place.bar, c.place.events, c.why) for c in cuts if c.time > 2.0]
    acts: list[dict[str, Any]] = []
    act, number, heading, number_kind = 1, None, None, None
    for k, (t, sure, bar, own, why) in enumerate(parts):
        end = parts[k + 1][0] if k + 1 < len(parts) else duration
        until = parts[k + 1][2] if k + 1 < len(parts) else count
        new_number = False
        for e in sorted(own, key=lambda e: e.bar):
            if e.kind == "act" and e.value:
                act = max(act, int(e.value))
            elif e.kind == "number" and e.value != number:
                number, heading, number_kind, new_number = e.value, e.text, e.section_kind, True
        entry = next((e.entry for e in own if e.kind == "contents" and e.entry), None)
        if entry is not None and entry.number:
            if entry.number != number:
                number, heading, number_kind, new_number = entry.number, None, entry.kind, True
            act = max(act, entry.act)
        title = next((e for e in own if e.kind == "heading" and e.section_kind), None)
        tempo = next((e.text for e in own if e.kind == "tempo" and not re.match(r"re[ck]it", fold(e.text))), None)
        dry = bool(score.secco[min(count - 1, bar + 1)]) or any(e.kind == "tempo" and re.match(r"re[ck]it", fold(e.text)) for e in own)
        kind = _kind(entry.kind if entry else None, title.section_kind if title else None, dry, new_number, number_kind)
        lines = [s for s in score.sung if bar - 1 <= s.bar < max(until, bar + 1)]
        words = clean_incipit(known.spelt(entry.incipit if entry and entry.incipit else first_words(lines, language, names), score.parts))
        singers = Counter(filter(None, (singer_of(s.singer, cast) for s in lines)))
        named = entry.singers if entry and entry.singers else [singers.most_common(1)[0][0]] if singers else []
        section = {
            "kind": kind, "incipit": "" if kind in ("overture", "prelude") else words,
            "tempo_marking": tidy_tempo(entry.tempo if entry and entry.tempo else tempo),
            "singers": named if kind in SOLO else [],
            "start": round(t, 3), "end": round(end, 3), "confidence": round(float(min(1.0, sure)), 2),
            "page": score.bars[bar].page + 1, "system": score.bars[bar].system + 1,
            "why": [{"rule": rule, "share": share} for rule, share in why]}
        if not acts or acts[-1]["index"] != act:
            acts.append({"index": act, "numbers": []})
        numbers = acts[-1]["numbers"]
        if not numbers or numbers[-1]["label"] != number:
            numbers.append({"label": number, "heading": heading, "sections": []})
        numbers[-1]["sections"].append(section)
    return {"acts": acts, "cast": cast}


def _kind(listed: str | None, titled: str | None, dry: bool, new_number: bool, number_kind: str | None) -> str:
    """The kind of a section: what the table of contents says, its own title, how it is written, or its number's.
    The catalogue gives an empty one when its name for the part says none ("No. 5"): it is as if there were none."""
    kind = listed or titled or None
    number_kind = number_kind or None
    if kind is None and new_number and number_kind in ("overture", "prelude"):
        kind = number_kind
    if kind is None and dry:
        kind = "recitativo"
    if kind is None:
        kind = number_kind if new_number and number_kind not in PIECES else "movement"
    return "movement" if kind in ("introduzione", "finale", "scena", None) else kind
