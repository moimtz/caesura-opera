"""Symbols drawn with the music font on synthetic staves: what is a note, what is not, and the barlines."""

from dataclasses import dataclass

import numpy as np
import pytest
from PIL import Image, ImageDraw, ImageFont

from caesura_analysis.score import symbols

SP = 16  # pixels of a staff space


@dataclass
class S:
    top: int = 160
    bottom: int = 160 + 4 * SP
    left: int = 40
    right: int = 1160
    spacing: float = SP


def page(marks, stems=(), ledgers=()):
    """Marks are (code point, x, staff position in spaces from the first line)."""
    img = Image.new("L", (1200, 400), 255)
    d = ImageDraw.Draw(img)
    font = ImageFont.truetype(str(symbols.FONT), 4 * SP)
    s = S()
    for k in range(5):
        d.line((s.left, s.top + k * SP, s.right, s.top + k * SP), fill=0, width=2)
    d.line((s.left, s.top, s.left, s.bottom), fill=0, width=3)
    for code, x, pos in marks:
        d.text((x, s.top + pos * SP), chr(code), font=font, fill=0, anchor="ls")
    for x, a, b in stems:
        d.line((x, s.top + a * SP, x, s.top + b * SP), fill=0, width=2)
    for x, pos in ledgers:
        d.line((x - 8, s.top + pos * SP, x + 30, s.top + pos * SP), fill=0, width=2)
    return np.asarray(img) < 140, s


def read(*args, **kwargs):
    dark, s = page(*args, **kwargs)
    clean = symbols.erase_lines(dark, [s])
    _, after = symbols.clef(clean, s)
    loose = symbols.loose_symbols(clean, s)
    return symbols.noteheads(clean, dark, s, loose, after), loose, clean, s


@pytest.mark.parametrize("code, pos, name", [(0xE050, 3, "G"), (0xE062, 1, "F"), (0xE05C, 2, "C")])
def test_clefs(code, pos, name):
    _, _, clean, s = read([(code, 56, pos)])
    assert symbols.clef(clean, s)[0] == name


def test_kinds_of_notes():
    heads, *_ = read([(0xE050, 56, 3), (0xE0A2, 300, 1.5), (0xE0A2, 420, 2), (0xE0A3, 540, 2.5), (0xE0A4, 660, 2.5),
                      (0xE0A2, 780, 5)], stems=[(540 + 18, 2.4, -1), (660 + 18, 2.4, -1)], ledgers=[(780, 5)])
    assert [h.kind for h in heads] == ["whole", "whole", "half", "filled", "whole"]


def test_what_is_not_a_note():
    heads, loose, *_ = read([(0xE050, 56, 3), (0xE4E5, 300, 2), (0xE4E6, 380, 2), (0xE260, 460, 2), (0xE261, 540, 2),
                             (0xE262, 620, 2), (0xE522, 700, 6.5), (0xE520, 800, 6.5), (0xE4C0, 900, -1.5)])
    assert heads == []
    kinds = [q.kind for q in sorted(loose, key=lambda q: q.box[0])]
    assert [k for k in kinds if k != "clef_g"] == ["rest_quarter", "rest_eighth", "flat", "natural", "sharp", "dynamic",
                                                   "dynamic", "fermata"]


def test_a_barline_is_shared_by_the_system():
    assert symbols.system_barlines([[200, 500, 900], [201, 350, 899], [199, 901]], SP) == [200, 900]
    assert symbols.system_barlines([[890, 900], [891, 901]], SP) == [890]  # a double bar is one
