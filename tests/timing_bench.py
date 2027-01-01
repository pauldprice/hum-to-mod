"""How well the rhythm of real takes comes out, against tunes everybody knows. Usage: python -m tests.timing_bench [-v]
The takes are the player's own recordings, on this computer only; what is missing is skipped."""
import json
import sys
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import numpy as np

from humtool import audio
from humtool.listen import listen

TAKES = Path(__file__).resolve().parent.parent / "takes"
LINE = [0, 4, 8, 12, 16, 20, 24]
JINGLE = [0, 2, 4, 8, 10, 12, 16, 18, 20, 23, 24, 32, 34, 36, 39, 40, 42, 44, 46, 47, 48, 50, 52, 54, 56, 60]
JINGLE += [64 + r for r in JINGLE[:20]] + [112, 114, 116, 118, 120]
BIRTHDAY = [20, (22, 23), 24, 28, 32, 36, 44, (46, 47), 48, 52, 56, 60, 68, (70, 71), 72, 76, 80, 84, 88, 92, (94, 95), 96, 100, 104, 108]
KNOWN = {"twinkle": [32 * k + r for k in range(6) for r in LINE], "jingle-bells": JINGLE, "birthday": BIRTHDAY}


def score(rows, truth):
    """(right, sung, missed): notes on a row of the tune, each row used once; and rows of the tune nobody was put on."""
    truth, used = [t if isinstance(t, tuple) else (t,) for t in truth], set()
    for r in rows:
        k = next((k for k, t in enumerate(truth) if r in t and k not in used), None)
        if k is not None:
            used.add(k)
    return len(used), len(rows), len(truth) - len(used)


def one(job):
    name, folder, fix = job
    ask, kept = json.loads((folder / "request.json").read_text()), json.loads((folder / "outcome.json").read_text())
    n, r = kept["attempt"], kept["result"]
    x, rate = audio.load(folder / f"raw{n}.wav")
    x = x if x.ndim == 1 else x[:, 0]
    q = listen(x, rate, zero(folder, kept, n), bpm=r["bpm"], speed=r["speed"], beat=r["rows_per_beat"], fix=fix, key=ask.get("key"), places=r.get("places"), chords=ask.get("chords"), bar_beats=ask.get("bar_beats", 4))
    rows = [m["row"] for m in q["notes"]]
    best = max((score([r + s for r in rows], KNOWN[name]) for s in range(-16, 17, 4)), key=lambda s: s[0])
    return name, fix, best, rows, [round(m["start"] / (q["row_ms"] / 1000), 2) for m in q["notes"]], q["pulse"], q["lag_ms"]


def zero(folder, kept, n):
    return json.loads((folder / f"raw{n}.json").read_text())["zero"]


if __name__ == "__main__":
    jobs = [(n, max(f), fix) for n in KNOWN if (f := [p.parent for p in TAKES.glob(f"*-{n}/outcome.json") if json.loads(p.read_text())["status"] == "kept" and any(p.parent.glob("raw*.wav"))]) for fix in (5, 10)]
    if not jobs:
        sys.exit("No recordings of known tunes: they were deleted. Record one with `hum take --name twinkle` to measure again.")
    with ProcessPoolExecutor(4) as pool:
        for name, fix, (right, sung, missed), rows, at, pulse, lag in pool.map(one, jobs):
            print(f"{name:14} fix {fix:2}: {right} right of {right + missed} in the tune, {sung - right} elsewhere (pulse {pulse}, lag {lag} ms)")
            if "-v" in sys.argv:
                print("   ", [f"{a}>{r}" for a, r in zip(at, rows)])
