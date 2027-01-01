"""Beatbox to drums: finds the hits, tells the player's own sounds apart, and lays them on rows."""
import numpy as np
import soxr

from .listen import find_lag, place

KINDS = ["kick", "snare", "hat", "cymbal"]
LETTER = {"kick": "B", "snare": "S", "hat": "H", "cymbal": "C"}
SR, HOP, WIN = 32000, 160, 640  # 5 ms steps, 20 ms windows
SLICES = [(-1, 4), (4, 10), (10, 20), (20, 36)]  # frames after the hit
LOUDER = {"kick": 64, "snare": 60, "hat": 40, "cymbal": 52}


def spectrum(x, rate):
    """Loudness in 24 bands, each 5 ms, in dB."""
    x = np.asarray(x, dtype=np.float32)
    if rate != SR:
        x = soxr.resample(x, rate, SR)
    x = np.pad(x, (WIN // 2, WIN))
    frames = np.lib.stride_tricks.sliding_window_view(x, WIN)[::HOP] * np.hanning(WIN)
    power = np.abs(np.fft.rfft(frames, 1024)) ** 2
    hz = np.fft.rfftfreq(1024, 1 / SR)
    mel = np.linspace(2595 * np.log10(1 + 50 / 700), 2595 * np.log10(1 + 15000 / 700), 26)
    edges = 700 * (10 ** (mel / 2595) - 1)
    bank = np.array([np.clip(np.minimum((hz - a) / (b - a), (c - hz) / (c - b)), 0, None)
                     for a, b, c in zip(edges, edges[1:], edges[2:])])
    bank[bank.sum(1) == 0, 1] = 1
    return 10 * np.log10(power @ (bank / bank.sum(1, keepdims=True)).T + 1e-9)


def find_hits(bands, gap=0.09, quiet=26, jump=4, sudden=0.22, drop=0):
    """Frames where a sound starts. `drop`: how far (dB) the background must lie under steady playing. `gap`: closest two hits can be, in seconds.
    `quiet`: how far below the strong hits (dB) one may be and still count.
    `jump`: how much louder (dB) it must be than the sound before it. `sudden`: compared to the sharpest hits."""
    if len(bands) < 10:
        return []
    floor = np.minimum(np.percentile(bands, 15, axis=0), np.median(bands, axis=0) - drop)
    level = np.maximum(bands, np.maximum(floor + 8, bands.max() - 65))
    rise = np.clip(level[3:] - level[:-3], 0, 30).mean(axis=1)
    rise = np.r_[0, 0, rise, 0]  # centred on the rise
    loud = 10 * np.log10((10 ** (bands / 10)).sum(axis=1))
    strength = rise.copy()
    step, hits = int(gap / 0.005), []
    typical = np.percentile(np.sort(strength)[-max(20, len(strength) // 40):], 60)
    limit = max(1.5, sudden * typical)
    for i in np.argsort(-strength):
        if strength[i] < limit:
            break
        if all(abs(i - h) >= step for h in hits):
            hits.append(int(i))
    hits.sort()
    peaks = np.array([loud[h:h + 16].max() for h in hits])
    if not len(hits):
        return []
    top = np.percentile(peaks, 80)
    out = []
    for h, p in zip(hits, peaks):
        before = loud[max(0, h - 8):max(1, h - 2)].min() if h > 2 else -90
        if p > top - quiet and p > before + jump:
            out.append(h)
    return out


def features(bands, hit, after):
    """The shape of one hit; nan for parts the next hit has already covered."""
    start = bands[max(0, hit - 1):min(hit + 10, after)]
    top = 10 * np.log10((10 ** (start / 10)).sum(axis=1)).max() if len(start) else 0
    out = []
    for a, b in SLICES:
        a, b = max(0, hit + a), hit + b
        if b > after + 2 or b > len(bands):
            b = min(after - 1, len(bands))
        piece = bands[a:b]
        out.append(np.maximum(piece.mean(axis=0) - top, -50) if len(piece) >= 3 else np.full(bands.shape[1], np.nan))
    return np.concatenate(out)


def hits_of(x, rate, gap=0.09, quiet=26):
    """(time, features, loudness in dB) for every hit."""
    bands = spectrum(x, rate)
    found = find_hits(bands, gap, quiet)
    loud = 10 * np.log10((10 ** (bands / 10)).sum(axis=1))
    return [(h * HOP / SR, features(bands, h, b), float(loud[h:h + 16].max())) for h, b in zip(found, [*found[1:], len(bands)])]


def examples_of(x, rate):
    """Separate sounds made for teaching: faint stray noises are not examples."""
    return hits_of(x, rate, 0.09, 14)


class Ear:
    """Knows one player's sounds from a few examples of each."""

    def __init__(self, examples):
        self.kinds = [k for k in KINDS if len(examples.get(k, []))]
        sets = [np.array(examples[k]) for k in self.kinds]
        everything = np.concatenate(sets)
        fill = np.nanmean(everything, axis=0)
        sets = [np.where(np.isnan(s), np.nanmean(np.where(np.isnan(s).all(0), fill, s), axis=0), s) for s in sets]
        self.middle = np.array([s.mean(axis=0) for s in sets])
        apart = np.concatenate([s - m for s, m in zip(sets, self.middle)])
        n = max(1, len(apart) - len(sets))
        cov = apart.T @ apart / n
        self.cov = 0.5 * cov + 0.5 * np.diag(np.diag(cov)) + 40 * np.eye(len(cov))
        self.sets = sets

    def odds(self, found):
        """The chance of each kind for each hit. The sounds drift from how they were taught once
        they are in a beat, so the examples are pulled gently towards the hits of the beat."""
        f = np.array(found)
        seen, inverse = ~np.isnan(f), {}

        def chances(middle):
            out = []
            for row, ok in zip(f, seen):
                key = ok.tobytes()
                if key not in inverse:
                    inverse[key] = np.linalg.inv(self.cov[np.ix_(ok, ok)])
                d = row[ok] - middle[:, ok]
                score = -0.15 * np.einsum("ij,jk,ik->i", d, inverse[key], d)
                p = np.exp(score - score.max())
                out.append(p / p.sum())
            return np.array(out)

        p = chances(self.middle)
        for _ in range(3):
            p = chances((8 * self.middle + p.T @ np.where(seen, f, 0)) / (8 + p.T @ seen))
        return p

    def mixed_up(self):
        """Which taught sounds could be taken for another: {kind: (right, count, other kind)}."""
        out = {}
        for i, kind in enumerate(self.kinds):
            wrong = []
            for j, f in enumerate(self.sets[i]):
                rest = {k: np.delete(s, j, 0) if k == kind else s for k, s in zip(self.kinds, self.sets)}
                best = self.kinds[int(Ear(rest).odds([f])[0].argmax())]
                if best != kind:
                    wrong.append(best)
            n = len(self.sets[i])
            out[kind] = (n - len(wrong), n, max(set(wrong), key=wrong.count) if wrong else None)
        return out


def agreed(hits, rows, size):
    """One loop of `size` rows that the repeats agree on, and how well they do (0 to 1)."""
    repeats = max(1, rows // size)
    votes = {}
    for h in hits:
        votes.setdefault(h["row"] % size, []).append(h)
    grid, fits = {}, 0.0
    for r, same in votes.items():
        odds = np.sum([h["odds"] for h in same], axis=0)
        k = int(odds.argmax())
        blocks = len({h["row"] // size for h in same})
        if blocks * 2 > repeats or (repeats == 2 and blocks == 1):
            grid[r] = {KINDS[k]: float(np.mean([h["push"] for h in same]))}
            if blocks * 2 > repeats:
                fits += sum(min(1, 1.5 * h["odds"][k]) for h in same)
    missing = sum(repeats - len({h["row"] // size for h in votes[r]}) for r in grid) if repeats > 1 else 0
    return grid, fits / max(1, len(hits) + missing)


def listen(x, rate, zero, ear, bpm=125.0, speed=6, beat=4, bar_beats=4, loop=None):
    """What was beatboxed. `loop`: bars to repeat; None lets it choose; 0 keeps the take as played.
    grid: {row: {kind: loudness 0.5 to 1}} for one loop."""
    row, bar = speed * 2.5 / bpm, beat * bar_beats
    out = {"bpm": bpm, "speed": speed, "rows_per_beat": beat, "bar_rows": bar, "hits": [], "grid": {}, "bars": 0, "loop": 0, "warnings": []}
    x = np.asarray(x, dtype=np.float32)
    if len(x) and float(np.mean(np.abs(x) > 0.995)) > 0.0005:
        out["warnings"].append("The microphone was too loud and distorted: turn it down or move back.")
    found = [h for h in hits_of(x, rate, min(0.09, max(0.055, 0.7 * row))) if h[0] > zero - 0.6 * row]
    if not found:
        out["warnings"].append("No drum sounds were found.")
        return out
    starts = np.array([h[0] - zero for h in found])
    lag = find_lag(starts, row)
    rows = place(starts - lag, row, 1, 0.12)
    odds = np.zeros((len(found), len(KINDS)))
    odds[:, [KINDS.index(k) for k in ear.kinds]] = ear.odds([h[1] for h in found])
    if bar_beats == 4:  # where a drummer puts them: only tips the doubtful ones
        for o, r in zip(odds, rows):
            o[0] *= 1.6 if r % bar == 0 else 1
            o[1] *= 1.6 if r % bar in (beat, 3 * beat) else 1
        odds /= odds.sum(1, keepdims=True)
    best = odds.argmax(1)
    loud = np.array([h[2] for h in found])
    for i, r in enumerate(rows):
        if r < 0:
            continue
        push = 10 ** ((loud[i] - np.median(loud[best == best[i]])) / 40)
        out["hits"].append({"row": int(r), "kind": KINDS[best[i]], "sure": round(float(odds[i].max()), 2), "odds": odds[i],
                            "push": float(np.clip(0.85 * push, 0.5, 1)), "late_ms": round(1000 * float(starts[i] - lag - r * row))})
    out["late_ms"] = round(lag * 1000)
    hits = out["hits"]
    if not hits:
        return out
    bars = max(h["row"] for h in hits) // bar + 1
    if bars > 1 and [h["row"] % bar for h in hits if h["row"] // bar == bars - 1] in ([0], [0, 1]):
        bars -= 1  # a last hit on the one, to finish
        out["hits"] = hits = [h for h in hits if h["row"] < bars * bar]
    out["bars"] = bars
    tail = [h["row"] % bar for h in hits if h["row"] // bar == bars - 1]
    whole = bars - 1 if bars > 2 and max(tail) < bar // 2 else bars  # stopped halfway through a bar
    if loop is None:
        fits = {n: agreed([h for h in hits if h["row"] < whole // n * n * bar], whole // n * n * bar, n * bar)[1] for n in (1, 2, 4) if whole >= 2 * n}
        out["fits"] = {n: round(v, 2) for n, v in fits.items()}
        top = max(fits.values(), default=0)
        loop = next((n for n, v in fits.items() if v > 0.7 and v > top - 0.05), 0)
    if loop and loop <= whole:
        n = whole // loop * loop
        out["grid"] = agreed([h for h in hits if h["row"] < n * bar], n * bar, loop * bar)[0]
        out["loop"] = loop
    else:
        out["grid"] = {h["row"]: {h["kind"]: h["push"]} for h in hits}
        out["loop"] = bars
        out["as_played"] = True
    out["grid"] = dict(sorted(out["grid"].items()))
    return out


def steady_hat(grid):
    """A drummer's hi-hat goes on under the bass drum and snare; one mouth cannot."""
    return {r: d if "hat" in d or "cymbal" in d or r % 2 else d | {"hat": 0.7} for r, d in grid.items()}
