"""Made-up hums whose right answer is known. Run: ./hum selftest"""
import numpy as np

from humtool.listen import listen
from tests.needs import needs

RATE = 48000


def hum(notes, bpm=125, speed=6, tail=0.6, count_in=16, noise=0.004, late=0.06, tune=0.0, vib=0.25, scoop=0.8,
        jitter=0.0, detune=0.0, seed=1, gap=0.05, gain=0.25):
    """notes: (row, rows long, midi). Returns audio and the time of row 0."""
    rng = np.random.default_rng(seed)
    row = speed * 2.5 / bpm
    zero = 0.5 + count_in * row
    end = max(r + n for r, n, _ in notes) * row
    x = rng.normal(0, noise, int((zero + end + tail) * RATE))
    for r, n, m in notes:
        t = np.arange(int((n * row - gap) * RATE)) / RATE
        p = m + tune + rng.uniform(-detune, detune) + vib * np.sin(2 * np.pi * 5.5 * t) - scoop * np.exp(-t / 0.03)
        ph = 2 * np.pi * np.cumsum(440 * 2 ** ((p - 69) / 12)) / RATE
        y = sum(np.sin(k * ph) / k**1.5 for k in range(1, 9))
        y *= np.minimum(1, np.minimum(t / 0.025, (t[-1] - t) / 0.04)) * gain
        a = int((zero + r * row + late + rng.uniform(-jitter, jitter)) * RATE)
        x[a:a + len(y)] += y[: len(x) - a]
    return x.astype(np.float32), zero


TUNE = [(0, 4, 57), (4, 4, 60), (8, 4, 64), (12, 2, 62), (14, 2, 60), (16, 6, 59), (24, 4, 57), (28, 4, 57), (32, 8, 52)]


def check(name, notes, want=None, **kw):
    ask = {k: kw.pop(k) for k in ("key", "to_key", "snap", "part", "bpm", "speed", "octave") if k in kw}
    x, zero = hum(notes, bpm=ask.get("bpm", 125), speed=ask.get("speed", 6), **kw)
    r = listen(x, RATE, zero, **ask)
    want = want or notes
    got = [(n["row"], n["midi"] - r["moved_semitones"]) for n in r["notes"]]
    assert got == [(a, m) for a, _, m in want], f"{name}: {got}"
    return r


def test_plain():
    r = check("plain", TUNE)
    assert r["key"]["used"] == "A minor", r["key"]
    assert [n["end_row"] for n in r["notes"]][5] == 22  # the rest after note 6 is kept


def test_poor_singer():
    for seed in range(6):
        check(f"poor {seed}", TUNE, tune=-0.35, detune=0.25, jitter=0.035, vib=0.4, scoop=1.5, noise=0.01, seed=seed, key="Am")


def test_low_voice():
    check("low", [(r, n, m - 17) for r, n, m in TUNE], detune=0.15, jitter=0.03)


def test_steady_lateness():
    for late in (0.0, 0.03, 0.09):
        check(f"late {late}", TUNE, late=late)


def test_other_tempos():
    check("fast", TUNE, bpm=150)
    check("slow", TUNE, bpm=90, jitter=0.03)


def test_pickup_and_late_start():
    r = check("pickup", [(-2, 2, 55)] + TUNE, want=[(14, 2, 55)] + [(a + 16, b, c) for a, b, c in TUNE])
    assert r["pickup"]
    r = check("late", [(a + 16, b, c) for a, b, c in TUNE], want=TUNE)
    assert r["empty_bars_removed"] == 1


def test_doubt_is_reported():
    r = check("sour", TUNE[:2] + [(8, 4, 63.5)] + TUNE[3:], want=TUNE[:2] + [(8, 4, 64)] + TUNE[3:], vib=0.1, key="Am")
    assert r["notes"][2]["sure"] < 0.5 and min(n["sure"] for i, n in enumerate(r["notes"]) if i != 2) >= 0.5


def test_moves_key():
    r = check("move", [(a, b, c + 1) for a, b, c in TUNE], to_key="Am")
    assert r["notes"][0]["note"][:2] == "A-", r["notes"][0]


def test_silence_and_clipping():
    r = listen(np.zeros(RATE * 2, dtype=np.float32), RATE, 0.5)
    assert not r["notes"] and r["warnings"]
    r = check("clipped", TUNE, gain=0.9)
    x, zero = hum(TUNE, gain=0.9)
    assert "too loud" in listen(np.clip(x, -1, 1), RATE, zero)["warnings"][0]


def test_slides_and_loose_eighths():
    """Like the player's first take: loose eighths, a semitone slide sung in one breath, low voice."""
    for seed in range(4):
        x, zero = hum([(r, n, m - 12) for r, n, m in TUNE], jitter=0.05, detune=0.1, seed=seed)
        r = listen(x, RATE, zero, key="Am")
        assert [n["row"] for n in r["notes"]] == [a for a, _, _ in TUNE], [n["row"] for n in r["notes"]]
    for harmonics in (1, 8):  # a pure closed-mouth tone, then a richer voice
        x, zero = hum([(0, 4, 57), (8, 4, 64), (12, 4, 60)], scoop=0.0, vib=0.1)
        t = np.arange(int(0.45 * RATE)) / RATE  # row 4: 140 ms on B, then C, without a break
        phase = 2 * np.pi * np.cumsum(440 * 2 ** ((np.where(t < 0.14, 59.0, 60.0) - 69) / 12)) / RATE
        y = sum(np.sin(k * phase) / k**1.5 for k in range(1, harmonics + 1))
        y *= np.minimum(1, np.minimum(t / 0.025, (t[-1] - t) / 0.04)) * 0.25
        at = int((zero + 4 * 0.12 + 0.06) * RATE)
        x[at:at + len(y)] += y.astype(np.float32)
        r = listen(x, RATE, zero, key="Am")
        got = [(n["row"], n["midi"] - r["moved_semitones"]) for n in r["notes"]]
        assert got == [(0, 57), (4, 60), (8, 64), (12, 60)], (harmonics, got)
        assert "slides up" in r["notes"][1]["feel"][0]


def test_real_sixteenths_survive():
    check("sixteenths", [(0, 2, 57), (2, 1, 60), (3, 1, 64), (4, 2, 62), (6, 1, 60), (7, 1, 57), (8, 4, 59), (12, 4, 57)],
          scoop=0.4, vib=0.1, gap=0.03)


def test_tapped_tempo():
    from humtool.screen import tapped

    rng = np.random.default_rng(3)
    for bpm in (60, 92, 140, 200):
        beat = 60 / bpm
        taps = np.arange(8) * beat + rng.uniform(-0.02, 0.02, 8) * beat * 2
        assert abs(tapped(taps) - bpm) < bpm * 0.02, (bpm, tapped(taps))
    assert tapped([0, 0.5]) is None
    assert abs(tapped([0, 0.5, 1.0, 1.5, 2.5, 3.0]) - 120) < 1  # one missed tap


def test_pushed_repeats():
    """Repeated notes sung without a pause, only pushed; a pulsing vibrato must stay one note."""
    def sung(level):
        t = np.arange(int(8 * 0.12 * RATE)) / RATE
        phase = 2 * np.pi * 110 * t
        y = sum(np.sin(k * phase) / k**1.5 for k in range(1, 9)) * 10 ** (level(t) / 20)
        y *= np.minimum(1, np.minimum(t / 0.025, (t[-1] - t) / 0.04)) * 0.15
        x, zero = hum([(0, 4, 48), (12, 4, 52), (16, 4, 45)], scoop=0.0, vib=0.1)
        at = int((zero + 4 * 0.12 + 0.06) * RATE)
        x[at:at + len(y)] += y.astype(np.float32)
        return [n["row"] for n in listen(x, RATE, zero)["notes"]]

    def pushed(t):  # fades 5 dB, jumps back 5 dB on the next beat, fades again
        s = t % 0.48
        return np.where((t > 0.48) & (s < 0.05), -5 + 100 * s, -np.minimum(5, 14 * s))

    assert sung(pushed) == [0, 4, 8, 12, 16], sung(pushed)
    swell = sung(lambda t: 2 * np.sin(2 * np.pi * 5.5 * t))
    assert swell == [0, 4, 12, 16], swell


def test_fix_dial():
    """0 keeps a sour note, high settings move it into the key, and onto the chord on a beat."""
    line = [(0, 4, 57), (4, 4, 60), (8, 4, 61.35), (12, 4, 64), (16, 4, 57)]  # the third is sour
    x, zero = hum(line, vib=0.1, scoop=0.0)

    def third(**kw):
        r = listen(x, RATE, zero, key="Am", **kw)
        assert len(r["notes"]) == 5
        return r["notes"][2]["midi"] - r["moved_semitones"], r["notes"][2]["moved"]

    assert third(fix=0) == (61, False)
    assert third(fix=8)[0] in (60, 62) and third(fix=8)[1]
    a_minor, d_minor = [9, 0, 4], [2, 5, 9]
    places = [[0, 0, r] for r in range(64)]
    assert third(fix=10, places=places, chords=[a_minor] * 64)[0] == 60
    assert third(fix=10, places=places, chords=[d_minor] * 64)[0] == 62


def test_chords_are_heard():
    from humtool.audio import add, voice
    from humtool.song import chords

    x = np.zeros(RATE * 8)
    want = [(0, 4, 7), (9, 0, 4), (5, 9, 0), (7, 11, 2)]  # C, Am, F, G as broken chords
    for bar, chord in enumerate(want):
        for i in range(8):
            add(x, bar * 1.92 + i * 0.24, voice(48 + chord[i % 3], 0.4))
    got = chords(x, RATE, 0.12, 64)
    assert [tuple(got[b * 16 + 8]) for b in range(4)] == want, got


def test_starting_later_in_the_song():
    from humtool.screen import options, parts

    ask = dict(bpm=120, speed=6, beat=4, key=None, to_key=None, fix=10, part="melody", octave=0, step=None, skip=64,
               places=[[p, 5, r] for p in range(3) for r in range(64)], chords=[[0, 4, 7]] * 64 + [[9, 0, 4]] * 128)
    assert parts(ask) == [0, 64, 128]
    o = options(ask)
    assert o["places"][0] == [1, 5, 0] and len(o["places"]) == 128 and o["chords"][0] == [9, 0, 4]


def test_longest_stretch_in_one_tempo():
    needs("songs/mystic.mod")
    from humtool.song import backing, room

    x, _, facts = backing("songs/mystic.mod", RATE)
    assert facts["bpm"] == 126 and facts["rows"][-1] == [9, 9, 27] and facts["left_out"] > 1
    assert abs(len(x) / RATE - facts["seconds"]) < 0.01
    assert room("songs/mystic.mod", facts["rows"][:64])[0] == "voice 1: free"


def test_singing_that_wanders_still_finds_its_rows():
    from humtool.listen import place_sung

    row, rng = 0.108, np.random.default_rng(1)
    for steps, least in (((2, 4, 2, 4, 4, 6, 2), 0.95), ((3, 1, 4, 2, 2, 3, 3), 0.8)):  # straight, and syncopated
        rows, right = np.cumsum((0, *steps * 5)), []
        for _ in range(6):
            wander = np.repeat(rng.normal(0, 0.028, 6), 7)[:len(rows)]  # each phrase a little early or late
            found, lag = place_sung(np.sort(rows * row + 0.055 + wander + rng.normal(0, 0.018, len(rows))), row, 1, 4)
            right.append(np.mean(np.array(found) == rows))
            assert len(set(found)) == len(found)
        assert np.median(right) >= least, (steps, right)
