"""Benchmark pages: a score in Humdrum **kern engraved by Verovio, degraded like a scan, with the whole truth of each page.

Two files go beside each PDF:
- `<name>.json`: every notehead (page by page) with its staff, place, step and MIDI pitch, as the older measures read it;
- `<name>.rhythm.json`: what a reader of rhythm must find. For each page, its staves, its measures (where each one begins and
  ends on each staff, and its metre) and every event (note, chord or rest) of every voice: written value, dots, tuplet,
  grace, where it begins in the bar and how long it lasts, in quarter notes, and where its heads or its rest are drawn.

Durations are worked out from Verovio's MEI, not from its timing: each voice of each measure must add up to the metre, or
the measure is marked `irregular` (an upbeat, or something the import did not keep), and left out of the measures.

Usage: bench.py <score.krn> <out.pdf> <first page> <pages> [scale] [seed]
"""

from __future__ import annotations

import io
import json
import re
import sys
from fractions import Fraction
from pathlib import Path
from xml.etree import ElementTree as ET

import numpy as np
import pymupdf
import resvg_py
import verovio
from PIL import Image, ImageFilter

SVG = "{http://www.w3.org/2000/svg}"
MEI = "{http://www.music-encoding.org/ns/mei}"
XML_ID = "{http://www.w3.org/XML/1998/namespace}id"
STEP = "cdefgab"
LENGTH = {"long": Fraction(16), "breve": Fraction(8)}  # other values: 4 / dur quarter notes
DPI = 600


def nums(s: str) -> list[float]:
    return [float(v) for v in re.findall(r"[-\d.]+", s)]


def value(dur: str | None, dots: int = 0) -> Fraction:
    """A written value in quarter notes: "4" with one dot is 3/2."""
    if dur is None:
        return Fraction(0)
    base = LENGTH.get(dur) or Fraction(4, int(dur))
    return base * (2 - Fraction(1, 2**dots))


def _metre(el: ET.Element, now: tuple[int, int]) -> tuple[int, int]:
    """The metre a scoreDef, staffDef or meterSig sets, or the one in force."""
    count, unit = el.get("meter.count") or el.get("count"), el.get("meter.unit") or el.get("unit")
    if count is None:
        sig = el.find(f"{MEI}meterSig")
        if sig is not None:
            count, unit = sig.get("count"), sig.get("unit")
    if count is None or unit is None or not count.isdigit():
        return now
    return int(count), int(unit)


def timeline(mei: str) -> tuple[dict, dict]:
    """From the MEI: each measure (number, metre, length, regular or not) and each event with its value and its onset.

    Events are notes, chords, rests (also whole-bar rests) and invisible spaces; a note inside a chord is not an event
    but one of its heads."""
    root = ET.fromstring(mei)
    measures: dict[str, dict] = {}
    events: dict[str, dict] = {}
    metre = (4, 4)
    for el in root.iter():
        tag = el.tag.replace(MEI, "")
        if tag in ("scoreDef", "staffDef"):
            metre = _metre(el, metre)
        elif tag == "measure":
            mid = el.get(XML_ID)
            full = Fraction(4 * metre[0], metre[1])
            measures[mid] = {"id": mid, "n": el.get("n"), "metre": f"{metre[0]}/{metre[1]}", "length": str(full),
                             "regular": True}
            for staff in el.findall(f"{MEI}staff"):
                for layer in staff.findall(f"{MEI}layer"):
                    at = _walk(layer, Fraction(0), Fraction(1), events, mid, int(staff.get("n")),
                               int(layer.get("n") or 1), full)
                    if at != full:
                        measures[mid]["regular"] = False
    return measures, events


def _walk(el: ET.Element, at: Fraction, ratio: Fraction, events: dict, measure: str, staff: int, layer: int,
          full: Fraction) -> Fraction:
    """Lays out the children of a layer, beam, tuplet or tremolo from `at`; returns where they end."""
    for child in el:
        tag = child.tag.replace(MEI, "")
        if tag == "tuplet":
            num, base = int(child.get("num") or 3), int(child.get("numbase") or 2)
            at = _walk(child, at, ratio * Fraction(base, num), events, measure, staff, layer, full)
        elif tag in ("beam", "graceGrp", "bTrem", "ligature"):
            at = _walk(child, at, ratio, events, measure, staff, layer, full)
        elif tag == "fTrem":  # two notes that alternate: together they last as long as one of them
            start = at
            for k, inner in enumerate(child):
                if inner.tag.replace(MEI, "") in ("note", "chord"):
                    _walk_one(inner, start, ratio, events, measure, staff, layer, full)
                    if k == 0:
                        at = start + events[inner.get(XML_ID)]["length_q"]
            # the second note of the pair begins where the tremolo begins, like the first
        elif tag in ("note", "chord", "rest", "mRest", "space", "mSpace", "multiRest"):
            at = _walk_one(child, at, ratio, events, measure, staff, layer, full)
    return at


def _walk_one(el: ET.Element, at: Fraction, ratio: Fraction, events: dict, measure: str, staff: int, layer: int,
              full: Fraction) -> Fraction:
    tag = el.tag.replace(MEI, "")
    dots = int(el.get("dots") or 0)
    grace = el.get("grace") is not None
    if tag in ("mRest", "mSpace", "multiRest"):
        length, written = full, None
    else:
        written = el.get("dur") or (el.find(f"{MEI}note").get("dur") if el.find(f"{MEI}note") is not None else None)
        length = Fraction(0) if grace else value(written, dots) * ratio
    kind = {"chord": "chord", "note": "note", "rest": "rest", "mRest": "rest"}.get(tag, "space")
    if tag == "space" and el.get("type") == "straddle":
        kind = "straddle"
    heads = [n.get(XML_ID) for n in el.iter(f"{MEI}note")] if tag in ("chord", "note") else []
    events[el.get(XML_ID)] = {"id": el.get(XML_ID), "kind": kind, "measure": measure, "staff": staff, "layer": layer,
                              "dur": written if tag not in ("mRest", "mSpace", "multiRest") else "measure",
                              "dots": dots, "grace": grace, "tuplet": str(ratio) if ratio != 1 else None,
                              "onset_q": at, "length_q": length, "heads": heads}
    return at + length


def engrave(krn: str, out: Path, first: int = 0, count: int = 8, scale: int = 30, seed: int = 0,
            font: str | None = None) -> dict:
    """Writes `out` (a PDF of degraded pages) and both truths beside it; returns a summary."""
    tk = verovio.toolkit()
    options = {
        "pageWidth": 2100, "pageHeight": 2970, "scale": scale, "adjustPageHeight": False, "footer": "none",
        "header": "none", "condense": "auto", "condenseFirstPage": True,
        "svgAdditionalAttribute": ["note@pname", "note@oct", "note@dur", "staff@n"],
        "pageMarginLeft": 120, "pageMarginRight": 80, "spacingStaff": 5, "spacingSystem": 10,
        "justifyVertically": False, "spacingLinear": 0.12, "spacingNonLinear": 0.5, "systemMaxPerPage": 2,
        "staffLineWidth": 0.26, "stemWidth": 0.24, "barLineWidth": 0.4,
    }
    if font:
        options["font"] = font
    tk.setOptions(options)
    tk.loadData(krn)
    tk.renderToMIDI()
    measures, events = timeline(tk.getMEI())
    rng = np.random.default_rng(seed)
    doc = pymupdf.open()
    heads_out, rhythm_out = [], []
    last = min(tk.getPageCount(), first + count)
    for p in range(first + 1, last + 1):
        svg = tk.renderToSVG(p)
        page = _page(svg, measures, events, tk)
        img = Image.open(io.BytesIO(bytes(resvg_py.svg_to_bytes(svg_string=svg, width=int(page["w_px"]),
                                                                background="white")))).convert("L")
        # a scan: a little blur, noise and a tilt; then black and white
        a = img.filter(ImageFilter.GaussianBlur(0.8 * DPI / 600)).rotate(float(rng.uniform(-0.3, 0.3)),
                                                                          resample=Image.BICUBIC, fillcolor=255)
        arr = np.asarray(a, float) + rng.normal(0, 18, (a.height, a.width))
        bw = Image.fromarray(((arr > 150) * 255).astype(np.uint8)).convert("1")
        buf = io.BytesIO()
        bw.save(buf, format="PNG")
        sheet = doc.new_page(width=page["w_pt"], height=page["h_pt"])
        sheet.insert_image(sheet.rect, stream=buf.getvalue())
        heads_out.append(page.pop("heads"))
        for k in ("w_px", "w_pt", "h_pt"):
            page.pop(k)
        rhythm_out.append(page)
    doc.save(out)
    out.with_suffix(".json").write_text(json.dumps(heads_out))
    out.with_suffix(".rhythm.json").write_text(json.dumps({"pages": rhythm_out}, default=str))
    irregular = sum(not m["regular"] for m in measures.values())
    return {"pages": len(rhythm_out), "heads": sum(map(len, heads_out)), "measures": len(measures),
            "irregular": irregular, "straddle": sum(e["kind"] == "straddle" for e in events.values())}


def _page(svg: str, measures: dict, events: dict, tk) -> dict:
    """The truth of one engraved page, in inches from the page's top left corner."""
    root = ET.fromstring(svg)
    inner = root.find(f"{SVG}svg")
    vb = nums(inner.get("viewBox"))
    width, height = float(root.get("width")[:-2]), float(root.get("height")[:-2])  # pixels at 96 dpi
    w_px = width / 96 * DPI
    k = w_px / vb[2] / DPI  # svg units -> inches
    margin = root.find(f".//{SVG}g[@class='page-margin']")
    tx, ty = nums(margin.get("transform"))[:2]
    staves, bars, found, heads = [], [], [], []
    seen_staves: dict[tuple[int, int], int] = {}  # (system, staff n) -> index on the page
    system = -1
    for g in margin.iter(f"{SVG}g"):
        cls = (g.get("class") or "").split()
        if "system" in cls:
            system += 1
        if "measure" not in cls:
            continue
        mid = g.get("id")
        for st in g.findall(f"{SVG}g"):
            if "staff" not in (st.get("class") or "").split():
                continue
            lines = [nums(q.get("d")) for q in st.findall(f"{SVG}path")][:5]
            if len(lines) < 5:
                continue
            ys = [ln[1] for ln in lines]
            top, bottom = (min(ys) + ty) * k, (max(ys) + ty) * k
            left, right = (min(ln[0] for ln in lines) + tx) * k, (max(ln[2] for ln in lines) + tx) * k
            sp = (bottom - top) / 4
            n = int(st.get("data-n") or 0)
            key = (system, n)
            if key not in seen_staves:
                seen_staves[key] = len(staves)
                staves.append({"system": system, "n": n, "top": top, "bottom": bottom})
            index = seen_staves[key]
            m = measures.get(mid, {})
            bars.append({"measure": mid, "n": m.get("n"), "metre": m.get("metre"), "length_q": m.get("length"),
                         "regular": m.get("regular", False), "staff": index, "left": left, "right": right})
            for el in st.iter(f"{SVG}g"):
                ev = events.get(el.get("id"))
                if ev is None or ev["kind"] == "straddle":
                    continue
                item = {key_: ev[key_] for key_ in ("id", "kind", "layer", "dur", "dots", "grace", "tuplet")}
                item.update(staff=index, measure=mid, onset_q=str(ev["onset_q"]), length_q=str(ev["length_q"]),
                            heads=[])
                if ev["kind"] in ("rest",):
                    use = el.find(f"{SVG}use")
                    if use is not None:
                        x, y = nums(use.get("transform"))[:2]
                        item.update(x=(x + tx) * k + 0.5 * sp, y=(y + ty) * k)
                for nid in ev["heads"]:
                    nt = next((q for q in el.iter(f"{SVG}g") if q.get("id") == nid), None)
                    u = nt.find(f"{SVG}g[@class='notehead']/{SVG}use") if nt is not None else None
                    if u is None:
                        continue
                    x, y = nums(u.get("transform"))[:2]
                    hx, hy = (x + tx) * k + 0.59 * sp, (y + ty) * k
                    step = int(nt.get("data-oct")) * 7 + STEP.index(nt.get("data-pname"))
                    midi = tk.getMIDIValuesForElement(nid).get("pitch")
                    item["heads"].append({"x": hx, "y": hy, "step": step, "midi": midi})
                    heads.append({"staff": n, "x": hx, "y": hy, "top": top, "bottom": bottom, "step": step,
                                  "dur": nt.get("data-dur"), "midi": midi, "chord": ev["kind"] == "chord",
                                  "grace": ev["grace"]})
                if item["heads"]:
                    item["x"] = min(h["x"] for h in item["heads"])
                if ev["kind"] in ("note", "chord") and not item["heads"]:
                    continue
                found.append(item)
    return {"staves": staves, "bars": bars, "events": found, "heads": heads,
            "w_px": w_px, "w_pt": width * 72 / 96, "h_pt": height * 72 / 96}


if __name__ == "__main__":
    src, out = Path(sys.argv[1]), Path(sys.argv[2])
    first, count = int(sys.argv[3]), int(sys.argv[4])
    scale = int(sys.argv[5]) if len(sys.argv) > 5 else 30
    seed = int(sys.argv[6]) if len(sys.argv) > 6 else 0
    print(out, engrave(src.read_text(encoding="utf-8"), out, first, count, scale, seed))
