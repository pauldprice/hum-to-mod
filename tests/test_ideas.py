import os
import tempfile
from pathlib import Path

import numpy as np

from humtool import band, feels, hits, idea_screen, ideas, riffs, song


def test_words_steer_the_music():
    sad, _ = ideas.wishes("sad and lonely rain")
    glad, odd = ideas.wishes("happy sunny dance zebra")
    assert sad["mode"] < -1 and sad["fast"] < -0.5 and glad["mode"] > 1 and glad["fast"] > 0.5 and "dance" in glad["grooves"] and odd == ["zebra"], (sad, glad, odd)
    slow, fast = ideas.compose("sad lonely slow", 4, 1, tries=12)[0], ideas.compose("happy fast sunny", 4, 1, tries=12)[0]
    assert np.mean([q["bpm"] for q in slow]) + 20 < np.mean([q["bpm"] for q in fast])
    assert sum(q["mode"] == "minor" for q in slow) >= 3 and sum(q["mode"] == "major" for q in fast) >= 3


def test_many_quick_words_do_not_pile_up():
    wish, odd = ideas.wishes("sneaky mischievous furnace carts")
    assert not odd and wish["mode"] < 0
    one, many = ideas.wishes("playful")[0]["fast"], ideas.wishes("playful bouncy swirling")[0]["fast"]
    assert one <= many < one * 1.6


def test_two_takes_in_the_same_second():
    from humtool.cli import claim
    with tempfile.TemporaryDirectory() as d:
        made = [claim(Path(d) / "20261227-161635-ideas") for _ in range(3)]
        assert [m.name for m in made] == ["20261227-161635-ideas", "20261227-161635-2-ideas", "20261227-161635-3-ideas"] and all(m.is_dir() for m in made)


def test_a_style_by_name_is_mostly_that_style():
    for words, g in (("dance club", "dance"), ("hip-hop", "hip-hop"), ("rock", "rock")):
        assert sum(q["groove"] == g for seed in range(3) for q in ideas.compose(words, 4, seed, tries=5)[0]) >= 8, words


def test_the_ideas_differ_and_can_be_sung():
    out, _ = ideas.compose("night", 4, 5, tries=12)
    assert len({str(q["loops"]["chorus"]) for q in out}) == 4 and len({q["mode"] for q in out}) == 2
    for q in out:
        notes = [q["tonic"] + p for k in ("verse", "chorus") for bar in q[k] for *_, p in bar]
        assert 57 <= min(notes) and max(notes) <= 83, (min(notes), max(notes))
        assert np.mean([p for b in q["chorus"] for *_, p in b]) > np.mean([p for b in q["verse"] for *_, p in b]) - 0.5


def test_the_same_seed_gives_the_same_ideas():
    assert ideas.compose("rain", 2, 7, tries=8) == ideas.compose("rain", 2, 7, tries=8)


def test_a_copied_run_of_notes_is_thrown_away():
    wish, loop = ideas.wishes("")[0], [(0, "maj"), (7, "maj"), (9, "min"), (5, "maj")]
    bars = ideas.tune(np.random.default_rng(1), "major", loop, "chorus", ideas.Tables(wish), 5)
    known = ideas.model()["known"]
    try:
        ideas.model()["known"] = set()
        assert ideas.score(bars, "major", loop, "chorus", wish) is not None
        up = [[(s, long, p + 5) for s, long, p in bar] for bar in bars]  # a copy in another key is still a copy
        ideas.model()["known"] = hits.grams(up[2:6])
        assert ideas.score(bars, "major", loop, "chorus", wish) is None
    finally:
        ideas.model()["known"] = known


def test_mixing_takes_chords_from_one_and_melody_from_the_other():
    (a, b), _ = ideas.compose("night", 2, 5, tries=8)
    assert a["mode"] != b["mode"]
    m = ideas.mix(a, b)
    assert m["loops"] == a["loops"] and m["bpm"] == a["bpm"] and all({n[0] for n in q} <= {n[0] for n in w} for q, w in zip(m["chorus"], b["chorus"])) and sum(map(len, m["chorus"])) > 0.7 * sum(map(len, b["chorus"]))
    inside = hits.MAJOR if a["mode"] == "major" else hits.MINOR
    assert np.mean([p % 12 in inside for q in m["chorus"] for *_, p in q]) > 0.85


def test_without_words_a_repeated_note_is_held():
    bars = [[(0, 2, 5), (2, 2, 5), (4, 2, 5), (6, 2, 7), (10, 2, 7), (14, 2, 7)], [(0, 4, 4), (8, 4, 2)]]
    assert ideas.flow(bars) == [[(0, 6, 5), (6, 4, 7), (10, 6, 7)], [(0, 4, 4), (8, 4, 2)]], ideas.flow(bars)
    for q in ideas.compose("rainy pop", 4, 3, tries=12)[0]:
        for k in ("verse", "chorus"):
            assert ideas.banging(q[k], q["bpm"])[0] == 0 and sum(map(len, q[k])) >= 12


def test_chords_are_spelled_like_the_key():
    a = {"tonic": 69, "mode": "major", "loops": {"verse": [[0, "maj"], [4, "min"], [9, "min"], [5, "maj"]]}}
    assert ideas.changes(a, "verse") == "A C#m F#m D" and ideas.names(a | {"tonic": 72, "mode": "minor"}) == "C minor"
    assert ideas.changes(a | {"tonic": 70}, "verse") == "Bb Dm Gm Eb"


def test_close_notes_are_sung_on_one_breath():
    voice = {0: ("lead", 72, 1), 2: ("lead", 74, 1), 4: ("lead", 76, 1), 6: ("lead", 69, 1), 8: ("effect", "A04", 0), 10: ("lead", 71, 1)}
    ideas.slurred(voice, 120)
    assert [voice[r][0] for r in (0, 2, 4, 6, 10)] == ["lead", "slur", "lead", "lead", "lead"], voice


def test_a_sung_part_comes_to_rest():
    loop = [(0, "maj"), (7, "maj"), (9, "min"), (5, "maj")]
    bars = [[(0, 4, 4), (4, 4, 2)]] * 7 + [[(0, 4, 5), (4, 2, 4), (14, 1, 12)]]
    end = ideas.landed(bars, loop)[-1][-1]
    assert end[1] >= 4 and abs(end[2] - 5) <= 4 and end[2] % 12 in (5, 9, 0), end
    for q in ideas.compose("country horses", 3, 2, style="hit")[0]:
        for k in ("verse", "chorus"):
            row = [n for bar in q[k] for n in bar]
            assert row[-1][1] >= 4 and abs(row[-1][2] - row[-2][2]) <= 4, (k, row[-2:])
    assert ideas.rough([[(0, 8, 0)]] * 4, loop[:1] * 4, "country") == 0 < ideas.rough([[(0, 8, 1)]] * 4, loop[:1] * 4, "country")


def test_sour_jumps_and_clipped_phrases_are_marked_down():
    loop = [(0, "min")] * 4
    good = [[(0, 4, 0), (4, 4, 3), (8, 4, 7)]] * 4
    assert ideas.rough(good, loop, "pop") < ideas.rough([[(0, 4, 0), (4, 4, 3), (8, 4, 9), (12, 4, 7)]] * 4, loop, "pop") - 5
    assert ideas.rough(good, loop, "pop") < ideas.rough([[(0, 4, 0), (4, 6, 3), (10, 2, 7)]] * 4, loop, "pop")


def test_a_backing_has_no_tune():
    got = ideas.compose("moonlit theatre", 4, 1, backing=True)[0]
    assert len({q["tonic"] for q in got}) > 1 and ideas.compose("happy", 1, 1, backing="F#m")[0][0]["tonic"] % 12 == 6
    for q in got:
        sheet, _ = ideas.score_sheet(q)
        assert not sheet[7] and sheet[3] and sheet[4] and q["loops"]["verse"] != q["loops"]["chorus"]
        assert "no tune yet" in ideas.text(q, 1)
    with tempfile.TemporaryDirectory() as d:
        folder = Path(d)
        (folder / "request.json").write_text('{"words": "moonlit theatre", "made": {"backing": true, "style": "level"}}')
        idea_screen.fresh(folder, 2, 1)
        assert (folder / "2.mod").exists() and "no tune yet" in idea_screen.listing(folder)


def test_a_whole_song_for_a_game():
    from humtool import full

    for words, given in (("melancholy island", {"style": "level", "groove": "island", "mode": "minor"}), ("happy", {"style": "level", "groove": "waltz", "mode": "major"})):
        q = ideas.compose(words, 1, 3, **given)[0][0]
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "song.mod"
            got, t = full.build(q, p, "test"), song.triggers(p)
            four = 4 * feels.bar_rows(q["groove"]) * feels.speed(q["groove"]) * 2.5 / q["bpm"]
            assert abs(t["seconds"] - 12 * four) < 0.1 and abs(t["loop_from"] - four) < 0.1, t
            assert {k: v["ends"] for k, v in t["sections"].items()} == {"final": False, "clear": True, "death": True}, t["sections"]
            assert [t["sections"][k]["moods"][0]["mood"] for k in ("final", "clear", "death")] == ["tense", "triumph", "spooky"] and len(t["moods"]) >= 5
            assert got["loop"] not in [tuple(map(tuple, x)) for x in q["loops"].values()], "the second theme needs chords of its own"


def test_harmony_is_the_exception():
    many = [ideas.compose("night", 4, seed, tries=3)[0] for seed in range(8)]
    assert all(sum(q["voices"] == "duet" for q in four) <= 1 for four in many) and sum(q["voices"] == "solo" for four in many for q in four) >= 10
    for how, bars in (("solo", 0), ("doubled", 8), ("duet", 4)):
        sheet, _ = ideas.score_sheet(ideas.compose("night", 1, 2, tries=6, voices=how)[0][0])
        sung = {r // 16 for r, c in sheet[8].items() if c[0] == "lead"}
        assert all(b >= 16 - bars for b in sung) and (len(sung) > bars / 2 or not bars), (how, sung)


def test_every_beat_has_whole_bars_and_known_sounds():
    from humtool import perc
    for name, g in feels.GROOVES.items():
        rows = feels.bar_rows(name)
        for part in ("verse", "chorus"):
            assert all(len(q) == rows for q in g[part]), name
        assert all(c in feels.STRUM or c in ("arp", "oompah") for c in g["chords"]) and all(b in feels.LOW or b in ("kick", "riff") for b in g["bass"]), name
        assert all(r < rows for b in g["bass"] if b in feels.LOW for r, _ in feels.LOW[b]) and all(r < rows for c in g["chords"] if c in feels.STRUM for r in feels.STRUM[c]), name
        assert all(q in band.LEADS for q in g.get("leads", [])) and all(k in perc.SOUNDS for k in g.get("kit", {}).values())
        assert "extra" not in g or g["extra"][0] in perc.SOUNDS and all(len(q) == rows for q in g["extra"][1:]), name
    for text in feels.RHYTHMS.items():
        assert all(len(q) == (12 if text[0] in ("waltz", "jig") else 16) for q in text[1].split("|")), text
    for _, m in ideas.MEANING:
        assert all(g in feels.GROOVES for g in m.get("grooves", [])) and all(q in feels.SCALES for q in m.get("scales", [])) and all(q in band.LEADS for q in m.get("leads", []))


def test_words_find_the_music_of_a_place():
    for words, grooves in (("samba", {"samba"}), ("african", {"afrobeat", "highlife"}), ("caribbean", {"soca", "reggae"}), ("country", {"country", "hoedown", "country waltz"}), ("pumpkins hayrides horses crows", {"country", "hoedown", "country waltz"}), ("pirate", {"jig"}), ("sneaky", {"sneaky"}), ("tango", {"tango"}), ("clockwork ticking precise", {"tango", "waltz", "swing"})):
        for style in ("hit", "level"):
            out = [q for seed in range(3) for q in ideas.compose(words, 4, seed, tries=3, style=style)[0]]
            assert sum(q["groove"] in grooves for q in out) >= 8, (words, style, [q["groove"] for q in out])


def test_a_scale_is_heard():
    for scale in feels.SCALES:
        for style in ("hit", "level"):
            q = ideas.compose("night", 1, 4, tries=8, scale=scale, style=style)[0][0]
            allowed = set(feels.SCALES[scale][1]) | {t for k in ("verse", "chorus") for c in q["loops"][k] for t in hits.tones(tuple(c))}
            assert np.mean([p % 12 in allowed for k in ("verse", "chorus") for b in q[k] for *_, p in b]) > 0.97, (scale, style)


def test_riffs_come_as_many_and_differ():
    for part in ("hook", "bass"):
        got, _ = ideas.compose_riffs("sneaky", 20, 1, part)
        assert len(got["riffs"]) == 20 and len({str(q) for q in got["riffs"]}) == 20
        text = ideas.cells(got)
        assert text.count("# riff") == 20 and all(0 <= int(row[:2]) < 32 for row in text.splitlines() if row[:1].isdigit())


def test_riffs_repeat_with_a_surprise_and_stay_in_range():
    got = ideas.compose_riffs("clockwork ticking gears precise playful dizzy", 20, 1)[0]
    alike = [len({(s, p) for s, _, p in a} & {(s, p) for s, _, p in b}) / max(len(a), len(b)) for a, b in got["riffs"]]
    assert np.mean(alike) > 0.55 and all(a != b for a, b in got["riffs"]), alike
    with tempfile.TemporaryDirectory() as d:
        for low in (0, -30, 30):  # a tune beyond the tracker's three octaves is brought back, glides too
            ideas.save(got, *ideas.riff_sheet(got | {"tonic": got["tonic"] + low, "lead": "flute"}), Path(d) / "r.mod", "riffs")


def test_bars_of_twelve_rows_keep_time():
    from humtool import library
    q = ideas.compose("waltz", 1, 2, tries=6, groove="waltz", style="level")[0][0]
    with tempfile.TemporaryDirectory() as d:
        path = ideas.write(q, Path(d) / "a.mod", "waltz")
        assert song.triggers(path)["bar"] == 12 and abs(song.timeline(path)[1] - 18 * 3 * 60 / q["bpm"]) < 0.3
        made, _ = library.clip(path, [0, 1, 2, 3], list(range(1, 9)))
        assert song.voices(made) == 8


def test_the_file_plays_what_was_written():
    idea = ideas.compose("rock", 1, 2, tries=8)[0][0]
    with tempfile.TemporaryDirectory() as d:
        path = ideas.write(idea, Path(d) / "a.mod", "test")
        data = path.read_bytes()
        assert song.voices(data) == 8
        for i, bar in enumerate(idea["chorus"]):
            for s, long, p in bar:
                row = 128 + i * 16 + s
                from humtool.tracker import name
                assert song.period_name(song.cell(data, row // 64, 7, row % 64)) == name(idea["tonic"] + p)
        rows, seconds = song.timeline(path)
        assert abs(seconds - (256 + 32) * 15 / idea["bpm"]) < 0.5 and rows[0][5] == idea["bpm"], (seconds, rows[0])


def test_keeping_liking_and_mixing_in_a_folder():
    old = os.environ.get("HUM_LIBRARY")
    with tempfile.TemporaryDirectory() as d:
        os.environ["HUM_LIBRARY"] = d + "/library"
        try:
            import json

            from humtool import idea_screen, library
            folder = Path(d) / "x-ideas"
            folder.mkdir()
            (folder / "request.json").write_text(json.dumps({"kind": "ideas", "words": "rainy night", "made": {"lead": "music box"}}))
            real = ideas.compose
            ideas.compose = lambda *a, **k: real(*a, **{**k, "tries": 6})
            try:
                idea_screen.fresh(folder, 2, 3)
                idea_screen.judge(folder, 1, 1)
                idea_screen.judge(folder, 1, -1)
                idea_screen.add_mix(folder, 1, 2)
                assert [q["like"] for q in idea_screen.taste()] == [-1] and len(idea_screen.read(folder)) == 3
                title = idea_screen.keep(folder, 3)
                idea_screen.fresh(folder, 1, 4)
                idea_screen.comment(folder, 3, "more banjo", "at 0:12, first part")
                idea_screen.comment(folder, 1, "too fast")
                told = idea_screen.all_comments(Path(d))
                assert '"too fast"' in told and '"more banjo" (at 0:12, first part)' in told and "\n- 1." in told and "more banjo" in library.notes(library.get(title)), told
            finally:
                ideas.compose = real
            e = library.get(title)
            assert e["kind"] == "idea" and library.current(e).exists() and library.notes(e).count(library.me()) == 1
            assert abs(e["bpm"] - idea_screen.read(folder)[2]["bpm"]) < 1
        finally:
            os.environ.pop("HUM_LIBRARY") if old is None else os.environ.update(HUM_LIBRARY=old)
