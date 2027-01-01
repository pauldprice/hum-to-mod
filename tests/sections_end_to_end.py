"""The section screen with pretend sound devices and a robot at the keys. No real mic, no sound.
Usage: python -m tests.sections_end_to_end SCRATCH_FOLDER [SONG.mod]"""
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

from humtool import audio
from tests.test_listen import hum

OUT, MIC = "humtestout4", "humtestmic4"
SONG = sys.argv[2] if len(sys.argv) > 2 else "beats/groove-parts.mod"
ROW = 6 * 2.5 / 139
TUNE = [(-4, 4, 59), (0, 8, 61), (8, 8, 64), (16, 8, 61), (24, 8, 59), (32, 8, 56), (40, 8, 59), (48, 12, 56)]
os.environ.pop("HERDR_ENV", None)  # never open a pane in the user's session
work = Path(tempfile.mkdtemp(dir=sys.argv[1]))
text = ""
mods = [subprocess.run(["pactl", "load-module", "module-null-sink", f"sink_name={n}"], capture_output=True, text=True, check=True).stdout.strip()
        for n in (OUT, MIC)]


def until(pattern, limit=25):
    global text
    end = time.monotonic() + limit
    while time.monotonic() < end:
        if select.select([fd], [], [], 0.02)[0]:
            try:
                text += os.read(fd, 65536).decode(errors="ignore")
            except OSError:
                pass
        if m := re.search(pattern, text):
            text = text[m.end():]
            return
    raise SystemExit(f"never saw {pattern!r}; last screen:\n{text[-1800:]}")


def press(key, pattern):
    global text
    text = ""
    os.write(fd, key)
    until(pattern)


def start(*args):
    global fd, pid
    pid, fd = pty.fork()
    if pid == 0:
        os.environ["LINES"] = "50"
        os.execvp(sys.executable, [sys.executable, "-m", "humtool", "take", *args])


def rest():
    out, end = "", time.monotonic() + 15
    while time.monotonic() < end:
        try:
            out += os.read(fd, 65536).decode(errors="ignore")
        except OSError:
            break
    os.waitpid(pid, 0)
    return out


class NoKeys:
    def get(self, wait):
        time.sleep(wait)
        return ""


def line_up():
    """Records the song itself through the microphone: it must fall on the rows it was recorded for."""
    from humtool import screen, song

    folder = work / "line"
    folder.mkdir()
    music, _, facts = song.backing(SONG, audio.RATE)
    audio.save(folder / "backing.wav", music)
    for at, lead in ((64, 32), (16, 16), (0, 0)):
        ask = {"over": SONG, "bpm": facts["bpm"], "speed": facts["speed"], "beat": 4, "skip": at, "lead": lead, "stop": at + 36, "max_seconds": (at + 36) * ROW + 0.3}
        os.environ["HUM_MIC"] = OUT
        x, zero = screen.record(NoKeys(), folder, ask, 1)
        os.environ["HUM_MIC"] = MIC
        a, want = int(zero * audio.RATE), music[round(at * ROW * audio.RATE):][:int(20 * ROW * audio.RATE)]
        near = {d: float(np.dot(x[a + d:a + d + len(want)], want)) for d in range(-9600, 9600, 24) if a + d >= 0}
        print(f"section at row {at}: song found {1000 * max(near, key=near.get) / audio.RATE:+.1f} ms from its place; recorded {len(x) / audio.RATE - zero:.2f} s of {36 * ROW:.2f}")


def sing(shift, number):
    """Records a take of the chosen section; nobody presses stop."""
    x, zero = hum([(r + 8, n, m + shift) for r, n, m in TUNE], bpm=139, count_in=0, jitter=0.01, late=0.0)
    audio.save(work / f"hum{number}.wav", x[int(zero * audio.RATE):])
    press(b" ", r"PRE-CHORUS in 2\b")  # 8 rows to go: the pickup starts 4 rows later
    subprocess.Popen(["pw-cat", "-p", "--target", MIC, str(work / f"hum{number}.wav")])
    until(r"PRE-CHORUS: bar 4 of 4")
    until(rf"Take {number}: I heard (\d+) notes")


try:
    time.sleep(0.4)
    os.environ.update(HUM_SINK=OUT, HUM_MIC=MIC, HUM_TAKES=str(work / "takes"))
    line_up()
    start("--over", SONG, "--key", "B", "--step", "2", "--name", "robot", "--section", "64-128:PRE-CHORUS", "--section", "192-320:CHORUS")
    until("no takes yet")
    press(b"\r", "Nothing is chosen yet")
    sing(0, 1)
    sing(5, 2)
    print("recorded two takes; each stopped by itself")
    press(b"\x1b[D", r"\[1\]   2")
    press(b"\x1b[D", "none used")
    press(b"\x1b[C", r"\[1\]   2")
    press(b"-", r"now 9\)")
    press(b"+", r"now 10\)")
    press(b"o", "I heard")
    press(b"a", "I heard")
    press(b"\x1b[B", "> CHORUS")
    press(b"n", "NEW SECTION: bars 13-20")
    press(b"\x1b[C", "NEW SECTION: bars 14-20")
    press(b"\r", "move the END")
    press(b"\x1b[D", "NEW SECTION: bars 14-19")
    press(b"\r", "> My bars 14-19")
    print("made a section by hand")
    press(b"\x1b", "Press ESC again")
    os.write(fd, b"\x1b")
    print(rest().strip()[-150:])
    start("--again", "last")
    until("> My bars 14-19")
    press(b"\x1b[A", "Whole song")
    print("opened again with its takes")
    os.write(fd, b"\r")
    sheet = rest()
    print(sheet[:3000])
    o = json.loads(next((work / "takes").glob("*/outcome.json")).read_text())["result"]
    got = [(n["row"] - 64, n["midi"]) for n in o["notes"]]
    want = [(r, m + o["moved_semitones"]) for r, _, m in TUNE]
    print("RIGHT" if got == want else f"WRONG: got {got}, want {want}")
    r = subprocess.run([sys.executable, "-m", "humtool", "read", "--fix", "9", "--part", "bass"], capture_output=True, text=True)
    print("--- read again as bass\n" + (r.stdout or r.stderr)[:400])
    print("FOLDER", work)
finally:
    for m in mods:
        subprocess.run(["pactl", "unload-module", m])
