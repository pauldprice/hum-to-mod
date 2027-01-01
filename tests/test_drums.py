"""Made-up beats from the drum kit itself, whose right answer is known."""
import numpy as np

from humtool import audio, drums, kit

ROCK = "B.H.S.H.B.B.S.H."
KIND = {v: k for k, v in drums.LETTER.items()}


def mouth(kind, rng):
    """One sound, a little different every time."""
    y = kit.make(kind)[: int(0.2 * kit.PLACE[kind][2])]
    y = np.interp(np.arange(0, len(y) - 1, rng.uniform(0.9, 1.1) * kit.PLACE[kind][2] / audio.RATE), np.arange(len(y)), y)
    return 0.3 * rng.uniform(0.6, 1) * y


def ear(seed=1):
    rng = np.random.default_rng(seed)
    out = {}
    for kind in drums.KINDS:
        x = rng.normal(0, 0.0005, 6 * audio.RATE)
        for i in range(8):
            audio.add(x, 0.3 + 0.7 * i, mouth(kind, rng))
        out[kind] = [h[1] for h in drums.examples_of(x, audio.RATE)]
        assert len(out[kind]) == 8, (kind, len(out[kind]))
    return drums.Ear(out)


def beat(text, rows, bpm=100, loose=0.015, seed=2):
    rng, row = np.random.default_rng(seed), 15 / bpm
    x = rng.normal(0, 0.0005, int((1 + rows * row) * audio.RATE))
    for r in range(rows):
        if (c := text[r % len(text)]) != ".":
            audio.add(x, 0.5 + r * row + 0.04 + rng.normal(0, loose), mouth(KIND[c], rng)[: int(1.7 * row * audio.RATE)])
    return x


def want(text):
    return {r: [KIND[c]] for r, c in enumerate(text) if c != "."}


def plain(result):
    return {r: list(d) for r, d in result["grid"].items()}


def test_drum_loop():
    knows = ear()
    assert all(right == count for right, count, _ in knows.mixed_up().values())
    r = drums.listen(beat(ROCK, 64), audio.RATE, 0.5, knows, 100)
    assert r["loop"] == 1 and plain(r) == want(ROCK), r["grid"]
    r = drums.listen(beat(ROCK, 65), audio.RATE, 0.5, knows, 100)  # with a last hit on the one
    assert r["bars"] == 4 and plain(r) == want(ROCK)


def test_two_bar_loop():
    text = "B.H.S.H.B.B.S.H.B.S.B.S.S.S.C..."
    r = drums.listen(beat(text, 64), audio.RATE, 0.5, ear(), 100)
    assert r["loop"] == 2 and plain(r) == want(text), (r["loop"], r["grid"])


def test_one_mistake_is_outvoted():
    text = ROCK * 2 + "B.H.S.HHB.B.S..." + ROCK
    r = drums.listen(beat(text, 64), audio.RATE, 0.5, ear(), 100)
    assert r["loop"] == 1 and plain(r) == want(ROCK), r["grid"]
    r = drums.listen(beat(text, 64), audio.RATE, 0.5, ear(), 100, loop=0)
    assert plain(r) == want(text), "as played keeps it"


def test_waltz_and_silence():
    text = "B...S...S..."
    r = drums.listen(beat(text, 48), audio.RATE, 0.5, ear(), 100, bar_beats=3)
    assert r["loop"] == 1 and plain(r) == want(text)
    assert drums.listen(np.zeros(audio.RATE * 3), audio.RATE, 0.5, ear())["warnings"]


def test_short_takes():
    for rows in (4, 16, 24):
        r = drums.listen(beat(ROCK, rows), audio.RATE, 0.5, ear(), 100)
        assert plain(r) == want(ROCK * 2 if rows > 16 else ROCK[:rows]) or rows == 24 and set(plain(r)) == {q for q in want(ROCK * 2) if q < 24}, (rows, r["grid"])
