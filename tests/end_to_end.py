"""Whole flow with pretend sound devices and a robot at the keys. No real mic, no sound.
Usage: python -m tests.end_to_end SCRATCH_FOLDER"""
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
from tests.test_listen import TUNE, hum

OUT, MIC = "humtestout", "humtestmic"
os.environ.pop("HERDR_ENV", None)  # never open a pane in the user's session
work = Path(tempfile.mkdtemp(dir=sys.argv[1]))
mods = [subprocess.run(["pactl", "load-module", "module-null-sink", f"sink_name={n}"], capture_output=True, text=True, check=True).stdout.strip()
        for n in (OUT, MIC)]
try:
    time.sleep(0.4)
    os.environ.update(HUM_SINK=OUT, HUM_MIC=OUT, HUM_TAKES=str(work / "takes"))
    # 1. The mic hears the click itself: both must agree on where the beat is
    clicks = audio.click_track(6, 0.48)
    audio.save(work / "c.wav", clicks)
    rec = audio.Recorder(work / "c.wav")
    time.sleep(3.5)
    x = rec.stop()
    a, b = audio.first_click(x[:, 0], clicks, 0.5), audio.first_click(audio.best_mic(x), clicks, 0.5)
    print(f"beat found at {a:.4f} s, heard by the mic {1000 * (b - a):+.1f} ms later")
    # 2. Robot take
    os.environ["HUM_MIC"] = MIC
    sound, zero = hum(TUNE, bpm=100, count_in=0, jitter=0.02, detune=0.15, late=0.0, tune=-0.2)
    audio.save(work / "hum.wav", sound)
    pid, fd = pty.fork()
    if pid == 0:
        os.execvp(sys.executable, [sys.executable, "-m", "humtool", "take", "--key", "Am", "--name", "robot test"])
    text = ""

    def until(pattern, limit=15):
        global text
        end = time.monotonic() + limit
        while time.monotonic() < end:
            if select.select([fd], [], [], 0.02)[0]:
                try:
                    text += os.read(fd, 65536).decode(errors="ignore")
                except OSError:
                    break
            m = re.search(pattern, text)
            if m:
                text = text[m.end():]
                return
        raise SystemExit(f"never saw {pattern!r}; last screen:\n{text[-1500:]}")

    until("SPACE  start")
    for _ in range(5):  # tap 100 BPM
        os.write(fd, b"t")
        time.sleep(0.6)
    until("metronome ON")
    ear = subprocess.run(["timeout", "-s", "INT", "3.2", "pw-record", "-P", "{ stream.capture.sink=true }", "--target", OUT,
                          "--rate", "48000", "--channels", "1", "--format", "s16", str(work / "ear.wav")])
    heard, _ = audio.load(work / "ear.wav")
    loud = np.flatnonzero(np.abs(heard[:, 0]) > 0.08) / 48000
    beats = loud[np.r_[True, np.diff(loud) > 0.2]] if len(loud) else loud
    print("loudest while previewing:", round(float(np.abs(heard).max()), 2))
    print("metronome beats per minute, as heard:", np.round(60 / np.diff(beats), 1))
    os.write(fd, b"+")
    until("101 BPM")
    os.write(fd, b"-")
    until("100 BPM")
    os.write(fd, b" ")
    until("count-in  4")
    time.sleep(max(0, 0.6 - zero))
    p = subprocess.Popen(["pw-cat", "-p", "--target", MIC, str(work / "hum.wav")])
    p.wait()
    os.write(fd, b" ")
    until("I heard ")
    print("screen: I heard " + text[:200])
    until(r"now 10\)")
    os.write(fd, b"\x1b[D")
    until(r"now 9\)")
    os.write(fd, b"\x1b[C")
    until(r"now 10\)")
    os.write(fd, b"r")
    until("KEPT")
    os.write(fd, b"r")
    until("snapped away")
    print("dial and slide keys work")
    os.write(fd, b"\r")
    end = time.monotonic() + 10
    text = ""
    while time.monotonic() < end:
        try:
            text += os.read(fd, 65536).decode(errors="ignore")
        except OSError:
            break
    os.waitpid(pid, 0)
    print(text)
    (work / "sheet.txt").write_text(text.replace("\r", ""))
    r = subprocess.run([sys.executable, "-m", "humtool", "read", "--fix", "9", "--part", "bass"], capture_output=True, text=True)
    print("--- read again as strict bass\n" + (r.stdout or r.stderr)[:900])
    print("FOLDER", work)
finally:
    for m in mods:
        subprocess.run(["pactl", "unload-module", m])
