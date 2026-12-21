"""How well the reader reads rhythm, on pages made by `bench.py` (their `.rhythm.json` is the truth).

For every note of the truth whose head the reader found: is its length right, and does it begin where it should in its bar.
For every bar of the truth that the reader found: are all its notes and rests right (onset and length), and does what the
reader read in it add up to its metre with nothing made up. Rests and grace notes are counted apart. On pages without a
truth (`--sums`), only the last measure can be taken: how many bars add up to their metre. That one is the deliverable's.

Run it with the reader's environment, from `analysis/`:
    python omr/valrhythm.py <folder> [glob] [--json out.json]
    python omr/valrhythm.py --sums <score.pdf> <first page> <last page>     (1-based pages)
"""

from __future__ import annotations

import collections
import json
import sys
from concurrent.futures import ProcessPoolExecutor
from fractions import Fraction
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from caesura_analysis.score import layout, pitches, rhythm  # noqa: E402

DPI = 300


def read_pages(pdf: str, pages: list[int]) -> list[dict]:
    """What the reader makes of some pages: per staff, per bar, its events (in inches, quarter notes as text)."""
    out, time = [], None
    for p in pages:
        pm = layout.build(pdf, p, DPI, words=[], notes="heads", label_ocr=False, band_ocr=False)
        staves = []
        spans = list(pitches.spans(pm))
        guessed = rhythm.guess_time([(s, edges) for _, members, edges in spans for s in members])
        for _system, members, edges in spans:
            found = {s.index: pitches.written(s, edges) for s in members}
            first = rhythm.first_place([w for f in found.values() for w in f])
            printed = next((s.time for s in members if s.time), None)
            time = printed or time or guessed  # none printed nor carried: the length most bars add up to
            room = rhythm.metre_length(time)
            for s in members:
                bars = rhythm.bars(s, edges, found[s.index], room, first)
                staves.append({
                    "top": s.top / DPI, "bottom": s.bottom / DPI, "spacing": s.spacing / DPI,
                    "bars": [{"x0": x0 / DPI, "x1": x1 / DPI, "room": str(room), "sums": rhythm.sums(evs, room),
                              "events": [{"onset": str(e.onset), "length": str(e.length), "read": e.read, "voice": e.voice,
                                          "x": e.x / DPI if e.x is not None else None,
                                          "heads": [[n.head.x / DPI, n.head.y / DPI] for n in e.notes]} for e in evs]}
                             for (x0, x1), evs in zip(edges, bars)],
                })
        out.append({"staves": staves})
    return out


def _file(pdf: str) -> tuple[str, list[dict], dict]:
    truth = json.loads(Path(pdf).with_suffix(".rhythm.json").read_text())
    return pdf, read_pages(pdf, list(range(len(truth["pages"])))), truth


def label(e: dict) -> str:
    """A kind of note for the tallies: "8.", "16 triplet", "grace"."""
    if e["grace"]:
        return "grace"
    name = "whole bar" if e["dur"] == "measure" else f"{e['dur']}{'.' * e['dots']}"
    return name + (" triplet" if e["tuplet"] else "")


def compare(pages: list[dict], truth: dict, tally: dict) -> None:
    for mine, true in zip(pages, truth["pages"]):
        # staves by their height on the page
        staff_of: dict[int, dict] = {}
        for k, t in enumerate(true["staves"]):
            sp = (t["bottom"] - t["top"]) / 4
            near = [(abs(s["top"] - t["top"]), s) for s in mine["staves"] if abs(s["top"] - t["top"]) < 0.6 * sp]
            if near:
                staff_of[k] = min(near, key=lambda q: q[0])[1]
        # bars: the reader's bar that covers most of the true one
        bar_of: dict[tuple[int, str], dict] = {}
        for b in true["bars"]:
            s = staff_of.get(b["staff"])
            tally["bars"] += 1
            if s is None:
                continue
            width = b["right"] - b["left"]
            best = max(s["bars"], key=lambda r: min(r["x1"], b["right"]) - max(r["x0"], b["left"]), default=None)
            if best and min(best["x1"], b["right"]) - max(best["x0"], b["left"]) >= 0.5 * width:
                bar_of[(b["staff"], b["measure"])] = best
                tally["bars found"] += 1
                tally["metre right"] += Fraction(best["room"]) == Fraction(b["length_q"])
                tally[f"metre {b['metre']}"] += 1
                tally[f"metre {b['metre']} right"] += Fraction(best["room"]) == Fraction(b["length_q"])
        # heads: each true head to the nearest unused head the reader found on that staff
        event_of_head: dict[int, tuple[dict, dict]] = {}
        for k, s in staff_of.items():
            used = set()
            sp = (s["bottom"] - s["top"]) / 4
            mine_heads = [(h, ev, br) for br in s["bars"] for ev in br["events"] for h in ev["heads"]]
            for e in (e for e in true["events"] if e["staff"] == k):
                for h in e["heads"]:
                    near = [(abs(m[0][0] - h["x"]) + abs(m[0][1] - h["y"]), i) for i, m in enumerate(mine_heads)
                            if i not in used and abs(m[0][0] - h["x"]) < 0.7 * sp and abs(m[0][1] - h["y"]) < 0.5 * sp]
                    if near:
                        i = min(near)[1]
                        used.add(i)
                        event_of_head[id(h)] = (mine_heads[i][1], mine_heads[i][2])
        # notes: length and onset of each true event against the reader's event of its first head found
        for e in true["events"]:
            if e["kind"] not in ("note", "chord"):
                continue
            kind = label(e)
            tally[f"notes {kind}"] += 1
            hit = next((event_of_head[id(h)] for h in e["heads"] if id(h) in event_of_head), None)
            if hit is None:
                continue
            ev, br = hit
            tally[f"found {kind}"] += 1
            want = Fraction(0) if e["grace"] else Fraction(e["length_q"])
            right = Fraction(ev["length"]) == want
            tally[f"length right {kind}"] += right
            if bar_of.get((e["staff"], e["measure"])) is br:
                tally[f"onset right {kind}"] += Fraction(ev["onset"]) == Fraction(e["onset_q"])
        # rests: a rest the reader read, near it, as long
        for e in true["events"]:
            if e["kind"] != "rest" or "x" not in e:
                continue
            kind = label(e)
            tally[f"rests {kind}"] += 1
            br = bar_of.get((e["staff"], e["measure"]))
            s = staff_of.get(e["staff"])
            if br is None or s is None:
                continue
            sp = (s["bottom"] - s["top"]) / 4
            if any(ev["read"] and not ev["heads"] and ev["x"] is not None and abs(ev["x"] - e["x"]) < 1.2 * sp
                   and Fraction(ev["length"]) == Fraction(e["length_q"]) for ev in br["events"]):
                tally[f"rest right {kind}"] += 1
        # whole bars: every true event (no grace notes) the same as what the reader read, and nothing made up
        by_bar = collections.defaultdict(set)
        for e in true["events"]:
            if e["kind"] in ("note", "chord", "rest") and not e["grace"]:
                by_bar[(e["staff"], e["measure"])].add((Fraction(e["onset_q"]), Fraction(e["length_q"]),
                                                        e["kind"] == "rest"))
        regular = {(b["staff"], b["measure"]) for b in true["bars"] if b["regular"]}
        for key, want in by_bar.items():
            br = bar_of.get(key)
            if key not in regular or br is None:
                continue
            tally["bars compared"] += 1
            got = {(Fraction(ev["onset"]), Fraction(ev["length"]), not ev["heads"]) for ev in br["events"] if ev["read"]}
            made_up = any(not ev["read"] for ev in br["events"])
            tally["bar right"] += got == want and not made_up
            notes = {w for w in want if not w[2]}
            if notes:  # bars with notes: is every one of them right, and none too many
                tally["bars with notes"] += 1
                tally["bar notes right"] += notes == {(o, n, r) for o, n, r in
                                                      ((Fraction(ev["onset"]), Fraction(ev["length"]), False)
                                                       for ev in br["events"] if ev["heads"])}
        for s in mine["staves"]:
            for br in s["bars"]:
                tally["bars read"] += 1
                tally["bars that sum"] += br["sums"]


def report(tally: collections.Counter, title: str) -> None:
    def share(a: str, b: str) -> str:
        return f"{tally[a] / tally[b]:6.1%}" if tally[b] else "     -"

    notes = sum(v for k, v in tally.items() if k.startswith("notes "))
    found = sum(v for k, v in tally.items() if k.startswith("found "))
    right = sum(v for k, v in tally.items() if k.startswith("length right "))
    onset = sum(v for k, v in tally.items() if k.startswith("onset right "))
    rests = sum(v for k, v in tally.items() if k.startswith("rests "))
    rests_ok = sum(v for k, v in tally.items() if k.startswith("rest right "))
    print(f"{title}: {notes} notes, {rests} rests, {tally['bars']} bars")
    print(f"   notes found {found / max(1, notes):6.1%}   length right {right / max(1, found):6.1%} of those found   "
          f"onset right {onset / max(1, found):6.1%}")
    print(f"   rests read right {rests_ok / max(1, rests):6.1%}")
    print(f"   bars found {share('bars found', 'bars')}   metre right {share('metre right', 'bars found')}   "
          f"bar right {share('bar right', 'bars compared')}   notes of the bar right {share('bar notes right', 'bars with notes')}")
    print(f"   bars that sum (as read, nothing made up) {share('bars that sum', 'bars read')}")
    metres = sorted(k.split(" ")[1] for k in tally if k.startswith("metre ") and not k.endswith(" right"))
    print("   metre right, by metre: " + ", ".join(f"{m} {share(f'metre {m} right', f'metre {m}')}" for m in metres))
    kinds = sorted({k.split(" ", 1)[1] for k in tally if k.startswith("notes ")},
                   key=lambda k: -tally[f"notes {k}"])
    for k in kinds:
        n = tally[f"notes {k}"]
        print(f"      {k:14s} {n:6d}   found {share('found ' + k, 'notes ' + k)}   length right "
              f"{share('length right ' + k, 'found ' + k)}")
    for k in sorted({k.split(" ", 1)[1] for k in tally if k.startswith("rests ")}, key=lambda k: -tally[f"rests {k}"]):
        print(f"      rest {k:9s} {tally['rests ' + k]:6d}   read right {share('rest right ' + k, 'rests ' + k)}")


def run(folder: str, pattern: str = "*.pdf", out: str | None = None) -> collections.Counter:
    files = sorted(str(f) for f in Path(folder).glob(pattern) if f.with_suffix(".rhythm.json").exists())
    tally: collections.Counter = collections.Counter()
    with ProcessPoolExecutor(7) as ex:
        for pdf, pages, truth in ex.map(_file, files):
            compare(pages, truth, tally)
    report(tally, f"{folder}/{pattern}")
    if out:
        Path(out).write_text(json.dumps(dict(tally), indent=1))
    return tally


def sums_only(pdf: str, first: int, last: int) -> None:
    tally: collections.Counter = collections.Counter()
    for page in read_pages(pdf, list(range(first - 1, last))):
        for s in page["staves"]:
            for br in s["bars"]:
                if any(ev["heads"] for ev in br["events"]):
                    tally["bars read"] += 1
                    tally["bars that sum"] += br["sums"]
    print(f"{pdf} pages {first}-{last}: {tally['bars read']} bars with notes, "
          f"{tally['bars that sum'] / max(1, tally['bars read']):.1%} add up to their metre")


if __name__ == "__main__":
    if sys.argv[1] == "--sums":
        sums_only(sys.argv[2], int(sys.argv[3]), int(sys.argv[4]))
    else:
        rest = [a for a in sys.argv[2:] if not a.startswith("--")]
        out = sys.argv[sys.argv.index("--json") + 1] if "--json" in sys.argv else None
        rest = [a for a in rest if a != out]
        run(sys.argv[1], rest[0] if rest else "*.pdf", out)
