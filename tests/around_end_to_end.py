"""Take after take: a robot sings a section three times over and stops in the third.
Usage: python -m tests.around_end_to_end SCRATCH_FOLDER"""
import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path

import numpy as np

from humtool import audio
from tests.robot import Robot
from tests.test_listen import hum

SONG, ROW = "beats/groove-parts.mod", 6 * 2.5 / 139
TUNES = [[(-4, 4, 59), (0, 8, 61), (8, 8, 64), (16, 8, 61), (24, 8, 59), (32, 8, 56), (40, 8, 59), (48, 12, 56)],
         [(-4, 4, 59), (0, 8, 61), (8, 8, 64), (16, 8, 66), (24, 8, 64), (32, 8, 61), (40, 8, 59), (48, 12, 61)]]
work = Path(tempfile.mkdtemp(dir=sys.argv[1]))
os.environ["HUM_TAKES"] = str(work / "takes")
bot = Robot("around")
try:
    # one long hum: 8 rows of quiet, then a tune every 80 rows (64 and a bar to breathe)
    everything = [(r + 8 + 80 * k, n, m) for k, tune in enumerate([*TUNES, TUNES[0]]) for r, n, m in tune]
    x, zero = hum(everything, bpm=139, count_in=0, jitter=0.01, late=0.0)
    audio.save(work / "hum.wav", x[int(zero * audio.RATE):])
    bot.start("take", "--over", SONG, "--key", "B", "--step", "2", "--name", "around", "--section", "64-128:PRE-CHORUS")
    bot.until("take after take")
    bot.press(b"l", r"PRE-CHORUS in 2\b")
    voice = subprocess.Popen(["pw-cat", "-p", "--target", bot.mic, str(work / "hum.wav")])
    bot.until(r"take 1: bar 4 of 4")
    bot.until(r"take 2 in 2\b")
    bot.until(r"take 2: bar 4 of 4")
    bot.until(r"take 3: bar 2 of 4")
    bot.press(b" ", "Listening to take 2 of 2")
    voice.terminate()
    bot.until(r"2 new takes")
    bot.press(b"\x1b[D", r"\[1\]   2")
    os.write(bot.fd, b"\r")
    bot.rest()
    folder = next((work / "takes").glob("*/outcome.json")).parent
    for n, tune in enumerate(TUNES, 1):
        got = [(q["row"] - 64, q["midi"]) for q in json.loads((folder / f"heard{n}.json").read_text())["notes"]]
        up = {b[1] - a[2] for a, b in zip(tune, got)}
        print(f"take {n}:", "RIGHT" if [g[0] for g in got] == [t[0] for t in tune] and len(up) == 1 else f"WRONG {got}")
        x, at = audio.load(folder / f"raw{n}.wav")[0][:, 0], json.loads((folder / f"raw{n}.json").read_text())["zero"]
        print(f"  {len(x) / audio.RATE:.2f} s, first row at {at:.3f} s, loudest {np.abs(x).max():.2f}")
    print("files:", sorted(p.name for p in folder.glob("raw*.wav")))
finally:
    bot.close()
