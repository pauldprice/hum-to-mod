"""A private, headless smpltrckr for building songs. It never joins the open editor."""
import json
import os
import subprocess
import tempfile
import wave
from pathlib import Path

RATE = 3546895 / 214  # samples per second of a sample played at C-3
NAMES = ["C-", "C#", "D-", "D#", "E-", "F-", "F#", "G-", "G#", "A-", "A#", "B-"]


def name(tracker_midi):
    return f"{NAMES[tracker_midi % 12]}{tracker_midi // 12 - 3}"


class Tracker:
    def __init__(self):
        self.folder = tempfile.TemporaryDirectory()
        env = dict(os.environ, SMPLTRCKR_SOCKET=self.folder.name + "/private.sock")
        self.p = subprocess.Popen(["smpltrckr", "mcp"], stdin=-1, stdout=-1, stderr=subprocess.DEVNULL, text=True, env=env)
        self.count = 0
        self._send("initialize", {"protocolVersion": "2024-11-05", "capabilities": {}, "clientInfo": {"name": "hum", "version": "0"}})
        self._send("notifications/initialized", {}, False)
        if "headless" not in self("ping"):
            raise SystemExit("not a private session: stopping")

    def _send(self, method, params, answer=True):
        self.count += 1
        self.p.stdin.write(json.dumps({"jsonrpc": "2.0", "method": method, "params": params} | ({"id": self.count} if answer else {})) + "\n")
        self.p.stdin.flush()
        return json.loads(self.p.stdout.readline())["result"] if answer else None

    def __call__(self, tool, /, **args):
        r = self._send("tools/call", {"name": tool, "arguments": args})
        text = r["content"][0]["text"]
        if r.get("isError"):
            raise SystemExit(f"{tool}: {text}")
        return text

    def sample(self, number, label, x, volume=64):
        path = Path(self.folder.name) / "s.wav"
        with wave.open(str(path), "wb") as w:
            w.setnchannels(1)
            w.setsampwidth(2)
            w.setframerate(round(RATE))
            w.writeframes((x / abs(x).max() * 32000).astype("<i2").tobytes())
        self("sample_load", sample=number, path=str(path))
        self("sample_set", sample=number, name=label, volume=volume)

    def close(self):
        self.p.stdin.close()
        self.p.wait(5)
        self.folder.cleanup()
