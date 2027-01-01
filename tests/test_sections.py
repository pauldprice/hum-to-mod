"""Sections: takes of parts of a song become one melody."""
import json
import tempfile
from pathlib import Path

import numpy as np

from humtool import audio
from humtool.sections import bar_of, pieces, reread, together, understand, window
from tests.test_listen import hum
from tests.needs import needs

ASK = {"bpm": 125, "speed": 6, "beat": 4, "key": "C", "to_key": None, "fix": 10, "part": "melody", "octave": 0, "step": None, "slides": "snap",
       "places": [[r // 64, r // 64, r % 64] for r in range(256)], "chords": []}
A = [(0, 4, 60), (4, 4, 64), (8, 8, 67), (16, 4, 65), (20, 4, 64), (24, 8, 60)]


def note(row, end, midi=60):
    return {"row": row, "end_row": end, "midi": midi}


def fake(sections):
    """Sections with one chosen take each: (start, end, notes)."""
    out = [{"name": "s", "start": a, "end": b, "takes": [{"attempt": i, "fix": 10}], "pick": 0} for i, (a, b, _) in enumerate(sections)]
    return out, {i: {"notes": n, "warnings": [], "tuning_cents": 0, "lag_ms": 0} for i, (_, _, n) in enumerate(sections)}


def rows(whole):
    return [(n["row"], n["end_row"]) for n in whole["notes"]]


def test_pieces():
    assert [(s["start"], s["end"]) for s in pieces(ASK)] == [(0, 64), (64, 128), (128, 192), (192, 256), (0, 256)]
    assert [s["name"] for s in pieces(ASK | {"sections": [[64, 128, "Chorus"]]})] == ["Chorus", "Whole song"]


def test_short_section_replaces_part_of_a_long_one():
    for order in (1, -1):
        s, r = fake([(0, 128, [note(0, 20), note(30, 40), note(50, 100), note(110, 120)]), (32, 64, [note(32, 60, 72)])][::order])
        assert rows(together(ASK, s, r)) == [(0, 20), (30, 32), (32, 60), (110, 120)]


def test_pickup_survives_and_trims_the_section_before():
    for order in (1, -1):
        s, r = fake([(0, 64, [note(0, 16), note(56, 64)]), (64, 192, [note(60, 64, 72), note(64, 80, 74)])][::order])
        assert rows(together(ASK, s, r)) == [(0, 16), (56, 60), (60, 64), (64, 80)]


def test_nothing_chosen():
    s, r = fake([(0, 64, [note(0, 4)])])
    s[0]["pick"] = None
    assert together(ASK, s, r) is None


def test_take_lands_on_the_songs_rows():
    """Practice in the lead-in is ignored, a pickup is kept, and later takes follow the first one's octave."""
    row = 0.12
    with tempfile.TemporaryDirectory() as d:
        folder, sections = Path(d), pieces(ASK)[1:3]
        for i, (s, up) in enumerate(zip(sections, (0, 7)), 1):
            tune = [(0, 4, 72), (12, 4, 67)] + [(r + 16, n, m) for r, n, m in A] + [(48 + 16 + 16, 8, 72)]  # practice, pickup, tune, after the end
            x, first = hum([(r, n, m - 12 + up) for r, n, m in tune], bpm=125, count_in=0)
            audio.save(folder / f"raw{i}.wav", x)
            (folder / f"raw{i}.json").write_text(json.dumps({"zero": first + 16 * row}))
            s["takes"], s["pick"], s["end"] = [{"attempt": i, "fix": 10}], 0, s["start"] + 64
        one = understand(folder, ASK, sections[0], sections[0]["takes"][0])
        assert [n["row"] for n in one["notes"]] == [60, 64, 68, 72, 80, 84, 88], [n["row"] for n in one["notes"]]
        two = understand(folder, ASK | {"key": "G"}, sections[1], sections[1]["takes"][0], one["moved_semitones"])
        assert two["moved_semitones"] == one["moved_semitones"]
        assert two["notes"][1]["midi"] - one["notes"][1]["midi"] == 7
        whole = reread(folder, ASK | {"key": None}, sections, {"fix": 8})
        assert whole["sections"][0]["fix"] == 8 and whole["rows"] == 256
        cut = window(whole, 60, 128)
        assert cut["notes"][0]["row"] == 0 and cut["rows"] == 68


def test_two_octave_slips_are_undone():
    from humtool.listen import same_octave

    pitch, conf = np.array([59.0] * 30 + [61.0] * 3 + [84.8] * 20 + [59.0] * 30), np.full(83, 0.8)
    fixed = same_octave(pitch, conf)
    assert abs(fixed[40] - 60.8) < 0.01 and fixed[0] == 59 and fixed[-1] == 59


def test_more_voices_keep_the_song():
    needs("songs/happy-birthday.mod")
    from humtool.song import cell, timeline, voices, widen

    path = Path(__file__).parent.parent / "songs/happy-birthday.mod"
    data = path.read_bytes()
    wide = widen(data, 8)
    assert voices(wide) == 8 and widen(data, 4)[1084:] == data[1084:]
    assert all(cell(wide, 0, v, r) == (cell(data, 0, v, r) if v < 5 else bytes(4)) for v in range(1, 9) for r in range(64))
    with tempfile.TemporaryDirectory() as d:
        (Path(d) / "w.mod").write_bytes(wide)
        assert timeline(Path(d) / "w.mod") == timeline(path)
