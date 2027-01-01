"""The player's keyboard screen: plays a MIDI keyboard or the computer's keys over a loop. Each time round is a take;
a take can be layered on another. What is played is put on the rows; the notes themselves are never changed."""
import collections
import json
import os
import re
import threading
import time
from pathlib import Path

import numpy as np

from . import audio, instruments
from .listen import note_name
from .screen import drawing, show, write
from .midi import Keyboard
from .synth import HIGH, HIGHEST, LOW, LOWEST, Engine
from .typing_keys import LAYOUTS, Held, PianoKeys, picture

PITCHES = "C C# D D# E F F# G G# A A# B".split()
NORMAL, LOUD = 0.7, 1.0
ALONE = 0.4  # how loud a voice at full volume is when there is no song to match
GRIDS = {0: "by itself", 1: "sixteenths", 2: "eighths", 4: "beats"}


# from key presses to rows


def tidy(played, rows, grid=0):
    """Puts notes on rows. played: [{"on", "off", "midi", "loud"}] in rows from the start of the loop.
    grid 0 finds the rhythm: notes lean to eighths or beats if nearly all are close to them."""
    if not played:
        return []
    played = sorted(played, key=lambda n: (n["on"], n["midi"]))
    chords = [[played[0]]]
    for n in played[1:]:  # fingers never land together
        if n["on"] - chords[-1][0]["on"] < 0.4 and n["midi"] not in [q["midi"] for q in chords[-1]]:
            chords[-1].append(n)
        else:
            chords.append([n])
    at = np.array([np.mean([n["on"] for n in c]) for c in chords])
    if len(at) >= 4:  # always a little late, or early, is not a rhythm
        off = at * 2 * np.pi
        lag = float(np.angle(np.mean(np.exp(1j * off)))) / (2 * np.pi)
        if abs(np.mean(np.exp(1j * off))) > 0.5:
            late = at - np.floor(at / 4 + 0.25) * 4  # from -1 to 3 rows after a beat
            if lag < 0 and np.mean(np.abs(late - 1 - lag) < 0.3) >= 0.9 and 1 + lag < 0.85:
                lag += 1  # all of it more than half a row behind the beat: late, and not a row further on
            at = at - lag
    pulse, near = grid, 0.75
    if not grid:
        slow = len(at) >= 4 and np.diff(at).min() > 5.5  # long notes are placed more loosely, and there is room to see what was meant
        near = 1.2 if slow else 0.75
        fits = lambda p, close: len(at) >= 4 and np.mean(np.abs(at - np.round(at / p) * p) < close) >= 0.9
        pulse = next((p for p in ((8, 4) if slow else (4,)) if fits(p, near)), None)
        if pulse is None:
            near, pulse = 0.75, 2 if fits(2, 0.75) else 1
    out = []
    for c, when in zip(chords, at):
        row = round(when / pulse) * pulse
        if not grid and abs(when - row) >= near:
            row = round(when)
        row = min(max(0, int(row)), rows - 1)
        for n in c:
            long = max(1, round(n["off"] - n["on"]))
            out.append({"row": row, "end_row": min(rows, row + long), "midi": n["midi"], "note": note_name(n["midi"]), "loud": n["loud"], "sure": 1.0})
    starts = sorted({n["row"] for n in out})
    for n, long in zip(out, [q["off"] - q["on"] for c in chords for q in c]):  # fingers overlap a little in a smooth line: that is not a chord
        after = next((q for q in starts if q > n["row"]), None)
        if after is not None and after < n["end_row"] and long < after - n["row"] + 0.8:
            n["end_row"] = after
    best = {}
    for n in out:  # one note cannot start twice on a row
        k = n["row"], n["midi"]
        if k not in best or n["end_row"] > best[k]["end_row"]:
            best[k] = n
    out = sorted(best.values(), key=lambda n: (n["row"], n["midi"]))
    for i, n in enumerate(out):
        again = next((q for q in out[i + 1:] if q["midi"] == n["midi"]), None)
        if again:
            n["end_row"] = min(n["end_row"], again["row"])
    return out


def rounds(played, rows, stopped=None):
    """Divides what was played into times round the loop: [(number, notes)]. A note just before the loop starts over belongs to its beginning.
    stopped: where it was stopped, in rows. An unfinished last round counts only if it got past the middle, or is all there is."""
    out = {}
    for n in played:
        k = max(0, int((n["on"] + 0.5) // rows))
        out.setdefault(k, []).append(n | {"on": n["on"] - k * rows, "off": n["off"] - k * rows})
    last = max(out, default=0)
    if stopped is not None and len(out) > 1 and stopped - last * rows < 0.55 * rows:
        del out[last]
    return sorted(out.items())


def spread(notes, most=8):
    """A voice for each note, from 0; a note stays near the voice that played last. Too many at once: the oldest stops ringing, but the lowest one last of all, since it carries the harmony.
    Returns (notes with "voice", how many were left out altogether); a note that had to stop early is marked "short"."""
    ends, out, lost = [], [], 0
    for n in sorted((dict(n) for n in notes), key=lambda n: (n["row"], n["midi"])):
        free = [v for v, q in enumerate(ends) if q["end_row"] <= n["row"]]
        if free:
            v = min(free, key=lambda v: (abs(ends[v]["midi"] - n["midi"]), v))
        elif len(ends) < most:
            v = len(ends)
            ends.append(None)
        else:
            old = [v for v, q in enumerate(ends) if q["row"] < n["row"]]
            if not old:
                lost += 1
                continue
            low = min(old, key=lambda v: ends[v]["midi"])
            v = min([v for v in old if v != low] or old, key=lambda v: ends[v]["row"])
            ends[v] |= {"end_row": n["row"], "short": True}
        n["voice"] = v
        ends[v] = n
        out.append(n)
    return out, lost


def cells(notes, numbers, volumes, rows):
    """numbers, volumes: of each sound; a note's "sound" says which. Tracker cells by voice and row, with a cut where a key was let go. A cut at `rows` belongs to whatever follows the loop."""
    out = {}
    for n in notes:
        there = out.setdefault(n["voice"], {})
        there[n["row"]] = f"{n['note']} {numbers[n['sound']]:02d} C{max(1, min(64, round(volumes[n['sound']] * n['loud']))):02X}"
    for n in notes:
        out[n["voice"]].setdefault(n["end_row"], "... .. EC0")
    return out


# the takes


def layers(section, take):
    """The take and those beneath it, lowest first."""
    out, by = [], {t["id"]: t for t in section["takes"]}
    while take:
        out.insert(0, take)
        take = by.get(take.get("under"))
    return out


def touch(velocity):
    """How loud a key struck this hard is, 0 to 1. A middling touch is as loud as a typed note."""
    return round(max(0.12, (velocity / 127) ** 0.8), 3)


class Board:
    def __init__(self, folder):
        from .sections import pieces

        self.folder, self.ask = folder, json.loads((folder / "request.json").read_text())
        self.over = self.ask.get("over")
        self.sounds = instruments.choices(self.over)
        self.usual = [s.volume for s in self.sounds]
        self.bpm, self.bars, self.at = self.ask["bpm"], self.ask.get("bars", 4), 0
        self.sections = pieces(self.ask) if self.over else [{"start": 0, "end": 16 * self.bars, "name": "Loop", "takes": [], "pick": None}]
        self.sound = self.named(self.ask.get("sound") or "piano")
        self.layout, self.octave, self.click, self.grid = "tracker", 2, not self.over, 0
        self.prefs = folder.parent / "keyboard.json"  # the layout is remembered
        if self.prefs.exists():
            self.layout = json.loads(self.prefs.read_text()).get("layout", "tracker")
        if (folder / "keys.json").exists():
            saved = json.loads((folder / "keys.json").read_text())
            self.sections = saved["sections"]
            self.bpm, self.bars, self.at, self.octave, self.click, self.grid = (saved[k] for k in ("bpm", "bars", "at", "octave", "click", "grid"))
            self.sound = self.find(saved["sound"])
            for who, volume in saved.get("volumes", []):
                self.sounds[self.find(who)].volume = volume
        self.level = self.ask.get("voice_level", ALONE)  # what is heard here is what the song will sound like
        self.song = audio.load(folder / "song.wav")[0][:, 0] if self.over else None
        self.mode, self.layer, self.message, self.leaving, self.deleting = "idle", False, "", False, False
        self.lifted = {}
        self.down, self.ringing, self.pedal, self.heard, self.bell, self.keyboard = set(), set(), False, collections.deque(), os.pipe(), None
        self.held, self.playing, self.played, self.engine, self.repeats = {}, {}, [], None, Held()

    # what is what

    @property
    def here(self):
        return self.sections[self.at]

    @property
    def rows(self):
        return self.here["end"] - self.here["start"]

    @property
    def row(self):
        return self.ask["speed"] * 2.5 / self.bpm

    @property
    def take(self):
        return None if self.here["pick"] is None else self.here["takes"][self.here["pick"]]

    @property
    def instrument(self):
        return self.sounds[self.sound]

    def named(self, name):
        """The sound called that, or else one whose name has it in it."""
        names, want = [s.name.lower() for s in self.sounds], name.lower()
        found = [i for i, n in enumerate(names) if n == want] or [i for i, n in enumerate(names) if want in n] or [names.index("piano")]
        return found[0]

    def prepare(self):
        """Makes the low and high samples of this sound ahead of time, so the first deep note is not late."""
        sound = self.instrument
        threading.Thread(target=lambda: (sound.zone(-24), sound.zone(24)), daemon=True).start()

    def identity(self, i=None):
        s = self.sounds[self.sound if i is None else i]
        return [s.source, s.name, s.number]

    def find(self, identity):
        return next((i for i in range(len(self.sounds)) if self.identity(i) == list(identity)), self.named("piano"))

    def notes(self, take):
        return tidy(take["played"], self.rows, take["grid"])

    def save(self):
        write(self.folder, "keys.json", {k: getattr(self, k) for k in ("sections", "bpm", "bars", "at", "octave", "click", "grid")} 
              | {"sound": self.identity(), "repeats": self.repeats.seen, "volumes": [[self.identity(i), s.volume] for i, s in enumerate(self.sounds) if s.volume != self.usual[i]]})

    # sound

    def ticks(self, rows, loud):
        x = np.zeros(round(rows * self.row * audio.RATE), dtype=np.float32)
        for i in range(0, rows, 4):
            audio.add(x, i * self.row, audio.tone(2400 if i % 16 == 0 else 1800, 0.05, loud * (1 if i % 16 == 0 else 0.65)))
        return x

    def start(self, mode, score=()):
        """Goes round: after a bar to get ready when recording, at once when only listening."""
        a, b = self.here["start"], self.here["end"]
        cut = lambda p, q: self.song[round(p * self.row * audio.RATE):round(q * self.row * audio.RATE)]
        track = np.zeros(round(self.rows * self.row * audio.RATE), dtype=np.float32)
        lead = self.ticks(16, 0.3) if mode == "recording" else np.zeros(1, dtype=np.float32)
        if self.over:
            song = cut(a, b)
            track[:len(song)] += song[:len(track)]
            if mode == "recording" and a >= 16:
                before = cut(a - 16, a)[:len(lead)]
                lead[:len(before)] += before
        if self.click and mode == "recording" or not self.over and not score:
            track += self.ticks(self.rows, 0.2)
        self.engine.start(lead, track, score)
        self.mode, self.played, self.playing = mode, [], {}

    def score(self, take):
        out = []
        for t in layers(self.here, take) if take else []:
            sound = self.sounds[self.find(t["sound"])]
            for n in self.notes(t):
                out.append((n["row"] * self.row, sound, n["midi"], n["loud"] * self.level))
                if n["end_row"] < self.rows:
                    out.append((n["end_row"] * self.row, sound, n["midi"], None))
                else:
                    out.append((self.rows * self.row - 0.01, sound, n["midi"], None))
        return out

    def hear(self):
        self.stop()
        if self.take:
            self.start("listening", self.score(self.take))

    def stop(self):
        self.engine.stop()
        self.mode = "idle"

    def position(self, when=None):
        """Rows since the loop began, as heard at that moment."""
        t = self.engine.heard(when)
        return None if t is None else t / self.row

    # playing

    def press(self, e):
        midi = 48 + 12 * (self.octave - 1) + LAYOUTS[self.layout][e.name]
        if not LOW <= midi <= HIGH:
            self.message = "That key is outside the tracker's three octaves (C-1 to B-3). [ and ] move the octave."
            return
        if e.name in self.held:  # its letting go was missed
            self.release(e)
        loud = LOUD if e.shift else NORMAL
        if midi in self.held.values():
            self.end(midi, e.when)
        self.engine.on(self.instrument, midi, loud * self.level)
        self.held[e.name] = midi
        if not self.holds:  # this terminal does not say when a key is let go: a note lasts until the next
            for name in [k for k in self.held if k != e.name]:
                self.release(e._replace(name=name))
        if self.mode == "recording":
            self.playing[midi] = {"on": self.position(e.when), "midi": midi, "loud": loud}

    def midi(self, m):
        """Called the moment something is played, from the keyboard's own thread: sounds it, and leaves the rest to `struck`."""
        if m.kind == "on":
            self.lifted[m.note] = m.note + self.instrument.lift
        if m.kind in ("on", "off"):
            m = m._replace(note=self.lifted.get(m.note, m.note))  # let go as it was struck, even if the sound changed since
        note = m.note
        if m.kind == "on" and LOWEST <= note <= HIGHEST:
            self.engine.on(self.instrument, note, touch(m.value) * self.level)
            self.down.add(note)
            self.ringing.discard(note)
        elif m.kind == "off" and note in self.down:
            self.down.discard(note)
            if self.pedal:
                self.ringing.add(note)
            else:
                self.engine.off(note)
        elif m.kind == "pedal":
            self.pedal = m.value >= 64
            if not self.pedal:
                for n in list(self.ringing):
                    self.engine.off(n)
        elif m.kind == "gone":
            for n in list(self.down | self.ringing):
                self.engine.off(n)
        if m.kind in ("on", "off", "pedal", "gone"):
            loose = {note} if m.kind == "off" and not self.pedal else set(self.ringing) if m.kind == "pedal" and not self.pedal else self.down | self.ringing if m.kind == "gone" else set()
            if m.kind in ("pedal", "gone") and loose:
                self.ringing -= loose
            if m.kind == "gone":
                self.down, self.pedal = set(), False
            self.heard.append((m, loose))
        else:
            self.heard.append((m, set()))
        os.write(self.bell[1], b".")  # wakes the screen

    def struck(self):
        """Writes down what came from the MIDI keyboard. Returns whether there was anything."""
        any_ = False
        while self.heard:
            m, loose = self.heard.popleft()
            any_ = True
            for n in loose:
                self.end(n, m.when)
            if m.kind == "on":
                if not LOWEST <= m.note <= HIGHEST:
                    self.message = "That key is beyond what the tracker can play."
                    continue
                self.end(m.note, m.when)
                if self.mode == "recording":
                    self.playing[m.note] = {"on": self.position(m.when), "midi": m.note, "loud": touch(m.value)}
            elif m.kind in ("new", "gone"):
                self.message = f"MIDI keyboard: {self.keyboard.name or 'unplugged'}"
        return any_

    def release(self, e):
        midi = self.held.pop(e.name, None)
        if midi is not None and midi not in self.held.values():
            self.engine.off(midi)
            self.end(midi, e.when)

    def end(self, midi, when):
        if n := self.playing.pop(midi, None):
            if n["on"] > -2:  # earlier was only warming up
                self.played.append(n | {"off": max(n["on"] + 0.1, self.position(when))})

    def record(self):
        under = self.take if self.layer else None
        self.start("recording", self.score(under))
        self.under = under["id"] if under else None

    def finish_recording(self, when):
        self.struck()
        stopped = self.position(when)
        for midi in list(self.playing):
            self.end(midi, when)
        self.stop()
        new = 0
        for _, notes in rounds(self.played, self.rows, stopped):
            self.here["takes"].append({"id": 1 + max([0, *(t["id"] for t in self.here["takes"])]), "played": notes, "grid": self.grid, "sound": self.identity(), "under": self.under})
            new += 1
        if not new:
            self.message = "Nothing was played, so there is no new take."
            return
        self.here["pick"] = len(self.here["takes"]) - 1
        self.message = f"{new} new takes. LEFT and RIGHT to compare them." if new > 1 else ""
        self.layer = False
        self.save()
        self.hear()

    # what the keys do

    def handle(self, e):
        """Returns the outcome when the player is done."""
        if e.kind == "release":
            self.release(e)
            return None
        if e.name in LAYOUTS[self.layout] and not e.ctrl:
            if e.kind == "press":
                self.press(e)
            return None
        if e.kind == "repeat" and e.name not in ("UP", "DOWN"):
            return None
        k, self.message, s = e.name, "", self.here
        leaving, deleting, self.leaving, self.deleting = self.leaving, self.deleting, False, False
        if k == " ":
            if self.mode == "recording":
                self.finish_recording(e.when)
            else:
                self.stop()
                self.record()
        elif k in ("[", "]") or k in ("z", "x") and self.layout == "ableton":
            self.octave = min(3, max(1, self.octave + (1 if k in "]x" else -1)))
        elif k == "TAB":
            self.let_go(e.when)
            self.layout = "ableton" if self.layout == "tracker" else "tracker"
            write(self.prefs.parent, self.prefs.name, {"layout": self.layout})
        elif k == "`":
            self.click = not self.click
            self.message = f"Click while you record: {'ON' if self.click else 'off'}" + (", from the next recording" if self.mode == "recording" else "")
        elif self.mode == "recording":
            if k == "ESC":
                self.playing, self.played = {}, []
                self.stop()
                self.message = "Thrown away."
        elif k in ("UP", "DOWN") and e.shift:
            if self.over:
                self.message = "The song sets the tempo here."
            else:
                self.bpm = float(min(255, max(32, round(self.bpm) + (1 if k == "UP" else -1))))
                self.save()
                if self.mode == "listening" and e.kind == "press":
                    self.hear()
        elif k in ("UP", "DOWN"):
            self.sound = (self.sound + (1 if k == "DOWN" else -1)) % len(self.sounds)
            self.engine.hush()
            self.prepare()
        elif k in ("LEFT", "RIGHT") and e.shift:
            self.stop()
            by = 1 if k == "RIGHT" else -1
            if self.over:
                self.at = (self.at + by) % len(self.sections)
                self.layer = False
            elif s["takes"]:
                self.message = "The length stays, now that there are takes of it."
            else:
                sizes = [1, 2, 4, 8]
                self.bars = sizes[min(3, max(0, sizes.index(self.bars) + by))]
                s["end"] = 16 * self.bars
            self.save()
        elif k in ("LEFT", "RIGHT") and s["takes"]:
            s["pick"] = min(len(s["takes"]) - 1, max(0, (s["pick"] or 0) + (1 if k == "RIGHT" else -1)))
            self.save()
            self.hear()
        elif k in ("-", "=") and e.shift:
            sound = self.sounds[self.find(self.take["sound"])] if self.take and not self.layer else self.instrument
            sound.volume = min(64, max(4, sound.volume + (6 if k == "=" else -6)))
            self.message = f"Volume of the {sound.name}: {'#' * (sound.volume // 4)}{'.' * (16 - sound.volume // 4)}" + (" (as loud as it goes)" if sound.volume == 64 else "")
            self.save()
            if self.mode == "listening":
                self.hear()
        elif k in ("-", "=") and self.take:
            order = list(GRIDS)
            self.grid = self.take["grid"] = order[(order.index(self.take["grid"]) + (1 if k == "=" else -1)) % 4]
            self.save()
            self.hear()
        elif k == "\\" and self.take:
            self.layer = not self.layer
        elif k == "BACKSPACE" and self.take:
            gone = self.take["id"]
            if any(t.get("under") == gone for t in s["takes"]):
                self.message = "Another take is layered on this one, so it stays."
            elif not deleting:
                self.deleting, self.message = True, f"Press BACKSPACE again to delete take {s['pick'] + 1}."
            else:
                self.stop()
                del s["takes"][s["pick"]]
                s["pick"] = min(s["pick"], len(s["takes"]) - 1) if s["takes"] else None
                self.layer = False
                self.save()
        elif k == "ENTER":
            if any(q["pick"] is not None for q in self.sections):
                return self.finish()
            self.message = "Nothing to keep yet: SPACE records."
        elif k == "ESC":
            if self.mode == "listening":
                self.stop()
            elif leaving:
                return {"status": "cancelled", "takes": sum(len(q["takes"]) for q in self.sections)}
            else:
                self.leaving, self.message = True, "Press ESC again to leave." + (" Your takes stay saved." if any(q["takes"] for q in self.sections) else "")
        return None

    def let_go(self, when):
        for name in list(self.held):
            midi = self.held.pop(name)
            self.engine.off(midi)
            self.end(midi, when)

    # what the player sees

    def draw(self):
        s, base = self.here, 48 + 12 * (self.octave - 1)
        lines = ["", f"{self.ask['title']}    {self.bpm:g} BPM", ""]
        if self.over:
            bar = lambda q: f"bars {q['start'] // 16 + 1}-{-(-q['end'] // 16)}"
            lines += [f"SONG    {s['name']}, {bar(s)}  ({self.at + 1} of {len(self.sections)})", ""]
        lines += [f"SOUND   {self.instrument.name}" + ({"song": "  (from this song)", "library": "  (from your library)"}.get(self.instrument.source, "")) + f"  ({self.sound + 1} of {len(self.sounds)})", ""]
        lines += ["   " + q for q in picture(self.layout, {m - base for m in set(self.held.values()) | self.down | self.ringing}, f"C-{self.octave}")]
        sounding = sorted(set(self.held.values()) | self.down | self.ringing)
        lines += ["", f"MIDI    {self.keyboard.name if self.keyboard and self.keyboard.name else 'no keyboard plugged in'}" + ("   pedal down" if self.pedal else "")
                  + (("   playing " + " ".join(PITCHES[n % 12] + str(n // 12 - 1) for n in sounding)) if sounding else ""), ""]
        at = self.position() if self.mode != "idle" else None
        if self.mode == "recording":
            if at is None or at < 0:
                lines.append(f"RECORDING in {max(1, int(np.ceil(-(at if at is not None else -16) / 4)))}")
            else:
                n, r = int(at // self.rows) + 1, int(at % self.rows)
                lines.append(f"RECORDING take {len(s['takes']) + n}    bar {r // 16 + 1} of {-(-self.rows // 16)}   beat {r % 16 // 4 + 1}")
            lines += ["", "It goes round and round, and each time is a take of its own.", "", "SPACE  stop and listen     ESC  throw away     SHIFT + key  play it louder"]
        else:
            takes = "  ".join(f"[{i + 1}]" if i == s["pick"] else f" {i + 1} " for i in range(len(s["takes"])))
            if s["takes"]:
                lines.append(f"TAKES   {takes}" + ("    PLAYING" if self.mode == "listening" else ""))
                t = self.take
                below = [str(next(i for i, q in enumerate(s["takes"], 1) if q["id"] == b["id"])) for b in layers(s, t)[:-1]]
                lines.append(f"        {self.sounds[self.find(t['sound'])].name}, timing: {GRIDS[t['grid']]}" + (f", on top of take {' and '.join(below)}" if below else ""))
            else:
                lines.append(f"No takes yet. The loop is {-(-self.rows // 16)} bar{'s' * (self.rows > 16)}. Play along or try the keys.")
            lines += ["", self.message or ("LAYER: what you record next goes on top of this take" if self.layer else ""), "",
                      "SPACE  record, round after round       UP DOWN  sound          [ ]  octave        SHIFT + key  play it louder     SHIFT + -  =  volume",
                      f"TAB  {'one row, like Ableton' if self.layout == 'tracker' else 'two rows, like a tracker'}" + " " * (13 if self.layout == "tracker" else 10)
                      + ("SHIFT + LEFT RIGHT  part of the song" if self.over else "SHIFT + UP DOWN  tempo     SHIFT + LEFT RIGHT  length") + "     `  click"]
            if s["takes"]:
                lines.append("LEFT RIGHT  compare takes     - =  timing     \\  layer on top     BACKSPACE  delete     ENTER  keep what is in [ ]")
            lines.append("ESC  " + ("stop" if self.mode == "listening" else "leave"))
            if self.take and (notes := self.notes(self.take)):
                lines += ["", *drawing({"notes": notes, "rows": self.rows, "bar_rows": 16})]
        try:
            high = os.get_terminal_size().lines
        except OSError:
            high = 0
        show(lines[:max(12, high - 1)] if high else lines)

    # keeping

    def finish(self):
        self.stop()
        show(["", "Saving..."])
        self.save()
        parts, used = [], {}
        for s in self.sections:
            if s["pick"] is None:
                continue
            part = {"name": s["name"], "start": s["start"], "end": s["end"], "take": s["pick"] + 1, "of": len(s["takes"]), "layers": []}
            self.at = self.sections.index(s)
            for t in layers(s, s["takes"][s["pick"]]):
                i, notes = self.find(t["sound"]), []
                for n in self.notes(t):
                    sample, shift = self.sounds[i].place(n["midi"])
                    at = n["midi"] - shift
                    while not LOW <= at <= HIGH:  # this sound can't be made that low or high: the nearest octave
                        at += 12 if at < LOW else -12
                    if (i, shift) not in used:
                        used[i, shift] = sample
                    notes.append(n | {"sound": list(used).index((i, shift)), "note": note_name(at)})
                part["layers"].append({"name": self.sounds[i].name, "notes": notes, "timing": GRIDS[t["grid"]]})
            parts.append(part)
        sounds = []
        for n, ((i, shift), q) in enumerate(used.items(), 1):
            q.volume = self.sounds[i].volume
            there = q.source == "song"
            file = None if there else str(self.folder / f"sound{n}.npz")
            if file:
                instruments.save(file, q)
            peak = 1 if there else min(1, float(np.abs(q.x).max()))  # a new sample goes in at full loudness
            sounds.append({"name": q.name, "number": q.number if there else None, "file": file, "volume": max(1, round(q.volume * peak)), "source": q.source})
        result = {"keys": parts, "sounds": sounds, "bpm": self.bpm, "speed": self.ask["speed"]}
        path, left = None, 0
        if not self.over:
            path, left = write_song(self.ask["name"], result, list(used.values()), tempo=self.ask.get("tempo", ()))
        else:
            try:
                result["copy"] = str(add_to_copy(self.ask, result, self.ask["name"]))
            except (ValueError, SystemExit) as e:
                result["no_copy"] = str(e)
        return {"status": "kept", "song": str(path) if path else None, "result": result | {"cut": left}}


def write_song(name, result, sounds, seconds=60, tempo=()):
    """The loop as a song of 8 voices, each layer on voices of its own as far as they go. tempo: [(row, bpm)] changes on the way.
    A loop that does not fill its last pattern leaves it early."""
    import tempfile

    from .song import widen
    from .tracker import Tracker

    part = result["keys"][0]
    rows, grid, first, lost = part["end"] - part["start"], {}, 0, 0
    short = rows > 64 and rows % 64 or rows < 64 and 64 % rows
    room = 8 - bool(tempo) - bool(short)  # voices for the notes
    for layer in part["layers"]:
        notes, cut = spread(layer["notes"], room - first) if first < room else ([], len(layer["notes"]))
        lost += cut
        written = cells(notes, range(1, len(sounds) + 1), [q["volume"] for q in result["sounds"]], rows)
        for v, there in written.items():
            if rows in there:  # the end of the loop is its beginning
                end = there.pop(rows)
                there.setdefault(0, end)
            grid[first + v] = there
        first += len(written)
    folder = beats()
    path, n = folder / f"{name}.mod", 2
    while path.exists():  # never over an older song
        path, n = folder / f"{name}-{n}.mod", n + 1
    count = -(-rows // 64)
    size, loop = 64 * count, rows if not short else 64 * count
    if tempo:
        grid[7] = {r: f"... .. F{b:02X}" for r, b in tempo if 0 < r < rows}
        grid[7].setdefault(0, f"... .. F{round(result['bpm']):02X}")  # each time round begins at the usual tempo
    if short:
        grid[6 if tempo else 7] = {rows - 1: "... .. D00"}
    with tempfile.TemporaryDirectory() as d:
        t = Tracker()
        try:
            t("song_new", title=path.stem[:20])
            t("song_save", path=f"{d}/four.mod")
            Path(f"{d}/eight.mod").write_bytes(widen(Path(f"{d}/four.mod").read_bytes(), 8))
            t("song_load", path=f"{d}/eight.mod")
            for i, s in enumerate(sounds, 1):
                instruments.put(t, i, s)
            for p in range(1, count):
                t("pattern_copy", **{"from": 0, "to": p})
            for voice, there in grid.items():
                whole = {start + r: c for start in range(0, size, loop) for r, c in there.items()}
                for p in range(count):
                    if lines := [f"{r % 64:02d} | {c}" for r, c in sorted(whole.items()) if r // 64 == p]:
                        t("pattern_write", pattern=p, first_voice=voice + 1, rows="\n".join(lines))
            t("order_set", orders=(list(range(count)) * max(1, round(seconds / ((rows if short else size) * result["speed"] * 2.5 / result["bpm"]))))[:128 // count * count])
            t("song_set_tempo", bpm=round(result["bpm"]), speed=result["speed"])  # last: it needs cells of its own
            t("song_save", path=str(path.resolve()))
        finally:
            t.close()
    return path, lost


def add_to_copy(ask, result, name):
    """A copy of the song with the chosen takes on its free voices. Raises ValueError, saying why, if they don't fit.
    A pattern that the song plays more than once gets them each time."""
    from .song import cell, voices
    from .tracker import Tracker

    data, places = Path(ask["over"]).read_bytes(), ask["places"]
    result["short"] = 0
    count, writes = voices(data), {}
    empty = [i + 1 for i in range(31) if not any(data[42 + 30 * i:44 + 30 * i]) and data[20 + 30 * i] != ord("@")]
    slots = iter(empty)
    numbers = [s["number"] or next(slots, None) for s in result["sounds"]]
    if None in numbers:
        raise ValueError("all 31 sounds of the song are in use")
    for part in result["keys"]:
        rows = part["end"] - part["start"]
        used = {tuple(p[1:]) for p in places[part["start"]:part["end"]]}
        free = [v for v in range(1, count + 1) if not any(any(cell(data, p, v, r)) for p, r in used)][:ask.get("tracks")]
        wide = [max([0, *(n["voice"] + 1 for n in spread(layer["notes"])[0])]) for layer in part["layers"]]
        if len(free) < len(wide):
            raise ValueError(f"{part['name']} has {len(free)} free voices for {len(wide)} layers")
        while sum(wide) > len(free):  # the widest layer gives up a voice
            wide[wide.index(max(wide))] -= 1
        for layer, most in zip(part["layers"], wide):
            notes, lost = spread(layer["notes"], most)
            result["short"] += sum(n.get("short", False) for n in notes)
            grid = cells(notes, numbers, [q["volume"] for q in result["sounds"]], rows)
            if lost:
                raise ValueError(f"{part['name']} has {len(free)} free voices, and more notes than that start together")
            for v in sorted(grid):
                voice = free.pop(0)
                for row, c in grid[v].items():
                    at = part["start"] + row
                    if at >= len(places):
                        continue
                    _, pattern, r = places[at]
                    if row == rows:  # the last note lets go in what follows, if nothing is there
                        if not any(cell(data, pattern, voice, r)):
                            writes.setdefault((pattern, voice, r), c)
                    elif writes.setdefault((pattern, voice, r), c) != c and "EC0" not in writes[pattern, voice, r]:
                        raise ValueError(f"the song repeats pattern {pattern} within {part['name']}, with something else played each time")
                    else:
                        writes[pattern, voice, r] = c
    folder = beats()
    path, n = folder / f"{name}.mod", 2
    while path.exists():  # never over an older song
        path, n = folder / f"{name}-{n}.mod", n + 1
    t = Tracker()
    try:
        t("song_load", path=ask["over"])
        t("song_set_title", title=path.stem[:20])
        for s, number in zip(result["sounds"], numbers):
            if s["file"]:
                instruments.put(t, number, instruments.load(s["file"]))
        for pattern, voice in sorted({k[:2] for k in writes}):
            t("pattern_write", pattern=pattern, first_voice=voice, rows="\n".join(f"{r:02d} | {c}" for (p, v, r), c in sorted(writes.items()) if (p, v) == (pattern, voice)))
        t("song_save", path=str(path.resolve()))
    finally:
        t.close()
    return path


def refit(folder, tracks, name):
    """The part kept in `folder` once more, over the same song, on at most `tracks` voices. Returns (path, how many notes stop early)."""
    ask, r = json.loads((folder / "request.json").read_text()), json.loads((folder / "outcome.json").read_text()).get("result")
    if not r or not ask.get("over"):
        raise ValueError("Nothing kept over a song in that take.")
    return add_to_copy(ask | {"tracks": tracks}, r, name), r["short"]


def beats():
    from .beat import HOME

    folder = Path(os.environ.get("HUM_BEATS") or HOME / "beats")
    folder.mkdir(parents=True, exist_ok=True)
    return folder


def text(outcome, ask):
    """The sheet for the composing agent."""
    r = outcome["result"]
    out = [f"KEYBOARD kept, {r['bpm']:g} BPM, speed {r['speed']}. The notes are what the user played; only the timing was tidied."]
    if outcome["song"]:
        out.append(f"Saved as {outcome['song']}: 8 voices, the layers on the first ones, the rest free.")
        if r["cut"]:
            out.append(f"WARNING: {r['cut']} notes were left out or cut short: more than 8 sounded at once. All notes are listed below.")
    else:
        out.append(f"Played over {Path(ask['over']).name}. " + (f"Added to a copy, on its free voices: {r['copy']}. The cells are listed below too." + (f" To fit, {r['short']} ringing notes stop a little early there; the list below has their full length." if r.get("short") else "") if r.get("copy") else
                   f"Not written anywhere yet ({r.get('no_copy', 'no copy was made')}). The cells below are ready to paste."))
    for i, s in enumerate(r["sounds"], 1):
        if outcome["song"]:
            out.append(f"Sound {i}: {s['name']}, sample {i:02d} in that song")
        elif s["number"]:
            out.append(f"Sound {i}: {s['name']}, already sample {s['number']:02d} of the song")
        else:
            out.append(f"Sound {i}: {s['name']}, not in the song: `instruments.put(tracker, NN, instruments.load(\"{s['file']}\"))` adds it (from humtool import instruments); N{i} in the cells is its sample number")
    for part in r["keys"]:
        rows = part["end"] - part["start"]
        out += ["", f"{part['name']}, rows {part['start']}-{part['end'] - 1}, take {part['take']} of {part['of']}"]
        for n, layer in enumerate(part["layers"], 1):
            notes, _ = spread(layer["notes"])
            numbers = [i if outcome["song"] else q["number"] or 100 + i for i, q in enumerate(r["sounds"], 1)]  # over 100: not in the song yet
            grid = cells(notes, numbers, [q["volume"] for q in r["sounds"]], rows)
            used = sorted(grid)
            out += ["", f"Layer {n}: {layer['name']}, {len(notes)} notes, timing: {layer['timing']}, {len(used)} voice(s)"]
            before = None
            for row in sorted({q for v in used for q in grid[v]}):
                at = part["start"] + row
                places = ask.get("places")
                if places and at >= len(places):
                    continue
                pattern, line = (places[at][1], places[at][2]) if places else (row // 64, row % 64)
                if row == rows and not places:
                    continue
                if (pattern, places and places[at][0]) != before:
                    before = (pattern, places and places[at][0])
                    out.append(f"pattern {pattern}" + (f" (song position {places[at][0]})" if places else "") + ":")
                shown = " | ".join(grid[v].get(row, "... .. ...") for v in used)
                out.append(f"{line:02d} | " + re.sub(r" 10(\d) C", r" N\1 C", shown))
    return "\n".join(out)


def screen(folder):
    board, outcome = Board(folder), None
    try:
        board.engine = Engine()
        board.prepare()
        board.keyboard = Keyboard(board.midi)
        with PianoKeys() as keys:
            board.holds, drawn, held = keys.holds, None, board.repeats
            if not keys.holds:
                board.message = "This terminal does not tell when a key is let go: each note lasts until the next one."
            while outcome is None:
                if not board.engine.open:
                    raise RuntimeError("The sound system stopped.")
                at = board.position() if board.mode == "recording" else None
                now = (board.mode, None if at is None else int(at // 4), tuple(board.held.values()), tuple(board.down | board.ringing), board.pedal)
                if now != drawn:
                    board.draw()
                    drawn = now
                wait = 0.005 if held.letting_go else 0.02 if board.mode == "recording" else 0.2
                pressed = keys.events(wait, board.bell[0])
                if board.struck():
                    drawn = drawn if board.mode == "recording" else None
                for e in held.sort(pressed, keys.holds) + held.due(time.monotonic()):
                    if e.kind != "release" and e.name not in LAYOUTS[board.layout]:
                        drawn = None
                    outcome = outcome or board.handle(e)
    except KeyboardInterrupt:
        pass
    finally:
        if board.keyboard:
            board.keyboard.close()
        if board.engine:
            board.engine.close()
        write(folder, "outcome.json", outcome or {"status": "cancelled", "takes": sum(len(s["takes"]) for s in board.sections)})
