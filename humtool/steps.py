"""A percussion loop as lines of hits, the way a step sequencer holds it, and beatboxing just two sounds, low and high, into it.

A line is {"kind": "conga", "up": 5, "hits": {row: push}}: `up` tunes it in semitones, push is 0 to 1."""
import re
from pathlib import Path

import numpy as np

from . import audio, drums, kit, perc
from .listen import find_lag, place

SOFT, NORMAL, LOUD = 0.45, 0.75, 1.0
TUNINGS = (("high", 5), ("middle", 0), ("low", -5))
LEVEL = {"kick": 64, "snare": 60, "hat": 34, "cymbal": 44, "tom": 58, "timpani": 58, "tambourine": 42, "conga": 50, "castanets": 40, "swell": 44}
STARTERS = {  # one bar each: kind, tuning, rhythm (1 to 9 is how hard)
    "rock": (("kick", 0, "9.......9.7....."), ("snare", 0, "....9.......9..."), ("hat", 0, "7.5.7.5.7.5.7.5.")),
    "dance": (("kick", 0, "9...9...9...9..."), ("clap", 0, "....9.......9..."), ("open-hat", 0, "..7...7...7...7.")),
    "Latin": (("kick", 0, "9.....7.9.....7."), ("claves", 0, "8..8..8...8.8..."), ("conga", 5, "..4.7.4...4....."), ("conga", -5, "............8.8."), ("shaker", 0, "7353735373537353")),
    "ballad": (("kick", 0, "9.........6....."), ("rim", 0, "....8.......8..."), ("ride", 0, "7...5...7...5...")),
    "march": (("timpani", 0, "9.......9......."), ("snare", 0, "7..57.7.7..57777"), ("crash", 0, "8...............")),
}


def tuned(kind):
    return kind in perc.SOUNDS and any(c in "abc" for c in perc.SOUNDS[kind].rhythm)


def choices():
    """Every sound a line can have: (kind, tuning)."""
    out = [(k, 0) for k in kit.PLACE]
    for k in perc.SOUNDS:
        out += [(k, up) for _, up in TUNINGS] if tuned(k) else [(k, 0)]
    return out


def label(line):
    name = kit.NAMES.get(line["kind"]) or perc.SOUNDS[line["kind"]].name
    return name + (" " + next((n for n, up in TUNINGS if up == line["up"]), f"{line['up']:+d}") if tuned(line["kind"]) else "")


def starter(name, rows):
    return [{"kind": k, "up": up, "hits": {b + r: int(c) / 9 for b in range(0, rows, 16) for r, c in enumerate(text) if c != "." and b + r < rows}}
            for k, up, text in STARTERS[name]]


def level(kind):
    return LEVEL.get(kind, 40)


def sound(lines, rows, row, times=1, song=None):
    """The loop played `times` times, over a song if given (as long as that many loops)."""
    from .palette import pitched

    length = rows * row
    x = np.zeros(int(round(times * length * audio.RATE)))
    if song is not None:
        audio.add(x, 0, song)
    for line in lines:
        y = pitched(line["kind"], line["up"])
        at = sorted(n * length + r * row for n in range(times) for r in line["hits"])
        for a, b in zip(at, [*at[1:], len(x) / audio.RATE]):
            piece = y[:int((b - a) * audio.RATE)].copy()
            piece[-60:] *= np.linspace(1, 0, len(piece[-60:]))
            push = line["hits"][int(round(a / row)) % rows]
            audio.add(x, a, piece * push * level(line["kind"]) / 64 * 0.4)
    return x


# --- two mouth sounds ---

def brightness(x, rate, gap=0.09, quiet=26):
    """(time, how bright, loudness in dB) for every hit: energy above about 1 kHz against the energy below."""
    bands = drums.spectrum(x, rate)
    loud = 10 * np.log10((10 ** (bands / 10)).sum(axis=1))
    out = []
    for h in drums.find_hits(bands, gap, quiet):
        power = (10 ** (bands[h:h + 7] / 10)).mean(axis=0)
        tilt = 10 * np.log10((power[8:].sum() + 1e-9) / (power[:8].sum() + 1e-9))
        out.append((h * drums.HOP / drums.SR, float(tilt), float(loud[h:h + 16].max())))
    return out


def two_groups(values):
    """Splits hits into low (False) and high (True). All the same when there is only one kind of sound."""
    v = np.asarray(values, dtype=float)
    if len(v) < 2:
        return np.zeros(len(v), dtype=bool), 0.0
    s = np.sort(v)
    # the cut that leaves the two sides tightest
    spread = [s[:i].var() * i + s[i:].var() * (len(s) - i) for i in range(1, len(s))]
    i = int(np.argmin(spread)) + 1
    apart = s[i:].mean() - s[:i].mean()
    within = np.sqrt(spread[i - 1] / len(s)) + 1.0
    if apart < 12 or apart < 2.8 * within:  # settled on 28 amateur beatboxers (tests.two_sounds)
        return np.zeros(len(v), dtype=bool), 0.0
    return v > (s[i - 1] + s[i]) / 2, float(apart / within)


def beatboxed(x, rate, zero, rows, row, beat=4):
    """Two mouth sounds over a loop of so many rows: ({row: push} low, {row: push} high, what was heard).
    When the loop went round more than once, the rounds vote."""
    found = [h for h in brightness(np.asarray(x, dtype=np.float32), rate, min(0.09, max(0.055, 0.7 * row))) if h[0] > zero - 0.6 * row]
    if not found:
        return {}, {}, {"hits": 0, "rounds": 0, "two": False}
    starts = np.array([h[0] - zero for h in found])
    at = np.array(place(starts - find_lag(starts, row), row, 1, 0.12, 0.0, beat))
    high, clear = two_groups([h[1] for h in found])
    loud = np.array([h[2] for h in found])
    keep = at >= 0
    rounds = max(1, int(round((at.max() + 1) / rows + 0.2)))
    out = ({}, {})
    for r in range(rows):
        here = [i for i in np.flatnonzero(keep) if at[i] % rows == r]
        if len({at[i] // rows for i in here}) * 2 > rounds or (rounds == 2 and here):
            side = int(np.mean(high[here]) > 0.5)
            push = np.mean([loud[i] - np.median(loud[high == high[i]]) for i in here])
            out[side][r] = float(np.clip(NORMAL * 10 ** (push / 40), SOFT, LOUD))
    return *out, {"hits": int(keep.sum()), "rounds": rounds, "two": bool(clear)}


def partners(kind, up):
    """Which sounds the low and the high mouth sound play, for the chosen line: (kind, up, push or None)."""
    if kind in ("kick", "snare"):
        return ("kick", 0, None), ("snare", 0, None)
    if tuned(kind):
        return (kind, -5, None), (kind, 5, None)
    return (kind, 0, SOFT), (kind, 0, LOUD)  # one sound: low is soft, high is loud


# --- into a song ---

def voices_for(lines, most=8):
    """Which voice plays each line: lines share one only where they never meet. None: there are too many."""
    owners, out = [], []
    for line in lines:
        rows = set(line["hits"])
        v = next((i for i, o in enumerate(owners) if not o & rows), None) if len(owners) >= min(4, most) else None
        if v is None:
            if len(owners) == most:
                return None
            v = len(owners)
            owners.append(set())
        owners[v] |= rows
        out.append(v + 1)
    return out


def cells(line, number):
    """{row: tracker cell} for one line."""
    from .tracker import name

    kind = line["kind"]
    note = kit.PLACE[kind][1] if kind in kit.PLACE else perc.SOUNDS[kind].note
    base = {"C-3": 72, "A-3": 81}[note] + line["up"]
    return {r: f"{name(base)} {number:02d} C{max(1, min(64, round(level(kind) * p))):02X}" for r, p in sorted(line["hits"].items())}


def write_mod(path, title, lines, rows, bpm, speed=6, seconds=75):
    """A song of 8 voices with the loop on the first ones, repeated for a minute or so. The rest stay free."""
    import tempfile

    from .song import widen
    from .tracker import Tracker

    lines = [q for q in lines if q["hits"]]
    where = voices_for(lines)
    if where is None:
        raise ValueError("too many lines play at the same moment: a song has 8 voices")
    kinds = list(dict.fromkeys(q["kind"] for q in lines))
    size = 64 if 64 % rows == 0 else rows
    grid = {}
    for line, voice in zip(lines, where):
        for r, c in cells(line, kinds.index(line["kind"]) + 1).items():
            for start in range(0, max(rows, size), rows):
                grid.setdefault(voice, {})[start + r] = c
    count = max(1, rows // 64)
    with tempfile.TemporaryDirectory() as d:
        t = Tracker()
        try:
            t("song_new", title=title[:20])
            t("song_save", path=f"{d}/four.mod")
            Path(f"{d}/eight.mod").write_bytes(widen(Path(f"{d}/four.mod").read_bytes(), 8))
            t("song_load", path=f"{d}/eight.mod")
            for i, k in enumerate(kinds, 1):
                name = kit.NAMES.get(k) or perc.SOUNDS[k].name
                t.sample(i, name, kit.make(k) if k in kit.PLACE else perc.make(k), level(k))
            for p in range(1, count):
                t("pattern_copy", **{"from": 0, "to": p})
            for voice, there in grid.items():
                for p in range(count):
                    part = {r - 64 * p: c for r, c in there.items() if r // 64 == p}
                    if part:
                        t("pattern_write", pattern=p, first_voice=voice, rows="\n".join(f"{r:02d} | {c}" for r, c in sorted(part.items())))
            t("order_set", orders=(list(range(count)) * max(1, round(seconds / (count * 64 * speed * 2.5 / bpm))))[:128 // count * count])
            t("song_set_tempo", bpm=round(bpm), speed=speed)  # last: it needs a cell of its own on the first row
            t("song_save", path=str(Path(path).resolve()))
        finally:
            t.close()


def sheet(lines, rows, bar=16):
    """The loop as text, for people and agents."""
    wide = max([len(label(q)) for q in lines] or [1])
    out = []
    for line in lines:
        marks = "".join(("|" if r % bar == 0 else "") + ("." if r not in line["hits"] else "o" if line["hits"][r] < 0.6 else "X" if line["hits"][r] > 0.87 else "x") for r in range(rows))
        out.append(f"{label(line):>{wide}} {marks}|")
    return "\n".join(out)


def slug(text):
    return re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")
