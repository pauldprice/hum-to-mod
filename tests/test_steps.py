"""The drum grid and the two mouth sounds."""
import tempfile
from pathlib import Path

import numpy as np

from humtool import kit, song, steps
from humtool.sequencer import Grid

ROW = 15 / 110


def mouth(pattern, rounds, rows, late=0.05, seed=1):
    """B: low, T: high, as clean mouth-like sounds, a little early and late."""
    rng, rate = np.random.default_rng(seed), 48000
    zero, x = 1.0, rng.normal(0, 0.001, int((1.5 + rounds * rows * ROW) * 48000))
    t = np.arange(int(0.1 * rate)) / rate
    low = np.sin(2 * np.pi * 110 * t) * np.exp(-t * 30) * 0.5
    for n in range(rounds):
        for r, c in enumerate(pattern):
            if c != ".":
                y = low if c == "B" else np.diff(rng.normal(0, 0.15, len(t) + 1)) * np.exp(-t * 40)
                a = int((zero + (n * rows + r) * ROW + late + rng.uniform(-0.02, 0.02)) * rate)
                x[a:a + len(y)] += y[: len(x) - a]
    return x.astype(np.float32), zero


def test_two_mouth_sounds_land_on_their_rows():
    text = "B..T..B.T..BT..."
    x, zero = mouth(text, 4, 16)
    low, high, facts = steps.beatboxed(x, 48000, zero, 16, ROW)
    assert sorted(low) == [r for r, c in enumerate(text) if c == "B"], low
    assert sorted(high) == [r for r, c in enumerate(text) if c == "T"], high
    assert facts["rounds"] == 4 and facts["two"]


def test_one_sound_stays_one():
    x, zero = mouth("T...T.T.T...T...", 2, 16)
    low, high, facts = steps.beatboxed(x, 48000, zero, 16, ROW)
    assert sorted(low) == [0, 4, 6, 8, 12] and not high and not facts["two"]


def test_a_take_can_change_instruments():
    g = Grid(110, 16)
    g.put_take({0: 0.8}, {4: 0.7, 8: 0.9}, "conga", 0)
    assert [(q["kind"], q["up"]) for q in g.lines] == [("conga", -5), ("conga", 5)]
    g.change(1)
    assert len({q["kind"] for q in g.lines}) == 1 and g.lines[0]["kind"] != "conga"
    g.put_take({0: 0.8}, {4: 0.7}, "tambourine", 0)
    assert len(g.lines) == 1 and g.lines[0]["hits"] == {0: steps.SOFT, 4: steps.LOUD}


def test_keys_edit_and_undo():
    g = Grid(110, 16)
    g.add("kick", 0)
    g.hit()
    g.accent()
    assert g.here["hits"] == {0: steps.LOUD}
    g.bars()
    assert g.rows == 32 and sorted(g.here["hits"]) == [0, 16]
    g.back()
    assert g.rows == 16 and sorted(g.here["hits"]) == [0]
    g.next_starter()
    g.back()
    assert len(g.lines) == 1
    assert Grid.load(g.state()).lines == g.lines


def test_a_grid_becomes_a_song():
    for rows in (16, 128):
        lines = steps.starter("Latin", rows)
        with tempfile.TemporaryDirectory() as d:
            out = Path(d) / "x.mod"
            steps.write_mod(out, "x", lines, rows, 110)
            data, (played, _) = out.read_bytes(), song.timeline(out)
            assert song.voices(data) == 8 and played[0][4:] == (6, 110)
            where = steps.voices_for(lines)
            for line, v in zip(lines, where):
                want = {start + r for start in range(0, 128, rows) for r in line["hits"]}
                up = line["up"]
                got = {i for i, (_, p, r, *_) in enumerate(played[:128]) if (c := song.cell(data, p, v, r))[2] >> 4 and c[2] & 15 == 12
                       and song.period_name(c) == steps.cells(line, 1)[min(line["hits"])][:3]}
                assert want <= got, (line["kind"], up, sorted(want - got))


def test_every_choice_has_a_name_and_a_sound():
    names = [steps.label({"kind": k, "up": u}) for k, u in steps.choices()]
    assert len(set(names)) == len(names) >= 30 and all(k in kit.PLACE or steps.level(k) for k, _ in steps.choices())


def test_the_first_click_is_not_mistaken_for_a_louder_drum():
    from humtool import audio

    beat, first = 60 / 110, 0.5
    clicks = audio.click_track(first + 12 * beat, beat, first)
    clicks[int((first + 3.9 * beat) * audio.RATE):] = 0
    for i in range(8):
        audio.add(clicks, first + (4 + i) * beat, kit.make("kick") * (0.9 if i % 4 == 2 else 0.3))
    heard = np.concatenate([np.zeros(int(0.7 * audio.RATE)), clicks * 0.8]).astype(np.float32)
    assert abs(audio.first_click(heard, clicks, first) - 0.7) < 0.001
