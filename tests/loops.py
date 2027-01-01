"""Whole beats made of real amateurs' mouth sounds (sounds not used for teaching), with loose timing.
Usage: python -m tests.loops PATH/AVP_Dataset"""
import os
import sys
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

os.environ.setdefault("OMP_NUM_THREADS", "1")
import numpy as np

from humtool import audio, drums
from tests.avp import FILES

BEATS = {  # B S H C, one letter per sixteenth
    "rock": "B.H.S.H.B.H.S.H.", "boots": "B.H.S.H.B.B.S.H.", "busy": "B.HHS.H.H.B.S.HH",
    "two bars": "B.H.S.H.B.H.S.H.B.H.S.H.BB..S.C.", "sparse": "B...S...B.B.S...",
}
KIND = {v: k for k, v in drums.LETTER.items()}


def one(folder):
    who, mode = folder.name.split("_")[1], folder.parent.name
    rng, teach, bank = np.random.default_rng(int(who)), {}, {}
    for kind, name in FILES.items():
        x, rate = audio.load(folder / f"P{who}_{name}_{mode}.wav")
        hits = drums.hits_of(x[:, 0], rate)
        teach[kind] = [h[1] for h in drums.examples_of(x[:, 0], rate)[:8]]
        ends = [h[0] for h in hits[1:]] + [len(x) / rate]
        bank[kind] = [x[max(0, int((h[0] - 0.02) * rate)):int((e - 0.03) * rate), 0] for h, e in list(zip(hits, ends))[8:]] or [x[:0, 0]]
    ear, out = drums.Ear(teach), []
    for name, text in BEATS.items():
        for bpm in (90, 120):
            row, total = 15 / bpm, 64
            x = np.zeros(int((2 + total * row) * rate))
            spots = [r for r in range(total) if text[r % len(text)] != "."]
            for i, r in enumerate(spots):
                s = bank[KIND[text[r % len(text)]]]
                s = s[rng.integers(len(s))]
                room = int(((spots[i + 1] if i + 1 < len(spots) else r + 8) - r) * row * rate * 0.92)
                s = s[:room] * np.minimum(1, np.arange(min(room, len(s)))[::-1] / 300)
                at = int((0.5 + r * row + 0.05 + rng.normal(0, 0.018) - 0.02) * rate)
                x[at:at + len(s)] += s
            x += rng.normal(0, 0.0005, len(x))
            got = drums.listen(x, rate, 0.5, ear, bpm=bpm)
            size = got["loop"] * 16
            want = {r % size: KIND[text[r % len(text)]] for r in range(max(size, len(text))) if text[r % len(text)] != "."} if size else {}
            have = {r: next(iter(d)) for r, d in got["grid"].items()}
            wrong = sum(want.get(r) != have.get(r) for r in set(want) | set(have))
            single = np.mean([KIND.get(text[h["row"] % len(text)]) == h["kind"] for h in got["hits"]])
            out.append((name, bpm, got["loop"], wrong, len(want), single))
    return who, mode, out


if __name__ == "__main__":
    folders = [f for m in ("Personal", "Fixed") for f in sorted((Path(sys.argv[1]) / m).glob("Participant_*"))]
    with ProcessPoolExecutor(8) as pool:
        rows = list(pool.map(one, folders))
    for mode in ("Personal", "Fixed"):
        every = [o for r in rows if r[1] == mode for o in r[2]]
        print(f"{mode}: single hits right {100 * np.mean([o[5] for o in every]):.0f}%, loop places right {100 - 100 * sum(o[3] for o in every) / sum(o[4] for o in every):.1f}%,"
              f" perfect loops {100 * np.mean([o[3] == 0 for o in every]):.0f}%, at most one fix {100 * np.mean([o[3] <= 1 for o in every]):.0f}%")
        for b in BEATS:
            mine = [o for o in every if o[0] == b]
            print(f"   {b:9} perfect {100 * np.mean([o[3] == 0 for o in mine]):3.0f}%  loops chosen {sorted(o[2] for o in mine)}")
