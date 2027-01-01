"""The player's library screen: look through songs, ideas, themes and voices, hear them, and tag, note, star or name them.
It never touches a song file: only what the library says about it."""
import json
import os
import select
import shutil
import tempfile
import textwrap
import threading
import time
from pathlib import Path

import numpy as np

from . import audio, library, song
from .screen import Keys, show, write

SHELVES = ["songs", "ideas", "themes", "voices", "projects", "starred", "everything"]
STAR = "favorite"


def clock(seconds):
    return f"{int(seconds) // 60}:{int(seconds) % 60:02d}"


class Player:
    """Plays song files; making the sound happens beside the screen, so that stays quick."""

    def __init__(self):
        self.folder, self.sounds = tempfile.TemporaryDirectory(), {}
        self.path = self.process = self.error = None
        self.wanted, self.began, self.lock = 0, 0.0, threading.Lock()

    def play(self, path, at=0.0):
        self.stop()
        with self.lock:
            self.path, self.error, self.wanted = str(path), None, self.wanted + 1
        threading.Thread(target=self._start, args=(str(path), at, self.wanted), daemon=True).start()

    def _start(self, path, at, turn):
        try:
            if path not in self.sounds:
                x = song.whole(path, audio.RATE)
                if len(self.sounds) > 4:
                    self.sounds.pop(next(iter(self.sounds)))
                self.sounds[path] = x * 0.8 / max(float(np.abs(x).max()), 1e-6)
            x = self.sounds[path]
            at = min(max(0.0, at), max(0.0, len(x) / audio.RATE - 0.5))
            out = Path(self.folder.name) / f"{turn}.wav"
            audio.save(out, x[int(at * audio.RATE):])
            with self.lock:
                if turn == self.wanted and self.path == path:  # nobody has asked for something else since
                    self.process, self.began = audio.play(out), time.monotonic() - at
        except Exception as error:
            with self.lock:
                if turn == self.wanted:
                    self.path, self.error = None, str(error)

    @property
    def length(self):
        return len(self.sounds[self.path]) / audio.RATE if self.path in self.sounds else 0

    @property
    def at(self):
        """Seconds into the song, or None while it is being made ready."""
        return min(time.monotonic() - self.began, self.length) if self.process else None

    def look(self):
        """Notices the end of a song."""
        with self.lock:
            if self.process and self.process.poll() is not None:
                self.path = self.process = None

    def stop(self):
        with self.lock:
            self.wanted += 1
            if self.process and self.process.poll() is None:
                self.process.terminate()
                self.process.wait(2)
            self.path = self.process = None
        for f in Path(self.folder.name).glob("*.wav"):
            f.unlink(missing_ok=True)

    def close(self):
        self.stop()
        self.folder.cleanup()


class Shelf:
    def __init__(self, ask, player):
        self.player, self.changes = player, []
        self.shelf, self.project, self.words = ask.get("shelf") or "songs", ask.get("project"), ask.get("words") or ""
        self.chosen, self.old, self.page, self.typing, self.sure, self.message = None, 0, None, None, None, ""
        self.read()

    # what is there

    def stamp(self):
        p = library.root() / "INDEX.md"
        return p.stat().st_mtime_ns if p.exists() else 0

    def read(self):
        self.seen = self.stamp()
        self.entries = library.everything()
        self.sift()

    def sift(self):
        """What is on this shelf, with the search and the project taken into account."""
        fits = {e["name"] for e, _ in library.find(self.words.split())} if self.words.strip() else None
        self.list = [e for e in self.entries if (self.shelf == "everything" or self.shelf == "starred" and STAR in e.get("tags", []) or e["kind"] + "s" == self.shelf)
                     and (not self.project or self.project in e.get("projects", {}) or e["name"] == self.project) and (fits is None or e["name"] in fits)]
        self.list.sort(key=lambda e: (list(library.KINDS).index(e["kind"]), e["title"].lower()))
        if self.chosen not in [e["name"] for e in self.list]:
            self.chosen, self.old = self.list[0]["name"] if self.list else None, 0

    @property
    def here(self):
        return next((e for e in self.list if e["name"] == self.chosen), None)

    def file(self, e):
        """The version to hear: the newest, or an older one the player chose with V."""
        if e and e.get("versions"):
            return library.whole(e["versions"][-1 - self.old % len(e["versions"])]["file"])
        return library.current(e) if e else None

    def titles(self, names):
        there = {e["name"]: e["title"] for e in self.entries}
        return ", ".join(there.get(n, n) for n in names)

    # changes to what the library says

    def change(self, how, said):
        """`how` gets the entry fresh from the library: other sessions write there too."""
        with library.alone():
            how(library.get(self.chosen))
        self.changes.append(said)
        self.message = said + "."
        self.read()

    def tag(self, text):
        words = [w for t in text.replace("#", " ").split(",") if (w := library.slug(t))]
        if not words:
            return
        title = self.here["title"]

        def how(e):
            tags = e.get("tags", [])
            for w in words:
                tags = [t for t in tags if t != w] if w in tags else [*tags, w]
            e["tags"] = tags
            library.save(e)

        had = self.here.get("tags", [])
        self.change(how, f"{title}: " + ", ".join(("took off #" if w in had else "tagged #") + w for w in words))

    def star(self):
        on = STAR in self.here.get("tags", [])
        self.tag(STAR)
        self.message = f"{'Took the star off' if on else 'Starred'} {self.here['title'] if self.here else 'it'}."

    def note(self, text):
        self.change(lambda e: library.note(e, text, own=True), f'{self.here["title"]}: noted "{text}"')

    def rename(self, text):
        was = self.here["title"]
        if text != was:
            self.change(lambda e: library.save(e | {"title": text}), f"{was} is now called {text}")

    def finish(self):
        e = self.here
        if e["kind"] != "song" or not library.current(e):
            self.message = "Only a song can be finished."
        elif self.sure != e["name"]:
            self.sure, self.message = e["name"], f"Is {e['title']} finished? F again makes its final files. The song itself stays as it is."
        else:
            show(["", f"Making the final files of {e['title']}..."])
            self.change(library.finish, f"{e['title']} is finished")
            self.sure = None

    # keys

    def step(self, by):
        names = [e["name"] for e in self.list]
        if names:
            self.chosen, self.old = names[min(max(0, names.index(self.chosen) + by), len(names) - 1)], 0

    def hear(self):
        path = self.file(self.here)
        if self.player.path and self.player.path == str(path):
            self.player.stop()
        elif not path or not path.exists():
            self.message = "There is nothing to play here."
        else:
            self.player.play(path)

    def handle(self, k):
        """Returns True when the player is done."""
        if k != "f":
            self.sure = None
        self.message = ""
        if k in ("\x1b[A", "\x1b[B"):
            by = 1 if k.endswith("B") else -1
            if self.page is not None:
                self.page = max(0, self.page + by)
            else:
                self.step(by)
        elif k in ("\x1b[5~", "\x1b[6~"):
            by = 10 if k.startswith("\x1b[6") else -10
            if self.page is not None:
                self.page = max(0, self.page + by)
            else:
                self.step(by)
        elif k in ("\x1b[1;2C", "\x1b[1;2D", ".", ","):
            if self.player.at is not None:
                self.player.play(self.player.path, self.player.at + (10 if k in ("\x1b[1;2C", ".") else -10))
        elif k in ("\x1b[C", "\x1b[D", "\t"):
            self.shelf = SHELVES[(SHELVES.index(self.shelf) + (-1 if k == "\x1b[D" else 1)) % len(SHELVES)]
            self.page = None
            self.sift()
        elif k == "\x1b":
            if self.page is not None:
                self.page = None
            elif self.words:
                self.words = ""
                self.sift()
            else:
                return True
        elif k == "/":
            self.typing, self.page = ["search", self.words], None
        elif k.lower() == "p":
            projects = [None] + [e["name"] for e in self.entries if e["kind"] == "project"]
            self.project = projects[(projects.index(self.project) + 1) % len(projects)] if self.project in projects else None
            self.sift()
        elif not self.here:
            self.message = "Nothing is chosen."
        elif k == " ":
            self.hear()
        elif k in ("\r", "\n"):
            self.page = 0 if self.page is None else None
        elif k.lower() == "v":
            if len(self.here.get("versions", [])) < 2:
                self.message = "There is only one version."
            else:
                self.old = (self.old + 1) % len(self.here["versions"])
                if self.player.path:
                    self.player.play(self.file(self.here))
        elif k == "*" or k.lower() == "s":
            self.star()
        elif k.lower() == "t":
            self.typing = ["tag", ""]
        elif k.lower() == "n":
            self.typing = ["note", ""]
        elif k.lower() == "r":
            self.typing = ["name", self.here["title"]]
        elif k.lower() == "f":
            self.finish()
        return False

    def typed(self, text):
        """Letters for the line being typed. Pasted or dictated text may come all at once."""
        what, line = self.typing
        done = text.endswith(("\r", "\n"))
        if text.startswith("\x1b"):
            self.typing = None if text == "\x1b" else self.typing
            if text == "\x1b" and what == "search":
                self.words = ""
                self.sift()
            return
        for c in text.rstrip("\r\n"):
            if c in "\x7f\b":
                line = line[:-1]
            elif c == "\x15":
                line = ""
            elif c in "\r\n\t":
                line += " "
            elif c.isprintable():
                line += c
        self.typing = [what, line]
        if what == "search":
            self.words = line
            self.sift()
        if done:
            self.typing = None
            line = line.strip()
            if line and what != "search":
                {"tag": self.tag, "note": self.note, "name": self.rename}[what](line)

    # the picture

    def row(self, e, wide):
        playing = self.player.path and str(self.file(e) if e["name"] == self.chosen else library.current(e)) == self.player.path
        facts = [f"{e['bpm']:g} BPM" if e.get("bpm") else "", clock(e["seconds"]) if e.get("seconds") else "", e.get("key", "")]
        kind = e["kind"] if self.shelf in ("everything", "starred") else e.get("type") or (e.get("stage") if e["kind"] != "idea" else "") or (f"for {e['character']}" if e.get("character") else "")
        where = ", ".join(self.titles([p]) + (f": {r.split(':', 1)[-1]}" if r else "") for p, r in e.get("projects", {}).items())
        text = f"{'>' if e['name'] == self.chosen else ' '}{'♪' if playing else ' '}{'*' if STAR in e.get('tags', []) else ' '} {e['title'][:26]:27}{kind[:12]:13}{facts[0]:>10} {facts[1]:>5}  {facts[2]:4} {where}"[:wide]
        return f"\x1b[7m{text:<{wide}}\x1b[0m" if e["name"] == self.chosen else text

    def about(self, e, wide):
        """A few lines about the chosen one."""
        out = []
        if tags := [t for t in e.get("tags", []) if t != STAR]:
            out.append("Tags: " + " ".join("#" + t for t in tags))
        if n := len(e.get("versions", [])):
            v = e["versions"][-1 - self.old % n]
            out.append(f"Version {n - self.old % n} of {n}" + (" (newest)" if not self.old else "") + (f": {v['note']}" if v["note"] else ""))
        if e.get("wanted"):
            out.append("Wanted: " + ", ".join(e["wanted"]))
        said = [s for s in library.notes(e).split("\n") if s.startswith("**")]
        out += [s.replace("**", "") for s in reversed(said[-2:])]
        return [textwrap.shorten(s, wide, placeholder=" ...") for s in out]

    def draw(self):
        size = shutil.get_terminal_size((110, 40))
        wide, high = min(size.columns - 4, 120), size.lines - 1
        top = ["MUSIC LIBRARY   " + "  ".join(f"\x1b[7m {s} \x1b[0m" if s == self.shelf else s for s in SHELVES)]
        narrowed = ([f"only {self.titles([self.project])}"] if self.project else []) + ([f'with "{self.words}"'] if self.words and not self.typing else [])
        top.append(f"{len(self.list)} here" + (": " + ", ".join(narrowed) if narrowed else ""))
        p = self.player
        title = next((e["title"] for e in self.entries if p.path and any(str(library.whole(v["file"])) == p.path for v in e.get("versions", [])) or p.path and str(library.current(e)) == p.path), "")
        now = f"♪ {title}   " + ("getting it ready..." if p.at is None else f"{clock(p.at)} of {clock(p.length)}  [" + "#" * int(p.at / max(p.length, 0.1) * 30) + "-" * (30 - int(p.at / max(p.length, 0.1) * 30)) + "]") if p.path else ""
        if p.error:
            self.message, p.error = f"It could not be played: {p.error}", None
        ask = {"search": "Search for: ", "tag": "Tag (one it has already is taken off; commas between several): ", "note": "Your note: ", "name": "New name: "}
        foot = [now, (ask[self.typing[0]] + self.typing[1] + "_   (ENTER ok, ESC never mind)") if self.typing else self.message]
        foot = [s if len(s) <= wide else "..." + s[-(wide - 3):] for s in foot]
        if self.page is not None and self.here:
            text = [q for s in library.show(self.here, False).split("\n") for q in (textwrap.wrap(s.replace("**", ""), wide) or [""])]
            room = max(3, high - 6)
            self.page = min(self.page, max(0, len(text) - room))
            return show([top[0], "", *text[self.page:self.page + room], "", *foot, "UP DOWN  read on     SPACE  play     ENTER or ESC  back to the list"])
        keys = ["UP DOWN  choose     SPACE  play, stop     , .  10 seconds back, on     V  older versions     ENTER  all about it",
                "LEFT RIGHT  other shelves     /  search     P  one project     ESC  leave",
                "S  star     T  tag     N  note     R  rename     F  finished"]
        about = self.about(self.here, wide) if self.here else []
        room = max(3, high - len(top) - len(about) - len(foot) - len(keys) - 4)
        at = [e["name"] for e in self.list].index(self.chosen) if self.here else 0
        first = max(0, min(at - room // 2, len(self.list) - room))
        rows = [self.row(e, wide) for e in self.list[first:first + room]] or ["Nothing here."]
        show([*top, "", *rows, "", *about, "", *foot, *[k[:wide] for k in keys]])


def screen(folder):
    ask, player, board = json.loads((folder / "request.json").read_text()), Player(), None
    try:
        board = Shelf(ask, player)
        with Keys() as keys:
            done, drawn = False, None
            while not done:
                player.look()
                if board.stamp() != board.seen:  # another session changed something
                    board.read()
                    drawn = None
                state = player.path, None if player.at is None else int(player.at), player.error
                if state != drawn:
                    board.draw()
                    drawn = state
                if board.typing:
                    if select.select([keys.fd], [], [], 0.2)[0]:
                        board.typed(os.read(keys.fd, 65536).decode(errors="ignore"))
                        drawn = None
                elif k := keys.get(0.2):
                    try:
                        done = board.handle(k)
                    except (LookupError, ValueError, OSError) as error:
                        board.message = str(error).strip("'\"")
                    drawn = None
    except KeyboardInterrupt:
        pass
    finally:
        player.close()
        write(folder, "outcome.json", {"status": "kept", "result": {"changes": board.changes if board else []}})
