"""The computer's keys as a piano: which key is which note, and when it is pressed and let go."""
import os
import re
import select
import sys
import time
from collections import namedtuple

from .screen import Keys

# name: a character, or UP, ENTER...; kind: press, repeat, release; when: time.monotonic()
Event = namedtuple("Event", "name kind shift ctrl when")
TRACKER = {k: i for i, k in enumerate("zsxdcvgbhnjm")} | {k: 12 + i for i, k in enumerate(",l.;/")} | {k: 12 + i for i, k in enumerate("q2w3er5t6y7ui9o0p")}
ABLETON = {k: i for i, k in enumerate("awsedftgyhujkolp;'")}
LAYOUTS = {"tracker": TRACKER, "ableton": ABLETON}
SHOWN = {"tracker": "zsxdcvgbhnjmq2w3er5t6y7ui9o0p", "ableton": "awsedftgyhujkolp;'"}  # one key for each note, from C up
BLACK = {1, 3, 6, 8, 10}
SHIFTED = dict(zip('!@#$%^&*()_+{}|:"<>?~', "1234567890-=[]\\;',./`"))  # a US keyboard
NAMED = {13: "ENTER", 9: "TAB", 127: "BACKSPACE", 8: "BACKSPACE", 27: "ESC", 32: " "}
ARROWS = {"A": "UP", "B": "DOWN", "C": "RIGHT", "D": "LEFT"}
KINDS = {"1": "press", "2": "repeat", "3": "release"}


def read(text, when):
    """What the terminal sent, as events. Understands both the plain way and the one that reports letting go."""
    out = []
    for m in re.finditer(r"\x1b\[(\?)?([0-9:;]*)([A-Za-z~])|\x1b|[^\x1b]", text, re.S):
        if m.group(3) is None:
            c = m.group()
            if c in SHIFTED or c.isupper():
                out.append(Event(SHIFTED.get(c, c.lower()), "press", True, False, when))
            else:
                out.append(Event(NAMED.get(ord(c), c), "press", False, False, when))
            continue
        fields = [f.split(":") for f in m.group(2).split(";")]
        if m.group(1) or m.group(3) not in "uABCD":
            continue
        mods = (int(fields[1][0] or 1) if len(fields) > 1 else 1) - 1
        kind = KINDS.get(fields[1][1] if len(fields) > 1 and len(fields[1]) > 1 else "1", "press")
        if m.group(3) != "u":
            name = ARROWS[m.group(3)]
        else:
            code = int(fields[0][0] or 0)
            if not code or 57344 <= code <= 63743:  # shift and the like on their own
                continue
            name = NAMED.get(code) or chr(code)
            name = SHIFTED.get(name, name.lower() if len(name) == 1 else name)
        out.append(Event(name, kind, bool(mods & 1), bool(mods & 4), when))
    return out


class Held:
    """Tells a held key from one pressed again. Desktops repeat a held key in different ways: as "repeat", as another press,
    or as letting go and pressing at the same instant. None of these is a new note."""

    SAME = 0.015  # letting go and pressing again sooner than this is not done by a finger
    REPEAT = 0.7  # the longest wait before a held key starts to repeat

    def __init__(self):
        self.last, self.letting_go, self.seen = {}, {}, {"repeat": 0, "press": 0, "let go and press": 0}

    def sort(self, events, holds=True):
        """The events that count. Letting go is held back for a moment: ask again with [] to get it."""
        out = []
        for e in events:
            out += self.due(e.when)
            before = self.last.get(e.name)
            if e.kind == "release":
                if before is not None:
                    self.letting_go[e.name] = e
                continue
            if e.kind == "press" and e.name in self.letting_go:
                del self.letting_go[e.name]  # due() has let through any that were older
                self.seen["let go and press"] += 1
                e = e._replace(kind="repeat")
            elif e.kind == "press" and before is not None and e.when - before < (self.REPEAT if holds else 0.09):
                self.seen["press"] += 1
                e = e._replace(kind="repeat")
            elif e.kind == "repeat":
                self.seen["repeat"] += 1
            self.last[e.name] = e.when
            out.append(e)
        return out

    def due(self, now):
        """Keys that were really let go."""
        out = [e for e in self.letting_go.values() if now - e.when >= self.SAME]
        for e in out:
            del self.letting_go[e.name]
            self.last.pop(e.name, None)
        return out


class PianoKeys(Keys):
    """Asks the terminal to tell when keys are let go. `holds`: whether it does."""

    def __enter__(self):
        super().__enter__()
        sys.stdout.write("\x1b[>11u\x1b[?u")
        sys.stdout.flush()
        self.holds, self.early, end = False, [], time.monotonic() + 0.4
        while time.monotonic() < end and not self.holds:
            if select.select([self.fd], [], [], 0.05)[0]:
                text = os.read(self.fd, 256).decode(errors="ignore")
                if m := re.search(r"\x1b\[\?(\d+)u", text):
                    self.holds = bool(int(m.group(1)) & 2)
                    text = text.replace(m.group(), "")
                self.early += read(text, time.monotonic())
        return self

    def __exit__(self, *_):
        sys.stdout.write("\x1b[<u")
        super().__exit__()

    def events(self, wait, bell=None):
        """What was typed. Stops waiting early when something arrives at `bell`."""
        found, self.early = self.early, []
        ready = [] if found else select.select([self.fd] + ([bell] if bell is not None else []), [], [], wait)[0]
        if bell in ready:
            os.read(bell, 4096)
        if self.fd in ready:
            now = time.monotonic()
            found = read(os.read(self.fd, 1024).decode(errors="ignore"), now)
        if any(e.ctrl and e.name == "c" for e in found):
            raise KeyboardInterrupt
        return found


def picture(layout, held=(), first="C-2"):
    """The keyboard, with the letters on their piano keys. `held`: steps above the lowest C that sound now."""
    lit = lambda i, c: f"\x1b[7m{c}\x1b[0m" if i in held else c
    low, names, octave = "", "", int(first[-1])
    for i, c in enumerate(SHOWN[layout].upper()):
        if i % 12 not in BLACK:
            low += lit(i, c) + "   "
            names += f"C{octave + i // 12}  " if i % 12 == 0 else "    "
    return [_blacks(layout, lit), low, names]


def _blacks(layout, lit):
    """The black keys, each between its two white ones."""
    line, wide, white = "", 0, -1
    for i, c in enumerate(SHOWN[layout].upper()):
        if i % 12 not in BLACK:
            white += 1
            continue
        at = 4 * white + 2
        line += " " * (at - wide) + lit(i, c)
        wide = at + 1
    return line
