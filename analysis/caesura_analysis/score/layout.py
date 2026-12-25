"""The map of a music page, as a musician reads it: systems (staves joined by a bracket or by their barlines),
staves, barlines (measures), noteheads (a light OMR), and every piece of text in its zone with a role.

Zones:  top margin | above a system | left of a system (labels) | above / on / below a staff | bottom margin
Roles:  page_number, heading, tempo, direction (stage), expression (dynamics...), label_voice, label_instrument,
        lyric (the first sung line under a staff: the original), translation (the lines under it), other.
A sung line is recognised by its zone (under a staff), its look (syllables, common words) and by the OMR: its
syllables sit under the notes of the staff above it.
"""

from __future__ import annotations

import re
from collections import Counter
from dataclasses import asdict, dataclass, field
from statistics import median

import numpy as np
from PIL import Image
from scipy import ndimage

from caesura_analysis.score import (
    header,
    headnet,
    instruments,
    languages,
    ocr,
    pages,
    symbols,
    values,
)
from caesura_analysis.score.ocr import Word
from caesura_analysis.score.toc import _NUMBER, ACT_LINE, _rows, fold, kind_of

TEMPO_WORDS = {"allegro", "allegretto", "andante", "andantino", "adagio", "largo", "larghetto", "lento", "presto",
               "prestissimo", "moderato", "maestoso", "vivace", "vivo", "grave", "sostenuto", "mosso", "assai",
               "cantabile", "agitato", "tempo", "minuetto", "menuetto", "allo", "andte", "recitativo", "recit",
               "l'istesso", "più", "piu", "meno", "molto", "poco", "a", "i°", "1°"}
EXPRESSIONS = {"sempre", "staccato", "legato", "dolce", "dolciss", "dolcissimo", "cresc", "crescendo", "dim",
               "diminuendo", "rit", "ritard", "ritenuto", "rall", "pizz", "arco", "con", "senza", "sord", "sordina",
               "eleganza", "espress", "espressione", "marcato", "tutti", "solo", "soli", "unis", "div", "smorz",
               "morendo", "pp", "ppp", "p", "mf", "mp", "f", "ff", "fff", "sf", "sfz", "fp", "col", "canto", "voce",
               "brillante", "string", "stringendo", "a2", "1.", "2.", "ten", "tenuto", "perdendosi", "calando"}


COURTESY = 11.0  # spaces: narrower than this after the last barline, a system holds a courtesy key or time, not music


@dataclass
class StaffMap:
    index: int
    top: int
    bottom: int
    left: int
    right: int
    system: int = -1
    barlines: list[int] = field(default_factory=list)  # x of each barline
    noteheads: list[symbols.Head] = field(default_factory=list)
    symbols: list[symbols.Symbol] = field(default_factory=list)  # rests, accidentals, dynamics...
    marks: list[symbols.Symbol] = field(default_factory=list)  # the network's rests, dots, flags... (headnet.RHYTHM)
    values: values.Values | None = None  # its chords and rests with their written values
    doubles: str | None = None  # "col celli" written on it: the instrument whose notes it plays ("cello"), or "" (unnamed)
    says: str | None = None  # words written on it where no music was read, as read ("Col Celli", "tacet")
    clef: str | None = None  # "G", "F", "C" (alto), "C4" (tenor) or "C1" (soprano)
    clefs: list[tuple[int, str]] = field(default_factory=list)  # clefs inside the staff: (x where each begins, clef)
    time: str | None = None  # "C", "3/4"... when printed at the start of the system
    header_end: int = 0  # x where clef, key and time end
    key: int = 0  # sharps, or flats if negative
    label: str | None = None  # as printed at its left
    instrument: str | None = None  # id in shared/data/instruments.json, "voice" or "unknown"
    instrument_conf: float = 0.0
    tuned_in: str | None = None  # transposing instruments: "Sib", "Mib"...
    players: str | None = None  # "I", "II"...
    braced: bool = False  # joined by a brace to the staff above
    voice: bool = False  # sung: it has sung text under it, or a character's label
    bend: list[float] = field(default_factory=list)  # how far its lines were moved to make them straight, every 64 px

    @property
    def spacing(self) -> float:
        return (self.bottom - self.top) / 4


@dataclass
class SystemMap:
    index: int
    staves: list[int]
    top: int
    bottom: int
    left: int
    right: int
    measures: int = 0


@dataclass
class TextItem:
    text: str
    box: tuple[int, int, int, int]  # left, top, right, bottom (pixels at the map's dpi)
    zone: str
    role: str
    system: int | None = None
    staff: int | None = None
    conf: float = 0.0
    language: str | None = None
    notes_under: float | None = None  # share of its syllables right under a notehead (sung text)


@dataclass
class PageMap:
    page: int  # 0-based
    width: int
    height: int
    dpi: int
    number: str | None = None
    staves: list[StaffMap] = field(default_factory=list)
    systems: list[SystemMap] = field(default_factory=list)
    texts: list[TextItem] = field(default_factory=list)

    def to_json(self) -> dict:
        return asdict(self)

    def on_page(self, x: float, y: float) -> float:
        """Where a point of the map (read on the page made straight) is on the page as printed: its y."""
        bent = [s for s in self.staves if s.bend]
        if not bent:
            return y
        k = min(len(bent[0].bend) - 1, max(0, int(round(x / pages.BEND_STEP))))
        middles = [(s.top + s.bottom) / 2 for s in bent]
        below = next((i for i, m in enumerate(middles) if m >= y), len(bent) - 1)
        above = max(0, below - 1) if middles[below] > y else below
        span = max(1.0, middles[below] - middles[above])
        t = min(1.0, max(0.0, (y - middles[above]) / span)) if below != above else 0.0
        return y + (1 - t) * bent[above].bend[k] + t * bent[below].bend[k]


# ------------------------------------------------------------------------------------------------ light OMR

def _load(pdf: str, page: int, dpi: int) -> np.ndarray:
    return np.asarray(Image.open(pages.render(pdf, page, dpi)).convert("L"))


def _barlines(dark: np.ndarray, s: StaffMap, clean: np.ndarray | None = None) -> list[int]:
    """x of the thin vertical lines that span the whole staff and stand alone: a stem has its note beside it."""
    band = dark[s.top:s.bottom + 1, s.left:s.right + 1]
    full = band.mean(axis=0) >= 0.95
    xs = []
    cols = np.flatnonzero(full)
    groups = np.split(cols, np.flatnonzero(np.diff(cols) > 1) + 1) if len(cols) else []
    sides = (clean if clean is not None else dark)[s.top:s.bottom + 1, s.left:s.right + 1].copy()
    sides[:, full] = False
    for g in groups:
        x = int(s.left + g.mean())
        if not (0 < len(g) <= max(3, int(s.spacing * 0.6)) and x - s.left > s.spacing):  # the line that opens
            continue
        if clean is not None:
            near, far = int(0.25 * s.spacing), int(0.85 * s.spacing)
            left = sides[:, max(0, g[0] - far):max(0, g[0] - near)]
            right = sides[:, g[-1] + near + 1:g[-1] + far + 1]
            if any(side.size and side.mean() > 0.16 for side in (left, right)):
                continue
        xs.append(x)
    return xs


def _overlap(a: tuple[int, int, int, int], b: tuple[int, int, int, int]) -> float:
    """Share of box `a` that `b` covers."""
    w, h = min(a[2], b[2]) - max(a[0], b[0]), min(a[3], b[3]) - max(a[1], b[1])
    return w * h / max(1, (a[2] - a[0]) * (a[3] - a[1])) if w > 0 and h > 0 else 0.0


def _joined(dark: np.ndarray, a: StaffMap, b: StaffMap, edges: list[int]) -> bool:
    """Two consecutive staves belong to one system when a vertical line joins them (bracket or barline). `edges`
    are the places where the staves of the page begin."""
    if b.top <= a.bottom:
        return True
    starts = [x for e in {min(a.left, b.left), *edges} for x in range(max(0, e - 6), e + 30, 4)]
    for x in [*starts, *a.barlines]:
        gap = dark[a.bottom:b.top, max(0, x - 5):x + 6]
        if gap.size and gap.any(axis=1).mean() > 0.9:
            return True
    return False


def _braced(dark: np.ndarray, a: StaffMap, b: StaffMap, left: int) -> bool:
    """Whether a brace, some way left of the system's line, joins two staves (two violins, a harp, the horns)."""
    sp = a.spacing
    gap = dark[a.bottom:b.top]
    near = gap[:, max(0, left - int(2 * sp)):left + int(3 * sp)].mean(axis=0)
    full = np.flatnonzero(near >= 0.95)
    if not len(full):
        return False
    line = max(0, left - int(2 * sp)) + int(full[0])  # the system's own line or bracket at this height
    strip = gap[:, max(0, int(line - 2.4 * sp)):max(0, line - 2)]
    if strip.shape[1] < sp:
        return False
    rows = strip.any(axis=1)
    thin = strip.sum(axis=1) <= 1.3 * sp
    return float((rows & thin).mean()) > 0.8


def _edges(staves: list[StaffMap]) -> list[int]:
    """The places where several staves of the page begin."""
    groups: list[list[int]] = []
    for x in sorted(s.left for s in staves):
        if groups and x - groups[-1][-1] <= 8:
            groups[-1].append(x)
        else:
            groups.append([x])
    strong = [int(median(g)) for g in groups if len(g) >= 2]
    return strong or [int(median(g)) for g in groups]


# ------------------------------------------------------------------------------------------------ text roles

def language(text: str) -> str | None:
    return languages.of(text)


def _tokens(text: str) -> list[str]:
    return [t for t in (re.sub(r"[^\wàèéìòù'°]", "", w.lower()) for w in text.split()) if t]


def _is_tempo(text: str) -> bool:
    toks = _tokens(text)
    return bool(toks) and toks[0] in TEMPO_WORDS and toks[0] not in ("a", "più", "piu", "meno", "molto", "poco") \
        or bool(re.search(r"[♩♪]|=\s*\d{2,3}\b", text))


def _reads(row: list[Word]) -> bool:
    """Whether a row is language: OCR also makes "words" of accents, beams and notes ("> > >", "£ ha dba 2 de")."""
    text = " ".join(w.text for w in row)
    words = re.findall(r"[A-Za-zÀ-ÿß]{3,}", text)
    good = [w for w in words if re.search(r"[aeiouyàèéìòùäöü]", w.lower()) and re.search(r"[^aeiouyàèéìòùäöü]", w.lower())]
    letters = sum(c.isalpha() for c in text) / max(1, len(text.replace(" ", "")))
    longest = max(map(len, good), default=0)
    return longest >= (4 if len(row) >= 4 else 3) and letters >= 0.6 and sum(map(len, good)) >= 0.4 * sum(c.isalpha() for c in text) \
        and median(w.conf for w in row) >= 45


def _is_expression(text: str) -> bool:
    if re.match(r"^\W*(I{1,3}|[12])\W{0,2}\s*[Ss]ol[oaie]\b", text):
        return True  # "I. Solo": the first player alone
    joined = re.sub(r"[^a-z]", "", fold(text))
    if joined in ("scendo", "crescendo", "decrescendo", "creseen", "cre", "scen", "cres"):
        return True  # "cre - - scen - - do", spread along the staff
    toks = _tokens(text)
    return bool(toks) and sum(t in EXPRESSIONS for t in toks) / len(toks) >= 0.5


def _sung_look(text: str) -> bool:
    """Syllables of real words: common words of a language, or syllables joined by hyphens or dots."""
    if text.lstrip(" —–-|")[:1] in tuple("({["):
        return False
    words = [w for w in languages.words(text) if len(w) >= 2]
    if len(words) < 2:
        return False
    vowels = sum(any(c in languages.VOWELS for c in w) for w in words) / len(words)
    known = languages.known(words)
    joints = len(re.findall(r"\w\s*[-–.]\s*\w", text))
    return vowels >= 0.8 and (known or joints)


def _under_notes(row: list[Word], staff: StaffMap) -> float:
    """Share of the row's words whose left edge sits within a space and a half of a notehead's x."""
    if not staff.noteheads:
        return 0.0
    xs = np.array([n.x for n in staff.noteheads])
    syllables = [w for w in row if re.search(r"[A-Za-zÀ-ÿ]", w.text)]  # hyphens are never under a note
    if not syllables:
        return 0.0
    near = [np.min(np.abs(xs - (w.left + staff.spacing * 0.5))) <= 1.5 * staff.spacing for w in syllables]
    return float(np.mean(near))


def _off(s: StaffMap, y: float) -> float:
    """How far a height is from a staff, in spaces: 0 on it."""
    return max(s.top - y, y - s.bottom, 0) / s.spacing


def _beyond(clean: np.ndarray, s: StaffMap, x: float, y: float, other: StaffMap) -> bool:
    """Whether a ledger line lies past a head, on the side away from a staff: the ledger lines of a note go from it to its
    own staff, so then the note is not this staff's. The lines of the other staff are no ledger lines."""
    if s.top <= y <= s.bottom:
        return False
    sp, way = s.spacing, (1 if y > s.bottom else -1)
    a, b = max(0, int(x - 0.9 * sp)), int(x + 0.9 * sp)
    for off in (0.5, 1.0):
        row = y + way * off * sp
        if other.top - 0.3 * other.spacing <= row <= other.bottom + 0.3 * other.spacing:
            continue
        band = clean[max(0, int(row - 0.2 * sp)):int(row + 0.2 * sp) + 1, a:b]
        if band.size and band.mean(axis=1).max() >= 0.8:
            return True
    return False


def _on_other_staves(staves: list[StaffMap]) -> None:
    """A head on the lines of another staff, or right next to them, is that staff's: the network sees seven spaces
    above and below a staff, and so it also sees the notes of its neighbours."""
    for s in staves:
        kept = []
        for n in s.noteheads:
            mine = _off(s, n.y)
            if not any(t is not s and _off(t, n.y) < 1.0 and mine - _off(t, n.y) > 1.5 for t in staves
                       if t.left - t.spacing <= n.x <= t.right + t.spacing):
                kept.append(n)
        s.noteheads = kept
    # between the last staff of a system and the first of the next, a head seen by both is the nearer one's
    for a, b in zip(staves, staves[1:]):
        if a.system == b.system:
            continue
        near = 0.5 * min(a.spacing, b.spacing)
        a.noteheads = [p for p in a.noteheads if not any(
            abs(p.x - q.x) < near and abs(p.y - q.y) < near and _off(b, q.y) < _off(a, p.y) for q in b.noteheads)]
        b.noteheads = [q for q in b.noteheads if not any(
            abs(p.x - q.x) < near and abs(p.y - q.y) < near and _off(a, p.y) <= _off(b, q.y) for p in a.noteheads)]


def _stem_down(clean: np.ndarray, x: int, y: int, sp: float) -> bool | None:
    """Whether the stem at a head's side goes down from it (None: no stem found)."""
    a, b = max(0, int(y - 8 * sp)), min(clean.shape[0], int(y + 8 * sp))
    c, d = max(0, int(x - 0.9 * sp)), min(clean.shape[1], int(x + 0.9 * sp))
    window = clean[a:b, c:d]
    runs = pages._runs(window)
    row = int(y - a)
    best = None
    for col in range(window.shape[1]):
        if runs[row, col] < 2.3 * sp:
            continue
        up = row
        while up > 0 and window[up - 1, col]:
            up -= 1
        down = row
        while down < window.shape[0] - 1 and window[down + 1, col]:
            down += 1
        if best is None or down - up > best[0]:
            best = (down - up, (down - row) > (row - up))
    return None if best is None else best[1]


COL = re.compile(r"^[a-z0-9]{2,3}$")  # "Col", "Coi", and what a scan makes of them ("Vol", "Cdl", "gel")
NOT_A_PART = ("legno", "canto", "voce", "sord", "arco", "8")  # col legno, col canto...: a way to play, not a part


def _instrument(word: str) -> str:
    """The instrument a word of "col ..." names, as an id of shared/data/instruments.json; "" when it names none."""
    return ("cello" if "ell" in word or word.startswith(("vc", "vlc")) else
            "double_bass" if "bass" in word or word.startswith("cb") else
            "bassoon" if word.startswith("fag") else
            "viola" if word.startswith(("vle", "viole")) else
            "violin" if word.startswith("viol") else "")


def _directive(texts: list[str]) -> tuple[str, str | None] | None:
    """What words written on a staff ask of it, from the words as read (lower case, letters and digits only):
    ("col", instrument id or "") for "Col Celli", "coi Bassi" (it plays the notes of another staff), ("tacet", None).
    A short word ending like "col" before an instrument is enough: a scan reads "Col Celli" as "gel Uelli"."""
    for word, after in zip(texts, texts[1:] + [""]):
        if word.startswith("tacet"):
            return "tacet", None
        if not after or after.startswith(NOT_A_PART):
            continue
        named = _instrument(after)
        if named and COL.match(word) and word[-1] in "li1":
            return "col", named
        if word in ("col", "coi", "colla", "coll"):
            return "col", named
    return None


def _unexplained(clean: np.ndarray, s: StaffMap) -> list[tuple[int, int]]:
    """Stretches of bars where nothing musical was read (no note, no rest) but there is ink on the staff: words written
    on it, slashes that say "as before". From the left of the first bar to the right of the last."""
    sp = s.spacing
    rests = [m for m in s.marks if m.kind.startswith("rest")]
    # what is music: a note with a stem, a hollow head, a rest (letters taken for black heads have no stem)
    music = [c.x for c in s.values.chords if c.stem_x is not None or c.kind != "filled"] if s.values else \
        [n.x for n in s.noteheads]
    out: list[tuple[int, int]] = []
    for x0, x1 in zip([s.header_end, *s.barlines], s.barlines):
        if any(x0 <= x < x1 for x in music) or any(x0 <= m.cx < x1 for m in rests):
            continue
        a, b = int(x0 + 0.4 * sp), int(x1 - 0.4 * sp)
        ink = clean[int(s.top + 0.3 * sp):int(s.bottom - 0.3 * sp), a:b] if b > a else np.zeros((0, 0), bool)
        if ink.size and ink.sum() >= 0.6 * sp * sp:
            if out and out[-1][1] == x0:
                out[-1] = (out[-1][0], x1)
            else:
                out.append((x0, x1))
    return out


def _says(clean: np.ndarray, s: StaffMap, most: int = 2) -> tuple[str, tuple[str, str | None]] | None:
    """The words written on a staff where nothing musical was read, read without its lines, and what they ask of it
    (`_directive`): (the words, the directive). The first `most` stretches are read."""
    sp = s.spacing
    a, b = max(0, int(s.top - 1.5 * sp)), min(clean.shape[0], int(s.bottom + 1.5 * sp))
    for x0, x1 in _unexplained(clean, s)[:most]:
        right = min(clean.shape[1], x1, x0 + int(40 * sp))
        piece = np.where(clean[a:b, x0:right], 0, 255).astype(np.uint8)
        found = ocr.read_image(Image.fromarray(piece), psm=7, scale=2.0)
        texts = [re.sub(r"[^a-z0-9]", "", w.text.lower()) for w in found]
        asked = _directive([w for w in texts if w])
        if asked:
            return " ".join(w.text for w in found if w.text.strip()), asked
    return None


def _own_heads(staves: list[StaffMap], clean: np.ndarray) -> None:
    """A head between two staves is found by both: the note on the ledger lines of one is, for the other, a note far
    away on lines that are not its own. It belongs to the staff its ledger lines lead to, else to the nearer one."""
    for a, b in zip(staves, staves[1:]):
        if a.system != b.system or not a.noteheads or not b.noteheads:
            continue
        near = 0.5 * min(a.spacing, b.spacing)
        lost_a, lost_b = set(), set()
        for i, p in enumerate(a.noteheads):
            for j, q in enumerate(b.noteheads):
                if abs(p.x - q.x) < near and abs(p.y - q.y) < near:
                    not_a, not_b = _beyond(clean, a, p.x, p.y, b), _beyond(clean, b, q.x, q.y, a)
                    if not_a != not_b:
                        to_b = not_a
                    else:  # off its staff, a note's stem points to it
                        down = _stem_down(clean, p.x, p.y, a.spacing)
                        to_b = down if down is not None else _off(a, p.y) > _off(b, q.y)
                    (lost_a if to_b else lost_b).add(i if to_b else j)
        a.noteheads = [p for i, p in enumerate(a.noteheads) if i not in lost_a]
        b.noteheads = [q for j, q in enumerate(b.noteheads) if j not in lost_b]


def build(pdf: str, page: int, dpi: int = 300, words: list[Word] | None = None, notes: bool | str = True,
          label_ocr: bool = True, band_ocr: bool = True) -> PageMap:
    """The map of a page. Without `notes`, the symbols and noteheads are left out (faster);
    with notes="heads", only the tremolos are. `label_ocr` reads the
    labels of the staves again, enlarged and without their braces, instead of taking them from `words`;
    `band_ocr` reads the sung text again, staff by staff."""
    img = _load(pdf, page, dpi)
    dark = img < 140
    h, w = dark.shape
    raw = [pages.exact(s, dark) for s in pages.staves(pdf, page, dpi)]
    # a page that was not flat bends its staves: it is made straight first, and everything is read on it
    shifts = pages.bends(raw, dark)
    straight = pages.straighten(img, raw, shifts)
    if straight is not img:
        img, dark = straight, straight < 140
        raw = [pages.exact(s, dark) for s in raw]
    staves = [StaffMap(i, s.top, s.bottom, s.left, s.right, bend=[round(float(v), 1) for v in b[::pages.BEND_STEP]])
              for i, (s, b) in enumerate(zip(raw, shifts))]
    clean = symbols.erase_lines(dark, staves) if staves else dark
    for s in staves:
        s.barlines = _barlines(dark, s, clean)
    # systems
    systems: list[SystemMap] = []
    edges = _edges(staves)
    for s in staves:
        if systems and _joined(dark, staves[systems[-1].staves[-1]], s, edges):
            systems[-1].staves.append(s.index)
        else:
            systems.append(SystemMap(len(systems), [s.index], 0, 0, 0, 0))
    for sy in systems:
        ss = [staves[i] for i in sy.staves]
        sy.top, sy.bottom = ss[0].top, ss[-1].bottom
        sy.left = _edges(ss)[0] if len(ss) > 2 else min(x.left for x in ss)
        sy.right = int(median(x.right for x in ss))
        lines = symbols.system_barlines([x.barlines for x in ss], ss[0].spacing)
        sy.measures = len(lines)
        for x in ss:
            x.system, x.left, x.barlines = sy.index, min(x.left, sy.left) if x.left - sy.left < 40 else sy.left, lines
            x.left = max(x.left, sy.left - int(x.spacing))
        for a, b in zip(ss, ss[1:]):
            b.braced = _braced(dark, a, b, sy.left)
    for sy in systems:
        ss = [staves[i] for i in sy.staves]
        for s, head in zip(ss, header.read(clean, ss)):
            s.clef, s.key, s.time, s.header_end = head.clef, head.key, head.time, head.end
            if notes:
                inside = header.changes(clean, s, head.end)
                s.clefs = [(x0, name) for x0, _, name in inside]
                s.symbols = [q for q in symbols.loose_symbols(clean, s) if q.box[0] >= head.end - s.spacing
                             and not any(x0 <= q.cx <= x1 for x0, x1, _ in inside)]
                s.symbols += [symbols.Symbol("clef", (x0, int(s.top - s.spacing), x1, int(s.bottom + s.spacing)))
                              for x0, x1, _ in inside]
                if headnet.available():
                    heads, marks, s.marks = headnet.read(dark, s, head.end, s.barlines)
                    if marks:  # the network's accidentals, not those named as loose shapes
                        s.symbols = [q for q in s.symbols if q.kind not in symbols.ALTERATIONS] + marks
                    if headnet.HOLLOW_BY_RULES:  # the rules know hollow heads better than the network does yet
                        black = [n for n in heads if n.kind == "filled"]
                        hollow = [n for n in symbols.noteheads(clean, dark, s, s.symbols, head.end, s.barlines)
                                  if n.kind != "filled" and n.like >= headnet.HOLLOW_LIKE
                                  and not any(abs(n.x - o.x) < 0.6 * s.spacing and abs(n.y - o.y) < 0.6 * s.spacing
                                              for o in black)]
                        heads = sorted(black + hollow, key=lambda q: (q.x, q.y))
                else:
                    heads = symbols.noteheads(clean, dark, s, s.symbols, head.end, s.barlines)
                strokes = symbols.tremolos(clean, s, heads, s.symbols) if notes is True else []
                s.symbols = [q for q in s.symbols if not any(_overlap(q.box, t.box) > 0.3 for t in strokes)] + strokes
                s.noteheads = [n for n in heads if not any(t.box[0] <= n.x <= t.box[2] and t.box[1] <= n.y <= t.box[3]
                                                           for t in strokes)]
    if notes:
        if headnet.available():
            _on_other_staves(staves)
        else:  # the network's heads come with their own likelihood
            symbols.keep_likely(staves)
        _own_heads(staves, clean)
        for s in staves:  # once each head is on its own staff
            last = max(s.barlines, default=None)
            if last is not None and s.right - last <= COURTESY * s.spacing:  # a courtesy key or time, no music
                s.noteheads = [n for n in s.noteheads if n.x <= last + 0.3 * s.spacing]
                s.marks = [m for m in s.marks if m.cx <= last + 0.3 * s.spacing]
            if not headnet.reads_accidentals():
                s.symbols += symbols.accidentals(clean, s, s.noteheads, s.symbols)
            # a clef written inside the staff is not a rest, a flag or a 3, whatever the network makes of its curls
            clefs = [q.box for q in s.symbols if q.kind == "clef"]
            s.marks = [m for m in s.marks if not any(x0 - 0.2 * s.spacing <= m.cx <= x1 + 0.2 * s.spacing
                                                     for x0, _t, x1, _b in clefs)]
            if s.marks or (s.noteheads and headnet.reads_rhythm()):  # the network knows rests, dots and flags: the
                # written values can be read, also on a staff of beamed and held notes only, where it found none
                s.values = values.read(clean, s, s.noteheads, s.marks)
            said = _says(clean, s) if words is None else None  # words where no music was read: "Col Celli"
            if said:
                s.says, (kind, named) = said
                s.doubles = named if kind == "col" else None
        values.triplets(staves)

    pm = PageMap(page, w, h, dpi, staves=staves, systems=systems)
    ws = words if words is not None else ocr.words(pdf, page, langs=languages.page_codes(languages.sung()), psm=11)
    ws = [x for x in ws if x.conf > 25 and x.text.strip()]
    if not ws:
        return pm
    body = median(x.height for x in ws)

    def staff_hit(y: float) -> StaffMap | None:
        for s in staves:
            if s.top - s.spacing * 0.6 <= y <= s.bottom + s.spacing * 0.6:
                return s
        return None

    # words on the staves are notation (OCR of notes); labels left of a system are kept
    def edge(y: float) -> int:
        """Where the staves begin at this height: what is left of it are labels."""
        near = min(systems, key=lambda sy: max(sy.top - y, y - sy.bottom, 0), default=None)
        return near.left if near else w

    keep = []
    for x in ws:
        s = staff_hit(x.cy)
        if s is not None and x.right > edge(x.cy) + 4:
            continue
        keep.append(x)
    lyric_rows_per_staff: dict[int, int] = {}

    def is_label(x: Word) -> bool:
        return x.right <= edge(x.cy) + 4 and any(sy.top - 2 * staves[sy.staves[0]].spacing <= x.cy
                                                 <= sy.bottom + 2 * staves[sy.staves[-1]].spacing for sy in systems)

    left_words = [x for x in keep if is_label(x)]
    body_words = [x for x in keep if not is_label(x)]

    def pieces(rows: list[list[Word]]) -> list[list[Word]]:
        """Rows cut where the words are far apart and one side is a tempo or an expression ('morendo ......
        Allegro' are two things); sung text keeps its gaps (melismas)."""
        out = []
        for row in rows:
            parts, cur = [], [row[0]]
            for a, b in zip(row, row[1:]):
                if b.left - a.right > 4 * body:
                    parts.append(cur)
                    cur = []
                cur.append(b)
            parts.append(cur)
            merged = [parts[0]]
            for part in parts[1:]:
                left_text = " ".join(x.text for x in merged[-1])
                right_text = " ".join(x.text for x in part)
                if any(_is_tempo(x) or _is_expression(x) for x in (left_text, right_text)):
                    merged.append(part)
                else:
                    merged[-1] = merged[-1] + part
            out.extend(merged)
        return out

    if label_ocr and systems:
        left_words = [x for x in _label_words(pdf, page, dpi, img, dark, pm) if x.conf > 10] or left_words
    _read_labels(_rows(left_words), pm)
    for row in pieces(_rows(body_words)):
        text = " ".join(x.text for x in row).strip()
        box = (min(x.left for x in row), min(x.top for x in row), max(x.right for x in row), max(x.bottom for x in row))
        cy = (box[1] + box[3]) / 2
        conf = float(median(x.conf for x in row))
        if not _reads(row) and not _is_tempo(text) and not _is_expression(text) \
                and not re.search(r"\d", text) and len(row) >= 2 and not _sung_look(text):
            pm.texts.append(TextItem(text, box, "notation", "other", conf=round(conf, 1)))
            continue
        tall = median(x.height for x in row) >= 1.25 * body
        item = TextItem(text, box, "other", "other", conf=round(conf, 1))
        if not systems or cy < systems[0].top - staves[0].spacing:
            item.zone = "top"
            if cy < h * 0.06 and re.fullmatch(r"\d{1,3}", text):
                item.role = "page_number"
                pm.number = text
            elif _NUMBER.match(text) and kind_of(text[_NUMBER.match(text).end():]) or ACT_LINE.match(fold(text)):
                item.role = "heading"
            elif _is_tempo(text):
                item.role = "tempo"
            elif text.lstrip(" —–-|")[:1] in tuple("({[") and _reads(row):
                item.role = "direction"
            elif kind_of(text) and len(row) <= 5 and len(re.sub(r"[^A-Za-zÀ-ÿ]", "", text)) >= 3:
                item.role = "heading"  # "BALLATA - Duca", "Recitativo" (a big mark alone is not a heading)
            else:
                item.role = "direction" if len(row) >= 4 and _reads(row) else "other"
            item.system = 0 if systems else None
        elif systems and cy > systems[-1].bottom + 4 * staves[-1].spacing:
            item.zone, item.role = "bottom", "other"
        else:
            # between staves: under the staff above it (or above the next system)
            above = [s for s in staves if s.bottom < cy]
            s = above[-1] if above else staves[0]
            nxt = next((x for x in staves if x.top > cy), None)
            between_systems = nxt is not None and nxt.system != s.system
            closer_to_next = nxt is not None and (nxt.top - cy) < (cy - s.bottom)
            if between_systems and closer_to_next:
                item.zone, item.system, item.staff = "above_system", nxt.system, nxt.index
                if _NUMBER.match(text) and kind_of(text[_NUMBER.match(text).end():]) or ACT_LINE.match(fold(text)):
                    item.role = "heading"
                elif _is_tempo(text):
                    item.role = "tempo"
                elif text.lstrip(" —–-|")[:1] in tuple("({[") and _reads(row):
                    item.role = "direction"
                elif tall and kind_of(text):
                    item.role = "heading"
                elif _is_expression(text):
                    item.role = "expression"
                else:
                    item.role = "direction" if len(row) >= 3 and _reads(row) else "other"
            else:
                item.zone, item.system, item.staff = "below_staff", s.system, s.index
                if text.lstrip(" —–-|")[:1] in tuple("({[") and _reads(row):
                    item.role = "direction"
                elif _is_tempo(text) and len(row) <= 6:
                    item.role = "tempo"
                elif _is_expression(text):
                    item.role = "expression"
                elif _sung_look(text):
                    item.notes_under = round(_under_notes(row, s), 2)
                    nth = lyric_rows_per_staff.get(s.index, 0)
                    lyric_rows_per_staff[s.index] = nth + 1
                    item.role = "lyric" if nth == 0 else "translation"
                    item.language = language(text)
                    s.voice = True
                else:
                    item.role = "other"
        pm.texts.append(item)
    _understand_staves(pm)
    if band_ocr:
        _read_bands(pdf, pm, img)
        _understand_staves(pm)
    return pm


def _read_bands(pdf: str, pm: PageMap, img: np.ndarray) -> None:
    """The sung text under each voice, read alone; it replaces what the whole page gave when it says more."""
    from caesura_analysis.score import lyrics

    for s in pm.staves:
        if not s.voice:
            continue
        below = next((o.top for o in pm.staves if o.index == s.index + 1), None)
        lines = []
        for ln in lyrics.read(pdf, pm.page, pm.dpi, img, s, below, languages.line_codes(languages.sung())):
            ln.words = lyrics.sung_words(ln.words)
            if not ln.words:
                continue
            text = ln.text.strip()
            sure = median(w.conf for w in ln.words)
            vowels = any(c in languages.VOWELS for c in text.lower())
            if text.lstrip(" —–-|.")[:1] in tuple("({[") or _is_expression(text) or _is_tempo(text):
                continue
            if vowels and (_sung_look(text) or sure >= 60 and sum(c.isalpha() for c in text) >= 2):
                lines.append(ln)
        old = [t for t in pm.texts if t.staff == s.index and t.role in ("lyric", "translation")]
        first = next((t for t in old if t.role == "lyric"), None)
        letters = sum(c.isalpha() for c in first.text) if first else 0
        if not lines or first and lyrics.worth(lines[0].words) < 0.75 * letters * first.conf / 100:
            continue
        for t in old:
            pm.texts.remove(t)
        top = lines[0].top
        nth = 0
        for ln in lines:
            # lines side by side are parts of one; a line under the first is its translation
            nth = nth if ln.top - top < s.spacing else nth + 1
            top = max(top, ln.top) if ln.top - top >= s.spacing else top
            box = (min(w.left for w in ln.words), min(w.top for w in ln.words),
                   max(w.right for w in ln.words), max(w.bottom for w in ln.words))
            pm.texts.append(TextItem(ln.text, box, "below_staff", "lyric" if nth == 0 else "translation", s.system,
                                     s.index, round(float(median(w.conf for w in ln.words)), 1), language(ln.text),
                                     round(_under_notes(ln.words, s), 2) if s.noteheads else None))


def _label_words(pdf: str, page: int, dpi: int, img: np.ndarray, dark: np.ndarray, pm: PageMap) -> list[Word]:
    """The words left of the staves, read on an enlarged picture without braces and brackets."""
    out: list[Word] = []
    for sy in pm.systems:
        sp = pm.staves[sy.staves[0]].spacing
        y0, y1 = max(0, int(sy.top - 2 * sp)), min(pm.height, int(sy.bottom + 2 * sp))
        x1 = int(sy.left - 0.2 * sp)
        if x1 < 3 * sp:
            continue
        piece = img[y0:y1, :x1].copy()
        shapes, _ = ndimage.label(ndimage.binary_dilation(dark[y0:y1, :x1], structure=np.ones((3, 3))))
        for k, sl in enumerate(ndimage.find_objects(shapes), 1):
            if sl[0].stop - sl[0].start > 4 * sp:  # taller than any letter
                piece[sl][shapes[sl] == k] = 255
        if not (piece < 140).any():
            continue
        cache = pages.cache_dir() / pages.file_key(pdf) / f"p{page:04d}-{dpi}-labels-{sy.index}-{y0}-{x1}{pages.mark(pdf, page)}.json"
        out += ocr.read_image(Image.fromarray(np.pad(piece, 20, constant_values=255)), scale=2.0,
                              offset=(-20, y0 - 20), cache=cache)
        for i in sy.staves:  # a short label ("D.", "Ott.") that was passed over is read alone
            s = pm.staves[i]
            a, b = int(s.top - 0.8 * sp) - y0, int(s.bottom + 0.8 * sp) - y0
            if any(a <= w.cy - y0 <= b and w.conf > 40 and re.search(r"[A-Za-z]{2}", w.text) for w in out):
                continue
            strip = piece[max(0, a):b]
            rows, cols = np.flatnonzero((strip < 140).sum(axis=1) > 1), np.flatnonzero((strip < 140).sum(axis=0) > 1)
            if not len(rows) or not len(cols) or rows[-1] - rows[0] < 0.6 * sp:
                continue
            x, y = int(cols[0]), max(0, a) + int(rows[0])
            small = strip[rows[0]:rows[-1] + 1, cols[0]:cols[-1] + 1]
            cache = pages.cache_dir() / pages.file_key(pdf) / f"p{page:04d}-{dpi}-label-{s.top}-{x}{pages.mark(pdf, page)}.json"
            found = ocr.read_image(Image.fromarray(np.pad(small, 30, constant_values=255)), psm=6, scale=2.0,
                                   offset=(x - 30, y0 + y - 30), cache=cache)
            if found:
                out = [w for w in out if not a <= w.cy - y0 <= b] + found
    return out


def _read_labels(rows: list[list[Word]], pm: PageMap) -> None:
    """The text left of the staves. A label beside a staff is of that staff; one between two staves joined by a
    brace is of both ("in Mib / Corni / in Do": horns, the first staff in E flat, the second in C)."""
    for row in sorted(rows, key=lambda r: min(x.top for x in r)):
        text = " ".join(x.text for x in row).strip()
        if not re.search(r"[A-Za-zÀ-ÿ]", text):
            continue
        box = (min(x.left for x in row), min(x.top for x in row), max(x.right for x in row), max(x.bottom for x in row))
        cy = (box[1] + box[3]) / 2
        order = sorted(pm.staves, key=lambda s: max(s.top - cy, cy - s.bottom, 0))
        owners = [order[0]]
        if not order[0].top - 1.4 * order[0].spacing <= cy <= order[0].bottom + 1.4 * order[0].spacing and len(order) > 1:
            pair = sorted(order[:2], key=lambda s: s.index)
            if pair[1].braced and pair[0].bottom < cy < pair[1].top:
                owners = pair
        part = instruments.parse(text)
        for s in owners:
            s.tuned_in = part.key or s.tuned_in
            s.players = part.players or s.players
            if part.name:
                s.label = f"{s.label} {part.name}" if s.label else part.name
        pm.texts.append(TextItem(text, box, "left", "label_instrument", owners[0].system, owners[0].index,
                                 round(float(median(x.conf for x in row)), 1)))


def _understand_staves(pm: PageMap) -> None:
    """The instrument of each staff, deciding each system as a whole."""
    for sy in pm.systems:
        ss = [pm.staves[i] for i in sy.staves]
        sung = {t.staff for t in pm.texts if t.role == "lyric"}
        found = instruments.decide([instruments.Evidence(s.label, s.clef, s.index in sung, s.braced) for s in ss])
        for s, (name, conf) in zip(ss, found):
            s.instrument, s.instrument_conf = name, conf
            s.voice = name == instruments.VOICE
    for t in pm.texts:
        if t.role in ("lyric", "translation") and t.staff is not None:
            s = pm.staves[t.staff]
            if not s.voice and s.label and s.instrument_conf >= 0.8:
                t.role = "other"  # nobody sings under the clarinets
        if t.zone == "left" and t.staff is not None and pm.staves[t.staff].voice:
            t.role = "label_voice"


def in_order(maps: list[PageMap]) -> None:
    """What the pages say of one another, read in order: nobody sings in an overture or prelude until the next
    heading; a system without labels has the staves of the last labelled system of the same shape."""
    from caesura_analysis.score import music

    playing = False
    known: list[StaffMap] = []  # the last system whose staves were named
    last_page = None
    for pm in sorted(maps, key=lambda m: m.page):
        if last_page is not None and pm.page != last_page + 1:
            playing, known = False, []  # pages are missing: what came before says nothing of this one
        last_page = pm.page
        for t in sorted(pm.texts, key=lambda t: t.box[1]):
            if t.role == "heading":
                playing = kind_of(t.text) in music.INSTRUMENTAL
            elif playing and t.role in ("lyric", "translation"):
                t.role = "other"
                if t.staff is not None:
                    pm.staves[t.staff].voice = False
        if playing:
            _understand_staves(pm)
        for sy in pm.systems:
            ss = [pm.staves[i] for i in sy.staves]
            named = sum(bool(s.label) and s.instrument != instruments.UNKNOWN for s in ss)
            if named >= len(ss) / 2:
                if named >= 2 or not known:
                    known = ss
                continue
            # a few letters may be a mark read badly: only a real line of text says that a staff sings
            sung = {t.staff for t in pm.texts if t.role == "lyric" and sum(c.isalpha() for c in t.text) >= 8
                    and t.conf >= 60}
            for s, o in zip(ss, match_staves(ss, known, sung)):
                if o is not None and not s.label:
                    s.instrument, s.instrument_conf = o.instrument, round(o.instrument_conf * 0.9, 2)
                    s.tuned_in, s.voice = s.tuned_in or o.tuned_in, o.voice
            for t in pm.texts:
                if t.role in ("lyric", "translation") and t.staff in sy.staves and not pm.staves[t.staff].voice \
                        and pm.staves[t.staff].instrument != instruments.UNKNOWN:
                    t.role = "other"


def match_staves(staves: list[StaffMap], named: list[StaffMap], sung: set[int]) -> list[StaffMap | None]:
    """Which staff of the last named system each staff of a system without labels is. The order never changes, but
    the instruments that rest are left out, so it is the best way to lay one list along the other: by clef, by key
    (a clarinet in B flat always has two flats less than the strings), by sung text and by braces."""
    if not staves or not named:
        return [None] * len(staves)
    usual_a = Counter(s.key for s in staves).most_common(1)[0][0]
    usual_b = Counter(o.key for o in named).most_common(1)[0][0]

    def alike(s: StaffMap, o: StaffMap) -> float:
        score = 0.0
        if s.clef and o.clef:
            score += 1.0 if s.clef == o.clef else -1.2
        score += 0.6 if s.key - usual_a == o.key - usual_b else -0.2
        score += 0.2 if s.braced == o.braced else -0.2
        if s.index in sung:
            score += 2.0 if o.voice else -2.0
        if s.label and s.instrument not in (None, instruments.UNKNOWN):
            score += 2.0 if s.instrument == o.instrument else -2.0
        return score

    n, m = len(staves), len(named)
    best = [[0.0] * (m + 1) for _ in range(n + 1)]
    move = [[""] * (m + 1) for _ in range(n + 1)]
    for i in range(n + 1):
        for j in range(m + 1):
            if i == j == 0:
                continue
            options = []
            if i and j:
                options.append((best[i - 1][j - 1] + alike(staves[i - 1], named[j - 1]), "same"))
            if j:
                options.append((best[i][j - 1] - 0.15, "resting"))
            if i:
                options.append((best[i - 1][j] - 0.6, "new"))
            best[i][j], move[i][j] = max(options)
    out: list[StaffMap | None] = [None] * n
    i, j = n, m
    while i or j:
        step = move[i][j]
        if step == "same":
            i, j = i - 1, j - 1
            if alike(staves[i], named[j]) > 0:
                out[i] = named[j]
        elif step == "resting":
            j -= 1
        else:
            i -= 1
    return out if sum(o is not None for o in out) >= 0.6 * n else [None] * n
