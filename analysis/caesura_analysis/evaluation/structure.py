"""How well the structure read from a score matches an opera cut by hand: each reference section is looked for
among the score's sections by its incipit (accents, case and punctuation ignored)."""

from __future__ import annotations

import difflib
import re
import unicodedata
from typing import Any


def _norm(text: str) -> str:
    plain = "".join(c for c in unicodedata.normalize("NFKD", text) if not unicodedata.combining(c)).lower()
    return re.sub(r"[^a-z ]+", "", plain).strip()


def reference_incipit(title: str) -> tuple[str | None, str]:
    """'IV. Madamina, il catalogo è questo - Aria di Leporello' -> ('IV', 'madamina il catalogo e questo')."""
    m = re.match(r"^([IVXLC]+[a-c]?)\.\s+(.*)$", title)
    number, rest = (m.group(1), m.group(2)) if m else (None, title)
    rest = rest.rsplit(" - ", 1)[0] if " - " in rest else rest
    return number, _norm(rest)


def compare(structure: dict[str, Any], ref: dict[str, Any], threshold: float = 0.75) -> dict[str, Any]:
    score_sections = [(n["label"], _norm(s["incipit"]), s) for a in structure["acts"] for n in a["numbers"]
                      for s in n["sections"]]
    found, same_number, missing = 0, 0, []
    for sec in ref["sections"]:
        number, incipit = reference_incipit(sec["title"])
        if not incipit:
            continue
        best = max(score_sections, key=lambda x: difflib.SequenceMatcher(None, incipit, x[1]).ratio(), default=None)
        ratio = difflib.SequenceMatcher(None, incipit, best[1]).ratio() if best else 0
        if ratio >= threshold:
            found += 1
            same_number += int(best[0] == number)
        else:
            missing.append(sec["title"])
    total = sum(1 for s in ref["sections"] if reference_incipit(s["title"])[1])
    return {"reference_sections": total, "score_sections": len(score_sections), "found": found,
            "found_share": found / total if total else 0.0, "same_number": same_number, "missing": missing}
