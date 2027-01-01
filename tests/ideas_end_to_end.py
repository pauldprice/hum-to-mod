"""The idea screen: a robot hears an idea, mixes two, likes one, keeps one and leaves, with a library of its own.
Usage: python -m tests.ideas_end_to_end SCRATCH_FOLDER"""
import json
import os
import subprocess
import sys
import tempfile
import time
from pathlib import Path

from tests.robot import Robot

work = Path(tempfile.mkdtemp(dir=sys.argv[1]))
os.environ.update(HUM_TAKES=str(work / "takes"), HUM_LIBRARY=str(work / "library"), COLUMNS="140")
bot = Robot("ideas")


def sounding():
    sinks = {s["name"]: s["index"] for s in json.loads(subprocess.run(["pactl", "-f", "json", "list", "sinks"], capture_output=True, text=True).stdout)}
    return any(i["sink"] == sinks[bot.out] for i in json.loads(subprocess.run(["pactl", "-f", "json", "list", "sink-inputs"], capture_output=True, text=True).stdout))


try:
    bot.start("ideas", "rainy", "night", "--count", "2", "--seed", "4")
    bot.until("hear one", 60)
    bot.press(b"1", r"0:01 of 0:\d\d")
    on = sounding()
    bot.press(b"c", r"0:(1|2)\d of 0:\d\d")
    bot.press(b" ")
    time.sleep(0.6)
    off = not sounding()
    bot.press(b"m", "whose CHORDS")
    bot.press(b"2", "whose MELODY")
    bot.press(b"1", r"chords of 2, melody of 1")
    bot.until(r"3   .*0:01 of", 40)
    bot.press(b"-", r"3 - ")
    bot.press(b"w", "What don't you like about idea 3")
    bot.press("too busy,\nknock 1 off \u2019n try again".encode(), "try again_")
    bot.press(b"\r", r'"too busy, knock 1 off .n try\s+again"\s+\(at 0:\d\d,\s+first\s+part\)')
    bot.press(b"w", "What don't you")
    bot.press(b"zzz", "zzz_")
    bot.press(b"\x1b", "hear one")
    bot.press(b"\x1b[A", r"> 2")
    bot.press(b"w", "What do you think of idea 2")
    bot.press(b"love the bass\r", '"love the bass"')
    bot.press(b"k", "Kept in your library")
    os.write(bot.fd, b"\r")
    end = bot.rest()
    taste = [(q["idea"][-1], q["like"]) for q in json.loads((work / "library/taste.json").read_text())]
    said = {n: [q["text"] for q in v] for n, v in json.loads(next((work / "takes").glob("*/comments.json")).read_text()).items()}
    noted = "love the bass" in next((work / "library/ideas").glob("*/notes.md")).read_text()
    wrote = said == {"3": ["too busy, knock 1 off \u2019n try again"], "2": ["love the bass"]} and noted and "wrote about idea 2" in end
    kept = list((work / "library/ideas").glob("*/clip.mod"))
    print("ideas", "RIGHT" if wrote and on and off and taste == [("3", -1), ("2", 1)] and len(kept) == 1 and "kept idea 2" in end and "mixed the chords of 2 with the melody of 1" in end else f"WRONG {on, off, said, noted, taste, kept, end[-400:]}")
finally:
    bot.close()
