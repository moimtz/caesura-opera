"""A scanned page is seldom flat: its staves bend, and it is made straight before it is read."""

import numpy as np

from caesura_analysis.score import pages

SP = 12


def _page(drop: float) -> tuple[np.ndarray, list[pages.Staff]]:
    """Two staves whose lines go down `drop` pixels from left to right."""
    dark = np.zeros((400, 1200), bool)
    staves = []
    for top in (100, 260):
        for k in range(5):
            for x in range(60, 1140):
                y = int(round(top + k * SP + drop * (x - 600) / 1080))
                dark[y:y + 2, x] = True
        staves.append(pages.Staff(top, top + 4 * SP, 60, 1140))
    return dark, staves


def test_a_bent_page_is_made_straight():
    dark, staves = _page(8)
    shifts = pages.bends(staves, dark)
    assert shifts[0][100] < -2.5 and shifts[0][1100] > 2.5  # higher at the left, lower at the right
    straight = pages.straighten(dark.astype(np.uint8), staves, shifts).astype(bool)
    assert (dark[:, 80:1120].mean(axis=1) >= 0.9).sum() == 0
    assert (straight[:, 80:1120].mean(axis=1) >= 0.9).sum() >= 10  # each of the ten lines now runs along one row


def test_a_flat_page_stays_as_it_is():
    dark, staves = _page(0)
    shifts = pages.bends(staves, dark)
    assert max(float(np.abs(s).max()) for s in shifts) < 1
    picture = dark.astype(np.uint8)
    assert pages.straighten(picture, staves, shifts) is picture
