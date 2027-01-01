"""The player's guitar screen: strum over a beat, check the chords, keep them in a new song."""
import json
import os
from pathlib import Path

from . import audio, chords, guitar, song
from .screen import Keys, record, row_seconds, show, tempo_screen, write

HOME = Path(__file__).resolve().parent.parent
LETTERS = {"C": 0, "D": 2, "E": 4, "F": 5, "G": 7, "A": 9, "B": 11}


def drawing(result, at=None):
    """The chords bar by bar, and the strumming hand below."""
    per = result["bar_rows"] // result["slot_rows"]
    names = [chords.name(c, result.get("sharps")) for c in result["chords"]]
    lines, bars = [], len(names) // per
    for first in range(0, bars, 4):
        text = ""
        for b in range(first, min(bars, first + 4)):
            text += "| "
            for s in range(per):
                i = b * per + s
                word = (names[i] if s == 0 or names[i] != names[i - 1] else "/").ljust(7)
                text += f"\x1b[7m{word}\x1b[0m" if i == at else word
        lines += [text + "|", ""]
    beat = result["rows_per_beat"]
    hand = "".join(("X" if result["strums"][r] > 0.6 else "x") if r in result["strums"] else ":" if r % beat == 0 else "." for r in range(result["bar_rows"]))
    return [*lines, f"strumming  |{hand}|", ""]


def save_song(name, ask, result):
    folder = Path(os.environ.get("HUM_BEATS") or HOME / "beats")
    folder.mkdir(parents=True, exist_ok=True)
    path, n = folder / f"{name}.mod", 2
    while path.exists():  # never over an older song
        path, n = folder / f"{name}-{n}.mod", n + 1
    result["voice"] = guitar.write_song(path, ask["over"], ask.get("skip", 0), result, result["style"])
    return path


def text(outcome):
    """The sheet for the composing agent."""
    r = outcome["result"]
    r["strums"] = {int(row): v for row, v in r["strums"].items()}  # JSON turns the rows into words
    return "\n".join([f"CHORDS kept: {outcome['song']}", f"{r['bpm']:g} BPM, a loop of {r['loop']} bar(s), sounds like {r['key']}; the guitar is on voice {r['voice']}.",
                      *drawing(r), f"Played as: {guitar.STYLES[r['style']]}. Guitar tuning {r['tuning_cents']:+d} cents."
                      + (f" The user changed {r['changed']} chord(s) by hand: leave them as they are." if r["changed"] else "")])


def screen(folder):
    ask = json.loads((folder / "request.json").read_text())
    outcome, player, result, taken, error, last, at, before = {"status": "cancelled"}, None, None, None, "", 0, 0, None

    def quiet():
        if player and player.poll() is None:
            player.terminate()
            player.wait(2)

    def hear():
        """The song with these chords, just as it would be saved."""
        quiet()
        draft = folder / "draft.mod"
        try:
            guitar.write_song(draft, ask["over"], ask.get("skip", 0), result, result["style"])
            _, x, _ = song.backing(draft, audio.RATE)
        finally:
            for f in folder.glob("draft.mod*"):
                f.unlink()
        audio.save(folder / "heard.wav", x[round(ask.get("skip", 0) * row_seconds(ask) * audio.RATE):])
        return audio.play(folder / "heard.wav")

    def understand(loop=None):
        r = chords.listen(taken[0], audio.RATE, taken[1], ask["bpm"], ask["speed"], ask["beat"], ask["bar_beats"], loop)
        return r | {"changed": 0, "style": result["style"] if result else "strum"}

    try:
        with Keys() as keys:
            while True:
                if result is None:
                    choice = tempo_screen(keys, folder, ask, error, before is not None)
                    error = ""
                    if choice == "leave":
                        if before is None:
                            return
                        result, ask["skip"], taken = before
                        player = hear() if result["chords"] else None
                        continue
                    k = " "
                else:
                    have = result["chords"]
                    if have:
                        off = result["tuning_cents"]
                        show(["", f"I heard {result['bars']} bar{'s' * (result['bars'] != 1)}, in {result['key']}. "
                              + ("As you played it." if result.get("as_played") else f"The loop is {result['loop']} bar{'s' * (result['loop'] != 1)}."),
                              *result["warnings"], *([f"Your guitar is tuned about {abs(off)}% of a fret {'high' if off > 0 else 'low'}. That is fine here."] if abs(off) > 25 else []),
                              "", *drawing(result, at),
                              "ENTER  keep it     SPACE  play again from the top     T  choose another part     ESC  not now",
                              "P  hear or stop    O  hear your own guitar     L  loop length: 1, 2, 4, 8 bars, as played",
                              f"S  sound: {guitar.STYLES[result['style']]}", "",
                              "To fix a chord: LEFT RIGHT move there, then", "UP DOWN  the next likely chord     A to G  name it     # sharp     M minor or major     7 seventh"])
                    else:
                        show(["", *result["warnings"], "", "SPACE  play again     T  choose another part     O  hear your own guitar     ESC  not now"])
                    k = keys.get(None)
                    fixed = None
                    if have:
                        root, kind = have[at]
                    if k in ("\x1b[C", "\x1b[D") and have:
                        at = (at + (1 if k == "\x1b[C" else -1)) % len(have)
                    elif k in ("\x1b[A", "\x1b[B") and have:
                        ways = result["others"][at]
                        now = ways.index(have[at]) if have[at] in ways else -1
                        fixed = ways[(now + (1 if k == "\x1b[B" else -1)) % len(ways)]
                    elif k.upper() in LETTERS and k and have:
                        fixed = [LETTERS[k.upper()], ""]
                    elif k == "#" and have:
                        fixed = [(root + 1) % 12, kind]
                    elif k in ("m", "M") and have:
                        fixed = [root, {"": "m", "m": "", "7": "m7", "m7": "7"}.get(kind, "m")]
                    elif k == "7" and have:
                        fixed = [root, {"": "7", "7": "", "m": "m7", "m7": "m"}.get(kind, "7")]
                    elif k in ("l", "L") and have:
                        ways = [n for n in (1, 2, 4, 8) if n < result["bars"]] + [0]
                        now = 0 if result.get("as_played") else result["loop"]
                        result = understand(ways[(ways.index(now) + 1) % len(ways)] if now in ways else ways[0])
                        at %= max(1, len(result["chords"]))
                        player = hear()
                    elif k in ("s", "S") and have:
                        styles = list(guitar.STYLES)
                        result["style"] = styles[(styles.index(result["style"]) + 1) % len(styles)]
                        player = hear()
                    elif k in ("p", "P") and have:
                        if player and player.poll() is None:
                            quiet()
                        else:
                            player = hear()
                    elif k in ("o", "O"):
                        quiet()
                        player = audio.play(folder / f"raw{last}.wav")
                    elif k in ("\n", "\r") and have:
                        quiet()
                        show(["", "Saving..."])
                        path = save_song(ask["name"], ask, result)
                        outcome = {"status": "kept", "attempt": last, "song": str(path), "result": {q: v for q, v in result.items() if q != "others"}}
                        return
                    elif k in ("\x1b", "q"):
                        return
                    elif k in ("t", "T"):
                        quiet()
                        player, before, result = None, (result, ask.get("skip", 0), taken), None
                        continue
                    if fixed:
                        per = result["bar_rows"] // result["slot_rows"]
                        same = [at]  # a chord held for the whole bar changes as one
                        if at % per == 0 and per > 1 and have[at + 1] == have[at]:
                            same.append(at + 1)
                        for i in same:
                            have[i] = list(fixed)
                        result["changed"] += 1
                        player = hear()
                    if k != " ":
                        continue
                quiet()
                player = None
                try:
                    fresh = record(keys, folder, ask, last + 1)
                    if fresh is None:
                        before, result = (result, ask.get("skip", 0), taken) if result else before, None
                        continue
                    last, taken, at, before = last + 1, fresh, 0, None
                    show(["", "Listening..."])
                    result = understand()
                    player = hear() if result["chords"] else None
                except (RuntimeError, ValueError) as e:
                    result, error = None, str(e)
    except KeyboardInterrupt:
        pass
    finally:
        quiet()
        write(folder, "outcome.json", outcome)
