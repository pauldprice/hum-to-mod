"""Sounds to play on a keyboard: a few made from scratch, those of a song, and the voices in the library."""
import numpy as np

from .synth import C3, Instrument

LOOP = round(C3) // 2 * 2  # one second: every whole number of Hz comes round exactly
F = 523  # what C-3 sounds like, in whole Hz (the real one is 523.25)


def _time(seconds):
    return np.arange(int(seconds * C3)) / C3


def _out(x, fade=0.15):
    n = min(len(x), int(fade * C3))
    x[len(x) - n:] *= np.linspace(1, 0, n)
    return x / np.abs(x).max()


def _struck(base, partials, seconds, attack=0.002):
    """Partials (times the pitch, strength, how fast each dies)."""
    t = _time(seconds)
    return _out(sum(a * np.sin(2 * np.pi * base * k * t) * np.exp(-t * d) for k, a, d in partials if base * k < C3 / 2.2) * np.minimum(1, t / attack))


def _held(partials, attack):
    """Partials (Hz, strength) that stay on: an attack, then one second that repeats."""
    rng, t = np.random.default_rng(3), np.arange(LOOP + LOOP // 4 * 2) / LOOP
    x = sum(a * np.sin(2 * np.pi * round(f) * t + rng.uniform(0, 6)) for f, a in partials if f < C3 / 2.2)
    x = x / np.abs(x).max() * np.minimum(1, t / attack)
    return x, (len(x) - LOOP, len(x))


def piano(base):
    """Two strings a note, a little apart, each partial with a quick and a slow way to die, and the knock of the hammer."""
    octave, rng = np.log2(base / 523), np.random.default_rng(8)
    seconds, stiff = {-2: 5.5, 0: 3.2, 2: 1.2}[round(octave)], 0.0003 * 2 ** (octave * 0.8)
    t, x = _time(seconds), 0
    for k in range(1, 40):
        f = base * k * np.sqrt(1 + stiff * k * k)
        if f > C3 / 2.2:
            break
        loud = abs(np.sin(np.pi * k * 0.121)) / k ** (1.15 + 0.12 * (octave + 2)) * 2.5
        slow = (0.35 + 0.16 * k) * 2 ** (0.55 * octave)
        for cents in (-0.7, 0.8):
            x = x + loud * np.sin(2 * np.pi * f * 2 ** (cents / 1200) * t + rng.uniform(0, 0.6)) * (0.72 * np.exp(-t * slow * 4.5) + 0.28 * np.exp(-t * slow))
    knock = np.convolve(rng.normal(0, 1, len(t)), np.ones(10) / 10, "same") * np.exp(-t * 70)
    return _out((x / np.abs(x).max() + 0.12 * knock) * np.minimum(1, t / 0.0015), 0.3), None


def electric_piano(base):
    t = _time(2.4)
    x = np.sin(2 * np.pi * base * t + 1.6 * np.exp(-t * 5) * np.sin(2 * np.pi * base * t))
    if base * 7 < C3 / 2.2:
        x += 0.25 * np.exp(-t * 18) * np.sin(2 * np.pi * 7 * base * t)
    return _out(x * np.exp(-t * 1.5) * np.minimum(1, t / 0.002)), None


def organ(base):
    return _held([(base * k, a) for k, a in ((1, 1), (2, 0.6), (3, 0.35), (4, 0.3), (6, 0.12), (8, 0.1))], 0.015)


def strings(base):
    return _held([(base * k + d * k**0.5, a / k**1.2) for k in range(1, 24) for d, a in ((-4, 0.07), (-2, 0.08), (0, 1), (3, 0.08), (5, 0.07))], 0.13)


def synth_lead(base):
    return _held([(base * k + d, a / k) for k in range(1, 30) for d, a in ((0, 1), (3, 0.2))], 0.006)


def bass(base):
    low, t = base / 4, _time(1.8)
    x = sum(np.sin(2 * np.pi * low * k * t) / k * np.exp(-t * (0.8 + 0.7 * k)) for k in range(1, 20) if low * k < C3 / 2.2)
    return _out(np.tanh(1.6 * x) * np.minimum(1, t / 0.004)), None


def harp(base):
    return _struck(base, [(k, abs(np.sin(np.pi * k * 0.3)) / k**1.5, 2 + 0.9 * k) for k in range(1, 24)], 1.8, 0.004), None


def music_box(base):
    return _struck(base, [(1, 1, 2.2), (2, 0.25, 3.5), (3, 0.22, 6), (5.4, 0.12, 14)], 2.2), None


def marimba(base):
    return _struck(base, [(1, 1, 6), (3.9, 0.35, 16), (9.2, 0.12, 40)], 0.9), None


OWN = {"piano": (piano, 64), "electric piano": (electric_piano, 64), "organ": (organ, 64), "strings": (strings, 64), "synth lead": (synth_lead, 58),
       "bass": (bass, 64), "harp": (harp, 64), "music box": (music_box, 64), "marimba": (marimba, 64)}


def own():
    out = []
    for name, (how, volume) in OWN.items():
        make = lambda shift, how=how: how(round(F * 2 ** (shift / 12)))
        x, loop = make(0)
        out.append(Instrument(name, x, loop, volume, make=make))
        out[-1].lift = 24 if name == "bass" else 0  # it sounds two octaves below what is written: right for the computer's keys, far too deep for a piano's left hand
    return out


def of_song(path, source="song", only_played=False):
    """The samples of a .mod, as it would play them."""
    from pathlib import Path

    from . import song

    data = Path(path).read_bytes()
    n = song.voices(data)
    at, played = 1084 + (max(data[952:1080]) + 1) * 256 * n, set()
    for i in range(1084, at, 4):
        played.add((data[i] & 240) | data[i + 2] >> 4)
    out = []
    for i in range(31):
        h = data[20 + 30 * i:50 + 30 * i]
        size, start, long = (int.from_bytes(h[a:a + 2], "big") * 2 for a in (22, 26, 28))
        x = np.frombuffer(data[at:at + size], dtype=np.int8) / 128
        at += size
        if len(x) > 2 and (i + 1 in played or not only_played):
            fine = (h[24] & 15) - (16 if h[24] & 8 else 0)
            name = h[:22].split(b"\0")[0].decode("latin-1").strip() or f"sample {i + 1:02d}"
            out.append(Instrument(name, x, (start, min(len(x), start + long)) if long > 2 and start < len(x) else None, h[25], 2 ** (fine / 96), i + 1, source))
    return out


def of_library():
    from . import library

    out = []
    for e in library.everything():
        clip = library.folder(e) / "clip.mod"
        if e["kind"] == "voice" and clip.exists():
            found = of_song(clip, "library", True)
            for i in found:
                i.name, i.number = e["title"] if len(found) == 1 else f"{e['title']}: {i.name}", None
                i.volume = min(64, round(i.volume * 1.5))  # made for songs of 4 voices, where each is louder
            out += found
    return out


def choices(over=None):
    mine, there = own(), of_song(over) if over else []
    for s in there:  # one of these sounds, put into the song earlier, answers a piano the same way
        s.lift = next((q.lift for q in mine if q.name == s.name and abs(len(q.x) - len(s.x)) < 4), 0)
    return [*there, *mine, *of_library()]


def put(tracker, number, instrument):
    """Into an open song, sounding just as it was played."""
    tracker.sample(number, instrument.name[:22], instrument.x[:-1], max(1, round(instrument.volume * min(1, float(np.abs(instrument.x).max())))))  # the tracker makes it full loudness
    more = {"finetune": round(96 * np.log2(instrument.tune))} if instrument.tune != 1 else {}
    if instrument.loop:
        a, b = instrument.loop
        more |= {"loop_start": int(a), "loop_length": int(b - a)}
    if more:
        tracker("sample_set", sample=number, **more)


def save(path, instrument):
    np.savez_compressed(path, x=instrument.x[:-1], loop=instrument.loop or (0, 0), volume=instrument.volume, tune=instrument.tune, name=instrument.name)


def load(path):
    """What `save` wrote; then `put(tracker, number, load(path))`."""
    d = np.load(path)
    return Instrument(str(d["name"]), d["x"], tuple(int(v) for v in d["loop"]) if d["loop"][1] else None, int(d["volume"]), float(d["tune"]))
