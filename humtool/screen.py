"""The small terminal screen: the player's side of a take."""
import json
import os
import re
import select
import sys
import termios
import time
import tty

import numpy as np

from . import audio
from .listen import listen, parse_key

def count_of(ask):
    """Beats of count-in: one bar, or two short ones."""
    bar = ask.get("bar_beats", 4)
    return bar if bar > 2 else 2 * bar


def music_file(ask):
    return "guide.wav" if ask.get("guide") else "backing.wav"


def row_seconds(ask):
    return ask["speed"] * 2.5 / ask["bpm"]


def parts(ask):
    """The rows where each part (song position) of the music begins."""
    places = ask.get("places") or []
    return [i for i, p in enumerate(places) if i == 0 or p[0] != places[i - 1][0]] or [0]


def music(folder, ask, name=None):
    """The song from the chosen part on."""
    return audio.load(folder / (name or music_file(ask)))[0][round(ask.get("skip", 0) * row_seconds(ask) * audio.RATE):, 0]


def words(ask, row):
    """The cue lines around this row: the words now, and what comes next."""
    cues = ask.get("cues") or []
    now = [t for r, t in cues if r <= row]
    ahead = [(r, t) for r, t in cues if r > row]
    lines = ["  " + now[-1] if now else ""]
    if ahead:
        beats = max(1, round((ahead[0][0] - row) / ask["beat"]))
        lines.append(f"  next, in {beats}: {ahead[0][1]}")
    return lines


FIRST = 0.5  # silence before the first click


class Keys:
    waiting = ()

    def __enter__(self):
        self.fd = sys.stdin.fileno()
        self.old = termios.tcgetattr(self.fd)
        tty.setcbreak(self.fd)
        sys.stdout.write("\x1b[?25l")
        return self

    def __exit__(self, *_):
        termios.tcsetattr(self.fd, termios.TCSADRAIN, self.old)
        sys.stdout.write("\x1b[?25h\n")
        sys.stdout.flush()

    def get(self, wait):
        """One key; keys pressed faster than the screen draws wait their turn."""
        if not self.waiting:
            if not select.select([self.fd], [], [], wait)[0]:
                return ""
            self.waiting = re.findall(r"\x1b\[[0-9;]*[A-Za-z~]|.", os.read(self.fd, 256).decode(errors="ignore"), re.S)
        return self.waiting.pop(0) if self.waiting else ""


def show(lines):
    sys.stdout.write("\x1b[H\x1b[2J" + "\n".join("  " + s for s in lines))
    sys.stdout.flush()


def meter(level):
    db = 20 * np.log10(max(level, 1e-4))
    n = int(np.clip((db + 50) / 50 * 24, 0, 24))
    return "[" + "#" * n + "." * (24 - n) + "]" + ("  TOO LOUD" if level > 0.99 else "")


def drawing(result, width=64):
    """The tune as a small piano roll, one character per row."""
    notes = result["notes"]
    pitches = sorted({n["midi"] for n in notes}, reverse=True)
    names = {n["midi"]: n["note"] for n in notes}
    lines, bar = [], result.get("bar_rows", 16)
    width = width // bar * bar
    for part in range(0, result["rows"], width):
        for p in pitches:
            line = ["|" if (part + i) % bar == 0 else "." for i in range(min(width, result["rows"] - part))]
            for n in notes:
                if n["midi"] == p:
                    for r in range(n["row"], n["end_row"]):
                        if part <= r < part + len(line):
                            line[r - part] = ("?" if n["sure"] < 0.5 else "O") if r == n["row"] else "="
            lines.append(f"{names[p]} {''.join(line)}")
        lines.append("")
    return lines


def tapped(times):
    """Beats per minute from the taps, or None. One badly timed tap matters little."""
    if len(times) < 3:
        return None
    gaps = np.diff(times)
    middle = np.median(gaps)
    good = gaps[np.abs(gaps - middle) < 0.25 * middle]
    return 60 / float(np.mean(good if len(good) else gaps))


def clicks_per_minute(ask, bpm=None):
    """The beat you hear. It equals the tracker's BPM at speed 6 with 4 rows per beat."""
    return (bpm or ask["bpm"]) * 24 / (ask["speed"] * ask["beat"])


def tempo_screen(keys, folder, ask, error, back):
    """Start screen: tap or adjust the tempo, hear it. Returns "start" or "leave"."""
    player, taps, leaving = None, [], False
    file = folder / "metronome.wav"
    begins, since, playing = parts(ask), 0.0, 0

    def hearing():
        """The part being heard now, or the chosen one."""
        row = ask.get("skip", 0)
        if player and player.poll() is None:
            row += max(0, time.monotonic() - since - 0.1) / row_seconds(ask)
        return max(i for i, b in enumerate(begins) if b <= row)

    def silence():
        if player and player.poll() is None:
            player.terminate()
            player.wait(2)

    def metronome():
        if ask.get("over"):
            nonlocal since
            audio.save(file, music(folder, ask))
            since = time.monotonic()
            return audio.play(file)
        beat = 60 / clicks_per_minute(ask)
        audio.save(file, audio.click_track(0.1 + 128 * beat, beat, 0.1, bar=ask.get("bar_beats", 4)))
        return audio.play(file)

    def draw():
        sound = "tapping: " + "o " * len(taps) if taps else ("music" if ask.get("over") else "metronome") + (" ON" if player else " off")
        show(["", ask["title"], "", f"{clicks_per_minute(ask):.0f} BPM" + (f", in {ask['key']}" if ask.get("key") else "") + f"    {sound}",
              "", *([*([f"UP DOWN  choose the part: {playing + 1} of {len(begins)}, {int(begins[playing] * row_seconds(ask)) // 60}:{int(begins[playing] * row_seconds(ask)) % 60:02d} into it"] if len(begins) > 1 else []),
                "M      music on or off" + (", from that part" if len(begins) > 1 else ""), ""] if ask.get("over") else
                ["T      tap the tempo, 4 times or more", "+ -    a little faster or slower", "M      metronome on or off", ""]),
              error or (f"SPACE gives you {count_of(ask)} clicks, then {'strum along with' if ask.get('kind') == 'chords' else ''} the music{' starts' if ask.get('kind') != 'chords' else ''}{' from the part you are hearing' if player and len(begins) > 1 else ''}." if ask.get("over") else f"SPACE gives you {count_of(ask)} clicks, then {ask.get('verb', 'hum')}."), "",
              "SPACE  start       ESC  " + ("back" if back else "not now")])

    def change(bpm):
        ask["bpm"] = float(min(255, max(32, round(bpm))))

    try:
        playing = hearing()
        draw()
        while True:
            k = keys.get(0.03)
            if hearing() != playing:
                playing = hearing()
                draw()
            now = time.monotonic()
            if taps and not k:
                # the taps are over after a beat and a half of quiet
                wait = 1.6 * (np.median(np.diff(taps)) if len(taps) > 1 else 1.3)
                if now - taps[-1] > min(wait, 2.5):
                    if (rate := tapped(taps)) is not None:
                        change(rate * ask["speed"] * ask["beat"] / 24)
                        player = metronome()
                    taps = []
                    draw()
            if player and not taps and player.poll() is not None:
                player = metronome()  # it reached the end of its file
            if not k:
                continue
            error = ""
            if ask.get("over") and len(begins) > 1 and k in ("\x1b[A", "\x1b[B"):
                part = min(len(begins) - 1, max(0, playing + (1 if k == "\x1b[B" else -1)))
                on = player is not None
                silence()
                player, ask["skip"] = None, begins[part]
                if on:
                    player = metronome()
                playing = part
            elif ask.get("over") and k in ("t", "T", "+", "=", "-", "_", "\x1b[A", "\x1b[B"):
                error = "The song sets the tempo here."
            elif k in ("t", "T"):
                if not taps:
                    silence()
                    player = None
                if not taps or now - taps[-1] > 0.15:  # a held key repeats faster than this
                    taps.append(now)
            elif k in ("+", "=", "-", "_", "\x1b[A", "\x1b[B"):
                silence()
                taps = []
                change(ask["bpm"] + (1 if k in ("+", "=", "\x1b[A") else -1))
                player = metronome()
            elif k in ("m", "M"):
                taps = []
                if player:
                    silence()
                    player = None
                else:
                    player = metronome()
            elif k == " ":
                if ask.get("over"):
                    ask["skip"] = begins[hearing()]
                return "start"
            elif k in ("\x1b", "q"):
                if back or leaving:
                    return "leave"
                leaving, error = True, "Press ESC again to close without recording."
                draw()
                continue
            leaving = False
            draw()
    finally:
        silence()
        file.unlink(missing_ok=True)


def write(folder, name, data):
    tmp = folder / (name + ".tmp")
    tmp.write_text(json.dumps(data, indent=1, default=float))
    tmp.rename(folder / name)


def record(keys, folder, ask, attempt):
    """One take: (sound, where its first row is). With ask["passes"], the section goes round that often, a bar to breathe between:
    [(sound, first row)] for each time round that was sung, saved as this attempt and the ones after it."""
    row = ask["speed"] * 2.5 / ask["bpm"]
    beat = row * ask["beat"]
    root = None
    if ask.get("key"):
        root = 48 + parse_key(ask["key"])[0]
    count, bar, lead = count_of(ask), ask.get("bar_beats", 4), ask.get("lead", 0)
    if lead:  # the song itself leads in, with the click on top
        count, root = lead // ask["beat"], None
    limit = ask["max_seconds"] - ask.get("skip", 0) * row
    length = FIRST + count * beat + limit
    clicks = audio.click_track(length, beat, FIRST, root, count, bar)
    if ask.get("over"):
        clicks[int((FIRST + (count - 0.1) * beat) * audio.RATE):] = 0
        x = music(folder, ask | {"skip": ask.get("skip", 0) - lead})
        if ask.get("stop"):
            x = x[:round((ask["stop"] - ask["skip"] + lead) * row * audio.RATE)].copy()
            fade = min(len(x), int(0.3 * audio.RATE))
            x[len(x) - fade:] *= np.linspace(1, 0, fade)
        audio.add(clicks, FIRST + count * beat - lead * row, x)
    passes = ask.get("passes")
    if passes:
        clicks, around = go_round(clicks, folder, ask, FIRST + count * beat, passes)
        long = (ask["section"]["end"] - ask["section"]["start"]) * row
        limit = (passes - 1) * around + limit
    click_file = folder / "click.wav"
    audio.save(click_file, clicks)
    rec, cut, dropped = audio.Recorder(click_file), None, None
    try:
        opened = time.monotonic()
        while True:
            now = time.monotonic()
            if rec.started is None:
                line = "get ready..."
                if now - opened > 5:
                    raise RuntimeError("The click did not start. Is another program holding the sound output?")
            else:
                b = int((now - rec.started) / beat)
                line = f"count-in  {b + 1}" if b < count else f"bar {(b - count) // bar + 1}  beat {(b - count) % bar + 1}"
                if s := ask.get("section"):
                    bars = -(-(s["end"] - s["start"]) // (bar * ask["beat"]))
                    line = f"{s['name']} in {count - b}" if b < count else f"{s['name']}: bar {(b - count) // bar + 1} of {bars}" if (b - count) // bar < bars else "end"
                    if passes and b >= count:
                        k, r = divmod((now - rec.started - count * beat) / row, around / row)
                        b, k = int(r // ask["beat"]), int(k)
                        line = f"{s['name']}, take {k + 1}: bar {b // bar + 1} of {bars}" if r * row < long else f"take {k + 2} in {max(1, int((around / row - r) // ask['beat']) + 1)}" if k + 1 < passes else "end"
                if now - rec.started > count * beat + limit:
                    break
            at = (now - rec.started - count * beat) / row if rec.started else -99
            show(["", "RECORDING", "", line, "", *words(ask, at + ask.get("skip", 0)), "", "mic " + meter(rec.level), "", "SPACE  stop        ESC  throw away"] if not passes else
                 ["", "RECORDING, take after take", "", line, "", "mic " + meter(rec.level), "", "Keep going as long as you like. A take you stop halfway is left out.", "", "SPACE  stop, keep the takes     ESC  stop, without this one"])
            k = keys.get(0.04)
            if k == " ":
                if ask.get("kind") or ask.get("plucked"):  # the key itself sounds like a drum: leave it out
                    cut = sum(map(len, list(rec.chunks))) - int(0.06 * audio.RATE)
                time.sleep(0.15)
                break
            if k == "\x1b" and passes and rec.started and now - rec.started - count * beat > long:
                dropped = int((now - rec.started - count * beat) // around) if (now - rec.started - count * beat) % around < long else None
                break
            if k == "\x1b":
                return None
    finally:
        x = rec.stop()[:cut]
        click_file.unlink(missing_ok=True)
    zero = audio.first_click(x[:, 0], clicks, FIRST) + FIRST + count * beat
    mic = audio.best_mic(x)
    if passes:
        out = []
        for k in range(passes):
            at = zero + k * around
            if k == dropped or len(mic) / audio.RATE - at < (0.95 * long if k else 0.5):  # the only take may be a short one
                break
            at += audio.nudge(x[:, 0], clicks, at, FIRST + count * beat + k * around)
            before = min(at, bar * beat if ask["section"]["start"] else bar * beat / 2)  # room for a pickup
            a, b = int((at - before) * audio.RATE), int((at + long + beat) * audio.RATE)
            audio.save(folder / f"raw{attempt + k}.wav", mic[a:b])
            write(folder, f"raw{attempt + k}.json", {"zero": before, "bpm": ask["bpm"], "skip": ask.get("skip", 0)})
            out.append((mic[a:b], before))
        return out
    audio.save(folder / f"raw{attempt}.wav", mic)
    write(folder, f"raw{attempt}.json", {"zero": zero, "bpm": ask["bpm"], "skip": ask.get("skip", 0)})
    return mic, zero


def go_round(first, folder, ask, zero, passes):
    """The first time round is made; adds the others. Each is led in by the bar before the section, or by clicks. Returns the sound and the time from one to the next."""
    row, bar = row_seconds(ask), ask.get("bar_beats", 4) * ask["beat"]
    a, b = ask["section"]["start"], ask["section"]["end"]
    lead = bar if a >= bar else 0
    around, start = (b - a + bar) * row, (zero + (b - a) * row) * audio.RATE
    whole = np.zeros(int((zero + (passes - 1) * around + (b - a + ask["beat"]) * row + 0.3) * audio.RATE))
    song = music(folder, ask | {"skip": a - lead})[:round((b - a + lead) * row * audio.RATE)].copy()
    soft = np.linspace(0, 1, int(0.01 * audio.RATE))  # no snap where the music jumps back
    song[:len(soft)] *= soft
    song[-len(soft):] *= soft[::-1]
    clicks = np.zeros(int(bar * row * audio.RATE))
    for i in range(ask.get("bar_beats", 4)):
        audio.add(clicks, i * ask["beat"] * row, audio.tone(2400 if i == 0 else 1800, 0.05, 0.3 if i == 0 else 0.2))
    whole[:int(start)] = first[:int(start)]
    whole[int(start) - len(soft):int(start)] *= soft[::-1]
    for k in range(1, passes):
        at = zero + k * around
        audio.add(whole, at - bar * row, clicks)
        audio.add(whole, at - lead * row, song)
    tail = first[int(start):]
    audio.add(whole, zero + (passes - 1) * around + (b - a) * row, tail)
    return whole, around


def options(ask):
    skip = ask.get("skip", 0)
    places, chords = ((ask.get(k) or [])[skip:] or None for k in ("places", "chords"))
    return {k: ask[k] for k in ("bpm", "speed", "beat", "key", "to_key", "fix", "part", "octave", "step")} | {"bar_beats": ask.get("bar_beats", 4), "places": places, "chords": chords} | {"slides": ask.get("slides") or "snap", "plucked": bool(ask.get("plucked"))}


def sound(folder, result, ask):
    """The understood tune, over the song if there is one (until two bars after the last note)."""
    if not (folder / "backing.wav").exists():
        return audio.tune(result, None)
    rows = result["notes"][-1]["end_row"] + 2 * result.get("bar_rows", 16)
    return audio.tune(result, music(folder, ask, "backing.wav")[:int(rows * row_seconds(ask) * audio.RATE)])


def screen(folder):
    ask = json.loads((folder / "request.json").read_text())
    attempt, last, previous = 0, 0, None  # attempt: the one on screen; last: newest file number
    player, result, error, taken = None, None, "", None
    outcome = {"status": "cancelled"}

    def quiet():
        if player and player.poll() is None:
            player.terminate()

    try:
        with Keys() as keys:
            while True:
                if result is None:
                    choice = tempo_screen(keys, folder, ask, error, previous is not None)
                    error = ""
                    if choice == "leave":
                        if previous is None:
                            return
                        attempt, result, ask["bpm"], ask["skip"], taken = previous
                        continue
                else:
                    notes = result["notes"]
                    doubts = sum(n["sure"] < 0.5 for n in notes)
                    head = f"I heard {len(notes)} notes" + (f", {result['key']['used']}" if notes else "")
                    show(["", head + (f", {doubts} unsure (?)" if doubts else ""), *result["warnings"], "",
                          *(drawing(result) if notes else []),
                          f"ENTER  keep it     SPACE  {'play it' if ask.get('plucked') else 'hum'} again     T  change the tempo", f"P  play again       O  hear your own {'guitar' if ask.get('plucked') else 'voice'}     ESC  not now",
                          f"< >  FIX  as sung 0 {'#' * result['fix']}{'.' * (10 - result['fix'])} 10 polished   (now {result['fix']})",
                          f"R  slides into notes: {'KEPT' if result.get('slides') == 'roll' else 'snapped away'}"])
                    k = keys.get(None)
                    if k in ("\n", "\r"):
                        if notes:
                            outcome = {"status": "kept", "attempt": attempt, "result": result}
                            return
                        continue
                    if k in ("\x1b", "q"):
                        return
                    if k in ("\x1b[C", "\x1b[D", "<", ">", ",", ".") and taken:
                        quiet()
                        up = k in ("\x1b[C", ">", ".")
                        ask["fix"] = min(10, max(0, result["fix"] + (1 if up else -1)))
                        result = listen(taken[0], audio.RATE, taken[1], **options(ask))
                        if result["notes"]:
                            audio.save(folder / f"heard{attempt}.wav", sound(folder, result, ask))
                            player = audio.play(folder / f"heard{attempt}.wav")
                        continue
                    if k in ("r", "R") and notes:
                        quiet()
                        ask["slides"] = result["slides"] = "snap" if result["slides"] == "roll" else "roll"
                        audio.save(folder / f"heard{attempt}.wav", sound(folder, result, ask))
                        player = audio.play(folder / f"heard{attempt}.wav")
                        continue
                    if k in ("t", "T"):
                        quiet()
                        previous, result = (attempt, result, ask["bpm"], ask.get("skip", 0), taken), None
                        continue
                    if k in ("p", "P", "o", "O"):
                        quiet()
                        if notes or k in "oO":
                            player = audio.play(folder / (f"heard{attempt}.wav" if k in "pP" else f"raw{attempt}.wav"))
                        continue
                    if k != " ":
                        continue
                quiet()
                try:
                    if result is not None:
                        previous = (attempt, result, ask["bpm"], ask.get("skip", 0), taken)
                    fresh = record(keys, folder, ask, last + 1)
                    if fresh is None:
                        result = None
                        continue
                    last, taken = last + 1, fresh
                    attempt, previous = last, None
                    show(["", "Listening..."])
                    result = listen(taken[0], audio.RATE, taken[1], **options(ask))
                    if result["notes"]:
                        audio.save(folder / f"heard{attempt}.wav", sound(folder, result, ask))
                        player = audio.play(folder / f"heard{attempt}.wav")
                except RuntimeError as e:
                    result, error = None, str(e)
    except KeyboardInterrupt:
        pass
    finally:
        quiet()
        write(folder, "outcome.json", outcome)
