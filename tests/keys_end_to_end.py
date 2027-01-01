"""The keyboard screen: a robot plays chords and a tune in time, layers them and keeps them. Also measures the delay from key to sound.
Usage: python -m tests.keys_end_to_end SCRATCH_FOLDER"""
import json
import os
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path

import numpy as np

from humtool import audio, song
from tests.robot import Robot

work = Path(tempfile.mkdtemp(dir=sys.argv[1]))
os.environ.update(HUM_TAKES=str(work / "takes"), HUM_BEATS=str(work / "beats"))
bot = Robot("keys")


def delay():
    """Compares when the engine thinks a click is heard, and when a key sounds, with a recording of its output."""
    from humtool import synth

    got, engine = [], synth.Engine()
    rec = subprocess.Popen(["pw-record", "--target", bot.out, "-P", json.dumps({"stream.capture.sink": True}), "--rate", "48000", "--channels", "1", "--format", "s16", "--latency", "128", "--raw", "-"], stdout=subprocess.PIPE)

    def read():
        while d := rec.stdout.read1(4096):
            got.append((time.monotonic(), np.frombuffer(d[:len(d) // 2 * 2], dtype="<i2")))

    threading.Thread(target=read, daemon=True).start()
    time.sleep(3)  # the sound system settles first
    click = np.zeros(24000, dtype=np.float32)
    click[:480] = 0.8
    engine.start(np.zeros(4800), click)
    time.sleep(0.4)
    thinks = [time.monotonic() - engine.heard() for _ in range(20) if not time.sleep(0.05)]
    time.sleep(1)
    engine.stop()
    time.sleep(0.2)
    beep, pressed = synth.Instrument("x", np.ones(9000) * 0.9), []
    for i in range(20):
        pressed.append(time.monotonic())
        engine.on(beep, 72, 0.8)
        time.sleep(0.05)
        engine.off(72)
        time.sleep(0.2 + 0.003 * (i % 5))
    time.sleep(0.3)
    rec.terminate()
    engine.close()
    n = np.cumsum([len(x) for _, x in got])
    base = np.median([a - t * audio.RATE for a, (t, _) in zip(n, got)])
    loud = np.abs(np.concatenate([x for _, x in got]).astype(int)) > 4000
    starts = np.flatnonzero(loud[1:] & ~loud[:-1]) + 1
    starts = (np.array([s for i, s in enumerate(starts) if i == 0 or s - starts[i - 1] > 4000]) - base) / audio.RATE
    first = np.median(thinks)
    off = [s - first - round((s - first) / 0.5) * 0.5 for s in starts if s < first + 2]
    keys = [min(s - p for s in starts if s > p) for p in pressed]
    print(f"clicks sound {1000 * np.median(off):+.1f} ms from where the screen thinks (it varies by {1000 * np.ptp(thinks):.1f} ms); key to sound {1000 * np.median(keys):.0f} ms, at most {1000 * max(keys):.0f}")


def key(c, up=False, shift=False):
    os.write(bot.fd, f"\x1b[{ord(c)};{2 if shift else 1}:{3 if up else 1}u".encode())


def play(tune, row, zero):
    """tune: [(row, rows long, keys)]."""
    todo = sorted([(zero + r * row + 0.012 * (i % 3 - 1) + 0.008 * j, c, False) for i, (r, n, keys) in enumerate(tune) for j, c in enumerate(keys)]
                  + [(zero + (r + n) * row - 0.03, c, True) for r, n, keys in tune for c in keys])
    for when, c, up in todo:
        while time.monotonic() < when:
            bot.read(max(0, min(0.005, when - time.monotonic())))
        key(c, up)


def open_it(*args):
    bot.start("keys", *args)
    while "\x1b[?u" not in bot.text:
        bot.read()
    os.write(bot.fd, b"\x1b[?11u")


ROW, CHORDS, TUNE = 15 / 120, [(0, 8, "zcb"), (8, 8, "xvn"), (16, 8, "zcb"), (24, 7, "xvn")], [(0, 3, "q"), (3, 3, "w"), (6, 2, "e"), (8, 7, "r"), (18, 2, "t"), (20, 2, "r"), (22, 2, "e")]
try:
    delay()
    open_it("--bpm", "120", "--bars", "2", "--name", "robot", "--sound", "organ")
    bot.until("SOUND   organ")
    key("z", shift=True)
    bot.until(r"C-?2|C2")
    key("z", up=True)
    bot.press(b"\x1b[32u\x1b[32;1:3u", r"RECORDING in 4")
    bot.until(r"RECORDING take 1 ")
    zero = time.monotonic()
    play(CHORDS + [(r + 32, n, k) for r, n, k in CHORDS], ROW, zero)
    time.sleep(0.4)
    bot.press(b"\x1b[32u\x1b[32;1:3u", r"2 new takes")
    bot.press(b"\\", "LAYER")
    bot.press(b"\x1b[B", r"SOUND   strings")
    bot.press(b"\x1b[32u\x1b[32;1:3u", r"RECORDING take 3 ")
    play(TUNE, ROW, time.monotonic())
    time.sleep(0.6)
    bot.press(b"\x1b[32u\x1b[32;1:3u", r"on top of take 2")
    bot.press(b"\x1b[27u\x1b[27;1:3u", "")
    bot.press(b"\x1b[27u\x1b[27;1:3u", "leave")
    bot.press(b"\x1b[27u\x1b[27;1:3u")
    print(bot.rest().strip()[-160:])
    open_it("--again", "last")
    bot.until(r"\[3\]")
    os.write(bot.fd, b"\x1b[13u\x1b[13;1:3u")
    sheet = bot.rest()
    print(sheet[-2600:])
    o = json.loads(next((work / "takes").glob("*robot/outcome.json")).read_text())
    a, b = o["result"]["keys"][0]["layers"]
    got = [[(n["row"], n["midi"]) for n in q["notes"]] for q in (a, b)]
    step = dict(zip("zxcvbnqwert", (60, 62, 64, 65, 67, 69, 72, 74, 76, 77, 79)))
    want = [sorted((r, step[c]) for r, _, keys in t for c in keys) for t in (CHORDS, TUNE)]
    print("chords", "RIGHT" if got[0] == want[0] else f"WRONG {got[0]}", " tune", "RIGHT" if got[1] == want[1] else f"WRONG {got[1]}")
    rows, seconds = song.timeline(o["song"])
    x = song.backing(o["song"], audio.RATE)[0]
    print(f"song: {rows[0][5]} BPM, {seconds:.0f} s, {song.voices(Path(o['song']).read_bytes())} voices, loudest {np.abs(x).max():.2f}, quietest second {min(np.sqrt(np.mean(x[i:i + 48000]**2)) for i in range(0, len(x) - 48000, 48000)):.3f}")
    # over a song, with the song's own sound
    open_it("--over", "beats/groove-parts.mod", "--name", "over", "--section", "64-96:Bit", "--sound", "bass")
    bot.until("SONG    Bit")
    bot.press(b"\x1b[32u\x1b[32;1:3u", r"RECORDING take 1 ")
    play([(0, 4, "z"), (8, 4, "c")], 6 * 2.5 / 139, time.monotonic())
    time.sleep(1.2)
    bot.press(b"\x1b[32u\x1b[32;1:3u", r"TAKES")
    os.write(bot.fd, b"\x1b[13u\x1b[13;1:3u")
    print(bot.rest()[-1500:])
    # a held key, repeated by the desktop in each of three ways, is one long note
    open_it("--bpm", "120", "--bars", "2", "--name", "held", "--sound", "organ")
    bot.until("SOUND   organ")
    bot.press(b"\x1b[32u\x1b[32;1:3u", r"RECORDING take 1 ")
    zero = time.monotonic()
    for start, c, again in ((0, "z", b"\x1b[%d;1:2u"), (10, "c", b"\x1b[%du"), (20, "b", b"\x1b[%d;1:3u\x1b[%du")):
        while time.monotonic() < zero + start * ROW:
            bot.read()
        key(c)
        time.sleep(0.4)
        while time.monotonic() < zero + (start + 8) * ROW:
            os.write(bot.fd, again % ((ord(c),) * again.count(b"%d")))
            time.sleep(0.03)
        key(c, True)
    time.sleep(0.2)
    bot.press(b"\x1b[32u\x1b[32;1:3u", r"TAKES")
    os.write(bot.fd, b"\x1b[13u\x1b[13;1:3u")
    bot.rest()
    o = json.loads(next((work / "takes").glob("*held/outcome.json")).read_text())
    got = [(n["row"], n["end_row"] - n["row"], n["midi"]) for n in o["result"]["keys"][0]["layers"][0]["notes"]]
    print("held notes", "RIGHT" if [g[::2] for g in got] == [(0, 60), (10, 64), (20, 67)] and all(7 <= g[1] <= 9 for g in got) else f"WRONG {got}")
    # a MIDI keyboard: deep and high notes, soft and loud, a chord held by the pedal
    os.environ["HUM_MIDI"] = "Midi Through"
    open_it("--bpm", "120", "--bars", "2", "--name", "midi", "--sound", "piano")
    bot.until("MIDI    Midi Through")
    bot.press(b"\x1b[32u\x1b[32;1:3u", r"RECORDING take 1 ")
    zero = time.monotonic()
    for row, data in ((0, "90 24 40"), (4, "80 24 00"), (8, "90 3C 20"), (12, "80 3C 00"), (15.5, "B0 40 7F"), (16, "90 3C 7F 90 40 7F 90 43 7F"), (17, "80 3C 00 80 40 00 80 43 00"),
                      (24, "B0 40 00"), (28, "90 60 50"), (30, "90 60 00")):
        while time.monotonic() < zero + row * ROW:
            bot.read(0.002)
        subprocess.Popen(["aseqsend", "-p", "14:0", data])
    time.sleep(0.15)
    bot.press(b"\x1b[32u\x1b[32;1:3u", r"TAKES")
    os.write(bot.fd, b"\x1b[13u\x1b[13;1:3u")
    print(bot.rest()[-1500:])
    o = json.loads(next((work / "takes").glob("*midi/outcome.json")).read_text())
    notes = o["result"]["keys"][0]["layers"][0]["notes"]
    got = [(n["row"], n["end_row"], n["midi"], n["note"], n["sound"]) for n in notes]
    want = [(0, 4, 36, "C-2", 0), (8, 12, 60, "C-2", 1), (16, 24, 60, "C-2", 1), (16, 24, 64, "E-2", 1), (16, 24, 67, "G-2", 1), (28, 30, 96, "C-3", 2)]
    print("midi", "RIGHT" if got == want and notes[1]["loud"] < notes[0]["loud"] < notes[2]["loud"] else f"WRONG {got}")
    # the bass: a deep key sounds as deep as on a piano, and no deeper
    open_it("--bpm", "120", "--bars", "1", "--name", "deep", "--sound", "bass")
    bot.until("MIDI    Midi Through")
    bot.press(b"\x1b[32u\x1b[32;1:3u", r"RECORDING take 1 ")
    zero = time.monotonic()
    for row, data in ((4, "90 1F 60"), (8, "80 1F 00")):
        while time.monotonic() < zero + row * ROW - 0.055:  # aseqsend takes that long to start
            bot.read(0.002)
        subprocess.Popen(["aseqsend", "-p", "14:0", data])
    time.sleep(0.2)
    bot.press(b"\x1b[32u\x1b[32;1:3u", r"TAKES")
    os.write(bot.fd, b"\x1b[13u\x1b[13;1:3u")
    bot.rest()
    r = json.loads(next((work / "takes").glob("*deep/outcome.json")).read_text())["result"]
    got = [(n["row"], n["end_row"], n["note"], r["sounds"][n["sound"]]["name"]) for n in r["keys"][0]["layers"][0]["notes"]]
    print("deep bass", "RIGHT" if got == [(4, 8, "G-1", "bass")] else f"WRONG {got}")
finally:
    bot.close()
