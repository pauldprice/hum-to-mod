"""Plays notes the moment they are asked for, together with a song or a click that goes round. A keyboard screen (typing or MIDI) sits on top.
Notes are tracker notes: 48 is C-1, 72 is C-3, 83 is B-3."""
import collections
import fcntl
import json
import os
import subprocess
import threading
import time
from pathlib import Path

import numpy as np

from . import audio

RATE = audio.RATE
C3 = 3546895 / 214  # samples per second when a sample is played at C-3
LOW, HIGH = 48, 83
LOWEST, HIGHEST = LOW - 24, HIGH + 24  # with a second sample, two octaves lower or higher
BLOCK, PIPE = 256, 4096  # frames mixed at a time; bytes waiting in the pipe (8 to a frame)


class Instrument:
    """A tracker sample. `loop`: (start, end) of the part that repeats while a key is held."""

    def __init__(self, name, x, loop=None, volume=64, tune=1.0, number=None, source="", make=None):
        self.lift = 0  # semitones to add on a MIDI keyboard, for a sound that is written higher than it sounds
        self.make, self.zones = make, {0: self}  # make(shift): the sound for notes beyond the tracker's three octaves
        self.name, self.x, self.loop, self.volume, self.tune = name, np.append(np.asarray(x, dtype=np.float32), 0.0).astype(np.float32), loop, volume, tune
        self.number, self.source = number, source

    def zone(self, shift):
        """This sound, made to be played `shift` (-24 or 24) semitones away from its notes. None if it can't be."""
        if shift not in self.zones:
            made = self.make(shift) if self.make else stretched(self.x[:-1], self.loop, shift)
            self.zones[shift] = made and Instrument(f"{self.name[:17]} {'low' if shift < 0 else 'high'}", *made, self.volume, self.tune, source="made")
        return self.zones[shift]

    def place(self, note):
        """(the sample that plays this note, how many semitones its written note is away)"""
        shift = -24 if note < LOW else 24 if note > HIGH else 0
        found = self.zone(shift)
        return (found, shift) if found else (self, 0)

    def render(self, at, step, frames):
        """The sound from sample position `at`; None at its end."""
        p = at + step * np.arange(frames)
        if self.loop:
            a, b = self.loop
            p = np.where(p >= b, a + (p - a) % (b - a), p)
        elif at >= len(self.x) - 1:
            return None
        p = np.minimum(p, len(self.x) - 1.001)
        i = p.astype(np.int64)
        f = (p - i).astype(np.float32)
        after = i + 1
        if self.loop:
            after = np.where(after >= self.loop[1], self.loop[0], after)
        return self.x[i] * (1 - f) + self.x[after] * f


def stretched(x, loop, shift, most=131000):
    """A sample two octaves lower or higher at the same speed of playing. None if it would be too long."""
    import soxr

    x = np.asarray(x, dtype=np.float64)
    if loop:
        a, b = loop
        first = -(-a // 8) * 8  # whole samples must stay whole
        around = x[a + np.arange(first - a, first - a + 10 * (b - a) + 4096) % (b - a)]
        x, loop = np.concatenate([x[:a], x[a + np.arange(first - a) % (b - a)], around]), (first, first + (b - a) * 8)
        if shift < 0:
            loop = (first, first + (b - a))
    if shift < 0:
        end = loop[1] if loop else len(x)
        if loop and end * 4 > most:
            return None
        y = soxr.resample(x, 1, 4)[:min(end * 4, most)]
        if end * 4 > most:
            y[-8000:] *= np.linspace(1, 0, 8000)
        return y, loop and (loop[0] * 4, loop[1] * 4)
    y = soxr.resample(x, 4, 1)
    return y[:loop[1] // 4] if loop else y, loop and (loop[0] // 4, loop[1] // 4)


class Voice:
    def __init__(self, instrument, note, loud):
        self.note, self.at, self.gain, self.going = note, 0.0, loud * instrument.volume / 64, False
        self.instrument, shift = instrument.place(note)
        self.step = C3 * instrument.tune * 2 ** ((note - shift - 72) / 12) / RATE

    def render(self, frames, fade):
        y = self.instrument.render(self.at, self.step, frames)
        if y is None:
            return None
        self.at += self.step * frames
        loop = self.instrument.loop
        if loop and self.at >= loop[1]:
            self.at = loop[0] + (self.at - loop[0]) % (loop[1] - loop[0])
        if self.going:
            y = y * (self.gain * fade)
            self.gain *= float(fade[-1])
            return y if self.gain > 0.001 else None
        return y * self.gain


class Engine:
    """Mixes in small blocks into the sound system. All methods may be called while it plays."""

    def __init__(self):
        r, w = os.pipe()
        fcntl.fcntl(w, fcntl.F_SETPIPE_SZ, PIPE)
        self.node = f"hum-keys-{os.getpid()}-{time.monotonic_ns()}"
        self.player = subprocess.Popen(["pw-cat", "-p", "-P", json.dumps({"node.name": self.node}), "--raw", "--format", "f32", "--rate", str(RATE), "--channels", "2",
                                        "--latency", str(BLOCK), "--target", audio.sink_name(), "-"], stdin=r, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        os.close(r)
        self.out, self.lock = w, threading.Lock()
        self.voices, self.frames, self.clock = [], 0, collections.deque(maxlen=64)
        self.track, self.lead, self.origin, self.score = None, 0, None, []
        self.fade = np.exp(-np.arange(1, BLOCK + 1) / (0.03 * RATE)).astype(np.float32)
        self.open = True
        self.thread = threading.Thread(target=self._run, daemon=True)
        self.thread.start()

    # notes

    def on(self, instrument, note, loud=0.6):
        with self.lock:
            self._on(instrument, note, loud, "live")

    def off(self, note):
        with self.lock:
            self._off(note, "live")

    def hush(self):
        """Lets go of every note."""
        with self.lock:
            for v in self.voices:
                v.going = True

    def _on(self, instrument, note, loud, who):
        self._off(note, who)
        v = Voice(instrument, note, loud)
        v.who = who
        self.voices.append(v)
        if len(self.voices) > 24:
            del self.voices[0]

    def _off(self, note, who):
        for v in self.voices:
            if v.note == note and v.who == who:
                v.going = True

    # what goes round

    def start(self, lead, track, score=()):
        """`lead` once, then `track` round and round. score: [(seconds into the track, instrument, note, loudness or None to let go)]."""
        with self.lock:
            self._stop()
            self.lead, self.track = np.asarray(lead, dtype=np.float32), np.asarray(track, dtype=np.float32)
            self.score = sorted(((int(at * RATE) % len(track), i, n, loud) for at, i, n, loud in score), key=lambda e: (e[0], e[3] is not None))
            self.origin = self.frames

    def stop(self):
        with self.lock:
            self._stop()

    def _stop(self):
        self.track = self.origin = None
        for v in self.voices:
            if v.who == "score":
                v.going = True

    @property
    def running(self):
        return self.origin is not None

    def heard(self, when=None):
        """Seconds since the track began (negative in the lead) for what is heard at this moment."""
        origin, marks = self.origin, list(self.clock)
        if origin is None or not marks:
            return None
        ahead = sorted(f - t * RATE for f, t in marks)[len(marks) * 9 // 10]  # blocks go out in pairs: the later one, whatever hiccups there were
        return ((time.monotonic() if when is None else when) * RATE + ahead - origin - len(self.lead)) / RATE - DELAY

    # the sound itself

    def _backing(self, frames):
        y, at, done = np.zeros(frames, dtype=np.float32), self.frames - self.origin, 0
        while done < frames:
            if at + done < len(self.lead):
                part = self.lead[at + done:][:frames - done]
            else:
                p = (at + done - len(self.lead)) % len(self.track)
                part = self.track[p:p + frames - done]
                for when, i, n, loud in self.score:
                    if p <= when < p + len(part):
                        if loud is None:
                            self._off(n, "score")
                        else:
                            self._on(i, n, loud, "score")
            y[done:done + len(part)] = part
            done += len(part)
        return y

    def _run(self):
        try:
            while self.open:
                with self.lock:
                    y = self._backing(BLOCK) if self.origin is not None else np.zeros(BLOCK, dtype=np.float32)
                    kept = []
                    for v in self.voices:
                        part = v.render(BLOCK, self.fade)
                        if part is not None:
                            y += part
                            kept.append(v)
                    self.voices = kept
                    self.frames += BLOCK
                loud = np.abs(y)
                y = np.where(loud > 0.7, np.sign(y) * (0.7 + 0.3 * np.tanh((loud - 0.7) / 0.3)), y)  # chords never crackle
                data = memoryview(np.repeat(y.astype("<f4"), 2).tobytes())
                while data:
                    data = data[os.write(self.out, data):]
                self.clock.append((self.frames, time.monotonic()))
        except OSError:
            self.open = False  # the sound system went away

    def close(self):
        self.open = False
        if self.player.poll() is None:
            self.player.terminate()
        self.player.wait(2)
        self.thread.join(1)
        os.close(self.out)


DELAY = 0.024  # seconds from writing a sound to hearing it; measured by tests/keys_end_to_end.py
