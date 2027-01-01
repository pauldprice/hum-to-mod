"""Reads just enough of a .mod to sing over it: which row plays when, and its sound.
The song file is only read, never written."""
import os
import json
import re
import subprocess
import tempfile
from copy import deepcopy
from functools import lru_cache
from pathlib import Path

import numpy as np


def voices(data):
    """How many voices a .mod has: 4 in the classic format, more in 6CHN, 8CHN and the like."""
    tag = data[1080:1084]
    if len(data) >= 1084:
        if tag in (b"M.K.", b"M!K!", b"FLT4"):
            return 4
        if tag[1:] == b"CHN" and tag[:1].isdigit():
            return int(tag[:1])
        if tag[2:] == b"CH" and tag[:2].isdigit():
            return int(tag[:2])
    raise ValueError("this is not a .mod file I can read")


def cell(data, pattern, voice, row):
    """The four bytes of one cell; voices count from 1."""
    n = voices(data)
    at = 1084 + (pattern * 64 + row) * 4 * n + 4 * (voice - 1)
    return data[at:at + 4]


def period_name(four):
    """The note in a cell, like C-3, or "..."."""
    from .tracker import name

    period = (four[0] & 15) << 8 | four[1]
    return name(round(48 + 12 * np.log2(856 / period))) if period else "..."


def widen(data, count):
    """The same song with more voices, the new ones empty. It plays the same, only quieter: the tracker shares its loudness among all voices."""
    n = voices(data)
    if not n <= count <= 9:
        raise ValueError(f"cannot go from {n} to {count} voices")
    end = 1084 + (max(data[952:1080]) + 1) * 256 * n
    rows = b"".join(data[i:i + 4 * n] + bytes(4 * (count - n)) for i in range(1084, end, 4 * n))
    return data[:1080] + f"{count}CHN".encode() + rows + data[end:]


MOODS = ["normal", "spooky", "storm", "dreamy", "triumph", "tense", "warm", "frantic"]  # effect E80, E81...: silent, for the game (a game may have its own list)


def named_hits():
    """Names for effect 8xx, silent, for the game. A game's own are in library/settings.json: {"hits": {"1": "flash"}}; give out new ones from 64 up."""
    file = Path(os.environ.get("HUM_LIBRARY") or Path(__file__).resolve().parent.parent / "library") / "settings.json"
    own = json.loads(file.read_text()).get("hits") if file.exists() else None
    return {int(k): v for k, v in (own or {1: "flash", 2: "thump", 3: "flicker", 4: "flare", 16: "get ready", 17: "attack", 18: "big attack"}).items()}


HITS = named_hits()


def marks(data):
    """Hidden sections a game can jump to, named in empty samples as @clear=16: {name: order position}."""
    out = {}
    for i in range(31):
        for name, at in re.findall(rb"@([a-z]+\d*)=(\d+)", data[20 + 30 * i:42 + 30 * i]):
            out[name.decode()] = int(at)
    return out


def triggers(path, names=MOODS):
    """What the song tells a game, and where a game can jump to:
    moods [{at, mood, position, row}], hits [{at, hit, position, row}] (effect 8xx, silent: hit 1 to 255, each time it plays), bar (rows in a bar, if @bar says so), sections {name: {position, seconds, ends, moods}}, and whether and where it loops."""
    return deepcopy(_triggers(Path(path).read_bytes(), tuple(names)))


@lru_cache(maxsize=64)  # by what is in the file, so a changed song is read anew
def _triggers(data, names):
    def follow(start):
        rows, seconds = _timeline(data, start)
        moods, hits, now = [], [], None
        for pos, pattern, row, at, *_ in rows:
            for v in range(1, voices(data) + 1):
                c = cell(data, pattern, v, row)
                if c[2] & 15 == 8 and c[3]:
                    hits.append({"at": round(at, 2), "hit": c[3], "position": pos, "row": row})
                if c[2] & 15 == 14 and c[3] >> 4 == 8:
                    n = c[3] & 15
                    if n != now:
                        moods.append({"at": round(at, 2), "mood": names[n] if n < len(names) else f"E8{n:X}", "position": pos, "row": row})
                    now = n
        last = rows[-1]
        cells = [cell(data, last[1], v, last[2]) for v in range(1, voices(data) + 1)]
        jump = next((c[3] for c in cells if c[2] & 15 == 11), None)
        ends = any(c[2] & 15 == 15 and not c[3] for c in cells)
        after = None if ends else jump if jump is not None else 0 if last[0] + 1 >= data[950] else last[0] + 1
        return rows, seconds, moods, hits, ends, after

    rows, seconds, moods, hits, ends, after = follow(0)
    named = marks(data)
    bar = named.pop("bar", None)  # not a place in the song
    out = {"seconds": round(seconds, 2), "loops": not ends, "moods": moods, "hits": hits, "sections": {}} | ({"bar": bar} if bar else {})
    if not ends:
        out["loop_from"] = round(next((r[3] for r in rows if r[0] == after), 0.0), 2)
    for name, at in sorted(named.items(), key=lambda m: m[1]):
        if at < data[950]:
            _, long, feel, struck, stops, _ = follow(at)
            out["sections"][name] = {"position": at, "seconds": round(long, 2), "ends": stops, "moods": feel, "hits": struck}
    return out


def timeline(path, start=0):
    """Every row as played, from an order position: (order position, pattern, row, start in seconds, speed, bpm)."""
    rows, seconds = _timeline(Path(path).read_bytes(), start)
    return list(rows), seconds


@lru_cache(maxsize=128)
def _timeline(data, start):
    count = voices(data)
    length, orders = data[950], data[952:1080]
    speed, bpm, now, out, seen = 6, 125, 0.0, [], set()
    pos, row = start, 0
    while pos < length and (pos, row) not in seen:
        seen.add((pos, row))
        jump = cut = None
        stop = False
        for v in range(count):
            c = cell(data, orders[pos], v + 1, row)
            effect, value = c[2] & 15, c[3]
            if effect == 15 and value:
                speed, bpm = (value, bpm) if value < 32 else (speed, value)
            elif effect == 15:
                stop = True  # F00: the song ends here
            elif effect == 11:
                jump = value
            elif effect == 13:
                cut = (value >> 4) * 10 + (value & 15)
            elif effect == 14 and value >> 4 in (6, 14):
                raise ValueError("this song uses pattern loops or delays (E6x, EEx), which I cannot follow yet")
        out.append((pos, orders[pos], row, now, speed, bpm))
        now += speed * 2.5 / bpm
        if stop:
            break
        if jump is not None or cut is not None:
            pos, row = (pos + 1 if jump is None else jump), min(cut or 0, 63)
        else:
            pos, row = (pos, row + 1) if row < 63 else (pos + 1, 0)
    return out, now


def room(path, places):
    """How busy each voice is over these rows, for choosing where a new part can go."""
    data, lines = Path(path).read_bytes(), []
    names = [data[20 + 30 * i:42 + 30 * i].split(b"\0")[0].decode("latin-1").strip() for i in range(31)]
    for v in range(voices(data)):
        starts, used = [], []
        for i, (_, pattern, row) in enumerate(places):
            c = cell(data, pattern, v + 1, row)
            if (c[0] & 15) << 8 | c[1]:
                starts.append(i)
                number = (c[0] & 240) | c[2] >> 4
                if number and number not in used:
                    used.append(number)
        gap = max(np.diff([0, *starts, len(places)]))
        lines.append(f"voice {v + 1}: " + (f"{len(starts)} notes, longest stretch without a new one {gap} rows; samples "
                     + ", ".join(f"{n:02d} {names[n - 1]}" for n in used if n <= 31) if starts else "free"))
    return lines


def only_drums(path, places):
    """A beat has no chords to lean on. Goes by the names of the samples it plays."""
    data, used = Path(path).read_bytes(), set()
    for _, pattern, row in places:
        for v in range(voices(data)):
            c = cell(data, pattern, v + 1, row)
            used.add((c[0] & 240) | c[2] >> 4)
    names = [data[20 + 30 * (n - 1):42 + 30 * (n - 1)].split(b"\0")[0].decode("latin-1").lower() for n in used if 0 < n <= 31]
    drums = ("drum", "snare", "hat", "cymbal", "kick", "crash", "ride", "clap", "tom")
    return bool(names) and all(any(d in n for d in drums) for n in names)


def chords(x, rate, row, count, beat=4, inside=None):
    """The chord under each row, as three pitch classes, heard from the sound itself: any
    sample may be tuned to any note, so the pattern's note names cannot be trusted.
    `inside`: the notes of the key, which settle major or minor when a chord leaves its third out."""
    shapes = [((r, (r + third) % 12, (r + 7) % 12)) for third in (4, 3) for r in range(12)]
    size, scores = int(beat * row * rate), []
    odd = np.array([0.08 if inside and s[1] not in inside else 0 for s in shapes])
    for b in range(-(-count // beat)):
        # this beat, and a little of the next: broken chords need time to spell themselves out
        piece = x[b * size:b * size + int(1.6 * size)]
        chroma = np.zeros(12)
        if len(piece) > rate // 20:
            spectrum = np.abs(np.fft.rfft(piece * np.hanning(len(piece)), 1 << 17))
            hz = np.fft.rfftfreq(1 << 17, 1 / rate)
            for midi in range(36, 85):
                f = 440 * 2 ** ((midi - 69) / 12)
                chroma[midi % 12] += spectrum[(hz > f * 0.985) & (hz < f * 1.015)].max()
        chroma = np.sqrt(chroma / max(chroma.max(), 1e-9)) if chroma.max() > 1 else chroma
        scores.append([chroma[list(s)].sum() / 3 - chroma.sum() / 12 + 0.12 * chroma[s[0]] for s in shapes])
    scores = np.array(scores) - odd
    # chords last: changing costs something
    total, back = scores[0], []
    for s in scores[1:]:
        best = int(total.argmax())
        jump = total[best] - 0.12 > total
        back.append(np.where(jump, best, np.arange(len(shapes))))
        total = np.where(jump, total[best] - 0.12, total) + s
    k, path = int(total.argmax()), []
    for step in reversed([None, *back]):
        path.append(k)
        k = int(step[k]) if step is not None else k
    path = path[::-1]
    return [list(shapes[path[r // beat]]) for r in range(count)]


def whole(path, rate, mute=()):
    """All of a song (mono), through every change of tempo."""
    from .audio import load

    with tempfile.TemporaryDirectory() as d:
        wav = Path(d) / "song.wav"
        r = subprocess.run(["smpltrckr", "render", str(path), "-o", str(wav), "--rate", str(rate), *(["--mute", ",".join(map(str, mute))] if mute else [])], capture_output=True, text=True)
        if r.returncode:
            raise ValueError(f"smpltrckr could not play it: {r.stderr.strip()}")
        return load(wav)[0].mean(axis=1)


def backing(path, rate, pattern=None, mute=(), guide=None, first=None, last=None):
    """The sound to sing over (mono), the same without the guide voice, and the rows covered.
    For a whole song whose tempo changes, that is its longest stretch in one tempo.
    `pattern`: only that pattern, where it first plays. `first`, `last`: song positions."""
    rows, end = timeline(path)
    if pattern is not None:
        first = last = next((r[0] for r in rows if r[1] == pattern), None)
        if first is None:
            raise ValueError(f"pattern {pattern} is not played in this song")
    lo, hi = first or 0, rows[-1][0] if last is None else last
    picked = [i for i, r in enumerate(rows) if lo <= r[0] <= hi]
    if not picked:
        raise ValueError("no such song positions")
    a, b = picked[0], picked[-1]
    if pattern is None and first is None and last is None:
        starts = [0] + [i for i in range(1, len(rows)) if rows[i][4:] != rows[i - 1][4:]] + [len(rows)]
        a, b = max(zip(starts, starts[1:]), key=lambda s: s[1] - s[0])
        b -= 1
    speeds = {(r[4], r[5]) for r in rows[a:b + 1]}
    if len(speeds) > 1:
        raise ValueError("the tempo changes within this part: choose a part with one tempo")
    stop = rows[b + 1][3] if b + 1 < len(rows) else end
    from .audio import load

    def render(silent):
        with tempfile.TemporaryDirectory() as d:
            wav = Path(d) / "song.wav"
            cmd = ["smpltrckr", "render", str(path), "-o", str(wav), "--rate", str(rate)]
            if silent:
                cmd += ["--mute", ",".join(map(str, silent))]
            r = subprocess.run(cmd, capture_output=True, text=True)
            if r.returncode:
                raise ValueError(f"smpltrckr could not play it: {r.stderr.strip()}")
            x = load(wav)[0].mean(axis=1)
        x = x[int(rows[a][3] * rate):int(stop * rate)]
        x = np.pad(x, (0, max(0, int((stop - rows[a][3]) * rate) - len(x))))
        fade = min(len(x), int(0.01 * rate))
        x[len(x) - fade:] *= np.linspace(1, 0, fade)
        return x

    full = render(list(mute))
    plain = render([*mute, guide]) if guide else full
    loudest = max(float(np.abs(full).max()), float(np.abs(plain).max()), 1e-6)
    full, plain = full * 0.45 / loudest, plain * 0.45 / loudest
    speed, bpm = speeds.pop()
    return full, plain, {"rows": [list(r[:3]) for r in rows[a:b + 1]], "speed": speed, "bpm": float(bpm), "seconds": stop - rows[a][3],
                         "left_out": end - (stop - rows[a][3]),
                         "voice_level": 0.45 / loudest / voices(Path(path).read_bytes())}  # how loud one voice at full volume is in this sound
