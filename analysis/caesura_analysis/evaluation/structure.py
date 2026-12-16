"""How well the structure read from a score matches an opera cut by hand: each reference section is looked for
among the score's sections by its incipit (accents, case and punctuation ignored)."""

from __future__ import annotations

import difflib
import re
import unicodedata
from typing import Any


def _norm(text: str) -> str:
    """Letters only: accents, case, punctuation and spaces ignored (OCR often splits syllables: 'sia mo')."""
    plain = "".join(c for c in unicodedata.normalize("NFKD", text) if not unicodedata.combining(c)).lower()
    return re.sub(r"[^a-z]+", "", plain)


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
        def similar(candidate: str) -> float:
            # the start of the sung line against the library's incipit (either may be the shorter one)
            n = min(len(incipit), len(candidate) + 2)
            if n < 8:
                n = len(incipit)
            return difflib.SequenceMatcher(None, incipit[:n], candidate[:n]).ratio()

        best = max(score_sections, key=lambda x: similar(x[1]), default=None)
        ratio = similar(best[1]) if best else 0
        if ratio >= threshold:
            found += 1
            same_number += int(best[0] == number)
        else:
            missing.append(sec["title"])
    total = sum(1 for s in ref["sections"] if reference_incipit(s["title"])[1])
    # numbers: the first section of each number of the reference, found with the same number label
    firsts: dict[str, str] = {}
    for sec in ref["sections"]:
        number, incipit = reference_incipit(sec["title"])
        if number and number not in firsts and incipit:
            firsts[number] = incipit
    numbers_found = 0
    for number, incipit in firsts.items():
        same = [x for x in score_sections if x[0] == number]
        title_only = incipit in ("preludio", "overture", "ouverture", "sinfonia") and any(
            x[2].get("kind") in ("prelude", "overture") for x in same)
        def close(c: str) -> bool:
            n = min(len(incipit), len(c) + 2) if min(len(incipit), len(c) + 2) >= 8 else len(incipit)
            return difflib.SequenceMatcher(None, incipit[:n], c[:n]).ratio() >= threshold
        if title_only or any(close(x[1]) for x in same):
            numbers_found += 1
    return {"reference_sections": total, "score_sections": len(score_sections), "found": found,
            "found_share": found / total if total else 0.0, "same_number": same_number,
            "reference_numbers": len(firsts), "numbers_found": numbers_found, "missing": missing}
