"""Places where the audio could be cut, and what each one looks like.

Candidates (on the frame grid): the end, start and lowest point of every dip of the level below its surroundings;
the end of every stretch of applause (the user cuts when the applause ends); the peaks of novelty (a change of
harmony or timbre, for cuts in continuous music). Candidates closer than MERGE seconds become one.
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np

from caesura_analysis.tasks.audio_cuts.features import Frames

MERGE = 0.25
DIP_DB = 8.0  # a dip: this many dB under the surroundings
APPLAUSE_MIN = 1.0  # seconds of noise-like sound
FEATURE_NAMES = [
    "depth", "dip_length", "level_before", "level_after", "rise", "flat_before", "flat_after", "applause_before",
    "applause_after", "novelty", "chroma_change", "timbre_change", "abs_level", "is_dip_end", "is_applause_end",
    "is_novelty", "is_dip_start", "is_dip_min", "is_rise", "rise_strength", "pause_length",
    "chroma_change_20", "timbre_change_20", "level_change_20",
    # where the candidate stands among its neighbours (a true cut is usually the strongest pause around)
    "rank_pause_30", "rank_pause_90", "rank_rise_30", "rank_rise_90", "rank_depth_30", "rank_depth_90",
    "rank_chroma_90", "quiet_percentile",
]
TYPES = ("dip_end", "applause_end", "novelty", "dip_start", "dip_min", "rise")
RISE_DB = 6.0  # the sound comes back this many dB above the pause before it


@dataclass
class Candidates:
    times: np.ndarray  # seconds
    features: np.ndarray  # (n, len(FEATURE_NAMES))
    kinds: list[set[str]]


def _smooth(x: np.ndarray, n: int) -> np.ndarray:
    if n <= 1:
        return x
    k = np.ones(n) / n
    return np.convolve(np.pad(x, (n // 2, n - 1 - n // 2), mode="edge"), k, mode="valid")


def _moving_median(x: np.ndarray, hop: float, half: float, step: float = 1.0) -> np.ndarray:
    """Median of x over ±half seconds, computed every `step` seconds and interpolated (fast for hours of audio)."""
    every = max(1, int(step / hop))
    centers = np.arange(0, len(x), every)
    w = int(half / hop)
    med = np.array([np.median(x[max(0, c - w):c + w + 1]) for c in centers])
    return np.interp(np.arange(len(x)), centers, med)


def _regions(mask: np.ndarray) -> list[tuple[int, int]]:
    """[start, end) frame ranges where mask is true."""
    d = np.diff(np.concatenate([[0], mask.astype(np.int8), [0]]))
    return list(zip(np.flatnonzero(d == 1), np.flatnonzero(d == -1)))


def novelty(f: Frames, half: float = 4.0, block: float = 0.5) -> tuple[np.ndarray, float]:
    """Foote novelty on blocks of `block` seconds (chroma + timbre), and the block length."""
    every = int(block / f.hop)
    n = len(f.level) // every
    if n < 4:
        return np.zeros(max(n, 1)), block
    feats = np.concatenate([f.chroma[: n * every].reshape(n, every, 12).mean(1),
                            0.5 * f.bands[: n * every].reshape(n, every, 8).mean(1) / 10], axis=1)
    feats = feats - feats.mean(0)
    feats /= np.linalg.norm(feats, axis=1, keepdims=True) + 1e-9
    w = max(2, int(half / block))
    nov = np.zeros(n)
    for i in range(w, n - w):
        a, b = feats[i - w:i], feats[i:i + w]
        within = (a @ a.T).mean() + (b @ b.T).mean()
        across = (a @ b.T).mean()
        nov[i] = max(0.0, within / 2 - across)
    return nov, block


def find(f: Frames) -> Candidates:
    hop = f.hop
    level = _smooth(f.level, int(0.25 / hop))
    context = _moving_median(level, hop, 15.0)
    flat = _smooth(f.flatness, int(1.0 / hop))
    applause = flat > max(0.12, 3 * float(np.median(f.flatness)))
    nov, block = novelty(f)

    events: list[tuple[float, str]] = []
    low = level < context - DIP_DB
    for a, b in _regions(low):
        if (b - a) * hop < 0.15:
            continue
        events += [(b * hop, "dip_end"), (a * hop, "dip_start"), ((a + int(np.argmin(level[a:b]))) * hop, "dip_min")]
    for a, b in _regions(applause):
        if (b - a) * hop >= APPLAUSE_MIN:
            events.append((b * hop, "applause_end"))
    # the sound comes back after a pause: peaks of (level over the next 0.5 s) - (lowest level in the 1.5 s before)
    w_after, w_before = int(0.5 / hop), int(1.5 / hop)
    ahead = _smooth(level, w_after)
    ahead = np.concatenate([ahead[w_after // 2:], np.full(w_after // 2, ahead[-1])])
    from numpy.lib.stride_tricks import sliding_window_view

    padded = np.concatenate([np.full(w_before, level[0]), level])
    before_min = sliding_window_view(padded, w_before).min(axis=1)[: len(level)]
    rise = ahead - before_min
    span_peak = int(0.5 / hop)
    for i in np.flatnonzero(rise > RISE_DB):
        lo, hi = max(0, i - span_peak), min(len(rise), i + span_peak + 1)
        if rise[i] == rise[lo:hi].max():
            events.append((i * hop, "rise"))
    if len(nov) > 2:
        thr = np.median(nov) + 2 * np.std(nov)
        peaks = [i for i in range(1, len(nov) - 1) if nov[i] > thr and nov[i] >= nov[i - 1] and nov[i] >= nov[i + 1]]
        events += [((i + 0.5) * block, "novelty") for i in peaks]

    events.sort()
    times: list[float] = []
    kinds: list[set[str]] = []
    for t, k in events:
        if times and t - times[-1] <= MERGE:
            kinds[-1].add(k)
        else:
            times.append(t)
            kinds.append({k})

    # features of each candidate
    n_frames = len(level)
    chroma, bands = f.chroma, f.bands

    def span(t: float, a: float, b: float) -> slice:
        return slice(int(np.clip((t + a) / hop, 0, n_frames - 1)), int(np.clip((t + b) / hop, 1, n_frames)))

    dip_len = np.zeros(n_frames)
    for a, b in _regions(low):
        dip_len[a:b] = (b - a) * hop
    rows = []
    for t, k in zip(times, kinds):
        i = int(np.clip(t / hop, 0, n_frames - 1))
        post = float(level[span(t, 0, 0.5)].mean())
        quiet = level[span(t, -10, 0)][::-1] < post - 10  # going back from the candidate
        pause = float(np.argmin(quiet) if not quiet.all() else len(quiet)) * hop if len(quiet) and quiet[0] else 0.0
        around = level[span(t, -1, 1)]
        before, after = level[span(t, -2, 0)], level[span(t, 0, 2)]
        c = context[i]
        ch_b, ch_a = chroma[span(t, -8, 0)].mean(0), chroma[span(t, 0, 8)].mean(0)
        cos = float(ch_b @ ch_a / (np.linalg.norm(ch_b) * np.linalg.norm(ch_a) + 1e-9))
        bd = float(np.linalg.norm(bands[span(t, -8, 0)].mean(0) - bands[span(t, 0, 8)].mean(0)))
        j = int(np.clip(t / block, 0, len(nov) - 1))
        rows.append([
            c - float(around.min()),
            float(dip_len[span(t, -1, 1)].max()),
            float(before.mean()) - c,
            float(after.mean()) - c,
            float(after.mean() - before.mean()),
            float(f.flatness[span(t, -3, 0)].mean()),
            float(f.flatness[span(t, 0, 3)].mean()),
            float(applause[span(t, -5, 0)].mean()),
            float(applause[span(t, 0, 5)].mean()),
            float(nov[max(0, j - 2):j + 3].max()) if len(nov) else 0.0,
            1.0 - cos,
            bd,
            float(around.min()),
            *[1.0 if name in k else 0.0 for name in TYPES],
            float(rise[i]),
            pause,
        ])
    base = np.array(rows, dtype=float) if rows else np.zeros((0, 21))
    times_arr = np.array(times)
    extra = []
    sorted_level = np.sort(level)
    for t, row in zip(times_arr, base):
        ch_b, ch_a = chroma[span(t, -20, 0)].mean(0), chroma[span(t, 0, 20)].mean(0)
        cos20 = float(ch_b @ ch_a / (np.linalg.norm(ch_b) * np.linalg.norm(ch_a) + 1e-9))
        bd20 = float(np.linalg.norm(bands[span(t, -20, 0)].mean(0) - bands[span(t, 0, 20)].mean(0)))
        lv20 = float(level[span(t, 0, 20)].mean() - level[span(t, -20, 0)].mean())
        extra.append([1.0 - cos20, bd20, lv20])
    extra = np.array(extra) if extra else np.zeros((0, 3))

    def rank(col: np.ndarray, half: float) -> np.ndarray:
        """Share of the candidates within ±half seconds whose value is below this one (1 = the strongest)."""
        out = np.zeros(len(col))
        lo = np.searchsorted(times_arr, times_arr - half)
        hi = np.searchsorted(times_arr, times_arr + half)
        for i in range(len(col)):
            window = col[lo[i]:hi[i]]
            out[i] = float(np.mean(window < col[i])) if len(window) > 1 else 1.0
        return out

    pause, rise_s, depth, chroma_ch = base[:, 20], base[:, 19], base[:, 0], extra[:, 0] if len(extra) else np.zeros(0)
    ranks = np.stack([rank(pause, 30), rank(pause, 90), rank(rise_s, 30), rank(rise_s, 90), rank(depth, 30),
                      rank(depth, 90), rank(chroma_ch, 90),
                      np.searchsorted(sorted_level, base[:, 12]) / max(1, len(sorted_level))], axis=1) \
        if len(base) else np.zeros((0, 8))
    feats = np.hstack([base, extra, ranks]) if len(base) else np.zeros((0, len(FEATURE_NAMES)))
    return Candidates(times_arr, feats, kinds)
