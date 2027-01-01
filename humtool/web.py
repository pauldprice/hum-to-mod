"""The web page: `hum web` serves it on this computer only. Everything is done by the same code as the commands; the page is buttons and pictures.

The page and the agent talk through takes/web/talk.jsonl. What the player types (with the song and the stretch they have marked) and what they keep is
added there; `hum web listen` prints each new line for the agent, `hum web say` answers, `hum web show` opens a song on the page."""
import collections
import hashlib
import json
import os
import queue
import re
import subprocess
import sys
import tempfile
import threading
import time
import urllib.request
from datetime import date, datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

import numpy as np

from . import audio, idea_screen, library, noodle, song
from .listen import note_name

HOME = Path(__file__).resolve().parent.parent
PAGE = Path(__file__).with_name("page")
TYPES = {".html": "text/html; charset=utf-8", ".js": "text/javascript; charset=utf-8", ".css": "text/css; charset=utf-8", ".svg": "image/svg+xml"}
PORT = 4864  # H U M on a phone, and a 4 for the beat
STAR = "favorite"


class Wrong(Exception):
    """Something the player can be told in plain words."""


def takes():
    return Path(os.environ.get("HUM_TAKES") or HOME / "takes")


# --- the line between the page and the agent ---

def desk():
    d = takes() / "web"
    d.mkdir(parents=True, exist_ok=True)
    return d


def talk():
    p = desk() / "talk.jsonl"
    return [json.loads(q) for q in p.read_text().splitlines() if q.strip()] if p.exists() else []


def add_talk(who, text, **more):
    line = {"who": who, "text": text, "when": datetime.now().isoformat(timespec="seconds")} | {k: v for k, v in more.items() if v}
    with open(desk() / "talk.jsonl", "a") as f:
        f.write(json.dumps(line, ensure_ascii=False) + "\n")
    return line


def listening():
    p = desk() / "listening"
    return p.exists() and time.time() - p.stat().st_mtime < 12


# --- songs ---

def find(ref):
    """The file behind a reference from the page: lib:NAME:VERSION (1 is the oldest, 0 the newest) or idea:SET:NUMBER. Never a path."""
    kind, name, n = (ref.split(":") + ["", ""])[:3]
    if not n.isdigit():
        raise Wrong("I don't know that song.")
    if kind == "lib":
        try:
            e = library.get(name)
        except LookupError as error:
            raise Wrong(str(error).strip("'\"")) from None
        if e["name"] != name:
            raise Wrong("I don't know that song.")
        there = e.get("versions", [])
        if int(n) > len(there):
            raise Wrong(f"{e['title']} has no version {n}.")
        path = library.whole(there[int(n) - 1]["file"]) if int(n) else library.current(e)
        if not path or not path.exists():
            raise Wrong(f"{e['title']} has nothing to play yet.")
        return path, e["title"], e
    if kind == "idea":
        path = idea_set(name) / f"{int(n)}.mod"
        if path.exists():
            return path, f"Idea {n}", None
    raise Wrong("I don't know that song.")


def idea_set(name):
    folder = takes() / Path(name).name
    if not folder.name.endswith("-ideas") or not (folder / "ideas.json").exists():
        raise Wrong("There are no such ideas.")
    return folder


def picture(path):
    """Everything the page draws: each voice's notes as [start, seconds, pitch, sample, loudness], and where the parts and moods are."""
    data, (rows, seconds) = Path(path).read_bytes(), song.timeline(path)
    names = [data[20 + 30 * i:42 + 30 * i].split(b"\0")[0].decode("latin-1").strip() for i in range(31)]
    size = [2 * int.from_bytes(data[42 + 30 * i:44 + 30 * i]) for i in range(31)]
    usual = [data[45 + 30 * i] for i in range(31)]
    rings = [int.from_bytes(data[48 + 30 * i:50 + 30 * i]) > 1 for i in range(31)]
    out = []
    for v in range(1, song.voices(data) + 1):
        notes, sample, on = [], 0, None
        for _, pattern, row, at, *_ in rows:
            c = song.cell(data, pattern, v, row)
            period, number, effect, value = (c[0] & 15) << 8 | c[1], (c[0] & 240) | c[2] >> 4, c[2] & 15, c[3]
            sample = number or sample
            if on and (period or effect == 12 and not value):
                on[1] = min(on[1], at - on[0])
                on = None
            if period and 0 < sample <= 31 and size[sample - 1] > 2:
                long = seconds - at if rings[sample - 1] else size[sample - 1] * period / 3546895
                on = [at, min(long, seconds - at), round(48 + 12 * np.log2(856 / period)), sample, value if effect == 12 else usual[sample - 1]]
                notes.append(on)
        used = collections.Counter()
        for n in notes:
            used[names[n[3] - 1] or f"sample {n[3]}"] += n[1]
        out.append({"voice": v, "sounds": [k for k, _ in used.most_common(3)], "notes": [[round(a, 3), round(max(0.03, b), 3), p, s, loud] for a, b, p, s, loud in notes]})
    parts = [{"at": round(r[3], 3), "position": r[0], "pattern": r[1]} for i, r in enumerate(rows) if not i or rows[i - 1][0] != r[0]]
    found = song.triggers(path)
    return {"seconds": round(seconds, 3), "bpm": rows[0][5] * 24 / (rows[0][4] * 4), "voices": out, "parts": parts, "sounds": names, "moods": found["moods"],
            "hits": [h | {"name": song.HITS.get(h["hit"], f"hit {h['hit']}")} for h in found["hits"]], "rows": [[round(r[3], 3), r[0], r[1], r[2]] for r in rows[::4]]}


class Sounds:
    """Songs as sound files, made once and kept while the page is open."""

    def __init__(self):
        self.folder, self.lock, self.busy = tempfile.TemporaryDirectory(prefix="hum-web-"), threading.Lock(), {}

    def wav(self, path, mute=()):
        name = hashlib.md5(Path(path).read_bytes() + repr(sorted(mute)).encode()).hexdigest() + ".wav"
        with self.lock:
            mine = self.busy.setdefault(name, threading.Lock())
        with mine:
            out = Path(self.folder.name) / name
            if not out.exists():
                made = out.with_suffix(".tmp.wav")
                r = subprocess.run(["smpltrckr", "render", str(path), "-o", str(made), "--rate", "44100", *(["--mute", ",".join(map(str, sorted(mute)))] if mute else [])], capture_output=True, text=True)
                if r.returncode:
                    raise Wrong(f"smpltrckr could not play it: {r.stderr.strip()[:200]}")
                made.replace(out)
                for old in sorted(Path(self.folder.name).glob("*.wav"), key=lambda p: p.stat().st_mtime)[:-16]:
                    old.unlink(missing_ok=True)
            return out


# --- noodling ---

Key = collections.namedtuple("Key", "kind name when shift ctrl", defaults=(False, False))


class Noodling:
    """The noodle screen without a screen: the page presses its keys and draws what it knows."""

    def __init__(self, tell):
        self.tell, self.board, self.lock, self.thinking, self.open = tell, None, threading.RLock(), "", False

    def start(self, again=None, over=None):
        from . import jam, keyboard, noodle_screen
        from .cli import claim
        from .midi import Keyboard
        from .synth import Engine

        keyboard.show = noodle_screen.show = lambda *_: None  # nothing goes to the terminal
        with self.lock:
            if self.board and not over:
                return
            if self.board:
                if self.board.mode == "recording":
                    raise Wrong("Stop recording first.")
                self.close()
            if again:
                folder = takes() / Path(again).name
                if not any((folder / f).exists() for f in ("noodle.json", "jam.json")):
                    raise Wrong("That noodle is gone.")
            elif over:
                path, title, e = find(str(over["ref"]))
                mute = [int(v) for v in over.get("mute") or []]
                folder = claim(takes() / (datetime.now().strftime("%Y%m%d-%H%M%S") + "-" + (library.slug(title)[:30] or "song") + "-jam"))
                try:
                    jam.prepare(folder, path, title, over["from"], over.get("to"), str(over.get("name") or "this bit")[:40], mute, over.get("source") if over.get("source") in ("keys", "guitar", "voice") else "keys")
                    ask = json.loads((folder / "request.json").read_text())
                    (folder / "request.json").write_text(json.dumps(ask | {"entry": e["name"] if e else None, "ref": str(over["ref"])}, indent=1))
                except ValueError as error:
                    for f in folder.iterdir():
                        f.unlink()
                    folder.rmdir()
                    raise Wrong(str(error)) from None
            else:
                folder = claim(takes() / (datetime.now().strftime("%Y%m%d-%H%M%S") + "-noodle"))
                (folder / "request.json").write_text(json.dumps({"kind": "noodle", "name": "noodle", "bpm": 100, "fixed_bpm": None, "speed": 6, "beat": 4, "bars": 4, "sound": None, "with": "keys", "title": "Noodle"}, indent=1))
            board = (jam.Jam if (folder / "lead.wav").exists() else noodle_screen.Noodle)(folder)
            board.think = self._think
            board.engine, board.holds = Engine(), True
            board.prepare()
            board.keyboard = Keyboard(board.midi)
            self.board, self.open = board, True
        threading.Thread(target=self._watch, args=(board,), daemon=True).start()

    def _think(self, what):
        self.thinking = what
        self.tell("noodle", self.state(locked=True))

    def _watch(self, board):
        last = None
        while self.board is board:
            with self.lock:
                if self.board is not board:
                    return
                board.struck()
                if board.mode == "recording" and (time.monotonic() - board.began > 900 or hasattr(board, "over_now") and board.over_now()):
                    self._do("stop", {})
                s = self.state(locked=True)
            key = json.dumps({k: v for k, v in s.items() if k not in ("tune",)})
            if key != last:
                self.tell("noodle", s)
                last = key
            time.sleep(0.05 if board.mode == "recording" else 0.15)

    def state(self, locked=False):
        b = self.board
        if not b:
            return {"open": False, "earlier": earlier()}
        t, out = b.tune, {"open": True, "folder": b.folder.name, "mode": b.mode, "source": b.source, "message": b.message, "thinking": self.thinking, "sound": b.instrument.name, "sounds": [s.name for s in b.sounds],
                          "midi": b.keyboard.name if b.keyboard else None, "takes": len(b.used), "octave": b.octave, "down": sorted(set(b.held.values()) | b.down | b.ringing)}
        if hasattr(b, "all"):
            out["jam"] = {"title": b.ask["title"], "section": b.ask["section"], "bars": round(b.length / 16, 2), "ref": b.ask.get("ref"), "from": b.ask["from"], "to": b.ask["to"], "rounds": len(b.all), "free": b.free, "tunes": [t["label"] for t in b.tunes]}
            if b.mode == "recording":
                out["jam"]["round"], out["jam"]["through"] = (lambda k, x: (k, round(x, 3)))(*b.place())
        if b.mode == "recording":
            out |= {"seconds": round(time.monotonic() - b.began, 1), "heard": len(b.played) + len(b.playing), "level": round(float(np.max(b.rec.level)), 3) if b.rec else None}
        if t:
            out["tune"] = {"bpm": round(t["bpm"]), "rows": t["rows"], "bar": t.get("bar", 16), "times": t["times"], "which": b.which, "of": len(b.tunes), "slows": bool(noodle.slowings(t)), "straight": b.straight, "spot": b.spot,
                           "notes": [[n["row"], n["end_row"], n["midi"], n["sure"] < 1, n["spot"]] for n in noodle.notes_of(t)],
                           "spots": {str(i): {"beat": t["spots"][i]["row"] / 4 + 1, "pick": t["spots"][i]["pick"], "unsure": bool(t["spots"][i]["unsure"] and not t["spots"][i].get("settled")),
                                              "ways": [" ".join(map(note_name, w)) for w in [t["spots"][i]["pitches"], *t["spots"][i]["others"]]]} for i in b.doubtful}}
        return out

    def do(self, what, ask):
        if what == "open":
            self.start(ask.get("again"), ask.get("over") if isinstance(ask.get("over"), dict) else None)
            return self.state()
        if not self.board:
            raise Wrong("Open the noodle first.")
        with self.lock:
            try:
                got = self._do(what, ask)
            finally:
                self.thinking = ""
        return got or self.state()

    def _do(self, what, ask):
        b, now = self.board, time.monotonic()
        if not b:
            raise Wrong("That noodle is closed already.")
        press = lambda name, **more: b.handle(Key("press", name, now, **more))
        if what == "key":  # the computer's own keys, as a piano
            from .typing_keys import LAYOUTS

            if str(ask.get("key")) in LAYOUTS[b.layout]:
                b.handle(Key("press" if ask.get("down") else "release", ask["key"], now, bool(ask.get("shift"))))
        elif what == "record" and b.mode != "recording":
            b.record()
        elif what == "stop":
            if b.mode == "recording":
                b.finish_recording(now)
            else:
                b.stop()
        elif what == "drop" and b.mode == "recording":
            b.finish_recording(now, keep=False)
        elif b.mode == "recording":
            raise Wrong("Stop recording first.")
        elif what == "hear":
            b.hear()
        elif what == "own":
            b.hear_own()
        elif what == "source" and ask.get("source") in ("keys", "guitar", "voice"):
            b.source = ask["source"]
        elif what == "octave":
            press("]" if ask.get("by", 1) > 0 else "[")
        elif what == "sound" and ask.get("name") in [s.name for s in b.sounds]:
            b.sound = [s.name for s in b.sounds].index(ask["name"])
            b.engine.hush()
            b.prepare()
            if b.mode == "listening":
                b.hear()
        elif what == "which" and 0 <= int(ask["which"]) < len(b.tunes):
            b.which, b.spot = int(ask["which"]), None
            b.save()
            b.hear()
        elif what == "bpm" and b.tune and not hasattr(b, "all"):
            b.tune["bpm"] = float(min(200, max(40, round(float(ask["bpm"])))))
            b.save()
            b.hear()
        elif what == "other" and len(b.tunes) > 1:
            press("RIGHT", shift=True)
        elif what == "straight":
            press("1")
        elif what == "pick" and b.tune:
            spot, way = int(ask["spot"]), int(ask["way"])
            if spot not in b.doubtful or not 0 <= way <= len(b.tune["spots"][spot]["others"]):
                raise Wrong("That spot is gone.")
            s = b.tune["spots"][spot]
            b.spot, s["pick"], s["settled"] = spot, way, True
            b.save()
            b.hear(max(0, s["row"] - 8))
        elif what == "keep" and b.tune:
            return self._keep(ask)
        elif what == "close":
            return self.close()
        return None

    def _keep(self, ask):
        b = self.board
        if hasattr(b, "all"):
            return self._keep_jam(ask)
        title = free(" ".join(str(ask.get("title") or "").split())[:60] or f"Noodle {datetime.now():%b %-d %H:%M}")
        b.ask["name"] = library.slug(title) or "noodle"
        out = b.finish()
        (b.folder / "outcome.json").write_text(json.dumps(out))
        with library.alone():
            e = library.add("idea", title, tags=["noodle"])
            library.add_version(e, out["song"], "As played in noodle mode, tidied.")
            library.save(e)
            file_under(e, ask.get("project"))
        unsure = [s for s in out["result"]["noodle"]["spots"] if not s["settled"]]
        self.close()
        add_talk("event", f'kept the noodle "{title}"', ref=f"lib:{e['name']}:0", file=out["song"], take=b.folder.name, unsure=[f"row {s['row']}: {s['notes']}" for s in unsure])
        return {"kept": e["name"], "open": False}

    def _keep_jam(self, ask):
        """The part goes into the song, as its next version; over an idea that is not in the library, as a new song there."""
        b, replace = self.board, [int(v) for v in ask.get("replace") or []]
        self._think("Putting it in the song...")
        where = b.ask["section"]
        try:
            path, out = b.into_song(f"{library.slug(b.ask['title'])[:40] or 'song'}-with-{b.source}", replace)
        except ValueError as error:
            raise Wrong(str(error)) from None
        (b.folder / "outcome.json").write_text(json.dumps(out))
        said = f"The player's own part on {out['result']['sounds'][0]['name']} over {where}" + (f", in place of track {', '.join(map(str, replace))}" if replace else "") + "."
        with library.alone():
            if b.ask.get("entry") and ask.get("copy"):
                first = library.get(b.ask["entry"])
                e = library.duplicate(first, b.ask["over"], free(f"{first['title']} copy"))
                file_under(e, ask.get("project"))
            elif b.ask.get("entry"):
                e = library.get(b.ask["entry"])
                if not e.get("versions"):  # an idea kept as a clip: the clip is where it began
                    library.add_version(e, library.current(e), "As it was kept.")
            else:
                e = library.add("song", free(f"{b.ask['title']} {datetime.now():%b %-d}"), tags=["noodle"])
                library.add_version(e, b.ask["over"], "Before the player's part.")
                file_under(e, ask.get("project"))
            library.add_version(e, path, said)
            library.save(e)
        unsure = [s for s in out["result"]["noodle"]["spots"] if not s["settled"]]
        self.close()
        add_talk("event", f'played a part over "{where}" of {e["title"]} and kept it', ref=f"lib:{e['name']}:0", file=library.short(path), take=b.folder.name, replaced=replace, unsure=[f"row {s['row']}: {s['notes']}" for s in unsure])
        return {"kept": e["name"], "open": False, "jam": True}

    def close(self):
        with self.lock:
            b, self.board, self.open = self.board, None, False
            if b:
                b.stop()
                for q in (b.rec and b.rec.stop, b.keyboard and b.keyboard.close, b.engine and b.engine.close):
                    if q:
                        q()
                if not b.used:  # nothing was ever played: leave no empty folder behind
                    for f in [*b.folder.glob("*.json"), *(b.folder / n for n in ("song.wav", "lead.wav", "track.wav"))]:
                        f.unlink(missing_ok=True)
                    b.folder.rmdir() if not any(b.folder.iterdir()) else None
        return {"open": False, "earlier": earlier()}


def title(folder):
    return json.loads((folder / "request.json").read_text())["title"]


def earlier():
    """Noodles from before, newest first."""
    found = sorted([*takes().glob("*/noodle.json"), *takes().glob("*/jam.json")], key=lambda p: p.parent.name, reverse=True)[:12]
    return [{"take": p.parent.name, "when": f"{p.parent.name[6:8]}/{p.parent.name[4:6]} {p.parent.name[9:11]}:{p.parent.name[11:13]}" + (f", {title(p.parent)}" if p.name == "jam.json" else "")} for p in found if (q := json.loads(p.read_text())).get("notes") or q.get("rounds")]


def file_under(e, project):
    """Puts a new entry into the project that is picked on the page, if one is."""
    if project:
        library.join(e, str(project))
        library.save(e)


def free(title):
    """The title, with a number if the library has it already."""
    there, n, new = {e["name"] for e in library.everything()} | {library.slug(e["title"]) for e in library.everything()}, 2, title
    while library.slug(new) in there:
        new, n = f"{title} {n}", n + 1
    return new


# --- the server ---

class Studio:
    def __init__(self):
        self.pages, self.lock, self.sounds, self.making = [], threading.Lock(), Sounds(), False
        self.noodle = Noodling(self.tell)
        threading.Thread(target=self._watch, daemon=True).start()

    def tell(self, kind, what):
        with self.lock:
            for q in self.pages:
                if q.qsize() < 200:
                    q.put((kind, what))

    def _watch(self):
        """Tells the page when the library or the talk changed, whoever changed it."""
        def stamp():
            return max((p.stat().st_mtime_ns for p in library.root().glob("*s/*/*.*") if p.suffix in (".json", ".md")), default=0), len(list(library.root().glob("*s/*")))

        seen, lines, there = stamp(), len(talk()), listening()
        while True:
            time.sleep(0.7)
            try:
                if (new := stamp()) != seen:
                    seen = new
                    self.tell("library", None)
                said = talk()
                for q in said[lines:]:
                    self.tell("show" if q["who"] == "show" else "talk", q)
                lines = len(said)
                if (now := listening()) != there:
                    there = now
                    self.tell("listening", now)
            except (OSError, ValueError):  # a file being written right now: next time
                continue

    # what the page can ask

    def library(self):
        keep = ("name", "title", "kind", "stage", "key", "bpm", "seconds", "tags", "character", "changed", "made")
        out = []
        for e in library.everything():
            out.append({k: e[k] for k in keep if k in e} | {"star": STAR in e.get("tags", []), "projects": list(e.get("projects", {}).items()), "versions": len(e.get("versions", [])), "plays": library.current(e) is not None})
        return sorted(out, key=lambda e: (e.get("changed", ""), e["title"]), reverse=True)

    def song(self, ref):
        path, title, e = find(ref)
        out = picture(path) | {"ref": ref, "title": title, "file": library.short(path), "sections": library.parts(e, path)}
        if e:
            out |= {"entry": e["name"], "kind": e["kind"], "stage": e.get("stage"), "key": e.get("key"), "star": STAR in e.get("tags", []), "projects": e.get("projects", {}), "notes": library.notes(e).split("\n", 1)[-1].strip(),
                    "versions": [{"n": i, "file": Path(v["file"]).name, "note": v.get("note", ""), "added": v.get("added")} for i, v in enumerate(e.get("versions", []), 1)]}
            out["version"] = int(ref.split(":")[2]) or len(out["versions"])
        return out

    def ideas(self, name=None):
        sets = sorted((p.parent.name for p in takes().glob("*-ideas/ideas.json")), reverse=True)[:30]
        out = {"sets": [{"name": s, "words": json.loads((takes() / s / "request.json").read_text()).get("words", "")} for s in sets], "making": self.making, "ideas": []}
        if name or sets:
            folder = idea_set(name or sets[0])
            likes, said, kept = {q["idea"]: q["like"] for q in idea_screen.taste()}, idea_screen.comments(folder), idea_screen._there(folder, "kept.json")
            out |= {"set": folder.name, "ideas": [{"n": n, "ref": f"idea:{folder.name}:{n}", "text": idea_screen.ideas.text(i, n).split("\n")[0][2:].strip(), "like": likes.get(f"{folder.name}/{n}", 0),
                                                   "said": [q["text"] for q in said.get(str(n), [])], "kept": kept.get(str(n))} for n, i in enumerate(idea_screen.read(folder), 1)]}
        return out

    def make_ideas(self, words, style):
        words = " ".join(words.split())[:200]
        if not words:
            raise Wrong("Give me a few words first, like: rainy night, hopeful.")
        with self.lock:
            if self.making:
                raise Wrong("I'm still writing the last ones.")
            self.making = True

        def work():
            try:
                r = subprocess.run([sys.executable, "-m", "humtool", "ideas", "--no-screen", "--style", style if style in ("hit", "level", "both") else "hit", "--", words], capture_output=True, text=True, cwd=HOME)
                found = re.search(r"^IDEAS (\S+)", r.stdout, re.M)
                odd = re.search(r"^Words it does not know[^:]*: (.*)", r.stdout, re.M)
                self.making = False
                self.tell("ideas", {"set": found[1]} if found else {"error": (r.stderr.strip().splitlines() or ["That went wrong."])[-1]})
                if found:
                    add_talk("event", f'made ideas from "{words}"', take=found[1], unknown=odd[1] if odd else None)
            finally:
                self.making = False

        threading.Thread(target=work, daemon=True).start()

    def idea(self, ask):
        folder, n, what = idea_set(str(ask["set"])), int(ask["n"]), ask["do"]
        if not 1 <= n <= len(idea_screen.read(folder)):
            raise Wrong("There is no such idea.")
        if what == "like":
            idea_screen.judge(folder, n, max(-1, min(1, int(ask["like"]))))
        elif what == "comment" and ask["text"].strip():
            idea_screen.comment(folder, n, ask["text"].strip()[:2000], str(ask.get("where") or ""))
            add_talk("event", f'wrote about idea {n}: "{ask["text"].strip()}"', take=folder.name)
        elif what == "keep":
            if str(n) in idea_screen._there(folder, "kept.json"):
                raise Wrong("That one is in the library already.")
            with library.alone():
                title = idea_screen.keep(folder, n)
                file_under(library.get(library.slug(title)), ask.get("project"))
            add_talk("event", f'kept idea {n} as "{title}"', take=folder.name)
        elif what == "whole":
            words = json.loads((folder / "request.json").read_text()).get("words", "Idea")
            title = free((words[:40].strip().capitalize() or "Idea") + " (whole song)")
            told = idea_screen.whole_song(folder, n, title=title)
            path = re.search(r"^SONG (.*)$", told, re.M)[1]
            with library.alone():
                e = library.add("song", title, tags=["idea-mode"])
                library.add_version(e, path, f"Idea {n} of {folder.name} as a whole song.")
                library.save(e)
                file_under(e, ask.get("project"))
            add_talk("event", f'made idea {n} into the song "{title}"', ref=f"lib:{e['name']}:0", file=path)
            return {"made": e["name"]}
        return self.ideas(folder.name)

    def change(self, ask):
        with library.alone():
            try:
                e = library.get(str(ask["name"]))
            except LookupError as error:
                raise Wrong(str(error)) from None
            what, text = ask["do"], " ".join(str(ask.get("text", "")).split())[:2000]
            if what == "star":
                tags = e.setdefault("tags", [])
                tags.remove(STAR) if STAR in tags else tags.append(STAR)
                library.save(e)
            elif what == "note" and text:
                library.note(e, text + (f" ({ask['where']})" if ask.get("where") else ""), own=True)
                add_talk("event", f'noted on {e["title"]}: "{text}"', ref=f"lib:{e['name']}:0")
            elif what == "copy":
                new = library.duplicate(e, find(str(ask["ref"]))[0], free(f"{e['title']} copy"))
                file_under(new, ask.get("project"))
                add_talk("event", f"made a copy of {e['title']} to play with", ref=f"lib:{new['name']}:0")
                self.tell("library", None)
                return {"name": new["name"]}
            elif what == "sections":
                path, new = find(str(ask["ref"]))[0], [[int(p), int(r), str(name)] for p, r, name in ask["sections"]]
                if len(new) > 100:
                    raise Wrong("That is too many sections.")
                library.save(library.set_parts(e, path, new))
                add_talk("event", f"changed the sections of {e['title']}", ref=f"lib:{e['name']}:0", sections=[f"{int(q['at']) // 60}:{q['at'] % 60:04.1f} {q['name']}" for q in library.parts(e, path)])
            elif what == "project":
                old, to = e.get("projects", {}), str(ask.get("project") or "")
                e["projects"] = {k: v for k, v in old.items() if k == to}
                if to:
                    library.join(e, to)
                else:
                    del e["projects"]
                library.save(e)
                add_talk("event", f"moved {e['title']} " + (f"into {library.get(to)['title']}" if to else "out of its project"), ref=f"lib:{e['name']}:0", before=old)
            elif what == "rename" and text:
                e["title"] = text[:60]
                library.save(e)
        self.tell("library", None)
        return {"ok": True}

    def project(self, ask):
        """A new project: a game or an album."""
        title = " ".join(str(ask.get("title") or "").split())[:60]
        if not library.slug(title):
            raise Wrong("Give the project a name.")
        with library.alone():
            if any(library.slug(title) in (q["name"], library.slug(q["title"])) for q in library.everything()):
                raise Wrong("There is something called that in the library already. Pick another name.")
            e = library.add("project", title, type="album" if ask.get("type") == "album" else "game")
        add_talk("event", f"started the project {title}")
        self.tell("library", None)
        return {"name": e["name"]}

    def say(self, ask):
        text = str(ask.get("text", "")).strip()[:4000]
        if not text:
            raise Wrong("Nothing to send.")
        about = ask.get("about") if isinstance(ask.get("about"), dict) else {}
        about = {k: about[k] for k in ("ref", "title", "file", "section", "from", "to", "rows", "voice", "muted", "view", "project") if about.get(k) not in (None, "", [])}
        add_talk("player", text, about=about)  # _watch passes it on
        return {"ok": True}


class Server(ThreadingHTTPServer):
    daemon_threads = True

    def handle_error(self, request, client_address):
        if not isinstance(sys.exc_info()[1], ConnectionError):  # a page that was closed is no error
            super().handle_error(request, client_address)


class Handler(BaseHTTPRequestHandler):
    protocol_version, studio = "HTTP/1.1", None

    def log_message(self, *_):
        pass

    def ours(self):
        """Only pages served from here may ask: another web site open in the same browser must not reach the mic or the library."""
        port = self.server.server_address[1]
        hosts = {f"{h}:{port}" for h in ("127.0.0.1", "localhost")}
        origin = self.headers.get("Origin")
        return self.headers.get("Host") in hosts and (origin is None or origin.removeprefix("http://") in hosts) and self.headers.get("Sec-Fetch-Site", "same-origin") in ("same-origin", "none")

    def answer(self, what, code=200, kind="application/json"):
        body = what if isinstance(what, bytes) else json.dumps(what).encode()
        self.send_response(code)
        for k, v in {"Content-Type": kind, "Content-Length": len(body), "Cache-Control": "no-store", "X-Content-Type-Options": "nosniff", "X-Frame-Options": "DENY",
                     "Content-Security-Policy": "default-src 'self'; style-src 'self' 'unsafe-inline'; frame-ancestors 'none'"}.items():
            self.send_header(k, str(v))
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(body)

    def attempt(self, work):
        if not self.ours():
            self.close_connection = True
            return self.answer({"error": "Not from here."}, 403)
        try:
            work()
        except (BrokenPipeError, ConnectionResetError):
            self.close_connection = True
        except Wrong as e:
            self.answer({"error": str(e)}, 400)
        except (KeyError, TypeError, ValueError, LookupError, OSError, RuntimeError) as e:
            self.answer({"error": f"{e}".strip("'\"") or type(e).__name__}, 400)

    def do_GET(self):
        self.attempt(self.get)

    def do_POST(self):
        self.attempt(self.post)

    def get(self):
        url, s = urlsplit(self.path), self.studio
        q = {k: v[0] for k, v in parse_qs(url.query).items()}
        if url.path == "/events":
            return self.events()
        if url.path == "/audio":
            return self.sound(s.sounds.wav(find(q["ref"])[0], [int(v) for v in q.get("mute", "").split(",") if v]))
        known = {"/api/library": s.library, "/api/song": lambda: s.song(q["ref"]), "/api/ideas": lambda: s.ideas(q.get("set")), "/api/noodle": s.noodle.state,
                 "/api/talk": lambda: {"talk": [t for t in talk() if t["who"] != "show"][-200:], "listening": listening()}, "/api/up": lambda: {"hum": True}}
        if url.path in known:
            return self.answer(known[url.path]())
        f = PAGE / ("index.html" if url.path == "/" else url.path.lstrip("/"))
        if f.parent != PAGE or not f.is_file() or f.suffix not in TYPES:
            return self.answer({"error": "Nothing here."}, 404)
        self.answer(f.read_bytes(), kind=TYPES[f.suffix])

    def post(self):
        size = int(self.headers.get("Content-Length") or 0)
        if size > 100_000 or self.headers.get_content_type() != "application/json":
            self.close_connection = True
            raise Wrong("That is not something I can read.")
        ask, s = json.loads(self.rfile.read(size) or b"{}"), self.studio
        known = {"/api/say": s.say, "/api/change": s.change, "/api/project": s.project, "/api/idea": s.idea, "/api/ideas": lambda a: s.make_ideas(str(a.get("words", "")), a.get("style")) or {"ok": True},
                 "/api/noodle": lambda a: s.noodle.do(a.get("do"), a)}
        path = urlsplit(self.path).path
        if path not in known or not isinstance(ask, dict):
            return self.answer({"error": "Nothing here."}, 404)
        self.answer(known[path](ask))

    def sound(self, path):
        """A sound file, or the part of it the browser asks for, so that jumping around works."""
        size = path.stat().st_size
        part = re.fullmatch(r"bytes=(\d+)-(\d*)", self.headers.get("Range") or "")
        a, b = (int(part[1]), min(size - 1, int(part[2] or size - 1))) if part else (0, size - 1)
        if a > b:
            return self.answer({"error": "Past the end."}, 416)
        self.send_response(206 if part else 200)
        for k, v in {"Content-Type": "audio/wav", "Content-Length": b - a + 1, "Accept-Ranges": "bytes", "Cache-Control": "no-store"}.items():
            self.send_header(k, str(v))
        if part:
            self.send_header("Content-Range", f"bytes {a}-{b}/{size}")
        self.end_headers()
        with open(path, "rb") as f:
            f.seek(a)
            left = b - a + 1
            while left and (piece := f.read(min(left, 1 << 18))):
                self.wfile.write(piece)
                left -= len(piece)

    def events(self):
        mine = queue.Queue()
        with self.studio.lock:
            self.studio.pages.append(mine)
        try:
            self.send_response(200)
            self.send_header("Content-Type", "text/event-stream")
            self.send_header("Cache-Control", "no-store")
            self.send_header("Connection", "close")
            self.end_headers()
            self.close_connection = True
            self.wfile.write(b": hello\n\n")
            while True:
                self.wfile.flush()
                try:
                    kind, what = mine.get(timeout=10)
                    self.wfile.write(f"event: {kind}\ndata: {json.dumps(what)}\n\n".encode())
                except queue.Empty:
                    self.wfile.write(b": still here\n\n")
        finally:
            with self.studio.lock:
                self.studio.pages.remove(mine)


# --- commands ---

def address(port):
    return f"http://127.0.0.1:{port}/"


def up(port):
    try:
        with urllib.request.urlopen(address(port) + "api/up", timeout=2) as r:
            return json.load(r).get("hum") is True
    except (OSError, ValueError):
        return False


def serve(port, open_page=True):
    if up(port):
        print(f"It is running already: {address(port)}", flush=True)
    else:
        try:
            server = Server(("127.0.0.1", port), Handler)
        except OSError as e:
            sys.exit(f"Can't use port {port} ({e.strerror}). Choose another with --port.")
        Handler.studio = Studio()
        print(f"The page is at {address(port)}  (CTRL+C stops it)", flush=True)
    if open_page:
        import webbrowser

        webbrowser.open(address(port))
    if "server" in locals():
        import signal

        signal.signal(signal.SIGTERM, lambda *_: sys.exit())
        try:
            server.serve_forever()
        except (KeyboardInterrupt, SystemExit):
            pass
        finally:
            Handler.studio.noodle.close()
            Handler.studio.sounds.folder.cleanup()


def needs_agent(q):
    """Whether this is for the agent to act on: a message, words for ideas that the tool does not know, or notes it was not sure of. The page and the library have dealt with all the rest."""
    return q["who"] == "player" or q["who"] == "event" and bool(q.get("unknown") or q.get("unsure"))


def listen(once=False, needed=False):
    """Prints what the player says and does on the page, one line each, from where the last listening stopped. While this runs the page shows that the agent is there.
    `needed`: wait in silence until something needs the agent, then print that with all that came before it, and stop. So an agent sleeps, at no cost, while the player clicks around."""
    mark, sign = desk() / "heard", desk() / "listening"
    at = int(mark.read_text()) if mark.exists() else 0
    try:
        while True:
            sign.touch()
            lines = talk()
            if needed and not any(map(needs_agent, lines[at:])):
                time.sleep(0.5)
                continue
            for q in lines[at:]:
                if q["who"] in ("player", "event"):
                    more = {k: v for k, v in q.items() if k not in ("who", "text", "when")}
                    print(("SAYS: " if q["who"] == "player" else "DID: ") + q["text"].replace("\n", " / ") + (f"  {json.dumps(more, ensure_ascii=False)}" if more else ""), flush=True)
            at = len(lines)
            mark.write_text(str(at))
            if once or needed:
                return
            time.sleep(0.5)
    except KeyboardInterrupt:
        pass
    finally:
        sign.unlink(missing_ok=True)


def command(args):
    if args.what == "listen":
        listen(args.once, args.needed)
    elif args.what == "say":
        if not args.words:
            sys.exit("Say what?")
        add_talk("agent", " ".join(args.words))
    elif args.what == "show":
        try:
            e = library.get(" ".join(args.words))
        except LookupError as error:
            sys.exit(str(error).strip("'\""))
        add_talk("show", e["title"], ref=f"lib:{e['name']}:{args.version}", at=args.at, play=args.play)
    else:
        serve(args.port, not args.no_open)
