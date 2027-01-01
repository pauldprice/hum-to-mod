"""Percussion beyond the basic kit, made from scratch, to add to a song as needed.
`add(tracker, number, kind)` puts one into an open song; play it at NOTE (or other notes, for the tuned ones)."""
from collections import namedtuple

import numpy as np

from .kit import A3, C3, _highs, _metal, _time

Sound = namedtuple("Sound", "name group rate note rhythm hint")
# rhythm: one bar of 16 rows, 1 to 9 is how hard; for tuned drums, letters a b c are high, middle and low
SOUNDS = {
    "tambourine": Sound("tambourine", "shaken", A3, "A-3", "4.3.9.3.4.3.9.34", "lifts a chorus"),
    "tamb-shake": Sound("tambourine shake", "shaken", A3, "A-3", "7.......7.......", "one long rattle, for accents"),
    "shaker": Sound("shaker", "shaken", A3, "A-3", "8353835383538353", "a soft, steady push for verses"),
    "tom": Sound("tom-toms", "drums", C3, "C-3", "a.a.b.b.b.c.c.c.", "one sound, tuned high to low, for fills"),
    "timpani": Sound("timpani", "drums", C3, "C-3", "c.......c...b.b.", "the big orchestra drum"),
    "clap": Sound("hand claps", "drums", A3, "A-3", "....9.......9...", "on top of the snare, or instead of it"),
    "rim": Sound("side stick", "drums", A3, "A-3", "....8..5....8...", "a quiet snare for soft parts"),
    "conga": Sound("congas", "Latin", C3, "C-3", "c.b.a.b.c.b.c.c.", "a rolling groove under a verse"),
    "slap": Sound("conga slap", "Latin", A3, "A-3", "....9.......6...", "the sharp hit between open congas"),
    "bongo": Sound("bongos", "Latin", C3, "C-3", "a.aac.a.a.aac.a.", "lighter and quicker than congas"),
    "timbale": Sound("timbales", "Latin", C3, "C-3", "a..a..a.b.bbb.c.", "bright metal drums, for showy fills"),
    "cowbell": Sound("cowbell", "Latin", A3, "A-3", "9...5.7.9...5.7.", "drives a loud chorus"),
    "claves": Sound("claves", "Latin", A3, "A-3", "8..8..8...8.8...", "two wooden sticks, the heart of a Latin beat"),
    "guiro": Sound("guiro", "Latin", A3, "A-3", "8...4.4.8...4.4.", "a scraped gourd"),
    "castanets": Sound("castanets", "Latin", A3, "A-3", "9..999..9.9.9...", "Spanish dance and opera"),
    "cast-roll": Sound("castanet roll", "Latin", A3, "A-3", "8.......8.......", "a fast flutter into the next beat"),
    "ride": Sound("ride cymbal", "cymbals", A3, "A-3", "8...6.4.8...6.4.", "a clear ping, instead of the hi-hat"),
    "crash": Sound("crash cymbal", "cymbals", A3, "A-3", "9...............", "marks the start of a section"),
    "splash": Sound("splash cymbal", "cymbals", A3, "A-3", "8.......6.......", "small and quick"),
    "open-hat": Sound("open hi-hat", "cymbals", A3, "A-3", "..8...8...8...8.", "between the beats, for dancing"),
    "swell": Sound("cymbal swell", "cymbals", A3, "A-3", "8...............", "grows out of nothing into the next section"),
    "triangle": Sound("triangle", "cymbals", A3, "A-3", "8...4...8...4...", "a small silver ring"),
}
TUNED = {"a": 5, "b": 0, "c": -5}  # semitones from C-3


def _rings(t, *modes):
    """Struck wood, skin or metal: (pitch, strength, how fast it dies)."""
    return sum(a * np.sin(2 * np.pi * f * t) * np.exp(-t * d) for f, a, d in modes)


def _skin(t, f, bend, dies, rate):
    """A drum head: its pitch drops a little after the hit."""
    down = f * (1 + bend * np.exp(-t * 28))
    turn = 2 * np.pi * np.cumsum(down) / rate
    return np.sin(turn) * np.exp(-t * dies) + 0.45 * np.sin(1.59 * turn) * np.exp(-t * dies * 2) + 0.25 * np.sin(2.14 * turn) * np.exp(-t * dies * 3)


def _dish(t, rate, rng, above, dies, ping=0.0):
    """A cymbal: hundreds of clashing rings, the high ones dying first."""
    f = np.exp(rng.uniform(np.log(300), np.log(rate * 0.48), 260))
    x = np.zeros(len(t))
    for q, p in zip(f, rng.uniform(0, 6.3, 260)):
        x += np.sin(2 * np.pi * q * t + p) * np.exp(-t * dies * (0.6 + q / 6000))
    x = _highs(x / 11, rate, above) + 0.5 * _highs(rng.normal(0, 1, len(t)), rate, above) * np.exp(-t * dies * 4)
    return x + ping * _rings(t, (2960, 1, 9), (4310, 0.7, 11), (5930, 0.5, 14))


def _jingles(t, rng, at, dies):
    """Little pairs of metal discs, each starting on its own."""
    x = np.zeros(len(t))
    for a in at:
        s = np.maximum(0, t - a)
        on = t >= a
        for f in rng.uniform(4800, 12500, 9):
            x += on * np.sin(2 * np.pi * f * s) * np.exp(-s * rng.uniform(0.7, 1.4) * dies) * rng.uniform(0.4, 1)
    return x


def make(kind):
    rate, rng = SOUNDS[kind].rate, np.random.default_rng(21)
    noise = lambda: rng.normal(0, 1, len(t))
    if kind == "tambourine":
        t = _time(0.32, rate)
        x = _jingles(t, rng, (0, 0.004, 0.011, 0.024), 17) + 2.5 * _highs(noise(), rate, 5000) * np.exp(-t * 45) + 3 * _rings(t, (410, 1, 60))
    elif kind == "tamb-shake":
        t = _time(0.75, rate)
        at = np.arange(0, 0.6, 0.027) + rng.uniform(0, 0.008, 23)
        x = _jingles(t, rng, at, 24) * np.interp(t, [0, 0.12, 0.45, 0.75], [0.35, 0.8, 1, 0])
    elif kind == "shaker":
        t = _time(0.13, rate)
        x = _highs(noise(), rate, 5200) * np.minimum(1, t / 0.022) * np.exp(-np.maximum(0, t - 0.022) * 42)
    elif kind == "tom":
        t = _time(0.75, rate)
        x = np.tanh(1.5 * _skin(t, 118, 0.45, 6.5, rate)) + 0.3 * noise() * np.exp(-t * 170)
    elif kind == "timpani":
        t = _time(1.9, rate)
        x = _rings(t, (82, 1, 1.7), (123, 0.75, 1.9), (163, 0.4, 2.6), (205, 0.3, 3.4), (50, 0.4, 9)) + 0.25 * noise() * np.exp(-t * 120)
    elif kind == "clap":
        t = _time(0.28, rate)
        shape = sum(np.where(t >= a, np.exp(-np.maximum(0, t - a) * d), 0) * g for a, d, g in ((0, 190, 0.8), (0.011, 190, 0.8), (0.022, 190, 0.8), (0.032, 24, 0.8)))
        s, hz = np.fft.rfft(noise()), np.fft.rfftfreq(len(t), 1 / rate)
        x = np.fft.irfft(s * (np.exp(-((np.log2(np.maximum(hz, 1) / 1250)) / 0.6) ** 2) + 0.12 * (hz > 2500)), len(t)) * shape
    elif kind == "rim":
        t = _time(0.09, rate)
        x = _rings(t, (1720, 1, 75), (820, 0.7, 60), (2650, 0.4, 100)) + 0.5 * noise() * np.exp(-t * 500)
    elif kind == "conga":
        t = _time(0.5, rate)
        x = _skin(t, 215, 0.06, 9, rate) + 0.35 * noise() * np.exp(-t * 260)
    elif kind == "slap":
        t = _time(0.16, rate)
        x = _rings(t, (340, 0.7, 45), (980, 0.8, 60), (1630, 0.6, 70), (2420, 0.4, 90)) + 0.9 * _highs(noise(), rate, 1500) * np.exp(-t * 110)
    elif kind == "bongo":
        t = _time(0.24, rate)
        x = _skin(t, 390, 0.05, 20, rate) + 0.3 * noise() * np.exp(-t * 330)
    elif kind == "timbale":
        t = _time(0.55, rate)
        x = _skin(t, 300, 0.08, 9, rate) + _rings(t, (873, 0.35, 11), (1310, 0.3, 13), (2140, 0.22, 16), (3370, 0.15, 20)) + 0.4 * noise() * np.exp(-t * 200)
    elif kind == "cowbell":
        t = _time(0.4, rate)
        x = _highs(np.sign(np.sin(2 * np.pi * 562 * t)) + np.sign(np.sin(2 * np.pi * 845 * t)), rate, 520) * (0.6 * np.exp(-t * 13) + 0.6 * np.exp(-t * 60))
    elif kind == "claves":
        t = _time(0.12, rate)
        x = _rings(t, (2480, 1, 42), (4950, 0.12, 90)) + 0.15 * noise() * np.exp(-t * 700)
    elif kind == "guiro":
        t = _time(0.34, rate)
        x = np.zeros(len(t))
        for a in np.cumsum(np.linspace(0.013, 0.0075, 30)):
            s = np.maximum(0, t - a)
            x += (t >= a) * _rings(s, (2300, 1, 420), (3900, 0.7, 500), (5600, 0.4, 600))
        x *= np.interp(t, [0, 0.05, 0.27, 0.34], [0.3, 0.7, 1, 0])
    elif kind in ("castanets", "cast-roll"):
        t = _time(0.09 if kind == "castanets" else 0.5, rate)
        at = [0, 0.0055] if kind == "castanets" else np.arange(0, 0.44, 0.052)
        x = np.zeros(len(t))
        for i, a in enumerate(at):
            s, up = np.maximum(0, t - a), 1 + 0.03 * (i % 2)
            x += (t >= a) * _rings(s, (1480 * up, 0.6, 95), (2630 * up, 1, 120), (4120 * up, 0.6, 150)) * (1 if kind == "castanets" else 0.45 + 0.07 * i)
    elif kind == "ride":
        t = _time(1.1, rate)
        x = 0.4 * _dish(t, rate, rng, 3000, 2.2) + 1.0 * _rings(t, (2960, 1, 9), (4310, 0.7, 11), (5930, 0.5, 14)) * (0.3 + 0.7 * np.exp(-t * 20))
    elif kind == "crash":
        t = _time(1.9, rate)
        x = _dish(t, rate, rng, 1100, 1.6)
    elif kind == "splash":
        t = _time(0.6, rate)
        x = _dish(t, rate, rng, 2400, 5.5)
    elif kind == "open-hat":
        t = _time(0.42, rate)
        x = _highs(_metal(t) + 2 * noise(), rate, 6000) * np.exp(-t * 6.5)
    elif kind == "swell":
        t = _time(2.05, rate)
        x = _highs(noise(), rate, 1500) * 0.6 + 0.8 * _highs(_metal(t) * 0.4 + noise(), rate, 4200) * (t / t[-1])
        x *= (t / t[-1]) ** 2.4
    else:  # triangle
        t = _time(1.2, rate)
        x = _rings(t, (4120, 0.8, 3), (6680, 1, 3.6), (9210, 0.6, 5), (11900, 0.3, 7), (2150, 0.15, 4))
    x = x * np.minimum(1, t / 0.0005) * np.minimum(1, (t[-1] - t) / (0.03 if kind == "swell" else 0.02))
    return x / np.abs(x).max()


def beats(rhythm):
    """{row: (semitones, push from 0 to 1)} for one bar."""
    return {r: (TUNED[c], 0.9) if c in TUNED else (0, int(c) / 9) for r, c in enumerate(rhythm) if c != "."}


def add(tracker, number, kind, volume=40):
    tracker.sample(number, SOUNDS[kind].name, make(kind), volume)
