"""Cuts from an Audacity label file (File > Export > Labels): one line per label, "start<TAB>end<TAB>text".

- A label whose text is an act heading ("Atto II", "Act 2") starts that act at its time; it is not a section.
- A region label (end > start) is one section from start to end.
- A point label (end == start) starts a section that ends at the next label (or at the end of the audio).
- The text is the section's title, kept as a manual title: "IV. Madamina, il catalogo è questo - Aria di
  Leporello". Its Roman prefix ("IV", "Xb") groups consecutive sections into one number; without a prefix the
  section is a number of its own.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from caesura_engine.project.store import value

_ACT = re.compile(r"^(?:atto|act|akt|acte|acto)\s+([IVXLC]+|\d+)$", re.IGNORECASE)
_NUMBER = re.compile(r"^([IVXLC]+[a-z]?)\.\s+(.+)$")
_ROMAN = {"I": 1, "V": 5, "X": 10, "L": 50, "C": 100}


def _from_roman(text: str) -> int:
    if text.isdigit():
        return int(text)
    total = 0
    for i, ch in enumerate(text.upper()):
        v = _ROMAN[ch]
        nxt = _ROMAN[text.upper()[i + 1]] if i + 1 < len(text) else 0
        total += -v if v < nxt else v
    return total


@dataclass
class Label:
    start: float
    end: float
    text: str


def read_labels(path: Path) -> list[Label]:
    labels = []
    for line in path.read_text(encoding="utf-8-sig").splitlines():
        if not line.strip() or line.startswith("\\"):  # "\" lines are the frequency range of spectral labels
            continue
        parts = line.split("\t")
        start = float(parts[0].replace(",", "."))
        end = float(parts[1].replace(",", ".")) if len(parts) > 1 and parts[1] else start
        labels.append(Label(start, end, parts[2].strip() if len(parts) > 2 else ""))
    labels.sort(key=lambda lb: lb.start)
    return labels


def acts_from_labels(labels: list[Label], audio_end: float) -> list[dict[str, Any]]:
    """The project's `acts` built from the labels (every value with source 'manual')."""
    acts: list[dict[str, Any]] = []
    act_index = 1
    sections: list[tuple[int, Label]] = []
    for i, lb in enumerate(labels):
        m = _ACT.match(lb.text)
        if m:
            act_index = _from_roman(m.group(1))
            continue
        end = lb.end
        if end <= lb.start:
            later = [x.start for x in labels[i + 1:] if x.start > lb.start]
            end = later[0] if later else audio_end
        sections.append((act_index, Label(lb.start, end, lb.text)))

    for n, (act_i, lb) in enumerate(sections):
        act = next((a for a in acts if a["index"] == act_i), None)
        if act is None:
            act = {"id": f"a{act_i}", "index": act_i, "numbers": []}
            acts.append(act)
        m = _NUMBER.match(lb.text)
        label, rest = (m.group(1), m.group(2)) if m else (None, lb.text)
        incipit = rest.rsplit(" - ", 1)[0] if " - " in rest else rest
        numbers = act["numbers"]
        if not (label and numbers and numbers[-1]["label"]["value"] == label):
            numbers.append({"id": f"a{act_i}-n{len(numbers) + 1}", "label": value(label, "manual", 1), "sections": []})
        numbers[-1]["sections"].append({
            "id": f"s{n + 1}",
            "kind": value("other", "default"),
            "incipit": value(incipit, "manual", 1),
            "start": value(round(lb.start, 6), "manual", 1),
            "end": value(round(lb.end, 6), "manual", 1),
            "title": value(lb.text, "manual", 1),
        })
    acts.sort(key=lambda a: a["index"])
    return acts
