"""Triggers for a game: marks go only where nothing is, and come out again without a trace."""
import json
import os
import tempfile
from pathlib import Path

from humtool import marker, song

BEATS = Path(__file__).resolve().parent.parent / "beats"


def rows_of(data):
    return [(0, 0, r, r * 0.12, 6, 125) for r in range(64)]


def blank():
    data = bytearray(1084 + 1024)
    data[950], data[1080:1084] = 1, b"M.K."
    return data


def test_marks_go_only_into_cells_without_an_effect():
    data = blank()
    at = lambda r, v: 1084 + 16 * r + 4 * (v - 1)
    data[at(4, 1):at(4, 1) + 4] = bytes([0x01, 0xAC, 0x1C, 0x20])  # a note with a volume
    data[at(4, 2):at(4, 2) + 4] = bytes([0x01, 0xAC, 0x10, 0x00])  # a note without
    for v in range(1, 5):
        data[at(8, v) + 2], data[at(8, v) + 3] = 0x0C, 0x20  # a full row
    data = bytes(data)
    marks = {(0, 4, "hit", 1), (0, 8, "hit", 3), (0, 0, "mood", 4)}
    out, said = marker.put(data, rows_of(data), marks)
    assert out[at(4, 1):at(4, 3)] == data[at(4, 1):at(4, 3)] and out[at(4, 3):at(4, 3) + 4] == bytes([0, 0, 8, 1])  # the empty cell, not the note's
    assert out[at(8, 1):at(8, 4) + 4] == data[at(8, 1):at(8, 4) + 4] and out[at(9, 1):at(9, 1) + 4] == bytes([0, 0, 8, 3]) and len(said) == 1
    assert marker.found(out, rows_of(data)) == {(0, 4, "hit", 1), (0, 9, "hit", 3), (0, 0, "mood", 4)}
    assert marker.put(out, rows_of(data), set())[0] == data  # and out again


def test_a_mark_on_a_note_leaves_the_note():
    data = blank()
    for v in range(4):
        data[1084 + 4 * v:1088 + 4 * v] = bytes([0x01, 0xAC, 0x10, 0x00])
    out, said = marker.put(bytes(data), rows_of(data), {(0, 0, "mood", 5)})
    assert out[1084:1088] == bytes([0x01, 0xAC, 0x1E, 0x85]) and not said


def board(folder, path):
    from humtool import audio
    import numpy as np

    audio.save(folder / "song.wav", np.zeros(48000))
    (folder / "request.json").write_text(json.dumps({"kind": "triggers", "name": "x", "title": "X", "song": str(path)}))
    return marker.Marker(folder)


def test_marks_snap_move_and_protect():
    with tempfile.TemporaryDirectory() as d:
        data = blank()
        data[1084 + 16 * 32 + 2:1084 + 16 * 32 + 4] = bytes([8, 17])  # an attack
        (Path(d) / "x.mod").write_bytes(data)
        b = board(Path(d), Path(d) / "x.mod")
        assert [b.nearest(s, 1) for s in (0.05, 0.07, 1.25)] == [0, 1, 10] and b.nearest(1.25, 4) == 12
        b.at = 10
        b.mark("hit", 3)
        b.move(1)
        assert (0, 11, "hit", 3) in b.marks and len(b.marks) == 2
        b.mark("mood", 1)
        b.mark("mood", 2)  # instead of the first
        assert [m for m in b.marks if m[2] == "mood"] == [(0, 11, "mood", 2)] and b.mood(10) == 0 and b.mood(40) == 2
        b.chosen = (0, 32, "hit", 17)
        b.move(1)
        b.delete()
        b.delete()
        assert (0, 32, "hit", 17) in b.marks
        assert marker.Marker(Path(d)).marks == b.marks  # opened again


def test_a_real_song_with_marks_sounds_the_same():
    path = BEATS / "first-grid-rising.mod"
    if not path.exists():
        return
    rows = song.timeline(path)[0]
    with tempfile.TemporaryDirectory() as d:
        before, os.environ["HUM_BEATS"] = os.environ.get("HUM_BEATS"), d
        try:
            marks = {(p, r, "hit", 1 + r % 4) for p in range(7) for r in range(0, 64, 3)} | {(p, 0, "mood", p) for p in range(1, 7)}
            out, said = marker.save_copy(path, rows, marks, "x")
            t = song.triggers(out)
            assert len(t["hits"]) + len([s for s in said if "left out" in s]) == 7 * 22 and [m["mood"] for m in t["moods"]] == song.MOODS[1:7]
        finally:
            os.environ.pop("HUM_BEATS") if before is None else os.environ.update(HUM_BEATS=before)
