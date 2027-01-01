"""A robot at a hum screen: a terminal of its own and pretend sound devices. No real mic, no sound."""
import os
import pty
import re
import select
import subprocess
import sys
import time


class Robot:
    def __init__(self, name):
        os.environ.setdefault("HUM_MIDI", "nothing")  # the real keyboard is not part of the test
        os.environ.pop("HERDR_ENV", None)  # never open a pane in the user's session
        self.out, self.mic, self.text = f"humtestout-{name}", f"humtestmic-{name}", ""
        self.mods = [subprocess.run(["pactl", "load-module", "module-null-sink", f"sink_name={n}"], capture_output=True, text=True, check=True).stdout.strip() for n in (self.out, self.mic)]
        os.environ.update(HUM_SINK=self.out, HUM_MIC=self.mic)
        time.sleep(0.4)

    def start(self, *args):
        self.pid, self.fd = pty.fork()
        if self.pid == 0:
            os.environ["LINES"] = "60"
            os.execvp(sys.executable, [sys.executable, "-m", "humtool", *args])

    def read(self, wait=0.01):
        if select.select([self.fd], [], [], wait)[0]:
            try:
                self.text += os.read(self.fd, 65536).decode(errors="ignore")
            except OSError:
                pass

    def until(self, pattern, limit=30):
        end = time.monotonic() + limit
        while time.monotonic() < end:
            self.read()
            if m := re.search(pattern, re.sub(r"\x1b\[[0-9;?>]*[A-Za-z]", "", self.text)):
                self.text = ""
                return m
        raise SystemExit(f"never saw {pattern!r}; last screen:\n{self.text[-2500:]}")

    def press(self, key, pattern=None):
        time.sleep(0.1)  # as quick as a person
        self.read()
        self.text = ""
        os.write(self.fd, key)
        return self.until(pattern) if pattern else None

    def rest(self):
        out, end = "", time.monotonic() + 25
        while time.monotonic() < end:
            try:
                out += os.read(self.fd, 65536).decode(errors="ignore")
            except OSError:
                break
        os.waitpid(self.pid, 0)
        return out

    def close(self):
        for m in self.mods:
            subprocess.run(["pactl", "unload-module", m])
