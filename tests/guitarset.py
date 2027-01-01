"""Scores the chord ear on real acoustic guitar through a mic (GuitarSet, Zenodo 3371780, CC BY 4.0).
Usage: python -m tests.guitarset FOLDER_WITH_WAV_AND_JAMS"""
import json
import os
import sys
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

os.environ.setdefault("OMP_NUM_THREADS", "1")
import numpy as np

from humtool import audio, chords

ROOTS = {"C": 0, "D": 2, "E": 4, "F": 5, "G": 7, "A": 9, "B": 11}


def parse(text):
    root, _, kind = text.partition(":")
    r = ROOTS[root[0]] + root.count("#") - root.count("b")
    return r % 12, "m" if kind.startswith(("min", "hdim", "dim")) else ""


def one(path):
    bpm = float(path.name.split("-")[1])
    notes = [a for a in json.loads((path.parent / path.name.replace("_mic.wav", ".jams")).read_text())["annotations"] if a["namespace"] == "chord"]
    x, rate = audio.load(path)
    slot = 120 / bpm
    count = int(len(x) / rate / slot)
    table, _, off = chords.slots(x[:, 0], rate, 0.0, slot, count)
    key, bonus = chords.in_key(table)
    got = chords.line(table + bonus)
    bare = table.argmax(axis=1)
    want = []
    for n in range(count):
        mid = (n + 0.5) * slot
        d = next((d for d in notes[0]["data"] if d["time"] <= mid < d["time"] + d["duration"]), None)
        want.append(parse(d["value"]) if d and d["value"] != "N" else None)
    def right(picks, roots=False):
        ok = [(chords.CHORDS[g][0], "m" if chords.CHORDS[g][1].startswith("m") and chords.CHORDS[g][1] != "maj7" else "") for g in picks]
        return [g == w if not roots else g[0] == w[0] for g, w in zip(ok, want) if w]
    names = [(chords.name(w), chords.name(chords.CHORDS[g])) for w, g in zip(want, got) if w]
    return path.name[:-13], right(got), right(got, True), right(bare), off, names


if __name__ == "__main__":
    with ProcessPoolExecutor(6) as pool:
        rows = sorted(pool.map(one, sorted(Path(sys.argv[1]).glob("*_mic.wav"))))
    for style in ("Rock", "SS"):
        some = [r for r in rows if style in r[0]]
        mean = lambda k: 100 * np.mean(sum((r[k] for r in some), []))
        print(f"{style}: {len(some)} songs, half-bars right {mean(1):.1f}% (root {mean(2):.1f}%), before smoothing {mean(3):.1f}%, median song {100 * np.median([np.mean(r[1]) for r in some]):.0f}%")
    if len(sys.argv) > 2:
        for r in sorted(rows, key=lambda r: np.mean(r[1]))[: int(sys.argv[2])]:
            print(r[0], f"{100 * np.mean(r[1]):.0f}% tuning {100 * r[4]:+.0f}", " ".join(w if w == g else f"{w}>{g}" for w, g in r[5]))
