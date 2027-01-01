"""A strummed guitar made from scratch, and chords written into a copy of a song."""
from functools import lru_cache
from math import lcm
from pathlib import Path

import numpy as np

from .hands import fingers, name
from .tracker import RATE, Tracker
from .tracker import name as note_name

STYLES = {"strum": "your strumming", "ring": "one strum per chord, left to ring", "pick": "picked one string at a time"}


@lru_cache(None)
def string(midi, seconds, rate=RATE):
    """One plucked steel string: a burst of noise going round a loop and losing its brightness."""
    f, rng = 440 * 2 ** ((midi - 69) / 12), np.random.default_rng(midi)
    t = np.arange(int(seconds * rate)) / rate
    out = np.zeros(len(t))
    for k in range(1, int(min(40, rate * 0.45 / f)) + 1):
        partial = f * k * np.sqrt(1 + 0.00006 * k * k)
        if partial > rate * 0.46:
            break
        plucked = abs(np.sin(np.pi * k * 0.17)) / k**0.9  # where the pick meets the string
        out += plucked * np.sin(2 * np.pi * partial * t + rng.uniform(0, 6)) * (0.65 * np.exp(-t * (5 + 1.6 * k)) + 0.35 * np.exp(-t * (0.7 + 0.22 * k + f / 600)))
    return out * np.minimum(1, t / 0.0015)


def body(x, rate=RATE):
    """The wooden box: a few broad resonances."""
    s, hz = np.fft.rfft(x), np.fft.rfftfreq(len(x), 1 / rate)
    s *= 0.6 + 1.0 * np.exp(-((hz - 200) / 70) ** 2) + 0.7 * np.exp(-((hz - 420) / 130) ** 2) + 0.5 * np.exp(-((hz - 2600) / 900) ** 2)
    s[hz < 70] *= 0.2
    return np.fft.irfft(s, len(x))


def strum(chord, seconds=2.4, held=None):
    """`held`: the notes under the hand, when not the usual ones."""
    rng = np.random.default_rng(3)
    x = np.zeros(int(seconds * RATE))
    for i, m in enumerate(held or fingers(chord)):
        at = int((0.004 + i * 0.011) * RATE)
        x[at:] += string(m, seconds)[: len(x) - at] * (0.8 if i == 0 else 1)
    pick = rng.normal(0, 1, len(x)) * np.exp(-np.arange(len(x)) / RATE * 45) * 0.8
    x = body(x + pick)
    return x * np.minimum(1, (np.arange(len(x))[::-1] / RATE) / 0.5)


def picked():
    x = body(string(60, 2.2))
    return x * np.minimum(1, (np.arange(len(x))[::-1] / RATE) / 0.5)


_made = {}


def made(key, make):
    if key not in _made:
        _made[key] = make()
    return _made[key]


def cells(result, style):
    """One loop of the chord voice: {row: (chord, kind of note, its pitch, loudness)}."""
    size, bar, out = result["slot_rows"], result["bar_rows"], {}
    chords = [tuple(c) for c in result["chords"]]
    for r in range(len(chords) * size):
        chord, before = chords[r // size], chords[r // size - 1]
        changes = r % size == 0 and (chord != before or r == 0)
        if style == "ring":
            if changes or r % (2 * bar) == 0:
                out[r] = (chord, "strum", None, 0.9)
        elif style == "strum":
            if r % bar in result["strums"] or changes:
                out[r] = (chord, "strum", None, result["strums"].get(r % bar, 0.8))
        elif r % 2 == 0:
            f = fingers(chord)
            step = (r % size) // 2
            up = [0, len(f) - 3, len(f) - 2, len(f) - 1, len(f) - 2, len(f) - 3]
            out[r] = (chord, "pick", f[up[step % 6]], 0.95 if step == 0 else 0.7)
    return out


def free_voice(path):
    from .song import room, timeline

    lines = room(path, [r[:3] for r in timeline(path)[0]])
    return next((v + 1 for v, text in enumerate(lines) if text.endswith(": free")), None)


def write_song(out, over, skip, result, style, title=None):
    """A copy of the song `over` with the chords on its first free voice. `skip`: the row of the song where the loop starts."""
    from .song import cell, timeline

    rows, _ = timeline(over)
    data = Path(over).read_bytes()
    order = list(data[952:952 + data[950]])
    period = next(n for n in range(1, len(order) + 1) if len(order) % n == 0 and order == order[:n] * (len(order) // n))
    starts = [i for i, r in enumerate(rows) if r[2] == 0 or i == 0]
    loop = len(result["chords"]) * result["slot_rows"]
    first = rows.index(next(r for r in rows if r[0] == 1)) if len(order) > 1 else len(rows)
    count = lcm(first * period, loop) // first if all(b - a == first for a, b in zip(starts, starts[1:])) else len(order)
    count = min(count, len(order))
    voice, notes = free_voice(over), cells(result, style)
    names = [data[20 + 30 * i:50 + 30 * i] for i in range(31)]
    spare = [i + 1 for i, s in enumerate(names) if not any(s[22:24])]
    t = Tracker()
    try:
        t("song_load", path=str(Path(over).resolve()))
        t("song_set_title", title=(title or Path(out).stem)[:20])
        numbers = {}
        for chord, kind, *_ in notes.values():
            key = name(chord) if kind == "strum" else "string"
            if key not in numbers:
                if not spare:
                    raise ValueError("there are too many different chords for this song")
                numbers[key] = spare.pop(0)
                x = made(key, (lambda c=chord: strum(c)) if kind == "strum" else picked)
                t.sample(numbers[key], f"guitar {key}", x, 46)
        last = max(data[952:1080]) + 1
        if last + count > 100:
            raise ValueError("this song has too many patterns to add to")
        for k in range(count):
            t("pattern_copy", **{"from": order[k], "to": last + k})
            lines = []
            for i, (pos, _, r, *_) in enumerate(rows):
                if pos != k:
                    continue
                at = (i - skip) % loop
                if at in notes:
                    chord, kind, pitch, push = notes[at]
                    text = f"C-3 {numbers[name(chord)]:02d}" if kind == "strum" else f"{note_name(pitch + 12)} {numbers['string']:02d}"
                    c = cell(data, order[k], voice, r)
                    kept = f"{c[2] & 15:X}{c[3]:02X}"  # a tempo or jump that sits in this voice must stay
                    lines.append(f"{r:02d} | {text} " + (kept if kept != "000" else f"C{max(1, min(64, round(46 * push))):02X}"))
            if lines:
                t("pattern_write", pattern=last + k, first_voice=voice, rows="\n".join(lines))
        t("order_set", orders=[last + i % count for i in range(len(order))])
        t("song_save", path=str(Path(out).resolve()))
    finally:
        t.close()
    return voice
