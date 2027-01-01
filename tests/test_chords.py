"""Strummed chords made by the guitar here, whose right answer is known."""
import tempfile
from pathlib import Path

import numpy as np

from humtool import audio, chords, guitar, kit, song
from humtool.tracker import RATE


def strummed(names, bpm=100, hand=(0, 4, 6, 10, 12), bars_each=0.5, gain=0.2, seed=1, held={}):
    rng, row = np.random.default_rng(seed), 15 / bpm
    size = int(16 * bars_each)
    x = rng.normal(0, 0.0005, int((1.5 + len(names) * size * row) * audio.RATE))
    find = {chords.name(c): c for c in chords.CHORDS}
    for i, n in enumerate(names):
        y = guitar.strum(find[n], held=held.get(n))
        y = np.interp(np.arange(0, len(y) - 1, RATE / audio.RATE), np.arange(len(y)), y / np.abs(y).max()) * gain
        rows = [r for r in range(i * size, (i + 1) * size) if r % 16 in hand or r == i * size]
        for r, end in zip(rows, rows[1:] + [(i + 1) * size]):
            audio.add(x, 0.5 + r * row + 0.03 + rng.normal(0, 0.012), y[: int((end - r) * row * audio.RATE)] * rng.uniform(0.7, 1))
    return x


def got(names, **more):
    r = chords.listen(strummed(names, **more), audio.RATE, 0.5, 100)
    return r["loop"], [chords.name(c) for c in r["chords"]], r


def test_chord_loop():
    four = ["G", "G", "D", "D", "Em", "Em", "C", "C"]
    loop, heard, r = got(four * 2)
    assert loop == 4 and heard == four, (loop, heard)
    assert set(r["strums"]) >= {0, 4, 6, 12}, r["strums"]


def test_two_chords_in_a_bar():
    names = ["Am", "F", "C", "G"]
    loop, heard, _ = got(names * 3)
    assert loop == 2 and heard == names, (loop, heard)


def test_no_repeat_is_kept_as_played():
    names = ["A", "A", "F#m", "F#m", "Bm", "Bm", "E", "E"]
    loop, heard, r = got(names)
    assert loop == 4 and heard == names and r["as_played"], (loop, heard)


def test_one_strum_per_bar():
    names = ["G", "D", "Em", "C"] * 2
    loop, heard, r = got(names, hand=(), bars_each=1)
    assert r["bars"] == 8 and loop == 4 and heard == [n for n in names[:4] for _ in (0, 1)], (r["bars"], loop, heard)
    loop, heard, r = got(names + ["G"], hand=(), bars_each=1)  # and a last chord to finish
    assert loop == 4 and heard == [n for n in names[:4] for _ in (0, 1)], (r["bars"], loop, heard)


def test_a_chord_held_over_two_bars():
    loop, heard, r = got(["G", "C"], hand=(), bars_each=2)
    assert r["bars"] >= 3 and heard[0] == "G" and heard[-1] == "C", (r["bars"], heard)


def test_low_string_under_a_bar_chord():
    """7 7 9 9 7 7 has the same three notes as 7 9 9 9 7 7: only the hand tells them apart."""
    names = ["B", "B", "F#", "F#", "Abm", "Abm"]
    for last, held in (("Esus2", [47, 52, 59, 64, 66, 71]), ("Esus2", [52, 59, 64, 66, 71]), ("Bsus4", [47, 54, 59, 64, 66, 71])):
        for seed in (1, 2, 3):
            _, heard, _ = got((names + [last] * 2) * 2, held={last: held}, seed=seed)
            assert heard == names + [last] * 2, (last, held, heard)


def test_silence_is_no_chord():
    assert chords.listen(np.zeros(audio.RATE * 4), audio.RATE, 0.5)["warnings"]


def test_every_chord_has_a_hand_shape():
    for c in chords.CHORDS:
        f = guitar.fingers(c)
        assert len(f) >= 4 and {n % 12 for n in f} <= {(c[0] + s) % 12 for s in chords.SHAPES[c[1]]} and f[0] % 12 == c[0], (chords.name(c), f)


def test_adding_guitar_keeps_the_tempo_and_the_drums():
    r = {"slot_rows": 8, "bar_rows": 16, "chords": [[7, ""], [0, ""], [2, ""]] * 2, "strums": {0: 0.9, 4: 0.8, 8: 0.9}}
    for beat, bar in (({0: {"kick": 1}, 8: {"snare": 1}}, 16), ({0: {"kick": 1}, 4: {"hat": 1}}, 12)):
        with tempfile.TemporaryDirectory() as d:
            a, b = Path(d) / "a.mod", Path(d) / "b.mod"
            kit.write_mod(a, "a", beat, bar, bar, 98, 5)
            before = a.read_bytes()
            for style in guitar.STYLES:
                guitar.write_song(b, a, bar, r, style)
                old, new = song.timeline(a), song.timeline(b)
                assert abs(old[1] - new[1]) < 1e-6 and [q[2:] for q in old[0]] == [q[2:] for q in new[0]], (style, old[1], new[1])
                places = [[q[:3] for q in t[0]] for t in (old, new)]
                assert song.room(a, places[0])[0] == song.room(b, places[1])[0], "drums changed"
            assert a.read_bytes() == before
