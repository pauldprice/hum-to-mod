"""Tunes for game levels: hooks and bass riffs grown from a small motif, the way instrumental tunes are, not from the statistics of sung hits.
A motif can also come from a theme in the library, for variations on a tune the player already likes."""
import numpy as np

from . import feels, hits

STEPS = [(1, 4), (-1, 5), (2, 2.2), (-2, 2.2), (0, 0.4), (3, 0.9), (-3, 0.8), (4, 0.9), (-4, 0.5), (5, 0.6), (-5, 0.3), (7, 0.35)]
FORMS = ["abacabde", "aabcaabe", "ababccae", "aaabaaae", "abcbabce", "abacdbae"]


def pitch(scale, degree):
    return degree // len(scale) * 12 + scale[degree % len(scale)]


def degree_of(scale, p):
    """The nearest note of the scale, counted in its steps."""
    return min(range(-2 * len(scale), 4 * len(scale)), key=lambda d: abs(pitch(scale, d) - p))


def slots(text):
    """[(slot, how long)] of a rhythm like x..x..x."""
    on = [i for i, c in enumerate(text) if c == "x"]
    return [(a, b - a) for a, b in zip(on, on[1:] + [len(text)])]


def bank(groove):
    return feels.RHYTHMS[feels.GROOVES[groove].get("rhythms") or feels.GROOVES[groove]["feel"]].split("|")


def choose_rhythm(rng, groove, busy=0.0, late=0.55):
    there = bank(groove)
    aim = np.mean([t.count("x") for t in there]) + 1.3 * busy
    weights = np.array([np.exp(-(((t.count("x") - aim) / 1.6) ** 2) / 2) for t in there])
    text = there[rng.choice(len(there), p=weights / weights.sum())]
    # Phrases that wait for the first beat to pass: a listener picked such a tune out of four as the "different and interesting" one.
    return "." + text[1:] if text[0] == "x" and text.count("x") > 3 and rng.random() < late else text


def walk(rng, rhythm, start, middle):
    """One bar of steps through the scale: mostly close, now and then a leap that turns back."""
    out, here, leap = [], start, 0
    for k, (slot, long) in enumerate(slots(rhythm)):
        if k:
            weights = np.array([w * (0.25 if leap and np.sign(s) == np.sign(leap) else 1) * np.exp(-(((here + s - middle) / 4) ** 2) / 2) for s, w in STEPS])
            step = STEPS[rng.choice(len(STEPS), p=weights / weights.sum())][0]
            here, leap = here + step, step if abs(step) > 2 else 0
        out.append((slot, min(long, 6), here))
    return out


def hook(rng, scale, loop, groove, busy=0.0, middle=3, seed=None):
    """Eight bars from one motif: [[(slot, long, pitch above the tonic)]]. `seed`: bars of (slot, long, degree) to begin with, like those of a theme."""
    form, n, letters = FORMS[rng.integers(len(FORMS))], len(scale), {}
    follow = rng.random() < 0.6  # the motif moves along with the chords, or stays and lets them move under it
    main = choose_rhythm(rng, groove, busy)
    roots = [degree_of(scale, c[0]) for c in loop]
    roots = [r - n if r > n // 2 else r for r in roots]
    if seed:
        form = "abacabde" if len(seed) > 1 else "aabaaabe"
        letters = {"ab"[i]: bar for i, bar in enumerate(seed[:2])}
    out = []
    for i, letter in enumerate(form):
        chord = hits.tones(loop[i % 4])
        if letter == "e":  # the end: a short run home
            home = min((d for d in range(middle - n, middle + n) if pitch(scale, d) % 12 in chord), key=lambda d: (0 in chord and pitch(scale, d) % 12 != 0, abs(d - middle + 1), d))  # home itself, if the chord has it
            turn = 6 if feels.GROOVES[groove]["feel"] == "three" else 8
            head = [(s, min(long, turn - s), d) for s, long, d in letters.get("a", []) if s < turn - 1][:3]
            if head and rng.random() < 0.7:  # the motif once more, cut short by the landing
                move = home + int(rng.choice([1, 2, -1])) - head[-1][2]
                bar = [(s, long, d + move) for s, long, d in head] + [(turn, 6 if turn == 6 else 8, home)]
            else:
                bar = [(0, turn, home)]
            out.append([(s, long, pitch(scale, d)) for s, long, d in bar])
            continue
        if letter not in letters:
            if letters and seed and rng.random() < 0.7:  # a variation of the theme: turned over, moved, or with another rhythm
                was = letters["a"]
                how = rng.integers(3)
                if how == 0:
                    letters[letter] = [(s, long, 2 * was[0][2] - d) for s, long, d in was]
                elif how == 1:
                    letters[letter] = [(s, long, d + int(rng.choice([-2, 2, 3]))) for s, long, d in was]
                else:
                    letters[letter] = [(s, long, was[k % len(was)][2]) for k, (s, long) in enumerate(slots(choose_rhythm(rng, groove, busy)))]
            else:
                near = [d for d in range(middle - 3, middle + 5) if pitch(scale, d) % 12 in chord] or [middle]
                rhythm = main if rng.random() < 0.5 else choose_rhythm(rng, groove, busy)
                letters[letter] = walk(rng, rhythm, int(rng.choice(near)), middle)
                if follow:
                    letters[letter] = [(s, long, d - roots[i % 4]) for s, long, d in letters[letter]]
        shift = roots[i % 4] if follow and not (seed and letter in "ab" and i < 2) else 0
        out.append([(s, long, pitch(scale, d + shift)) for s, long, d in letters[letter]])
    return out


def surprise(rng, bar, groove):
    """The same bar again with one thing changed: what makes a riff stick."""
    out, last, how = list(bar), bar[-1], int(rng.integers(5))
    end = 12 if feels.GROOVES[groove]["feel"] == "three" else 16
    if how == 0:  # the last note jumps
        out[-1] = (last[0], last[1], last[2] + int(rng.choice([4, 5, 7, -5])))
    elif how == 1 and len(bar) > 3:  # it stops short: silence where the end was
        out = out[:-2]
    elif how == 2 and last[0] + 4 <= end:  # one more note, after the end
        out[-1] = (last[0], 2, last[2])
        out.append((last[0] + 2, 2, last[2] + int(rng.choice([3, -3, 5]))))
    elif how == 3:  # the highest note goes higher still
        k = max(range(len(bar)), key=lambda i: bar[i][2])
        out[k] = (bar[k][0], bar[k][1], bar[k][2] + int(rng.choice([2, 3])))
    else:  # the first note comes late
        out = out[1:] if len(out) > 3 else [(last[0], last[1], last[2] - 3)]
    return out


def riff(rng, scale, chord, groove, busy=0.0, middle=3):
    """Two bars: a short cell played over and over, sometimes every three sixteenths against the beat, and one surprise."""
    end = 12 if feels.GROOVES[groove]["feel"] == "three" else 16
    near = [d for d in range(middle - 3, middle + 5) if pitch(scale, d) % 12 in hits.tones(chord)]
    start = int(rng.choice(near))
    if rng.random() < 0.55:
        shape = [0] + [int(rng.choice([1, -1, 2, -2, 4, 7, -3], p=[0.2, 0.2, 0.15, 0.15, 0.14, 0.08, 0.08])) for _ in range(int(rng.integers(1, 3)))]
        step = 2 if feels.GROOVES[groove]["feel"] != "four" or rng.random() < 0.7 else 1
        every = max(len(shape) * step, int(rng.choice([6, 6, 8] if step == 2 else [3, 6, 4])))
        bar = [(at + k * step, step, start + d) for at in range(0, end, every) for k, d in enumerate(shape) if at + k * step < end - (2 if busy < 0.5 else 0)]
    else:
        bar = walk(rng, choose_rhythm(rng, groove, busy - 0.4), start, middle)
    return [[(s, long, pitch(scale, d)) for s, long, d in q] for q in (bar, surprise(rng, bar, groove))]


def bass(rng, groove, size=1):
    """A bass riff as (slot, degrees above the chord's root), one or two bars."""
    out = []
    for bar in range(size):
        rhythm = choose_rhythm(rng, groove, -0.3, 0.2)
        rhythm = "x" + rhythm[1:] if bar == 0 else rhythm
        line, here = [], 0
        for k, (slot, long) in enumerate(slots(rhythm)):
            here = 0 if slot == 0 else int(rng.choice([0, 4, 7, 2, -1, 6, 5, -3], p=[0.27, 0.22, 0.17, 0.1, 0.08, 0.06, 0.05, 0.05]))
            line.append((slot, min(long, 4), here))
        out.append(line)
    return out


def worth(bars, loop, busy=0.0):
    """How good a hook is as a hook, by ear-worm rules of thumb: some leaps but not many, a clear shape, few repeats, long notes that fit."""
    row = [(16 * i + s, long, p, loop[i % 4]) for i, bar in enumerate(bars) for s, long, p in bar]
    ps = np.array([n[2] for n in row])
    jump = np.diff(ps)
    clash = sum(n[1] for n in row if (n[1] >= 4 or n[0] % 8 == 0) and n[2] % 12 not in hits.tones(n[3])) / sum(n[1] for n in row)
    span = ps.max() - ps.min()
    peak = np.sum(ps == ps.max())
    return -max(0, abs(np.mean(abs(jump) > 4) - 0.2) - 0.07) * 8 - max(0, 8 - span) - max(0, span - 17) - 5 * np.mean(jump == 0) - 6 * clash - 0.25 * (peak > 4) - abs(len(row) / len(bars) - 4.6 - busy) * 0.5


def theme(name):
    """The first bars of a tune in the library: {"mode", "bars": [[(slot, long, pitch above its tonic)]], "rows": rows in a bar, "title"}."""
    from . import library

    e = library.get(name)
    path = library.current(e)
    if not path:
        raise ValueError(f"{e['title']} has no notes to build on")
    line = max(library.lines(path).values(), key=len, default=[])
    if len(line) < 5:
        raise ValueError(f"{e['title']} is too short to build on")
    on = np.zeros(line[-1][0] + 1)
    on[[r for r, _ in line]] = 1
    same = {n: float(np.mean(on[n:] == on[:-n])) for n in (12, 16) if len(on) > n + 8}
    rows = 12 if same.get(12, 0) > same.get(16, 0) + 0.05 else 16
    count = np.zeros(12)
    for (r, p), after in zip(line, [*line[1:], (line[-1][0] + 4, 0)]):
        count[p % 12] += min(8, after[0] - r)
    best = None
    for mode, inside in (("major", hits.MAJOR), ("minor", hits.MINOR)):
        for t in range(12):
            fit = sum(count[(t + q) % 12] for q in inside) + 0.7 * count[t] + 0.4 * count[(t + 7) % 12] + 0.3 * count[(t + (4 if mode == "major" else 3)) % 12]
            if best is None or fit > best[0]:
                best = (fit, t, mode)
    _, tonic, mode = best
    base = 12 * round((np.median([p for _, p in line]) - tonic - 5) / 12) + tonic
    bars = [[] for _ in range(4)]
    for (r, p), after in zip(line, [*line[1:], (line[-1][0] + 4, 0)]):
        if r // rows < 4:
            bars[r // rows].append((r % rows, min(8, after[0] - r), p - base))
    return {"title": e["title"], "mode": mode, "rows": rows, "bars": [b for b in bars if b][:4], "tonic": tonic}
