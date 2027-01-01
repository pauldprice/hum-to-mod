"""The player's beatbox screens: teaching the four sounds, then recording and fixing a beat."""
import json
import os
import re
import time
from pathlib import Path

import numpy as np

from . import audio, drums, kit
from .screen import Keys, meter, record, show, tempo_screen, write

HOME = Path(__file__).resolve().parent.parent
WANTED = 8
HINTS = {"kick": 'low and short, like "b" or "puh"', "snare": 'sharp, like "kah" or "pff"',
         "hat": 'tiny and short, like "t" or "ts"', "cymbal": 'long, like "tshhhhh"'}


def voice_folder():
    return Path(os.environ.get("HUM_VOICE") or HOME / "voice")


def taught(kind):
    """The features of the taught examples of one sound."""
    file = voice_folder() / f"{kind}.wav"
    if not file.exists():
        return []
    x, rate = audio.load(file)
    return [h[1] for h in drums.examples_of(x[:, 0], rate)]


def ear():
    examples = {k: taught(k) for k in drums.KINDS}
    return drums.Ear(examples) if all(len(v) >= 3 for v in examples.values()) else None


def learn_one(keys, kind):
    """Records one sound until enough were heard. False: the user wants to leave."""
    number, name, error = drums.KINDS.index(kind) + 1, kit.NAMES[kind].upper(), ""
    folder = voice_folder()
    folder.mkdir(parents=True, exist_ok=True)
    while True:
        audio.save(folder / "silence.wav", np.zeros(audio.RATE * 40))
        show(["", f"SOUND {number} of 4:  {name}", "", f"Make it {HINTS[kind]}.", "Any sound is fine, as long as the four are clearly different.",
              "", error or f"Press SPACE, then make it {WANTED} times, with a little gap after each.", "", "SPACE  start       ESC  not now"])
        k = keys.get(None)
        if k in ("\x1b", "q"):
            return False
        if k != " ":
            continue
        rec, heard, since, x = audio.Recorder(folder / "silence.wav"), 0, None, np.zeros(0)
        opened, quiet = time.monotonic(), int(0.35 * audio.RATE)  # the start of the recording holds the key press
        try:
            while time.monotonic() - opened < 38:
                pieces = list(rec.chunks)
                if pieces:
                    x = audio.best_mic(np.concatenate(pieces).astype(np.float32) / 32768)[quiet:]
                    heard = len(steady(x))
                show(["", f"SOUND {number} of 4:  {name}", "", "GO", "", "heard  " + "O " * min(heard, WANTED) + ". " * (WANTED - heard), "",
                      "mic " + meter(rec.level), "", "It stops by itself.    ESC  start over"])
                if heard >= WANTED:
                    since = since or time.monotonic()
                    if time.monotonic() - since > 0.7:  # let the last one ring out
                        break
                if keys.get(0.1) in ("\x1b", " "):
                    heard = -1
                    break
        finally:
            rec.stop()
            (folder / "silence.wav").unlink(missing_ok=True)
        if heard >= WANTED:
            audio.save(folder / f"{kind}.wav", x)
            return True
        error = "All right, from the top. SPACE when you are ready." if heard < 0 else f"I only heard {heard}. A bit louder or closer, please. SPACE to try again."


def steady(x):
    return drums.examples_of(x, audio.RATE) if len(x) and np.abs(x).max() > 0.02 else []


def learn(keys):
    """Teaches all four sounds and says how well they can be told apart."""
    todo = list(drums.KINDS)
    while True:
        for kind in todo:
            if not learn_one(keys, kind):
                return None
        show(["", "Comparing your sounds..."])
        knows = ear()
        lines, clear = [], True
        for i, (kind, (right, count, other)) in enumerate(knows.mixed_up().items()):
            good = right >= count - 1
            clear &= good
            lines.append(f"{i + 1}  {kit.NAMES[kind]:10} {right} of {count} clear" + ("" if good else f"   sounds like your {kit.NAMES[other]}"))
        while True:
            show(["", "I can tell your four sounds apart." if clear else "Some of your sounds are hard to tell apart.", "", *lines, "",
                  "SPACE  go on to the beat     1 2 3 4  teach that sound again", "" if clear else "Making them more different will help, but you can go on."])
            k = keys.get(None)
            if k == " ":
                return knows
            if k in ("\x1b", "q"):
                return None
            if k in tuple("1234"):
                todo = [drums.KINDS[int(k) - 1]]
                break


def drawing(result, at=None):
    """The loop as a drum grid. `at`: (row, line) of the cursor."""
    rows, bar, beat = result["loop"] * result["bar_rows"], result["bar_rows"], result["rows_per_beat"]
    lines, wide = [], max(1, 64 // bar) * bar
    for part in range(0, rows, wide):
        these = range(part, min(rows, part + wide))
        for kind in reversed(drums.KINDS):
            text = ""
            for r in these:
                text += "|" if r % bar == 0 else ""
                mark = drums.LETTER[kind] if kind in result["grid"].get(r, {}) else ":" if r % beat == 0 else "."
                text += f"\x1b[7m{mark}\x1b[0m" if r == at else mark
            lines.append(f"{kit.NAMES[kind]:>9} {text}|")
        lines.append("")
    return lines


def playing_grid(result):
    return drums.steady_hat(result["grid"]) if result.get("steady_hat") else result["grid"]


def save_song(name, result):
    folder = Path(os.environ.get("HUM_BEATS") or HOME / "beats")
    folder.mkdir(parents=True, exist_ok=True)
    path, n = folder / f"{name}.mod", 2
    while path.exists():  # never over an older beat
        path, n = folder / f"{name}-{n}.mod", n + 1
    kit.write_mod(path, path.stem, playing_grid(result), result["loop"] * result["bar_rows"], result["bar_rows"], result["bpm"], result["speed"])
    return path


def text(outcome):
    """The sheet for the composing agent."""
    r = outcome["result"]
    r["grid"] = {int(row): d for row, d in r["grid"].items()}  # JSON turns the rows into words
    lines = [f"BEAT kept: {outcome['song']}", f"{r['bpm']:g} BPM, speed {r['speed']}, a loop of {r['loop']} bar(s), {r['bar_rows']} rows per bar. "
             "Drums are on voices 1 and 2; 3 and 4 are free.", *(re.sub("\x1b\\[\\d*m", "", s) for s in drawing(r | {"grid": playing_grid(r)}))]
    if r["changed"]:
        lines.append(f"The user changed {r['changed']} place(s) by hand: leave the beat as it is.")
    unsure = [h for h in r["hits"] if h["sure"] < 0.6]
    lines.append(f"Heard {len(r['hits'])} hits in {r['bars']} bars, {len(unsure)} unsure.")
    return "\n".join(lines)


def screen(folder):
    ask = json.loads((folder / "request.json").read_text())
    outcome, player, result, taken, error, last = {"status": "cancelled"}, None, None, None, "", 0
    file = folder / "loop.wav"

    def quiet():
        if player and player.poll() is None:
            player.terminate()
            player.wait(2)

    def hear():
        quiet()
        if not result["grid"]:
            return None
        rows, row = result["loop"] * result["bar_rows"], result["speed"] * 2.5 / result["bpm"]
        audio.save(file, kit.sound(playing_grid(result), rows, row, max(2, round(40 / (rows * row)))))
        return audio.play(file)

    def understand(loop=None):
        r = drums.listen(taken[0], audio.RATE, taken[1], knows, ask["bpm"], ask["speed"], ask["beat"], ask["bar_beats"], loop)
        return r | {"changed": 0, "steady_hat": bool(result and result["steady_hat"])}

    try:
        with Keys() as keys:
            knows = None if ask.get("learn") else ear()
            if knows is None:
                knows = learn(keys)
                if knows is None:
                    return
            at, before = 0, None
            while True:
                if result is None:
                    choice = tempo_screen(keys, folder, ask, error, before is not None)
                    error = ""
                    if choice == "leave":
                        if before is None:
                            return
                        result, ask["bpm"], taken = before
                        player = hear()
                        continue
                    k = " "
                else:
                    rows, bar = result["loop"] * result["bar_rows"], result["bar_rows"]
                    here = result["grid"]
                    if here:
                        show(["", f"I heard {len(result['hits'])} hits in {result['bars']} bar{'s' * (result['bars'] != 1)}. "
                              + ("As you played it." if result.get("as_played") else f"The loop is {result['loop']} bar{'s' * (result['loop'] != 1)}."),
                              *result["warnings"], "", *drawing(result, at),
                              "ENTER  keep it     SPACE  record again     T  change the tempo     ESC  not now",
                              "P  play or stop    O  hear your own voice  L  loop length: 1, 2, 4 bars, as played",
                              f"F  hi-hat also under bass drum and snare: {'ON' if result['steady_hat'] else 'off'}", "",
                              "To fix a place: LEFT RIGHT move there, then", "B bass drum   S snare   H hi-hat   C cymbal   X clear it"])
                    else:
                        show(["", *(result["warnings"] or ["Nothing is left in this beat."]), "", "SPACE  record again     T  change the tempo     ESC  not now"])
                    k = keys.get(0.2)
                    if player and player.poll() is not None:
                        player = hear()  # around again
                    letter = {v: q for q, v in drums.LETTER.items()}.get(k.upper())
                    if k in ("\x1b[C", "\x1b[D") and here:
                        at = (at + (1 if k == "\x1b[C" else -1)) % rows
                    elif letter or k in ("x", "X", "\x7f", "\x1b[3~"):
                        spot = dict(here.get(at, {}))
                        if not letter:
                            spot = {}
                        elif letter in spot:
                            del spot[letter]
                        else:
                            spot[letter] = 0.85
                            clash = {"kick": "snare", "snare": "kick", "hat": "cymbal", "cymbal": "hat"}[letter]
                            spot.pop(clash, None)  # they share a voice
                        here.pop(at, None)
                        if spot:
                            here[at] = spot
                        result["changed"] += 1
                        player = hear()
                    elif k in ("l", "L") and taken:
                        ways = [n for n in (1, 2, 4) if n < result["bars"]] + [0]
                        now = 0 if result.get("as_played") else result["loop"]
                        result = understand(ways[(ways.index(now) + 1) % len(ways)] if now in ways else ways[0])
                        at = at % max(1, result["loop"] * bar)
                        player = hear()
                    elif k in ("f", "F"):
                        result["steady_hat"] = not result["steady_hat"]
                        player = hear()
                    elif k in ("p", "P"):
                        if player:
                            quiet()
                            player = None
                        else:
                            player = hear()
                    elif k in ("o", "O"):
                        quiet()
                        player = None
                        audio.play(folder / f"raw{last}.wav").wait()
                    elif k in ("\n", "\r") and here:
                        quiet()
                        player = None
                        show(["", "Saving..."])
                        path = save_song(ask["name"], result)
                        outcome = {"status": "kept", "attempt": last, "song": str(path),
                                   "result": {q: v for q, v in result.items() if q != "hits"} | {"hits": [{q: v for q, v in h.items() if q != "odds"} for h in result["hits"]]}}
                        return
                    elif k in ("\x1b", "q"):
                        return
                    elif k in ("t", "T"):
                        quiet()
                        player, before, result = None, (result, ask["bpm"], taken), None
                        continue
                    if k != " ":
                        continue
                quiet()
                player = None
                try:
                    fresh = record(keys, folder, ask, last + 1)
                    if fresh is None:
                        before, result = (result, ask["bpm"], taken) if result else before, None
                        continue
                    last, taken, at, before = last + 1, fresh, 0, None
                    show(["", "Listening..."])
                    result = understand()
                    player = hear()
                except RuntimeError as e:
                    result, error = None, str(e)
    except KeyboardInterrupt:
        pass
    finally:
        quiet()
        file.unlink(missing_ok=True)
        write(folder, "outcome.json", outcome)
