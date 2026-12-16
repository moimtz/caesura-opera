"""Changes of key and time inside a system, drawn with the music font."""

import numpy as np
import pytest
from PIL import Image, ImageDraw, ImageFont

from caesura_analysis.score import changes, header
from caesura_analysis.score.layout import StaffMap
from caesura_analysis.score.symbols import FONT

SPACE, TOPS, RIGHT, LAST = 20, (200, 400, 600), 1500, 1300


def _page(after=(), thick=False):
    """Three staves without their lines, with symbols after the last barline: (code, staff position, spaces from the line)."""
    img = Image.new("L", (1600, 900), 0)
    draw, font = ImageDraw.Draw(img), ImageFont.truetype(str(FONT), 4 * SPACE)
    staves = [StaffMap(k, t, t + 80, 60, RIGHT, system=0, barlines=[700, LAST], clef="G", header_end=160) for k, t in enumerate(TOPS)]
    for t in TOPS:
        draw.line((LAST, t, LAST, t + 80), fill=255, width=3)
        if thick:
            draw.rectangle((LAST + 8, t, LAST + 20, t + 80), fill=255)
        for code, place, x in after:
            draw.text((LAST + x * SPACE, t + place * SPACE), chr(code), font=font, fill=255, anchor="ls")
    return np.asarray(img) > 128, staves


@pytest.mark.parametrize("after, key, time", [
    ([(header.FLAT, 2, 1), (header.FLAT, 0.5, 2)], -2, None),
    ([(header.SHARP, 0, 1), (header.DIGITS[3], 1, 2.6), (header.DIGITS[4], 3, 2.6)], 1, "3/4"),
    ([(0xE08A, 2, 1)], None, "C"),
    ([], None, None)])
def test_the_column_after_a_barline_is_read(after, key, time):
    clean, staves = _page(after)
    found = changes._column(clean, staves, LAST, True)
    assert (found.key, found.time) == (key, time) if key is not None or time else found is None


def test_nothing_comes_after_the_thick_line():
    clean, staves = _page([(0xE08A, 2, 2)], thick=True)
    assert changes._column(clean, staves, LAST, True) is None
