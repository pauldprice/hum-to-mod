"""Single notes picked on the guitar made here."""
import numpy as np

from humtool import audio, guitar
from humtool.listen import listen
from humtool.tracker import RATE


def picked(line, bpm=139):
    rng, row = np.random.default_rng(2), 15 / bpm
    x = rng.normal(0, 0.0004, int((3 + (line[-1][0] + 8) * row) * audio.RATE))
    for i, (r, m) in enumerate(line):
        y = guitar.body(guitar.string(m, 2.4))
        y = np.interp(np.arange(0, len(y) - 1, RATE / audio.RATE), np.arange(len(y)), y / np.abs(y).max()) * 0.15
        end = line[i + 1][0] if i + 1 < len(line) else r + 8
        audio.add(x, 1 + r * row + 0.03 + rng.normal(0, 0.012), y[: int((end - r) * row * audio.RATE)])
    return x


def check(line):
    r = listen(picked(line), audio.RATE, 1.0, 139, 6, key="B", part="bass", fix=9, plucked=True)
    assert [(n["row"], n["midi"] - r["moved_semitones"]) for n in r["notes"]] == line


def test_fast_repeated_low_notes():
    check([(b * 16 + q, m) for b, m in enumerate((47, 42, 44, 40)) for q in range(0, 16, 2)])


def test_a_moving_bass_line():
    check([(b * 16 + q, m + d) for b, m in enumerate((47, 42, 44, 40)) for q, d in ((0, 0), (6, 0), (8, 7), (12, 12), (14, 7))])


def test_notes_stay_as_played():
    line = [(0, 40), (4, 51), (8, 40), (12, 51), (16, 40), (20, 45), (24, 47), (28, 50), (32, 52)]
    chords = [[4, 8, 11]] * 48
    r = listen(picked(line), audio.RATE, 1.0, 139, 6, key="B", part="bass", fix=10, plucked=True, chords=chords)
    assert [n["midi"] - r["moved_semitones"] for n in r["notes"]] == [m for _, m in line]


def test_no_guitar():
    assert listen(np.random.default_rng(1).normal(0, 0.0005, audio.RATE * 3), audio.RATE, 0.5, plucked=True)["warnings"]
