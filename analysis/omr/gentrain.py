"""Training pages: random scores engraved by Verovio in several music fonts, degraded like scans, at 300 dpi; with every
head's centre and kind, and every staff. Usage: gentrain.py <out folder> <first seed> <count>"""

import io
import json
import random
import re
import sys
from pathlib import Path
from xml.etree import ElementTree as ET

import numpy as np
import resvg_py
import verovio
from PIL import Image, ImageFilter
from scipy import ndimage

sys.path.insert(0, str(Path(__file__).parent))
import varkern

NS = {"s": "http://www.w3.org/2000/svg"}
FONTS = ["Leipzig", "Bravura", "Gootville", "Leland"]
KIND = {"1": "whole", "2": "half", "breve": "whole"}
ACCID = {"s": "sharp", "f": "flat", "n": "natural"}
WIDTH = {"sharp": 1.0, "flat": 0.9, "natural": 0.67}  # in spaces


def nums(s):
    return [float(v) for v in re.findall(r"[-\d.]+", s)]


def pages(seed, out):
    rng = random.Random(seed)
    tk = verovio.toolkit()
    tk.setOptions(
        {
            "pageWidth": 2100,
            "pageHeight": 2970,
            "scale": rng.randint(18, 34),
            "adjustPageHeight": False,
            "footer": "none",
            "header": "none",
            "font": rng.choice(FONTS),
            "svgAdditionalAttribute": ["note@dur", "staff@n", "accid@accid"],
            "pageMarginLeft": 120,
            "pageMarginRight": 80,
            "spacingStaff": rng.choice([4, 5, 7, 9]),
            "spacingSystem": rng.choice([6, 10, 14]),
            "spacingLinear": rng.choice([0.08, 0.12, 0.2]),
            "spacingNonLinear": rng.choice([0.4, 0.5, 0.6]),
            "staffLineWidth": rng.choice([0.15, 0.2, 0.26, 0.3]),
            "stemWidth": rng.choice([0.15, 0.24, 0.3]),
            "justifyVertically": False,
        }
    )
    tk.loadData(varkern.score(seed))
    found = []
    for p in range(1, min(3, tk.getPageCount()) + 1):
        svg = tk.renderToSVG(p)
        root = ET.fromstring(svg)
        inner = root.find("s:svg", NS)
        vb = nums(inner.get("viewBox"))
        W = float(root.get("width")[:-2])
        m = root.find(".//s:g[@class='page-margin']", NS)
        tx, ty = nums(m.get("transform"))[:2]
        heads, staves, accids = [], [], []
        for st in m.iter("{%s}g" % NS["s"]):
            if "staff" not in (st.get("class") or "").split():
                continue
            lines = [nums(q.get("d"))[1] for q in st.findall("s:path", NS)][:5]
            if len(lines) < 5:
                continue
            top, bottom = min(lines) + ty, max(lines) + ty
            staves.append([top, bottom])
            for nt in st.iter("{%s}g" % NS["s"]):
                if "note" not in (nt.get("class") or "").split():
                    continue
                u = nt.find("s:g[@class='notehead']/s:use", NS)
                if u is None:
                    continue
                x, y = nums(u.get("transform"))[:2]
                heads.append([x + tx, y + ty, KIND.get(nt.get("data-dur"), "filled"), len(staves) - 1])
            for ac in st.iter("{%s}g" % NS["s"]):
                if "accid" not in (ac.get("class") or "").split() or ac.get("data-accid") not in ACCID:
                    continue
                u = ac.find("s:use", NS)
                if u is not None:
                    x, y = nums(u.get("transform"))[:2]
                    accids.append([x + tx, y + ty, ACCID[ac.get("data-accid")]])
        # head x in the svg is its left edge: its middle is half a head further (a head is about 1.18 spaces wide)
        dpi = 600
        img = Image.open(
            io.BytesIO(bytes(resvg_py.svg_to_bytes(svg_string=svg, width=int(W / 96 * dpi), background="white")))
        ).convert("L")
        sx = img.width / vb[2]
        sp_units = np.median([(b - a) / 4 for a, b in staves])
        a = np.asarray(img.filter(ImageFilter.GaussianBlur(rng.uniform(0.5, 1.4))), np.float32)
        a = a + np.random.default_rng(seed * 10 + p).normal(0, rng.uniform(8, 28), a.shape)
        small = np.asarray(
            Image.fromarray(np.clip(a, 0, 255).astype(np.uint8)).resize(
                (img.width // 2, img.height // 2), Image.BILINEAR
            )
        )
        dark = small < rng.uniform(115, 175)
        r = rng.random()
        if r < 0.3:
            dark = ndimage.binary_dilation(dark)  # heavy print, as in old scores
        elif r < 0.45:
            dark = ndimage.binary_erosion(dark, structure=np.ones((2, 2)))  # thin print
        Image.fromarray((~dark).astype(np.uint8) * 255).convert("1").save(out / f"p{seed:04d}-{p}.png")
        k = sx / 2  # svg units -> pixels at 300 dpi
        half_head = 0.59 * sp_units
        found.append(
            {
                "file": f"p{seed:04d}-{p}.png",
                "staves": [[a_ * k, b_ * k] for a_, b_ in staves],
                "heads": [[(x + half_head) * k, y * k, kind, s] for x, y, kind, s in heads],
                "accids": [[(x + WIDTH[kind] * sp_units / 2) * k, y * k, kind] for x, y, kind in accids],
            }
        )
    return found


if __name__ == "__main__":
    out = Path(sys.argv[1])
    out.mkdir(exist_ok=True)
    first, count = int(sys.argv[2]), int(sys.argv[3])
    for seed in range(first, first + count):
        try:
            for f in pages(seed, out):
                (out / f["file"]).with_suffix(".json").write_text(json.dumps(f))
        except Exception as e:
            print("seed", seed, "failed:", e)
