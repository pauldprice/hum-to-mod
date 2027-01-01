"""The drum kit, made from scratch, and beats as sound and as a .mod file."""
from math import lcm
from pathlib import Path

import numpy as np
import soxr

from . import audio

C3, A3 = 3546895 / 214, 3546895 / 127  # sample rates when played at those notes
# kind: (sample number, note to play it at, that note's rate, volume, voice)
PLACE = {"kick": (1, "C-3", C3, 64, 1), "snare": (2, "A-3", A3, 60, 1), "hat": (3, "A-3", A3, 34, 2), "cymbal": (4, "A-3", A3, 44, 2)}
NAMES = {"kick": "bass drum", "snare": "snare", "hat": "hi-hat", "cymbal": "cymbal"}


def _time(seconds, rate):
    return np.arange(int(seconds * rate)) / rate


def _highs(x, rate, above):
    """Only what lies above this pitch, faded in over half an octave."""
    s = np.fft.rfft(x)
    hz = np.fft.rfftfreq(len(x), 1 / rate)
    return np.fft.irfft(s * np.clip((hz / above - 0.7) / 0.3, 0, 1), len(x))


def _metal(t):
    """Clashing square waves, as in the old drum machines."""
    return sum(np.sign(np.sin(2 * np.pi * f * t)) for f in (3180, 4230, 5650, 6240, 7110, 8390))


def make(kind):
    rate, rng = PLACE[kind][2], np.random.default_rng(11)
    if kind == "kick":
        t = _time(0.42, rate)
        x = np.sin(2 * np.pi * np.cumsum(47 + 110 * np.exp(-t * 38) + 160 * np.exp(-t * 260)) / rate) * np.exp(-t * 8)
        x = np.tanh(1.8 * x) + 0.25 * rng.normal(0, 1, len(t)) * np.exp(-t * 260)
    elif kind == "snare":
        t = _time(0.3, rate)
        wires = _highs(rng.normal(0, 1, len(t)), rate, 1400)
        body = np.sin(2 * np.pi * np.cumsum(182 + 90 * np.exp(-t * 90)) / rate) + 0.5 * np.sin(2 * np.pi * 330 * t)
        x = np.tanh(0.7 * wires * np.exp(-t * 17) + 1.1 * body * np.exp(-t * 27))
    elif kind == "hat":
        t = _time(0.11, rate)
        x = _highs(_metal(t) + 2.0 * rng.normal(0, 1, len(t)), rate, 6500) * np.exp(-t * 48)
    else:
        t = _time(1.6, rate)
        x = _highs(0.8 * _metal(t) + 3 * rng.normal(0, 1, len(t)), rate, 3200) * (0.7 * np.exp(-t * 2.8) + 0.5 * np.exp(-t * 22))
    x = x * np.minimum(1, t / 0.0006) * np.minimum(1, (t[-1] - t) / 0.02)
    return x / np.abs(x).max()


def at_row(drums):
    """What each of the two voices plays: {voice: (kind, push)}. The rarer sound wins a voice."""
    out = {}
    for kind in ("kick", "snare", "hat", "cymbal"):
        if kind in drums:
            out[PLACE[kind][4]] = (kind, drums[kind])
    return out


def volume(kind, push):
    return max(1, min(64, round(PLACE[kind][3] * push)))


def sound(grid, loop_rows, row, times=1, click=None):
    """The loop played `times` times. `click`: rows per beat, to add the metronome."""
    kinds = {k: soxr.resample(make(k), PLACE[k][2], audio.RATE) for k in PLACE}
    length = int(round(loop_rows * row * audio.RATE))
    hits = {1: [], 2: []}
    for n in range(times):
        for r, drums in sorted(grid.items()):
            for v, (kind, push) in at_row(drums).items():
                hits[v].append((n * length + int(r * row * audio.RATE), kind, push))
    x = np.zeros(times * length)
    for notes in hits.values():
        for (at, kind, push), end in zip(notes, [h[0] for h in notes[1:]] + [len(x)]):  # a new hit cuts the last one
            y = kinds[kind][: end - at] * volume(kind, push) / 64 * 0.5
            x[at:at + len(y)] += y * np.minimum(1, np.arange(len(y))[::-1] / 60)
    if click:
        c = audio.click_track(len(x) / audio.RATE + 0.1, click * row, 0) * 0.6
        x += c[: len(x)]
    return x


def write_mod(path, title, grid, loop_rows, bar_rows, bpm, speed, seconds=75):
    """A song file with the beat on voices 1 and 2, repeated for a minute or so."""
    from .tracker import Tracker

    size = 64 // bar_rows * bar_rows or 64
    count = lcm(loop_rows, size) // size
    t = Tracker()
    try:
        t("song_new", title=title[:20])
        for kind, (number, _, rate, *_) in PLACE.items():
            t.sample(number, NAMES[kind], make(kind), 64)
        for p in range(count):
            lines = []
            for r in range(size):
                cells = at_row(grid.get((p * size + r) % loop_rows, {}))
                text = [f"{PLACE[k][1]} {PLACE[k][0]:02d} C{volume(k, v):02X}" for k, v in (cells[n] for n in sorted(cells))]
                both = {n: s for n, s in zip(sorted(cells), text)}
                last = r == size - 1 and size < 64
                lines.append(f"{r:02d} | " + " | ".join([both.get(1, "... .. ..."), both.get(2, "... .. ..."), "... .. ...", "... .. D00" if last else "... .. ..."]))
            t("pattern_write", pattern=p, first_voice=1, rows="\n".join(lines))
        turns = max(1, round(seconds / (count * size * speed * 2.5 / bpm)))
        t("order_set", orders=(list(range(count)) * turns)[:128 // count * count])
        t("song_set_tempo", bpm=round(bpm), speed=speed)
        t("song_save", path=str(Path(path).resolve()))
    finally:
        t.close()
