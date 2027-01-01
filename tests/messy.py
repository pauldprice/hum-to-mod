"""Playing the way people practise: a known tune over and over, with slips, stumbles and fresh starts. Scores how much of the tune is found.
Usage: python -m tests.messy [how many]"""
import sys
from concurrent.futures import ProcessPoolExecutor
from difflib import SequenceMatcher

import numpy as np

from humtool import noodle

TUNES = {  # (pitch, sixteenths)
    "twinkle": [(60, 4), (60, 4), (67, 4), (67, 4), (69, 4), (69, 4), (67, 8), (65, 4), (65, 4), (64, 4), (64, 4), (62, 4), (62, 4), (60, 8)],
    "ode": [(64, 4), (64, 4), (65, 4), (67, 4), (67, 4), (65, 4), (64, 4), (62, 4), (60, 4), (60, 4), (62, 4), (64, 4), (64, 6), (62, 2), (62, 8)],
    "greensleeves": [(57, 4), (60, 8), (62, 4), (64, 6), (65, 2), (64, 4), (62, 8), (59, 4), (55, 6), (57, 2), (59, 4), (60, 8), (57, 4), (57, 6), (56, 2), (57, 4), (59, 8), (56, 4), (52, 8)],
    "scarborough": [(62, 8), (62, 4), (69, 8), (69, 4), (64, 6), (65, 2), (64, 4), (62, 12), (69, 4), (72, 4), (74, 8), (72, 4), (69, 4), (71, 4), (67, 4), (69, 16)],
}
try:
    from tests.own import TUNES as MINE  # the player's own, not in the download

    TUNES |= MINE
except ImportError:
    pass


def played(rng, tune, rounds=6, bad=1.0, bpm=100, loose=0.035):
    """[{"on", "off", "midi", "loud", "sure"}] in seconds. bad: 1 is about one slip in five notes."""
    out, now = [], 0.5
    for k in range(rounds):
        row, i, back = 15 / bpm * np.exp(rng.normal(0, 0.06)), 0, 0
        slips = bad * (1.2 - 0.5 * k / rounds)
        while i < len(tune):
            p, long = tune[i]
            long = long * row * np.exp(rng.normal(0, 0.05))
            what = rng.random()
            if what < 0.04 * slips:  # left out
                i += 1
                continue
            if what < 0.08 * slips:  # one too many first
                out.append((now, now + 0.12, p + int(rng.choice([-2, -1, 1, 2]))))
                now += 0.18
            wrong = rng.random() < 0.08 * slips
            out.append((now + rng.normal(0, loose), now + long * 0.9, p + int(rng.choice([-2, -1, 1, 2, 3])) if wrong else p))
            now += long
            if rng.random() < 0.05 * slips:  # a moment to think
                now += rng.uniform(0.2, 1.2)
            if wrong and rng.random() < 0.35 * min(1, bad) and back < 3:  # stops and tries again from a little earlier, or from the top
                now, back = now + rng.uniform(0.2, 1.0), back + 1
                i = 0 if rng.random() < 0.4 else max(0, i - int(rng.integers(1, 5)))
                continue
            i += 1
            if k == rounds - 1 and rng.random() < 0.01:
                break
        now += rng.choice([0, 0, rng.uniform(0.3, 2.5)])
    return [{"on": a, "off": max(a + 0.05, b), "midi": p, "loud": 0.7, "sure": 1.0} for a, b, p in out]


def likeness(found, true):
    """The share of the tune found in order, less what does not belong; from wherever in the round it starts."""
    m = SequenceMatcher(None, found, true, autojunk=False)
    same = sum(b.size for b in m.get_matching_blocks())
    return 2 * same / (len(found) + len(true))


def even(found, true):
    """The share of notes with the right length, whether counted in eighths or in quarters."""
    return max(np.mean([a * k == b for a, b in zip(found, true)]) for k in (0.5, 1, 2)) if len(found) == len(true) else None


def one(job):
    name, seed, bad, rounds = job
    rng, true = np.random.default_rng(seed), [p for p, _ in TUNES[name]]
    notes = played(rng, TUNES[name], rounds, bad)
    got = noodle.tune_of(noodle.group(notes))
    found = [max(p) for p, _ in got["tune"]] if got else []
    raw = [n["midi"] for n in sorted(notes, key=lambda n: n["on"])]
    alone = np.mean([likeness(raw[i * len(raw) // rounds:(i + 1) * len(raw) // rounds], true) for i in range(rounds)])
    beat = None
    if found == true:
        rows, bpm, _ = noodle.rhythm([w * got["pace"] for _, w in got["tune"]])
        beat = even(rows[:-1], [r for _, r in TUNES[name]][:-1])
    return name, bad, rounds, likeness(found, true), found == true, alone, len(found) - len(true), beat


if __name__ == "__main__":
    many = int(sys.argv[1]) if len(sys.argv) > 1 else 10
    jobs = [(n, s, b, r) for n in TUNES for b in (0.5, 1.0, 2.0) for r in (4, 8) for s in range(many)]
    with ProcessPoolExecutor(4) as pool:
        got = list(pool.map(one, jobs, chunksize=4))
    for b in (0.5, 1.0, 2.0):
        for r in (4, 8):
            q = [g for g in got if g[1] == b and g[2] == r]
            print(f"slips x{b}, {r:2} times: found {np.mean([g[3] for g in q]):.3f}, wholly right {np.mean([g[4] for g in q]):.0%}   (as played {np.mean([g[5] for g in q]):.2f}); note lengths right {np.mean([g[7] for g in q if g[7] is not None] or [0]):.0%}")
    for n in TUNES:
        q = [g for g in got if g[0] == n]
        print(f"  {n:13} {np.mean([g[3] for g in q]):.3f}, wholly right {np.mean([g[4] for g in q]):.0%}, length off {np.mean([abs(g[6]) for g in q]):.1f}")
