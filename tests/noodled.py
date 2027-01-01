"""The noodle mode by ear: messy singing and guitar playing, made up here, from sound to tune. Usage: python -m tests.noodled [how many]"""
import sys
import time
from concurrent.futures import ProcessPoolExecutor

import numpy as np

from humtool import audio, guitar, noodle
from humtool.tracker import RATE
from tests.messy import TUNES, even, likeness, played


def sound(notes, how, seed=1):
    """The notes sung by someone who scoops, wobbles and is a little off, or picked on a guitar."""
    rng = np.random.default_rng(seed)
    x = rng.normal(0, 0.0015 if how == "voice" else 0.0004, int((notes[-1]["off"] + 1.5) * audio.RATE))
    for i, n in enumerate(notes):
        until = notes[i + 1]["on"] if i + 1 < len(notes) else n["off"]
        if how == "voice":
            t = np.arange(int(max(0.09, min(n["off"], until - 0.02) - n["on"]) * audio.RATE)) / audio.RATE
            p = n["midi"] + 0.3 + rng.uniform(-0.2, 0.2) + 0.2 * np.sin(2 * np.pi * 5.5 * t) - 0.6 * np.exp(-t / 0.03)
            ph = 2 * np.pi * np.cumsum(440 * 2 ** ((p - 69) / 12)) / audio.RATE
            y = sum(np.sin(k * ph) / k**1.5 for k in range(1, 9)) * np.minimum(1, np.minimum(t / 0.025, (t[-1] - t) / 0.04)) * 0.2
        else:
            y = guitar.body(guitar.string(n["midi"], 2.4))
            y = np.interp(np.arange(0, len(y) - 1, RATE / audio.RATE), np.arange(len(y)), y / np.abs(y).max()) * 0.15
            y = y[:int(max(0.1, until - n["on"]) * audio.RATE)]
        audio.add(x, max(0, n["on"]), y)
    return x.astype(np.float32)


def one(job):
    how, name, seed = job
    began = time.monotonic()
    true = [p - (12 if how == "guitar" else 0) for p, _ in TUNES[name]]
    notes = sorted(played(np.random.default_rng(seed), TUNES[name], 5, 0.7), key=lambda n: n["on"])
    notes = [n | {"midi": n["midi"] - (12 if how == "guitar" else 0)} for n in notes]
    heard = noodle.heard(sound(notes, how), audio.RATE, how == "guitar")
    listened = time.monotonic() - began
    raw = likeness([n["midi"] for n in heard], [n["midi"] for n in notes])
    tunes = noodle.understand(heard, single=how == "voice", sings=how == "voice", workers=1)
    if not tunes:
        return how, name, raw, 0, None, 0, listened, time.monotonic() - began
    t = tunes[0]
    found = [max(s["pitches"]) for s in t["spots"]]
    shift = round(float(np.median(found) - np.median(true))) if found else 0
    return how, name, raw, max(likeness([p - k for p in found], true) for k in {0, shift}), even([s["wait"] for s in t["spots"]][:-1], [r for _, r in TUNES[name]][:-1]) if len(found) == len(true) else None, t["bpm"], listened, time.monotonic() - began


if __name__ == "__main__":
    with ProcessPoolExecutor(5) as pool:
        for how, name, raw, found, lengths, bpm, a, b in pool.map(one, [(h, n, s) for h in ("voice", "guitar") for n in TUNES for s in range(1, 1 + int((sys.argv + [1])[1]))]):
            print(f"{how:7}{name:13} heard {raw:.2f}  tune {found:.2f}  lengths {'-' if lengths is None else f'{lengths:.0%}'}  {bpm:g} BPM  ({a:.0f} s to hear, {b - a:.0f} s to work out)", flush=True)
