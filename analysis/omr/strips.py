"""Staff strips at 10 px a space, 18 spaces high, with the heads' centres by kind. Usage: strips.py <pages> <out.npz>"""

import json
import sys
from pathlib import Path

import numpy as np
from PIL import Image

SP, HIGH = 10, 18
KINDS = {"filled": 0, "half": 1, "whole": 2, "sharp": 3, "flat": 4, "natural": 5}


def strip_of(dark: np.ndarray, top: float, bottom: float, left: int = 0, right: int | None = None):
    """The strip of a staff and the scale used: rows from 7 spaces above to 7 below."""
    sp = (bottom - top) / 4
    k = SP / sp
    mid = (top + bottom) / 2
    a, b = int(round(mid - HIGH / 2 * sp)), int(round(mid + HIGH / 2 * sp))
    right = dark.shape[1] if right is None else right
    piece = np.zeros((b - a, right - left), np.float32)
    ya, yb = max(0, a), min(dark.shape[0], b)
    piece[ya - a : yb - a] = dark[ya:yb, left:right]
    img = Image.fromarray((piece * 255).astype(np.uint8)).resize(
        (max(8, int(round(piece.shape[1] * k))), SP * HIGH), Image.BILINEAR
    )
    return np.asarray(img), k, a, left


if __name__ == "__main__":
    xs, ys = [], []
    for f in sorted(Path(sys.argv[1]).glob("*.json")):
        d = json.loads(f.read_text())
        dark = np.asarray(Image.open(f.with_suffix(".png")).convert("L")) < 128
        seen = []
        for top, bottom in d["staves"]:  # the engraver gives a staff once for each bar
            if any(abs(top - t) < 3 for t in seen):
                continue
            seen.append(top)
            img, k, a, left = strip_of(dark, top, bottom)
            marks = [h[:3] for h in d["heads"]] + d.get("accids", [])
            pts = [((x - left) * k, (y - a) * k, KINDS[kind]) for x, y, kind in marks if 0 <= (y - a) * k < SP * HIGH]
            xs.append(img)
            ys.append(np.array(pts, np.float32).reshape(-1, 3))
    np.savez_compressed(
        sys.argv[2], **{f"x{i}": x for i, x in enumerate(xs)}, **{f"y{i}": y for i, y in enumerate(ys)}, n=len(xs)
    )
    print(len(xs), "strips", sum(len(y) for y in ys), "heads")
