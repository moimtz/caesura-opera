"""Staff strips at 10 px a space, 18 spaces high, with the centre of every mark and its class.

Usage: strips.py <pages folder> <out prefix>
Writes <out>.npy (every strip side by side, 180 rows, read from disk while training: it is too big for memory),
<out>.marks.npy (x on that long strip, y, class) and <out>.json (where each strip begins, how wide, and its marks)."""

import json
import sys
from pathlib import Path

import numpy as np
from PIL import Image

sys.path.insert(0, str(Path(__file__).parent))
from gentrain import CLASSES  # noqa: E402

SP, HIGH = 10, 18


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
    files = sorted(Path(sys.argv[1]).glob("*.json"))
    out = Path(sys.argv[2])
    pieces, index, marks_all = [], [], []
    at = 0
    for f in files:
        d = json.loads(f.read_text())
        if "marks" not in d:
            continue
        dark = np.asarray(Image.open(f.with_suffix(".png")).convert("L")) < 128
        seen = []
        for top, bottom in d["staves"]:  # the engraver gives a staff once for each bar
            if any(abs(top - t) < 3 for t in seen):
                continue
            seen.append(top)
            img, k, a, left = strip_of(dark, top, bottom)
            pts = [((x - left) * k + at, (y - a) * k, CLASSES.index(kind)) for x, y, kind, _s in d["marks"]
                   if 0 <= (y - a) * k < SP * HIGH]
            index.append({"at": at, "width": img.shape[1], "first": len(marks_all), "count": len(pts)})
            marks_all += pts
            pieces.append(img)
            at += img.shape[1]
    np.save(out.with_suffix(".npy"), np.concatenate(pieces, axis=1))
    np.save(out.with_suffix(".marks.npy"), np.array(marks_all, np.float32).reshape(-1, 3))
    out.with_suffix(".json").write_text(json.dumps({"classes": CLASSES, "strips": index}))
    counts = np.bincount(np.array([m[2] for m in marks_all], int), minlength=len(CLASSES))
    print(len(index), "strips,", at, "columns")
    print(", ".join(f"{c} {n}" for c, n in zip(CLASSES, counts)))
