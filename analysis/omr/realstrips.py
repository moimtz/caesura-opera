"""Strips from real pages, labelled by the reader itself where it is sure: only bars that add up to their metre (and
were not copied from another staff), with the symbols the reading used there. Accidentals are not checked by the sum,
so their maps are left out of the loss (`masked` in the json).

Usage: realstrips.py <scores folder> <out prefix>. Pages: runs of five from the four tuning operas, never the pages
the rhythm is measured on (`OPERAS`), and never the operas kept for the held-out test."""

import json
import sys
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
CLASSES = ["filled", "half", "whole", "sharp", "flat", "natural", "breve", "grace", "rest_whole", "rest_half",
           "rest_quarter", "rest_8th", "rest_16th", "rest_32nd", "dot", "flag_1", "flag_2", "flag_3", "tremolo_1",
           "tremolo_2", "tremolo_3", "tuplet_3", "beam_1", "beam_2", "beam_3", "beam_4"]  # as gentrain.CLASSES

DPI = 300
# pages in each score, and the first pages of its runs of five that the rhythm is measured on
OPERAS = {"don_giovanni": (496, [60, 150]), "le_nozze_di_figaro": (427, [90, 200]), "rigoletto": (431, [40, 180]),
          "gianni_schicchi": (157, [27, 90])}
RUNS_EACH = 8


def runs() -> list[tuple[str, int]]:
    out = []
    for name, (count, measured) in OPERAS.items():
        firsts = np.linspace(0.08 * count, 0.92 * count, RUNS_EACH).astype(int)
        for f in firsts:
            if all(f + 5 <= m - 1 or f >= m + 5 for m in measured):  # 1-based pages m..m+4 are measured
                out.append((name, int(f)))
    return out


def page_dark(pdf: str, page: int) -> np.ndarray:
    """The page as the reader sees it: made straight when it bends."""
    from caesura_analysis.score import layout, pages
    img = layout._load(pdf, page, DPI)
    dark = img < 140
    raw = [pages.exact(s, dark) for s in pages.staves(pdf, page, DPI)]
    straight = pages.straighten(img, raw, pages.bends(raw, dark))
    return straight < 140 if straight is not img else dark


def one_run(job):
    from caesura_analysis.score import headnet, layout, rhythm
    folder, name, first = job
    pdf = str(Path(folder) / f"{name}.pdf")
    found, time = [], None
    for p in range(first - 1, first + 4):
        pm = layout.build(pdf, p, DPI, words=[], notes="heads", label_ocr=False, band_ocr=False)
        if not pm.systems:
            continue
        systems, time, _ = rhythm.read_page(pdf, pm, time)
        dark = page_dark(pdf, p)
        for sb in systems:
            rooms = [rhythm.metre_length(q) for q in sb.times]
            for s in sb.staves:
                if s.values is None:
                    continue
                picture, k, top = headnet.strip(dark, s)
                sp = s.spacing
                # its own rows: halfway to the staves above and below (theirs are not labelled here)
                above = [o.bottom for o in pm.staves if o.bottom < s.top]
                below = [o.top for o in pm.staves if o.top > s.bottom]
                r0 = max(0, int(((s.top + max(above)) / 2 - top) * k)) if above else 0
                r1 = min(picture.shape[0], int(((s.bottom + min(below)) / 2 - top) * k)) if below else picture.shape[0]
                for (x0, x1), evs, room in zip(sb.edges, sb.events[s.index], rooms):
                    if not evs or not rhythm.sums(evs, room) or any(e.borrowed for e in evs) or all(e.rest for e in evs):
                        continue
                    chords = [c for c in s.values.chords if x0 <= c.x < x1]
                    size = {}
                    for c in s.values.chords:
                        size[c.group] = size.get(c.group, 0) + 1
                    rests = [q for q in s.values.rests if x0 <= q.x < x1]
                    pts = [(h.x, h.y, "grace" if h.grace else h.kind) for c in chords for h in c.heads]
                    pts += [(q.x, q.y, q.kind) for q in rests]
                    # the beams at the tip of each beamed stem, as the reading counted them
                    pts += [(c.stem_x, c.tip, f"beam_{min(c.beams, 4)}") for c in chords
                            if c.stem_x is not None and c.beams and c.group >= 0 and size[c.group] > 1]
                    marks = [m for m in s.marks if x0 <= m.cx < x1]
                    dotted = [(h.x, h.y) for c in chords if c.dots for h in c.heads] + [(q.x, q.y) for q in rests if q.dots]
                    for m in marks:
                        near_stem = [c for c in chords if c.stem_x is not None and abs(m.cx - c.stem_x) <= 1.6 * sp]
                        if m.kind == "dot" and any(0.3 * sp <= m.cx - x <= 2.4 * sp and abs(m.cy - y) <= 1.0 * sp
                                                   for x, y in dotted):
                            pts.append((m.cx, m.cy, "dot"))
                        elif m.kind.startswith("flag_") and any(c.beams == int(m.kind[-1]) and (c.group < 0 or size[c.group] == 1)
                                                                 for c in near_stem):
                            pts.append((m.cx, m.cy, m.kind))
                        elif m.kind.startswith("tremolo_") and near_stem:
                            pts.append((m.cx, m.cy, m.kind))
                        elif m.kind == "tuplet_3" and any(c.tuplet == 3 for c in chords):
                            pts.append((m.cx, m.cy, m.kind))
                    a = max(0, int((x0 - s.left - 0.6 * sp) * k))
                    b = min(picture.shape[1], int((x1 - s.left + 0.6 * sp) * k) + 1)
                    if b - a < 40:
                        continue
                    piece = (picture[:, a:b] * 255).astype(np.uint8)
                    labels = [((x - s.left) * k - a, (y - top) * k, CLASSES.index(kind)) for x, y, kind in pts
                              if r0 <= (y - top) * k < r1]
                    found.append((piece, labels, r0, r1))
    return name, first, found


if __name__ == "__main__":
    out = Path(sys.argv[2])
    pieces, index, marks_all, at = [], [], [], 0
    jobs = runs()
    print(len(jobs), "runs of five pages", flush=True)
    with ProcessPoolExecutor(4) as ex:
        for name, first, found in ex.map(one_run, [(sys.argv[1], *j) for j in jobs]):
            print(name, first, len(found), "bars", flush=True)
            for piece, labels, r0, r1 in found:
                index.append({"at": at, "width": piece.shape[1], "first": len(marks_all), "count": len(labels),
                              "rows": [r0, r1]})
                marks_all += [(x + at, y, c) for x, y, c in labels]
                pieces.append(piece)
                at += piece.shape[1]
    np.save(out.with_suffix(".npy"), np.concatenate(pieces, axis=1))
    np.save(out.with_suffix(".marks.npy"), np.array(marks_all, np.float32).reshape(-1, 3))
    masked = [CLASSES.index(k) for k in ("sharp", "flat", "natural")]
    out.with_suffix(".json").write_text(json.dumps({"classes": CLASSES, "strips": index, "masked": masked}))
    counts = np.bincount(np.array([m[2] for m in marks_all], int), minlength=len(CLASSES))
    print(len(index), "bars,", at, "columns;", {c: int(n) for c, n in zip(CLASSES, counts) if n})
