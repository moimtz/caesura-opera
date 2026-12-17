"""score_structure: the work's structure read from its full score, as a musician would read the front matter:
the title page (title, composer), the cast list, and the table of contents (acts, numbers, sections with kind,
singers, incipit, translation and page). Music pages are recognised by their staves and skipped."""

from __future__ import annotations

import difflib
import re
from typing import Any

from PIL import Image

from caesura_analysis.score import languages, ocr, pages, toc
from caesura_analysis.score.toc import Entry, fold

FRONT_PAGES = 40  # the table of contents is near the start (German and Italian editions)...
BACK_PAGES = 12  # ...or at the end (some Ricordi editions)
_CAST_HEAD = re.compile(r"^(personaggi|personen|personnages|characters|dramatis|interlocutori)\b", re.IGNORECASE)
_CAST_STOP = re.compile(r"^(la scena|die handlung|the scene|l'azione|besetzung|scena|ort)\b", re.IGNORECASE)


def _rows_of(pdf: str, page: int) -> tuple[list[toc.Row], int]:
    ws = ocr.words(pdf, page, languages.page_codes(languages.sung()))
    width = Image.open(pages.render(pdf, page)).width
    return toc.reading_order(ws, width), width


def _toc_score(rows: list[toc.Row]) -> int:
    """How much a page looks like a table of contents: numbered entries and page numbers."""
    score = 0
    for r in rows:
        t = r.text
        if re.match(r"^\s*[NK]\s*[°ºo'’!?:\.*,]?\s*\d", t):
            score += 2
        if re.search(r"\d{1,3}\W*$", t) and len(t) > 8:
            score += 1
        if re.search(r"\b(atto|acte?|akt|register|indice|inhalt|table|contents)\b", t, re.IGNORECASE):
            score += 3
    return score


def text_pages(pdf: str) -> list[int]:
    n = pages.page_count(pdf)
    candidates = list(range(min(FRONT_PAGES, n))) + list(range(max(FRONT_PAGES, n - BACK_PAGES), n))
    return [p for p in candidates if not pages.is_music(pdf, p)]


def find_toc(pdf: str, text: list[int]) -> list[int]:
    scored = [(p, _toc_score(_rows_of(pdf, p)[0])) for p in text]
    good = [p for p, s in scored if s >= 25]
    if not good:
        return []
    # the run of consecutive pages around the best one
    best = max(good, key=lambda p: dict(scored)[p])
    run = [best]
    while run[0] - 1 in good:
        run.insert(0, run[0] - 1)
    while run[-1] + 1 in good:
        run.append(run[-1] + 1)
    return run


def _expand(name: str) -> str:
    """'D. Anna' -> 'Donna Anna', 'D. Giovanni' -> 'Don Giovanni' (Italian)."""
    m = re.match(r"^D\.\s*(\w+)", name)
    if m:
        rest = name[m.start(1):]
        return ("Donna " if m.group(1).lower().endswith("a") else "Don ") + rest
    return name


def find_cast(pdf: str, text: list[int]) -> list[dict[str, str]]:
    for p in text:
        rows, _ = _rows_of(pdf, p)
        heads = [i for i, r in enumerate(rows) if _CAST_HEAD.match(r.text.strip())]
        if not heads:
            continue
        cast = []
        for r in rows[heads[0] + 1:]:
            line = r.text.strip()
            if not line or _CAST_STOP.match(line):
                break
            m = re.match(r"^((?:D\.\s*)?[A-ZÀ-Ý][\wÀ-ÿ'’]*(?:\s+[A-ZÀ-Ý][\wÀ-ÿ'’]*)?)\s*[,\.]", line)
            if not m:
                continue
            printed = m.group(1).strip()
            if fold(printed).startswith(("coro", "chor", "suonatori", "e di")):
                if fold(printed).startswith(("coro", "chor")):
                    cast.append({"name": "Coro", "lrc_label": "CORO", "printed": printed})
                continue
            if any(c["printed"] == printed for c in cast):
                continue
            cast.append({"name": _expand(printed), "lrc_label": printed.upper(), "printed": printed})
        if cast:
            return cast
    return []


def match_singers(printed: str | None, cast: list[dict[str, str]]) -> list[str]:
    """'Lep.' -> ['Leporello'], 'D.Elw:' -> ['Donna Elvira'] (prefix and spelling tolerant)."""
    if not printed or not cast:
        return []
    want = re.sub(r"[^a-z ]", "", fold(re.sub(r"^D\.?\s*", "", printed.strip())))
    best, best_score = None, 0.0
    for c in cast:
        name = re.sub(r"[^a-z ]", "", fold(re.sub(r"^D\.?\s*", "", c["printed"])))
        score = 1.0 if name.startswith(want) and want else difflib.SequenceMatcher(None, want, name[: len(want)]).ratio()
        if score > best_score:
            best, best_score = c["name"], score
    return [best] if best and best_score >= 0.6 else []


def find_title(pdf: str, text: list[int]) -> dict[str, str]:
    """Title (the tallest words of the first text pages) and the composer as printed."""
    title, composer = "", ""
    for p in text[:4]:
        ws = ocr.words(pdf, p, languages.page_codes(languages.sung()))
        if not ws:
            continue
        rows = toc._rows(ws)
        tall = max(rows, key=lambda r: sum(w.height for w in r) / len(r))
        line = " ".join(w.text for w in tall).strip(" .")
        m = re.match(r"^([A-ZÀ-Ý]+)['’]S$", line.split()[0]) if line.split() else None
        if m and not composer:
            composer = m.group(1).title()
        if not title and len(line) > 3:
            title = line
        flat = " ".join(w.text for w in ws)
        m = re.search(r"Musica\s+(?:è\s+)?del?l?\s+(?:Sig\.?\s+|Signor\s+)?([A-Z][\w]+(?:\s+[A-Z][\w]+)*)", flat)
        if m and not composer:
            composer = m.group(1)
    title = re.sub(r"^[A-ZÀ-Ý]+['’]S\s+", "", title).strip(" .")
    return {"title": title.title() if title.isupper() else title, "composer": composer}


def run(pdf: str) -> dict[str, Any]:
    text = text_pages(pdf)
    toc_pages = find_toc(pdf, text)
    entries: list[Entry] = toc.parse([_rows_of(pdf, p) for p in toc_pages]) if toc_pages else []
    cast = find_cast(pdf, text)
    first_music = next((p for p in range(pages.page_count(pdf)) if pages.is_music(pdf, p)), None)
    first_page = next((e.page for e in entries if e.page), None)
    offset = (first_music - first_page + 1) if first_music is not None and first_page else None
    acts: dict[int, list[dict[str, Any]]] = {}
    for e in entries:
        numbers = acts.setdefault(e.act, [])
        if not numbers or numbers[-1]["label"] != e.number or e.number is None:
            numbers.append({"label": e.number, "heading": e.heading, "sections": []})
        numbers[-1]["sections"].append({
            "kind": e.kind,
            "incipit": e.incipit,
            "tempo_marking": e.tempo,
            "characters": match_singers(e.singers, cast),
            "translation": e.translation,
            "printed_page": e.page,
            "pdf_page": (e.page + offset) if e.page and offset is not None else None,
            "confidence": round(min(1.0, e.conf / 100), 2),
        })
    return {
        "work": find_title(pdf, text),
        "cast": cast,
        "toc_pages": [p + 1 for p in toc_pages],
        "acts": [{"index": i, "numbers": acts[i]} for i in sorted(acts)],
    }
