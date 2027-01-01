"""The typing keyboard: reading keys, putting notes on rows, voices."""
import tempfile
from pathlib import Path

import numpy as np

from humtool import instruments, keyboard, typing_keys
from tests.needs import needs


def played(*notes, late=0.0, wobble=0.0):
    rng = np.random.default_rng(1)
    return [{"on": r + late + wobble * rng.uniform(-1, 1), "off": r + n + late - 0.2, "midi": m, "loud": 0.7} for r, n, m in notes]


def test_keys_are_read_both_ways():
    a = typing_keys.read("zQ\x1b[A\r \x1b", 5)
    assert [(e.name, e.kind, e.shift) for e in a] == [("z", "press", False), ("q", "press", True), ("UP", "press", False), ("ENTER", "press", False), (" ", "press", False), ("ESC", "press", False)]
    b = typing_keys.read("\x1b[122;1:1u\x1b[122;1:2u\x1b[122;1:3u\x1b[1;2:1A\x1b[50:64;2u\x1b[57441;2:1u", 5)
    assert [(e.name, e.kind, e.shift) for e in b] == [("z", "press", False), ("z", "repeat", False), ("z", "release", False), ("UP", "press", True), ("2", "press", True)]


def test_both_layouts_run_up_the_piano_without_gaps():
    for name, keys in typing_keys.LAYOUTS.items():
        assert [keys[c] for c in typing_keys.SHOWN[name]] == list(range(len(typing_keys.SHOWN[name])))
        assert not set(keys) & {"[", "]", "-", "=", "\\", "`", " "}


def test_late_playing_and_loose_chords_land_together():
    notes = played((0, 8, 60), (0.1, 8, 64), (0.2, 8, 67), (8, 4, 62), (12, 4, 60), (16, 8, 65), late=0.4, wobble=0.1)
    got = keyboard.tidy(notes, 32)
    assert [(n["row"], n["midi"]) for n in got] == [(0, 60), (0, 64), (0, 67), (8, 62), (12, 60), (16, 65)], got


def test_quick_notes_survive_the_leaning():
    tune = [(0, 4, 60), (4, 2, 62), (6, 2, 64), (8, 4, 65), (12, 1, 67), (13, 1, 65), (14, 2, 64), (16, 4, 60), (20, 4, 62), (24, 4, 60), (28, 4, 60)]
    assert [n["row"] for n in keyboard.tidy(played(*tune, wobble=0.2), 32)] == [t[0] for t in tune]
    assert [n["row"] for n in keyboard.tidy(played((0, 4, 60), (5.2, 4, 62)), 32, 4)] == [0, 4]


def test_each_time_round_is_a_take():
    notes = played((0.2, 4, 60), (8, 4, 62), (31.7, 4, 60), (40, 4, 62), (64, 2, 60))
    got = keyboard.rounds(notes, 32, 68)
    assert [k for k, _ in got] == [0, 1] and round(got[1][1][0]["on"], 1) == -0.3
    assert [k for k, _ in keyboard.rounds(notes, 32, 90)] == [0, 1, 2]
    assert len(keyboard.rounds(notes[:1], 32, 3)) == 1


def test_voices_hold_chords_and_give_way():
    chord = [{"row": 0, "end_row": 8, "midi": m, "note": "C-2", "loud": 0.7} for m in (60, 64, 67)]
    notes, cut = keyboard.spread([*chord, {"row": 8, "end_row": 12, "midi": 65, "note": "F-2", "loud": 1.0}])
    assert [n["voice"] for n in notes] == [0, 1, 2, 1] and not cut
    there = keyboard.cells([n | {"sound": 0} for n in notes], [3], [40], 16)
    assert there[1][8] == "F-2 03 C28" and there[0][8] == "... .. EC0" and there[1][12] == "... .. EC0"
    assert keyboard.spread(chord, 2)[1] == 1


def test_a_sound_survives_saving_and_the_tracker():
    from humtool.song import timeline

    organ = next(i for i in instruments.own() if i.name == "organ")
    for i in instruments.own():
        assert len(i.x) < 131000 and np.abs(i.x).max() <= 1.001, i.name
        if i.loop:
            assert i.loop[0] % 2 == 0 and (i.loop[1] - i.loop[0]) % 2 == 0
            jump = abs(i.x[i.loop[1] - 1] - i.x[i.loop[0]])
            assert jump < 1.5 * np.abs(np.diff(i.x)).max(), i.name
    with tempfile.TemporaryDirectory() as d:
        instruments.save(Path(d) / "s.npz", organ)
        again = instruments.load(Path(d) / "s.npz")
        assert again.loop == organ.loop and again.name == "organ"
        import os

        os.environ["HUM_BEATS"] = d
        try:
            part = {"start": 0, "end": 32, "layers": [{"sound": 0, "notes": [{"row": 0, "end_row": 32, "midi": 72, "note": "C-3", "loud": 1.0, "sound": 0}]}]}
            path, lost = keyboard.write_song("one", {"keys": [part], "sounds": [{"volume": again.volume}], "bpm": 120.0, "speed": 6}, [again])
        finally:
            del os.environ["HUM_BEATS"]
        back = instruments.of_song(path)[0]
        assert not lost and back.loop == organ.loop and back.volume == organ.volume and timeline(path)[0][0][4:] == (6, 120)
        assert np.abs(back.x[:20000] - organ.x[:20000]).max() < 0.05


def test_a_part_goes_into_a_copy_of_the_song():
    needs("beats/first-grid.mod")
    import os

    from humtool.song import cell, period_name, timeline

    beat = Path(__file__).parent.parent / "beats/first-grid.mod"
    before = beat.read_bytes()
    with tempfile.TemporaryDirectory() as d:
        os.environ["HUM_BEATS"] = d
        try:
            instruments.save(Path(d) / "s.npz", next(i for i in instruments.own() if i.name == "organ"))
            notes = [{"row": r, "end_row": r + 4, "midi": m, "note": n, "loud": 0.7, "sound": 0} for r, m, n in ((0, 60, "C-2"), (0, 64, "E-2"), (60, 67, "G-2"))]
            result = {"keys": [{"name": "Beat", "start": 0, "end": 64, "layers": [{"sound": 0, "notes": notes}]}], "sounds": [{"name": "organ", "number": None, "file": f"{d}/s.npz", "volume": 34}]}
            ask = {"over": str(beat), "places": [r[:3] for r in timeline(beat)[0]]}
            made = keyboard.add_to_copy(ask, result, "copy")
            data = made.read_bytes()
            assert period_name(cell(data, 0, 5, 0)) == "C-2" and period_name(cell(data, 0, 6, 0)) == "E-2"
            assert all(cell(data, 0, v, r) == cell(before, 0, v, r) for v in range(1, 5) for r in range(64)) and timeline(made) == timeline(beat)
            ringing = [{"row": 2 * i, "end_row": 32, "midi": 60 + i, "note": f"{'C-,C#,D-,D#,E-,F-'.split(',')[i]}2", "loud": 0.7, "sound": 0} for i in range(6)]
            result["keys"][0]["layers"] = [{"sound": 0, "notes": ringing}]
            data = keyboard.add_to_copy(ask, result, "ringing").read_bytes()  # six ringing notes on four voices: all of them start
            assert sum(period_name(cell(data, 0, v, r)) != "..." for v in range(5, 9) for r in range(64)) == 6 and result["short"] == 2
            assert not any(cell(data, 0, 5, r)[0] for r in range(1, 32))  # the lowest rings on
            data = keyboard.add_to_copy(ask | {"tracks": 2}, result, "two").read_bytes()
            assert sum(period_name(cell(data, 0, v, r)) != "..." for v in (5, 6) for r in range(64)) == 6 and result["short"] == 4
            assert not any(any(cell(data, 0, v, r)) for v in (7, 8) for r in range(64)) and not any(cell(data, 0, 5, r)[0] for r in range(1, 32))
            result["keys"][0]["layers"] *= 5
            try:
                keyboard.add_to_copy(ask, result, "copy")
                raise AssertionError("it cannot fit")
            except ValueError as e:
                assert "free voices" in str(e)
        finally:
            del os.environ["HUM_BEATS"]
    assert beat.read_bytes() == before


def test_what_is_heard_live_is_what_the_song_plays():
    needs("beats/first-grid.mod")
    import os

    from humtool import audio
    from humtool.song import backing
    from humtool.synth import Voice

    beat = Path(__file__).parent.parent / "beats/first-grid.mod"
    _, plain, facts = backing(beat, audio.RATE)
    organ = next(i for i in instruments.own() if i.name == "organ")
    with tempfile.TemporaryDirectory() as d:
        os.environ["HUM_BEATS"] = d
        try:
            instruments.save(Path(d) / "s.npz", organ)
            result = {"keys": [{"name": "Beat", "start": 0, "end": 64, "layers": [{"sound": 0, "notes": [{"row": 0, "end_row": 60, "midi": 60, "note": "C-2", "loud": 0.7, "sound": 0}]}]}],
                      "sounds": [{"name": "organ", "number": None, "file": f"{d}/s.npz", "volume": organ.volume}]}
            made = keyboard.add_to_copy({"over": str(beat), "places": facts["rows"]}, result, "copy")
            _, new, after = backing(made, audio.RATE)
        finally:
            del os.environ["HUM_BEATS"]
    voice = Voice(organ, 60, 0.7 * facts["voice_level"])
    live = np.concatenate([voice.render(256, None) for _ in range(500)])[20000:120000]
    there = (new * facts["voice_level"] / after["voice_level"] - plain)[20000:120000]  # the song's part alone, on the same scale
    ratio = np.sqrt(np.mean(live**2) / np.mean(there**2))
    assert 0.9 < ratio < 1.1, ratio


def test_a_held_key_is_one_note_however_the_desktop_repeats_it():
    E = lambda kind, when, name="z": typing_keys.Event(name, kind, False, False, when)
    ways = {"repeat": [E("repeat", 0.6 + 0.03 * i) for i in range(20)], "press": [E("press", 0.6 + 0.03 * i) for i in range(20)],
            "both": [E(k, 0.6 + 0.03 * i) for i in range(20) for k in ("release", "press")]}
    for how, again in ways.items():
        held, got = typing_keys.Held(), []
        for e in [E("press", 0.0), *again, E("release", 1.3)]:
            got += held.sort([e])
        got += held.due(1.32)
        assert [(e.kind, e.when) for e in got if e.kind != "repeat"] == [("press", 0.0), ("release", 1.3)], (how, got)
    held, got = typing_keys.Held(), []  # quick playing stays quick playing
    for i in range(8):
        got += held.sort([E("press", 0.1 * i)]) + held.sort([E("release", 0.1 * i + 0.05)])
    assert [e.kind for e in got if e.kind == "press"] == ["press"] * 8 and not any(held.seen.values())


def test_held_sounds_stay_steady():
    from humtool.synth import Voice

    for i in instruments.own():
        if i.loop:
            for note in (48, 60, 72):
                voice = Voice(i, note, 1.0)
                x = np.concatenate([voice.render(256, None) for _ in range(900)])[48000:]
                loud = [np.sqrt(np.mean(x[k:k + 1920] ** 2)) for k in range(0, len(x) - 1920, 960)]
                assert max(loud) / min(loud) < 1.5, (i.name, note, max(loud) / min(loud))


def test_slow_notes_find_the_beat():
    slow = [{"on": on, "off": on + 5, "midi": 60, "loud": 0.7} for on in (15.76, 23.22, 32.23, 40.54, 48.0, 55.32)]  # the player's own playing
    assert [n["row"] for n in keyboard.tidy(slow, 64)] == [16, 24, 32, 40, 48, 56]
    meant = played((0, 6, 60), (6, 10, 62), (16, 6, 60), (22, 10, 62), (32, 6, 60), (38, 10, 64), wobble=0.3)  # slow, but between the beats
    assert [n["row"] for n in keyboard.tidy(meant, 48)] == [0, 6, 16, 22, 32, 38]


def pitch(x, rate):
    x = x[4000:4000 + 32768] * np.hanning(32768)
    power = np.abs(np.fft.rfft(x, 1 << 19))
    return np.fft.rfftfreq(1 << 19, 1 / rate)[power.argmax()]


def test_all_the_keys_of_a_big_keyboard_are_in_tune():
    from humtool.synth import RATE, Instrument, Voice

    t = np.arange(8000)
    plain = Instrument("sine", np.sin(2 * np.pi * t / 32), None)
    looped = Instrument("loop", np.sin(2 * np.pi * np.arange(1032) / 32), (8, 1032))
    organ = next(i for i in instruments.own() if i.name == "organ")
    for i, base in ((plain, 16574.28 / 32), (looped, 16574.28 / 32), (organ, 523.0)):
        for note in (24, 36, 47, 48, 60, 83, 84, 96, 107):
            voice = Voice(i, note, 1.0)
            assert voice.instrument is not i or 48 <= note <= 83
            parts = [p for _ in range(160) if (p := voice.render(256, None)) is not None]
            if len(parts) < 150:
                continue  # a short sound, over already
            off = 12 * np.log2(pitch(np.concatenate(parts), RATE) / (base * 2 ** ((note - 72) / 12)))
            assert abs(off) < 0.12, (i.name, note, off)


def test_low_and_high_samples_fit_the_tracker():
    for i in instruments.own():
        for shift in (-24, 24):
            z = i.zone(shift)
            assert z and len(z.x) - 1 <= 131070 and np.isfinite(z.x).all() and np.abs(z.x).max() < 1.2, (i.name, shift)
            if z.loop:
                assert z.loop[0] % 2 == 0 and (z.loop[1] - z.loop[0]) % 2 == 0 and z.loop[1] <= len(z.x) - 1


def test_a_smooth_line_is_not_a_chord():
    line = [{"on": 4 * i, "off": 4 * i + 4.6, "midi": 60 + i, "loud": 0.7} for i in range(6)]
    assert [(n["row"], n["end_row"]) for n in keyboard.tidy(line, 32)] == [(4 * i, 4 * i + 4) for i in range(5)] + [(20, 25)]


def test_a_harder_touch_is_louder():
    loud = [keyboard.touch(v) for v in (1, 30, 64, 90, 127)]
    assert loud == sorted(loud) and loud[0] > 0.1 and loud[-1] == 1.0


def test_playing_that_is_late_all_through_is_put_right():
    beats = [(0, 4, 60), (8, 4, 62), (12, 4, 64), (16, 4, 65), (24, 4, 60), (28, 4, 60)]
    for late in (-0.4, 0.3, 0.6, 0.75):
        assert [n["row"] for n in keyboard.tidy(played(*beats, late=late, wobble=0.1), 32)] == [b[0] for b in beats], late
    pushed = [(r + 1, n, m) for r, n, m in beats]  # really a sixteenth after the beat
    assert [n["row"] for n in keyboard.tidy(played(*pushed, wobble=0.1), 40)] == [p[0] for p in pushed]


def test_a_bass_put_into_a_song_still_sounds_at_the_piano_key():
    needs("beats/first-grid-bass-higher.mod")
    beat = __import__("pathlib").Path(__file__).resolve().parent.parent / "beats" / "first-grid-bass-higher.mod"
    if beat.exists():
        assert [i.lift for i in instruments.choices(beat) if i.name == "bass"] == [24, 24]
