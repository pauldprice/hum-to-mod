"""Scores the single-note ear on real guitar solos through a mic (GuitarSet, Zenodo 3371780, CC BY 4.0).
Usage: python -m tests.plucked FOLDER_WITH_SOLO_WAV_AND_JAMS"""
import json
import sys
from pathlib import Path

import numpy as np

from humtool import audio
from humtool.listen import fixing, voice_notes
from humtool.pluck import plucks


def score(got, want):
    """Notes that no other note overlaps: how many were found within 60 ms, and with the right pitch."""
    found = right = octave = 0
    for t, m in want:
        near = [p for s, p in got if abs(s - t) < 0.06]
        found += bool(near)
        right += any(abs(p - m) < 0.6 for p in near)
        octave += bool(near) and not any(abs(p - m) < 0.6 for p in near) and any(abs(abs(p - m) - 12) < 0.6 for p in near)
    return found, right, octave, len(want), len(got)


if __name__ == "__main__":
    total = {}
    for path in sorted(Path(sys.argv[1]).glob("*_solo_mic.wav")):
        x, rate = audio.load(path)
        jam = json.loads((path.parent / path.name.replace("_mic.wav", ".jams")).read_text())
        want = sorted((d["time"], d["value"]) for a in jam["annotations"] if a["namespace"] == "note_midi" for d in a["data"])
        alone = [w for i, w in enumerate(want) if all(abs(w[0] - v[0]) > 0.05 for v in want[max(0, i - 3):i] + want[i + 1:i + 4])]
        row = 15 / float(path.name.split("-")[1])
        for name, notes in (("plucked", plucks(x[:, 0], rate, 0.0, row)), ("as a voice", voice_notes(x[:, 0], rate, 0.0, row, fixing(10)))):
            s = score([(n["start"], n["pitch"]) for n in notes], alone)
            total.setdefault(name, []).append(s)
            print(f"{path.name[:-9]:24} {name:10} found {s[0]}/{s[3]}, right note {s[1]}, wrong octave {s[2]}, heard {s[4]}")
    for name, rows in total.items():
        a = np.sum(rows, axis=0)
        print(f"{name}: found {100 * a[0] / a[3]:.0f}%, right note {100 * a[1] / a[3]:.0f}%, wrong octave {100 * a[2] / a[3]:.0f}%, heard {a[4]} for {a[3]}")
