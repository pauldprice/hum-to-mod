"""The statistics that come with the download, from sources anyone may use: `python -m humtool.opentunes` writes open.json.

Melodies and their chords: OpenEWLD (github.com/00sapo/OpenEWLD), lead sheets of old popular songs, offered as public domain; songs known to be from after 1930
are left out. Chords: McGill Billboard (CC0), if data/hits/salami is there. Old songs are squarer than new ones, so rhythms of today are added, written by hand.
The file holds counts and averages, no song's melody. hits.json, learned from newer hits on one's own computer, is used instead when it exists."""
import collections
import json
import re
import sqlite3
import xml.etree.ElementTree as XML
import zipfile
from fractions import Fraction
from pathlib import Path

import numpy as np

from . import hits

HOME = Path(__file__).resolve().parent.parent
DATA, MODEL = HOME / "data" / "open" / "openewld", Path(__file__).with_name("open.json")
UNTIL = 1930
STEP = {"C": 0, "D": 2, "E": 4, "F": 5, "G": 7, "A": 9, "B": 11}
# One bar each, x a note, - held, . silent, by sixteenths; the number is how often. Written by hand from what is common in pop, rock and dance since the eighties.
TODAY = """x-x-x-x-x-x-x-x- 5|..x-x-x-x-x-x-x- 5|x-x-x---x-x-x--- 4|x--x--x-x--x--x- 4|x--x--x-----x-x- 5|x--x--x--------- 4|....x-x-x-x-x--- 4|..x-x-x-x------- 5|x-x-x-x-x------- 5|x---x-x-x---x--- 3
x-x--x-x--x-x--- 4|..x-x--x--x-x--- 4|x-----x-x-----x- 3|x---x---x--x--x- 3|..x---x---x---x- 2|x--x--x--x--x-x- 3|x-x-x--x-------- 4|....x--x--x-x--- 4|x-------x-x-x-x- 3|x-------....x-x- 4
x---------x-x-x- 4|x---------------  5|x------x-------- 4|x-----x--------- 4|........x-x-x-x- 5|..........x-x-x- 4|............x-x- 3|x-x-x-x-x-x-x--- 5|..x-x-x-x-x-x--- 5|x-x-x---..x-x-x- 4
x--x-x--x--x-x-- 2|x-xxx-x-x-x-x--- 2|xxx-x-x-x-x-x--- 2|..xxx-x-x-x-x--- 2|x-x-xxx-x-x-x--- 2|x---x--x--x----- 4|x--x----x--x---- 3|....x---x--x--x- 3|x-x---x-x---x--- 3|..x-x---..x-x--- 3
x--x--x-x-x-x--- 4|x--x--x-x------- 5|x-x--x-----x-x-- 3|..x--x--x--x--x- 3|x---..x-x--x--x- 3|x-------x------- 4|x-----x-x------- 4|x---x---x------- 4|x-----------x--- 3|..x-x-----x-x--- 3"""


def today():
    """{"slot:long slot:long": how often} from TODAY."""
    out = {}
    for line in re.split(r"[|\n]", TODAY):
        bar, often = line.split()
        out[" ".join(f"{m.start()}:{len(m.group())}" for m in re.finditer(r"x-*", bar))] = int(often)
    return out


def score(path):
    """One lead sheet: {bars: [[(slot, sixteenths, midi)]], chords: [(root, kind) or None for each bar], fifths, mode}; None if it isn't in 4/4 throughout."""
    with zipfile.ZipFile(path) as z:
        name = next(n for n in z.namelist() if n.endswith(".xml") and "META-INF" not in n)
        if z.getinfo(name).file_size > 20_000_000:
            return None
        part = XML.fromstring(z.read(name)).find("part")
    bars, chords, now, per, fifths, mode, tied = [], [], None, 1, None, None, None
    for measure in part.findall("measure"):
        bar, at, first = [], Fraction(0), None
        for e in measure:
            if e.tag == "attributes":
                per = int(e.findtext("divisions") or per)
                if e.find("key") is not None and fifths is None:
                    fifths, mode = int(e.findtext("key/fifths") or 0), e.findtext("key/mode")
                if e.find("time") is not None and (e.findtext("time/beats"), e.findtext("time/beat-type")) not in (("4", "4"), ("2", "2")):
                    return None
            elif e.tag == "harmony" and e.find("root") is not None:
                kind = e.findtext("kind") or "major"
                now = (STEP[e.findtext("root/root-step")] + int(float(e.findtext("root/root-alter") or 0))) % 12, "min" if kind.startswith(("minor", "dim", "half")) else "maj"
                first = first or now
            elif e.tag in ("backup", "forward"):
                at += Fraction(int(e.findtext("duration")), per) * (1 if e.tag == "forward" else -1)
            elif e.tag == "note" and e.find("grace") is None and e.find("chord") is None:
                long = Fraction(int(e.findtext("duration") or 0), per)
                if e.find("pitch") is not None:
                    p = 12 * (int(e.findtext("pitch/octave")) + 1) + STEP[e.findtext("pitch/step")] + int(float(e.findtext("pitch/alter") or 0))
                    ties = {t.get("type") for t in e.findall("tie")}
                    if "stop" in ties and tied and tied[2] == p:
                        tied[1] += long * 4
                    else:
                        tied = [at * 4, long * 4, p]
                        bar.append(tied)
                    if "start" not in ties:
                        tied = None
                at += long
        bars.append(bar)
        chords.append(first or now)
    return {"bars": [[(int(s), max(1, round(long)), p) for s, long, p in bar if s < 16] for bar in bars], "chords": chords, "fifths": fifths or 0, "mode": mode}


def sheets():
    db = sqlite3.connect(f"file:{DATA / 'OpenEWLD.db'}?mode=ro", uri=True)
    for n, title, year, file in db.execute("select id, title, first_performance_date, path_leadsheet from works"):
        if (year and int(str(year)[:4]) > UNTIL) or not (DATA / file).exists():
            continue
        try:
            s = score(DATA / file)
        except (XML.ParseError, KeyError, ValueError, StopIteration, zipfile.BadZipFile):
            continue
        if s and sum(map(len, s["bars"])) >= 16 and any(s["chords"]):
            yield n, str(title), s


def sections():
    """The same as hits.sections, and the chord loops found in the same songs. The first half counts as the verse, the last as the chorus."""
    out, loops, seen = [], {"major": collections.Counter(), "minor": collections.Counter()}, set()
    for n, title, s in sheets():
        end, major = next(c for c in reversed(s["chords"]) if c), (7 * s["fifths"]) % 12
        mode = "minor" if s["mode"] == "minor" or end == ((major + 9) % 12, "min") else "major"
        tonic = (major + 9) % 12 if mode == "minor" else major
        bars = s["bars"]
        if bars and bars[0] and bars[0][0][0] > 0 or sum(long for _, long, _ in bars[0]) < 12:
            bars, s["chords"] = bars[1:], s["chords"][1:]  # a pickup
        middle = np.median([p for bar in bars for _, _, p in bar])
        low = min((tonic + 12 * k for k in range(3, 7)), key=lambda t: abs(middle - t - 5))
        bars = [[(slot, long, p - low) for slot, long, p in bar] for bar in bars]
        whole = 8 * (len(bars) // 8)
        key = str(bars[:4])
        if whole < 16 or key in seen:
            continue
        seen.add(key)
        half = 8 * (whole // 16)
        for kind, part in (("verse", bars[:half]), ("chorus", bars[whole - half:whole])):
            out.append({"song": ("open", str(n)), "title": title, "kind": kind, "mode": mode, "bpm": 100.0, "genre": "Old song", "lead": [], "bars": part})
        mine = {tuple(((c[0] - tonic) % 12, c[1]) for c in s["chords"][i:i + 4]) for i in range(0, whole, 4) if all(s["chords"][i:i + 4])}
        loops[mode].update(q for q in mine if len(set(q)) > 1)
    return out, loops


def train():
    tunes, loops = sections()
    chords = hits.old_loops() if (hits.DATA / "salami").exists() else {"major": {}, "minor": {}}
    for mode in loops:
        loops[mode].update(chords[mode])
    model = hits.learn(tunes, loops)
    model["about"] = "Statistics of old popular songs in the public domain, free chord charts, and rhythms written by hand. Made by humtool/opentunes.py"
    new = today()
    for kind, bank in model["rhythm"].items():
        # today's rhythms lead; the old ones are kept for variety when several songs share them
        old = [[q, n * min(1, (q.count(":") / 4) ** 2), t] for q, n, t in bank if n >= 3]  # bars of one or two long notes are for waltzing grandparents
        share = sum(r[1] for r in old) / sum(new.values())
        both = {q: [q, round(n, 1), {}] for q, n, _ in old}
        for q, n in new.items():
            both.setdefault(q, [q, 0, {}])[1] += round(n * 3 * share, 1)
        model["rhythm"][kind] = sorted(both.values(), key=lambda r: -r[1])
        # what a tune is measured by: how busy and how syncopated comes from the rhythms, the rest from the songs
        rows, often = [[tuple(map(int, n.split(":"))) for n in q.split()] for q in both], np.array([r[1] for r in both.values()], float)
        mean = lambda f: float(np.average([f(r) for r in rows], weights=often))
        wide = model["numbers"][kind]
        for name, value, spread in (("notes a bar", mean(len), 1.9), ("off the beat", mean(lambda r: np.mean([s % 4 != 0 for s, _ in r])), 0.16), ("sixteenths", mean(lambda r: np.mean([s % 2 for s, _ in r])), 0.12),
                                    ("rests", mean(lambda r: 1 - sum(long for _, long in r) / 16), 0.15), ("range", 9.5, 3.0), ("longest", 6.0, 3.0)):  # the last two by hand: easy to sing
            wide[name] = [round(value, 3), spread]
    model["tempo"] = {"major": [76, 88, 104, 120, 132], "minor": [78, 90, 104, 122, 138]}  # by hand
    model["lift"] = [0.5, 2.0, 4.0]  # by hand: a chorus sits higher than its verse
    MODEL.write_text(json.dumps(model, separators=(",", ":")))
    return model


if __name__ == "__main__":
    m = train()
    print(f"{m['songs']} songs, {m['sections']} parts; {MODEL.stat().st_size // 1024} KB")
    for mode, rows in m["loops"].items():
        print(mode, m["fit"][mode], *(f"\n   {s:.3f} " + " ".join(hits.roman(c) for c in q) for q, s in rows[:8]))
    print("lift", m["lift"])
    for k in ("verse", "chorus"):
        print(k, m["numbers"][k], "\n  rhythms", [r[:2] for r in m["rhythm"][k][:6]], len(m["rhythm"][k]), "\n  forms", m["forms"][k][:6], len(m["forms"][k]))
