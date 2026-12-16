"""Where each bar is on its page and when it sounds, for the app to show the score beside the recording."""

from __future__ import annotations

from typing import Any

from caesura_analysis.tasks.score_cuts import follow
from caesura_analysis.tasks.score_cuts.events import Score
from caesura_analysis.tasks.score_cuts.join import bar_times


def bars(score: Score, w: follow.Walk) -> list[list[float]]:
    """[time, page, left, top, right, bottom] of each bar, in order; pages from 1, sides as shares of the page.
    The time of a bar that was jumped over is null: it was not heard. The courtesy signs
    at the end of a system are no bar."""
    starts = bar_times(w, len(score.bars))
    out: list[list[Any]] = []
    for k, bar in enumerate(score.bars):
        if bar.page not in score.sheets or any((p, s) == (bar.page, bar.system) and abs(x - bar.x0) <= 20 for p, s, x in score.announced):
            continue
        unheard = k + 1 < len(starts) and starts[k + 1] <= starts[k]
        width, height, systems = score.sheets[bar.page]
        top, bottom = systems[bar.system]
        out.append([None if unheard else round(float(starts[k]), 2), bar.page + 1, *(round(float(min(1.0, max(0.0, x))), 4) for x in (
            bar.x0 / width, top / height, bar.x1 / width, bottom / height))])
    return out
