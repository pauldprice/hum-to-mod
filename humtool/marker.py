"""The player's trigger screen: plays a song while they mark moods and hits for the game. The marks are silent effects in a copy of the song."""
import collections
import json
import os
import shutil
import time
from bisect import bisect_right
from pathlib import Path

import numpy as np

from . import audio, song
from .midi import Keyboard
from .screen import show, write
from .synth import Engine
from .typing_keys import Held, PianoKeys

HIT_KEYS, MOOD_KEYS = "1234", "qwertyui"  # hits 1 to 4, and the moods in the game's order
WHITE = [0, 2, 4, 5, 7, 9, 11, 12]
STEPS = {1: "sixteenths", 2: "eighths", 4: "beats"}
FIXED = {16, 17, 18, 20, 21, 33}  # fights in the game are timed by these
SHOWN = 0.7  # seconds a trigger stays lit when it goes by


def name(kind, number):
    if kind == "mood":
        return song.MOODS[number] if number < len(song.MOODS) else f"mood {number}"
    return song.HITS.get(number, f"hit {number}")


def clock(seconds):
    return f"{int(seconds // 60)}:{seconds % 60:04.1f}"


def effect(kind, number):
    return (14, 0x80 | number) if kind == "mood" else (8, number)


def found(data, rows):
    """The marks a song has: {(pattern, row, kind, number)}, only where it plays."""
    out = set()
    for pattern, row in {(r[1], r[2]) for r in rows}:
        for v in range(1, song.voices(data) + 1):
            c = song.cell(data, pattern, v, row)
            if c[2] & 15 == 8 and c[3]:
                out.add((pattern, row, "hit", c[3]))
            elif c[2] & 15 == 14 and c[3] >> 4 == 8:
                out.add((pattern, row, "mood", c[3] & 15))
    return out


def put(data, rows, marks):
    """The song with exactly these marks. Returns (its bytes, what could not go where it was wanted, in words).
    Only the effect of a cell without one is ever written, and only a mark's own effect is ever taken out."""
    data, before, said = bytearray(data), found(data, rows), []
    n, played = song.voices(data), {(r[1], r[2]) for r in rows}
    at = lambda pattern, row, v: 1084 + (pattern * 64 + row) * 4 * n + 4 * (v - 1)
    for pattern, row, kind, number in before - set(marks):
        for v in range(1, n + 1):
            i = at(pattern, row, v)
            if (data[i + 2] & 15, data[i + 3]) == effect(kind, number):
                data[i + 2] &= 0xF0
                data[i + 3] = 0
    for pattern, row, kind, number in sorted(set(marks) - before):
        for r in (row, row + 1, row + 2, row + 3, row - 1, row - 2, row - 3):
            free = [v for v in range(1, n + 1) if (pattern, r) in played and not data[at(pattern, r, v) + 2] & 15 and not data[at(pattern, r, v) + 3]]
            if free:
                break
        else:
            said.append(f"{name(kind, number)}: no room around pattern {pattern}, row {row}: left out")
            continue
        if r != row:
            said.append(f"{name(kind, number)}: row {row} of pattern {pattern} is full, so it is on row {r}")
        i = at(pattern, r, next((v for v in free if not any(data[at(pattern, r, v):at(pattern, r, v) + 4])), free[0]))
        code, value = effect(kind, number)
        data[i + 2] = data[i + 2] & 0xF0 | code
        data[i + 3] = value
    return bytes(data), said


def save_copy(path, rows, marks, title):
    """Writes a new song beside the others. Raises ValueError if it would sound different in any way."""
    from .keyboard import beats

    data, said = put(Path(path).read_bytes(), rows, marks)
    out, n = beats() / f"{title}-marks.mod", 2
    while out.exists():  # never over an older one
        out, n = beats() / f"{title}-marks-{n}.mod", n + 1
    out.write_bytes(data)
    if not np.array_equal(song.whole(path, audio.RATE), song.whole(out, audio.RATE)):
        out.unlink()
        raise ValueError("The marks would have changed the sound, so nothing was saved.")
    return out, said


class Marker:
    def __init__(self, folder):
        self.folder, self.ask = folder, json.loads((folder / "request.json").read_text())
        self.path = Path(self.ask["song"])
        self.data = self.path.read_bytes()
        self.rows, self.seconds = song.timeline(self.path)
        self.times = [r[3] for r in self.rows]
        self.before = found(self.data, self.rows)
        kept = folder / "triggers.json"
        self.marks = {tuple(m) for m in json.loads(kept.read_text())["marks"]} if kept.exists() else set(self.before)
        x = audio.load(folder / "song.wav")[0][:, 0]
        self.sound = np.pad(x, (0, max(0, int(self.seconds * audio.RATE) - len(x))))
        self.at, self.started, self.step, self.chosen, self.sure, self.message = 0, None, 1, None, None, ""
        self.engine, self.heard, self.bell, self.keyboard = None, collections.deque(), os.pipe(), None

    # where we are

    def places(self, mark):
        """Every moment a mark goes by: a pattern may play more than once."""
        return [i for i, r in enumerate(self.rows) if (r[1], r[2]) == mark[:2]]

    def listed(self):
        return sorted(self.marks, key=lambda m: ((self.places(m) or [len(self.rows)])[0], m[2:]))

    def now(self, when=None):
        """Seconds into the song of what is heard at that moment."""
        if self.started is None:
            return self.times[self.at]
        heard = self.engine.heard(when)
        return self.started + max(0, heard if heard is not None else 0)

    def play(self):
        self.started = self.times[self.at]
        self.engine.start(np.zeros(audio.RATE // 20), np.append(self.sound[int(self.started * audio.RATE):], np.zeros(audio.RATE * 5)))

    def pause(self, at=None):
        if self.started is not None:
            at = self.index(self.now()) if at is None else at
            self.engine.stop()
            self.started = None
        if at is not None:
            self.at = at

    def index(self, seconds):
        return min(max(0, bisect_right(self.times, seconds) - 1), len(self.rows) - 1)

    def nearest(self, seconds, step):
        """The row nearest to a moment, of those that lie on a whole step."""
        i = self.index(seconds)
        near = [k for k in range(max(0, i - step), min(len(self.rows), i + step + 1)) if self.rows[k][2] % step == 0] or [i]
        return min(near, key=lambda k: abs(self.times[k] - seconds))

    # changes

    def keep(self):
        write(self.folder, "triggers.json", {"marks": sorted(self.marks)})

    def mark(self, kind, number, when=None):
        step = max(4, self.step) if kind == "mood" else self.step  # a mood starts on a beat
        i = self.nearest(self.now(when), step) if self.started is not None else self.at
        new = (self.rows[i][1], self.rows[i][2], kind, number)
        if new in self.marks:
            self.chosen, self.message = new, f"{name(kind, number).capitalize()} is there already."
            return
        if kind == "mood":  # one mood at a time
            there = [m for m in self.marks if m[:3] == new[:3]]
            self.marks -= set(there)
        self.marks.add(new)
        self.chosen, times = new, len(self.places(new))
        self.message = f"{name(kind, number).upper()} at {clock(self.times[i])}" + (f". This part plays {times} times, so the game gets it each time." if times > 1 else "")
        if kind == "mood" and self.mood(i - 1) == number:
            self.message += " The game is in that mood already, so it will not notice."
        self.keep()

    def mood(self, i):
        """The mood at a row, as the game would have it."""
        feel = {m[:2]: m[3] for m in self.marks if m[2] == "mood"}
        for k in range(min(i, len(self.rows) - 1), -1, -1):
            if self.rows[k][1:3] in feel:
                return feel[self.rows[k][1:3]]
        return 0

    def move(self, by):
        if not self.chosen:
            self.message = "Choose a trigger first, with UP and DOWN."
            return
        if self.chosen[2] == "hit" and self.chosen[3] in FIXED:
            self.message = "The game's fights are timed by this one, so it stays."
            return
        i = self.places(self.chosen)[0] + by
        if not 0 <= i < len(self.rows):
            return
        new = (*self.rows[i][1:3], *self.chosen[2:])
        if new in self.marks or new[2] == "mood" and any(m[:3] == new[:3] for m in self.marks):
            self.message = "There is one there already."
            return
        self.marks = self.marks - {self.chosen} | {new}
        self.chosen = new
        self.message = f"Moved to {clock(self.times[i])}."
        if self.started is None:
            self.at = i
        self.keep()

    def delete(self):
        m = self.chosen
        if not m:
            self.message = "Choose a trigger first, with UP and DOWN."
        elif m[2] == "hit" and m[3] in FIXED:
            self.message = "The game's fights are timed by this one, so it stays."
        elif m in self.before and self.sure != m:
            self.sure, self.message = m, f"{name(*m[2:]).capitalize()} was in the song before. BACKSPACE again to take it out."
        else:
            self.marks.discard(m)
            self.chosen, self.sure, self.message = None, None, f"Took out {name(*m[2:])}."
            self.keep()

    def choose(self, by):
        marks = self.listed()
        if not marks:
            self.message = "No triggers yet."
            return
        if self.chosen in marks:
            k = (marks.index(self.chosen) + by) % len(marks)
        else:
            here = self.now()
            later = [k for k, m in enumerate(marks) if self.times[self.places(m)[0]] >= here - 0.01]
            k = (later[0] if later else 0) if by > 0 else ((later[0] if later else len(marks)) - 1) % len(marks)
        self.chosen, self.message = marks[k], ""
        self.pause(self.places(self.chosen)[0])

    def go(self, rows):
        was = self.started is not None
        i = min(max(0, self.index(self.now() + 0.001) + rows), len(self.rows) - 1)
        i -= self.rows[i][2] % 4 if self.rows[i][2] % 4 <= i else 0
        self.pause(i)
        if was:
            self.play()

    def lead_in(self):
        """Plays the chosen trigger from a bar before it."""
        if not self.chosen:
            self.message = "Choose a trigger first, with UP and DOWN."
            return
        self.pause(max(0, self.places(self.chosen)[0] - 16))
        self.play()

    # keys

    def midi(self, m):
        if m.kind in ("on", "new", "gone"):
            self.heard.append(m)
            os.write(self.bell[1], b".")

    def struck(self):
        any_ = False
        while self.heard:
            m, any_ = self.heard.popleft(), True
            if m.kind != "on":
                self.message = f"MIDI keyboard: {self.keyboard.name or 'unplugged'}"
            elif m.note - 60 in WHITE[:4]:
                self.mark("hit", WHITE.index(m.note - 60) + 1, m.when)
            elif m.note - 72 in WHITE:
                self.mark("mood", WHITE.index(m.note - 72), m.when)
        return any_

    def handle(self, e):
        if e.kind == "release" or e.kind == "repeat" and e.name not in ("LEFT", "RIGHT", "UP", "DOWN", ",", "."):
            return None
        k = e.name
        if k not in ("BACKSPACE", "ESC"):
            self.sure = None
        if k in HIT_KEYS:
            self.mark("hit", HIT_KEYS.index(k) + 1, e.when)
        elif k in MOOD_KEYS:
            self.mark("mood", MOOD_KEYS.index(k), e.when)
        elif k == " ":
            self.message = ""
            if self.started is not None:
                self.pause()
            else:
                self.play()
        elif k in ("LEFT", "RIGHT"):
            self.go((16 if e.shift else 4) * (1 if k == "RIGHT" else -1))
        elif k in ("UP", "DOWN"):
            self.choose(1 if k == "DOWN" else -1)
        elif k in (",", "."):
            self.move(1 if k == "." else -1)
        elif k == "l":
            self.lead_in()
        elif k == "0":
            self.pause(0)
        elif k == "g":
            self.step = {1: 2, 2: 4, 4: 1}[self.step]
            self.message = f"Hits go to the nearest of the {STEPS[self.step]}."
        elif k == "BACKSPACE":
            self.delete()
        elif k == "ENTER":
            return self.finish()
        elif k == "ESC":
            if self.marks != self.before and self.sure != "leave":
                self.sure, self.message = "leave", "ESC again to leave without saving the song. Your triggers are kept, and can be opened again."
                return None
            return {"status": "cancelled", "triggers": len(self.marks ^ self.before)}
        return None

    def finish(self):
        if self.marks == self.before:
            self.message = "Nothing has changed yet, so there is nothing to save."
            return None
        self.pause()
        show(["", "Saving, and checking that the song sounds exactly the same..."])
        try:
            out, said = save_copy(self.path, self.rows, self.marks, self.ask["name"])
        except (ValueError, OSError) as error:
            self.message = str(error)
            return None
        told = lambda marks: [{"kind": m[2], "code": m[3], "name": name(*m[2:]), "pattern": m[0], "row": m[1], "at": [round(self.times[i], 2) for i in self.places(m)]} for m in marks]
        return {"status": "kept", "result": {"song": str(self.path), "copy": str(out), "added": told(m for m in self.listed() if m not in self.before),
                                             "removed": told(sorted(self.before - self.marks)), "said": said}}

    # the picture

    def draw(self):
        now = self.now()
        i, marks = self.index(now + 0.001), self.listed()
        order, pattern, row = self.rows[i][:3]
        here, hits, moods = {}, ["."] * 64, [" "] * 64
        for m in marks:
            if m[0] == pattern:
                (hits if m[2] == "hit" else moods)[m[1]] = (str(m[3]) if m[3] < 10 else "*") if m[2] == "hit" else name(*m[2:])[0].upper()
            for p in self.places(m):
                here.setdefault(int(self.times[p] / self.seconds * 64), []).append(m)
        bar = lambda s: "|".join(s[k:k + 16] for k in range(0, 64, 16))
        whole = "".join("X" if k == int(now / self.seconds * 64) else ("o" if any(m[2] == "hit" for m in here[k]) else "m") if k in here else "-" for k in range(64))
        lit = [name(*m[2:]).upper() for m in marks for p in self.places(m) if self.started is not None and 0 <= now - self.times[p] < SHOWN]
        lines = [f"{self.ask['title']}: triggers for the game", "",
                 f"{'PLAYING' if self.started is not None else 'paused '}  {clock(now)} of {clock(self.seconds)}    mood: {name('mood', self.mood(i))}    " + ("\x1b[7m " + "  +  ".join(lit) + " \x1b[0m" if lit else ""), "",
                 f"song    {whole}", "",
                 f"part {self.rows[i][0] + 1:<3}{bar(' ' * row + 'v' + ' ' * (63 - row))}", f"hits    {bar(''.join(hits))}", f"moods   {bar(''.join(moods))}", ""]
        focus = marks.index(self.chosen) if self.chosen in marks else next((k for k, m in enumerate(marks) if self.times[self.places(m)[0]] >= now), len(marks))
        high = shutil.get_terminal_size((100, 40)).lines
        many = min(9, max(3, high - 22))
        top = max(0, min(focus - many // 2, len(marks) - many))
        for m in marks[top:top + many]:
            lines.append(f"{'>' if m == self.chosen else ' '} {clock(self.times[self.places(m)[0]]):>7}  {m[2]:5}{name(*m[2:])}" + ("" if m in self.before else "   (new)"))
        lines += [f"  {len(marks)} triggers, {len(self.marks - self.before)} new" + (f", {len(self.before - self.marks)} taken out" if self.before - self.marks else ""), "",
                  "HITS    " + "   ".join(f"{k} {name('hit', n)}" for n, k in enumerate(HIT_KEYS, 1)),
                  "MOODS   " + "  ".join(f"{k.upper()} {m}" for k, m in zip(MOOD_KEYS, song.MOODS)),
                  "PIANO   " + (f"{self.keyboard.name}: hits on C D E F from middle C, moods on the white keys from the next C" if self.keyboard and self.keyboard.name else "no MIDI keyboard plugged in"), "",
                  f"SPACE  play, pause      LEFT RIGHT  a beat (SHIFT: a bar)      0  to the start      G  hits go to {STEPS[self.step]}",
                  "UP DOWN  choose a trigger      , .  move it      L  hear it      BACKSPACE  take it out",
                  "ENTER  save a copy of the song      ESC  leave", "", self.message]
        if len(lines) > high - 1:  # a low pane: no empty lines, except the one the message is on
            lines = [s for s in lines[:-1] if s] + lines[-1:]
        show(lines)


def screen(folder):
    board, outcome = Marker(folder), None
    try:
        board.engine = Engine()
        board.keyboard = Keyboard(board.midi)
        with PianoKeys() as keys:
            drawn, held = None, Held()
            while outcome is None:
                if not board.engine.open:
                    raise RuntimeError("The sound system stopped.")
                now = board.now()
                if board.started is not None and now >= board.seconds:
                    board.pause(0)
                    board.message, drawn = "That was the end of the song.", None
                    now = 0
                state = board.started is not None, board.index(now + 0.001) // 2
                if state != drawn:
                    board.draw()
                    drawn = state
                pressed = keys.events(0.02 if board.started is not None or held.letting_go else 0.2, board.bell[0])
                if board.struck():
                    drawn = None
                for e in held.sort(pressed, keys.holds) + held.due(time.monotonic()):
                    if e.kind != "release":
                        drawn = None
                    outcome = outcome or board.handle(e)
    except KeyboardInterrupt:
        pass
    finally:
        if board.keyboard:
            board.keyboard.close()
        if board.engine:
            board.engine.close()
        write(folder, "outcome.json", outcome or {"status": "cancelled", "triggers": len(board.marks ^ board.before)})


def text(r):
    """What changed, for whoever puts it into the song's source."""
    line = lambda m: f"- {m['kind']} {m['name']} ({'E8' + format(m['code'], 'X') if m['kind'] == 'mood' else '8' + format(m['code'], '02X')}): pattern {m['pattern']}, row {m['row']}, at " + ", ".join(f"{t:.2f} s" for t in m["at"])
    out = [f"TRIGGERS for {Path(r['song']).name}, saved in a copy: {r['copy']}", "It sounds exactly the same: checked sample by sample."]
    for what in ("added", "removed"):
        if r[what]:
            out += ["", what.capitalize() + ":"] + [line(m) for m in r[what]]
    return "\n".join(out + (["", "Not where they were wanted:"] + ["- " + s for s in r["said"]] if r["said"] else []))
