"""The player's screen for idea mode: hear the ideas, say which are good, mix the chords of one with the melody of another, keep the best."""
import json
import os
import select
import textwrap
from datetime import date
from pathlib import Path

from . import feels, ideas, library
from .screen import Keys, show, write
from .shelf import Player, clock

MOST = 9  # one key each


def taste_file():
    return library.root() / "taste.json"


def taste():
    p = taste_file()
    return json.loads(p.read_text()) if p.exists() else []


def judge(folder, n, like):
    """Remembers that the player liked (1) or did not like (-1) an idea; 0 forgets it."""
    name = f"{folder.name}/{n}"
    there = [q for q in taste() if q["idea"] != name]
    if like:
        there.append({"idea": name, "like": like, "day": str(date.today()), "facts": {k: round(float(v), 2) for k, v in ideas.facts(read(folder)[n - 1]).items()}})
    taste_file().parent.mkdir(parents=True, exist_ok=True)
    taste_file().write_text(json.dumps(there, indent=1) + "\n")


def _there(folder, name):
    p = folder / name
    return json.loads(p.read_text()) if p.exists() else {}


def comments(folder):
    """What the player wrote about each idea: {number as text: [{"text", "where", "day"}]}."""
    return _there(folder, "comments.json")


def comment(folder, n, text, where=""):
    """Adds the player's own words about an idea; one that is kept in the library gets them there too."""
    there = comments(folder)
    there.setdefault(str(n), []).append({"text": text, "where": where, "day": str(date.today())})
    (folder / "comments.json").write_text(json.dumps(there, indent=1, ensure_ascii=False) + "\n")
    if title := _there(folder, "kept.json").get(str(n)):
        tell(title, there[str(n)][-1])


def tell(title, said):
    try:
        library.note(library.get(title), said["text"] + (f" ({said['where']})" if said["where"] else ""), own=True)
    except LookupError:  # renamed or taken away since
        pass


def all_comments(takes):
    """Every idea the player judged or wrote about, for the agent: their words are worth more than a + or -."""
    likes, out = {q["idea"]: q["like"] for q in taste()}, []
    for folder in sorted(takes.glob("*-ideas")):
        said, lines = comments(folder), []
        for n, idea in enumerate(read(folder), 1):
            like = likes.get(f"{folder.name}/{n}")
            if like or str(n) in said:
                lines.append(f"{ {1: '+', -1: '-'}.get(like, ' ') } {ideas.text(idea, n)}")
                lines += [f'     {library.me()}: "{q["text"]}"' + (f" ({q['where']})" if q["where"] else "") for q in said.get(str(n), [])]
        if lines:
            out += ["", f'{folder.name}: "{json.loads((folder / "request.json").read_text())["words"]}"', *lines]
    return "\n".join(out[1:]) or "Nothing has been judged yet."


def read(folder):
    p = folder / "ideas.json"
    return json.loads(p.read_text()) if p.exists() else []


def save(folder, there):
    (folder / "ideas.tmp").write_text(json.dumps(there))
    os.replace(folder / "ideas.tmp", folder / "ideas.json")


def add(folder, new):
    there = read(folder)
    for idea in new:
        n = len(there) + 1
        ideas.write(idea, folder / f"{n}.mod", f"idea {n}")
        (folder / f"{n}.txt").write_text(ideas.tune_cells(idea, n))
        there.append(idea)
        save(folder, there)


def fresh(folder, count=4, seed=None):
    """Writes new ideas into the folder; returns the words it does not know."""
    ask, there = json.loads((folder / "request.json").read_text()), read(folder)
    if len(there) + count > MOST:
        raise ValueError("this set is full: start a new one")
    new, odd = ideas.compose(ask["words"], count, seed, taste=taste(), avoid=there, **ask["made"])
    add(folder, new)
    return odd


def fresh_riffs(folder, part, count, seed=None):
    """Riffs as text (riffs.txt) and as a song with one to a pattern (riffs.mod); returns the words it does not know."""
    if not 1 <= count <= 60:
        raise ValueError("from 1 to 60 riffs")
    ask = json.loads((folder / "request.json").read_text())
    made = {k: v for k, v in ask["made"].items() if k not in ("voices", "style")}
    set_, odd = ideas.compose_riffs(ask["words"], count, seed, part, **made)
    ideas.save(set_, *ideas.riff_sheet(set_), folder / "riffs.mod", f"{part} riffs")
    (folder / "riffs.txt").write_text(ideas.cells(set_))
    return odd


def add_mix(folder, chords, melody):
    there = read(folder)
    if not (1 <= chords <= len(there) and 1 <= melody <= len(there)) or chords == melody:
        raise ValueError("choose two different ideas")
    if len(there) >= MOST:
        raise ValueError("this set is full: start a new one")
    add(folder, [ideas.mix(there[chords - 1], there[melody - 1]) | {"mixed": [chords, melody]}])


def keep(folder, n):
    """Into the library, as an idea."""
    ask, idea = json.loads((folder / "request.json").read_text()), read(folder)[n - 1]
    words = ask["words"]
    short = ask.get("title") or words[:40].strip()
    short = short[:1].upper() + short[1:]
    title, k = f"{short} {n}", 2
    while any(e["name"] == library.slug(title) for e in library.everything()):
        title, k = f"{short} {n} ({k})", k + 1
    e = library.add("idea", title, key=ideas.names(idea), tags=["idea-mode", *ask.get("tags", [])])
    library.add_clip(e, folder / f"{n}.mod", list(range((folder / f"{n}.mod").read_bytes()[950])), list(range(1, 9)))
    library.save(e)
    library.note(e, f'Made by idea mode from the words "{words}". {ideas.text(idea, n)[3:]}')
    (folder / "kept.json").write_text(json.dumps(_there(folder, "kept.json") | {str(n): e["name"]}))
    for said in comments(folder).get(str(n), []):
        tell(e["name"], said)
    return title


def whole_song(folder, n, other=None, title=None, seed=1):
    """Idea n as a song for a game, as a new file beside it, and what is in it."""
    from . import full
    from .song import triggers

    there = read(folder)
    if not 1 <= n <= len(there):
        raise ValueError(f"there is no idea {n}")
    k = 1
    while (path := folder / f"{n}-song-{k}.mod").exists():
        k += 1
    got = full.build(there[n - 1], path, title or f"idea {n}", other, seed)
    t = triggers(path)
    lines = [f"SONG {path}", f"{ideas.text(there[n - 1], n)}", f"second instrument: {got['second lead']}; new theme over {' '.join(got['chords'])}", f"{clock(t['seconds'])} in all, loops from {clock(t['loop_from'])}"]
    lines += [f"  position {p['at']:2}  {p['name']}" for p in got["pieces"]]
    lines += [f"  @{name}: {q['seconds']:.1f} s, " + ("then stops" if q["ends"] else "loops") for name, q in t["sections"].items()]
    return "\n".join(lines + ["moods: " + ", ".join(f"{q['mood']} {clock(q['at'])}" for q in t["moods"])])


def seconds_in(idea):
    """Where its second part starts."""
    return ideas.BARS * feels.bar_rows(idea["groove"]) * feels.row_seconds(idea["groove"], idea["bpm"])


def listing(folder):
    out = []
    for n, idea in enumerate(read(folder), 1):
        out.append(ideas.text(idea, n) + (f" (chords of {idea['mixed'][0]}, melody of {idea['mixed'][1]})" if "mixed" in idea else "") + f"\n   {folder / f'{n}.mod'}")
    return "\n".join(out)


def line_of(keys, k, line):
    """One key while a line is typed: (the line so far, None or how it ended). Dictated or pasted text comes in one go, and a new line inside it is only a space."""
    if k == "\x1b":
        return line, "never mind"
    if k in ("\n", "\r"):
        if not keys.waiting and not select.select([keys.fd], [], [], 0.04)[0]:
            return line, "done"
        k = " "
    if k in ("\x7f", "\b"):
        return line[:-1], None
    if k == "\x15":
        return "", None
    return (line + k if k.isprintable() and len(k) == 1 else line), None


def screen(folder):
    ask, player, changes = json.loads((folder / "request.json").read_text()), Player(), []
    kept = {int(n): t for n, t in _there(folder, "kept.json").items()}
    likes = {int(q["idea"].rsplit("/", 1)[1]): q["like"] for q in taste() if q["idea"].startswith(folder.name + "/")}
    at, mixing, message, outcome = 1, None, "", {"status": "cancelled"}
    writing = where = None

    def draw():
        there, said, wide, lines = read(folder), comments(folder), max(40, os.get_terminal_size().columns - 8), ["", f'IDEAS   {ask["title"] + ": " if ask.get("title") else ""}"{ask["words"]}"', ""]
        for n, idea in enumerate(there, 1):
            mark = {1: "+", -1: "-"}.get(likes.get(n), " ")
            size = player.length
            now = f"   {clock(player.at)} of {clock(size)}" if player.path == str(folder / f"{n}.mod") and player.at is not None else "   getting ready" if player.path == str(folder / f"{n}.mod") else ""
            lines.append(f" {'>' if n == at else ' '} {n} {mark} {ideas.names(idea)}, {idea['bpm']} BPM, {idea['groove']} beat, {idea['sound']}, {ideas.about(idea)}" + (f"   (chords of {idea['mixed'][0]}, melody of {idea['mixed'][1]})" if "mixed" in idea else "") + ("   KEPT" if n in kept else "") + now)
            if n == at:
                lines.append(f"        first part {ideas.changes(idea, 'verse')}     second part {ideas.changes(idea, 'chorus')}")
            for q in said.get(str(n), []):
                note = textwrap.wrap(f'"{q["text"]}"' + (f" ({q['where']})" if q["where"] else ""), wide - 8)
                lines += ["        " + s for s in (note if n == at else note[:1])]
        if mixing is not None:
            lines += ["", "MIX: press the number of the idea whose CHORDS you want" if not mixing else f"MIX: chords of {mixing[0]}. Now the number of the idea whose MELODY you want"]
        if writing is not None:
            mark = {1: "What do you like about", -1: "What don't you like about"}.get(likes.get(at), "What do you think of")
            return show([*lines, "", *textwrap.wrap(f"{mark} idea {at}? {writing}_", wide), "", "Type or dictate it.   ENTER  save      ESC  never mind      (the music plays on)"])
        show([*lines, "", player.error or message, "", f"1-{len(there)}  hear one      SPACE  play or stop      C  jump to the second part", "+  I like it       -  not for me          W  write why, or anything about it",
              "K  keep it         M  mix two of them     N  more like the ones I like", "ENTER  done"])

    try:
        with Keys() as keys:
            while True:
                player.look()
                draw()
                k = keys.get(0.25)
                there = read(folder)
                if not k:
                    continue
                if writing is not None:
                    while True:  # all that has come in, before drawing again
                        writing, end = line_of(keys, k, writing)
                        if end or not (k := keys.get(0)):
                            break
                    if end == "done" and writing.strip():
                        comment(folder, at, writing.strip(), where)
                        changes.append(f'wrote about idea {at}{f" ({where})" if where else ""}: "{writing.strip()}"')
                        message = "Saved."
                    if end:
                        writing = None
                    continue
                message = ""
                if k.isdigit() and 1 <= int(k) <= len(there):
                    n = int(k)
                    if mixing is None:
                        at = n
                        player.play(folder / f"{n}.mod")
                    elif not mixing:
                        mixing = [n]
                    elif n != mixing[0]:
                        chords, mixing = mixing[0], None
                        try:
                            message = "Mixing..."
                            draw()
                            add_mix(folder, chords, n)
                            at, message = len(there) + 1, ""
                            changes.append(f"mixed the chords of {chords} with the melody of {n}: idea {at}")
                            player.play(folder / f"{at}.mod")
                        except ValueError as e:
                            message = str(e).capitalize()
                elif k == "\x1b" and mixing is not None:
                    mixing = None
                elif k in ("\x1b[A", "\x1b[B"):
                    at = (at - 1 + (1 if k == "\x1b[B" else -1)) % len(there) + 1
                elif k == " ":
                    if player.path:
                        player.stop()
                    else:
                        player.play(folder / f"{at}.mod")
                elif k in "cC":
                    player.play(folder / f"{at}.mod", seconds_in(there[at - 1]))
                elif k in "mM":
                    mixing, message = [], ""
                elif k in ("+", "=", "-"):
                    likes[at] = 1 if k != "-" else -1
                    judge(folder, at, likes[at])
                    changes.append(f"{'liked' if likes[at] > 0 else 'did not like'} idea {at}")
                    message = "W  write why (it helps the next ones)"
                elif k in "wW" and mixing is None:
                    writing, where = "", ""
                    if player.path == str(folder / f"{at}.mod") and player.at is not None:  # which moment they mean
                        where = f"at {clock(player.at)}, {'first' if player.at < seconds_in(there[at - 1]) else 'second'} part"
                elif k in "kK" and at not in kept:
                    kept[at] = keep(folder, at)
                    likes[at] = 1
                    judge(folder, at, 1)
                    changes.append(f'kept idea {at} in the library as "{kept[at]}"')
                    message = f'Kept in your library as "{kept[at]}"'
                elif k in "nN":
                    message = "Writing more, about 15 seconds..."
                    draw()
                    try:
                        fresh(folder, min(4, max(1, MOST - len(there))))
                        at, message = len(there) + 1, ""
                        changes.append(f"asked for more: ideas {at} to {len(read(folder))}")
                    except ValueError as e:
                        message = str(e).capitalize()
                elif k in ("\n", "\r", "\x1b"):
                    outcome = {"status": "kept", "result": {"changes": changes}}
                    return
    except KeyboardInterrupt:
        pass
    finally:
        player.close()
        write(folder, "outcome.json", outcome)
