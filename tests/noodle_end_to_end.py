"""The noodle screen: a robot plays a tune over and over on the keys, with mistakes and no click, then sings one into a pretend mic.
Usage: python -m tests.noodle_end_to_end SCRATCH_FOLDER"""
import json
import os
import subprocess
import sys
import tempfile
import time
from pathlib import Path

import numpy as np

from humtool import audio, song
from tests.noodled import sound
from tests.robot import Robot

work = Path(tempfile.mkdtemp(dir=sys.argv[1]))
os.environ.update(HUM_TAKES=str(work / "takes"), HUM_BEATS=str(work / "beats"))
bot = Robot("noodle")
SPACE, ENTER, ESC = b"\x1b[32u\x1b[32;1:3u", b"\x1b[13u\x1b[13;1:3u", b"\x1b[27u\x1b[27;1:3u"
TUNE = [("z", 4), ("c", 4), ("b", 6), ("v", 2), ("c", 4), ("x", 4), ("z", 8)]  # C E G F E D C
STEP = dict(zip("zxcvbnm", (0, 2, 4, 5, 7, 9, 11)))


def rounds(rng, times=5, slow=0.0):
    """[(when, key, long)]: uneven, with a wrong note, a stumble and a fresh start. slow: how much the last notes drag, each time."""
    out, now = [], 0.3
    for k in range(times):
        row = 0.055 * rng.uniform(0.93, 1.07)
        for i, (c, n) in enumerate(TUNE):
            long = n * row * rng.uniform(0.96, 1.04) * (1 + slow * max(0, i - 3))
            out.append((now, "m" if (k, i) == (1, 2) else c, long * 0.85))
            now += long + (0.7 if (k, i) == (2, 4) else 0)
            if (k, i) == (3, 3):  # loses the way and starts over
                now += 0.6
                break
        now += rng.choice([0, 0.5])
    return out


def key(c, up=False):
    os.write(bot.fd, f"\x1b[{ord(c)};1:{3 if up else 1}u".encode())


def play(tune):
    zero = time.monotonic()
    for when, c, up in sorted([(a, c, False) for a, c, n in tune] + [(a + n, c, True) for a, c, n in tune]):
        while time.monotonic() < zero + when:
            bot.read(max(0, min(0.005, zero + when - time.monotonic())))
        key(c, up)


def open_it(*args):
    bot.start("noodle", *args)
    while "\x1b[?u" not in bot.text:
        bot.read()
    os.write(bot.fd, b"\x1b[?11u")
    bot.until("SPACE  start")


def outcome(name):
    return json.loads(next((work / "takes").glob(f"*{name}/outcome.json")).read_text())


def check(name, low):
    o = outcome(name)
    notes = o["result"]["keys"][0]["layers"][0]["notes"]
    got, want = [n["midi"] - low for n in notes], [STEP[c] for c, _ in TUNE]
    gaps = [b["row"] - a["row"] for a, b in zip(notes, notes[1:])]
    lengths = [n for _, n in TUNE][:-1]
    print(f"{name}: tune", "RIGHT" if got == want else f"WRONG {got}", " lengths", "RIGHT" if any(gaps == [int(n * k) for n in lengths] for k in (0.5, 1, 2)) else f"WRONG {gaps}",
          f" {o['result']['bpm']:g} BPM, tempo changes {o['result']['noodle']['tempo']}")
    rows, seconds = song.timeline(o["song"])
    x = song.backing(o["song"], audio.RATE)[0]
    print(f"   song: {seconds:.0f} s, {song.voices(Path(o['song']).read_bytes())} voices, starts at {rows[0][5]} BPM, loudest {np.abs(x).max():.2f}")
    return o


try:
    rng = np.random.default_rng(4)
    open_it("--name", "keysy", "--sound", "piano")
    bot.press(b"\x1b[27u\x1b[27;1:3u", "ESC again")
    bot.press(SPACE, "I'M LISTENING")
    play(rounds(rng, slow=0.18))
    time.sleep(0.3)
    m = bot.press(SPACE, r"You went round about (\d+) times?\. (\d+) notes or chords, ([\d.]+) BPM")
    print("on the screen:", m.group().strip())
    bot.press(b"\x1b[C", r"Beat [\d.]+:  \[")  # a doubtful spot: another note there, and back
    bot.press(b"\x1b[B", r"Beat [\d.]+: +\S+ +\[")
    bot.press(b"\x1b[A", r"Beat [\d.]+:  \[")
    bot.press(SPACE, "I'M LISTENING")  # some more of it
    play(rounds(rng, 3, slow=0.18))
    bot.press(SPACE, r"You went round about \d+ times")
    bot.press(b"`", "just how you played it")
    bot.press(b"\\", "PLAYING the keyboard")
    os.write(bot.fd, ENTER)
    print(bot.rest()[-1900:])
    check("keysy", 60)
    # sung into the mic, on its own and out of tune
    notes, low = [], 60
    for a, c, n in rounds(rng, 5):
        notes.append({"on": a * 1.6, "off": (a + n) * 1.6, "midi": low + STEP[c], "loud": 0.7, "sure": 1.0})
    audio.save(work / "sung.wav", sound(notes, "voice"))
    open_it("--on", "voice", "--name", "sung")
    bot.press(SPACE, "I'M LISTENING")
    time.sleep(0.5)
    subprocess.run(["pw-cat", "-p", "--target", bot.mic, str(work / "sung.wav")])
    bot.press(SPACE, r"You went round about \d+ times")
    os.write(bot.fd, ENTER)
    bot.rest()
    check("sung", low)
    # left without keeping, opened again and kept
    bot.start("noodle", "--again", next((work / "takes").glob("*sung")).name)
    bot.until("You went round")
    os.write(bot.fd, ESC)
    time.sleep(0.2)
    os.write(bot.fd, ESC)
    print("left:", bot.rest().strip().splitlines()[-1][-150:])
finally:
    bot.close()
