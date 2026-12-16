"""When each bar of the score sounds in the recording."""

from __future__ import annotations

import numpy as np

from caesura_analysis.tasks.score_cuts import follow


def bar_times(w: follow.Walk, count: int) -> np.ndarray:
    """When each bar begins in the recording; bars that were jumped over share the time of the next one played."""
    first = np.searchsorted(w.rows, np.arange(count) * follow.COLUMNS)
    return np.minimum(first, len(w.rows) - 1) * follow.STEP
