"""Guitar flow with pretend sound devices and a robot at the keys, strummed by a real player. No real mic, no sound.
Usage: python -m tests.chords_end_to_end SCRATCH_FOLDER GUITARSET_FOLDER"""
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

from humtool import audio, chords, kit, song

OUT, MIC = "chordtestout", "chordtestmic"
for v in ("HERDR_ENV", "HERDR_PANE_ID"):
    os.environ.pop(v, None)  # never open a pane in the user's session
work = Path(tempfile.mkdtemp(dir=sys.argv[1]))
os.environ.update(HUM_SINK=OUT, HUM_MIC=MIC, HUM_TAKES=str(work / "takes"), HUM_BEATS=str(work / "beats"))
beat = work / "beat.mod"
kit.write_mod(beat, "beat", {0: {"kick": 1}, 4: {"snare": 1}, 8: {"kick": 1}, 12: {"snare": 1}}, 16, 16, 98, 6)
x, rate = audio.load(Path(sys.argv[2]) / "01_SS3-98-C_comp_mic.wav")
audio.save(work / "guitar.wav", soxr.resample(x[:, 0], rate, audio.RATE)[: int(39.1 * audio.RATE)])
want = [w for w in "C G Am Em F C F G".split() for _ in (0, 1)]

mods = [subprocess.run(["pactl", "load-module", "module-null-sink", f"sink_name={n}"], capture_output=True, text=True, check=True).stdout.strip() for n in (OUT, MIC)]
screen = ""
try:
    time.sleep(0.4)
    pid, fd = pty.fork()
    if pid == 0:
        os.execvp(sys.executable, [sys.executable, "-m", "humtool", "chords", "--over", str(beat), "--name", "Robot Song"])

    def until(pattern, limit=12):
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
                return m.group(0).replace("\r", "")
        raise SystemExit(f"never saw {pattern!r}; last screen:\n{screen[-1800:]}")

    print(until("Strum chords.*SPACE  start"))
    os.write(fd, b" ")
    until("count-in  4")
    time.sleep(60 / 98 - 0.05)
    subprocess.Popen(["pw-cat", "-p", "--target", MIC, str(work / "guitar.wav")]).wait()
    os.write(fd, b" ")
    print("SCREEN:", until("I heard .*seventh"))
    os.write(fd, b"\x1b[C\x1b[C\x1b[B")  # the next likely chord for bar 2, then its real name again
    time.sleep(1.5)
    os.write(fd, b"g")
    time.sleep(1.5)
    os.write(fd, b"s")
    until("left to ring")
    os.write(fd, b"s")
    until("one string at a time")
    os.write(fd, b"s")
    until("your strumming")
    time.sleep(1.5)
    subprocess.run(["timeout", "-s", "INT", "3", "pw-record", "-P", "{ stream.capture.sink=true }", "--target", OUT, "--channels", "1", "--format", "s16", "--rate", "48000", str(work / "ear.wav")])
    print("song is audible, peak", round(float(np.abs(audio.load(work / "ear.wav")[0]).max()), 2))
    os.write(fd, b"\r")
    print(until("CHORDS kept.*cents\\.[^\r]*"))
    os.waitpid(pid, 0)
    done = json.loads(next((work / "takes").glob("*/outcome.json")).read_text())
    got = [chords.name(c) for c in done["result"]["chords"]]
    print("chords right:", sum(a == b for a, b in zip(got, want)), "of", len(want), got if got != want else "")
    x, _, facts = song.backing(done["song"], audio.RATE, mute=[v for v in (1, 2, 3, 4) if v != done["result"]["voice"]])
    again = chords.listen(x[: int(39 * audio.RATE)], audio.RATE, 0, 98)
    print("the saved guitar, heard back:", [chords.name(c) for c in again["chords"]])
finally:
    for m in mods:
        subprocess.run(["pactl", "unload-module", m])
