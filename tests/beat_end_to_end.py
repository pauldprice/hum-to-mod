"""Beatbox flow with pretend sound devices and a robot at the keys. No real mic, no sound.
Usage: python -m tests.beat_end_to_end SCRATCH_FOLDER PATH/AVP_Dataset"""
import json
import os
import pty
import re
import select
import subprocess
import sys
import tempfile
import time
from pathlib import Path

import numpy as np
import soxr

from humtool import audio, drums, song
from tests.avp import FILES

OUT, MIC = "beattestout", "beattestmic"
for v in ("HERDR_ENV", "HERDR_PANE_ID"):
    os.environ.pop(v, None)  # never open a pane in the user's session
work = Path(tempfile.mkdtemp(dir=sys.argv[1]))
os.environ.update(HUM_SINK=OUT, HUM_MIC=MIC, HUM_TAKES=str(work / "takes"), HUM_VOICE=str(work / "voice"), HUM_BEATS=str(work / "beats"))
bank = {}
for kind, label in FILES.items():
    x, rate = audio.load(Path(sys.argv[2]) / f"Personal/Participant_11/P11_{label}_Personal.wav")
    x = soxr.resample(x[:, 0], rate, audio.RATE)
    hits = [h[0] for h in drums.examples_of(x, audio.RATE)]
    bank[kind] = [x[max(0, int((a - 0.02) * audio.RATE)):int(min(b - 0.03, a + 0.6) * audio.RATE)] for a, b in zip(hits, hits[1:])]
    lesson = np.zeros(int(9 * audio.RATE))
    for i, s in enumerate(bank[kind][:8]):
        audio.add(lesson, 0.6 + i * 0.8, s)
    audio.save(work / f"{kind}.wav", lesson)
BEAT, KIND = "B.H.S.H.B.B.S.H.", {v: k for k, v in drums.LETTER.items()}
row, rng = 0.15, np.random.default_rng(3)
take = np.zeros(int(66 * row * audio.RATE))
for r in range(65):  # four bars and a last hit on the one
    if (c := BEAT[r % 16]) != ".":
        s = bank[KIND[c]][8 + r % (len(bank[KIND[c]]) - 8)][: int(1.8 * row * audio.RATE)]
        audio.add(take, max(0, r * row + rng.normal(0.02, 0.015)), s)
audio.save(work / "take.wav", take)

mods = [subprocess.run(["pactl", "load-module", "module-null-sink", f"sink_name={n}"], capture_output=True, text=True, check=True).stdout.strip() for n in (OUT, MIC)]
screen = ""
try:
    time.sleep(0.4)
    pid, fd = pty.fork()
    if pid == 0:
        os.execvp(sys.executable, [sys.executable, "-m", "humtool", "beat", "--bpm", "100", "--name", "Robot Beat"])

    def until(pattern, limit=10):
        global screen
        end = time.monotonic() + limit
        while time.monotonic() < end:
            if select.select([fd], [], [], 0.02)[0]:
                try:
                    screen += os.read(fd, 65536).decode(errors="ignore")
                except OSError:
                    break
            if m := re.search(pattern, screen, re.S):
                screen = screen[m.end():]
                return m
        raise SystemExit(f"never saw {pattern!r}; last screen:\n{screen[-1800:]}")

    def mic(name):
        return subprocess.Popen(["pw-cat", "-p", "--target", MIC, str(work / name)])

    for i, kind in enumerate(drums.KINDS):
        until(f"SOUND {i + 1} of 4.*SPACE  start")
        os.write(fd, b" ")
        until("GO")
        p = mic(f"{kind}.wav")
        until("O O O O O O O O")
        p.wait()
    print(until(r"tell your four sounds apart\..*?SPACE").group(0).replace("\r", ""))
    os.write(fd, b" ")
    until("then beatbox")
    os.write(fd, b" ")
    until("count-in  4")
    time.sleep(0.6 - 0.05)
    mic("take.wav").wait()
    os.write(fd, b" ")
    print("SCREEN:", until(r"I heard .*clear it").group(0).replace("\r", ""))
    os.write(fd, b"\x1b[C")
    os.write(fd, b"l")
    until("loop is 2 bars")
    time.sleep(0.3)
    for _ in range(3):
        os.write(fd, b"l")
        time.sleep(0.3)
        if re.search("loop is 1 bar", screen):
            break
    os.write(fd, b"f")
    until("snare: ON")
    os.write(fd, b"\x1b[C")
    time.sleep(0.3)
    os.write(fd, b"c")
    until("cymbal .*?C")
    ear = work / "ear.wav"
    subprocess.run(["timeout", "-s", "INT", "3", "pw-record", "-P", "{ stream.capture.sink=true }", "--target", OUT, "--channels", "1", "--format", "s16", "--rate", "48000", str(ear)])
    print("loop is audible, peak", round(float(np.abs(audio.load(ear)[0]).max()), 2))
    os.write(fd, b"\r")
    print(until("BEAT kept.*unsure").group(0).replace("\r", ""))
    os.waitpid(pid, 0)
    done = json.loads(next((work / "takes").glob("*/outcome.json")).read_text())
    _, _, facts = song.backing(done["song"], audio.RATE)
    assert facts["bpm"] == 100 and song.only_drums(done["song"], facts["rows"])
    grid = {int(r): sorted(d) for r, d in done["result"]["grid"].items()}
    want = {r: [KIND[c]] for r, c in enumerate(BEAT) if c != "."}
    print("heard right:", {r: d for r, d in grid.items() if want.get(r) != d} or "every place", "(plus the cymbal put in by hand)")
    print("FOLDER", work)
finally:
    for m in mods:
        subprocess.run(["pactl", "unload-module", m])
