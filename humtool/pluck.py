"""Single notes on a guitar: each pluck starts one, however fast they repeat and whatever still rings underneath."""
from functools import lru_cache

import numpy as np
import soxr

from .drums import find_hits, spectrum

SR, SIZE = 11025, 8192
STEP = 0.005
GRID = np.arange(38, 77, 0.1)  # just under the low E, up to the high frets


HZ = np.fft.rfftfreq(SIZE, 1 / SR)
KEEP = (HZ > 65) & (HZ < 2400)


@lru_cache(None)
def _combs(width):
    """The overtones of every pitch in the grid, as wide as a note this short is blurred."""
    out = np.zeros((len(GRID), KEEP.sum()), dtype=np.float32)
    f = 440 * 2 ** ((GRID - 69) / 12)
    for k in range(12):
        out += 0.82**k * np.exp(-0.5 * ((HZ[KEEP] - (k + 1) * f[:, None]) / width) ** 2)
    return out / np.linalg.norm(out, axis=1, keepdims=True)


def _pitch(new, seconds):
    """The note that best explains these overtones, and how well it does."""
    y = np.sqrt(new[KEEP])
    y = np.maximum(0, y - np.median(y))
    if not y.any():
        return None
    fit = _combs(round(max(2.0, 0.6 / seconds) * 2) / 2) @ y / np.linalg.norm(y)
    best = int(fit.argmax())
    return float(GRID[best]), float(fit[best])


def plucks(x, rate, zero, row):
    """Notes as `listen` wants them: start, end, pitch and loudness, in seconds from `zero`."""
    x = np.asarray(x, dtype=np.float32)
    bands = spectrum(x, rate)
    hits = [h for h in find_hits(bands, max(0.07, 0.7 * row), 24, 2, 0.15) if h * STEP > zero - 2.5 * row]
    loud = 10 * np.log10((10 ** (bands / 10)).sum(axis=1))
    y = soxr.resample(x, rate, SR) if rate != SR else x

    def heard(a, b):
        piece = y[max(0, int(a * SR)):max(0, int(b * SR))]
        return np.abs(np.fft.rfft(piece * np.hanning(len(piece)), SIZE)) / max(1, len(piece)) if len(piece) > 200 else 0

    out = []
    for i, h in enumerate(hits):
        start, after = h * STEP, hits[i + 1] * STEP if i + 1 < len(hits) else len(x) / rate
        long = min(0.4, after - start - 0.02)
        if long < 0.05:
            continue
        now = heard(start + 0.015, start + 0.015 + long)
        fresh = np.maximum(0, now - 0.8 * heard(start - 0.01 - long, start - 0.01))  # leave out what was ringing already
        if (fresh**2).sum() < 0.1 * (now**2).sum():
            fresh = now
        found = _pitch(fresh, long)
        if found is None or found[1] < 0.45:  # a knock or a squeak, not a note
            continue
        peak = loud[h:h + 20].max()
        gone = np.flatnonzero(loud[h + 10:int(after / STEP)] < peak - 22)
        end = start + 0.05 + gone[0] * STEP if len(gone) else after
        out.append({"start": start - zero, "end": min(end, after) - zero, "pitch": found[0], "wobble": 0.0, "clarity": min(1.0, 0.3 + found[1]),
                    "db": float(peak), "feel": [], "slide": 0.0})
    return out
