"""The music library, in a folder of its own."""
import os
import tempfile
from pathlib import Path

from humtool import library as lib
from humtool import song
from tests.needs import needs

GROOVE = lib.HOME / "beats/groove-song-3.mod"


def fresh(test):
    def run():
        with tempfile.TemporaryDirectory() as d:
            os.environ["HUM_LIBRARY"] = d
            try:
                test(Path(d))
            finally:
                del os.environ["HUM_LIBRARY"]
    return run


@fresh
def test_a_song_knows_its_project_themes_and_voices(d):
    lib.add("project", "Test Game", type="game", wanted=["level 1", "ending"])
    hero = lib.add("theme", "Hero")
    lib.join(hero, "test game")
    lib.save(hero)
    lib.note(hero, "Always comes back when the lamp is lit", own=True)
    s = lib.add("song", "Docks")
    lib.join(s, "test-game", "level 1")
    lib.save(s)
    text = lib.show(lib.get("docks"))
    assert "level 1" in text and "lamp is lit" in text and f'", {lib.me()}' not in text
    game = lib.show(lib.get("test-game"))
    assert "Still needs a song: ending" in game and "level 1: Docks" in game
    assert "Docks" in (d / "INDEX.md").read_text()


@fresh
def test_search_reads_notes_and_filters(d):
    a = lib.add("idea", "Slow riff", type="riff", tags=["spooky"])
    lib.add("idea", "Fast beat", type="beat")
    lib.note(a, "Sounds like fog over the harbour")
    assert [e["name"] for e, _ in lib.find(["harbour"])] == ["slow-riff"]
    assert "fog" in lib.find(["harbour"])[0][1]
    assert [e["name"] for e, _ in lib.find([], tag="Spooky")] == ["slow-riff"]
    assert not lib.find(["harbour", "beat"])


@fresh
def test_versions_and_changed_files(d):
    needs("beats/groove-song-3.mod")
    copy = d / "x.mod"
    copy.write_bytes(GROOVE.read_bytes())
    s = lib.add("song", "Groove")
    lib.add_version(s, copy, "first")
    lib.save(s)
    assert s["bpm"] == 139 and s["seconds"] == 149 and s["tracks"] == 4 and not lib.check()
    copy.write_bytes(copy.read_bytes()[:-1] + b"\7")
    assert "was changed" in lib.check()[0]


@fresh
def test_a_clip_plays_alone_and_is_found_in_the_song(d):
    needs("beats/groove-song-3.mod")
    s = lib.add("song", "Groove")
    lib.add_version(s, GROOVE)
    lib.save(s)
    t = lib.add("theme", "Verse tune")
    lib.add_clip(t, GROOVE, [8, 9], [4])
    lib.save(t)
    rows, seconds = song.timeline(lib.current(t))
    assert len(rows) == 128 and rows[0][4:] == (6, 139) and list(lib.lines(lib.current(t))) == [4]
    assert lib.current(t).stat().st_size < 60000 and "D#3 09 C28" in (lib.folder(t) / "cells.txt").read_text()
    found, n = lib.where(t)
    assert [(v, r) for _, v, r, k in found if k == n] == [(4, 3 * 64), (4, 9 * 64)], found


@fresh
def test_names_stay_unique_and_mistakes_are_told(d):
    needs("beats/groove-song-3.mod")
    lib.add("idea", "Night drive")
    for wrong in (lambda: lib.add("song", "Night Drive"), lambda: lib.join(lib.get("night"), "night-drive"), lambda: lib.clip(GROOVE, [8], [7])):
        try:
            wrong()
        except ValueError:
            continue
        raise AssertionError("should have been refused")


@fresh
def test_triggers_are_read_and_reach_the_game(d):
    import json

    from humtool.tracker import Tracker

    t = Tracker()
    try:
        t("song_new", title="cues")
        t("pattern_write", pattern=0, first_voice=1, rows="00 | ... .. E81\n32 | ... .. E80")
        t("pattern_copy", **{"from": 0, "to": 1})
        t("pattern_write", pattern=0, first_voice=2, rows="63 | ... .. B00")
        t("pattern_write", pattern=1, first_voice=2, rows="15 | ... .. F00")
        t("sample_set", sample=31, name="@clear=1")
        t("order_set", orders=[0, 1])
        t("song_save", path=str(d / "cues.mod"))
    finally:
        t.close()
    found = song.triggers(d / "cues.mod")
    assert found["loops"] and found["loop_from"] == 0 and [(m["at"], m["mood"]) for m in found["moods"]] == [(0, "spooky"), (3.84, "normal")]
    assert found["sections"]["clear"] == {"position": 1, "seconds": 1.92, "ends": True, "moods": [{"at": 0, "mood": "spooky", "position": 1, "row": 0}], "hits": []}
    lib.add("project", "Game", wanted=["roof 1"])
    s = lib.add("song", "One")
    lib.join(s, "game", "roof 1")
    lib.add_version(s, d / "cues.mod", copy=True)
    lib.save(s)
    told = json.loads((d / "projects/game/soundtrack.json").read_text())
    assert len(told["songs"]) == 1 and told["songs"][0]["sections"]["clear"]["ends"] == "stop" and told["songs"][0]["moods"][0] == {"name": "spooky", "at": 0, "order": 0, "row": 0} and Path(told["songs"][0]["file"]).exists()
    (d / "cues.mod").write_bytes((d / "cues.mod").read_bytes() + b"x")
    assert "has changed since it was copied" in lib.check()[0]


@fresh
def test_sessions_can_write_at_the_same_time(d):
    import subprocess

    lib.add("project", "Shared")
    jobs = [subprocess.Popen([str(lib.HOME / "hum"), "lib", "note", "shared", f"remark {i}."], stdout=subprocess.DEVNULL) for i in range(6)]
    assert [j.wait() for j in jobs] == [0] * 6
    assert all(f"remark {i}." in lib.notes(lib.get("shared")) for i in range(6))
    jobs = [subprocess.Popen([str(lib.HOME / "hum"), "lib", "set", "shared", "--tags", f"t{i}"], stdout=subprocess.DEVNULL) for i in range(6)]
    assert [j.wait() for j in jobs] == [0] * 6 and len(lib.get("shared")["tags"]) == 6


def test_a_song_that_slows_down_is_played_whole():
    needs("beats/first-grid-rising.mod")
    from pathlib import Path
    from humtool import song

    path = Path(__file__).resolve().parent.parent / "beats" / "first-grid-rising.mod"
    if path.exists():
        assert abs(len(song.whole(path, 48000)) / 48000 - song.timeline(path)[1]) < 1


def test_hits_are_read_and_a_bar_length_is_no_section():
    import tempfile
    from pathlib import Path
    from humtool import song

    data = bytearray(1084 + 1024)
    data[950], data[1080:1084] = 1, b"M.K."
    data[20:27] = b"@bar=12"
    for row, value in ((4, 0x28), (8, 0), (12, 0xFF)):
        data[1084 + 16 * row + 2:1084 + 16 * row + 4] = bytes([8, value])
    with tempfile.TemporaryDirectory() as d:
        (Path(d) / "hits.mod").write_bytes(data)
        t = song.triggers(Path(d) / "hits.mod")
    assert [(h["at"], h["hit"], h["row"]) for h in t["hits"]] == [(0.48, 40, 4), (1.44, 255, 12)] and t["bar"] == 12 and t["sections"] == {}
