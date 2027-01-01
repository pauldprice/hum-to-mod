"""Finding the tune in messy playing."""
import tempfile

import numpy as np

from humtool import noodle, song
from tests.messy import TUNES, played


def spots(notes, **kw):
    return noodle.understand(notes, workers=1, **kw)


def highest(tune):
    return [max(s["pitches"]) for s in tune["spots"]]


def dragging(always):
    """Ode to Joy six times, the end slower: every time, or once by accident."""
    rng, out, now = np.random.default_rng(5), [], 0
    for k in range(6):
        for i, (p, long) in enumerate(TUNES["ode"]):
            w = long * 0.15 * np.exp(rng.normal(0, 0.04)) * (1 + 0.13 * max(0, i - 10) if always or k == 2 else 1)
            out.append({"on": now, "off": now + w * 0.9, "midi": p, "loud": 0.7, "sure": 1.0})
            now += w
    return out


def test_one_tune_among_slips_and_fresh_starts():
    tune = spots(played(np.random.default_rng(2), TUNES["twinkle"], 8, 1.0))[0]
    assert highest(tune) == [p for p, _ in TUNES["twinkle"]]
    assert [s["wait"] for s in tune["spots"]][:-1] == [n for _, n in TUNES["twinkle"]][:-1]
    assert abs(tune["bpm"] - 100) < 8


def test_two_tunes_are_kept_apart():
    rng = np.random.default_rng(5)
    a, b = played(rng, TUNES["ode"], 6, 0.5), played(rng, TUNES["twinkle"], 6, 0.5)
    later = a[-1]["off"] + 3
    got = spots(a + [n | {"on": n["on"] + later, "off": n["off"] + later} for n in b])
    assert len(got) == 2 and {highest(t)[0] for t in got} == {60, 64}


def test_slowing_down_is_kept_only_when_it_is_a_habit():
    assert noodle.slowings(spots(dragging(True))[0])
    assert not noodle.slowings(spots(dragging(False))[0])


def test_chords():
    rng, out, now = np.random.default_rng(3), [], 0
    want = [[48, 60, 64], [53, 60, 65], [55, 59, 62], [48, 60, 64]]
    for _ in range(6):
        for c in want:
            out += [{"on": now + rng.uniform(0, 0.03), "off": now + 1.1, "midi": p, "loud": 0.7, "sure": 1.0} for p in c if rng.random() > 0.06]
            now += 1.2 * np.exp(rng.normal(0, 0.05))
    assert [s["pitches"] for s in spots(out)[0]["spots"]] == want


def test_a_singer_who_starts_again_on_another_note():
    notes, now = [], 0
    for by in (0, 0, 2, 0, -1):
        for p, long in TUNES["ode"]:
            notes.append({"on": now, "off": now + long * 0.14, "midi": p + by, "loud": 0.7, "sure": 0.9})
            now += long * 0.15
        now += 2.5
    assert highest(spots(notes, single=True, sings=True)[0]) == [p for p, _ in TUNES["ode"]]


def test_almost_nothing_is_no_tune():
    assert spots([]) == [] and spots([{"on": 0, "off": 1, "midi": 60, "loud": 0.7, "sure": 1.0}]) == []


def test_a_loop_of_any_length_and_tempo_reaches_the_song():
    import os

    from humtool import instruments
    from humtool.keyboard import write_song

    piano = next(s for s in instruments.choices(None) if s.name == "piano")
    before = os.environ.get("HUM_BEATS")
    with tempfile.TemporaryDirectory() as d:
        os.environ["HUM_BEATS"] = d
        try:
            for rows, tempo in ((48, []), (96, [(80, 90)]), (32, [(24, 80)]), (64, [])):
                notes = [{"row": r, "end_row": r + 4, "midi": 60, "loud": 0.7, "sound": 0, "note": "C-2"} for r in range(0, rows, 8)]
                part = {"start": 0, "end": rows, "layers": [{"name": "piano", "notes": notes, "timing": "by itself"}]}
                path, lost = write_song(f"loop{rows}", {"keys": [part], "sounds": [{"volume": 50}], "bpm": 120, "speed": 6}, [piano], tempo=tempo)
                lines, seconds = song.timeline(path)
                slow = sum(15 / b - 15 / 120 for a, b in tempo for _ in range(a, rows))
                rounds = seconds / (rows * 15 / 120 + slow)
                assert lost == 0 and abs(rounds - round(rounds)) < 0.02 and 45 < seconds < 90, (rows, seconds, rounds)
        finally:
            os.environ.pop("HUM_BEATS") if before is None else os.environ.update(HUM_BEATS=before)


def test_two_hands_with_a_left_hand_that_wanders():
    """Eight steady bars three times, other bass notes and fills each time, and a bar fumbled and played again."""
    rng, out, now = np.random.default_rng(7), [], 0.0
    bars = [(40, (64, 67, 71)), (36, (64, 67, 72)), (38, (62, 66, 69)), (40, (64, 67, 71)), (33, (57, 60, 64)), (35, (63, 66, 71)), (40, (64, 67, 71)), (52, (76, 79, 83))]
    order = [*range(8), *range(8), *range(8)]
    order.insert(5, 4)
    for root, chord in (bars[b] for b in order):
        for beat in range(4):
            notes = chord if beat == 2 else (root + int(rng.choice([0, 7, 12])) if beat else root,)
            for p in notes:
                out.append({"on": now + rng.normal(0, 0.012), "off": now + 0.5, "midi": p, "loud": 0.7, "sure": 1.0})
            if rng.random() < 0.3:
                out.append({"on": now + 0.28, "off": now + 0.5, "midi": root + int(rng.choice([2, 5, 7])), "loud": 0.6, "sure": 1.0})
            now += 0.555 * np.exp(rng.normal(0, 0.03))
    tune = spots(sorted(out, key=lambda n: n["on"]))[0]
    assert tune["rows"] == 128 and tune["times"] == 3 and abs(tune["bpm"] - 108) < 3, (tune["rows"], tune["times"], tune["bpm"])
    at = {s["row"]: s["pitches"] for s in tune["spots"]}
    assert [at[16 * b + 8] for b in range(8)] == [sorted(c) for _, c in bars] and [at[16 * b][0] for b in range(8)] == [r for r, _ in bars], sorted(at.items())
