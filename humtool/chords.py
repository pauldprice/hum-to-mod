"""Strummed guitar to chords: which notes ring, which chord they make, where it changes, when it is struck."""
import numpy as np
import soxr

from .drums import find_hits, spectrum
from .hands import NAMES, SHAPES, grips, name  # noqa: F401
from .listen import find_lag, place

# how much better a rarer chord must fit before it is believed
RARE = {"": 0.0, "m": 0.0, "7": 0.05, "m7": 0.05, "maj7": 0.06, "sus4": 0.07, "sus2": 0.08}
CHORDS = [(root, kind) for kind in SHAPES for root in range(12)]
SR, SIZE, HOP = 11025, 4096, 512
STRUM = 2, 0.22, 20  # a strum may come while the last one still rings
LOW, HIGH = 38, 86  # notes looked for: just under a guitar's low E, up to its high frets


def _templates(shift=0.0):
    """What each single note looks like in the spectrum: its own pitch and its overtones."""
    hz = np.fft.rfftfreq(SIZE * 2, 1 / SR)
    keep = (hz > 70) & (hz < 3000)
    out = []
    for m in range(LOW, HIGH + 1):
        f, y = 440 * 2 ** ((m + shift - 69) / 12), np.zeros(keep.sum())
        for k in range(1, 13):
            y += 0.72 ** (k - 1) * np.exp(-0.5 * ((hz[keep] - k * f) / 2.6) ** 2)
        out.append(y / np.linalg.norm(y))
    return keep, np.array(out)


def notes(x, rate):
    """How strongly each note rings, every 46 ms: (times, frames x notes), and the guitar's tuning in semitones."""
    x = soxr.resample(np.asarray(x, dtype=np.float32), rate, SR) if rate != SR else np.asarray(x, dtype=np.float32)
    x = np.pad(x, (0, SIZE))
    frames = np.lib.stride_tricks.sliding_window_view(x, SIZE)[::HOP] * np.hanning(SIZE)
    s = np.abs(np.fft.rfft(frames, SIZE * 2)).astype(np.float32)
    # tuning: where the strong peaks sit between the semitones
    mean = s.mean(axis=0)
    hz = np.fft.rfftfreq(SIZE * 2, 1 / SR)
    peaks = [i for i in range(80, 900) if mean[i] == mean[i - 3:i + 4].max() and mean[i] > 2 * np.median(mean[max(0, i - 40):i + 40])]
    off = 0.0
    if peaks:
        at = []
        for i in peaks:
            a, b, c = np.log(mean[i - 1:i + 2] + 1e-9)
            at.append(hz[1] * (i + 0.5 * (a - c) / (a - 2 * b + c + 1e-9)))
        midi = 69 + 12 * np.log2(np.array(at) / 440)
        off = float(np.angle(np.sum(np.sqrt(mean[peaks]) * np.exp(2j * np.pi * midi))) / (2 * np.pi))
    keep, bank = _templates(off)
    s = np.sqrt(s[:, keep])  # brings out the quieter strings
    s -= np.minimum(s, np.median(s, axis=1, keepdims=True))
    bank = np.sqrt(bank)
    bank /= np.linalg.norm(bank, axis=1, keepdims=True)
    w, top, square = np.full((len(s), len(bank)), 0.1), s @ bank.T, bank @ bank.T
    for _ in range(40):  # which notes together make this sound
        w *= top / (w @ square + 0.05 * (1 + top.max(axis=1, keepdims=True)) + 1e-9)
    return np.arange(len(s)) * HOP / SR + SIZE / SR / 2, w, off


PITCH = np.arange(LOW, HIGH + 1)
BASS, HAND = PITCH < 54, PITCH <= 64  # what counts as a low note, and the notes that tell one hand shape from another
WHO, HOLDS, UNDER = grips(CHORDS, LOW, 64)
TONES = np.zeros((len(CHORDS), 12))
for _i, (_root, _kind) in enumerate(CHORDS):
    for _n, _step in enumerate(SHAPES[_kind]):
        TONES[_i, (_root + _step) % 12] = (1, 0.8, 0.9, 0.6)[_n]
TONES /= np.linalg.norm(TONES, axis=1, keepdims=True)


def fits(ring):
    """How well every chord fits these ringing notes, held the best way a hand can hold it."""
    chroma, bass = np.zeros(12), np.zeros(12)
    np.add.at(chroma, PITCH % 12, ring)
    np.add.at(bass, PITCH[BASS] % 12, ring[BASS])
    bass /= bass.sum() + 1e-9
    root = np.array([r for r, _ in CHORDS])[WHO]
    low = np.where(UNDER, 0.75 * (bass[root] + bass[(root + 7) % 12]), bass[root])
    hold = HOLDS @ ring[HAND] / (np.linalg.norm(ring[HAND]) + 1e-9)
    best = np.full(len(CHORDS), -np.inf)
    np.maximum.at(best, WHO, 0.25 * low + 0.25 * hold)
    return TONES @ chroma / (np.linalg.norm(chroma) + 1e-9) + best - np.array([RARE[k] for _, k in CHORDS])


def slots(x, rate, zero, slot, count):
    """The fit of every chord in each slot of `slot` seconds, and how loud the slot is."""
    t, w, off = notes(x, rate)
    t = t - zero
    table, loud = [], []
    for n in range(count):
        here = (t > n * slot + 0.06) & (t < (n + 1) * slot - 0.02)
        ring = w[here].mean(axis=0) if here.any() else np.zeros(len(PITCH))
        table.append(fits(ring))
        loud.append(ring.sum())
    return np.array(table), np.array(loud), off


def in_key(table):
    """The key that suits the whole take, as a bonus for each chord."""
    kinds = {0: 1, 5: 1, 7: 1}, {2: 1, 4: 1, 9: 1}
    bonuses = [np.array([kinds[k in ("m", "m7")].get((r - key) % 12, 0) for r, k in CHORDS], dtype=float) for key in range(12)]
    key = int(np.argmax([(table + 0.08 * b).max(axis=1).sum() for b in bonuses]))  # major keys; each shares its chords with a minor one
    return key, 0.04 * bonuses[key]


def line(table, change=0.12):
    """The likeliest chord of each slot: a change must be worth it."""
    total, back = table[0].copy(), []
    for row in table[1:]:
        k = int(total.argmax())
        jump = total[k] - change > total
        back.append(np.where(jump, k, np.arange(len(total))))
        total = np.where(jump, total[k] - change, total) + row
    k, out = int(total.argmax()), []
    for step in reversed([None, *back]):
        out.append(k)
        k = int(step[k]) if step is not None else k
    return out[::-1]


def plain(chord):
    """The chord without its extra colour, for comparing."""
    return chord[0], "m" if chord[1] in ("m", "m7") else ""


def listen(x, rate, zero, bpm=100.0, speed=6, beat=4, bar_beats=4, loop=None):
    """What was strummed. `loop`: bars to repeat; None lets it choose; 0 keeps the take as played.
    chords: one [root, kind] per slot (half a bar, or a whole bar of three). strums: {row in the bar: loudness}."""
    row, bar = speed * 2.5 / bpm, beat * bar_beats
    size = bar // 2 if bar_beats % 2 == 0 else bar
    out = {"bpm": bpm, "speed": speed, "rows_per_beat": beat, "bar_rows": bar, "slot_rows": size, "chords": [], "strums": {}, "bars": 0, "loop": 0, "warnings": []}
    x = np.asarray(x, dtype=np.float32)
    if len(x) and float(np.mean(np.abs(x) > 0.995)) > 0.0005:
        out["warnings"].append("The microphone was too loud and distorted: turn it down or move back.")
    bands = spectrum(x, rate)
    found = [h for h in find_hits(bands, max(0.08, 0.7 * row), 20, *STRUM) if h * 0.005 > zero - 0.6 * row]
    if len(found) < 2 or np.abs(x).max() < 0.02:
        out["warnings"].append("I did not hear any strumming.")
        return out
    starts = np.array(found) * 0.005 - zero
    lag = find_lag(starts, row)
    rows = np.array(place(starts - lag, row, 1, 0.15))
    loud = 10 * np.log10((10 ** (bands / 10)).sum(axis=1))
    push = np.array([loud[h:h + 16].max() for h in found])
    push = np.clip(0.8 * 10 ** ((push - np.median(push)) / 40), 0.4, 1)
    rows, push = rows[rows >= 0], push[rows >= 0]
    bars = int(rows.max()) // bar + 1
    ends = [max(rows[rows // bar == b] % bar, default=0) for b in range(bars)]  # how far into each bar the hand went
    usual = float(np.median(ends[:-1])) if bars > 1 else 0
    if bars > 1 and ends[-1] <= 1 < usual:
        bars -= 1  # a last chord on the one, to finish
        rows, push = rows[rows < bars * bar], push[rows < bars * bar]
        ends.pop()
    whole = bars - 1 if bars > 2 and ends[-1] < min(bar // 2, usual - bar // 4) else bars  # stopped halfway through a bar
    per = bar // size
    table, _, off = slots(x, rate, zero + lag, size * row, bars * per)
    out |= {"bars": bars, "late_ms": round(lag * 1000), "tuning_cents": round(100 * off)}
    key, bonus = in_key(table[: whole * per])
    out["sharps"] = key in (7, 2, 9, 4, 11, 6)
    out["key"] = f"{name((key, ''), out['sharps'])} major or {name(((key + 9) % 12, ''), out['sharps'])} minor"
    each = [plain(CHORDS[k]) for k in line(table + bonus)]

    def fold(n):
        """All repeats of an n-bar loop heard together."""
        turns = whole // n
        mean = table[: turns * n * per].reshape(turns, n * per, -1).mean(axis=0) + bonus
        return line(np.concatenate([mean, mean]))[n * per:], mean

    if loop is None:
        fit = {}
        for n in (1, 2, 4, 8):
            if whole >= 2 * n:
                picks = fold(n)[0]
                fit[n] = float(np.mean([plain(CHORDS[picks[i % len(picks)]]) == c for i, c in enumerate(each[: whole // n * n * per])]))
        out["fits"] = {n: round(v, 2) for n, v in fit.items()}
        loop = next((n for n, v in fit.items() if v >= 0.8 and v > max(fit.values()) - 0.1), 0)
    if loop and loop <= whole:
        picks, mean = fold(loop)
        out["loop"] = loop
    else:
        out["loop"], out["as_played"], mean = whole, True, table[: whole * per] + bonus
        picks = line(mean)
    out["chords"] = [list(CHORDS[k]) for k in picks]
    out["others"] = [[list(CHORDS[k]) for k in np.argsort(-m)[:8]] for m in mean]  # what else each could be, likeliest first
    # the strumming hand usually repeats itself every bar
    votes = {}
    for r, p in zip(rows[rows < whole * bar], push[rows < whole * bar]):
        votes.setdefault(int(r % bar), []).append(float(p))
    out["strums"] = {r: round(float(np.mean(v)), 2) for r, v in sorted(votes.items()) if len(v) * 2 > whole}
    out["strums"].setdefault(0, 0.9)
    out["strums"] = dict(sorted(out["strums"].items()))
    return out
