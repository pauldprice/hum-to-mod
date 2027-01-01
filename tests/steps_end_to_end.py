"""The drum grid with pretend sound devices and a robot at the keys and at the mic. No real mic, no sound.
Usage: python -m tests.steps_end_to_end SCRATCH_FOLDER"""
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

from humtool import audio, song
from tests import test_steps

OUT, MIC = "humtestout5", "humtestmic5"
os.environ.pop("HERDR_ENV", None)  # never open a pane in the user's session
work, text = Path(tempfile.mkdtemp(dir=sys.argv[1])), ""
mods = [subprocess.run(["pactl", "load-module", "module-null-sink", f"sink_name={n}"], capture_output=True, text=True, check=True).stdout.strip() for n in (OUT, MIC)]


def until(pattern, limit=30):
    global text
    end = time.monotonic() + limit
    while time.monotonic() < end:
        if select.select([fd], [], [], 0.02)[0]:
            try:
                text += os.read(fd, 65536).decode(errors="ignore")
            except OSError:
                pass
        if m := re.search(pattern, re.sub(r"\x1b\[[0-9;?]*[A-Za-z]", "", text)):
            text = ""
            return m
    raise SystemExit(f"never saw {pattern!r}; last screen:\n{text[-2500:]}")


def press(key, pattern):
    global text
    text = ""
    os.write(fd, key)
    return until(pattern)


def start(*args):
    global fd, pid
    pid, fd = pty.fork()
    if pid == 0:
        os.execvp(sys.executable, [sys.executable, "-m", "humtool", "sequence", *args])


def rest():
    out, end = "", time.monotonic() + 20
    while time.monotonic() < end:
        try:
            out += os.read(fd, 65536).decode(errors="ignore")
        except OSError:
            break
    os.waitpid(pid, 0)
    return out


try:
    time.sleep(0.4)
    os.environ.update(HUM_SINK=OUT, HUM_MIC=MIC, HUM_TAKES=str(work / "takes"), HUM_BEATS=str(work / "beats"))
    start("--bpm", "110", "--bars", "1", "--name", "robot")
    until("Nothing here yet")
    press(b"s", "Nothing to save")
    press(b"p", "Ready-made: rock")
    press(b"p", "Ready-made: dance")
    press(b"u", "> bass drum")
    press(b" ", "PLAYING")
    press(b"\r", r"bass drum +\|:\.")  # takes the first hit away while it plays
    press(b"\r", r"bass drum +\|x\.")
    press(b" ", "x is a hit")
    press(b"n", "ADD A LINE")
    for _ in range(9):
        os.write(fd, b"\x1b[B")
    until("> tom-toms low")
    press(b"\r", "> tom-toms low")
    want = "B..T..B.T..BT..."
    x, zero = test_steps.mouth(want, 4, 16, late=0.0)
    audio.save(work / "mouth.wav", x[int(zero * audio.RATE):])
    press(b"m", r"plays +tom-toms low")
    press(b" ", r"count-in +4")
    time.sleep(0.5)
    subprocess.Popen(["pw-cat", "-p", "--target", MIC, str(work / "mouth.wav")])
    print("beatboxed:", until(r"I heard \d+ hits[^.]*").group())
    print(press(b">", "Now: [a-z ]+").group())
    print(press(b"<", "Now: [a-z ]+").group())
    press(b"b", "2 bars")
    press(b"+", "111 BPM")
    press(b"\x1b", "Press ESC again")
    os.write(fd, b"\x1b")
    print(rest().strip()[-120:])
    start("--again", "last")
    until("111 BPM, 2 bars")
    os.write(fd, b"s")
    print(rest()[-1400:])
    state = json.loads(next((work / "takes").glob("*/outcome.json")).read_text())["result"]["steps"]
    got = {q["up"]: sorted(map(int, q["hits"])) for q in state["lines"] if q["kind"] == "tom"}
    right = {up: [b + r for b in (0, 16) for r, c in enumerate(want) if c == mark] for up, mark in ((-5, "B"), (5, "T"))}
    print("RIGHT" if got == right else f"WRONG: {got}, wanted {right}")
    _, plain, facts = song.backing(work / "beats/robot.mod", audio.RATE)
    print("saved song:", facts["bpm"], "BPM", round(facts["seconds"]), "seconds, peak", round(float(abs(plain).max()), 2))
finally:
    for m in mods:
        subprocess.run(["pactl", "unload-module", m])
