"""Low against high mouth sounds, on real amateurs (Amateur Vocal Percussion dataset). Usage: python -m tests.two_sounds DATASET
For each person: 8 of their bass drums and 8 of one bright sound, mixed; how many hits land on the right side."""
import sys
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import numpy as np

from humtool import audio
from humtool.steps import brightness, two_groups


def one(folder):
    out = {}
    v = {k: [h[1] for h in brightness(*(lambda x, r: (x[:, 0], r))(*audio.load(next(folder.glob(f"*_{k}_Personal.wav")))), quiet=14)][:8] for k in ("Kick", "Snare", "HHclosed", "HHopened")}
    for k in ("Snare", "HHclosed", "HHopened"):
        both = v["Kick"] + v[k]
        want = np.array([False] * len(v["Kick"]) + [True] * len(v[k]))
        out[k] = float(np.mean(two_groups(both)[0] == want))
    out["alone"] = float(np.mean([not two_groups(v[k])[0].any() for k in v]))
    return folder.name, out


if __name__ == "__main__":
    folders = sorted(p for p in Path(sys.argv[1]).glob("Personal/Participant_*"))
    with ProcessPoolExecutor(5) as pool:
        results = list(pool.map(one, folders))
    for k in ("Snare", "HHclosed", "HHopened", "alone"):
        v = [r[k] for _, r in results]
        print(f"{k:9} right {100 * np.mean(v):.0f}%, people with all right {sum(q == 1 for q in v)} of {len(v)}; worst {sorted((round(q, 2), n) for (n, _), q in zip(results, v))[:4]}")
