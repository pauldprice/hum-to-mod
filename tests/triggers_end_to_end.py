"""The trigger screen: a robot marks hits and moods while a song plays, moves one, takes one out and saves.
Usage: python -m tests.triggers_end_to_end SCRATCH_FOLDER"""
import json
import os
import subprocess
import sys
import tempfile
import time
from pathlib import Path

from humtool import song
from tests.robot import Robot

work, HOME = Path(tempfile.mkdtemp(dir=sys.argv[1])), Path(__file__).resolve().parent.parent
os.environ.update(HUM_TAKES=str(work / "takes"), HUM_BEATS=str(work / "beats"), HUM_MIDI="Midi Through")
bot, source = Robot("trig"), HOME / "beats" / "first-grid-rising.mod"
row = 15 / 132


def tap(key):
    os.write(bot.fd, f"\x1b[{ord(key)}u\x1b[{ord(key)};1:3u".encode())


try:
    bot.start("triggers", str(source), "--name", "robot")
    while "\x1b[?u" not in bot.text:
        bot.read()
    os.write(bot.fd, b"\x1b[?11u")
    bot.until("PIANO   Midi Through")
    os.write(bot.fd, b"\x1b[32u\x1b[32;1:3u")
    zero = time.monotonic() + 0.05 + 0.024 + 0.01  # the lead, and the way to the ear
    for at, what in ((8, "1"), (15.7, "w"), (24.3, "3"), (32, "midi"), (40.2, "2")):  # a mood a little early, a hit a little late
        while time.monotonic() < zero + at * row - (0.055 if what == "midi" else 0):
            bot.read(0.002)
        if what == "midi":
            subprocess.Popen(["aseqsend", "-p", "14:0", "90 41 40"])  # F above middle C: the fourth hit
        else:
            tap(what)
    time.sleep(0.4)
    bot.press(b"\x1b[32u\x1b[32;1:3u", "paused")
    bot.press(b".\x1b[46;1:3u", "Moved to")
    bot.press(b"\x1b[A", "triggers, 5 new")
    bot.press(b"\x1b[127u\x1b[127;1:3u", "Took out " + song.HITS[4])
    os.write(bot.fd, b"\x1b[13u\x1b[13;1:3u")
    print(bot.rest()[-900:])
    out = work / "beats" / "robot-marks.mod"
    t = song.triggers(out)
    got = [(h["hit"], h["position"], h["row"]) for h in t["hits"]], [(m["mood"], m["position"], m["row"]) for m in t["moods"]]
    print("triggers", "RIGHT" if got == ([(1, 0, 8), (3, 0, 24), (2, 0, 41)], [("spooky", 0, 16)]) else f"WRONG {got}")
finally:
    bot.close()
