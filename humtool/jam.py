"""Noodling over a section of a song: it goes round and round, the player tries things, and what they played most often is what they meant.
Because the section sets the clock, each round can be laid over the others. What is kept goes into a copy of the song, on free tracks or in place of muted ones."""
import json
import time
from collections import Counter
from pathlib import Path

import numpy as np

from . import audio, noodle, song
from .keyboard import rounds, tidy
from .noodle_screen import LONGEST, Noodle
from .screen import FIRST, write

STAY = (8, 11, 13, 15)  # effects that steer the song or the game, and not the sound of their own track


def stays(c):
    return c[2] & 15 in STAY and (c[3] or c[2] & 15 != 8) or c[2] & 15 == 14 and c[3] >> 4 == 8


def stretch(path, start, end):
    """The rows from one place [position, row] up to another (None: to the end), as (order position, pattern, row, seconds, speed, bpm), and where they stop in seconds."""
    rows, whole = song.timeline(path)
    at = {(r[0], r[2]): i for i, r in enumerate(rows)}
    a, b = at.get(tuple(start)), len(rows) if end is None else at.get(tuple(end))
    if a is None or b is None or b <= a:
        raise ValueError("That section is not in this version of the song.")
    if len({r[4:] for r in rows[a:b]}) > 1:
        raise ValueError("The tempo changes inside this section. Split it where the speed changes, and noodle over one of the halves.")
    if b - a < 8:
        raise ValueError("That is too short to noodle over: choose at least two beats.")
    return rows, a, b, rows[b][3] if b < len(rows) else whole


def make_room(data, places, replace=()):
    """The song with patterns of its own wherever the section plays, so that nothing changes elsewhere, and with these tracks emptied there.
    Returns (song, places). A silent mood or a tempo on an emptied track moves to another track."""
    data, n = bytearray(data), song.voices(data)
    size, orders, count = 256 * n, list(data[952:952 + data[950]]), max(data[952:1080]) + 1
    new = {}
    for pos in sorted({p[0] for p in places}):
        if any(orders[i] == orders[pos] for i in range(len(orders)) if i != pos):
            if count > 99:
                raise ValueError("This song has no room for more patterns.")
            at = 1084 + orders[pos] * size
            data[1084 + count * size:1084 + count * size] = data[at:at + size]
            data[952 + pos] = orders[pos] = count
            count += 1
        new[pos] = orders[pos]
    places = [(pos, new[pos], row) for pos, _, row in places]
    cell = lambda p, v, r: 1084 + (p * 64 + r) * 4 * n + 4 * (v - 1)
    for _, p, r in places:
        for v in replace:
            at = cell(p, v, r)
            c = bytes(data[at:at + 4])
            data[at:at + 4] = bytes(4)
            if stays(c):
                other = next((w for w in range(1, n + 1) if w not in replace and not data[cell(p, w, r) + 2] & 15 and not data[cell(p, w, r) + 3]), None)
                if other is None:
                    raise ValueError("A muted track carries a signal for the song that fits nowhere else. Mute another one.")
                to = cell(p, other, r)
                data[to + 2] |= c[2] & 15
                data[to + 3] = c[3]
    return bytes(data), places


def meant(played, rows):
    """What was meant, from several rounds of the same section: [round: [{"on", "off", "midi", "loud"}]] in rows. Returns tunes as noodle.py makes them, each with a "label".
    The first is what most rounds agree on; if they hardly agree, the player was trying different things, and then it is the last round. Every round is there too."""
    played = [r for r in played if r]
    if not played:
        return []
    k = len(played)
    line = tidy([n | {"on": n["on"] + i * rows, "off": n["off"] + i * rows} for i, r in enumerate(played) for n in r], rows * k)
    each = [{} for _ in played]  # round: {row: {pitch: (rows long, loud)}}
    for n in line:
        i, row = divmod(n["row"], rows)
        each[i].setdefault(row, {})[n["midi"]] = (min(n["end_row"] - n["row"], rows - row), n["loud"])

    def tune(label, spots, times):
        for a, b in zip(spots, [*spots[1:], {"row": rows}]):
            a["wait"] = b["row"] - a["row"]
        return {"label": label, "spots": spots, "rows": rows, "bar": 16, "played_rows": rows, "times": times, "events": len(spots)}

    def spot(row, said, times):
        """said: the {pitch: (long, loud)} of each round that played something here."""
        ways = Counter(frozenset(s) for s in said)
        best, right = ways.most_common(1)[0]
        if right < 0.5 * len(said) and max(map(len, ways)) > 1:  # no two chords quite alike: the notes that most of them have
            best = frozenset(p for p, c in Counter(p for s in said for p in s).items() if c >= 0.5 * len(said)) or best
            right = sum(best <= set(s) for s in said)
        long = {str(p): max(1, round(float(np.median([s[p][0] for s in said if p in s])))) for p in best}
        others = [sorted(w) for w, c in ways.most_common() if w != best and c >= max(1, 0.15 * times)][:3]
        return {"row": row, "pitches": sorted(best), "long": long, "times": times, "right": right, "others": others, "pick": 0, "lean": 1.0,
                "loud": round(float(np.median([v[1] for s in said for v in s.values()])), 2), "unsure": times > 1 and (right < 2 or right < 0.55 * times)}

    alone = [tune(f"Round {i}", [spot(r, [e[r]], 1) for r in sorted(e)], 1) for i, e in enumerate(each, 1) if e]
    if len(alone) < 2:
        return alone
    left, spots, matched, total = [dict(e) for e in each], [], 0, sum(map(len, each))
    while True:
        votes = {}
        for e in left:
            for r in e:
                for near, much in ((r, 1.0), (r - 1, 0.45), (r + 1, 0.45)):
                    if near == r or near not in e:
                        votes[near] = votes.get(near, 0) + much
        rows_left = [r for r in votes if any(r in e for e in left)]
        if not rows_left:
            break
        row = max(rows_left, key=lambda r: (votes[r], -(r % 4), -r))
        said = [e.pop(near) for e in left if (near := next((q for q in (row, row - 1, row + 1) if q in e), None)) is not None]
        if len(said) >= 0.5 * k:
            spots.append(spot(row, said, k))
            matched += spots[-1]["right"]
    alone.reverse()  # the newest first
    if not spots or matched < 0.5 * total:
        return alone
    return [tune("All rounds together", sorted(spots, key=lambda s: s["row"]), k), *alone]


def prepare(folder, path, title, start, end, name, mute=(), source="keys", sound=None):
    """Writes down what a jam needs: the sound of the section without the muted tracks, a bar to lead in, and the rows it covers."""
    rows, a, b, stop = stretch(path, start, end)
    speed, bpm = rows[a][4:]
    step, begin = speed * 2.5 / bpm, rows[a][3]
    full, count = song.whole(path, audio.RATE), song.voices(Path(path).read_bytes())
    loudest = max(float(np.abs(full).max()), 1e-6)  # by the whole song, so that every section is as loud as it is in there
    if mute:
        full = song.whole(path, audio.RATE, mute)
    want = lambda p, q: np.pad(x := full[max(0, round(p * audio.RATE)):round(q * audio.RATE)], (0, max(0, round(q * audio.RATE) - max(0, round(p * audio.RATE)) - len(x)))) * 0.45 / loudest
    loop = want(begin, begin + (b - a) * step)
    lead = np.zeros(round(16 * step * audio.RATE), dtype=np.float32)
    if a >= 16 and len({r[4:] for r in rows[a - 16:a + 1]}) == 1:
        before = want(begin - 16 * step, begin)
        lead[:len(before)] += before[:len(lead)]
    for i in range(4):
        audio.add(lead, i * 4 * step, audio.tone(2400 if i == 0 else 1800, 0.05, 0.3 if i == 0 else 0.2))
    audio.save(folder / "song.wav", loop)
    audio.save(folder / "lead.wav", lead)
    places = [list(r[:3]) for r in rows[a:b]]
    (folder / "request.json").write_text(json.dumps({
        "kind": "jam", "name": "jam", "title": title, "section": name, "over": str(Path(path).resolve()), "bpm": float(bpm), "speed": speed, "beat": 4, "sound": sound, "with": source, "mute": list(mute), "places": places,
        "sections": [[0, len(places), name]], "voice_level": 0.45 / loudest / count, "from": list(start), "to": None if end is None else list(end)}, indent=1))


def free_tracks(path, places):
    data = Path(path).read_bytes()
    return [v for v in range(1, song.voices(data) + 1) if not any(any(song.cell(data, p, v, r)) for _, p, r in places)]


class Jam(Noodle):
    def __init__(self, folder):
        super().__init__(folder)
        self.lead, self.all = audio.load(folder / "lead.wav")[0][:, 0], []
        if (folder / "jam.json").exists():
            saved = json.loads((folder / "jam.json").read_text())
            self.source, self.all, self.tunes, self.which, self.files, self.used = (saved[k] for k in ("source", "rounds", "tunes", "which", "files", "used"))
            self.sound = self.find(saved["sound"])
        self.played_so_far = [n for r in self.all for n in r]
        self.free = len(free_tracks(self.ask["over"], self.ask["places"]))

    @property
    def step(self):
        """Seconds a row."""
        return self.ask["speed"] * 2.5 / self.ask["bpm"]

    @property
    def length(self):
        """Rows in the section."""
        return len(self.ask["places"])

    def save(self):
        write(self.folder, "jam.json", {"source": self.source, "rounds": self.all, "tunes": self.tunes, "which": self.which, "files": self.files, "used": self.used, "sound": self.identity()})

    def record(self):
        self.stop()
        self.message, self.spot = "", None
        if self.source == "keys":
            self.engine.start(self.lead, self.song)
        else:
            around = max(1, min(60, int(LONGEST / 3 / (len(self.song) / audio.RATE))))
            self.track = np.concatenate([np.zeros(round(FIRST * audio.RATE)), self.lead, *[self.song] * around, np.zeros(audio.RATE)])
            file = self.folder / "track.wav"
            audio.save(file, self.track)
            try:
                self.rec = audio.Recorder(file)
            except RuntimeError as e:
                self.message = str(e)
                return
        self.mode, self.played, self.playing, self.began = "recording", [], {}, time.monotonic()

    def place(self):
        """Where the recording is: (round, from 0, and how far through it, 0 to 1); before the first round, (-1, 0)."""
        if self.rec:
            at = None if self.rec.started is None else time.monotonic() - self.rec.started - len(self.lead) / audio.RATE
        else:
            at = self.engine.heard()
        if at is None or at < 0:
            return -1, 0.0
        k, rest = divmod(at, self.length * self.step)
        return int(k), rest / (self.length * self.step)

    def over_now(self):
        """Whether the music of a recording with the mic has run out."""
        return bool(self.rec and self.rec.player and self.rec.player.poll() is not None)

    def finish_recording(self, when, keep=True):
        if self.source == "keys":
            self.struck()
            stopped = self.position(when)
            for midi in list(self.playing):
                self.end(midi, when)
            notes = self.played
            self.stop()
        else:
            x = self.rec.stop()
            self.rec, self.mode, notes, stopped = None, "idle", [], 0
            (self.folder / "track.wav").unlink(missing_ok=True)
            if keep and len(x):
                self.think("Listening to what you played...")
                mic = audio.best_mic(x)[:-int(0.12 * audio.RATE)]  # without the key that stopped it
                try:
                    zero = audio.first_click(x[:, 0], self.track, FIRST) + FIRST + len(self.lead) / audio.RATE
                except RuntimeError:
                    self.message = "I lost the beat in that recording, so I can't use it. Please try again."
                    return
                self.files += 1
                audio.save(self.folder / f"raw{self.files}.wav", mic)
                notes = [n | {"on": n["on"] - zero, "off": n["off"] - zero} for n in noodle.heard(mic, audio.RATE, self.source == "guitar")]
                stopped = len(mic) / audio.RATE - zero
        self.played, self.playing = [], {}
        if not keep:
            self.message = "Thrown away."
            return
        notes = [{"on": n["on"] / self.step, "off": n["off"] / self.step, "midi": n["midi"], "loud": n["loud"]} for n in notes if n["on"] / self.step > -1.5]
        new = [r for _, r in rounds(notes, self.length, (stopped or 0) / self.step)]
        if not new:
            self.message = "I heard nothing to go by." + ("" if self.source == "keys" else " Is the mic on, and close enough?")
            return
        self.all += new
        self.played_so_far = [n for r in self.all for n in r]
        self.used.append(self.source)
        self.save()
        self.understand()

    def understand(self):
        self.think("Working out what you meant...")
        self.tunes = [t | {"bpm": self.ask["bpm"] * 6 / self.ask["speed"]} for t in meant(self.all, self.length)]
        self.which, self.spot = 0, None
        self.message = "You played something different each time, so here is your last round. The others are in the list." if len(self.tunes) > 1 and self.tunes[0]["label"] != "All rounds together" else ""
        self.save()
        self.hear()

    def round_about(self, score, begin=0):
        """The section with these notes in it, going round from this row."""
        whole, off = self.length * self.step, begin * self.step
        cut = min(len(self.song), round(off * audio.RATE))
        self.engine.start(np.zeros(1, dtype=np.float32), np.concatenate([self.song[cut:], self.song[:cut]]),
                          [e for a, b, midi, loud in score for e in (((a - off) % whole, self.instrument, midi, loud * self.level), ((a - off + max(0.03, b - a) - 0.01) % whole, self.instrument, midi, None))])
        self.mode = "listening"

    def hear(self, begin=0):
        self.stop()
        if self.tune:
            self.round_about([(n["row"] * self.step, n["end_row"] * self.step, n["midi"], n["loud"]) for n in noodle.notes_of(self.tune)], begin)

    def hear_own(self):
        """One round just as it was played: the chosen one, or the newest."""
        self.stop()
        if self.all:
            name = self.tune["label"] if self.tune else ""
            i = int(name.split()[1]) - 1 if name.startswith("Round ") else len(self.all) - 1
            mine, whole = [r for r in self.all if r][min(i, len(self.all) - 1)], self.length * self.step
            self.round_about([(max(0, n["on"] * self.step), min(whole, n["off"] * self.step), n["midi"], n["loud"]) for n in mine])

    def into_song(self, name, replace=()):
        """A copy of the song with the part in it, and its path. Raises ValueError, in plain words, when it doesn't fit."""
        source, places = Path(self.ask["over"]), self.ask["places"]
        if not replace and not free_tracks(source, places):
            raise ValueError("Every track is busy in this section. Mute the one your part should take the place of, and keep it again.")
        data, new = make_room(source.read_bytes(), places, replace)
        base = self.folder / "base.mod"
        base.write_bytes(data)
        before = self.ask
        self.ask = self.ask | {"over": str(base), "places": new, "name": name}
        try:
            out = self.finish()
        finally:
            self.ask = before
            base.unlink(missing_ok=True)
        if "no_copy" in out["result"]:
            raise ValueError("It doesn't fit: " + out["result"]["no_copy"] + ". Mute a track it may take the place of, and keep it again.")
        path = Path(out["result"]["copy"])
        hush(path, new, replace)
        return path, out


def hush(path, places, replace):
    """A note still ringing on a replaced track when the section begins is let go there."""
    data, n = bytearray(path.read_bytes()), song.voices(path.read_bytes())
    _, p, r = places[0]
    for v in replace:
        at = 1084 + (p * 64 + r) * 4 * n + 4 * (v - 1)
        if not any(data[at:at + 4]):
            data[at + 2:at + 4] = b"\x0e\xc0"
    path.write_bytes(data)
