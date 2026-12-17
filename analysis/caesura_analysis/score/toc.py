"""The table of contents of a score (Register, Indice, Inhalt...) -> acts, numbers and sections.

A row of the table has, from left to right: a label ("N° 4. Aria di Lep.", "Rec.", "(Andante, 3/4)"), the incipit,
leader dots and the page; the row under it, without a page, is the translation. The page is read in columns, and
the words left of the column of incipits are the label.
"""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass, field
from statistics import median

from caesura_analysis.score.ocr import Word

ROMAN = [(1000, "M"), (900, "CM"), (500, "D"), (400, "CD"), (100, "C"), (90, "XC"), (50, "L"), (40, "XL"),
         (10, "X"), (9, "IX"), (5, "V"), (4, "IV"), (1, "I")]
_NUMBER = re.compile(r"^\s*[NK][o0O]?\s*[^\w\s]?\s*([0-9IiLl!|]{1,3})(?:\s*([abc])(?![a-z]))?[\.°º?\s]*")
_ACT = re.compile(r"\b(ATTO|ACT|AKT|ACTE|ACTO|AUFZUG)\b\s*([A-Z]+|\d+)?", re.IGNORECASE)
_ACT_WORDS = {"primo": 1, "secondo": 2, "terzo": 3, "quarto": 4, "quinto": 5, "i": 1, "ii": 2, "iii": 3, "iv": 4,
              "v": 5, "1": 1, "2": 2, "3": 3, "4": 4, "erster": 1, "zweiter": 2, "dritter": 3, "first": 1, "second": 2,
              "third": 3, "fourth": 4, "vierter": 4, "quatrieme": 4, "cinquieme": 5, "premier": 1, "deuxieme": 2, "troisieme": 3}
_ORDINAL = "|".join(w for w in _ACT_WORDS if len(w) > 3)
ACT_LINE = re.compile(rf"^((atto|acte?|akt|aufzug|acto)\b|({_ORDINAL})\s+(atto|acte?|akt|aufzug|acto)\b)")  # "ATTO PRIMO", "Zweiter Akt"
ACT_WORD = re.compile(rf"\b({_ORDINAL}|[ivx]+|\d)\b")
_STOP = re.compile(r"^(ANHANG|APPENDIX|APPENDICE)\b", re.IGNORECASE)
_TEMPO = re.compile(r"^\(?\s*([A-Za-zÀ-ÿ°º'’\. ]+?)\s*[,\)]")
_TEMPO_WORDS = {"all°": "Allegro", "allº": "Allegro", "all.": "Allegro", "allo": "Allegro", "andte": "Andante",
                "and.te": "Andante", "and.": "Andante", "andtc": "Andante", "adagro": "Adagio", "menuetto": "Minuetto"}

# kind words, most specific first (accents removed, lower case)
KINDS = [
    ("re[ce].*strom|recitativo (accompagnato|strumentato)|accompagnato", "recitativo_accompagnato"),
    ("^re[ce]\\b|^rec|recitativo|recit", "recitativo"),
    ("scena ed aria|scena e aria|scena.{0,4}aria|scene und arie|scena ed$|scena e$", "aria"),
    ("duetto con coro", "duetto_con_coro"),
    ("aria con coro", "aria_con_coro"),
    ("duettino", "duettino"),
    ("duetto|duett|^duo\\b|duet\\b", "duetto"),
    ("terzetto|terzett|^trio\\b", "terzetto"),
    ("quartetto|quartett|quatuor|quartet\\b", "quartetto"),
    ("quintetto|quintett|quintuor|quintet\\b", "quintetto"),
    ("sestetto|sextett|sextuor|sextet\\b", "sestetto"),
    ("settetto|septett|septuor|septet\\b", "settetto"),
    ("canzonetta|canzon[ea]|chanson|couplets|lied\\b|song\\b", "canzonetta"),
    ("cavatina|cavatine", "cavatina"),
    ("cabaletta", "cabaletta"),
    ("romanza|romanze|romance", "romanza"),
    ("ballata|ballade", "ballata"),
    ("arioso", "arioso"),
    ("aria|arie|^air\\b|^ariette", "aria"),
    ("coro|chor|ch(oe|œ)ur", "coro"),
    ("introduzione|introduction|introduktion", "introduzione"),
    ("finale", "finale"),
    ("ouvertur|overtur|sinfonia", "overture"),
    ("preludio|prelude|vorspiel", "prelude"),
    ("intermezzo|entr.?acte|interlude|zwischenspiel", "intermezzo"),
    ("scena|scene", "scena"),
]
_SINGER = re.compile(r"\b(?:di|des|der|of)\s+(.+)$", re.IGNORECASE)


def fold(text: str) -> str:
    return "".join(c for c in unicodedata.normalize("NFKD", text) if not unicodedata.combining(c)).lower()


def roman(n: int) -> str:
    out = []
    for value, letters in ROMAN:
        count, n = divmod(n, value)
        out.append(letters * count)
    return "".join(out)


def kind_of(label: str) -> str | None:
    f = fold(label)
    for pattern, kind in KINDS:
        if re.search(pattern, f):
            return kind
    return None


def tempo_of(label: str) -> str | None:
    """'(All° assai, C)' -> 'Allegro assai'; '(Andante, 3/4)' -> 'Andante'; '(Tempo di Menuetto)' -> 'Tempo di minuetto'."""
    if "(" not in label:
        return None
    label = re.sub(r"[?º]", "°", label)
    m = _TEMPO.match(label.strip())
    if not m:
        return None
    words = []
    for w in m.group(1).split():
        words.append(_TEMPO_WORDS.get(w.lower(), w))
    text = " ".join(words).strip(" .")
    if not text or not any(ch.isalpha() for ch in text):
        return None
    return text[0].upper() + text[1:].lower()


@dataclass
class Row:
    words: list[Word]
    full_width: bool = False

    @property
    def text(self) -> str:
        return " ".join(w.text for w in self.words)

    @property
    def top(self) -> float:
        return min(w.top for w in self.words)


@dataclass
class Entry:
    act: int
    number: str | None  # "IV", "Xb", None
    heading: str  # the number's heading: "Aria di Lep.", "Finale"
    kind: str
    label: str  # this row's own label ("Rec.", "(Andante, 3/4)", "")
    incipit: str
    page: int | None
    tempo: str | None = None
    singers: str | None = None  # as printed ("Lep.", "D. Elv.")
    translation: str = ""
    conf: float = 0.0
    notes: list[str] = field(default_factory=list)


def _rows(ws: list[Word]) -> list[list[Word]]:
    """Words grouped in rows by their vertical centre."""
    if not ws:
        return []
    h = median(w.height for w in ws)
    rows: list[list[Word]] = []
    for w in sorted(ws, key=lambda w: w.cy):
        if rows and abs(w.cy - median(x.cy for x in rows[-1])) < 0.55 * h:
            rows[-1].append(w)
        else:
            rows.append([w])
    return [sorted(r, key=lambda w: w.left) for r in rows]


def _column_gap(ws: list[Word], width: int) -> int | None:
    """The x of the gutter between two columns (the emptiest place near the middle), or None for one column."""
    if not ws:
        return None
    cover = [0] * (width + 1)
    for w in ws:
        for x in range(max(0, w.left), min(width, w.right)):
            cover[x] += 1
    lo, hi = int(width * 0.35), int(width * 0.65)
    best = min(range(lo, hi), key=lambda x: (cover[x], abs(x - width // 2)))
    busiest = max(cover[int(width * 0.1):int(width * 0.9)] or [0])
    return best if cover[best] <= max(2, busiest // 4) else None


def _act_rows(ws: list[Word]) -> tuple[list[list[Word]], list[Word]]:
    """Act titles ("ATTO PRIMO"): the act word and the words right of it on its line, as rows of their own."""
    if not ws:
        return [], ws
    h = median(w.height for w in ws)
    taken: set[int] = set()
    rows = []
    for i, w in enumerate(ws):
        if i in taken or not re.fullmatch(r"(ATTO|ACT|AKT|ACTE|ACTO|AUFZUG)[\.:]?", w.text.strip().upper()):
            continue
        line = [j for j, x in enumerate(ws) if j not in taken and abs(x.cy - w.cy) < 0.8 * max(h, w.height)
                and x.left >= w.left - 5 and x.left - w.right < 6 * w.height]
        line = sorted(line, key=lambda j: ws[j].left)[:3]
        taken.update(line)
        rows.append([ws[j] for j in line])
    return rows, [w for j, w in enumerate(ws) if j not in taken]


def reading_order(ws: list[Word], width: int) -> list[Row]:
    """Rows in reading order: full-width rows split the page in bands; in each band, the left column, then the right.
    Words under an appendix heading (ANHANG, APPENDICE) are left out."""
    stop = [w for w in ws if _STOP.match(w.text.strip())]
    if stop:
        limit = min(w.top for w in stop)
        ws = [w for w in ws if w.cy < limit]
    act_rows, ws = _act_rows(ws)
    gap = _column_gap(ws, width)
    rows = sorted(_rows(ws) + act_rows, key=lambda r: min(w.cy for w in r))
    if gap is None:
        return [Row(r) for r in rows]
    out: list[Row] = []
    left: list[list[Word]] = []
    right: list[list[Word]] = []

    def flush() -> None:
        out.extend(Row(r) for r in _rows([w for row in left for w in row]))
        out.extend(Row(r) for r in _rows([w for row in right for w in row]))
        left.clear()
        right.clear()

    for r in rows:
        crossing = any(w.left < gap < w.right for w in r)
        lw = [w for w in r if w.cx < gap]
        rw = [w for w in r if w.cx >= gap]
        if any(re.fullmatch(r"(ATTO|ACT|AKT|ACTE|ACTO|AUFZUG)[\.:]?", w.text.strip().upper()) for w in r):
            crossing = True
        if lw and rw and not crossing:
            # a short centred title split by the gutter ("ATTO | PRIMO")
            close = len(r) <= 3 and all(width * 0.25 < w.left and w.right < width * 0.75 for w in r)
            leader = re.search(r"[\.…]{3,}$", lw[-1].text) and re.fullmatch(r"\W*\d{1,3}\W*", rw[-1].text)  # "Ouvertura .... | 3"
            crossing = bool(close or leader)
        if crossing:
            flush()
            out.append(Row(r, full_width=True))
        else:
            left.append([w for w in r if w.cx < gap])
            right.append([w for w in r if w.cx >= gap])
    flush()
    return out


def _page_number(row: list[Word]) -> tuple[int | None, list[Word]]:
    """The page at the end of a row (OCR noise around it removed) and the remaining words."""
    if not row:
        return None, row
    last = row[-1]
    digits = re.sub(r"[^0-9]", "", last.text.replace("O", "0").replace("o", "0").replace("l", "1").replace("I", "1"))
    if digits and len(digits) <= 3 and re.fullmatch(r"[\W\d_oOlI]*\d[\W\d_oOlI]*", last.text):
        return int(digits), row[:-1]
    return None, row


def _clean(text: str) -> str:
    text = re.sub(r"[\.…·]{2,}.*$", "", text)  # leader dots and what OCR made of them
    text = re.sub(r"\s+[\.\-,:;‚_]+$", "", text)
    text = re.sub(r"\s{2,}", " ", text)
    return text.strip(" .-_|‚,")


def _text_x(rows: list[Row]) -> float | None:
    """Where the incipits start in a column: the usual left edge of the rows without a label (translations)."""
    starts = [r.words[0].left for r in rows if r.words and not r.full_width]
    if not starts:
        return None
    starts.sort()
    # the most common left edge (within 25 px), ignoring rows that start at the far left (labels)
    best, best_n = starts[len(starts) // 2], 0
    for s in starts:
        n = sum(1 for t in starts if abs(t - s) <= 25)
        if n > best_n or (n == best_n and s > best):
            best, best_n = s, n
    return best


def parse(pages: list[tuple[list[Row], int]]) -> list[Entry]:
    """Entries of the table of contents, from the rows of its pages (in reading order) and each page's width."""
    entries: list[Entry] = []
    act = 1
    number: str | None = None
    heading, heading_kind = "", None
    last_value, last_letter = 0, ""
    stopped = False
    for rows, width in pages:
        # the incipit column of each half of the page
        halves = {"l": [r for r in rows if not r.full_width and r.words[0].cx < width / 2],
                  "r": [r for r in rows if not r.full_width and r.words[0].cx >= width / 2]}
        text_x = {k: _text_x(v) for k, v in halves.items()}
        for row in rows:
            if stopped:
                break
            raw = row.text
            if _STOP.match(raw.strip()):
                stopped = True
                break
            m_act = _ACT.search(fold(raw).upper()) if len(row.words) <= 4 else None
            if m_act:
                word = fold(m_act.group(2) or "")
                act = _ACT_WORDS.get(word.lower(), act + 1)
                number, heading, heading_kind = None, "", None
                last_value = 0
                continue
            page, ws = _page_number(row.words)
            half = "l" if row.words[0].cx < width / 2 else "r"
            tx = text_x[half] if not row.full_width else None
            if tx is not None:
                label_ws = [w for w in ws if w.right <= tx - 5]
                text_ws = [w for w in ws if w.right > tx - 5]
            else:
                label_ws, text_ws = [], ws
            label = " ".join(w.text for w in label_ws).strip()
            text = _clean(" ".join(w.text for w in text_ws))
            label, text = _unglue(label, text)
            conf = float(median(w.conf for w in row.words)) if row.words else 0.0
            if row.full_width and page is not None:
                # "Ouvertura ........ 3": a piece without number
                k = kind_of(text) or "other"
                entries.append(Entry(act, None, text, k, "", "", page, conf=conf))
                continue
            m_num = _NUMBER.match(label) if label else None
            if m_num:
                digits = re.sub(r"[iIlL!|]", "1", m_num.group(1))
                if digits.isdigit():
                    value = _expected_number(digits, last_value)
                    letter = (m_num.group(2) or "").lower()
                    if value == last_value and not letter:
                        # the same number again: the small letter (10b, 8c) was not read
                        letter = chr(ord(last_letter or "a") + 1)
                    last_value, last_letter = value, letter
                    number = roman(value) + letter
                label = label[m_num.end():].strip(" .-—_")
                heading = label or text
                heading_kind = kind_of(heading)
                if label and kind_of(label) and kind_of(text) and not page:
                    continue
                if not label and kind_of(text) in ("introduzione", "finale") and page is not None:
                    heading, heading_kind = text, kind_of(text)
                    continue  # "N° 1. — Introduzione .... 21": the number's heading, its sections follow
                if not text:
                    continue  # "N° 13. Finale." on its own row
            if not text and label and not number and kind_of(label) in ("overture", "prelude"):
                entries.append(Entry(act, None, _clean(label), kind_of(label), "", "", page, conf=conf))  # "Ouvertura ...."
                continue
            if not text:
                continue
            if page is None and not label and not number and kind_of(text) in ("overture", "prelude"):
                entries.append(Entry(act, None, text, kind_of(text), "", "", None, conf=conf))  # "Ouvertura ....."
                continue
            if re.fullmatch(r"Pag\.?", text):
                continue  # the column header
            if page is None and not label:
                if entries:  # the translation under an entry
                    entries[-1].translation = (entries[-1].translation + " " + text).strip()
                continue
            if page is None and label and not m_num:
                continue
            tempo = tempo_of(label)
            own_kind = kind_of(label) if label and not tempo else None
            if tempo:
                kind = "movement"
            elif own_kind:
                kind = own_kind
            elif heading_kind in ("introduzione", "finale"):
                kind = "movement"
            else:
                kind = heading_kind or "other"
            singer_src = label if own_kind and own_kind != "recitativo" else (heading if kind == heading_kind else "")
            m_s = _SINGER.search(singer_src or "")
            entries.append(Entry(act, number, heading, kind, label, text, page, tempo=tempo,
                                 singers=m_s.group(1).strip(" .") if m_s else None, conf=conf))
    _repair_pages(entries)
    return entries


def _expected_number(digits: str, last: int) -> int:
    """The number printed, read as the one that best follows the last (OCR may add a digit: '411' for '11')."""
    options = {int(digits)} | {int(digits[i:]) for i in range(1, len(digits))} | {int(digits[:i]) for i in range(1, len(digits))}
    options = {o for o in options if 0 < o < 60}
    if last <= int(digits) <= last + 6:
        return int(digits)  # plausible as read
    if not options:
        return int(digits) if int(digits) > 0 else last + 1
    return min(options, key=lambda o: (abs(o - (last + 1)) if o != last else 0.5, o))


def _unglue(label: str, text: str) -> tuple[str, str]:
    """Parts of the label that OCR glued to the incipit: '(All° vivace, C).Già' / 'Ree.Ah' / 'Lep.Ah pietà'."""
    m = re.match(r"^([^\s]*\)\.?)\s*(.*)$", text)
    if m and "(" not in m.group(1):  # the end of a tempo label: "C).Già la mensa"
        return (label + " " + m.group(1)).strip(), m.group(2)
    m = re.match(r"^(Re[ce][\.,])\s*(.*)$", text)
    if m:
        return (label + " " + "Rec.").strip(), m.group(2)
    m = re.match(r"^([A-Z][a-z]{1,6}\.)(?=[A-ZÀ-Ý])(.*)$", text)
    if m and re.search(r"\bdi$", label):
        return (label + " " + m.group(1)).strip(), m.group(2)
    return label, text


def _repair_pages(entries: list[Entry]) -> None:
    """Pages only go up along a table of contents: a page that does not fit between its neighbours was misread
    (it becomes None, to be found later on the music pages)."""
    pages = [e.page for e in entries]
    for i, p in enumerate(pages):
        if p is None:
            continue
        before = [q for q in pages[max(0, i - 3):i] if q is not None]
        after = [q for q in pages[i + 1:i + 4] if q is not None]
        low = median(before) if before else None
        high = median(after) if after else None
        if (low is not None and p < low) or (high is not None and p > high):
            entries[i].notes.append(f"page {p} does not fit: dropped")
            entries[i].page = None
