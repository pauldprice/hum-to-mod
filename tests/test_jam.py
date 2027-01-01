"""Noodling over a section: what several rounds agree on, and how a part gets into the song without changing the rest."""
import os
import tempfile
from pathlib import Path

import numpy as np

from humtool import audio, jam, library, noodle, song
from tests.test_web import a_song, scratch

TUNE = [(0, 4, 60), (4, 2, 62), (6, 2, 64), (8, 8, 67), (16, 4, 65), (20, 4, 64), (24, 6, 62), (30, 2, 59), (32, 16, 60), (48, 4, 64), (52, 4, 67), (56, 8, 72)]


def sloppy(rng, late=0.4, slips=0.12):
    """One round as people play: late, loose, now and then a wrong note, one left out or one too many."""
    out = []
    for row, long, midi in TUNE:
        what = rng.random()
        if what < slips / 3:
            continue
        out.append({"on": row + late + rng.normal(0, 0.22), "off": row + late + long * 0.9, "midi": midi + int(rng.choice([-2, -1, 1, 2])) * (what < slips), "loud": 0.7})
        if rng.random() < slips / 3:
            out.append({"on": row + late + 1.1, "off": row + late + 1.4, "midi": midi + 1, "loud": 0.5})
    return sorted(out, key=lambda n: n["on"])


def test_rounds_outvote_slips():
    right = total = 0
    for seed in range(20):
        rng = np.random.default_rng(seed)
        tunes = jam.meant([sloppy(rng) for _ in range(6)], 64)
        assert tunes[0]["label"] == "All rounds together" and len(tunes) == 7 and tunes[1]["label"] == "Round 6", seed
        got = {(n["row"], n["midi"]) for n in noodle.notes_of(tunes[0])}
        right += len(got & {(r, p) for r, _, p in TUNE})
        total += max(len(got), len(TUNE))
    assert right / total > 0.97, right / total


def test_different_rounds_stay_apart():
    rng = np.random.default_rng(1)
    wild = [[{"on": r + 0.1, "off": r + 1.8, "midi": int(rng.integers(55, 80)), "loud": 0.7} for r in sorted(rng.choice(64, 12, replace=False))] for _ in range(4)]
    assert [t["label"] for t in jam.meant(wild, 64)] == ["Round 4", "Round 3", "Round 2", "Round 1"]
    one = jam.meant([sloppy(rng, slips=0)], 64)
    assert [t["label"] for t in one] == ["Round 1"] and [(n["row"], n["midi"]) for n in noodle.notes_of(one[0])] == [(r, p) for r, _, p in TUNE] and not any(s["unsure"] for s in one[0]["spots"])
    assert jam.meant([], 64) == jam.meant([[]], 64) == []


@scratch
def test_room_is_made_only_in_the_section(d):
    a_song(d)
    data = (d / "song.mod").read_bytes()
    rows = song.timeline(d / "song.mod")[0]
    places = [r[:3] for r in rows if r[0] == 1]
    again = bytearray(data)
    again[952 + 2] = again[952 + 1]  # the same pattern twice
    new, moved = jam.make_room(bytes(again), places, [3])
    (d / "new.mod").write_bytes(new)
    (d / "again.mod").write_bytes(again)
    a, b = song.timeline(d / "again.mod")[0], song.timeline(d / "new.mod")[0]
    assert [r[3] for r in a] == [r[3] for r in b] and song.triggers(d / "again.mod")["moods"] == song.triggers(d / "new.mod")["moods"]
    for p, q in zip(a, b):
        for v in range(1, 9):
            was, now = song.cell(bytes(again), p[1], v, p[2]), song.cell(new, q[1], v, q[2])
            assert now == was if p[0] != 1 or v != 3 and not jam.stays(song.cell(bytes(again), p[1], 3, p[2])) else v != 3 or not any(now), (p[:3], v)


@scratch
def test_a_part_becomes_the_song(d):
    before = os.environ.get("HUM_BEATS")
    os.environ["HUM_BEATS"] = str(d / "beats")
    try:
        a_song(d)
        folder = d / "takes" / "x-jam"
        folder.mkdir(parents=True)
        jam.prepare(folder, d / "song.mod", "Song", (1, 0), (2, 0), "Chorus", mute=[7, 8])
        b = jam.Jam(folder)
        assert b.length == 64 and abs(len(b.song) / audio.RATE - 64 * b.step) < 0.01 and len(b.lead) == round(16 * b.step * audio.RATE), (b.length, len(b.song))
        b.engine = type("Quiet", (), {"stop": lambda self: None})()
        b.all = [[{"on": r, "off": r + long, "midi": p, "loud": 0.8} for r, long, p in TUNE]] * 3
        b.tunes = [t | {"bpm": 100} for t in jam.meant(b.all, 64)]
        path, _ = b.into_song("robot", [7, 8])
        old, new = (d / "song.mod").read_bytes(), path.read_bytes()
        played, seconds = {}, song.timeline(path)
        for (pos, pattern, row, *_), (_, was, *_) in zip(seconds[0], song.timeline(d / "song.mod")[0]):
            for v in range(1, 9):
                note = song.period_name(song.cell(new, pattern, v, row))
                if v < 7 or pos != 1:
                    assert note == song.period_name(song.cell(old, was, v, row)), (pos, v, row)
                elif note != "...":
                    played[row] = note
        assert sorted(played) == [r for r, _, _ in TUNE] and Path(path).parent == d / "beats", played
    finally:
        os.environ.pop("HUM_BEATS") if before is None else os.environ.update(HUM_BEATS=before)


@scratch
def test_sections_have_names_of_their_own(d):
    a_song(d)
    e, path = library.get("test-song"), d / "song.mod"
    first = library.parts(e, path)
    assert first[0]["end"] >= 1
    assert first[0]["name"] == "Part 1" and first[0]["at"] == 0 and all(a["end"] == b["at"] for a, b in zip(first, first[1:])) and not first[0]["named"]
    library.save(library.set_parts(e, path, [[1, 0, "  The   Chorus "], [1, 32, ""]]))
    got = library.parts(library.get("test-song"), path)
    assert [(q["name"], q["position"], q["row"]) for q in got] == [("Start", 0, 0), ("The Chorus", 1, 0), ("Section", 1, 32)]
    try:
        library.set_parts(e, path, [[90, 0, "Nowhere"]])
        raise AssertionError
    except ValueError:
        pass
    assert "parts" not in library.set_parts(e, path, [])


@scratch
def test_a_copy_leaves_the_first_alone(d):
    a_song(d)
    e = library.get("test-song")
    library.save(library.set_parts(e, d / "song.mod", [[0, 0, "Intro"]]))
    before, e = (library.folder(e) / "info.json").read_bytes(), library.get("test-song")
    new = library.duplicate(e, d / "song.mod", "My copy")
    assert library.current(new) != d / "song.mod" and library.current(new).read_bytes() == (d / "song.mod").read_bytes()
    library.save(library.set_parts(new, library.current(new), [[1, 0, "Other"]]))
    assert (library.folder(e) / "info.json").read_bytes() == before and not new.get("projects") and new["stage"] == "in progress"
