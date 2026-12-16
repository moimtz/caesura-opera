"""The sung text, read staff by staff: the band between a vocal staff and the next one is cut, cleaned of notes and
slurs, split in its lines (the original first, a translation under it), and each line is read alone, enlarged, in its
own language. Reading the whole page at once, OCR has to find the words among notes, and mixes the languages."""

from __future__ import annotations

import re
from dataclasses import dataclass

import numpy as np
from PIL import Image
from scipy import ndimage

from caesura_analysis.score import ocr, pages
from caesura_analysis.score.ocr import Word

# one and two letter words and syllables that open or close a line in Italian
SHORT = {"a", "e", "è", "o", "ah", "oh", "eh", "ei", "io", "tu", "sì", "si", "no", "nò", "ne", "nè", "né", "ma", "se", "la",
         "le", "lo", "il", "un", "mi", "ti", "ci", "vi", "di", "da", "in", "al", "su", "ho", "ha", "chi", "che", "per", "qui"}
HEIGHT = 40  # pixels of a small letter's line given to the OCR, whatever the size of the print


@dataclass
class Line:
    """A line of text under a staff, its words with their boxes on the page."""
    top: int
    bottom: int
    words: list[Word]

    @property
    def text(self) -> str:
        return " ".join(w.text for w in self.words)


def band(dark: np.ndarray, s, below: int | None) -> tuple[int, int]:
    """Rows of the page where the text of a staff can be."""
    sp = s.spacing
    end = s.bottom + 7.5 * sp
    return int(s.bottom + 0.6 * sp), int(min(end, dark.shape[0], (below - 0.4 * sp) if below is not None else end))


def letters(piece: np.ndarray, sp: float) -> np.ndarray:
    """The ink of a band that can be text: what is as small as a letter. Stems, slurs, beams and what hangs from the
    staffs are taller, longer, or touch the edges."""
    labels, n = ndimage.label(piece, structure=np.ones((3, 3)))
    keep = np.zeros(n + 1, bool)
    for k, sl in enumerate(ndimage.find_objects(labels), 1):
        h, w = sl[0].stop - sl[0].start, sl[1].stop - sl[1].start
        edge = sl[0].start == 0 or sl[0].stop == piece.shape[0]
        fill = (labels[sl] == k).mean()
        slur = w > 2.5 * sp and fill < 0.25 or w > 1.6 * sp and h < 0.35 * sp  # or the line of a melisma
        stem = edge and h > 0.5 * sp and (h < 1.5 * sp or w < 0.6 * sp)  # a letter touched by a stem stays
        # two lines set tight touch by their tails, so a shape two lines tall can still be letters
        keep[k] = h <= 4.2 * sp and not slur and not stem
    return keep[labels]


def rows_of(ink: np.ndarray, sp: float) -> list[tuple[int, int]]:
    """Top and bottom of each line of text, from the profile of the ink (small letters make a dense stripe)."""
    profile = ndimage.gaussian_filter1d(ink.sum(axis=1).astype(float), 0.12 * sp)
    if profile.max() < 0.6 * sp:
        return []
    found = []
    inside = profile >= 0.4 * profile.max()
    labels, n = ndimage.label(inside)
    for k in range(1, n + 1):
        ys = np.flatnonzero(labels == k)
        if 0.35 * sp <= len(ys) <= 1.9 * sp:
            found.append((int(ys[0]), int(ys[-1]) + 1))
    return found


def _squeeze(line: np.ndarray, gap: int) -> tuple[np.ndarray, list[tuple[int, int]]]:
    """The line with its long blanks shortened (a melisma leaves half a page empty), and where each kept stretch was:
    (x in the new picture, x in the old one)."""
    used = np.flatnonzero((line < 140).any(axis=0))
    if not len(used):
        return line, [(0, 0)]
    pieces, places, x = [], [], 0
    for g in np.split(used, np.flatnonzero(np.diff(used) > gap) + 1):
        a, b = max(0, int(g[0]) - gap // 2), min(line.shape[1], int(g[-1]) + 1 + gap // 2)
        places.append((x, a))
        pieces.append(line[:, a:b])
        x += b - a
    return np.concatenate(pieces, axis=1), places


def read(pdf: str, page: int, dpi: int, img: np.ndarray, s, below: int | None, langs: tuple[str, ...]) -> list[Line]:
    """The lines of text under a staff. `langs`: the language of each line, the last one for any other."""
    sp = s.spacing
    y0, y1 = band(img, s, below)
    if y1 - y0 < 1.2 * sp:
        return []
    piece = img[y0:y1, s.left:s.right + 1]
    ink = letters(piece < 140, sp)
    rows = rows_of(ink, sp)
    parts = [(0, piece.shape[1], rows)]
    if not rows:  # words at different heights, far apart: each stretch has its own lines
        used = np.flatnonzero(ink.any(axis=0))
        if len(used):
            stretches = np.split(used, np.flatnonzero(np.diff(used) > 5 * sp) + 1)
            parts = [(int(g[0]), int(g[-1]) + 1, rows_of(ink[:, g[0]:g[-1] + 1], sp)) for g in stretches]
    out = []
    for x0, x1, rows in parts:
        for k, (a, b) in enumerate(rows):
            # room for tall letters and tails, up to the middle of the next line
            up = max(0, a - int(0.75 * sp), (rows[k - 1][1] + a) // 2 if k else 0)
            down = min(ink.shape[0], b + int(0.55 * sp),
                       (b + rows[k + 1][0]) // 2 if k + 1 < len(rows) else ink.shape[0])
            near = ndimage.binary_dilation(ink[up:down, x0:x1], iterations=2)
            line = np.where(near, piece[up:down, x0:x1], 255).astype(np.uint8)
            line, places = _squeeze(line, int(2.2 * sp))
            lang = langs[min(k, len(langs) - 1)]
            cache = pages.cache_dir() / pages.file_key(pdf) / \
                f"p{page:04d}-{dpi}-line3-{y0 + up}-{y0 + down}-{s.left + x0}-{x1 - x0}-{lang}{pages.mark(pdf, page)}.json"
            picture = Image.fromarray(np.pad(line, 12, constant_values=255))
            words = ocr.read_image(picture, langs=lang, psm=7, scale=min(3.0, HEIGHT / max(8, b - a)),
                                   offset=(-12, y0 + up - 12), cache=cache)
            placed = []
            for w in words:
                new, old = [p for p in places if p[0] <= max(0, w.left)][-1]
                placed.append(Word(w.text, w.conf, s.left + x0 + old + (w.left - new), w.top, w.width, w.height))
            if placed:
                out.append(Line(y0 + a, y0 + b, placed))
    return sorted(out, key=lambda ln: ln.top)


def sung_words(words: list[Word]) -> list[Word]:
    """The words of a line that are sung: without the stage directions in brackets, nor the marks and loose letters
    OCR makes of slurs and notes at its ends."""
    kept, inside = [], False
    closing = {"(": ")", "{": ")", "[": "]"}
    for k, w in enumerate(words):
        if w.text.lstrip("—–-|.'\"")[:1] in closing and w.text.strip() not in ("(", "{", "["):
            inside = True
        if not inside:
            kept.append(w)
        if inside and re.search(r"[)\]}]", w.text):
            inside = False

    def noise(w: Word) -> bool:
        letters = re.sub(r"[^A-Za-zÀ-ÿ]", "", w.text)
        if not letters:
            return not re.fullmatch(r"[-–—_.]+", w.text)
        return len(letters) <= 2 and letters.lower() not in SHORT and (w.conf < 60 or not re.search("[aeiouàèéìòù]", letters.lower()))

    while kept and (noise(kept[0]) or not re.search(r"[A-Za-zÀ-ÿ]", kept[0].text) and len(kept) > 1 and noise(kept[1])):
        kept.pop(0)
    while kept and noise(kept[-1]):
        kept.pop()
    return kept


def worth(words: list[Word]) -> float:
    """How much a reading says, and how surely: its letters, each one counted by the confidence of its word."""
    return sum(w.conf / 100 * sum(c.isalpha() for c in w.text) for w in words)
