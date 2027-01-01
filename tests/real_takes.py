"""Scores kept takes of a known tune. Usage: uv run python -m tests.real_takes [twinkle|jingle]"""
import json
import sys
from pathlib import Path

from humtool import audio, song
from humtool.listen import NAMES, listen
from humtool.screen import options

STEPS = [0, 0, 7, 7, 9, 9, 7, 5, 5, 4, 4, 2, 2, 0]
MIDDLE = [7, 7, 5, 5, 4, 4, 2]
WHERE = [0, 4, 8, 12, 16, 20, 24]
TWINKLE = [(32 * i + r, p) for i, ph in enumerate([STEPS[:7], STEPS[7:], MIDDLE, MIDDLE, STEPS[:7], STEPS[7:]]) for r, p in zip(WHERE, ph)]


LINE = [(0, 4), (2, 4), (4, 4), (8, 4), (10, 4), (12, 4), (16, 4), (18, 7), (20, 0), (23, 2), (24, 4)]
RIDE = [(0, 5), (2, 5), (4, 5), (7, 5), (8, 5), (10, 4), (12, 4), (14, 4), (15, 4)]
JINGLE = (LINE + [(32 + r, p) for r, p in RIDE + [(16, 4), (18, 2), (20, 2), (22, 4), (24, 2), (28, 7)]]
          + [(64 + r, p) for r, p in LINE] + [(96 + r, p) for r, p in RIDE + [(16, 7), (18, 7), (20, 5), (22, 2), (24, 0)]])
BIRTHDAY = [(20, -5), (23, -5), (24, -3), (28, -5), (32, 0), (36, -1), (44, -5), (47, -5), (48, -3), (52, -5), (56, 2), (60, 0),
            (68, -5), (71, -5), (72, 7), (76, 4), (80, 0), (84, -1), (88, -3), (92, 5), (95, 5), (96, 4), (100, 0), (104, 2), (108, 0)]
BIRTHDAY = [(r, p % 12) for r, p in BIRTHDAY]
TUNES = {"birthday": BIRTHDAY, "twinkle": TWINKLE, "jingle": JINGLE}

def score(got, want):
    """Lines the two up (edit distance on pitch, near in time) and counts what differs."""
    n, m = len(got), len(want)
    best = [[(0, None)] * (m + 1) for _ in range(n + 1)]
    for i in range(n + 1):
        for j in range(m + 1):
            if i == j == 0:
                continue
            o = []
            if i and j:
                far = abs(got[i - 1][0] - want[j - 1][0])
                o.append((best[i - 1][j - 1][0] + (got[i - 1][1] != want[j - 1][1]) + 0.2 * min(far, 10), "match"))
            if i:
                o.append((best[i - 1][j][0] + 1, "extra"))
            if j:
                o.append((best[i][j - 1][0] + 1, "missed"))
            best[i][j] = min(o)
    out, i, j = {"extra": [], "missed": [], "wrong pitch": [], "wrong row": [], "right": 0}, n, m
    while i or j:
        k = best[i][j][1]
        if k == "extra":
            i -= 1
            out["extra"].append(got[i])
        elif k == "missed":
            j -= 1
            out["missed"].append(want[j])
        else:
            i, j = i - 1, j - 1
            if got[i][1] != want[j][1]:
                out["wrong pitch"].append((got[i], want[j]))
            if got[i][0] != want[j][0]:
                out["wrong row"].append((got[i][0], want[j][0]))
            out["right"] += got[i] == want[j]
    return out


if __name__ == "__main__":
    for d in sorted((Path(__file__).parent.parent / "takes").glob(f"*{(sys.argv + [''])[1]}*")):
        if not (d / "outcome.json").exists():
            continue
        if not any(k in d.name for k in TUNES):
            continue
        o = json.loads((d / "outcome.json").read_text())
        if o["status"] != "kept" or "sections" in o["result"]:
            continue
        n = o["attempt"]
        if not (d / f"raw{n}.wav").exists():
            print(d.name, "recording deleted")
            continue
        saved = json.loads((d / f"raw{n}.json").read_text())
        x, rate = audio.load(d / f"raw{n}.wav")
        ask = json.loads((d / "request.json").read_text())
        fixes = [int(sys.argv[2])] if len(sys.argv) > 2 else [10]
        if ask.get("over") and not ask.get("chords"):
            ask["chords"] = song.chords(audio.load(d / "backing.wav")[0][:, 0], rate, ask["speed"] * 2.5 / ask["bpm"], len(ask["places"]))
        ask["fix"] = fixes[0]
        r = listen(x[:, 0], rate, saved["zero"], **(options(ask) | {"bpm": saved.get("bpm", ask["bpm"])}))
        tune = next(v for k, v in TUNES.items() if k in d.name)
        s, home = max(((score([(k["row"], (k["midi"] - h) % 12) for k in r["notes"]], tune), h) for h in range(12)),
                      key=lambda q: q[0]["right"])
        print(d.name, f"key heard {r['key']['heard']}, true root {NAMES[home]}, pulse {r['pulse']}: "
              f"{s['right']} of {len(tune)} exactly right, heard {len(r['notes'])}")
        for k in ("missed", "extra", "wrong pitch", "wrong row"):
            print("  ", k, sorted(s[k]))
