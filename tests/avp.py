"""Scores the drum ear on real amateur beatboxers (Amateur Vocal Percussion dataset, Zenodo 5036529, CC BY 4.0).
Usage: python -m tests.avp PATH/AVP_Dataset [Personal|Fixed] [EXAMPLES]"""
import csv
import os
import sys
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

os.environ.setdefault("OMP_NUM_THREADS", "1")
import numpy as np

from humtool import audio, drums

NAMES = {"kd": "kick", "sd": "snare", "hhc": "hat", "hho": "cymbal"}
FILES = {"kick": "Kick", "snare": "Snare", "hat": "HHclosed", "cymbal": "HHopened"}


def one(job):
    folder, count = job
    who, mode = folder.name.split("_")[1], folder.parent.name
    examples = {}
    for kind, name in FILES.items():
        x, rate = audio.load(folder / f"P{who}_{name}_{mode}.wav")
        examples[kind] = [f for _, f, _ in drums.examples_of(x[:, 0], rate)][:count]
    ear = drums.Ear(examples)
    x, rate = audio.load(folder / f"P{who}_Improvisation_{mode}.wav")
    truth = [(float(r[0]), NAMES[r[1]]) for r in csv.reader(open(folder / f"P{who}_Improvisation_{mode}.csv")) if len(r) > 1 and r[1] in NAMES]
    hits = drums.hits_of(x[:, 0], rate)
    heard = [(h[0], ear.kinds[int(o.argmax())], o.max()) for h, o in zip(hits, ear.odds([h[1] for h in hits]))]
    left, pairs = list(heard), []
    for t, k in truth:
        near = min(left, key=lambda h: abs(h[0] - t), default=None)
        if near and abs(near[0] - t) < 0.06:
            left.remove(near)
            pairs.append((k, near[1], near[2], near[0] - t))
    return int(who), len(truth), len(heard), pairs


if __name__ == "__main__":
    root = Path(sys.argv[1]) / (sys.argv[2] if len(sys.argv) > 2 else "Personal")
    count = int(sys.argv[3]) if len(sys.argv) > 3 else 8
    with ProcessPoolExecutor(6) as pool:
        rows = sorted(pool.map(one, [(f, count) for f in root.glob("Participant_*")]))
    pairs = [p for r in rows for p in r[3]]
    for who, n, h, p in rows:
        print(f"P{who:<3} hits {n:3} found {len(p):3} extra {h - len(p):3}  right {100 * np.mean([a == b for a, b, *_ in p]) if p else 0:4.0f}%")
    n, h = sum(r[1] for r in rows), sum(r[2] for r in rows)
    print(f"ALL hits {n}, found {100 * len(pairs) / n:.1f}%, extra {100 * (h - len(pairs)) / n:.1f}%, right kind {100 * np.mean([a == b for a, b, *_ in pairs]):.1f}%,"
          f" median person {np.median([100 * np.mean([a == b for a, b, *_ in r[3]]) for r in rows if r[3]]):.0f}%")
    print("timing error ms, 10/50/90%:", np.round(1000 * np.percentile([p[3] for p in pairs], [10, 50, 90])))
    for a in drums.KINDS:
        print(f"{a:7}", {b: sum(p[0] == a and p[1] == b for p in pairs) for b in drums.KINDS})
    sure = [p for p in pairs if p[2] > 0.7]
    print(f"sure ones: {100 * len(sure) / len(pairs):.0f}%, of which right {100 * np.mean([p[0] == p[1] for p in sure]):.1f}%")
