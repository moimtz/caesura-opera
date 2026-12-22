"""The column at the start of a system: clef, key signature and time signature, always in this order.

A musician expects them there and nowhere has to search: the clef sits on a known line, the accidentals of a key
follow a fixed order of heights, and the time signature fills the staff at the same place on every staff. So each
symbol is not looked for, but checked: the font's symbol is laid on the place where it should be, and the likeness
decides. The whole system votes where a single staff is in doubt.

A clef can also change inside a staff (a recitative passing from one singer to another, a bassoon going up to the
tenor clef): it is sought only where ink fills most of the staff's height, and must look like a clef much more than
one in the header has to.
"""

from __future__ import annotations

from dataclasses import dataclass
from functools import lru_cache

import numpy as np
from PIL import Image, ImageDraw, ImageFont
from scipy import ndimage

from caesura_analysis.score.symbols import FONT

# clef: (symbol, kind, staff position of its origin in spaces from the first line)
CLEFS = {"G": (0xE050, 3), "F": (0xE062, 1), "C": (0xE05C, 2), "C4": (0xE05C, 1), "C1": (0xE05C, 4)}
# heights of the accidentals of a key in G clef, in the order they are written
FLATS = [2, 0.5, 2.5, 1, 3, 1.5, 3.5]
SHARPS = [0, 1.5, -0.5, 1, 2.5, 0.5, 2]
SHIFT = {"G": 0.0, "G8": 0.0, "F": 1.0, "C": 0.5, "C4": -0.5, "C1": -1.0}  # the same notes in other clefs
FLAT, SHARP, NATURAL = 0xE260, 0xE262, 0xE261
DIGITS = [0xE080 + k for k in range(10)]
TIMES = {"4/4": (4, 4), "3/4": (3, 4), "2/4": (2, 4), "6/8": (6, 8), "3/8": (3, 8), "9/8": (9, 8), "12/8": (12, 8),
         "2/2": (2, 2), "3/2": (3, 2)}


SURE = 0.6  # likeness from which a clef is believed at once


@dataclass
class Header:
    clef: str | None = None  # "G", "G8" (tenor: sounds an octave lower), "F", "C" (alto), "C4" (tenor), "C1" (soprano)
    clef_score: float = 0.0
    key: int = 0  # sharps, or flats if negative
    time: str | None = None  # "C", "C|", "3/4"...
    end: int = 0  # x where the header ends
    start: int = 0  # x where it begins


@lru_cache(maxsize=256)
def _picture(codes: tuple[int, ...], size: int) -> tuple[np.ndarray, int]:
    """Symbols drawn side by side at a staff space of `size` pixels, softened, and the row of their origin."""
    font = ImageFont.truetype(str(FONT), 4 * size)
    img = Image.new("L", (size * 8, size * 16), 0)
    ImageDraw.Draw(img).text((size, size * 8), "".join(map(chr, codes)), font=font, fill=255, anchor="ls")
    a = np.asarray(img, dtype=np.float32) / 255
    ys, xs = np.flatnonzero(a.any(axis=1)), np.flatnonzero(a.any(axis=0))
    pad = max(1, size // 5)  # some white around it counts too
    top, left = ys[0] - pad, xs[0] - pad
    return ndimage.gaussian_filter(a[top:ys[-1] + 1 + pad, left:xs[-1] + 1 + pad], size * 0.08), size * 8 - top


class _Strip:
    """The start of a staff, without its lines, ready to lay symbols on it."""

    def __init__(self, clean: np.ndarray, s, x0: int):
        self.size = int(round(s.spacing))
        self.x0 = x0
        self.margin = 5 * self.size
        width = 24 * self.size
        piece = np.zeros((int(s.bottom - s.top) + 2 * self.margin, width), np.float32)
        y0 = s.top - self.margin
        a, b = max(0, y0), min(clean.shape[0], y0 + piece.shape[0])
        part = clean[a:b, x0:x0 + width]
        piece[a - y0:a - y0 + part.shape[0], :part.shape[1]] = part
        piece = ndimage.binary_closing(piece > 0, structure=np.ones((3, 1))).astype(np.float32)
        self.ink = ndimage.gaussian_filter(piece, self.size * 0.08)
        self.columns = piece[self.margin - self.size:-self.margin + self.size].any(axis=0)

    def lay(self, codes: tuple[int, ...], pos: float, x_from: float, x_to: float, slack: float = 0.25,
            sizes=(0.92, 1.0, 1.08)) -> tuple[float, int, int]:
        """Best likeness of the symbols at a staff position, their left edge between two x (in spaces from the
        start): (likeness, x, x where they end)."""
        best = (-1.0, 0, 0)
        for k in sizes:
            picture, origin = _picture(codes, max(6, int(round(self.size * k))))
            h, w = picture.shape
            t = picture - picture.mean()
            norm = np.linalg.norm(t)
            reach = max(1, int(slack * self.size))
            y = int(self.margin + pos * self.size) - origin
            a, b = max(0, int(x_from * self.size)), min(self.ink.shape[1] - w, int(x_to * self.size))
            ya, yb = max(0, y - reach), min(self.ink.shape[0] - h, y + reach)
            if b < a or yb < ya:
                continue
            windows = np.lib.stride_tricks.sliding_window_view(self.ink[ya:yb + h, a:b + w], (h, w))[::2]
            mean = windows.mean(axis=(2, 3))
            dot = np.einsum("ijkl,kl->ij", windows, t)
            power = np.sqrt(np.maximum((windows ** 2).sum(axis=(2, 3)) - mean ** 2 * h * w, 1e-6))
            score = dot / (power * norm + 1e-6)
            j = int(np.argmax(score.max(axis=0)))
            value = float(score[:, j].max())
            if value > best[0]:
                best = (value, a + j, a + j + w)
                i = int(np.argmax(score[:, j]))
                self.laid = (picture, ya + 2 * i, a + j)
        return best

    def wipe(self) -> None:
        """Takes away the symbol laid last at its best place: what touches it is then seen alone."""
        picture, top, left = self.laid
        h, w = picture.shape
        self.ink[top:top + h, left:left + w][picture > 0.2] = 0


TENOR_G = (0.38, 0.58)  # likeness with the G clef of a G clef that carries a C clef


def _tenor_g(clean: np.ndarray, s, x: int) -> bool:
    """The tenor's G clef of Italian scores (Ricordi): a G clef with a small C clef drawn over its upper part, to say
    that it sounds an octave lower. It looks less like a G clef, and its upper half is full of ink."""
    sp = s.spacing
    part = clean[max(0, int(s.top - 0.2 * sp)):int(s.top + 2.2 * sp), int(x + 0.8 * sp):int(x + 2.4 * sp)]
    return part.size > 0 and float(part.mean()) >= 0.725


def start_of(clean: np.ndarray, s) -> int:
    """x where the bracket and the line that open the system end, at this staff."""
    sp = s.spacing
    first = max(0, int(s.left - 1.5 * sp))
    full = first + np.flatnonzero(clean[s.top:s.bottom + 1, first:int(s.left + 3 * sp)].mean(axis=0) >= 0.9)
    if not len(full):
        return s.left
    groups = np.split(full, np.flatnonzero(np.diff(full) > 0.5 * sp) + 1)
    return int(groups[0][-1]) + 2 if groups[0][0] <= s.left + 1.2 * sp else s.left


def _key_place(order: list[float], n: int, clef: str, sign: int) -> float:
    """The staff position of the n-th accidental of a key, in spaces from the first line."""
    pos = order[n] + SHIFT[clef]
    if sign > 0 and clef == "C4" and n in (0, 2):
        pos += 3.5  # the tenor clef writes these an octave lower
    # above the staff only a little; the soprano clef writes them all inside
    return pos if pos >= (0 if clef == "C1" else -0.6) else pos + 3.5


def _key(strip: _Strip, clef: str, x: float) -> tuple[int, float, float]:
    """Accidentals one after another at their heights, from x (in spaces): (count, x where they end, likeness)."""
    best = (0, x, 0.0)
    for code, order, sign in ((FLAT, FLATS, -1), (SHARP, SHARPS, 1)):
        at, scores = x, []
        for n in range(len(order)):
            pos = _key_place(order, n, clef, sign)
            value, a, b = strip.lay((code,), pos, at - 0.3, at + (1.7 if n == 0 else 0.6), sizes=(0.95, 1.05))
            if value < 0.6:
                break
            if n == 0 and _stacked(strip, a / strip.size, pos, [_key_place(order, 1, clef, sign)]):
                break  # the accidentals of a chord, one over another, and no key
            scores.append(value)
            at = b / strip.size - 0.35
        if scores and sum(scores) > best[2] * max(1, abs(best[0])):
            best = (sign * len(scores), at + 0.2, float(np.mean(scores)))
    return best


def _stacked(strip: _Strip, x: float, pos: float, then: list[float]) -> bool:
    """Whether another accidental stands over or under the one at (x, pos), or just after it at a height a key would not
    use next (`then`): those are the accidentals of a chord, not a key."""
    for code in (FLAT, SHARP, NATURAL):
        for other in np.arange(-3.0, 6.01, 0.5):
            if abs(other - pos) < 1.0 or min(abs(other - h) for h in then) < 0.75:
                continue
            if strip.lay((code,), float(other), x - 0.35, x + 1.3, 0.15, (1.0,))[0] >= 0.65:
                return True
    return False


def _time(strip: _Strip, x: float) -> tuple[str | None, float, float]:
    """A time signature from x (in spaces): (time, likeness, x where it ends)."""
    found: tuple[str | None, float, float] = (None, 0.0, x)
    for name, code in (("C", 0xE08A), ("C|", 0xE08B)):
        value, _, b = strip.lay((code,), 2, x, x + 2.5)
        if value > found[1]:
            found = (name, value, b / strip.size)
    digit = {}
    for n in {a for a, _ in TIMES.values()} | {b for _, b in TIMES.values()}:
        codes = tuple(DIGITS[int(c)] for c in str(n))
        digit[n] = {pos: strip.lay(codes, pos, x, x + 2.5, sizes=(0.95, 1.05)) for pos in (1, 3)}
    for name, (up, down) in TIMES.items():
        a, b = digit[up][1], digit[down][3]
        if abs((a[1] + a[2]) - (b[1] + b[2])) > 1.2 * strip.size:
            continue  # one above the other
        value = min(a[0], b[0]) + 0.02
        if value > found[1]:
            found = (name, value, max(a[2], b[2]) / strip.size)
    return found if found[1] >= 0.62 else (None, found[1], x)


def read(clean: np.ndarray, staves: list) -> list[Header]:
    """The headers of the staves of one system."""
    if not staves:
        return []
    def look(x0: int, x_from: float, x_to: float, sizes=(0.92, 1.0, 1.08), slack: float = 0.25):
        strip = _Strip(clean, s, max(0, x0))
        looks = {name: strip.lay((code,), pos, x_from, x_to, slack, sizes) for name, (code, pos) in CLEFS.items()}
        name = max(looks, key=lambda k: looks[k][0])
        return strip, name, looks[name]

    found = []
    for s in staves:
        x0 = start_of(clean, s)
        strip, name, best = look(x0, 0.0, 2.2)
        if best[0] < SURE:  # the start of this staff was measured badly: a wider search
            wide = look(x0 - int(4 * s.spacing), 0.0, 10.0)
            if wide[2][0] >= SURE:
                strip, name, best = wide
        found.append([s, strip, name, best])
    # the clefs of a system stand one under another, on a line that leans as the page does: the sure ones tell
    # where the doubtful ones are
    sure = [(s.top, strip.x0 + best[1]) for s, strip, _, best in found if best[0] >= SURE]
    if sure:
        ys, xs = np.array([y for y, _ in sure], float), np.array([x for _, x in sure], float)
        middle = np.median(xs)
        kept = np.abs(xs - middle) < 1.5 * staves[0].spacing
        ys, xs = ys[kept], xs[kept]
        lean = np.polyfit(ys, xs, 1) if len(ys) >= 4 else np.array([0.0, float(np.median(xs))])
        for item in found:
            s, strip, name, best = item
            at = float(np.polyval(lean, s.top))
            if best[0] < SURE or abs(strip.x0 + best[1] - at) > 1.5 * s.spacing:
                item[1:] = look(int(at - s.spacing), 0.3, 1.7, (0.88, 0.96, 1.04, 1.12), 0.45)
    out, strips = [], []
    for s, strip, name, best in found:
        # from here on, x is counted from the clef
        x = strip.x0 + best[1]
        clef_end = (best[2] - best[1]) / strip.size
        strips.append((_Strip(clean, s, x), clef_end))
        clef = name if best[0] >= 0.45 else None
        if name == "G" and TENOR_G[0] <= best[0] < TENOR_G[1] and _tenor_g(clean, s, x):
            clef = "G8"
        out.append(Header(clef, round(best[0], 2), start=x))
    end = float(np.median([e for (_, e), h in zip(strips, out) if h.clef] or [2.8]))
    keys = []
    for h, (strip, clef_end) in zip(out, strips):
        if h.clef:  # a key's first accidental can lean into the clef's curve
            code, pos = CLEFS["G" if h.clef == "G8" else h.clef]
            strip.lay((code,), pos, 0.0, 0.4)
            strip.wipe()
        h.key, x, _ = _key(strip, h.clef or "G", min(clef_end, end + 0.5) - 0.3)
        keys.append(x)
    # the time signature stands at one x for the whole system, after the longest key
    column = max(keys) if len(keys) < 3 else float(np.sort(keys)[-2])
    votes: dict[str, float] = {}
    times = [_time(strip, column - 0.3) for strip, _ in strips]
    for name, value, _ in times:
        if name:
            votes[name] = votes.get(name, 0) + value
    common = max(votes, key=votes.get, default=None)
    agreed = common is not None and sum(t[0] == common for t in times) >= max(1, 0.4 * len(times))
    last = float(np.median([x for n, _, x in times if n == common])) if agreed else column
    for h, (strip, _) in zip(out, strips):
        h.time = common if agreed else None
        h.end = int(h.start + last * strip.size) if any(q.clef for q in out) else h.start
    return out


CHANGE = 0.62  # likeness from which a clef inside the staff is believed: there, notes and chords can look like one


def changes(clean: np.ndarray, s, start: int) -> list[tuple[int, int, str]]:
    """The clefs written inside a staff, after its header: (x where each begins, x where it ends, clef). A new clef is often drawn
    smaller. It is sought only where ink fills most of the staff's height over a clef's width, which notes and stems
    alone seldom do; there, each clef of the font is laid on its own line."""
    sp = s.spacing
    a, b = max(0, int(s.top - 0.5 * sp)), min(clean.shape[0], int(s.bottom + 0.5 * sp))
    band = ndimage.binary_closing(clean[a:b, :], structure=np.ones((3, 1)))
    fill = ndimage.uniform_filter1d(band.mean(axis=0).astype(np.float32), max(3, int(1.2 * sp)))
    first, last = int(start + sp), min(clean.shape[1], int(s.right - sp))
    if last <= first:
        return []
    peaks = first + np.flatnonzero((fill[first:last] >= 0.22)
                                   & (fill[first:last] == ndimage.maximum_filter1d(fill, int(3.5 * sp))[first:last]))
    found: list[tuple[float, int, int, str]] = []
    for x in peaks:
        if found and x - found[-1][2] < 2 * sp:
            continue
        strip = _Strip(clean, s, max(0, int(x - 3 * sp)))
        # a quick look first, at one size, the three C clefs at once
        if max(strip.lay((code,), pos, 0.5, 3.5, slack, (0.86,))[0]
               for code, pos, slack in ((0xE050, 3, 0.4), (0xE062, 1, 0.4), (0xE05C, 2.5, 1.7))) < CHANGE - 0.12:
            continue
        looks = {name: strip.lay((code,), pos, 0.5, 3.5, 0.25, (0.72, 0.82, 0.92, 1.0))
                 for name, (code, pos) in CLEFS.items()}
        name = max(looks, key=lambda k: looks[k][0])
        value, left, right = looks[name]
        if value >= CHANGE:
            found.append((value, int(strip.x0 + left), int(strip.x0 + right), name))
    return [(x0, x1, name) for _, x0, x1, name in found]
