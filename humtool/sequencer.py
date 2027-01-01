"""The player's step sequencer: lines of percussion on a grid, placed by hand or beatboxed with two mouth sounds, a low and a high one."""
import copy
import json
import os
import time

import numpy as np

from . import audio, steps
from .screen import Keys, record, show, write

LATE = 0.12  # seconds from starting the player to hearing it
UP, DOWN, RIGHT, LEFT = "\x1b[A", "\x1b[B", "\x1b[C", "\x1b[D"


class Grid:
    """The beat and what the keys do to it, without screen or sound."""

    def __init__(self, bpm=100.0, rows=16, lines=None, fixed=False):
        self.bpm, self.rows, self.lines = float(bpm), rows, lines or []
        self.fixed = fixed  # over a song: its length and tempo stay
        self.at, self.line, self.undo, self.take, self.starter = 0, 0, [], None, -1

    def state(self):
        return {"bpm": self.bpm, "rows": self.rows, "lines": [q | {"hits": {str(r): p for r, p in q["hits"].items()}} for q in self.lines]}

    @classmethod
    def load(cls, saved, fixed=False):
        return cls(saved["bpm"], saved["rows"], [q | {"hits": {int(r): p for r, p in q["hits"].items()}} for q in saved["lines"]], fixed)

    @property
    def here(self):
        return self.lines[self.line] if self.lines else None

    def remember(self):
        self.undo = [*self.undo[-60:], (copy.deepcopy(self.lines), self.rows, self.bpm)]

    def back(self):
        if self.undo:
            self.lines, self.rows, self.bpm = self.undo.pop()
            self.take, self.line, self.at = None, min(self.line, max(0, len(self.lines) - 1)), min(self.at, self.rows - 1)

    def add(self, kind, up):
        self.remember()
        self.lines.append({"kind": kind, "up": up, "hits": {}})
        self.line = len(self.lines) - 1

    def hit(self):
        self.remember()
        hits = self.here["hits"]
        if self.at in hits:
            del hits[self.at]
        else:
            hits[self.at] = steps.NORMAL

    def accent(self):
        self.remember()
        hits, order = self.here["hits"], [steps.SOFT, steps.NORMAL, steps.LOUD]
        now = min(range(3), key=lambda i: abs(order[i] - hits.get(self.at, steps.NORMAL)))
        hits[self.at] = order[(now + 1) % 3]

    def bars(self):
        """1, 2, 4, 8 bars and around again; a longer loop starts as copies."""
        self.remember()
        new = 16 if self.rows >= 128 else self.rows * 2
        for q in self.lines:
            q["hits"] = {start + r: p for start in range(0, new, self.rows) for r, p in q["hits"].items() if start + r < new}
        self.rows, self.at, self.take = new, min(self.at, new - 1), None

    def copy_bar(self):
        """This bar on every bar, for the chosen line."""
        self.remember()
        first = self.at // 16 * 16
        bar = {r - first: p for r, p in self.here["hits"].items() if first <= r < first + 16}
        self.here["hits"] = {b + r: p for b in range(0, self.rows, 16) for r, p in bar.items()}

    def next_starter(self):
        self.remember()
        names = list(steps.STARTERS)
        self.starter = (self.starter + 1) % len(names)
        self.lines, self.line, self.take = steps.starter(names[self.starter], self.rows), 0, None
        return names[self.starter]

    def put_take(self, low, high, kind, up):
        """Two mouth sounds onto the lines they play."""
        a, b = steps.partners(kind, up)
        for q in self.take["lines"] if self.take else []:
            self.lines = [w for w in self.lines if w is not q]
        used, same = [], a[:2] == b[:2]
        for (k, u, push), hits in ((a, low), (b, high)):
            hits = {r: push if push else p for r, p in hits.items()}
            if same and used:
                used[0]["hits"] |= hits
                continue
            found = next((q for q in self.lines if (q["kind"], q["up"]) == (k, u)), None)
            if found is None:
                if not hits and not same:
                    continue
                found = {"kind": k, "up": u, "hits": {}}
                self.lines.append(found)
            found["hits"] = hits
            used.append(found)
        self.lines = [q for q in self.lines if q["hits"] or any(q is u for u in used)]
        self.take = {"low": low, "high": high, "lines": used, "kind": kind}
        if used:
            self.line = next(i for i, q in enumerate(self.lines) if q is used[0])

    def change(self, by):
        """The next instrument for this line; for a fresh take, for both its sounds at once."""
        self.remember()
        if self.take and any(q is self.here for q in self.take["lines"]):
            kinds = list(dict.fromkeys(k for k, _ in steps.choices() if k != "snare"))  # kick stands for kick and snare
            now = kinds.index("kick" if self.take["kind"] == "snare" else self.take["kind"])
            self.put_take(self.take["low"], self.take["high"], kinds[(now + by) % len(kinds)], 0)
            return
        all_of_them = steps.choices()
        now = next((i for i, c in enumerate(all_of_them) if c == (self.here["kind"], self.here["up"])), 0)
        self.here["kind"], self.here["up"] = all_of_them[(now + by) % len(all_of_them)]

    def remove(self):
        self.remember()
        del self.lines[self.line]
        self.line, self.take = min(self.line, max(0, len(self.lines) - 1)), None


class Player:
    """Loops the beat. A change goes in where the music is, without starting over."""

    def __init__(self, folder):
        self.file, self.proc, self.since, self.offset, self.length, self.end = folder / "loop.wav", None, 0, 0, 1, 0

    @property
    def on(self):
        return self.proc is not None

    def where(self):
        """Seconds into the loop, as heard now."""
        return (max(0.0, time.monotonic() - self.since - LATE) + self.offset) % self.length

    def start(self, x, length, offset=0.0):
        self.stop()
        self.length = length
        start = int((offset % length) * audio.RATE)
        audio.save(self.file, x[start:])
        self.proc, self.since, self.offset = audio.play(self.file), time.monotonic(), offset % length
        self.end = self.since + LATE + (len(x) - start) / audio.RATE

    def stop(self):
        if self.proc and self.proc.poll() is None:
            self.proc.terminate()
            self.proc.wait(2)
        self.proc = None


def choose(keys, play):
    """Picks a sound for a new line."""
    options, at = steps.choices(), 0
    while True:
        lines = [f"{'>' if i == at else ' '} {steps.label({'kind': k, 'up': u}):<18}" for i, (k, u) in enumerate(options)]
        third = -(-len(lines) // 3)
        show(["", "ADD A LINE", "", *("  ".join(c) for c in zip(*(lines[i:i + third] + [" " * 20] * max(0, third - len(lines[i:i + third])) for i in range(0, 3 * third, third)))),
              "", "ARROWS  choose and hear it      ENTER  add it      ESC  back"])
        k = keys.get(None)
        if k in (UP, DOWN, LEFT, RIGHT):
            at = (at + {UP: -1, DOWN: 1, LEFT: -third, RIGHT: third}[k]) % len(options)
            play(options[at])
        elif k in ("\n", "\r"):
            return options[at]
        elif k in ("\x1b", "q"):
            return None


class Sequencer:
    def __init__(self, folder):
        self.folder, self.ask = folder, json.loads((folder / "request.json").read_text())
        over = bool(self.ask.get("over"))
        kept = folder / "grid.json"
        saved = json.loads(kept.read_text()) if kept.exists() else self.ask.get("grid")
        self.grid = Grid.load(saved, over) if saved else Grid(self.ask["bpm"], self.ask["rows"], None, over)
        self.song = audio.load(folder / "song.wav")[0][:, 0] if over else None
        self.player, self.message, self.leaving = Player(folder), "", False

    @property
    def row(self):
        return self.ask["speed"] * 2.5 / self.grid.bpm

    def times(self):
        return max(1, int(40 / (self.grid.rows * self.row)))

    def mix(self, lines=None, times=None):
        times = times or self.times()
        song = np.tile(self.song, times) if self.song is not None else None
        return steps.sound(self.grid.lines if lines is None else lines, self.grid.rows, self.row, times, song)

    def play(self, keep=True):
        length = self.grid.rows * self.row
        x = self.mix()
        at = self.player.where() * length / self.player.length + LATE if keep and self.player.on else 0.0
        self.player.start(x, length, at)

    def changed(self):
        write(self.folder, "grid.json", self.grid.state())
        if self.player.on:
            self.play()

    def draw(self, head=None):
        g, lines = self.grid, []
        wide = max([len(steps.label(q)) for q in g.lines] or [8])
        page = min(g.rows, 64)
        first = (head if self.player.on and head is not None and g.rows > 64 else g.at) // page * page
        these = range(first, min(g.rows, first + page))
        lines = ["", f"{self.ask['title']}    {g.bpm:g} BPM, {g.rows // 16} bar{'s' * (g.rows > 16)}" + (f", showing {first // 16 + 1}-{(first + page) // 16}" if g.rows > 64 else "") + ("    PLAYING" if self.player.on else ""), ""]
        beat = "".join(("|" if r % 16 == 0 else "") + (str(r % 16 // 4 + 1) if r % 4 == 0 else " ") for r in these)
        lines.append(f"  {'':<{wide}} {beat}|")
        for i, q in enumerate(g.lines):
            text = ""
            for r in these:
                p = q["hits"].get(r)
                mark = ("o" if p < 0.6 else "X" if p > 0.87 else "x") if p else (":" if r % 4 == 0 else ".")
                text += "|" if r % 16 == 0 else ""
                text += f"\x1b[7m{mark}\x1b[0m" if (i == g.line and r == g.at) else f"\x1b[4m{mark}\x1b[0m" if r == head else mark
            lines.append(f"{'>' if i == g.line else ' '} {steps.label(q):<{wide}} {text}|")
        if head is not None and head in these:
            lines.append(f"  {'':<{wide}} " + " " * (head - first + (head - first) // 16 + 1) + "^")
        else:
            lines.append("")
        if not g.lines:
            lines += ["  Nothing here yet: P for a ready-made beat, N for a line, or M to use your mouth.", ""]
        lines += [self.message or "x is a hit, X is loud, o is soft",
                  "SPACE   play or stop          ARROWS  move           ENTER  put or remove a hit    A  softer or louder",
                  "N  add a line                 D  delete the line     < >  change its instrument    C  copy this bar to all",
                  "M  beatbox it: low and high   P  ready-made beats    U  undo" + ("" if g.fixed else "                       B  1, 2, 4, 8 bars"),
                  ("" if g.fixed else "+ -  tempo                    ") + "S  save and finish     ESC  leave (it stays saved)"]
        show(lines)

    def mouth(self, keys):
        """Records a low and a high mouth sound over the loop."""
        g = self.grid
        kind, up = (self.grid.here["kind"], self.grid.here["up"]) if g.here else ("kick", 0)
        a, b = steps.partners(kind, up)
        names = [steps.label({"kind": k, "up": u}) + ({steps.SOFT: ", soft", steps.LOUD: ", loud"}.get(p, "")) for k, u, p in (a, b)]
        self.player.stop()
        others = [q for q in g.lines if (q["kind"], q["up"]) not in (a[:2], b[:2])]
        rounds = max(2, min(4, 128 // g.rows)) if g.rows < 128 else 1
        show(["", "BEATBOX: two sounds are enough", "", f'LOW   like "boom" or "doom"     plays  {names[0]}', f'HIGH  like "tss" or "kah"       plays  {names[1]}', "",
              f"You get 4 clicks. The loop is {g.rows // 16} bar{'s' * (g.rows > 16)}" + (f" and goes round {rounds} times: repeat yourself, and the rounds vote." if rounds > 1 else "."),
              "You can change the instrument afterwards with < and >.", "", "SPACE  start       ESC  back"])
        while (k := keys.get(None)) != " ":
            if k in ("\x1b", "q"):
                return
        heard = bool(others) or self.song is not None
        if heard:
            audio.save(self.folder / "backing.wav", self.mix(others, rounds))
        ask = {"kind": "beat", "bpm": g.bpm, "speed": self.ask["speed"], "beat": 4, "bar_beats": 4, "max_seconds": rounds * g.rows * self.row + 0.1} | ({"over": "loop"} if heard else {})
        n = 1 + len(list(self.folder.glob("raw*.wav")))
        try:
            fresh = record(keys, self.folder, ask, n)
        except RuntimeError as e:
            self.message = str(e)
            return
        if fresh is None:
            return
        show(["", "Listening..."])
        low, high, facts = steps.beatboxed(fresh[0], audio.RATE, fresh[1], g.rows, self.row)
        if not low and not high:
            self.message = "I did not hear any hits. A bit louder or closer, please."
            return
        g.remember()
        g.take = None
        g.put_take(low, high, kind, up)
        self.message = f"I heard {facts['hits']} hits" + ("" if facts["two"] else ", all one kind of sound") + ". Try < and > for other instruments, U to undo."
        write(self.folder, "grid.json", g.state())
        self.play(False)

    def key(self, keys, k):
        """Returns the outcome when the player is done."""
        g, self.message = self.grid, ""
        if k == " ":
            if self.player.on:
                self.player.stop()
            else:
                self.play(False)
        elif k in (LEFT, RIGHT):
            g.at = (g.at + (1 if k == RIGHT else -1)) % g.rows
        elif k in (UP, DOWN) and g.lines:
            g.line = (g.line + (1 if k == DOWN else -1)) % len(g.lines)
        elif k in ("m", "M"):
            self.mouth(keys)
        elif k in ("n", "N"):
            was = self.player.on
            self.player.stop()
            if picked := choose(keys, lambda c: self.player.start(0.8 * alone_at(*c), 9)):
                g.add(*picked)
            self.player.stop()
            if was:
                self.play(False)
            self.changed()
        elif k in ("p", "P"):
            self.message = f"Ready-made: {g.next_starter()}. P for the next one, U to go back."
            self.changed()
        elif k in ("u", "U"):
            g.back()
            self.changed()
        elif k in ("b", "B") and not g.fixed:
            g.bars()
            self.changed()
        elif k in ("+", "=", "-", "_") and not g.fixed:
            g.remember()
            g.bpm = float(min(255, max(32, g.bpm + (1 if k in "+=" else -1))))
            self.changed()
        elif g.here and k in ("\n", "\r", "a", "A", "c", "C", "d", "D", "<", ">", ",", "."):
            {"\n": g.hit, "\r": g.hit, "a": g.accent, "c": g.copy_bar, "d": g.remove}.get(k.lower(), lambda: g.change(1 if k in ">." else -1))()
            if k in "<>,." and g.here:
                self.message = f"Now: {steps.label(g.here)}"
            self.changed()
        elif k in ("s", "S"):
            if any(q["hits"] for q in g.lines):
                if steps.voices_for([q for q in g.lines if q["hits"]]) is None:
                    self.message = "More than 8 sounds play at the same moment. Please take one away."
                    return None
                return self.finish()
            self.message = "Nothing to save yet."
        elif k in ("\x1b", "q"):
            if self.leaving:
                return {"status": "cancelled", "takes": 1 if any(q["hits"] for q in g.lines) else 0}
            self.leaving, self.message = True, "Press ESC again to leave. Your beat stays saved."
            return None
        self.leaving = False
        return None

    def finish(self):
        self.player.stop()
        show(["", "Saving..."])
        g, path = self.grid, None
        g.lines = [q for q in g.lines if q["hits"]]
        if not g.fixed:
            from .beat import HOME

            folder = type(HOME)(os.environ.get("HUM_BEATS") or HOME / "beats")
            folder.mkdir(parents=True, exist_ok=True)
            path, n = folder / f"{self.ask['name']}.mod", 2
            while path.exists():  # never over an older beat
                path, n = folder / f"{self.ask['name']}-{n}.mod", n + 1
            steps.write_mod(path, path.stem, g.lines, g.rows, g.bpm, self.ask["speed"])
        write(self.folder, "grid.json", g.state())
        return {"status": "kept", "song": str(path) if path else None, "result": {"steps": g.state(), "speed": self.ask["speed"], "from_row": self.ask.get("from_row", 0)}}


def alone_at(kind, up):
    """One hit of one sound, to choose by."""
    from .palette import pitched

    x = np.zeros(int(audio.RATE * 2.2))
    audio.add(x, 0.03, 0.5 * pitched(kind, up))
    return x


def text(outcome):
    """The sheet for the composing agent."""
    r = outcome["result"]
    g = Grid.load(r["steps"])
    where = f"Saved as {outcome['song']}: 8 voices, the drums on the first {max(steps.voices_for(g.lines))}, the rest free." if outcome["song"] else \
        f"Made over a song, from its row {r['from_row']}: not written anywhere yet. The cells below are ready to paste into free voices."
    out = [f"BEAT kept, {g.bpm:g} BPM, speed {r['speed']}, a loop of {g.rows // 16} bar(s).", where, "", steps.sheet(g.lines, g.rows)]
    if not outcome["song"]:
        for q in g.lines:
            out += ["", f"{steps.label(q)}: perc.add(tracker, NN, \"{q['kind']}\", {steps.level(q['kind'])}) (kick, snare, hat, cymbal: kit.make)", " / ".join(f"{a:02d} {c}" for a, c in steps.cells(q, 0).items())]
    return "\n".join(out)


def screen(folder):
    seq, outcome = Sequencer(folder), None
    try:
        with Keys() as keys:
            drawn = None
            while outcome is None:
                p = seq.player
                if p.on and time.monotonic() > p.end - 0.02:
                    seq.play(False)
                head = int(p.where() / seq.row) % seq.grid.rows if p.on else None
                if head != drawn or drawn is None:
                    seq.draw(head)
                    drawn = head
                k = keys.get(0.02 if p.on else None)
                if k:
                    outcome, drawn = seq.key(keys, k), None
    except KeyboardInterrupt:
        pass
    finally:
        seq.player.stop()
        for f in ("loop.wav", "backing.wav"):
            (folder / f).unlink(missing_ok=True)
        write(folder, "outcome.json", outcome or {"status": "cancelled", "takes": 1 if seq.grid.lines else 0})
