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


MAP_VERSION = 1  # raise when layout, symbols or header change what they find


def _map_file(pdf: str, page: int, notes: bool | str):
    level = "notes" if notes is True else notes or "plain"
    return pages.cache_dir() / pages.file_key(pdf) / "maps" / f"v{MAP_VERSION}-{level}-{page:04d}.pkl"


def _map_page(job: tuple[str, int, bool | str]):
    """The map of a page, kept on disk: a full score takes minutes."""
    import pickle

    from caesura_analysis.score import layout

    pdf, page, notes = job
    kept = _map_file(pdf, page, notes)
    if kept.exists():
        return pickle.loads(kept.read_bytes())
    found = layout.build(pdf, page, notes=notes)
    kept.parent.mkdir(parents=True, exist_ok=True)
    kept.write_bytes(pickle.dumps(found))
    return found


def map_pages(pdf: str, chosen: list[int], notes: bool | str = False, workers: int | None = None, progress=None) -> list:
    """The maps of many pages, made in parallel and then understood in order (see layout.in_order)."""
    import os
    from concurrent.futures import ProcessPoolExecutor

    from caesura_analysis.score import layout

    # one thread for each process: the numerical libraries would fight for the processor
    for name in ("OMP_NUM_THREADS", "OPENBLAS_NUM_THREADS", "MKL_NUM_THREADS"):
        os.environ.setdefault(name, "1")
    maps = []
    if all(_map_file(pdf, p, notes).exists() for p in chosen):  # read before: no need of processes
        maps = [_map_page((pdf, p, notes)) for p in chosen]
        layout.in_order(maps)
        return maps
    with ProcessPoolExecutor(workers or max(1, (os.cpu_count() or 2) - 1)) as pool:
        jobs = [(pdf, p, notes) for p in chosen]
        for done, found in enumerate(pool.map(_map_page, jobs, chunksize=1 if notes else 4), 1):
            maps.append(found)
            if progress:
                progress(done, len(jobs))
    layout.in_order(maps)
    return maps


def read_score(pdf: str, chosen: list[int], workers: int | None = None) -> list[PageReading]:
    return [reading_of(m) for m in map_pages(pdf, chosen, workers=workers)]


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
            elif _NUMBER.match(text) or _number_of(text):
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


_BARE_NUMBER = re.compile(r"^\s*(\d{1,2})\s*[.°º]\s*(?=[A-ZÀ-Ý])")  # "10. Cavatina", its "N°" lost


def _number_of(text: str) -> re.Match | None:
    m = _NUMBER.match(text) or _BARE_NUMBER.match(text)
    return m if m and kind_of(text[m.end():]) else None


def number_sequence(texts: list[str]) -> list[int | None]:
    """The value of each number heading, or None when it is not believed. All are decided together: the longest rising
    sequence, with as few gaps as possible, so a number that was missed or misread does not hide the next ones.
    OCR may add a digit: "N°226" can be 26, and "N°411" 11."""
    options: list[list[tuple[int, float]]] = []
    for text in texts:
        m = _number_of(text)
        digits = re.sub(r"[iIlL!|]", "1", m.group(1)) if m else ""
        values: dict[int, float] = {}
        if digits.isdigit():
            # what is added is usually the sign of "N°", before the number: the last digits are the likelier ones
            parts = [(digits, 1.0)] + [(digits[i:], 0.7) for i in range(1, len(digits))] \
                + [(digits[:i], 0.55) for i in range(1, len(digits))]
            for part, trust in parts:
                if 0 < int(part) < 60:
                    values[int(part)] = max(values.get(int(part), 0.0), trust)
        options.append(list(values.items()))
    best: dict[tuple[int, int], tuple[float, tuple[int, int] | None]] = {}
    for i, choices in enumerate(options):
        for value, trust in choices:
            score, before = trust - 0.04 * (value - 1), None
            for (j, earlier), (total, _) in best.items():
                if j < i and earlier <= value:  # the same number again: "N° 8 b"
                    gain = trust - 0.04 * max(0, value - earlier - 1) - (0.3 if earlier == value else 0.0)
                    if total + gain > score:
                        score, before = total + gain, (j, earlier)
            best[(i, value)] = (score, before)
    out: list[int | None] = [None] * len(texts)
    at = max(best, key=lambda k: best[k][0], default=None)
    while at is not None:
        out[at[0]] = at[1]
        at = best[at][1]
    return out


def structure(readings: list[PageReading], language_wanted: str = "it") -> list[dict]:
    """Sections of the work from the events of the pages: a number heading starts a number; a kind heading
    ("BALLATA", "Recitativo") or a new tempo inside a number starts a section."""
    readings = sorted(readings, key=lambda r: r.page)
    first_music = next((r.page for r in readings if r.staves), 0)
    # a table of contents has headings too, but no staves; an act may have a title page of its own
    readings = [r if r.staves else PageReading(r.page, headings=[h for h in r.headings if r.page > first_music and
                                                                 re.match(r"^(atto|act|akt)\b", fold(h[1]))])
                for r in readings]
    out: list[dict] = []
    act, number, number_kind = 1, None, None
    evs = events(readings)
    evs_numbers = [e for e in evs if e.kind == "number"]
    values = dict(zip([id(e) for e in evs_numbers], number_sequence([e.text for e in evs_numbers])))
    instrumental = False
    for k, e in enumerate(evs):
        nxt = (evs[k + 1].page, evs[k + 1].y) if k + 1 < len(evs) else None
        if e.kind == "act":
            m = re.search(r"(primo|secondo|terzo|quarto|[ivx]+|\d)", fold(e.text))
            act = _ACT_WORDS.get(m.group(1), act + 1) if m else act + 1
            continue
        if e.kind == "number":
            value = values.get(id(e))
            if value is None:
                continue
            m = _number_of(e.text)
            letter = m.group(2) if m.re is _NUMBER else None
            number = roman(value) + (letter or "").lower()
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
