"""Symbols drawn with the music font on synthetic staves: what is a note, what is not, and the barlines."""

from dataclasses import dataclass

import numpy as np
import pytest
from PIL import Image, ImageDraw, ImageFont

from caesura_analysis.score import header, symbols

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
    after = header.read(clean, [s])[0].end
    loose = symbols.loose_symbols(clean, s)
    return symbols.noteheads(clean, dark, s, loose, after), loose, clean, s


CLEFS = {"G": (0xE050, 3), "F": (0xE062, 1), "C": (0xE05C, 2), "C4": (0xE05C, 1), "C1": (0xE05C, 4)}


@pytest.mark.parametrize("name", list(CLEFS))
def test_clefs(name):
    code, pos = CLEFS[name]
    _, _, clean, s = read([(code, 56, pos)])
    assert header.read(clean, [s])[0].clef == name


@pytest.mark.parametrize("clef, key", [("G", -3), ("G", 4), ("F", -4), ("F", 2), ("C", -2), ("G", 0)])
def test_the_column_of_clef_key_and_time(clef, key):
    """Each accidental at its place, and then a common time."""
    code, pos = CLEFS[clef]
    order, sign = (header.FLATS, 0xE260) if key < 0 else (header.SHARPS, 0xE262)
    marks = [(code, 56, pos)]
    x = 110
    for k in range(abs(key)):
        marks.append((sign, x, order[k] + header.SHIFT[clef]))
        x += 17
    marks.append((0xE08A, x + 14, 2))
    _, _, clean, s = read(marks)
    found = header.read(clean, [s])[0]
    assert (found.clef, found.key, found.time) == (clef, key, "C")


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


def test_tremolos_are_on_stems_or_whole_notes():
    marks = [(0xE050, 56, 3), (0xE0A2, 300, 1), (0xE222, 313, 3.4), (0xE0A4, 500, 3), (0xE222, 518, 1.2),
             (0xE0A4, 700, 3), (0xE262, 660, 3), (0xE0A4, 860, 2), (0xE0A4, 860, 3)]
    stems = [(518, 2.9, -1), (718, 2.9, -0.5), (878, 2.9, -1)]
    dark, s = page(marks, stems)
    clean = symbols.erase_lines(dark, [s])
    loose = symbols.loose_symbols(clean, s)
    heads = symbols.noteheads(clean, dark, s, loose, 110)
    found = symbols.tremolos(clean, s, heads, loose)
    assert [(q.kind, round(q.cx, -2)) for q in sorted(found, key=lambda q: q.cx)] == [("tremolo_3", 300), ("tremolo_3", 500)]


def test_beams_are_not_heads():
    """A dotted eighth and a sixteenth: the short second beam at the corner is not a note."""
    dark, s = page([(0xE050, 56, 3), (0xE0A4, 300, 1), (0xE0A4, 380, 1)], [(301, 1.1, 5), (381, 1.1, 5)])
    dark = dark.copy()
    dark[s.top + 5 * SP - 8:s.top + 5 * SP, 300:383] = True
    dark[s.top + 4 * SP - 4:s.top + 4 * SP + 4, 362:383] = True
    clean = symbols.erase_lines(dark, [s])
    heads = symbols.noteheads(clean, dark, s, [], 110)
    assert [round(h.x, -1) for h in heads] == [310, 390]


def test_accidentals_that_touch_a_slur():
    """A flat under a slur is one shape with it, so it does not stand alone; it is found from its note."""
    dark, s = page([(0xE050, 56, 3), (0xE260, 470, 2), (0xE0A4, 500, 2), (0xE0A4, 640, 3)], [(518, 1.9, -1.5), (658, 2.9, -0.5)])
    dark = dark.copy()
    dark[s.top + 6:s.top + 10, 430:640] = True  # the slur, across the top of the flat
    clean = symbols.erase_lines(dark, [s])
    loose = symbols.loose_symbols(clean, s)
    assert not any(q.kind == "flat" for q in loose)
    heads = symbols.noteheads(clean, dark, s, loose, 110)
    found = symbols.accidentals(clean, s, heads, loose)
    assert [(q.kind, round(symbols.mark_height(q) - s.top) // SP) for q in found] == [("flat", 2)]


def test_a_clef_inside_the_staff():
    """A tenor clef after some notes: found where it is, and only there."""
    marks = [(0xE050, 56, 3), (0xE0A4, 300, 2), (0xE0A4, 400, 3), (0xE05C, 600, 1), (0xE0A4, 720, 2)]
    dark, s = page(marks, [(318, 1.9, -1.5), (418, 2.9, -0.5), (738, 1.9, -1.5)])
    clean = symbols.erase_lines(dark, [s])
    end = header.read(clean, [s])[0].end
    assert [(round(x0, -1), name) for x0, _, name in header.changes(clean, s, end)] == [(600, "C4")]
    plain, _ = page(marks[:3] + marks[4:], [(318, 1.9, -1.5), (418, 2.9, -0.5), (738, 1.9, -1.5)])
    clean = symbols.erase_lines(plain, [s])
    assert header.changes(clean, s, end) == []


def test_the_accidentals_of_a_first_chord_are_no_key():
    """Two sharps one over the other before a chord, right after the clef: a key would write C sharp lower, next."""
    marks = [(0xE050, 56, 3), (0xE262, 110, 0), (0xE262, 126, -2.5), (0xE0A4, 150, 0), (0xE0A4, 150, -2.5)]
    _, _, clean, s = read(marks, stems=[(168, 0, -5)], ledgers=[(150, -1), (150, -2)])
    assert header.read(clean, [s])[0].key == 0
