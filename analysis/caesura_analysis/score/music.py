"""Reading the music pages of a full score, as a musician turns them: on each page the headings ("N° 2.
Introduzione", "BALLATA - Duca", "ATTO SECONDO"), the tempo markings, the labels of the staves (characters in
capitals, instruments) and the sung text under the vocal staves. The first line of text under a staff is the
original language; the lines under it are translations. A score needs no table of contents to be read this way.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from statistics import median

from caesura_analysis.score import ocr, pages
from caesura_analysis.score.ocr import Word
from caesura_analysis.score.toc import _ACT_WORDS, _NUMBER, fold, kind_of, roman

TEMPO_WORDS = {"allegro", "allegretto", "andante", "andantino", "adagio", "largo", "larghetto", "lento", "presto",
               "prestissimo", "moderato", "maestoso", "vivace", "vivo", "grave", "sostenuto", "mosso", "assai",
               "cantabile", "agitato", "tempo", "minuetto", "menuetto", "allo", "andte", "recitativo"}
DIRECTIONS = {"sempre", "staccato", "legato", "dolce", "dolciss", "cresc", "crescendo", "dim", "diminuendo", "rit",
              "ritard", "ritenuto", "rall", "pizz", "arco", "con", "senza", "sord", "sordina", "eleganza", "espress",
              "espressione", "marcato", "tutti", "solo", "unis", "div", "smorz", "morendo", "pp", "ppp", "p", "mf", "f",
              "ff", "fff", "sf", "sfz", "fp", "a", "tempo", "col", "canto", "voce", "brillante", "string", "piu",
              "più", "meno", "poco", "molto"}
ITALIAN = {"il", "la", "le", "lo", "gli", "di", "che", "e", "è", "non", "mi", "ti", "si", "per", "un", "una", "del",
           "della", "mio", "mia", "me", "te", "ah", "o", "ch'", "chi", "con", "al", "alla", "ma", "se", "ho", "ha",
           "sono", "son", "qui", "qua", "già", "più", "cor", "core", "amor"}
GERMAN = {"der", "die", "das", "und", "ich", "nicht", "mein", "dein", "ist", "zu", "ein", "eine", "mir", "dir",
          "mich", "dich", "wie", "was", "so", "nur", "du", "er", "sie", "wir", "ihr", "auf", "mit", "von"}


INSTRUMENTAL = ("overture", "prelude")


@dataclass
class TextLine:
    text: str  # syllables joined into words
    staff: int  # index of the staff above it
    top: int
    language: str  # "it", "de" or "?"
    translation: bool = False  # not the first line under its staff


@dataclass
class PageReading:
    page: int  # 0-based PDF page
    number: str | None = None  # printed page number
    headings: list[tuple[int, str]] = field(default_factory=list)  # (y, text)
    tempos: list[tuple[int, int, str]] = field(default_factory=list)  # (system staff index, y, text)
    labels: list[tuple[int, str]] = field(default_factory=list)  # (staff index, label)
    lyrics: list[TextLine] = field(default_factory=list)
    staves: int = 0


def join_syllables(text: str) -> str:
    """'Que - sta o quel - - la per me pa-ri' -> 'Questa o quella per me pari'; some editions separate syllables
    with dots: 'far..fal lo.ne' -> 'farfallone'."""
    text = re.sub(r"(?<=[a-zàèéìòù])\s*\.{1,3}\s*(?=[a-zàèéìòù])", "-", text)  # a dot between lower-case letters
    text = re.sub(r"\s*[-–—_]+\s*", "-", text)
    text = re.sub(r"(\w)-+(\w)", r"\1\2", text)
    text = re.sub(r"-+", " ", text)
    return re.sub(r"\s{2,}", " ", text).strip()


def language(text: str) -> str:
    words = re.findall(r"[a-zàèéìòù']+", text.lower())
    it = sum(w in ITALIAN for w in words)
    de = sum(w in GERMAN for w in words)
    if it == de:
        return "?"
    return "it" if it > de else "de"


def _looks_sung(row: list[Word]) -> bool:
    """A row of sung text: several syllables of real words (common words of the language, or syllables joined by
    hyphens), not a stage direction in brackets, a tempo or a performance direction."""
    text = " ".join(w.text for w in row)
    if text.lstrip()[:1] in "({[" or len(row) < 3:
        return False
    first = fold(text).split()
    if first and first[0].strip(".,:;") in TEMPO_WORDS:
        return False
    joined = join_syllables(text).lower()
    words = re.findall(r"[a-zàèéìòùäöüß']{2,}", joined)
    known = sum(w in ITALIAN or w in GERMAN for w in words)
    hyphens = len(re.findall(r"\w\s*-\s*\w", text))
    vowels = sum(1 for w in words if re.search(r"[aeiouàèéìòù]", w))
    if not words or vowels / len(words) < 0.8 or (known == 0 and hyphens == 0) or len(words) < 2:
        return False
    tokens = [re.sub(r"[^\wàèéìòù']", "", w.text.lower()) for w in row]
    tokens = [t for t in tokens if t]
    if not tokens:
        return False
    directions = sum(t in DIRECTIONS for t in tokens) / len(tokens)
    letters = sum(c.isalpha() for c in text) / max(1, len(text.replace(" ", "")))
    return directions < 0.4 and letters > 0.6 and median(w.conf for w in row) > 45


def read_page(pdf: str, page: int, words: list[Word] | None = None) -> PageReading:
    """What a page says, from its map (score/layout.py): headings, tempos, staff labels and sung lines."""
    from caesura_analysis.score import layout

    return reading_of(layout.build(pdf, page, words=words, notes=False))


def reading_of(pm) -> PageReading:
    """A page reading from its map."""
    page = pm.page
    reading = PageReading(page, number=pm.number, staves=len(pm.staves))
    for t in pm.texts:
        top = t.box[1]
        if t.role == "heading":
            reading.headings.append((top, t.text))
        elif t.role == "tempo" and t.zone in ("top", "above_system"):
            # a tempo marking above a system (the ones over the strings repeat it)
            reading.tempos.append((t.staff if t.staff is not None else -1, top, t.text))
        elif t.role in ("lyric", "translation") and t.staff is not None:
            joined = join_syllables(t.text)
            reading.lyrics.append(TextLine(joined, t.staff, top, language(joined), translation=t.role == "translation"))
    reading.labels = [(s.index, s.label) for s in pm.staves if s.label]
    return reading


def _map_page(job: tuple[str, int]):
    from caesura_analysis.score import layout

    return layout.build(job[0], job[1], notes=False)


def read_score(pdf: str, chosen: list[int], workers: int | None = None) -> list[PageReading]:
    """Many pages, mapped in parallel and then understood in order (see layout.in_order)."""
    import os
    from concurrent.futures import ProcessPoolExecutor

    from caesura_analysis.score import layout

    with ProcessPoolExecutor(workers or max(1, (os.cpu_count() or 2) - 1)) as pool:
        maps = list(pool.map(_map_page, [(pdf, p) for p in chosen], chunksize=4))
    layout.in_order(maps)
    return [reading_of(m) for m in maps]


def label_of(reading: PageReading, staff: int) -> str | None:
    for i, label in reading.labels:
        if i == staff:
            return label
    return None


# ------------------------------------------------------------------------------------------------ the whole work

@dataclass
class Event:
    page: int
    y: int
    kind: str  # "act" | "number" | "section" | "tempo"
    text: str


def events(readings: list[PageReading]) -> list[Event]:
    out = []
    for r in readings:
        for y, text in r.headings:
            low = fold(text)
            if re.match(r"^(atto|act|akt)\b", low):
                out.append(Event(r.page, y, "act", text))
            elif _NUMBER.match(text):
                out.append(Event(r.page, y, "number", text))
            elif kind_of(text):
                out.append(Event(r.page, y, "section", text))
        for staff, y, text in r.tempos:
            out.append(Event(r.page, y, "tempo", text))
    out.sort(key=lambda e: (e.page, e.y))
    # a tempo is an event only when it changes: the same words again (metronome marks aside) are not new
    merged: list[Event] = []
    last_tempo = ""
    for e in out:
        if e.kind == "tempo":
            key = re.sub(r"[^a-z ]", "", fold(e.text)).strip()
            if key == last_tempo or (merged and merged[-1].page == e.page and merged[-1].kind in ("number", "section")):
                continue
            last_tempo = key
        elif e.kind in ("number", "act"):
            last_tempo = ""
        merged.append(e)
    return merged


def first_lyrics(readings: list[PageReading], start: tuple[int, int], end: tuple[int, int] | None,
                 language_wanted: str = "it", words: int = 8) -> tuple[str, str | None]:
    """The first sung line (in the wanted language when there is a choice) between `start` and `end` (page, y),
    and the label of its staff (the singer)."""
    for r in readings:
        if r.page < start[0]:
            continue
        if end is not None and r.page > end[0]:
            break
        lines = [ln for ln in r.lyrics if not ln.translation
                 and (r.page, ln.top) > start and (end is None or (r.page, ln.top) < end)]
        for ln in sorted(lines, key=lambda ln: ln.top):
            if ln.language in (language_wanted, "?") and len(ln.text.split()) >= 2:
                return " ".join(ln.text.split()[:words]), label_of(r, ln.staff)
    return "", None


def structure(readings: list[PageReading], language_wanted: str = "it") -> list[dict]:
    """Sections of the work from the events of the pages: a number heading starts a number; a kind heading
    ("BALLATA", "Recitativo") or a new tempo inside a number starts a section."""
    readings = sorted(readings, key=lambda r: r.page)
    out: list[dict] = []
    act, number, number_kind = 1, None, None
    last_value = 0
    instrumental = False
    evs = events(readings)
    for k, e in enumerate(evs):
        nxt = (evs[k + 1].page, evs[k + 1].y) if k + 1 < len(evs) else None
        if e.kind == "act":
            m = re.search(r"(primo|secondo|terzo|quarto|[ivx]+|\d)", fold(e.text))
            act = _ACT_WORDS.get(m.group(1), act + 1) if m else act + 1
            continue
        if number is None and e.kind != "number" and last_value == 0 and out:
            pass
        if e.kind == "number":
            m = _NUMBER.match(e.text)
            digits = re.sub(r"[iIlL!|]", "1", m.group(1))
            if not digits.isdigit():
                continue
            from caesura_analysis.score.toc import _expected_number

            value = _expected_number(digits, last_value)
            # only the next number (or the same one again, with a letter) is believed: "No!" in the sung text is not
            if value not in (last_value + 1, last_value + 2) or not kind_of(e.text[m.end():]):
                continue
            last_value = value
            number = roman(value) + (m.group(2) or "").lower()
            rest = e.text[m.end():]
            number_kind = kind_of(rest)
            kind = number_kind if number_kind not in ("introduzione", "finale") else "movement"
        elif e.kind == "section":
            kind = kind_of(e.text) or "other"
            if kind in ("introduzione", "finale"):
                number_kind, kind = kind, "movement"
        else:  # a new tempo: a new section only inside an introduzione, scena or finale
            if number_kind not in ("introduzione", "finale", "scena", None):
                continue
            kind = "movement"
        if e.kind != "tempo":
            instrumental = kind in INSTRUMENTAL
        if instrumental:  # nobody sings until the next heading
            incipit, singer = "", None
            if e.kind == "tempo":
                continue
        else:
            incipit, singer = first_lyrics(readings, (e.page, e.y), nxt, language_wanted)
        tempo = e.text if e.kind == "tempo" else None
        if out and incipit and out[-1]["incipit"] == incipit:
            continue  # two events before the same sung line: one section
        out.append({"act": act, "number": number, "kind": kind, "heading": e.text, "incipit": incipit,
                    "singer": singer, "tempo_marking": tempo, "pdf_page": e.page + 1})
    return out
