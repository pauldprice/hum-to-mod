"""Records the microphone and the click into one file, sample by sample in step.

pw-record gets three channels: the click straight from its player, then the mic's left and
right. Finding the click in channel 1 tells exactly where the beat falls in the recording.
HUM_SINK and HUM_MIC name another output or microphone (the tests use them).
"""
import json
import os
import subprocess
import threading
import time
import wave

import numpy as np

from .sheet import rolls

RATE = 48000


def run(*args):
    return subprocess.run(args, capture_output=True, text=True, check=False).stdout


def mic_name():
    return os.environ.get("HUM_MIC") or run("pactl", "get-default-source").strip()


def sink_name():
    return os.environ.get("HUM_SINK") or run("pactl", "get-default-sink").strip()


def mic_ports():
    name = mic_name()
    ports = [p for p in run("pw-link", "-o").splitlines() if p.startswith(name + ":")]
    return ports[:2]


def tone(hz, seconds, level):
    t = np.arange(int(seconds * RATE)) / RATE
    return np.sin(2 * np.pi * hz * t) * np.exp(-t * 60) * np.minimum(1, t / 0.001) * level


def voice(midi, seconds, level=0.16, start=None, glide=0.1):
    """A soft, plain tone for playback, reached from the pitch `start` if given."""
    t = np.arange(max(1, int(seconds * RATE))) / RATE
    f = 440 * 2 ** ((midi - 69) / 12)
    bend = 0 if start is None else (start - midi) * np.maximum(0, 1 - t / glide)
    phase = 2 * np.pi * np.cumsum(f * 2 ** (bend / 12) * np.ones(len(t))) / RATE
    y = sum(np.sin(k * phase) / k**2 for k in range(1, 7) if f * k < 8000)
    return y * np.minimum(1, np.minimum(t / 0.01, (t[-1] - t) / 0.03 + 1e-6)) * level


def add(x, at, y):
    a = int(at * RATE)
    if a < len(x):
        x[a:a + len(y)] += y[: len(x) - a]


def click_track(seconds, beat, first=0.5, root=None, count=4, bar=4):
    """Beats from `first` on, higher on each bar. `root`: a note to hum from, in the count-in."""
    x = np.zeros(int(seconds * RATE))
    for i in range(int((seconds - first) / beat)):
        add(x, first + i * beat, tone(2400 if i % bar == 0 else 1800, 0.05, 0.3 if i % bar == 0 else 0.2))
    if root is not None:
        add(x, first, voice(root, count * beat * 0.7, 0.12))
    return x


def tune(result, music=None):
    """What was understood, as sound, over the click or the song it was sung to."""
    row = result["speed"] * 2.5 / result["bpm"]
    beat = row * result["rows_per_beat"]
    x = np.zeros(int((0.9 + result["rows"] * row) * RATE))
    if music is not None:
        add(x, 0.3, music)
    else:
        x = click_track(len(x) / RATE, beat, 0.3, bar=result.get("bar_rows", 16) // result["rows_per_beat"]) * 0.5
    before = None
    for n, way in zip(result["notes"], rolls(result)):
        start = before["midi"] if way == "from last" else way
        add(x, 0.3 + n["row"] * row, voice(n["midi"], (n["end_row"] - n["row"]) * row * 0.96, 0.1 + 0.1 * n["accent"] / 64, start, row))
        before = n
    return x


def save(path, x, channels=1):
    with wave.open(str(path), "wb") as w:
        w.setnchannels(channels)
        w.setsampwidth(2)
        w.setframerate(RATE)
        w.writeframes((np.clip(x, -1, 1) * 32767).astype("<i2").tobytes())


def load(path):
    with wave.open(str(path)) as w:
        x = np.frombuffer(w.readframes(w.getnframes()), dtype="<i2").astype(np.float32) / 32768
        return x.reshape(-1, w.getnchannels()), w.getframerate()


def play(path):
    return subprocess.Popen(["pw-cat", "-p", "--target", sink_name(), str(path)],
                            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


class Recorder:
    """Plays a click file while recording. `level` is the latest mic peak."""

    def __init__(self, click_file):
        ports = mic_ports()
        if not ports:
            raise RuntimeError("No microphone was found. Plug one in, or pick it in the sound settings.")
        tag = f"{os.getpid()}-{time.monotonic_ns()}"
        self.node, self.player_node = f"hum-rec-{tag}", f"hum-click-{tag}"
        self.chunks, self.level, self.started, self.clipped = [], 0.0, None, 0
        self.player = None
        self.rec = subprocess.Popen(
            ["pw-record", "-P", json.dumps({"node.name": self.node, "node.autoconnect": False}),
             "--target", "0", "--rate", str(RATE), "--channels", "3", "--channel-map", "FL,FR,FC",
             "--format", "s16", "--latency", "20ms", "--raw", "-"],
            stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
        self.reader = threading.Thread(target=self._read, daemon=True)
        self.reader.start()
        try:
            ins = self._wait_ports("-i", self.node, 3)
            for i, p in enumerate((ports * 2)[:2]):
                self._link(p, ins[i + 1])
            self.player = subprocess.Popen(
                ["pw-cat", "-p", "-P", json.dumps({"node.name": self.player_node}), "--target", sink_name(), str(click_file)],
                stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            self._link(self._wait_ports("-o", self.player_node, 1)[0], ins[0])
        except BaseException:
            self.stop()
            raise

    def _wait_ports(self, side, node, count):
        end = time.monotonic() + 3
        while time.monotonic() < end:
            ports = [p for p in run("pw-link", side).splitlines() if p.startswith(node + ":")]
            if len(ports) >= count:
                order = {"FL": 0, "FR": 1, "FC": 2, "MONO": 0}
                return sorted(ports, key=lambda p: order.get(p.rsplit("_", 1)[-1], 9))
            time.sleep(0.01)
        raise RuntimeError("The sound system did not open the recording.")

    def _link(self, a, b):
        r = subprocess.run(["pw-link", a, b], capture_output=True, text=True)
        if r.returncode:
            raise RuntimeError(f"Could not connect {a}: {r.stderr.strip()}")

    def _read(self):
        left = b""
        while data := self.rec.stdout.read1(65536):
            data = left + data
            whole = len(data) // 6 * 6
            left = data[whole:]
            x = np.frombuffer(data[:whole], dtype="<i2").reshape(-1, 3)
            self.chunks.append(x)
            if len(x):
                mic = np.abs(x[:, 1:].astype(np.int32))
                self.level = float(mic.max()) / 32768
                self.clipped += int((mic > 32600).sum())
                if self.started is None and np.abs(x[:, 0].astype(np.int32)).max() > 300:
                    self.started = time.monotonic()  # first click: drives the beat display

    def stop(self):
        for p in (self.player, self.rec):
            if p and p.poll() is None:
                p.terminate()
        for p in (self.player, self.rec):
            if p:
                try:
                    p.wait(2)
                except subprocess.TimeoutExpired:
                    p.kill()
        self.reader.join(2)
        x = np.concatenate(self.chunks) if self.chunks else np.zeros((0, 3), dtype="<i2")
        return x.astype(np.float32) / 32768


def first_click(reference, clicks, first):
    """Where the click track's own time zero falls in the recording, in seconds."""
    piece = clicks[int(first * RATE):int(first * RATE) + int(2.5 * RATE)]
    head = reference[: int(8 * RATE)]
    n = 1 << int(np.ceil(np.log2(len(head) + len(piece))))
    match = np.fft.irfft(np.fft.rfft(head, n) * np.conj(np.fft.rfft(piece, n)), n)[: len(head)]
    # how alike, not how loud: otherwise a louder drum later in the music would win
    total = np.concatenate([[0.0], np.cumsum(np.concatenate([head, np.zeros(len(piece))]).astype(np.float64) ** 2)])
    there, own = total[len(piece):len(piece) + len(head)] - total[: len(head)], float(np.sum(piece**2))
    match = match / np.sqrt(own * np.maximum(there, 0.05 * own))
    if match.max() < 0.3:
        raise RuntimeError("The click was not found in the recording, so the beat is unknown. Please try again.")
    return int(match.argmax()) / RATE - first


def nudge(reference, clicks, at, at_click, within=0.1):
    """How far (seconds) a later part of the click track has slipped in the recording, if the sound system dropped a moment. 0 if that can't be told."""
    piece = clicks[int(at_click * RATE):int((at_click + 2.5) * RATE)]
    span, a = int(within * RATE), int(at * RATE)
    there = reference[max(0, a - span):a + len(piece) + span]
    if np.sum(piece**2) < 1e-3 or len(there) < len(piece) + 2 * span:
        return 0.0
    n = 1 << int(np.ceil(np.log2(len(there) + len(piece))))
    match = np.fft.irfft(np.fft.rfft(there, n) * np.conj(np.fft.rfft(piece, n)), n)[:2 * span]
    best = int(match.argmax())
    by = (best - (a - max(0, a - span))) / RATE
    return by if abs(by) > 0.002 and match[best] > 1.02 * match[min(len(match) - 1, a - max(0, a - span))] else 0.0


def best_mic(x):
    """The louder of the two mic channels: a mono mic often fills only one side."""
    power = np.sum(x[:, 1:] ** 2, axis=0)
    return x[:, 1 + int(power.argmax())]
