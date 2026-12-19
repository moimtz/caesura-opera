"""Detection quality of the network on held-out training-like pages, class by class: found, false, and how far off.
Usage: valnet.py <pages folder> <model.onnx>"""

import collections
import json
import sys
from pathlib import Path

import numpy as np
import onnxruntime
from PIL import Image
from scipy import ndimage

sys.path.insert(0, str(Path(__file__).parent))
from gentrain import CLASSES  # noqa: E402
from strips import strip_of  # noqa: E402

SURE, NEAR = 0.35, 5  # least likelihood of a peak; pixels (half a space) from the true centre

sess = onnxruntime.InferenceSession(sys.argv[2])
tot, hit, false = collections.Counter(), collections.Counter(), collections.Counter()
off = collections.defaultdict(list)
for f in sorted(Path(sys.argv[1]).glob("*.json")):
    d = json.loads(f.read_text())
    if "marks" not in d:
        continue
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
        maps = 1 / (1 + np.exp(-sess.run(None, {"strip": x})[0][0, :, :, :w]))
        truth = [((xx - left) * k, (yy - a) * k, CLASSES.index(kd)) for xx, yy, kd, _s in d["marks"]]
        for c in range(min(len(CLASSES), maps.shape[0])):
            m = maps[c]
            peaks = [(y, x_) for y, x_ in zip(*np.nonzero((m >= SURE) & (m == ndimage.maximum_filter(m, 5))))
                     if 15 <= y < 165]
            used = set()
            for tx, ty, _ in (t for t in truth if t[2] == c and 15 <= t[1] < 165):  # well inside the strip
                tot[c] += 1
                near = [(abs(px - tx) + abs(py - ty), i) for i, (py, px) in enumerate(peaks)
                        if i not in used and abs(px - tx) < NEAR and abs(py - ty) < NEAR]
                if near:
                    i = min(near)[1]
                    used.add(i)
                    hit[c] += 1
                    off[c].append(abs(peaks[i][0] - ty) + abs(peaks[i][1] - tx))
            # a peak near a true mark of this class already taken, or near one outside the band, is not counted false
            false[c] += sum(1 for i, (py, px) in enumerate(peaks) if i not in used and not any(
                t[2] == c and abs(px - t[0]) < NEAR and abs(py - t[1]) < NEAR for t in truth))
for c, name in enumerate(CLASSES):
    if tot[c] or false[c]:
        print(f"{name:13s} {tot[c]:6d}  found {hit[c] / max(1, tot[c]):6.1%}  false {false[c]:5d}"
              f"  ({false[c] / max(1, hit[c] + false[c]):5.1%} of peaks)  off {np.mean(off[c]) if off[c] else 0:.2f} px")
