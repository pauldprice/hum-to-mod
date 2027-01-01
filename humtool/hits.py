"""What hit songs have in common, as numbers. `python -m humtool.hits` reads the collections in data/hits (on this computer only) and
writes hits.json: counts and averages, no song's melody. ideas.py writes new music from it.

Melodies: BiMMuDa, the five biggest singles of each year (Hamilton et al.), here from 1993 on. Chords: McGill Billboard (CC0, 1958 to 1991) and
loops common in pop since; how much each loop counts today is worked out from how well it carries the hit melodies."""
import collections
import csv
import json
import re
from pathlib import Path

import numpy as np

from .midifile import notes

HOME = Path(__file__).resolve().parent.parent
DATA, MODEL = HOME / "data" / "hits", Path(__file__).with_name("hits.json")
SINCE = 1993
PITCHES = {n: i for i, n in enumerate("C Db D Eb E F Gb G Ab A Bb B".split())} | {"C#": 1, "D#": 3, "F#": 6, "G#": 8, "A#": 10, "Cb": 11, "Fb": 4, "E#": 5, "B#": 0}
KIND = {"verse": "verse", "chorus": "chorus", "hook": "chorus", "postchorus": "chorus", "prechorus": "prechorus", "bridge": "bridge"}
MAJOR, MINOR = (0, 2, 4, 5, 7, 9, 11), (0, 2, 3, 5, 7, 8, 10)
ROMAN = {"I": 0, "II": 2, "III": 4, "IV": 5, "V": 7, "VI": 9, "VII": 11}
# Loops heard all over pop since the nineties. Capital: major chord, small: minor; b: a half step down. In minor keys, from the minor root.
MODERN = {"major": """I V vi IV|vi IV I V|I vi IV V|I IV vi V|IV I V vi|I V IV IV|I iii vi IV|I iii IV V|IV V iii vi|IV V vi vi|IV V I vi|vi V IV V|I ii vi IV|I V ii IV|I IV I V|I I IV IV|
 I bVII IV I|I IV V IV|vi iii IV I|I vi ii V|ii IV I V|IV vi I V|I iii IV iv|I III vi IV|IV I ii V|I V vi iii|ii V I I|IV iv I I|vi I V IV|I IV ii V""",
          "minor": """i bVI bIII bVII|i bVII bVI V|i bVII bVI bVII|i iv bVI V|i bVI iv V|i v bVI bVII|i bIII bVII iv|i bIII bVII IV|bVI bVII i i|i bVI bVII bVII|i iv i V|i i bVI bVII|i bVII iv bVI|bVI bIII bVII i|
 i iv bVII bIII|i bIII bVI bVII|iv i bVI bVII|i bIII iv bVI|bVI iv i V|i IV i IV|i bVI bIII iv|i i iv iv|bVI bVII v i|i V bVI iv|i bVII IV bVI|i v iv bVII"""}


def chord(roman):
    m = re.fullmatch(r"(b?)([IViv]+)", roman)
    return (ROMAN[m[2].upper()] - bool(m[1])) % 12, "maj" if m[2].isupper() else "min"


def tones(c):
    return {(c[0] + i) % 12 for i in ((0, 4, 7) if c[1] == "maj" else (0, 3, 7))}


def roman(c):
    name = {0: "I", 1: "bII", 2: "II", 3: "bIII", 4: "III", 5: "IV", 6: "bV", 7: "V", 8: "bVI", 9: "VI", 10: "bVII", 11: "VII"}[c[0]]
    return name if c[1] == "maj" else name.replace("I", "i").replace("V", "v")


def sections():
    """The hit melodies: [{song, kind, mode, bpm, genre, bars: [[(slot 0 to 15, sixteenths long, pitch above the tonic)]]}], 4/4 only."""
    top, out = DATA / "x" / "BiMMuDa-main", []
    songs = {(r["Year"], r["Position"].strip()): r for r in csv.DictReader(open(top / "metadata" / "bimmuda_per_song_metadata.csv")) if r["Year"].isdigit()}
    for m in csv.DictReader(open(top / "metadata" / "bimmuda_per_melody_metadata.csv")):
        found = re.fullmatch(r"(\d+)_0*(\d+\w*?)_(\w+)", m["Melody ID"].strip())
        if not found or int(found[1]) < SINCE or m["Time Signature"] != "4/4" or KIND.get(m["Type"].strip().lower()) is None:
            continue
        s, files = songs.get((found[1], found[2])), list(top.glob(f"bimmuda_dataset/{found[1]}/*/{m['Melody ID'].strip()}.mid"))
        if not s or not files or s["Tonic 2"] or s["Tonic 1"] not in PITCHES or s["Mode 1"] not in ("Major", "Minor"):
            continue
        played, tonic = notes(files[0].read_bytes())[0], PITCHES[s["Tonic 1"]]
        bars = collections.defaultdict(list)
        for a, b, p in played:
            at = round(a * 4)
            bars[at // 16].append((at % 16, max(1, round((b - a) * 4)), p - tonic - 60))
        pickup = m["Pickup?"] == "Yes"
        lines = [bars.get(i, []) for i in range(1 if pickup else 0, max(bars) + 1)]
        if len(lines) >= 4 and sum(map(len, lines)) >= 8:
            out.append({"song": (found[1], found[2]), "title": s["Title"], "kind": KIND[m["Type"].strip().lower()], "mode": s["Mode 1"].lower(), "bpm": float(s["BPM 1"] or 100), "genre": s["Genre (Broad 1)"],
                        "lead": bars.get(0, []) if pickup else [], "bars": lines})
    return out


def old_loops():
    """Four-bar chord loops of the older chart songs: {mode: Counter of loops}, each song counted once for a loop."""
    out = {"major": collections.Counter(), "minor": collections.Counter()}
    for f in (DATA / "salami").rglob("salami_chords.txt"):
        tonic, seen, colour = None, set(), collections.Counter()
        for line in f.read_text().splitlines():
            if line.startswith("# tonic:"):
                tonic = PITCHES.get(line.split(":")[1].strip())
            if "|" not in line or tonic is None:
                continue
            row = []
            for bar in line[line.index("|") + 1:line.rindex("|")].split("|"):
                first = re.search(r"([A-G][b#]?):(\w+)", bar)
                if first:
                    c = ((PITCHES.get(first[1], 0) - tonic) % 12, "min" if first[2].startswith("min") else "maj")
                    row.append(c)
                    if c[0] == 0:
                        colour[c[1]] += 1
            for i in range(0, len(row) - 3, 4):
                if len(set(row[i:i + 4])) > 1:
                    seen.add(tuple(row[i:i + 4]))
        for loop in seen:
            out["minor" if colour["min"] > colour["maj"] else "major"][loop] += 1
    return out


def strong(slot):
    return 0 if slot % 8 == 0 else 1 if slot % 4 == 0 else 2


def carry(sung, loop, fit):
    """How well chords carry a melody, one chord a bar: the log chance of its notes, weighted by length."""
    return sum(min(long, 4) ** 0.5 * fit[strong(slot)][0 if p % 12 in tones(loop[i % 4]) else 1] for i, bar in enumerate(sung) for slot, long, p in bar)


def weigh(hits, old):
    """How common each loop is under today's hits, found by going back and forth: which loops fit the melodies, and what fitting means."""
    out, fits = {}, {}
    for mode in ("major", "minor"):
        loops = list(dict.fromkeys([tuple(chord(c) for c in q.split()) for q in MODERN[mode].replace("\n", "").split("|")] + [q for q, n in old[mode].most_common(60) if n >= 6 and len(set(q)) >= 3]))
        mine = [h["bars"] for h in hits if h["mode"] == mode]
        modern = len(MODERN[mode].split("|"))
        # a melody alone says little about its chords (most fit many loops), so what is known of pop counts for more than the fit
        prior = np.array([12.0 / (1 + i / 12) if i < modern else 2.0 for i in range(len(loops))])
        share, fit = prior / prior.sum(), [np.log([0.75 / 3, 0.25 / 9]), np.log([0.65 / 3, 0.35 / 9]), np.log([0.55 / 3, 0.45 / 9])]
        for _ in range(12):
            chance = np.array([[carry(bars, q, fit) * 0.2 for q in loops] for bars in mine]) + np.log(share)
            chance = np.exp(chance - chance.max(1, keepdims=True))
            chance /= chance.sum(1, keepdims=True)
            share = chance.sum(0) + prior
            share /= share.sum()
            inside = np.zeros((3, 2))
            for bars, row in zip(mine, chance):
                for k in np.flatnonzero(row > 0.02):
                    for i, bar in enumerate(bars):
                        for slot, _, p in bar:
                            inside[strong(slot), 0 if p % 12 in tones(loops[k][i % 4]) else 1] += row[k]
            part = (inside + 5) / (inside + 5).sum(1, keepdims=True)
            fit = [np.log([a / 3, b / 9]) for a, b in part]
        out[mode] = sorted(([[list(c) for c in q], round(float(s), 4)] for q, s in zip(loops, share)), key=lambda r: -r[1])
        fits[mode] = [[round(float(np.exp(a) * 3), 3), round(float(np.exp(b) * 9), 3)] for a, b in fit]
    return out, fits


def shape(bars):
    """Which bars repeat which: two letters a bar, for the rhythm and for the tune, like Aa Bb Aa Cc."""
    out, rhythms, tunes = [], [], []
    for bar in bars:
        r, t = {n[0] for n in bar}, [(n[0], n[2]) for n in bar]
        same = lambda a, b: len(set(a) & set(b)) / max(1, len(set(a) | set(b)))
        i = next((i for i, q in enumerate(rhythms) if same(q, r) >= 0.75 or not q and not r), None)
        if i is None:
            rhythms.append(r)
            i = len(rhythms) - 1
        k = next((k for k, q in enumerate(tunes) if q and same(q, t) >= 0.7), None)
        if k is None:
            tunes.append(t)
            k = len(tunes) - 1
        out.append((i, k))
    return out


def measures(bars, mode):
    """A tune in numbers, to compare a new one with the hits."""
    row = [(16 * i + s, long, p) for i, bar in enumerate(bars) for s, long, p in bar]
    if len(row) < 4:
        return None
    pitch, at = np.array([n[2] for n in row]), np.array([n[0] for n in row])
    jump, inside = np.diff(pitch), MAJOR if mode == "major" else MINOR
    form = shape(bars)
    return {"notes a bar": len(row) / len(bars), "range": float(np.percentile(pitch, 97) - np.percentile(pitch, 3)), "same note": float(np.mean(jump == 0)), "steps": float(np.mean((abs(jump) > 0) & (abs(jump) < 3))),
            "leaps": float(np.mean(abs(jump) > 4)), "off the beat": float(np.mean(at % 4 != 0)), "sixteenths": float(np.mean(at % 2 == 1)), "longest": float(max(min(16, n[1]) for n in row)),
            "rhythms": len({f[0] for f in form}) / len(bars), "tunes": len({f[1] for f in form}) / len(bars), "outside": float(np.mean([p % 12 not in inside for p in pitch])),
            "rests": float(np.mean([1 - min(16, sum(min(n[1], 16 - n[0]) for n in bar)) / 16 for bar in bars])), "turns": float(np.mean(np.sign(jump[1:]) * np.sign(jump[:-1]) < 0)) if len(jump) > 1 else 0.0}


def grams(bars, n=6):
    """Fingerprints of every run of notes: 7 notes with their rhythm, or 10 in any rhythm. Two songs that share one share a tune."""
    row = [(16 * i + s, p) for i, bar in enumerate(bars) for s, _, p in bar]
    move = [(b[1] - a[1], min(16, b[0] - a[0])) for a, b in zip(row, row[1:])]
    steps = [m[0] for m in move]
    return {hash_of(move[i:i + n]) for i in range(len(move) - n + 1) if len(set(move[i:i + n])) > 2} | {hash_of(steps[i:i + 9]) for i in range(len(steps) - 8) if len(set(steps[i:i + 9])) > 3}


def hash_of(run):
    import hashlib

    return hashlib.md5(repr(run).encode()).hexdigest()[:10]


def learn(hits, old):
    """Everything idea mode looks up, from tunes (as `sections` gives them) and chord loops."""
    loops, fits = weigh(hits, old)
    model = {"about": "Statistics of hit songs, made by humtool/hits.py", "songs": len({h["song"] for h in hits}), "sections": len(hits), "older songs": sum(1 for _ in (DATA / "salami").rglob("salami_chords.txt")) if (DATA / "salami").exists() else 0, "loops": loops, "fit": fits}
    rhythm, forms, steps, first, last, numbers = {}, {}, {}, {}, {}, {}
    for h in hits:
        kind = h["kind"]
        bank = rhythm.setdefault(kind, {})
        for bar in h["bars"]:
            key = " ".join(f"{s}:{min(long, 16 - s) if long < 16 else 16}" for s, long, _ in bar)
            bank.setdefault(key, {})[h["song"]] = (h["song"][0][:3] + "0", h["genre"])
        for i in range(0, len(h["bars"]) - 7, 8):
            f = shape(h["bars"][i:i + 8])
            forms.setdefault(kind, collections.Counter())[" ".join(f"{a}{b}" for a, b in f)] += 1
        row = [(s, p) for bar in h["bars"] for s, _, p in bar]
        for i in range(1, len(row)):
            before = np.clip(row[i - 1][1] - row[i - 2][1], -5, 5) if i > 1 else 0
            jump = int(np.clip(row[i][1] - row[i - 1][1], -12, 12))
            for key in (f"{h['mode']} {row[i - 1][1] % 12} {int(np.sign(before)) * (1 if abs(before) < 3 else 2)}", f"{h['mode']} {row[i - 1][1] % 12}"):
                steps.setdefault(key, collections.Counter())[str(jump)] += 1
        first.setdefault(f"{h['mode']} {kind}", collections.Counter())[str(row[0][1] % 12)] += 1
        last.setdefault(f"{h['mode']} {kind}", collections.Counter())[str(row[-1][1] % 12)] += 1
        if m := measures(h["bars"], h["mode"]):
            for k, v in m.items():
                numbers.setdefault(kind, {}).setdefault(k, []).append(v)
    model["rhythm"] = {k: sorted(([q, len(s), dict(collections.Counter(t for tags in s.values() for t in tags))] for q, s in bank.items() if q), key=lambda r: -r[1]) for k, bank in rhythm.items()}
    model["forms"] = {k: c.most_common() for k, c in forms.items()}
    model |= {"steps": steps, "first": first, "last": last}
    model["numbers"] = {k: {n: [round(float(np.median(v)), 3), round(float(np.percentile(v, 75) - np.percentile(v, 25)) / 1.35, 3)] for n, v in d.items()} for k, d in numbers.items()}
    by = collections.defaultdict(dict)
    for h in hits:
        by[h["song"]].setdefault(h["kind"], []).extend(p for bar in h["bars"] for _, _, p in bar)
    lift = [np.mean(d["chorus"]) - np.mean(d["verse"]) for d in by.values() if "chorus" in d and "verse" in d]
    model["lift"] = [round(float(q), 2) for q in np.percentile(lift, [25, 50, 75])]
    model["tempo"] = {m: [round(float(q)) for q in np.percentile([h["bpm"] for h in hits if h["mode"] == m], [10, 25, 50, 75, 90])] for m in ("major", "minor")}
    model["known"] = sorted(set().union(*(grams(h["bars"]) for h in hits)))
    return model


def train():
    model = learn(sections(), old_loops())
    MODEL.write_text(json.dumps(model, separators=(",", ":")))
    return model


if __name__ == "__main__":
    m = train()
    print(f"{m['songs']} hits, {m['sections']} sections; {m['older songs']} older charts of chords; {MODEL.stat().st_size // 1024} KB")
    for mode, rows in m["loops"].items():
        print(mode, m["fit"][mode], *(f"\n   {s:.3f} " + " ".join(roman(c) for c in q) for q, s in rows[:14]))
    print("lift", m["lift"], "tempo", m["tempo"])
    for k in ("verse", "chorus"):
        print(k, m["numbers"][k], "\n  rhythms", m["rhythm"][k][:6], len(m["rhythm"][k]), "\n  forms", m["forms"][k][:6], len(m["forms"][k]))
