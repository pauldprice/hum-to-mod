"""The player's screen for singing over a song: pick a section, record a few takes of it, keep the best.
Recording leads in with the song itself and stops at the end of the section."""
import json
import os
import re

import numpy as np

from . import audio
from .listen import HIGHEST, LOWEST, listen, note_name
from .screen import Keys, drawing, music, music_file, options, record, row_seconds, show, write


def bar_of(ask):
    return ask["beat"] * ask.get("bar_beats", 4)


def pieces(ask):
    """The sections to choose from: those asked for, or else the song's own parts; then the whole song."""
    rows, places = len(ask["places"]), ask["places"]
    found = [tuple(s) for s in ask.get("sections") or []]
    if not found:
        starts = [i for i, p in enumerate(places) if i == 0 or p[0] != places[i - 1][0]]
        found = [(a, b, f"Part {i}") for i, (a, b) in enumerate(zip(starts, [*starts[1:], rows]), 1)]
    if (0, rows) not in [s[:2] for s in found]:
        found.append((0, rows, "Whole song"))
    return [{"start": a, "end": b, "name": name, "takes": [], "pick": None} for a, b, name in found]


def understand(folder, ask, section, take, move=None):
    """The notes of one take, on the song's rows. Notes in the half bar before the section are its pickup.
    `move`: put it in the same octave as the takes before it."""
    bar, row = bar_of(ask), row_seconds(ask)
    x, rate = audio.load(folder / f"raw{take['attempt']}.wav")
    zero = json.loads((folder / f"raw{take['attempt']}.json").read_text())["zero"]
    first = max(0, section["start"] - bar)  # a whole bar, so that beats keep their place
    x, zero = x[:, 0], zero - (section["start"] - first) * row
    if section["start"]:  # humming along earlier than that was only practice
        cut = max(0, int((zero + (section["start"] - first - bar // 2 - 0.5) * row) * rate))
        x, zero = x[cut:], zero - cut / rate
    part = ask | {"skip": first, "fix": take["fix"], "places": ask["places"][:section["end"]]}
    result = listen(x, rate, zero, **options(part))
    if not result["notes"]:
        return result
    by = 0 if move is None else move - result["moved_semitones"]
    if by % 12:  # another key was asked for
        by = 0
    result["moved_semitones"] += by
    for n in result["notes"]:
        n["row"], n["end_row"], n["midi"] = n["row"] + first, n["end_row"] + first, n["midi"] + by
        while n["midi"] > HIGHEST:  # one note out of reach must not hold back the rest
            n["midi"] -= 12
        while n["midi"] < LOWEST:
            n["midi"] += 12
        n["note"] = note_name(n["midi"])
        if by:
            n["maybe"] = None
    return result


def together(ask, sections, results):
    """One melody from the chosen takes. A shorter section replaces that stretch of a longer one."""
    chosen = [(s, s["takes"][s["pick"]]) for s in sections if s["pick"] is not None]
    chosen = [(s, t, results[t["attempt"]]) for s, t in chosen if results[t["attempt"]]["notes"]]
    if not chosen:
        return None
    line = []

    def lay(start, end, notes):
        nonlocal line
        line = [n if n["row"] >= end else n | {"end_row": min(n["end_row"], start)} for n in line if not start <= n["row"] < end]
        line = sorted(line + [dict(n) for n in notes], key=lambda n: n["row"])

    for s, _, r in sorted(chosen, key=lambda c: c[0]["start"] - c[0]["end"]):
        lay(s["start"], s["end"], [n for n in r["notes"] if n["row"] >= s["start"]])
    for s, _, r in chosen:
        if early := [n for n in r["notes"] if n["row"] < s["start"]]:
            lay(early[0]["row"], s["start"], early)
    for a, b in zip(line, line[1:]):
        a["end_row"] = min(a["end_row"], b["row"])
    r = max((c[2] for c in chosen), key=lambda r: len(r["notes"]))
    return r | {"notes": line, "slides": ask["slides"], "places": ask["places"], "rows": len(ask["places"]), "pickup": False, "empty_bars_removed": 0,
                "warnings": list(dict.fromkeys(w for c in chosen for w in c[2]["warnings"])),
                "sections": [{"name": s["name"], "start": s["start"], "end": s["end"], "attempt": t["attempt"], "take": s["pick"] + 1, "of": len(s["takes"]),
                              "fix": t["fix"], "tuning_cents": q["tuning_cents"], "lag_ms": q["lag_ms"]} for s, t, q in chosen]}


def window(whole, a, b):
    """The part of the melody between two rows, counted from the first of them."""
    return whole | {"rows": b - a, "notes": [n | {"row": n["row"] - a, "end_row": min(n["end_row"], b) - a} for n in whole["notes"] if a <= n["row"] < b]}


def reread(folder, ask, sections, changes):
    """The chosen takes, read again with other settings."""
    ask, results = ask | changes, {}
    move = None if {"part", "octave", "to_key"} & set(changes) else ask.get("move")
    for s in sections:
        if s["pick"] is not None:
            t = s["takes"][s["pick"]]
            t["fix"] = changes.get("fix", t["fix"])
            results[t["attempt"]] = r = understand(folder, ask, s, t, move)
            move = r.get("moved_semitones", move) if move is None else move
    return together(ask, sections, results)


class Studio:
    def __init__(self, folder):
        self.folder, self.ask = folder, json.loads((folder / "request.json").read_text())
        self.at, self.player, self.error, self.edit = 0, None, "", None
        self.sections, self.results = pieces(self.ask), {}
        if (folder / "sections.json").exists():  # opened again: the earlier takes are still here
            saved = json.loads((folder / "sections.json").read_text())
            self.sections, self.at = saved["sections"], saved["at"]
            self.ask |= saved["ask"]
            for s in self.sections:
                for t in s["takes"]:
                    self.results[t["attempt"]] = json.loads((folder / f"heard{t['attempt']}.json").read_text())

    @property
    def here(self):
        return self.sections[self.at]

    @property
    def take(self):
        return None if self.here["pick"] is None else self.here["takes"][self.here["pick"]]

    def save(self):
        write(self.folder, "sections.json", {"sections": self.sections, "at": self.at,
                                             "ask": {k: self.ask[k] for k in ("slides", "fix", "move") if k in self.ask}})

    def bars(self, a, b):
        bar = bar_of(self.ask)
        return f"bar {a // bar + 1}" if b - a <= bar else f"bars {a // bar + 1}-{-(-b // bar)}"

    # sound

    def quiet(self):
        if self.player and self.player.poll() is None:
            self.player.terminate()
            self.player.wait(2)
        self.player = None

    def sound(self, x):
        self.quiet()
        file = self.folder / "playing.wav"
        audio.save(file, x)
        self.player = audio.play(file)

    def song(self, a, b, name=None):
        """The song between two rows, fading out over its last beat."""
        x = music(self.folder, self.ask | {"skip": a}, name)[:round((b - a) * row_seconds(self.ask) * audio.RATE)].copy()
        fade = min(len(x), int(0.3 * audio.RATE))
        x[len(x) - fade:] *= np.linspace(1, 0, fade)
        return x

    def play(self, a, b):
        """From a bar before to a beat after, with every chosen take in its place."""
        bar, rows = bar_of(self.ask), len(self.ask["places"])
        a, b = max(0, a - bar), min(rows, b + self.ask["beat"])
        whole, song = together(self.ask, self.sections, self.results), self.song(a, b, "backing.wav")
        self.sound(audio.tune(window(whole, a, b), song) if whole else song)

    def own_voice(self):
        n = self.take["attempt"]
        x, zero = audio.load(self.folder / f"raw{n}.wav")[0][:, 0], json.loads((self.folder / f"raw{n}.json").read_text())["zero"]
        x = x[max(0, int((zero - bar_of(self.ask) / 2 * row_seconds(self.ask)) * audio.RATE)):] if self.here["start"] else x[int(zero * audio.RATE):]
        early = bar_of(self.ask) // 2 if self.here["start"] else 0
        y = 0.5 * self.song(self.here["start"] - early, self.here["end"], "backing.wav")
        out = np.zeros(max(len(x), len(y)))
        out[:len(y)] += y
        out[:len(x)] += x * 0.5 / max(float(np.abs(x).max()), 0.02)
        self.sound(out)

    # what the player sees

    def map(self):
        """The song as a line, one or two characters per bar, with the chosen section filled in."""
        bar, rows = bar_of(self.ask), len(self.ask["places"])
        a, b = self.edit or (self.here["start"], self.here["end"])
        wide = 2 if rows // bar <= 36 else 1
        return "".join(("#" if a <= r < b else "-") * wide for r in range(0, rows, bar))

    def draw(self):
        if self.edit:
            a, b = self.edit
            what = "START" if self.side == 0 else "END"
            return show(["", f"NEW SECTION: {self.bars(a, b)}", "", self.map(), "",
                         f"LEFT RIGHT  move the {what} by a bar", f"ENTER       {'then set the end' if self.side == 0 else 'done'}", "ESC         back"])
        lines = ["", f"{self.ask['title']}    {self.map()}", ""]
        wide = max(len(s["name"]) for s in self.sections)
        for i, s in enumerate(self.sections):
            takes = "  ".join(f"[{n}]" if n - 1 == s["pick"] else f" {n} " for n in range(1, len(s["takes"]) + 1))
            lines.append(f"{'>' if i == self.at else ' '} {s['name']:<{wide}}  {self.bars(s['start'], s['end']):<11} "
                         + (f"takes: {takes}" + ("   none used" if s["pick"] is None else "") if s["takes"] else "no takes yet"))
        lines += ["", self.error or f"SPACE  record {self.here['name']}: it leads you in and stops by itself", "L      take after take: it goes round until you stop it", "UP DOWN  choose a section      N  make your own section"]
        if self.here["takes"]:
            lines.append("LEFT RIGHT  choose a take and hear it")
        lines.append("P  hear it     " + ("O  hear your own " + ("guitar" if self.ask.get("plucked") else "voice") + "     " if self.take else "")
                     + ("A  hear everything" if self.results else ""))
        if "guide" in self.ask:
            lines.append(f"G  melody guide while you record: {'ON' if self.ask['guide'] else 'off'}")
        if self.take:
            r = self.results[self.take["attempt"]]
            lines += [f"+ -  FIX  as sung 0 {'#' * self.take['fix']}{'.' * (10 - self.take['fix'])} 10 polished (now {self.take['fix']})     R  slides: {'KEPT' if self.ask['slides'] == 'roll' else 'snapped away'}"]
        lines.append(("ENTER  finished, use the takes in [ ]     " if self.results else "") + "ESC  leave" + (", takes stay saved" if self.results else ""))
        if self.take:
            first = max(0, self.here["start"] - bar_of(self.ask)) if any(n["row"] < self.here["start"] for n in r["notes"]) else self.here["start"]
            lines += ["", f"Take {self.here['pick'] + 1}: I heard {len(r['notes'])} notes", *r["warnings"], *(drawing(window(r, first, self.here["end"])) if r["notes"] else [])]
        try:
            high = os.get_terminal_size().lines
        except OSError:
            high = 40
        show(lines[:max(8, high - 1)] if high else lines)

    # what the keys do

    def listen(self, section, take):
        r = understand(self.folder, self.ask, section, take, self.ask.get("move"))
        if r["notes"]:
            self.ask.setdefault("move", r["moved_semitones"])
        self.results[take["attempt"]] = r
        write(self.folder, f"heard{take['attempt']}.json", r)

    def record(self, keys, around=False):
        s, bar, rows = self.here, bar_of(self.ask), len(self.ask["places"])
        attempt = 1 + max([0, *(int(re.sub(r"\D", "", p.name)) for p in self.folder.glob("raw*.wav"))])
        stop = min(rows, s["end"] + self.ask["beat"])
        ask = self.ask | {"skip": s["start"], "lead": min(s["start"] // bar, 2) * bar, "section": s, "stop": stop, "max_seconds": stop * row_seconds(self.ask) + 0.3}
        if around:
            long = (s["end"] - s["start"] + bar) * row_seconds(self.ask)
            ask["passes"] = max(2, min(12, int(300 / long)))
        got = record(keys, self.folder, ask, attempt)
        if got is None:
            return
        fresh = [{"attempt": attempt + i, "fix": self.ask["fix"]} for i in range(len(got) if around else 1)]
        for i, take in enumerate(fresh, 1):
            show(["", "Listening..." if len(fresh) == 1 else f"Listening to take {i} of {len(fresh)}..."])
            self.listen(s, take)
        if around:
            heard = [t for t in fresh if self.results[t["attempt"]]["notes"]]
            if not heard:
                self.error = "I did not hear any notes, so there is no new take."
                return
            fresh = heard
        s["takes"] += fresh
        s["pick"] = len(s["takes"]) - 1
        if around:
            self.error = f"{len(fresh)} new take{'s' * (len(fresh) > 1)}." + (" LEFT and RIGHT to compare them." if len(s["takes"]) > 1 else "")
        self.save()
        self.play(s["start"], s["end"])

    def shape(self, k):
        """Setting the start and end of a new section."""
        bar, rows = bar_of(self.ask), len(self.ask["places"])
        a, b = self.edit
        if k in ("\x1b[C", "\x1b[D"):
            by = bar if k == "\x1b[C" else -bar
            if self.side == 0:
                a = min(max(0, a + by), (rows - 1) // bar * bar)
                b = max(b, min(rows, a + bar))
            else:
                b = min(rows, max(a + bar, -(-b // bar) * bar + by))
            self.edit = a, b
            at = a if self.side == 0 else max(a, b - bar)
            self.sound(self.song(at, min(rows, at + 2 * bar if self.side == 0 else b)))
        elif k in ("\n", "\r") and self.side == 0:
            self.side = 1
        elif k in ("\n", "\r"):
            self.quiet()
            same = [i for i, s in enumerate(self.sections) if (s["start"], s["end"]) == (a, b)]
            if not same:
                self.sections.append({"start": a, "end": b, "name": "My " + self.bars(a, b), "takes": [], "pick": None})
                same = [len(self.sections) - 1]
            self.at, self.edit = same[0], None
            self.save()
        elif k in ("\x1b", "q"):
            self.quiet()
            self.edit = None

    def key(self, keys, k):
        """Returns the outcome when the player is finished, or None."""
        s, take = self.here, self.take
        if self.edit:
            self.shape(k)
        elif k in ("\x1b[A", "\x1b[B"):
            self.quiet()
            self.at = min(len(self.sections) - 1, max(0, self.at + (1 if k == "\x1b[B" else -1)))
        elif k in ("\x1b[C", "\x1b[D") and s["takes"]:
            n = min(len(s["takes"]), max(0, (0 if s["pick"] is None else s["pick"] + 1) + (1 if k == "\x1b[C" else -1)))
            s["pick"] = n - 1 if n else None
            self.save()
            self.draw()
            self.play(s["start"], s["end"])
        elif k in (" ", "l", "L"):
            self.quiet()
            try:
                self.record(keys, k != " ")
            except RuntimeError as e:
                self.error = str(e)
        elif k in ("p", "P"):
            self.play(s["start"], s["end"])
        elif k in ("a", "A") and (whole := together(self.ask, self.sections, self.results)):
            self.play(whole["notes"][0]["row"], whole["notes"][-1]["end_row"])
        elif k in ("o", "O") and take:
            self.own_voice()
        elif k in ("n", "N"):
            bar = bar_of(self.ask)
            self.edit, self.side = (s["start"] // bar * bar, s["end"]), 0
        elif k in ("g", "G") and "guide" in self.ask:
            self.ask["guide"] = not self.ask["guide"]
        elif k in ("+", "=", "-", "_", "r", "R") and take:
            if k in "rR":
                self.ask["slides"] = "snap" if self.ask["slides"] == "roll" else "roll"
            else:
                self.ask["fix"] = take["fix"] = min(10, max(0, take["fix"] + (1 if k in "+=" else -1)))
                self.listen(s, take)
            self.save()
            self.play(s["start"], s["end"])
        elif k in ("\n", "\r"):
            if whole := together(self.ask, self.sections, self.results):
                return {"status": "kept", "result": whole}
            self.error = "Nothing is chosen yet: record a take first."
        elif k in ("\x1b", "q"):
            if self.leaving:
                return {"status": "cancelled", "takes": len(self.results)}
            self.leaving, self.error = True, "Press ESC again to leave." + (" Your takes stay saved." if self.results else "")
            return None
        self.leaving = False
        return None

    leaving, side = False, 0


def screen(folder):
    studio, outcome = Studio(folder), None
    try:
        with Keys() as keys:
            while outcome is None:
                studio.draw()
                k = keys.get(None)
                studio.error = ""
                outcome = studio.key(keys, k)
    except KeyboardInterrupt:
        pass
    finally:
        studio.quiet()
        (folder / "playing.wav").unlink(missing_ok=True)
        write(folder, "outcome.json", outcome or {"status": "cancelled", "takes": len(studio.results)})
