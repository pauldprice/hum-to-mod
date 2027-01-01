"""The player's screen for trying the percussion: hear each sound alone or in a beat, and star the ones to use."""
import json

import numpy as np
import soxr

from . import audio, kit, perc
from .screen import Keys, show, write


def pitched(kind, semitones, cache={}):
    if (kind, semitones) not in cache:
        x, rate = (kit.make(kind), kit.PLACE[kind][2]) if kind in kit.PLACE else (perc.make(kind), perc.SOUNDS[kind].rate)
        cache[kind, semitones] = soxr.resample(x, rate * 2 ** (semitones / 12), audio.RATE)
    return cache[kind, semitones]


def alone(kind):
    """Once; the tuned drums from high to low."""
    tuned = any(c in "abc" for c in perc.SOUNDS[kind].rhythm)
    x = np.zeros(int(audio.RATE * 2.8))
    for i, s in enumerate((5, 0, -5) if tuned else (0,)):
        audio.add(x, 0.05 + 0.35 * i, 0.5 * pitched(kind, s))
    return x


def in_a_beat(kind, row, bars=2):
    """Over a plain bass drum and snare, at the song's tempo."""
    x = np.zeros(int((bars * 16 * row + 1.2) * audio.RATE))
    for b in range(bars):
        for r, k in ((0, "kick"), (4, "snare"), (8, "kick"), (10, "kick"), (12, "snare")):
            audio.add(x, 0.05 + (b * 16 + r) * row, 0.3 * pitched(k, 0))
        for r, (s, push) in perc.beats(perc.SOUNDS[kind].rhythm).items():
            if kind != "swell":
                audio.add(x, 0.05 + (b * 16 + r) * row, 0.36 * push * pitched(kind, s))
    if kind == "swell":  # it ends on the first beat after it
        audio.add(x, 0.05 + 16 * row * bars - 2.05, 0.4 * pitched(kind, 0))
        audio.add(x, 0.05 + 16 * row * bars, 0.4 * pitched("crash", 0))
    return x


def screen(folder):
    ask = json.loads((folder / "request.json").read_text())
    kinds, at, stars, player, outcome = list(perc.SOUNDS), 0, set(ask.get("stars", [])), None, {"status": "cancelled"}

    def play(x):
        nonlocal player
        if player and player.poll() is None:
            player.terminate()
            player.wait(2)
        audio.save(folder / "sound.wav", x)
        player = audio.play(folder / "sound.wav")

    try:
        with Keys() as keys:
            while True:
                lines, group = ["", ask["title"], ""], None
                for i, k in enumerate(kinds):
                    s = perc.SOUNDS[k]
                    lines.append(f"{s.group if s.group != group else '':<8} {'>' if i == at else ' '} {'*' if k in stars else ' '} {s.name:<17} {s.hint if i == at else ''}")
                    group = s.group
                show([*lines, "", "UP DOWN  choose and hear it      SPACE  hear it in a beat", f"S  star it ({len(stars)} starred)           ENTER  done      ESC  leave"])
                k = keys.get(None)
                if k in ("\x1b[A", "\x1b[B"):
                    at = (at + (1 if k == "\x1b[B" else -1)) % len(kinds)
                    play(alone(kinds[at]))
                elif k == " ":
                    play(in_a_beat(kinds[at], ask["row"]))
                elif k in ("s", "S", "*"):
                    stars ^= {kinds[at]}
                elif k in ("\n", "\r"):
                    outcome = {"status": "kept", "stars": [q for q in kinds if q in stars], "result": {"stars": sorted(stars)}}
                    return
                elif k in ("\x1b", "q"):
                    return
    except KeyboardInterrupt:
        pass
    finally:
        if player and player.poll() is None:
            player.terminate()
        (folder / "sound.wav").unlink(missing_ok=True)
        write(folder, "outcome.json", outcome)
