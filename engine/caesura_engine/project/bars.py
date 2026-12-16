"""The bars of the score in time, and the corrections that the user makes on the page.

The analysis gives the bars: [time, page, left, top, right, bottom], with time null in those it did not hear. The corrections
are kept apart, one after another, and done again over the bars each time they are asked for: so the last one can be undone, and
all of them outlive a new analysis of the same score. A correction finds its bar by a point of the page:

- {"op": "time", "page", "x", "y", "time"}: that bar begins at that moment. The bars near it move with it, less the further they
  are, and never past another bar corrected before;
- {"op": "split", ...}: there is a barline at that point;
- {"op": "join", ...}: there is no barline between that bar and the next one of its system."""

from __future__ import annotations

from contextlib import suppress
from dataclasses import dataclass
from typing import Any

from caesura_engine.project.edit import EditError

NEAR = 20.0  # seconds around a corrected bar that move with it, at least
QUICKEST = 0.4  # seconds: bars that were not heard are only placed where they fit
NARROWEST = 0.008  # share of the page


@dataclass
class Bar:
    time: float | None
    page: int
    left: float
    top: float
    right: float
    bottom: float
    fixed: bool = False  # its time was corrected

    def row(self) -> list[Any]:
        return [None if self.time is None else round(self.time, 3), self.page, self.left, self.top, self.right, self.bottom,
                int(self.fixed)]


def _find(bars: list[Bar], edit: dict[str, Any]) -> int:
    page, x, y = int(edit["page"]), float(edit["x"]), float(edit["y"])
    for i, b in enumerate(bars):
        if b.page == page and b.left <= x <= b.right and b.top - 0.02 <= y <= b.bottom + 0.02:
            return i
    raise EditError("there is no bar at that point of the page")


def _known(bars: list[Bar], i: int, step: int, fixed: bool = False) -> int | None:
    """The nearest bar before (step -1) or after (step 1) with a time, or with one corrected."""
    i += step
    while 0 <= i < len(bars):
        if bars[i].time is not None and (bars[i].fixed or not fixed):
            return i
        i += step
    return None


def _set_time(bars: list[Bar], i: int, time: float) -> None:
    before, after = _known(bars, i, -1, True), _known(bars, i, 1, True)
    floor = bars[before].time if before is not None else None
    roof = bars[after].time if after is not None else None
    if time < 0 or floor is not None and time <= floor or roof is not None and time >= roof:
        raise EditError("another bar corrected before contradicts this: undo it first")
    near = [k for k in (_known(bars, i, 1), _known(bars, i, -1)) if k is not None]
    old = bars[i].time if bars[i].time is not None else bars[near[0]].time if near else time
    by = time - old
    reach = max(NEAR, 3 * abs(by))
    back = min(reach, old - (floor or 0.0))
    ahead = min(reach, roof - old) if roof is not None else reach
    for k, b in enumerate(bars):
        if k == i or b.time is None or b.fixed:
            continue
        away, long = (old - b.time, back) if k < i else (b.time - old, ahead)
        b.time += by * max(0.0, 1 - away / long) if long > 0 else 0.0
        b.time = min(b.time, time) if k < i else max(b.time, time)
    bars[i].time, bars[i].fixed = time, True
    if before is not None:
        _fill(bars, before, i)
    if after is not None:
        _fill(bars, i, after)


def _fill(bars: list[Bar], first: int, last: int) -> None:
    """Between two corrected bars, those not heard get a time when there is room for them."""
    k = first
    while k < last:
        end = _known(bars, k, 1)
        if end is None or end > last:
            return
        missing = end - k - 1
        step = (bars[end].time - bars[k].time) / (missing + 1)
        if missing and step >= QUICKEST:
            for j in range(1, missing + 1):
                bars[k + j].time = bars[k].time + j * step
        k = end


def apply(raw: list[list[Any]], edits: list[dict[str, Any]]) -> list[Bar]:
    """The bars with their corrections. Those that no longer find their bar, after a new analysis, are passed over."""
    bars = [Bar(*b[:6]) for b in raw]
    for edit in edits:
        with suppress(EditError):
            change(bars, edit)
    return bars


def change(bars: list[Bar], edit: dict[str, Any]) -> None:
    op = edit.get("op")
    i = _find(bars, edit)
    b = bars[i]
    if op == "time":
        _set_time(bars, i, float(edit["time"]))
    elif op == "split":
        x = float(edit["x"])
        if min(x - b.left, b.right - x) < NARROWEST:
            raise EditError("there is a barline there already")
        after = _known(bars, i, 1)
        time = None
        if b.time is not None:
            end = bars[after].time if after is not None else b.time + 2
            time = b.time + (end - b.time) * (x - b.left) / (b.right - b.left)
        bars.insert(i + 1, Bar(time, b.page, x, b.top, b.right, b.bottom))
        b.right = x
    elif op == "join":
        n = bars[i + 1] if i + 1 < len(bars) else None
        if n is None or n.page != b.page or abs(n.top - b.top) > 1e-6:
            raise EditError("there is no next bar in this system")
        b.right = n.right
        b.time = b.time if b.time is not None else n.time
        del bars[i + 1]
    else:
        raise EditError(f"unknown correction: {op}")


def corrected(kept: dict[str, Any], edit: dict[str, Any]) -> dict[str, Any]:
    """The score map with one more correction, or with the last one undone ({"op": "undo"}) or none ({"op": "clear"})."""
    edits = list(kept.get("edits", []))
    if edit.get("op") == "undo":
        edits = edits[:-1]
    elif edit.get("op") == "clear":
        edits = []
    else:
        clean = {k: edit[k] for k in ("op", "page", "x", "y", "time") if k in edit}
        change(apply(kept["bars"], edits), clean)  # refused here if it cannot be done
        edits.append(clean)
    return {**kept, "edits": edits}


def shown(kept: dict[str, Any] | None) -> dict[str, Any]:
    """What the app gets: the bars as they are now, each with 1 at the end if its time was corrected."""
    if not kept:
        return {"bars": [], "edits": 0}
    return {"bars": [b.row() for b in apply(kept["bars"], kept.get("edits", []))], "edits": len(kept.get("edits", []))}
