"""The music library: ideas, songs, projects (a game or an album), themes and voices, with notes, versions and links between them.

Every entry is a folder, library/<kind>s/<name>/, with info.json (facts, for commands) and notes.md (free text, dated, for people).
Nothing here is ever deleted or moved: song files stay where they are and entries point to them. INDEX.md is written anew after each change."""
import fcntl
import hashlib
import json
import os
import re
import shutil
import sys
from contextlib import contextmanager, nullcontext
from datetime import date
from pathlib import Path

import numpy as np

from . import song as mod

HOME = Path(__file__).resolve().parent.parent
KINDS = {"idea": "a riff, chords, strumming, a beat, a melody", "song": "a piece being built", "project": "a game or an album",
         "theme": "a tune or motif to thread through a project", "voice": "an instrument sound or singer, and the character it belongs to"}
STAGES = ("idea", "in progress", "finished", "shelved")
LINKS = ("themes", "voices", "ideas", "related")


def root():
    return Path(os.environ.get("HUM_LIBRARY") or HOME / "library")


def slug(text):
    return re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")


def folder(entry):
    return root() / (entry["kind"] + "s") / entry["name"]


def everything():
    return [json.loads(p.read_text()) for p in sorted(root().glob("*s/*/info.json"))]


def notes(entry):
    p = folder(entry) / "notes.md"
    return p.read_text() if p.exists() else ""


def get(name):
    """By name or title; part of one is enough when only one entry has it."""
    entries, want = everything(), slug(name)
    for test in (lambda e: e["name"] == want, lambda e: slug(e["title"]) == want, lambda e: want in e["name"] or want in slug(e["title"])):
        found = [e for e in entries if test(e)]
        if len(found) == 1:
            return found[0]
        if found:
            raise LookupError(f"{name!r} could be: " + ", ".join(e["name"] for e in found))
    raise LookupError(f"Nothing in the library is called {name!r}. See: hum lib")


def save(entry):
    entry["changed"] = str(date.today())
    folder(entry).mkdir(parents=True, exist_ok=True)
    p = folder(entry) / "info.json"
    p.with_suffix(".tmp").write_text(json.dumps(entry, indent=1, ensure_ascii=False) + "\n")
    p.with_suffix(".tmp").replace(p)
    write_index()
    return entry


def add(kind, title, **facts):
    name = slug(title)
    if not name:
        raise ValueError("it needs a title")
    if any(e["name"] == name for e in everything()):
        raise ValueError(f"There is already an entry called {name}. Pick another title, or change that one.")
    entry = {"name": name, "title": title, "kind": kind, "made": str(date.today())}
    if kind == "song":
        entry["stage"] = "in progress"
    elif kind == "idea":
        entry["stage"] = "idea"
    entry |= {k: v for k, v in facts.items() if v}
    save(entry)
    (folder(entry) / "notes.md").write_text(f"# {title}\n")
    return entry


def me():
    """Whose words are whose: the name that goes with the user's own notes. Set it with HUM_NAME, or as "name" in library/settings.json."""
    import os

    file = root() / "settings.json"
    return os.environ.get("HUM_NAME") or (json.loads(file.read_text()).get("name") if file.exists() else None) or "in their own words"


def note(entry, text, own=False):
    """Adds a dated note. `own`: these are the player's own words."""
    p = folder(entry) / "notes.md"
    line = f'\n**{date.today()}**{f", {me()}" if own else ""}: ' + (f'"{text.strip()}"' if own else text.strip()) + "\n"
    p.write_text((notes(entry) or f"# {entry['title']}\n") + line)
    save(entry)


def link(entry, kind, names):
    """Ties entries together: themes, voices, ideas or related."""
    for n in names:
        other = get(n)
        if kind != "related" and other["kind"] + "s" != kind:
            raise ValueError(f"{other['title']} is a {other['kind']}, not one of the {kind}")
        entry.setdefault(kind, [])
        if other["name"] != entry["name"] and other["name"] not in entry[kind]:
            entry[kind].append(other["name"])


def join(entry, project, role=""):
    """Puts a song (or theme, voice, idea) into a project: "level 2", "ending"."""
    p = get(project)
    if p["kind"] != "project":
        raise ValueError(f"{p['title']} is a {p['kind']}, not a project")
    entry.setdefault("projects", {})[p["name"]] = role or entry.get("projects", {}).get(p["name"], "")


# --- song files ---

def short(path):
    path = Path(path).resolve()
    return str(path.relative_to(HOME)) if path.is_relative_to(HOME) else str(path)


def whole(path):
    return Path(path) if Path(path).is_absolute() else HOME / path


def print_of(path):
    return hashlib.md5(Path(path).read_bytes()).hexdigest()


def sounds(data):
    return [t for i in range(31) if any(data[42 + 30 * i:44 + 30 * i]) and (t := data[20 + 30 * i:42 + 30 * i].split(b"\0")[0].decode("latin-1").strip())]


def add_version(entry, path, text="", copy=False):
    """A song file, in the order they were made; the last is the current one. `copy`: keep our own copy, for files that belong to someone else."""
    path = Path(path).resolve()
    if copy:
        origin, d = path, folder(entry) / "files"
        d.mkdir(parents=True, exist_ok=True)
        path = d / f"{len(entry.get('versions', [])) + 1}-{origin.name}"
        if path.exists():
            raise ValueError(f"{path} exists already")
        if any(v["print"] == print_of(origin) for v in entry.get("versions", [])):
            raise ValueError(f"{origin.name} is already a version of {entry['title']}")
        shutil.copy2(origin, path)
    data, (rows, seconds) = path.read_bytes(), mod.timeline(path)
    if any(v["file"] == short(path) and v["print"] == print_of(path) for v in entry.get("versions", [])):
        raise ValueError(f"{path.name} is already a version of {entry['title']}")
    entry.setdefault("versions", []).append({"file": short(path), "print": print_of(path), "added": str(date.today()), "note": text} | ({"origin": str(origin)} if copy else {}))
    entry["triggers"] = found if (found := mod.triggers(path))["moods"] or found["hits"] or found["sections"] else None
    if not entry["triggers"]:
        del entry["triggers"]
    entry |= {"bpm": rows[0][5] * 24 / (rows[0][4] * 4), "seconds": round(seconds), "tracks": mod.voices(data), "sounds": sounds(data)}


def duplicate(entry, path, title):
    """A new song that starts from this file, with a file of its own, so that nothing done to it reaches the first one.
    It belongs to no project and is not finished: that was said of the first one."""
    new = add("song", title, key=entry.get("key"), tags=[t for t in entry.get("tags", []) if t != "star"], related=[entry["name"]], parts=[list(q) for q in entry.get("parts", [])])
    add_version(new, path, f"A copy of {entry['title']} ({Path(path).name}).", copy=True)
    save(new)
    return new


def parts(entry, path):
    """The sections of a song, in order: [{"name", "named", "position", "row", "at", "end"}] in seconds. The player's own names if they gave any;
    else a section begins where the mood changes, or in a song without moods at each place in the order list. Places that this version no longer has are left out."""
    rows, seconds = mod.timeline(path)
    when = {(r[0], r[2]): r[3] for r in rows}
    own = [q for q in (entry or {}).get("parts", []) if (q[0], q[1]) in when]
    if own:
        found = sorted((when[p, r], p, r, name) for p, r, name in own)
        if found[0][0] > 0:
            found.insert(0, (0.0, *next(k for k, t in when.items() if t == 0), "Start"))
    else:
        t = mod.triggers(path)["moods"]
        starts = [(m["position"], m["row"]) for m in t] if t else [(r[0], r[2]) for i, r in enumerate(rows) if not i or rows[i - 1][0] != r[0]]
        if (rows[0][0], rows[0][2]) not in starts:
            starts.insert(0, (rows[0][0], rows[0][2]))
        starts = [k for i, k in enumerate(starts) if not i or when[k] - when[starts[0]] >= 1]  # a mood that is set just after the start is no second section
        found = [(when[k], *k, f"Part {i}") for i, k in enumerate(starts, 1)]
    return [{"name": name, "named": bool(own), "position": p, "row": r, "at": round(at, 3), "end": round(after, 3)} for (at, p, r, name), after in zip(found, [*(q[0] for q in found[1:]), seconds])]


def set_parts(entry, path, new):
    """Names and places of all sections, [[position, row, name]]; an empty list goes back to the tool's own. They belong to the song, and stay with its next versions."""
    there, clean = {(r[0], r[2]) for r in mod.timeline(path)[0]}, {}
    for p, r, name in new:
        if (int(p), int(r)) not in there:
            raise ValueError(f"The song does not come past position {p}, row {r}.")
        clean[int(p), int(r)] = " ".join(str(name).split())[:40] or "Section"
    if clean:
        entry["parts"] = [[p, r, name] for (p, r), name in sorted(clean.items())]
    else:
        entry.pop("parts", None)
    return entry


def current(entry):
    """The file to play or work on."""
    if entry.get("versions"):
        return whole(entry["versions"][-1]["file"])
    clip = folder(entry) / "clip.mod"
    return clip if clip.exists() else None


def clip(path, patterns, voices):
    """Only these voices of these patterns, as a small song of its own, and as cells to paste."""
    data = Path(path).read_bytes()
    n, rows = mod.voices(data), mod.timeline(path)[0]
    if not patterns or not voices or max(voices) > n or min(voices) < 1:
        raise ValueError(f"choose patterns, and voices from 1 to {n}")
    played = {r[1]: r for r in reversed(rows)}
    if missing := [p for p in patterns if p not in played]:
        raise ValueError(f"the song never plays pattern {missing[0]}")
    body, used, text = bytearray(), set(), []
    for k, p in enumerate(patterns):
        text.append(f"# pattern {p} of {Path(path).name}, voices {', '.join(map(str, voices))}")
        block = [[bytearray(mod.cell(data, p, v, r)) for v in range(1, n + 1)] for r in range(64)]
        for r, line in enumerate(block):
            shown = []
            for v, c in enumerate(line, 1):
                if v not in voices:
                    keep = c[2] & 15 in (13, 15)  # tempo and the end of a short pattern still count
                    c[:] = bytes([0, 0, c[2] & 15, c[3]]) if keep else bytes(4)
                    continue
                number = (c[0] & 240) | c[2] >> 4
                used.add(number)
                effect = f"{c[2] & 15:X}{c[3]:02X}"
                shown.append(f"{mod.period_name(c)} {f'{number:02d}' if number else '..'} {effect if effect != '000' else '...'}")
            if any(s != "... .. ..." for s in shown):
                text.append(f"{r:02d} | " + " | ".join(shown))
        if k == 0:  # it must know its own tempo
            _, _, _, _, speed, bpm = played[p]
            there = {c[3] < 32 for c in block[0] if c[2] & 15 == 15}
            free = [c for c in block[0] if not c[2] & 15 and not c[3]]
            for is_speed, value in ((True, speed), (False, bpm)):
                if is_speed not in there and free:
                    c = free.pop()
                    c[2], c[3] = c[2] | 15, value
        body += b"".join(bytes(c) for line in block for c in line)
    head, samples, at = bytearray(data[:1084]), b"", 1084 + (max(data[952:1080]) + 1) * 256 * n
    for i in range(31):
        size = int.from_bytes(data[42 + 30 * i:44 + 30 * i], "big") * 2
        if i + 1 in used:
            samples += data[at:at + size]
        else:
            head[20 + 30 * i:50 + 30 * i] = bytes(28) + b"\0\1"
        at += size
    head[950], head[952:1080] = len(patterns), bytes([*range(len(patterns)), *[0] * (128 - len(patterns))])
    return bytes(head) + bytes(body) + samples, "\n".join(text) + "\n"


def add_clip(entry, path, patterns, voices):
    made, text = clip(path, patterns, voices)
    d = folder(entry)
    if (d / "clip.mod").exists():
        raise ValueError(f"{entry['title']} already has a clip")
    (d / "clip.mod").write_bytes(made)
    (d / "cells.txt").write_text(text)
    rows, seconds = mod.timeline(d / "clip.mod")
    entry |= {"from": {"file": short(path), "patterns": patterns, "voices": voices}, "bpm": rows[0][5] * 24 / (rows[0][4] * 4), "seconds": round(seconds, 1), "sounds": sounds(made)}


# --- finding a tune inside songs ---

def lines(path):
    """The notes of each voice as played: {voice: [(row, pitch)]}. An arriving slide is not a new note."""
    from .tracker import NAMES

    data, out = Path(path).read_bytes(), {}
    for i, (_, p, r, *_) in enumerate(mod.timeline(path)[0]):
        for v in range(1, mod.voices(data) + 1):
            c = mod.cell(data, p, v, r)
            if (name := mod.period_name(c)) != "...":
                pitch, there = NAMES.index(name[:2]) + 12 * int(name[2]), out.setdefault(v, [])
                if c[2] & 15 == 3 and c[3] == 255 and there:
                    there[-1] = (there[-1][0], pitch)
                else:
                    there.append((i, pitch))
    return out


def where(entry, least=6):
    """Songs that play this tune, in any key: [(song, voice, row, notes in a row that match)]."""
    source = current(entry)
    if not source:
        raise ValueError(f"{entry['title']} has no notes to look for")
    tune = [p for _, p in max(lines(source).values(), key=len)]
    steps, out = np.diff(tune), []
    for s in everything():
        if s["kind"] != "song" or not (path := current(s)) or not path.exists():
            continue
        for v, played in lines(path).items():
            there, last = np.diff([p for _, p in played]), -1
            for i in range(len(there)):
                n = 0
                while n < len(steps) and i + n < len(there) and there[i + n] == steps[n]:
                    n += 1
                if n + 1 >= min(least, len(tune)) and i > last and len(set(steps[:n])) > 1:
                    out.append((s["title"], v, played[i][0], n + 1))
                    last = i + n
    return out, len(tune)


# --- reading it back ---

def facts(e):
    """The one-line facts of an entry."""
    out = [e.get("stage"), e.get("type"), f"key {e['key']}" if e.get("key") else None, f"{e['bpm']:g} BPM" if e.get("bpm") else None,
           f"{int(e['seconds']) // 60}:{int(e['seconds']) % 60:02d}" if e.get("seconds") else None, f"for {e['character']}" if e.get("character") else None]
    return ", ".join(x for x in out if x)


def line(e):
    where_to = "; ".join(p + (f" ({role})" if role else "") for p, role in e.get("projects", {}).items())
    return f"{e['title']} [{e['name']}]" + (f": {facts(e)}" if facts(e) else "") + (f" | {where_to}" if where_to else "") + (" | " + " ".join("#" + t for t in e["tags"]) if e.get("tags") else "")


def find(words, kind=None, stage=None, project=None, tag=None, key=None, bpm=None):
    """Entries that hold every word, best first, with the line that matched."""
    out, low = [], [w.lower() for w in words]
    project = get(project)["name"] if project else None
    for e in everything():
        if (kind and e["kind"] != kind) or (stage and e.get("stage") != stage) or (project and project not in e.get("projects", {}) and e["name"] != project) \
                or (tag and tag.lower() not in [t.lower() for t in e.get("tags", [])]) or (key and e.get("key", "").lower() != key.lower()) \
                or (bpm and not bpm[0] <= e.get("bpm", -1) <= bpm[1]):
            continue
        own, text = f"{e['title']} {e['name']}".lower(), notes(e)
        rest = json.dumps({k: v for k, v in e.items() if k not in ("versions", "title", "name")}, ensure_ascii=False).lower() + " ".join(v["note"] + v["file"] for v in e.get("versions", [])).lower()
        score, hint = 0, ""
        for w in low:
            points = 5 * (w in own) + 2 * (w in rest) + (w in text.lower())
            if not points:
                break
            score += points
            hint = hint or next((q.strip() for q in text.splitlines() if w in q.lower() and not q.startswith("#")), "")
        else:
            out.append((score, e, hint))
    return [(e, hint) for _, e, hint in sorted(out, key=lambda o: (-o[0], o[1]["title"]))]


def show(e, deep=True):
    """Everything to know before working on this: the entry, and what it is tied to."""
    out = [f"# {e['title']} ({e['kind']}, [{e['name']}])", facts(e)]
    if e["kind"] == "project":
        inside = [q for q in everything() if e["name"] in q.get("projects", {})]
        for k in ("song", "theme", "voice", "idea"):
            if rows := [q for q in inside if q["kind"] == k]:
                out += ["", f"{k.capitalize()}s:", *(f"- {q['projects'][e['name']] or 'no place yet'}: {q['title']} [{q['name']}], {facts(q)}" for q in rows)]
        filled = [q["projects"][e["name"]].lower() for q in inside if q["kind"] == "song"]
        if missing := [w for w in e.get("wanted", []) if w.lower() not in filled]:
            out += ["", "Still needs a song: " + ", ".join(missing)]
    for k in ("sounds", "tags"):
        if e.get(k):
            out.append(f"{k.capitalize()}: " + ", ".join(e[k]))
    if e.get("from"):
        f = e["from"]
        out.append(f"Taken from {f['file']}, patterns {f['patterns']}, voices {f['voices']}. Notes to paste: {short(folder(e) / 'cells.txt')}; to hear: {short(folder(e) / 'clip.mod')}")
    if e.get("versions"):
        out += ["", "Versions, newest last:"] + [f"- {v['file']} ({v['added']})" + (f": {v['note']}" if v["note"] else "") for v in e["versions"]]
        out.append(f"Work on: {e['versions'][-1]['file']}")
    if e.get("triggers"):
        t = e["triggers"]
        out += ["", "Triggers for the game:"] + [f"- mood {m['mood']} at {m['at']:.1f} s (position {m['position']}, row {m['row']})" for m in t["moods"]]
        out += [f"- hit {h['hit']} ({mod.HITS.get(h['hit'], 'no name yet')}) at {h['at']:.1f} s (position {h['position']}, row {h['row']})" for h in t.get("hits", [])]
        out += [f"- section {n}: position {s['position']}, {s['seconds']:.1f} s, " + ("then it ends" if s["ends"] else "then the song goes on") for n, s in t["sections"].items()]
    if e.get("parts") and (path := current(e)) and path.exists():
        out += ["", "Sections:"] + [f"- {q['name']}: {q['at']:.1f} to {q['end']:.1f} s (from position {q['position']}, row {q['row']})" for q in parts(e, path)]
    if e.get("masters"):
        out.append("Finished files: " + ", ".join(e["masters"]))
    if text := notes(e).split("\n", 1)[-1].strip():
        out += ["", "Notes:", text]
    if deep:
        near = [(k[:-1] if k != "related" else k, get(n)) for k in LINKS for n in e.get(k, [])]
        near += [("project", get(p)) for p in e.get("projects", {})]
        near += [("used by", q) for q in everything() if any(e["name"] in q.get(k, []) for k in LINKS) and q["name"] not in [n["name"] for _, n in near]]
        if e["kind"] == "project":
            near += [(q["kind"], q) for q in everything() if e["name"] in q.get("projects", {}) and q["kind"] in ("theme", "voice")]
        for p in e.get("projects", {}):  # the project's own themes and voices matter to each of its songs
            more = [q for q in everything() if p in q.get("projects", {}) and q["kind"] in ("theme", "voice") and q["name"] not in [n["name"] for _, n in near] and q["name"] != e["name"]]
            if more:
                out += ["", f"Also in {p} (`hum lib show` tells more):"] + [f"- {q['kind']} {q['title']} [{q['name']}]" + (f", for {q['character']}" if q.get("character") else "") + (": " + t if (t := " ".join(notes(q).split("\n", 1)[-1].split())[16:180]) else "") for q in more]
        for how, q in near:
            out += ["", "---", f"({how})", show(q, False)]
    return "\n".join(x for x in out if x is not None)


def index():
    entries = everything()
    out = ["# Music library", "", "Written by `hum lib`; changes made here by hand are lost. Notes live in each entry's own `notes.md`."]
    for title, chosen in (("Projects", [e for e in entries if e["kind"] == "project"]), ("Songs in progress", [e for e in entries if e.get("stage") == "in progress"]),
                          ("Finished", [e for e in entries if e.get("stage") == "finished"]), ("Ideas", [e for e in entries if e.get("stage") == "idea"]),
                          ("Themes", [e for e in entries if e["kind"] == "theme"]), ("Voices", [e for e in entries if e["kind"] == "voice"]), ("Shelved", [e for e in entries if e.get("stage") == "shelved"])):
        if chosen:
            out += ["", f"## {title}", *(f"- {line(e)}" for e in chosen)]
    return "\n".join(out) + "\n"


def soundtrack(project):
    """What a game needs to know about its music, for the session or program that builds the game. Unknown is null, never left out."""
    inside, songs = [e for e in everything() if project["name"] in e.get("projects", {})], []
    blank = dict.fromkeys(("id", "title", "place", "role", "status", "confirmed", "file", "bytes", "sha256", "tracks", "seconds", "loops", "loopFrom", "bpm", "rowsPerBeat", "volume", "moods", "sections", "themes", "notes"))
    for e in inside:
        if e["kind"] != "song":
            continue
        path, place = current(e), e["projects"][project["name"]]
        one = blank | {"id": e.get("id", e["name"]), "title": e["title"], "place": place or None, "role": e.get("role"), "status": e.get("status", "ready" if e["stage"] == "finished" else "draft"),
                       "confirmed": e.get("confirmed", False), "volume": e.get("volume", 1), "themes": e.get("themes", []), "notes": str(folder(e) / "notes.md")}
        if path and path.exists():
            data, t = path.read_bytes(), mod.triggers(path)
            one |= {"file": str(path), "bytes": len(data), "sha256": hashlib.sha256(data).hexdigest(), "tracks": mod.voices(data), "seconds": t["seconds"], "loops": t["loops"], "loopFrom": t.get("loop_from"),
                    "bpm": e["bpm"], "rowsPerBeat": 4, "moods": [{"name": m["mood"], "at": m["at"], "order": m["position"], "row": m["row"]} for m in t["moods"]],
                    "parts": [{"name": q["name"], "at": q["at"], "order": q["position"], "row": q["row"]} for q in parts(e, path) if q["named"]],
                    "hits": [{"cue": h["hit"], "at": h["at"], "order": h["position"], "row": h["row"]} for h in t["hits"]], "barRows": t.get("bar", 16),
                    "sections": {n: {"order": q["position"], "seconds": q["seconds"], "ends": "stop" if q["ends"] else "loop", "hits": [{"cue": h["hit"], "at": h["at"], "order": h["position"], "row": h["row"]} for h in q["hits"]]} for n, q in t["sections"].items()}}
        songs.append(one)
    filled = [(q["place"] or "").lower() for q in songs]
    songs += [blank | {"id": slug(w), "title": w, "place": w, "status": "wanted", "confirmed": False} for w in project.get("wanted", []) if w.lower() not in filled]
    return {"version": 1, "project": project["title"], "written": str(date.today()),
            "about": "Written by `hum lib` in ~/Music/hum-to-mod; read only, made anew after each change. Times are seconds at normal speed. bpm is the starting tempo, counting 4 rows as a beat, and can change within a song. "
                     "order is the position in the order list. A section ends in 'stop' (silence, unless the game sends it on) or 'loop' (it runs on into the song's loop). confirmed: the player said yes to it. hits: single moments, silent effect 8xx in the song, which the player tells the game as oncue(cue).",
            "moods": mod.MOODS, "hitNames": {str(k): v for k, v in mod.HITS.items()}, "songs": songs,
            **{k + "s": [{"id": e["name"], "title": e["title"], "character": e.get("character"), "place": e["projects"][project["name"]] or None, "notes": str(folder(e) / "notes.md")} for e in inside if e["kind"] == k] for k in ("theme", "voice")}}


def write_index():
    root().mkdir(parents=True, exist_ok=True)
    (root() / "INDEX.md").write_text(index())
    for p in everything():
        if p["kind"] == "project":
            f = folder(p) / "soundtrack.json"
            f.with_suffix(".tmp").write_text(json.dumps(soundtrack(p), indent=1, ensure_ascii=False) + "\n")
            f.with_suffix(".tmp").replace(f)


def check():
    """What no longer fits: files that are gone or changed, and links to nothing."""
    entries, out = everything(), []
    names = {e["name"] for e in entries}
    for e in entries:
        for i, v in enumerate(e.get("versions", [])):
            p = whole(v["file"])
            if not p.exists():
                out.append(f"{e['title']}: {v['file']} is gone")
            elif print_of(p) != v["print"]:
                out.append(f"{e['title']}: {v['file']} was changed since it was added" + (" (add it again as a new version to accept it)" if i == len(e["versions"]) - 1 else ""))
        newest = {v["origin"]: v["print"] for v in e.get("versions", []) if v.get("origin")}
        prints = {v["print"] for v in e.get("versions", [])}
        out += [f"{e['title']}: {o} has changed since it was copied; add it with --file {o} --copy" for o in newest if Path(o).exists() and print_of(o) not in prints]
        for k in (*LINKS, "projects"):
            out += [f"{e['title']}: linked to {n}, which is not here" for n in e.get(k, []) if n not in names]
    return out


def finish(entry):
    """Marks a song finished and makes the files to use: the song itself and a full-loudness WAV."""
    from . import audio

    path = current(entry)
    if entry["kind"] != "song" or not path:
        raise ValueError("only a song with a file can be finished")
    d = folder(entry) / "finished"
    d.mkdir(exist_ok=True)
    stem, n = entry["name"], 2
    while (d / f"{stem}.mod").exists() or (d / f"{stem}.wav").exists():
        stem, n = f"{entry['name']}-{n}", n + 1
    shutil.copy2(path, d / f"{stem}.mod")
    import subprocess

    wav = d / f"{stem}.wav"
    r = subprocess.run(["smpltrckr", "render", str(path), "-o", str(wav)], capture_output=True, text=True)
    if r.returncode:
        raise ValueError(f"smpltrckr could not play it: {r.stderr.strip()}")
    x, _ = audio.load(wav)
    audio.save(wav, (x * 0.89 / max(float(np.abs(x).max()), 1e-6)).reshape(-1), x.shape[1])
    entry["stage"], entry["masters"] = "finished", [short(d / f"{stem}.mod"), short(wav)]
    save(entry)


# --- commands ---

def parser(p):
    sub = p.add_subparsers(dest="what")
    numbers = lambda t: [int(q) for q in t.split(",")]

    def tie(q):
        q.add_argument("--project", action="append", default=[], metavar="NAME[:PLACE]", help='like "my-game:level 2"; may be repeated')
        for k in LINKS:
            q.add_argument(f"--{k}", type=lambda t: [w.strip() for w in t.split(",")], default=[], help="names of entries to tie to it, with commas")
        q.add_argument("--tags", type=lambda t: [w.strip() for w in t.split(",") if w.strip()], default=[])
        q.add_argument("--key")
        q.add_argument("--type", help="for an idea: chords, strumming, riff, melody, bass, beat; for a project: game or album")
        q.add_argument("--character", help="for a voice or theme: who it belongs to")
        q.add_argument("--wanted", type=lambda t: [w.strip() for w in t.split(",")], default=[], help="for a project: the places that need a song")
        q.add_argument("--file", type=Path, help="a song file: becomes the newest version")
        q.add_argument("--copy", action="store_true", help="with --file: keep a copy in the library, for a file that belongs to someone else")
        q.add_argument("--id", help="what the game calls this song")
        q.add_argument("--role", help="for a game song: level, boss, map, scene, jingle")
        q.add_argument("--status", choices=("draft", "ready", "in-game"), help="for a game song")
        q.add_argument("--volume", type=float, help="how much the game turns this song up or down, 1 = as it is")
        q.add_argument("--confirmed", action="store_true", default=None, help="The player said yes to this song: only they can say so")
        q.add_argument("--clip", type=Path, metavar="SONG.mod", help="keep part of this song as notes and a small playable file")
        q.add_argument("--patterns", type=numbers, default=[])
        q.add_argument("--voices-from", type=numbers, default=[], help="with --clip: which voices (tracks) to keep, like 4 or 2,3")
        q.add_argument("--note", default="", help="a note; with --file, about that version")
        q.add_argument("--own", "--paul", dest="own", action="store_true", help="the note is in the user's own words")

    a = sub.add_parser("add", help="a new entry")
    a.add_argument("kind", choices=KINDS)
    a.add_argument("title")
    tie(a)
    c = sub.add_parser("set", help="change an entry: tags and links are added to what is there")
    c.add_argument("name")
    c.add_argument("--title")
    c.add_argument("--stage", choices=STAGES)
    c.add_argument("--drop", type=lambda t: [w.strip() for w in t.split(",")], default=[], help="tags, links or projects to take off")
    tie(c)
    n = sub.add_parser("note", help="add a dated note")
    n.add_argument("name")
    n.add_argument("text")
    n.add_argument("--own", "--paul", dest="own", action="store_true", help="the note is in the user's own words")
    f = sub.add_parser("find", help="search everything, notes too")
    f.add_argument("words", nargs="*")
    f.add_argument("--kind", choices=KINDS)
    f.add_argument("--stage", choices=STAGES)
    for k in ("project", "tag", "key"):
        f.add_argument(f"--{k}")
    f.add_argument("--bpm", type=lambda t: [float(q) for q in (t.split("-") if "-" in t else (t, t))], help="like 130-145")
    for k, h in (("show", "everything about an entry and what it is tied to: read this before working on it"), ("play", "play it"), ("where", "which songs play this tune, in any key"),
                 ("finish", "mark a song finished and make its final files")):
        one = sub.add_parser(k, help=h)
        one.add_argument("name")
        if k == "play":
            one.add_argument("--seconds", type=float, help="only this much of it")
    p = sub.add_parser("sections", help="the sections of a song, by name; they are apart from its moods, and stay with its next versions")
    p.add_argument("name")
    p.add_argument("--set", nargs="+", metavar='"M:SS NAME"', help='all sections anew, by where they start: "0:00 Intro" "0:37.2 Verse"; each goes to the nearest row')
    p = sub.add_parser("copy", help="a new song that starts as a copy of this one, to change freely")
    p.add_argument("name")
    p.add_argument("title")
    sub.add_parser("check", help="look for files that are gone or changed")


def change(e, args):
    e["tags"] = [*e.get("tags", []), *(t for t in args.tags if t not in e.get("tags", []))]
    e["wanted"] = [*e.get("wanted", []), *(t for t in args.wanted if t not in e.get("wanted", []))]
    for k in ("key", "type", "character", "id", "role", "status", "volume", "confirmed"):
        if getattr(args, k):
            e[k] = getattr(args, k)
    for k in LINKS:
        link(e, k, getattr(args, k))
    for p in args.project:
        join(e, *[q.strip() for q in p.split(":", 1)])
    if args.file:
        add_version(e, args.file, args.note, args.copy)
    if args.clip:
        add_clip(e, args.clip, args.patterns, args.voices_from)
    for k in ("tags", "wanted"):
        if not e[k]:
            del e[k]
    save(e)
    if args.note and not args.file:
        note(e, args.note, args.own)


@contextmanager
def alone():
    """One change at a time: several sessions share this library."""
    root().mkdir(parents=True, exist_ok=True)
    with open(root() / ".lock", "w") as f:
        fcntl.flock(f, fcntl.LOCK_EX)
        yield


def command(args):
    with alone() if args.what in ("add", "set", "note", "finish", "sections", "copy") else nullcontext():
        run(args)


def run(args):
    try:
        if args.what is None:
            print(index() if everything() else "The library is empty. Start with: hum lib add idea|song|project|theme|voice \"Title\"")
        elif args.what == "add":
            for p in (args.file, args.clip):
                if p and not p.exists():
                    raise ValueError(f"{p} does not exist")
            if args.clip:
                clip(args.clip, args.patterns, args.voices_from)  # find trouble before anything is written
            e = add(args.kind, args.title)
            change(e, args)
            print("Added: " + line(e))
        elif args.what == "set":
            e = get(args.name)
            for k in ("title", "stage"):
                if getattr(args, k):
                    e[k] = getattr(args, k)
            for w in args.drop:
                for k in ("tags", "wanted", *LINKS):
                    if w in e.get(k, []):
                        e[k].remove(w)
                e.get("projects", {}).pop(w, None)
            change(e, args)
            print("Now: " + line(e))
        elif args.what == "note":
            note(get(args.name), args.text, args.own)
            print("Noted.")
        elif args.what == "find":
            found = find(args.words, args.kind, args.stage, args.project, args.tag, args.key, args.bpm)
            print("\n".join(f"{e['kind']:8}{line(e)}" + (f"\n          {hint[:160]}" if hint else "") for e, hint in found) or "Nothing found.")
        elif args.what == "copy":
            e = get(args.name)
            if not (path := current(e)):
                raise ValueError(f"{e['title']} has nothing to play yet")
            new = duplicate(e, path, args.title)
            print(f"{new['title']} ({new['name']}): {new['versions'][0]['file']}")
        elif args.what == "sections":
            e = get(args.name)
            if not (path := current(e)):
                raise ValueError(f"{e['title']} has nothing to play yet")
            if args.set:
                rows, new = mod.timeline(path)[0], []
                for text in args.set:
                    found = re.fullmatch(r"(\d+):(\d+(?:\.\d+)?)\s+(.+)", text.strip())
                    if not found:
                        raise ValueError(f'say where it starts and its name, like "0:37 Verse", not {text!r}')
                    near = min(rows, key=lambda r: abs(r[3] - 60 * int(found[1]) - float(found[2])))
                    new.append([near[0], near[2], found[3]])
                save(set_parts(e, path, new))
            print("\n".join(f"{int(q['at']) // 60}:{q['at'] % 60:04.1f}  position {q['position']:2}, row {q['row']:2}  {q['name']}" for q in parts(e, path)) + ("" if e.get("parts") else "\n(The tool's own; nobody named them yet.)"))
        elif args.what == "show":
            print(show(get(args.name)))
        elif args.what == "play":
            path = current(e := get(args.name))
            if not path:
                raise ValueError(f"{e['title']} has nothing to play yet")
            from . import audio

            x = mod.whole(path, audio.RATE)
            if args.seconds and len(x) > args.seconds * audio.RATE:
                x = x[:int(args.seconds * audio.RATE)].copy()
                fade = min(len(x), audio.RATE // 2)
                x[-fade:] = (x[-fade:].T * np.linspace(1, 0, fade)).T
            out = Path(os.environ.get("XDG_RUNTIME_DIR", "/tmp")) / f"hum-play-{os.getpid()}.wav"
            try:
                audio.save(out, x * 0.8 / max(float(np.abs(x).max()), 1e-6))
                audio.play(out).wait()
            finally:
                out.unlink(missing_ok=True)
        elif args.what == "where":
            found, n = where(e := get(args.name))
            print("\n".join(f"{t}: voice {v}, from row {r}, {k} of its {n} notes in a row" for t, v, r, k in found) or f"No song plays {e['title']} yet.")
        elif args.what == "finish":
            finish(e := get(args.name))
            print("Finished: " + ", ".join(e["masters"]))
        elif args.what == "check":
            print("\n".join(check()) or "All in order.")
    except (LookupError, ValueError, OSError) as error:
        sys.exit(str(error).strip("'\""))
