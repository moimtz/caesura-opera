"""Noteheads found by a small neural network, staff by staff.

The rules of score/symbols.py read a head that stands alone well, but not heads stuck together: the two heads of a
second, a chord in a tower, a head on its ledger line next to another. A small U-Net does: it gets the strip of one
staff (scaled to 10 pixels a space, from 7 spaces above to 7 below) and gives, for each pixel, how likely it is the
centre of a black, a hollow or a whole head, or of a sharp, a flat or a natural (at the height of its note: in a
flat's belly). Each peak is one of them. Accidentals stacked before a chord touch one another and their notes, and
are read here too.

It was trained only on random scores engraved for the purpose (analysis/omr/), so its weights carry no one's music.
For now only its black heads are used: hollow heads and accidentals are still read by the rules, which do better.
Without the model file, or without onnxruntime, the rules are used as before.
"""

from __future__ import annotations

import os
from functools import lru_cache
from pathlib import Path

import numpy as np
from PIL import Image
from scipy import ndimage

from caesura_analysis.score.symbols import Head, Symbol

MODEL = Path(os.environ.get("CAESURA_HEADNET_MODEL") or Path(__file__).parent / "models" / "heads.onnx")  # another, to compare
SP, HIGH = 10, 18  # pixels a space in the strip, and spaces in its height
KINDS = ("filled", "half", "whole")
# (map, kind of head): a model of more classes (omr/gentrain.CLASSES) also has breves and grace heads apart
HEADS = ((0, "filled"), (1, "half"), (2, "whole"), (6, "whole"), (7, "filled"))
MARKS = ("sharp", "flat", "natural")
SURE = 0.2  # least likelihood of a peak to be a head (measured on benchmarks and hand-checked pages)
USE = os.environ.get("CAESURA_HEADNET", "1") != "0"
ACCIDENTALS = os.environ.get("CAESURA_NET_ACCIDENTALS", "0") == "1"  # its accidentals are not good enough yet
HOLLOW_BY_RULES = os.environ.get("CAESURA_NET_HOLLOW", "0") == "0"  # half and whole notes by the rules
HOLLOW_LIKE = 0.6  # least likeness of a hollow head found by the rules  # the network is used when its file is there (0: the rules)


@lru_cache(maxsize=1)
def _session():
    if not USE or not MODEL.exists():
        return None
    try:
        import onnxruntime
    except ImportError:
        return None
    options = onnxruntime.SessionOptions()
    options.intra_op_num_threads = 1  # pages are read in parallel, one process each
    return onnxruntime.InferenceSession(str(MODEL), options, providers=["CPUExecutionProvider"])


def available() -> bool:
    return _session() is not None


def reads_accidentals() -> bool:
    """Whether the network also finds sharps, flats and naturals (six maps, not three)."""
    session = _session()
    return session is not None and session.get_outputs()[0].shape[1] == 6 and ACCIDENTALS


def strip(dark: np.ndarray, s) -> tuple[np.ndarray, float, int]:
    """The staff's strip as the network sees it, and how to go back: (strip, scale, its top row on the page)."""
    sp = s.spacing
    k = SP / sp
    middle = (s.top + s.bottom) / 2
    a, b = int(round(middle - HIGH / 2 * sp)), int(round(middle + HIGH / 2 * sp))
    piece = np.zeros((b - a, s.right - s.left + 1), np.uint8)
    ya, yb = max(0, a), min(dark.shape[0], b)
    piece[ya - a:yb - a] = dark[ya:yb, s.left:s.right + 1] * 255
    width = max(8, int(round(piece.shape[1] * k)))
    out = np.asarray(Image.fromarray(piece).resize((width, SP * HIGH), Image.BILINEAR), np.float32) / 255
    return out, k, a


def read(dark: np.ndarray, s, start: int, barlines=()) -> tuple[list[Head], list[Symbol]]:
    """The heads around a staff after `start` (the end of its clef and key), with their likelihood, and the
    accidentals before them when the network knows them."""
    session = _session()
    if session is None:
        return [], []
    picture, k, top = strip(dark, s)
    width = picture.shape[1]
    padded = np.zeros((1, 1, SP * HIGH, (width + 7) // 8 * 8), np.float32)  # three halvings in the network
    padded[0, 0, :, :width] = picture
    maps = 1 / (1 + np.exp(-session.run(None, {session.get_inputs()[0].name: padded})[0][0, :, :, :width]))
    heads: list[Head] = []
    channels = HEADS[: 5 if maps.shape[0] > max(c for c, _ in HEADS) else 3]
    for y, x, channel, value in _peaks(maps[[c for c, _ in channels]]):
        px, py = s.left + x / k, top + y / k
        if px >= start and not any(abs(px - line) < 0.4 * s.spacing for line in barlines):
            heads.append(Head(int(round(px)), int(round(py)), channels[channel][1], value))
    marks: list[Symbol] = []
    sp = s.spacing
    for y, x, channel, value in _peaks(maps[3:6]) if maps.shape[0] >= 6 and ACCIDENTALS else []:
        px, py = s.left + x / k, top + y / k
        if px < start - 0.5 * sp:
            continue
        kind = MARKS[channel]
        high = 2.4 * sp
        upper = py - (0.72 if kind == "flat" else 0.5) * high  # so that symbols.mark_height gives the note's line
        marks.append(Symbol(kind, (int(px - 0.4 * sp), int(upper), int(px + 0.4 * sp), int(upper + high)), value))
    return sorted(heads, key=lambda q: (q.x, q.y)), marks


def _peaks(maps: np.ndarray) -> list[tuple[float, float, int, float]]:
    """(y, x, channel, likelihood) of each peak, placed between pixels by the likelihood around it."""
    best = maps.max(axis=0)
    found = []
    for y, x in zip(*np.nonzero((best >= SURE) & (best == ndimage.maximum_filter(best, size=5)))):
        a, b, c, d = max(0, y - 1), min(best.shape[0], y + 2), max(0, x - 1), min(best.shape[1], x + 2)
        w = best[a:b, c:d]
        yy, xx = np.mgrid[a:b, c:d]
        found.append((float((yy * w).sum() / w.sum()), float((xx * w).sum() / w.sum()), int(np.argmax(maps[:, y, x])),
                      round(float(best[y, x]), 3)))
    return found
