"""Detection quality of the network on held-out training-like pages: per class, found / missed / false, and offsets."""

import collections
import json
import sys
from pathlib import Path

import numpy as np
import onnxruntime
from PIL import Image
from scipy import ndimage

sys.path.insert(0, str(Path(__file__).parent))
from strips import KINDS, strip_of

NAMES = {v: k for k, v in KINDS.items()}
sess = onnxruntime.InferenceSession(sys.argv[2])
tot = collections.Counter()
hit = collections.Counter()
false = collections.Counter()
dy = collections.defaultdict(list)
dx = collections.defaultdict(list)
for f in sorted(Path(sys.argv[1]).glob("*.json")):
    d = json.loads(f.read_text())
    dark = np.asarray(Image.open(f.with_suffix(".png")).convert("L")) < 128
    seen = []
    for top, bottom in d["staves"]:
        if any(abs(top - t) < 3 for t in seen):
            continue
        seen.append(top)
        img, k, a, left = strip_of(dark, top, bottom)
        w = img.shape[1]
        x = np.zeros((1, 1, 180, (w + 7) // 8 * 8), np.float32)
        x[0, 0, :, :w] = img / 255
        m = 1 / (1 + np.exp(-sess.run(None, {"strip": x})[0][0, :, :, :w]))
        marks = [h[:3] for h in d["heads"]] + d.get("accids", [])
        truth = [
            ((xx - left) * k, (yy - a) * k, KINDS[kd]) for xx, yy, kd in marks if 15 <= (yy - a) * k < 165
        ]  # well inside
        for group in ((0, 1, 2), (3, 4, 5)):
            best = m[list(group)].max(axis=0)
            peaks = [
                (y, x)
                for y, x in zip(*np.nonzero((best >= 0.35) & (best == ndimage.maximum_filter(best, 5))))
                if 15 <= y < 165
            ]
            used = set()
            for tx, ty, tk in [t for t in truth if t[2] in group]:
                tot[tk] += 1
                c = [
                    (abs(px - tx) + abs(py - ty), i)
                    for i, (py, px) in enumerate(peaks)
                    if i not in used and abs(px - tx) < 5 and abs(py - ty) < 5
                ]
                if c:
                    i = min(c)[1]
                    used.add(i)
                    py, px = peaks[i]
                    got = group[int(np.argmax(m[list(group), py, px]))]
                    hit[(tk, got)] += 1
                    dy[tk].append(py - ty)
                    dx[tk].append(px - tx)
            for i, (py, px) in enumerate(peaks):
                if i not in used:
                    false[group[int(np.argmax(m[list(group), py, px]))]] += 1
for k in sorted(tot):
    right = hit[(k, k)]
    found = sum(v for (a, b), v in hit.items() if a == k)
    print(f"{NAMES[k]:8s} {tot[k]:5d} found {found / tot[k]:.1%} right kind {right / tot[k]:.1%} false {false[k]}",
          f" dy {np.mean(dy[k]):+.2f} +- {np.std(dy[k]):.2f} dx {np.mean(dx[k]):+.2f}")
