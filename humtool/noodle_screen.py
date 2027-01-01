"""The noodle screen: the player plays or sings something over and over, with no click. The tool finds the tune in it, plays it back tidied, and asks about the spots it is not sure of."""
import json
import os
import time

import numpy as np

from . import audio, noodle
from .keyboard import Board, text as sheet
from .listen import note_name
from .midi import Keyboard
from .screen import drawing, meter, show, write
from .synth import Engine
from .typing_keys import LAYOUTS, PianoKeys, picture

SOURCES = {"keys": "the keyboard", "guitar": "guitar into the mic, one note at a time (no chords yet)", "voice": "singing or humming into the mic"}
LONGEST = 900  # seconds in one go
APART = 4.0  # seconds put between one recording and the next


def clock(seconds):
    return f"{int(seconds) // 60}:{int(seconds) % 60:02d}"


def times(tune, straight=False):
    """The moment of each row, in seconds, with the slowing down that was meant. One more than there are rows."""
    speeds, bpm = dict(noodle.slowings(tune)) if not straight else {}, round(tune["bpm"])
    out = [0.0]
    for r in range(tune["rows"]):
        bpm = speeds.get(r, bpm)
        out.append(out[-1] + 15 / bpm)
    return out


def named(pitches):
    return " ".join(note_name(p) for p in pitches)


class Noodle(Board):
    def __init__(self, folder):
        super().__init__(folder)
        self.source, self.played_so_far, self.tunes, self.which, self.spot, self.straight = self.ask.get("with", "keys"), [], [], 0, None, False
        self.files, self.rec, self.used, self.working = 0, None, [], False
        if (folder / "noodle.json").exists():
            saved = json.loads((folder / "noodle.json").read_text())
            self.source, self.played_so_far, self.tunes, self.which, self.straight, self.files, self.used = (saved[k] for k in ("source", "notes", "tunes", "which", "straight", "files", "used"))
            self.sound = self.find(saved["sound"])

    @property
    def tune(self):
        return self.tunes[self.which] if self.tunes else None

    @property
    def row(self):
        return 1.0  # everything played is timed in seconds here

    def save(self):
        write(self.folder, "noodle.json", {"source": self.source, "notes": self.played_so_far, "tunes": self.tunes, "which": self.which, "straight": self.straight, "files": self.files,
                                           "used": self.used, "sound": self.identity()})

    # playing in

    def record(self):
        self.stop()
        self.message, self.spot = "", None
        if self.source == "keys":
            quiet = np.zeros(audio.RATE, dtype=np.float32)
            self.engine.start(quiet[:1], quiet)
        else:
            nothing = self.folder / "quiet.wav"
            audio.save(nothing, np.zeros(2 * audio.RATE))
            try:
                self.rec = audio.Recorder(nothing)
            except RuntimeError as e:
                self.message = str(e)
                return
            finally:
                nothing.unlink(missing_ok=True)
        self.mode, self.played, self.playing, self.began = "recording", [], {}, time.monotonic()

    def finish_recording(self, when, keep=True):
        """Stops, and works out what was meant from everything so far."""
        notes = []
        if self.source == "keys":
            self.struck()
            for midi in list(self.playing):
                self.end(midi, when)
            notes = [{"on": n["on"], "off": n["off"], "midi": n["midi"], "loud": n["loud"], "sure": 1.0} for n in self.played]
            self.stop()
        else:
            x = self.rec.stop()
            self.rec, self.mode = None, "idle"
            if keep and len(x):
                mic = audio.best_mic(x)[:-int(0.12 * audio.RATE)]  # without the key that stopped it
                self.files += 1
                audio.save(self.folder / f"raw{self.files}.wav", mic)
                self.think("Listening to what you played...")
                notes = noodle.heard(mic, audio.RATE, self.source == "guitar")
        self.played, self.playing = [], {}
        if not keep:
            self.message = "Thrown away."
            return
        if len(notes) < 3:
            self.message = "I heard too few notes to go by." + ("" if self.source == "keys" else " Is the mic on, and close enough?")
            return
        first = min(n["on"] for n in notes)
        begin = max((n["off"] for n in self.played_so_far), default=-APART) + APART - first
        self.played_so_far += [n | {"on": round(n["on"] + begin, 4), "off": round(n["off"] + begin, 4)} for n in sorted(notes, key=lambda n: n["on"])]
        self.used.append(self.source)
        self.save()  # what was played is safe, whatever comes next
        self.understand()

    def think(self, what):
        show(["", what, "", "This takes a few seconds."])

    def understand(self):
        self.think("Working out what you meant...")
        self.tunes = noodle.understand(self.played_so_far, single=all(s == "voice" for s in self.used), sings="voice" in self.used, bpm=self.ask.get("fixed_bpm"))
        self.which, self.spot = 0, None
        self.save()
        if self.tunes:
            self.hear()
        else:
            self.message = "I could not find a tune in that yet. Play it a few more times and I'll add it to what I have."

    # playing back

    def hear(self, begin=0):
        self.stop()
        t = self.tune
        if not t:
            return
        at, sound = times(t, self.straight), self.instrument
        whole, score = at[-1], []
        for n in noodle.notes_of(t):
            a, b = (at[n["row"]] - at[begin]) % whole, at[n["end_row"]] - at[n["row"]]
            score += [(a, sound, n["midi"], n["loud"] * self.level), ((a + b - 0.01) % whole, sound, n["midi"], None)]
        self.engine.start(np.zeros(1, dtype=np.float32), np.zeros(round(whole * audio.RATE), dtype=np.float32), score)
        self.mode = "listening"

    def hear_own(self):
        """Just as it was played, mistakes and all."""
        self.stop()
        if not self.played_so_far:
            return
        sound = self.instrument
        whole = max(n["off"] for n in self.played_so_far) + 1.5
        score = [e for n in self.played_so_far for e in ((n["on"], sound, n["midi"], n["loud"] * self.level), (n["off"], sound, n["midi"], None))]
        self.engine.start(np.zeros(1, dtype=np.float32), np.zeros(round(whole * audio.RATE), dtype=np.float32), score)
        self.mode, self.message = "listening", "This is just how you played it, all of it."

    @property
    def doubtful(self):
        """Spots worth a look: unsure ones, and ones where something else was played now and then."""
        return [i for i, s in enumerate(self.tune["spots"]) if s["unsure"] or s["others"]] if self.tune else []

    # keys

    def handle(self, e):
        if e.kind == "release":
            self.release(e)
            return None
        if e.name in LAYOUTS[self.layout] and not e.ctrl:
            if e.kind == "press":
                self.press(e)
            return None
        if e.kind == "repeat":
            return None
        k, self.message = e.name, ""
        leaving, deleting, self.leaving, self.deleting = self.leaving, self.deleting, False, False
        if k == " ":
            if self.mode == "recording":
                self.finish_recording(e.when)
            else:
                self.record()
        elif self.mode == "recording":
            if k == "ESC":
                self.finish_recording(e.when, keep=False)
        elif k in ("[", "]") or k in ("z", "x") and self.layout == "ableton":
            self.octave = min(3, max(1, self.octave + (1 if k in "]x" else -1)))
        elif k == "TAB":
            self.let_go(e.when)
            self.layout = "ableton" if self.layout == "tracker" else "tracker"
            write(self.prefs.parent, self.prefs.name, {"layout": self.layout})
        elif k in ("-", "="):
            self.sound = (self.sound + (1 if k == "=" else -1)) % len(self.sounds)
            self.engine.hush()
            self.prepare()
            if self.mode == "listening":
                self.hear()
        elif k == "4":
            names = list(SOURCES)
            self.source = names[(names.index(self.source) + 1) % len(names)]
        elif k == "\\":
            if self.mode == "listening":
                self.stop()
            else:
                self.hear()
        elif k == "`":
            self.hear_own()
        elif k in ("UP", "DOWN") and e.shift and self.tune:
            self.tune["bpm"] = float(min(200, max(40, round(self.tune["bpm"]) + (2 if k == "UP" else -2))))
            self.save()
            self.hear()
        elif k in ("LEFT", "RIGHT") and e.shift and len(self.tunes) > 1:
            self.which, self.spot = (self.which + (1 if k == "RIGHT" else -1)) % len(self.tunes), None
            self.save()
            self.hear()
        elif k in ("LEFT", "RIGHT") and self.doubtful:
            there = self.doubtful
            self.spot = there[0 if k == "RIGHT" else -1] if self.spot not in there else there[(there.index(self.spot) + (1 if k == "RIGHT" else -1)) % len(there)]
            self.hear(max(0, self.tune["spots"][self.spot]["row"] - 8))
        elif k in ("UP", "DOWN") and self.spot is not None:
            s = self.tune["spots"][self.spot]
            if s["others"]:
                s["pick"] = (s["pick"] + (1 if k == "DOWN" else -1)) % (len(s["others"]) + 1)
                s["settled"] = True
                self.save()
                self.hear(max(0, s["row"] - 8))
            else:
                self.message = "You never played anything else there. Playing it a few more times would settle it."
        elif k == "1" and self.tune:
            if noodle.slowings(self.tune):
                self.straight = not self.straight
                self.message = "Even tempo all through." if self.straight else "Slowing down where you did."
                self.save()
                self.hear()
            else:
                self.message = "You kept the same tempo all through, as far as I can tell."
        elif k == "BACKSPACE" and self.played_so_far:
            if deleting:
                self.stop()
                self.played_so_far, self.tunes, self.used, self.which, self.spot = [], [], [], 0, None
                self.save()
                self.message = "Starting afresh."
            else:
                self.deleting, self.message = True, "Press BACKSPACE again to forget all this and start afresh."
        elif k == "ENTER":
            if self.tune:
                return self.finish()
            self.message = "Nothing to keep yet: SPACE starts."
        elif k == "ESC":
            if self.mode == "listening":
                self.stop()
            elif leaving:
                return {"status": "cancelled", "takes": len(self.used)}
            else:
                self.leaving, self.message = True, "Press ESC again to leave." + (" What you played stays saved." if self.played_so_far else "")
        return None

    # what the player sees

    def draw(self):
        lines, t = ["", self.ask["title"], ""], self.tune
        if self.mode == "recording":
            n = len(self.played) + len(self.playing)
            lines += [f"I'M LISTENING   {clock(time.monotonic() - self.began)}" + (f"   {n} notes" if self.source == "keys" else ""), ""]
            if self.rec:
                lines += ["mic " + meter(self.rec.level), ""]
            lines += ["No click, no bars. Goof around, go over it again and again,", "start over whenever you like. Mistakes are fine.", "", "SPACE  that's it, work it out        ESC  throw this away"]
            show(lines)
            return
        lines += [f"PLAYING {SOURCES[self.source]}", f"SOUND   {self.instrument.name}  ({self.sound + 1} of {len(self.sounds)})"]
        if self.source == "keys":
            lines.append(f"MIDI    {self.keyboard.name if self.keyboard and self.keyboard.name else 'no keyboard plugged in'}")
            if not t:
                base, lit = 48 + 12 * (self.octave - 1), set(self.held.values()) | self.down | self.ringing
                lines += [""] + ["   " + q for q in picture(self.layout, {m - base for m in lit}, f"C-{self.octave}")]
        lines.append("")
        if t:
            if len(self.tunes) > 1:
                lines += [f"I hear {len(self.tunes)} different tunes. This is number {self.which + 1}.   (SHIFT + LEFT RIGHT: the others)"]
            unsure, slow = sum(s["unsure"] and not s.get("settled") for s in t["spots"]), noodle.slowings(t)
            lines += [f"You went round about {t['times']} time{'s' * (t['times'] != 1)}. {len(t['spots'])} notes or chords, {t['bpm']:g} BPM." + ("    PLAYING" if self.mode == "listening" else "")]
            if slow:
                lines.append("You slow down or speed up at the same place most times, so I " + ("could keep that (1)." if self.straight else "kept it (1 makes it even)."))
            lines += [f"{unsure} spot{'s' * (unsure != 1)} I'm not sure of (?)." if unsure else "I'm fairly sure of all of it.", ""]
            if self.spot is not None:
                s = t["spots"][self.spot]
                ways = [s["pitches"], *s["others"]]
                lines += [f"Beat {s['row'] / 4 + 1:g}:  " + "    ".join(f"[{named(w)}]" if i == s["pick"] else f" {named(w)} " for i, w in enumerate(ways)) + ("" if len(ways) > 1 else "   (nothing else was played there)"), ""]
        lines += [self.message, ""] if self.message else []
        lines += [f"SPACE  {'play it some more, to make me surer' if t else 'start: play or sing it over and over'}"]
        if t:
            lines += ["\\  play / stop     `  hear just what you played     SHIFT + UP DOWN  tempo", "LEFT RIGHT  go through the doubtful spots     UP DOWN  another note there",
                      "BACKSPACE  start afresh     ENTER  keep it"]
        lines += ["4  keyboard, guitar or voice     - =  sound     [ ]  octave     TAB  layout     ESC  " + ("stop" if self.mode == "listening" else "leave")]
        if t:
            notes = [n | {"note": note_name(n["midi"])} for n in noodle.notes_of(t)]
            lines += ["", *drawing({"notes": notes, "rows": t["rows"], "bar_rows": t.get("bar", 16)})]
        try:
            high = os.get_terminal_size().lines
        except OSError:
            high = 0
        show(lines[:max(12, high - 1)] if high else lines)

    # keeping

    def notes(self, take):
        return noodle.notes_of(self.tune) if take.get("tune") else super().notes(take)

    def finish(self):
        t = self.tune
        self.bpm = float(round(t["bpm"]))
        self.sections = [{"name": "Tune", "start": 0, "end": t["rows"], "pick": 0, "takes": [{"id": 1, "sound": self.identity(), "grid": 0, "tune": True}]}]
        self.ask["tempo"] = [] if self.straight else noodle.slowings(t)
        out = super().finish()
        spots = [{"row": s["row"], "notes": named(s["pitches"] if not s["pick"] else s["others"][s["pick"] - 1]), "also": [named(q) for q in [s["pitches"], *s["others"]] if q != (s["pitches"] if not s["pick"] else s["others"][s["pick"] - 1])],
                  "right": s["right"], "times": s["times"], "settled": s.get("settled", False)} for s in t["spots"] if s["unsure"] or s.get("settled")]
        out["result"] |= {"noodle": {"times": t["times"], "events": t["events"], "spots": spots, "tempo": self.ask["tempo"], "tunes": len(self.tunes), "played": sorted(set(self.used)), "used_rows": t["played_rows"]}}
        return out


def text(outcome, ask):
    q = outcome["result"]["noodle"]
    r = outcome["result"]
    head = [f"NOODLE kept, {r['bpm']:g} BPM, speed {r['speed']}. The user played this freely, about {q['times']} times round ({q['events']} notes or chords, on {', '.join(q['played'])}), with no click.",
            "The tune, its length, its rhythm and its tempo are what the tool made of all the rounds together. It is a tune to build on; no chords or beat were added."]
    if q["tempo"]:
        head.append("The user slows down or speeds up at the same place most times, so that is kept, as tempo effects: " + ", ".join(f"row {a}: {b} BPM" for a, b in q["tempo"]))
    for s in q["spots"]:
        also = f", also played: {', '.join(s['also'])}" if s["also"] else ""
        head.append(f"{'Chosen by the user' if s['settled'] else 'UNSURE'} at row {s['row']}: {s['notes']}{also}")
    if q["tunes"] > 1:
        head.append(f"{q['tunes']} different tunes were heard; this is the one the user kept. `hum noodle --again TAKE` opens the others.")
    return "\n".join(head + sheet(outcome, ask).splitlines()[1:])


def screen(folder):
    board, outcome = Noodle(folder), None
    try:
        board.engine = Engine()
        board.prepare()
        board.keyboard = Keyboard(board.midi)
        with PianoKeys() as keys:
            board.holds, drawn, held = keys.holds, None, board.repeats
            while outcome is None:
                if not board.engine.open:
                    raise RuntimeError("The sound system stopped.")
                live = board.mode == "recording"
                now = (board.mode, int((time.monotonic() - board.began) * (10 if board.rec else 1)) if live else None, None if live else (tuple(board.held.values()), tuple(board.down | board.ringing)))
                if now != drawn:
                    board.draw()
                    drawn = now
                pressed = keys.events(0.005 if held.letting_go else 0.02 if live else 0.2, board.bell[0])
                if board.struck() and not live:
                    drawn = None
                if live and time.monotonic() - board.began > LONGEST:
                    board.finish_recording(time.monotonic())
                    board.message = board.message or "That was a quarter of an hour, so I stopped there."
                    drawn = None
                for e in held.sort(pressed, keys.holds) + held.due(time.monotonic()):
                    if e.kind != "release" and e.name not in LAYOUTS[board.layout]:
                        drawn = None
                    outcome = outcome or board.handle(e)
    except KeyboardInterrupt:
        pass
    finally:
        if board.rec:
            board.rec.stop()
        if board.keyboard:
            board.keyboard.close()
        if board.engine:
            board.engine.close()
        write(folder, "outcome.json", outcome or {"status": "cancelled", "takes": len(board.used)})
