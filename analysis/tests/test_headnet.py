"""The network that finds black heads: the two heads of a second, stuck together across the stem, are two."""

import numpy as np
import pytest
from PIL import Image, ImageDraw, ImageFont

from caesura_analysis.score import headnet, symbols

SP = 16


class S:
    top, bottom, left, right, spacing = 160, 160 + 4 * SP, 40, 760, float(SP)


@pytest.mark.skipif(not headnet.available(), reason="no model or no onnxruntime")
def test_a_second_is_two_heads():
    img = Image.new("L", (800, 400), 255)
    d = ImageDraw.Draw(img)
    font = ImageFont.truetype(str(symbols.FONT), 4 * SP)
    s = S()
    for k in range(5):
        d.line((s.left, s.top + k * SP, s.right, s.top + k * SP), fill=0, width=2)
    d.text((56, s.top + 3 * SP), chr(0xE050), font=font, fill=0, anchor="ls")  # G clef
    # a second: G and A, the A on the other side of the stem; and a plain note after it
    d.text((300, s.top + 3 * SP), chr(0xE0A4), font=font, fill=0, anchor="ls")
    d.text((300 + 18, s.top + 2.5 * SP), chr(0xE0A4), font=font, fill=0, anchor="ls")
    d.line((318, s.top + 3 * SP, 318, s.top - 0.5 * SP), fill=0, width=2)
    d.text((500, s.top + 2 * SP), chr(0xE0A4), font=font, fill=0, anchor="ls")
    d.line((518, s.top + 2 * SP, 518, s.top - 1.5 * SP), fill=0, width=2)
    dark = np.asarray(img) < 140
    heads, _, _ = headnet.read(dark, s, 120)
    found = sorted((round((h.x - 300) / SP), round((h.y - s.top) / (SP / 2))) for h in heads if h.kind == "filled")
    assert found == [(1, 6), (2, 5), (13, 4)]
