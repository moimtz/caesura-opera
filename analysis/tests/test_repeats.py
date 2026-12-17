"""Repeat signs: a thick and a thin line with two dots in the middle spaces of every staff."""

import numpy as np

from caesura_analysis.score import repeats
from caesura_analysis.score.layout import StaffMap

SP = 14


def _staff(dark: np.ndarray, top: int) -> StaffMap:
    for k in range(5):
        dark[top + k * SP:top + k * SP + 2, 20:580] = True
    return StaffMap(0, top, top + 4 * SP, 20, 580)


def _sign(dark: np.ndarray, s: StaffMap, x: int, dots_before: bool, dots_after: bool) -> None:
    dark[s.top:s.bottom + 2, x - 3:x + 3] = True  # thick
    dark[s.top:s.bottom + 2, x - 10:x - 8] = True  # thin, before it
    for side, wanted in ((-1, dots_before), (1, dots_after)):
        if wanted:
            cx = x - 18 if side < 0 else x + 10
            for middle in (1.5, 2.5):
                cy = int(s.top + middle * SP)
                yy, xx = np.ogrid[-4:5, -4:5]
                dark[cy - 4:cy + 5, cx - 4:cx + 5] |= yy ** 2 + xx ** 2 <= 16


def test_dots_before_the_lines_end_a_repeat_and_after_them_begin_one():
    dark = np.zeros((300, 600), bool)
    staves = [_staff(dark, 40), _staff(dark, 160)]
    for s in staves:
        _sign(dark, s, 200, True, False)
        _sign(dark, s, 400, False, True)
        _sign(dark, s, 500, True, True)
    assert [repeats.at_barline(dark, staves, x) for x in (200, 400, 500)] == ["end", "start", "both"]


def test_a_thick_line_alone_or_digits_beside_it_are_no_repeat():
    dark = np.zeros((300, 600), bool)
    staves = [_staff(dark, 40), _staff(dark, 160)]
    for s in staves:
        _sign(dark, s, 200, False, False)  # the end of a piece
        _sign(dark, s, 400, False, False)
        dark[s.top + SP:s.top + 3 * SP, 406:416] = True  # a digit of a new time, in the middle of the staff
    assert repeats.at_barline(dark, staves, 200) is None and repeats.at_barline(dark, staves, 400) is None
