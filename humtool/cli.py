"""Commands for the composing agent. Run `./hum --help`."""
import argparse
import json
import os
import re
import shlex
import subprocess
import sys
import time
from datetime import datetime
from pathlib import Path

HOME = Path(__file__).resolve().parent.parent
TAKES = Path(os.environ.get("HUM_TAKES") or HOME / "takes")


DEFAULT_FIX = 10


def reading_options(p, fresh):
    d = (lambda v: v) if fresh else (lambda v: None)
    p.add_argument("--key", default=d(None), help="the song's key, like Am or F#: notes lean towards it and its root is played in the count-in")
    p.add_argument("--to-key", default=d(None), help="move the whole tune to this root, for a tune hummed in any key")
    p.add_argument("--fix", type=int, choices=range(11), default=d(DEFAULT_FIX), metavar="0-10", help="how much to correct: 0 as sung, 10 fully polished to key, chords and beat")
    p.add_argument("--slides", choices=["snap", "roll"], default=d("snap"), help="roll: keep the slides into notes, as tracker effects")
    p.add_argument("--step", type=int, default=d(None), help="allow notes only every N rows (2 = eighth notes)")
    p.add_argument("--part", choices=["melody", "bass", "pad"], default=d("melody"), help="chooses the octave")
    p.add_argument("--octave", type=int, default=d(0), help="move up or down by octaves from there")
    p.add_argument("--sample", type=int, default=1, help="sample number to write in the cells")
    p.add_argument("--json", action="store_true", help="print everything as JSON")


def find(name):
    takes = sorted(p.parent for p in TAKES.glob("*/outcome.json") if (o := json.loads(p.read_text()))["status"] == "kept" and "notes" in o["result"])
    if name in (None, "last"):
        if not takes:
            sys.exit("There are no kept takes yet.")
        return takes[-1]
    for t in takes:
        if t.name == name:
            return t
    sys.exit(f"No kept take called {name}. See: hum list")


def output(result, name, args):
    from .sheet import sheet

    print(json.dumps(result, indent=1, default=float) if args.json else sheet(result, name, args.sample))
    over = json.loads((TAKES / name / "request.json").read_text()).get("over")
    if over and result["notes"] and not args.json and Path(over).exists():
        from .song import room

        sung = result["places"][result["notes"][0]["row"]:result["notes"][-1]["end_row"]]
        print("", f"Room in {Path(over).name} where this was sung:", *room(over, sung), sep="\n")


def claim(folder):
    """Makes this new takes folder, or one beside it if another command took the name in the same second."""
    stamp, n, new = folder.name[:15], 2, folder
    while True:
        try:
            new.mkdir(parents=True)
            return new
        except FileExistsError:
            new, n = folder.with_name(f"{stamp}-{n}{folder.name[15:]}"), n + 1


def run_screen(folder):
    kind = json.loads((folder / "request.json").read_text()).get("kind")
    if kind == "beat":
        from .beat import screen
    elif kind == "chords":
        from .strum import screen
    elif kind == "steps":
        from .sequencer import screen
    elif kind == "keys":
        from .keyboard import screen
    elif kind == "noodle":
        from .noodle_screen import screen
    elif kind == "library":
        from .shelf import screen
    elif kind == "ideas":
        from .idea_screen import screen
    elif kind == "triggers":
        from .marker import screen
    elif kind == "percussion":
        from .palette import screen
    elif json.loads((folder / "request.json").read_text()).get("over"):
        from .sections import screen
    else:
        from .screen import screen
    screen(folder)


def open_screen(folder):
    """Opens the screen beside the agent (Herdr) or in this terminal. Returns the pane, if any."""
    command = f"{shlex.quote(str(HOME / 'hum'))} screen {shlex.quote(str(folder))}"
    if os.environ.get("HERDR_ENV") == "1" and os.environ.get("HERDR_PANE_ID"):
        r = subprocess.run(["herdr", "pane", "split", "--current", "--direction", "down", "--cwd", str(HOME), "--focus"],
                           capture_output=True, text=True)
        if r.returncode:
            sys.exit(f"Could not open the screen: {r.stderr.strip()}")
        pane = json.loads(r.stdout)["result"]["pane"]["pane_id"]
        # `exec` closes the pane when the take is over
        subprocess.run(["herdr", "pane", "run", pane, "exec " + command], check=True, capture_output=True)
        subprocess.run(["herdr", "pane", "focus", "--current", "--direction", "down"], capture_output=True)  # keys go to the screen
        return pane
    if sys.stdin.isatty() and sys.stdout.isatty():
        run_screen(folder)
        return None
    print(f"Ask the user to run this in a terminal: {command}", file=sys.stderr, flush=True)
    return None


def take(args):
    from .listen import parse_key, scale

    if args.again:
        folder = sorted(TAKES.glob("*/sections.json"))[-1:] if args.again == "last" else [TAKES / args.again / "sections.json"]
        if not folder or not folder[0].exists():
            sys.exit("There are no saved section takes to open again.")
        folder = folder[0].parent
        has_sound(folder)
        (folder / "outcome.json").unlink(missing_ok=True)  # written again when the user leaves the screen
        outcome = wait_for(folder, args.wait, f"hum read {folder.name}")
        return output(outcome["result"], folder.name, args)
    if args.section and not args.over:
        sys.exit("--section needs --over SONG.mod")
    try:
        for k in (args.key, args.to_key):
            if k:
                parse_key(k)
    except ValueError as e:
        sys.exit(str(e))
    if not 32 <= args.bpm <= 255 or not 1 <= args.speed <= 31:
        sys.exit("The tempo must be 32 to 255 BPM and the speed 1 to 31.")
    label = "-" + re.sub(r"[^a-z0-9]+", "-", args.name.lower()).strip("-") if args.name else ""
    folder = TAKES / (datetime.now().strftime("%Y%m%d-%H%M%S") + label)
    folder = claim(folder)
    ask = {k: getattr(args, k) for k in ("bpm", "speed", "beat", "key", "to_key", "fix", "slides", "step", "part", "octave", "max_seconds")}
    ask["bar_beats"] = args.bar_beats
    if args.guitar:
        ask |= {"plucked": True, "verb": "play"}
    if args.cue:
        ask["cues"] = sorted([int(c.split(":", 1)[0]), c.split(":", 1)[1].strip()] for c in args.cue)
    if args.over:
        from . import audio, song

        try:
            music, plain, facts = song.backing(args.over, audio.RATE, args.pattern, args.mute, args.guide)
            if any(not 0 <= int(a) < int(b) <= len(facts["rows"]) for a, b, _ in args.section):
                raise ValueError(f"Sections must lie within rows 0 to {len(facts['rows'])}.")
        except (ValueError, OSError) as e:
            folder.rmdir()
            sys.exit(str(e))
        if facts["left_out"] > 0.1:
            print(f"The tempo changes in this song: {facts['left_out']:.0f} seconds of it are left out.", file=sys.stderr, flush=True)
        audio.save(folder / "backing.wav", plain)
        if args.guide:
            audio.save(folder / "guide.wav", music)
            ask["guide"] = True
        args.bpm = facts["bpm"]
        ask["sections"] = [[int(a), int(b), name.strip()] for a, b, name in args.section]
        ask |= {"over": str(Path(args.over).resolve()), "bpm": facts["bpm"], "speed": facts["speed"],
                "places": facts["rows"],
                "chords": [] if song.only_drums(args.over, facts["rows"]) else song.chords(plain, audio.RATE, facts["speed"] * 2.5 / facts["bpm"], len(facts["rows"]), args.beat, scale(parse_key(args.key)) if args.key else None), "max_seconds": facts["seconds"] + 0.6}
    ask["title"] = args.say or f"Hum a {args.part}"
    (folder / "request.json").write_text(json.dumps(ask, indent=1))
    outcome = wait_for(folder, args.wait, f"hum read {folder.name}")
    if outcome["result"]["bpm"] != args.bpm:
        print(f"TEMPO: the user chose {outcome['result']['bpm']:g} BPM, not {args.bpm:g}. The song needs that tempo for this to sound as hummed.")
    output(outcome["result"], folder.name, args)


def wait_for(folder, wait, later):
    """Opens the screen and waits until the user keeps something."""
    pane = open_screen(folder)
    end = time.monotonic() + wait
    done = folder / "outcome.json"
    checked = time.monotonic()
    while not done.exists():
        if time.monotonic() > end:
            sys.exit(f"Still waiting: the screen is open. When the user is done, run: {later}")
        if pane and time.monotonic() - checked > 5:
            checked = time.monotonic()
            if subprocess.run(["herdr", "pane", "get", pane], capture_output=True).returncode and not done.exists():
                sys.exit("The screen was closed before a take was kept.")
        time.sleep(0.2)
    outcome = json.loads(done.read_text())
    if outcome["status"] != "kept" and outcome.get("triggers"):
        sys.exit(f"The user left before saving. Their {outcome['triggers']} change(s) are kept; open them again with: hum triggers --again {folder.name}")
    if outcome["status"] != "kept" and outcome.get("takes"):
        sys.exit(f"The user left before finishing. Their {outcome['takes']} take(s) are saved; open them again with: hum {'sequence' if (folder / 'grid.json').exists() else 'keys' if (folder / 'keys.json').exists() else 'noodle' if (folder / 'noodle.json').exists() else 'take'} --again {folder.name}")
    if outcome["status"] != "kept":
        sys.exit("The user chose not to record now.")
    return outcome


def chords(args):
    from . import audio, song
    from .guitar import free_voice

    newest = sorted((HOME / "beats").glob("*.mod"), key=lambda p: p.stat().st_mtime)
    over = Path(args.over) if args.over else newest[-1] if newest else sys.exit("There is no beat yet. Start with: hum beat")
    slug = re.sub(r"[^a-z0-9]+", "-", (args.name or over.stem + "-chords").lower()).strip("-") or "chords"
    try:
        if not free_voice(over):
            sys.exit(f"All the voices of {over.name} are in use: there is no room for chords.")
        _, plain, facts = song.backing(over, audio.RATE)
    except (ValueError, OSError) as e:
        sys.exit(str(e))
    if facts["left_out"] > 0.1:
        sys.exit("The tempo changes in this song. Chords need a song with one tempo.")
    folder = TAKES / (datetime.now().strftime("%Y%m%d-%H%M%S") + "-" + slug)
    folder = claim(folder)
    audio.save(folder / "backing.wav", plain)
    ask = {"kind": "chords", "name": slug, "over": str(over.resolve()), "bpm": facts["bpm"], "speed": facts["speed"], "beat": args.beat,
           "bar_beats": args.bar_beats, "places": facts["rows"], "max_seconds": facts["seconds"] + 0.6, "title": args.say or f"Strum chords over {over.stem}"}
    (folder / "request.json").write_text(json.dumps(ask, indent=1))
    from .strum import text

    print(text(wait_for(folder, args.wait, f"cat {folder}/outcome.json")))


def sequence(args):
    from .sequencer import text

    if args.again:
        found = sorted(p for p in TAKES.glob("*/grid.json") if args.again in ("last", p.parent.name))
        if not found:
            sys.exit("There is no saved beat to open again.")
        folder = found[-1].parent
        (folder / "outcome.json").unlink(missing_ok=True)  # written again when the user leaves the screen
    else:
        slug = re.sub(r"[^a-z0-9]+", "-", (args.name or "beat").lower()).strip("-") or "beat"
        ask = {"kind": "steps", "name": slug, "bpm": args.bpm, "speed": 6, "rows": 16 * args.bars, "title": args.say or "Drum grid"}
        folder = TAKES / (datetime.now().strftime("%Y%m%d-%H%M%S") + "-" + slug)
        if args.over:
            from . import audio, song

            try:
                _, plain, facts = song.backing(args.over, audio.RATE)
            except (ValueError, OSError) as e:
                sys.exit(str(e))
            row = facts["speed"] * 2.5 / facts["bpm"]
            a, b = args.from_row, args.from_row + 16 * args.bars
            if b > len(facts["rows"]):
                sys.exit(f"The song has only {len(facts['rows'])} rows.")
            folder = claim(folder)
            audio.save(folder / "song.wav", plain[round(a * row * audio.RATE):round(b * row * audio.RATE)])
            ask |= {"over": str(Path(args.over).resolve()), "bpm": facts["bpm"], "speed": facts["speed"], "from_row": a}
        folder.mkdir(parents=True, exist_ok=True)
        (folder / "request.json").write_text(json.dumps(ask, indent=1))
    print(text(wait_for(folder, args.wait, f"cat {folder}/outcome.json")))


def keys(args):
    if args.refit:
        from .keyboard import refit

        try:
            path, short = refit(TAKES / args.refit, args.tracks, args.name or args.refit.split("-", 2)[-1])
        except (ValueError, OSError) as e:
            sys.exit(str(e))
        print(f"Saved as {path}. {short} ringing notes stop a little early to fit.")
        return
    from .keyboard import text

    if args.again:
        found = sorted(p for p in TAKES.glob("*/keys.json") if args.again in ("last", p.parent.name))
        if not found:
            sys.exit("There are no saved keyboard takes to open again.")
        folder = found[-1].parent
        (folder / "outcome.json").unlink(missing_ok=True)  # written again when the user leaves the screen
    else:
        if not 32 <= args.bpm <= 255:
            sys.exit("The tempo must be 32 to 255 BPM.")
        slug = re.sub(r"[^a-z0-9]+", "-", (args.name or "keys").lower()).strip("-") or "keys"
        ask = {"kind": "keys", "name": slug, "bpm": args.bpm, "speed": 6, "beat": 4, "bars": args.bars, "sound": args.sound, "title": args.say or "Keyboard"}
        folder = TAKES / (datetime.now().strftime("%Y%m%d-%H%M%S") + "-" + slug)
        if args.over:
            from . import audio, song

            try:
                _, plain, facts = song.backing(args.over, audio.RATE)
            except (ValueError, OSError) as e:
                sys.exit(str(e))
            if any(not 0 <= int(a) < int(b) <= len(facts["rows"]) for a, b, _ in args.section):
                sys.exit(f"Sections must lie within rows 0 to {len(facts['rows'])}.")
            folder = claim(folder)
            audio.save(folder / "song.wav", plain)
            ask |= {"over": str(Path(args.over).resolve()), "bpm": facts["bpm"], "speed": facts["speed"], "places": facts["rows"], "voice_level": facts["voice_level"], "tracks": args.tracks,
                    "sections": [[int(a), int(b), n.strip()] for a, b, n in args.section]}
        elif args.section:
            sys.exit("--section needs --over SONG.mod")
        folder.mkdir(parents=True, exist_ok=True)
        (folder / "request.json").write_text(json.dumps(ask, indent=1))
    outcome, ask = wait_for(folder, args.wait, f"hum keys --again {folder.name}"), json.loads((folder / "request.json").read_text())
    print(text(outcome, ask))
    if ask.get("over") and Path(ask["over"]).exists():
        from .song import room

        for part in outcome["result"]["keys"]:
            print("", f"Room in {Path(ask['over']).name} during {part['name']}:", *room(ask["over"], ask["places"][part["start"]:part["end"]]), sep="\n")


def noodle(args):
    from .noodle_screen import text

    if args.again:
        found = sorted(p for p in TAKES.glob("*/noodle.json") if args.again in ("last", p.parent.name))
        if not found:
            sys.exit("There is no saved noodling to open again.")
        folder = found[-1].parent
        (folder / "outcome.json").unlink(missing_ok=True)  # written again when the user leaves the screen
    else:
        if args.bpm and not 40 <= args.bpm <= 200:
            sys.exit("The tempo must be 40 to 200 BPM.")
        slug = re.sub(r"[^a-z0-9]+", "-", (args.name or "noodle").lower()).strip("-") or "noodle"
        folder = claim(TAKES / (datetime.now().strftime("%Y%m%d-%H%M%S") + "-" + slug))
        (folder / "request.json").write_text(json.dumps({"kind": "noodle", "name": slug, "bpm": 100, "fixed_bpm": args.bpm, "speed": 6, "beat": 4, "bars": 4, "sound": args.sound, "with": args.on,
                                                         "title": args.say or "Noodle: play it over and over, and I'll work out what you mean"}, indent=1))
    outcome, ask = wait_for(folder, args.wait, f"hum noodle --again {folder.name}"), json.loads((folder / "request.json").read_text())
    print(text(outcome, ask))


def ideas(args):
    from . import idea_screen

    if args.notes:
        return print(idea_screen.all_comments(TAKES))
    try:
        if args.again:
            folder = max(TAKES.glob("*-ideas"), default=None) if args.again == "last" else TAKES / Path(args.again).name
            if not folder or not (folder / "ideas.json").exists():
                sys.exit("There are no such ideas.")
            (folder / "outcome.json").unlink(missing_ok=True)
        else:
            if not args.words:
                sys.exit('Give some words, like: hum ideas "rainy night, hopeful, driving, 90s"')
            folder = TAKES / (datetime.now().strftime("%Y%m%d-%H%M%S") + "-ideas")
            folder = claim(folder)
            made = {k: getattr(args, k) for k in ("mode", "bpm", "groove", "sound", "lead", "voices", "style", "scale", "theme", "backing") if getattr(args, k)}
            (folder / "request.json").write_text(json.dumps({"kind": "ideas", "words": " ".join(args.words), "made": made, "title": args.title, "tags": args.tag}, indent=1))
            if args.riffs:
                odd, args.no_screen = idea_screen.fresh_riffs(folder, args.riffs, args.count or 20, args.seed), True
            else:
                odd = idea_screen.fresh(folder, args.count or 4, args.seed)
            if odd:
                print(f"Words it does not know (say what they mean with --mode, --scale, --bpm, --groove, --sound, --lead): {', '.join(odd)}")
        if args.song:
            if not args.again:
                sys.exit("--song needs --again TAKE")
            return print(idea_screen.whole_song(folder, args.song, args.lead, args.title, args.seed or 1))
        if args.mix:
            idea_screen.add_mix(folder, *args.mix)
    except (ValueError, LookupError) as e:
        sys.exit(str(e).strip("'\""))
    print(f"IDEAS {folder.name}\n" + (idea_screen.listing(folder) if not args.riffs else (folder / "riffs.txt").read_text() + f"\nTo hear them, one to a pattern: {folder / 'riffs.mod'}"), flush=True)
    if not args.no_screen:
        for line in wait_for(folder, args.wait, f"cat {folder}/outcome.json")["result"]["changes"] or ["The user kept nothing."]:
            print("- " + line)


def browse(args):
    from . import library

    try:
        project = library.get(args.project)["name"] if args.project else None
    except LookupError as e:
        sys.exit(str(e).strip("'\""))
    folder = TAKES / (datetime.now().strftime("%Y%m%d-%H%M%S") + "-library")
    folder = claim(folder)
    (folder / "request.json").write_text(json.dumps({"kind": "library", "shelf": args.shelf, "project": project, "words": " ".join(args.words)}, indent=1))
    changes = wait_for(folder, args.wait, f"cat {folder}/outcome.json")["result"]["changes"]
    print("The user changed:\n" + "\n".join("- " + c for c in changes) if changes else "The user looked around and changed nothing.")


def triggers(args):
    from . import audio, library, song
    from .marker import clock, name, text

    if args.again:
        found = sorted(p for p in TAKES.glob("*/triggers.json") if args.again in ("last", p.parent.name))
        if not found:
            sys.exit("There are no saved triggers to open again.")
        folder = found[-1].parent
        (folder / "outcome.json").unlink(missing_ok=True)
    else:
        if not args.song:
            sys.exit("Which song? Give a .mod file or a name from the library.")
        try:
            path, title = Path(args.song), Path(args.song).stem
            if path.suffix != ".mod":
                entry = library.get(args.song)
                path, title = library.current(entry), entry["title"]
                if not path:
                    raise ValueError(f"{title} has no song file yet")
            if args.list:
                t = song.triggers(path)
                rows = [(m["at"], "mood", m["mood"]) for m in t["moods"]] + [(h["at"], "hit", f"{name('hit', h['hit'])} ({h['hit']})") for h in t["hits"]]
                print("\n".join(f"{clock(at):>7}  {kind:5}{what}" for at, kind, what in sorted(rows)) or "No moods or hits yet.")
                print("\n".join(f"section {n}: position {s['position']}, {s['seconds']:.1f} s" for n, s in t["sections"].items()))
                return
            x = song.whole(path, audio.RATE)
        except (LookupError, ValueError, OSError) as e:
            sys.exit(str(e).strip("'\""))
        slug = library.slug(args.name or title)
        folder = TAKES / (datetime.now().strftime("%Y%m%d-%H%M%S") + "-" + slug + "-triggers")
        folder = claim(folder)
        audio.save(folder / "song.wav", x * 0.6 / max(float(abs(x).max()), 1e-6))
        (folder / "request.json").write_text(json.dumps({"kind": "triggers", "name": slug, "title": title, "song": str(path.resolve())}, indent=1))
    print(text(wait_for(folder, args.wait, f"hum triggers --again {folder.name}")["result"]))


def percussion(args):
    folder = TAKES / (datetime.now().strftime("%Y%m%d-%H%M%S") + "-percussion")
    folder = claim(folder)
    ask = {"kind": "percussion", "row": 15 / args.bpm, "title": args.say or "Percussion: which sounds do you like?"}
    (folder / "request.json").write_text(json.dumps(ask, indent=1))
    stars = wait_for(folder, args.wait, f"cat {folder}/outcome.json")["stars"]
    print("The user starred: " + (", ".join(stars) or "nothing"))


def beat(args):
    if not 32 <= args.bpm <= 255 or not 1 <= args.speed <= 31:
        sys.exit("The tempo must be 32 to 255 BPM and the speed 1 to 31.")
    slug = re.sub(r"[^a-z0-9]+", "-", (args.name or "beat").lower()).strip("-") or "beat"
    folder = TAKES / (datetime.now().strftime("%Y%m%d-%H%M%S") + "-" + slug)
    folder = claim(folder)
    ask = {k: getattr(args, k) for k in ("bpm", "speed", "beat", "bar_beats", "max_seconds")}
    ask |= {"kind": "beat", "name": slug, "learn": args.learn, "verb": "beatbox", "title": args.say or "Beatbox a drum beat, a few bars of it"}
    (folder / "request.json").write_text(json.dumps(ask, indent=1))
    from .beat import text

    print(text(wait_for(folder, args.wait, f"cat {folder}/outcome.json")))


def has_sound(folder):
    """Stops with a clear message if a take's recordings are gone; the notes are still there."""
    if not any(folder.glob("raw*.wav")):
        sys.exit(f"The recordings of {folder.name} were deleted, so it can't be read again. The notes that were found are in {folder}/outcome.json")


def reread(args):
    from . import audio
    from .listen import listen

    folder = find(args.take)
    has_sound(folder)
    ask = json.loads((folder / "request.json").read_text())
    kept = json.loads((folder / "outcome.json").read_text())
    if "sections" in kept["result"]:
        from . import sections

        studio = sections.Studio(folder)
        changes = {k: v for k in ("key", "to_key", "fix", "slides", "step", "part", "octave") if (v := getattr(args, k)) is not None}
        result = sections.reread(folder, studio.ask, studio.sections, changes)
        if result is None:
            sys.exit("No notes were found with those settings.")
        if args.play:
            audio.save(folder / "heard.wav", audio.tune(result, studio.song(0, result["rows"], "backing.wav")))
            audio.play(folder / "heard.wav").wait()
        return output(result, folder.name, args)
    n = kept["attempt"]
    for k in ("key", "to_key", "fix", "slides", "step", "part", "octave"):
        if getattr(args, k) is not None:
            ask[k] = getattr(args, k)
    x, rate = audio.load(folder / f"raw{n}.wav")
    saved = json.loads((folder / f"raw{n}.json").read_text())
    zero, ask["bpm"], ask["skip"] = saved["zero"], saved.get("bpm", ask["bpm"]), saved.get("skip", 0)
    from .screen import options, sound

    result = listen(x[:, 0], rate, zero, **options(ask))
    if args.play and result["notes"]:
        audio.save(folder / "heard.wav", sound(folder, result, ask))
        audio.play(folder / "heard.wav").wait()
    output(result, folder.name, args)


def listing(_):
    for p in sorted(TAKES.glob("*/outcome.json")):
        o = json.loads(p.read_text())
        if o["status"] == "kept":
            r = o["result"]
            if "stars" in r:
                continue
            if "steps" in r:
                print(f"{p.parent.name}  drum grid, {r['steps']['rows'] // 16} bar loop, {r['steps']['bpm']:g} BPM, {o['song'] or 'over a song'}")
                continue
            if "keys" in r:
                print(f"{p.parent.name}  keyboard, {', '.join(s['name'] for s in r['sounds'])}, {r['bpm']:g} BPM, {o['song'] or 'over a song'}")
                continue
            if "strums" in r:
                print(f"{p.parent.name}  chords, {r['loop']} bar loop, {r['bpm']:g} BPM, {o['song']}")
                continue
            if "loop" in r:
                print(f"{p.parent.name}  beat, {r['loop']} bar loop, {r['bpm']:g} BPM, {o['song']}")
                continue
            print(f"{p.parent.name}  {r['part']}, {len(r['notes'])} notes, {r['key']['used']}, {r['bpm']:g} BPM")


def section(text):
    m = re.fullmatch(r"(\d+)-(\d+):(.+)", text)
    if not m:
        raise argparse.ArgumentTypeError("write it like 64-192:Pre-chorus")
    return m.groups()


def main():
    p = argparse.ArgumentParser(prog="hum", description="Hum a tune; get clean tracker notes and what was really sung. It never writes to a song.")
    sub = p.add_subparsers(dest="command", required=True)
    t = sub.add_parser("take", help="open the recording screen, wait for the user, print the clue sheet")
    t.add_argument("--bpm", type=float, default=125)
    t.add_argument("--speed", type=int, default=6, help="ticks per row, as in the song")
    t.add_argument("--beat", type=int, default=4, help="rows per click")
    t.add_argument("--bar-beats", type=int, default=4, help="beats per bar: 3 for a waltz")
    t.add_argument("--over", metavar="SONG.mod", help="play this song while the user sings; its tempo is used and rows match it")
    t.add_argument("--pattern", type=int, help="with --over: only this pattern")
    t.add_argument("--mute", type=lambda v: [int(q) for q in v.split(",")], default=[], help="with --over: voices to silence, like 3,4")
    t.add_argument("--guitar", action="store_true", help="single notes picked on a guitar, not a voice")
    t.add_argument("--guide", type=int, help="with --over: the voice playing the melody to sing along with; the user can turn it off, and playback leaves it out")
    t.add_argument("--section", action="append", default=[], type=section, metavar="FROM-TO:NAME", help="with --over: a section to choose, by rows counted from the start of the song, like 64-192:Pre-chorus (TO is not included); may be repeated")
    t.add_argument("--again", metavar="TAKE", help="open the section screen of an earlier take again, with its takes ('last' for the newest)")
    t.add_argument("--cue", action="append", metavar="ROW:TEXT", help="words to show from that row on; may be repeated")
    t.add_argument("--say", help="what to show the user, like 'Hum the chorus melody'")
    t.add_argument("--name", help="a short name for the take")
    t.add_argument("--max-seconds", type=float, default=90)
    t.add_argument("--wait", type=float, default=570, help="seconds to wait for the user")
    reading_options(t, True)
    t.set_defaults(run=take)
    b = sub.add_parser("beat", help="the user beatboxes; it becomes a drum loop and a .mod to play along with (first time: teaches it their sounds)")
    b.add_argument("--bpm", type=float, default=100)
    b.add_argument("--speed", type=int, default=6)
    b.add_argument("--beat", type=int, default=4, help="rows per click")
    b.add_argument("--bar-beats", type=int, default=4)
    b.add_argument("--name", help="a short name for the beat")
    b.add_argument("--say", help="what to show the user")
    b.add_argument("--learn", action="store_true", help="teach the four sounds again")
    b.add_argument("--max-seconds", type=float, default=90)
    b.add_argument("--wait", type=float, default=570)
    b.set_defaults(run=beat)
    g = sub.add_parser("sequence", help="the drum grid: the user places hits or beatboxes a low and a high sound; it becomes a loop and a .mod")
    g.add_argument("--bpm", type=float, default=100)
    g.add_argument("--bars", type=int, choices=[1, 2, 4, 8], default=2)
    g.add_argument("--name", help="a short name for the beat")
    g.add_argument("--over", metavar="SONG.mod", help="make it over this song; the hits are printed for you to add, the song is not changed")
    g.add_argument("--from-row", type=int, default=0, help="with --over: where in the song the loop starts, in rows")
    g.add_argument("--again", metavar="TAKE", help="open an earlier grid again ('last' for the newest)")
    g.add_argument("--say", help="what to show the user")
    g.add_argument("--wait", type=float, default=570)
    g.set_defaults(run=sequence)
    k = sub.add_parser("noodle", help="the user plays or sings something over and over, with no click and as unevenly as they like; the tool finds the tune in it, with its rhythm and tempo")
    k.add_argument("--on", choices=["keys", "guitar", "voice"], default="keys", help="what they play; they can change it on the screen too")
    k.add_argument("--sound", help="the sound to start with, like piano or organ")
    k.add_argument("--bpm", type=float, help="only if the tempo is already known; otherwise it is found")
    k.add_argument("--name", help="a short name for the tune")
    k.add_argument("--again", metavar="TAKE", help="open earlier noodling again ('last' for the newest)")
    k.add_argument("--say", help="what to show the user")
    k.add_argument("--wait", type=float, default=570)
    k.set_defaults(run=noodle)
    k = sub.add_parser("keys", help="the user plays the computer's keys as a piano over a loop or a song; each time round is a take, and takes can be layered")
    k.add_argument("--bpm", type=float, default=100)
    k.add_argument("--bars", type=int, choices=[1, 2, 4, 8], default=4)
    k.add_argument("--over", metavar="SONG.mod", help="play over this song, with its own sounds to choose from too; what is kept goes into a copy of it, on free voices")
    k.add_argument("--section", action="append", default=[], type=section, metavar="FROM-TO:NAME", help="with --over: a part to loop, by rows from the start of the song (TO is not included); may be repeated")
    k.add_argument("--sound", help="the sound to start with, like organ or singer")
    k.add_argument("--name", help="a short name for the song")
    k.add_argument("--tracks", type=int, choices=range(1, 9), metavar="N", help="with --over: use at most this many voices of the song; ringing notes make room, the lowest last")
    k.add_argument("--refit", metavar="TAKE", help="no screen: put the part kept in that take on --tracks voices, in a new copy of the song")
    k.add_argument("--again", metavar="TAKE", help="open earlier keyboard takes again ('last' for the newest)")
    k.add_argument("--say", help="what to show the user")
    k.add_argument("--wait", type=float, default=570)
    k.set_defaults(run=keys)
    w = sub.add_parser("library", help="the user's library screen: look through songs, ideas, themes and voices, hear them, tag, note, star and rename them")
    w.add_argument("words", nargs="*", help="start with this search")
    w.add_argument("--shelf", choices=["songs", "ideas", "themes", "voices", "projects", "starred", "everything"])
    w.add_argument("--project", help="only this project")
    w.add_argument("--wait", type=float, default=570)
    w.set_defaults(run=browse)
    i = sub.add_parser("ideas", help="a few words in, a few short songs out (verse and chorus), written with the statistics of hit songs; the user listens, mixes and keeps")
    i.add_argument("words", nargs="*", help="like: rainy night, hopeful, driving, 90s")
    i.add_argument("--count", type=int)
    i.add_argument("--mode", choices=["major", "minor"])
    i.add_argument("--bpm", type=int)
    from . import band, feels

    i.add_argument("--style", choices=["hit", "level", "both"], help="a sung hit (the usual), an instrumental tune for a game level, or some of each")
    i.add_argument("--groove", choices=list(feels.GROOVES), help="the beat")
    i.add_argument("--scale", choices=list(feels.SCALES))
    i.add_argument("--theme", metavar="NAME", help="variations on this tune from the library, for a level")
    i.add_argument("--riffs", choices=["hook", "bass"], help="only two-bar hooks or bass riffs, as cells to paste and one .mod to hear, all in one key and beat (20, or --count); no screen")
    i.add_argument("--sound", choices=["piano", "electric piano", "strings", "organ", "harp"], help="what plays the chords")
    i.add_argument("--lead", choices=band.LEADS, help="what plays the tune (the singer for a hit)")
    i.add_argument("--voices", choices=["solo", "doubled", "duet"], help="one voice, the same voice doubled in the chorus, or a second voice below for the last half of it")
    i.add_argument("--backing", nargs="?", const=True, metavar="KEY", help="no tune: only beat, bass and chords, for the user to hum or play over (then: hum take --over N.mod); in this key, like Am, or in keys that suit a guitar")
    i.add_argument("--title", help="what the ideas are for, like 'Drying Yards'; kept ideas are named after it")
    i.add_argument("--tag", action="append", default=[], help="a tag for ideas that are kept; may be repeated")
    i.add_argument("--seed", type=int, help="the same number gives the same ideas")
    i.add_argument("--again", metavar="TAKE", help="open earlier ideas again ('last' for the newest)")
    i.add_argument("--mix", type=int, nargs=2, metavar=("CHORDS", "MELODY"), help="with --again: add an idea with the chords of one and the melody of another")
    i.add_argument("--song", type=int, metavar="N", help="with --again: make idea N into a whole song for a game: a loop with a second theme, mood cues, and hidden sections @final, @clear and @death; no screen")
    i.add_argument("--no-screen", action="store_true", help="only make the files")
    i.add_argument("--notes", action="store_true", help="what the user liked and disliked so far, and what they wrote about it; read this before making new ideas")
    i.add_argument("--wait", type=float, default=570)
    i.set_defaults(run=ideas)
    m = sub.add_parser("triggers", help="the user marks moods and hits for a game while a song plays; they go into a copy of it, silently")
    m.add_argument("song", nargs="?", help="a .mod file, or a name from the library")
    m.add_argument("--list", action="store_true", help="no screen: only print the triggers it has")
    m.add_argument("--name", help="a short name for the copy")
    m.add_argument("--again", metavar="TAKE", help="open earlier triggers again ('last' for the newest)")
    m.add_argument("--wait", type=float, default=570)
    m.set_defaults(run=triggers)
    q = sub.add_parser("percussion", help="the user tries the extra percussion sounds and stars the ones they like")
    q.add_argument("--bpm", type=float, default=125)
    q.add_argument("--say", help="what to show the user")
    q.add_argument("--wait", type=float, default=570)
    q.set_defaults(run=percussion)
    c = sub.add_parser("chords", help="the user strums a guitar over a beat; the chords go into a copy of that song")
    c.add_argument("--over", metavar="SONG.mod", help="the song to play along with (the newest beat if left out)")
    c.add_argument("--beat", type=int, default=4, help="rows per beat")
    c.add_argument("--bar-beats", type=int, default=4)
    c.add_argument("--name", help="a name for the new song")
    c.add_argument("--say", help="what to show the user")
    c.add_argument("--wait", type=float, default=570)
    c.set_defaults(run=chords)
    r = sub.add_parser("read", help="read a kept take again, looser or stricter, without singing again")
    r.add_argument("take", nargs="?", default="last")
    r.add_argument("--play", action="store_true", help="also play it to the user")
    reading_options(r, False)
    r.set_defaults(run=reread)
    from . import library, web

    w = sub.add_parser("web", help="the web page, on this computer only: songs, ideas and noodling with a mouse, and a place to talk to the agent")
    w.add_argument("what", nargs="?", choices=["serve", "listen", "say", "show"], default="serve", help="serve: start it (the usual). For the agent: listen prints what the user says and does there, say answers, show opens a library entry on the page")
    w.add_argument("words", nargs="*", help="what to say, or the name of what to show")
    w.add_argument("--port", type=int, default=web.PORT)
    w.add_argument("--no-open", action="store_true", help="don't open a browser")
    w.add_argument("--needed", action="store_true", help="with listen: wait in silence until something needs the agent, print everything new, and stop")
    w.add_argument("--once", action="store_true", help="with listen: print what is new and stop")
    w.add_argument("--version", type=int, default=0, help="with show: which version (0: the newest)")
    w.add_argument("--at", type=float, default=0, help="with show: seconds into the song")
    w.add_argument("--play", action="store_true", help="with show: start playing")
    w.set_defaults(run=web.command)
    lib = sub.add_parser("lib", help="the music library: ideas, songs, projects, themes and voices, with notes")
    library.parser(lib)
    lib.set_defaults(run=library.command)
    sub.add_parser("list", help="list the kept takes").set_defaults(run=listing)
    s = sub.add_parser("screen", help="the user's recording screen (opened by take)")
    s.add_argument("folder", type=Path)

    s.set_defaults(run=lambda a: run_screen(a.folder))
    args = p.parse_args()
    args.run(args)
