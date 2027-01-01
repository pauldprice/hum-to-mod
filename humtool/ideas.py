"""Idea mode: a few words in, a few short songs out (a verse and a chorus each), written with the statistics of hit songs in hits.json.
Many tunes are written for each idea, compared with the hits in numbers, and only the best is kept; one that shares a run of notes with a hit is thrown away."""
import json
import os
import re
import tempfile
from pathlib import Path

import numpy as np

from . import band, feels, hits, riffs
from .feels import GROOVES, LOW, OOMPAH, SCALES, STRUM

BARS = 8  # bars in a section
SOUNDS = ["piano", "electric piano", "strings", "organ", "harp"]
# What words mean. mode: + major, - minor; fast, busy, high: how far from the usual hit, about -1 to 1; then grooves, chord sounds, scales, leads (what plays the tune),
# and tags: styles or decades to learn rhythms from. level: a tune for a game level, not a sung one.
MEANING = [
    ("happy joyful sunny bright cheerful summer sunshine smile fun party celebrate celebration celebrating", dict(mode=2, fast=0.6, busy=0.3)),
    ("hopeful hope uplifting inspiring morning sunrise dawn home warm cozy sweet", dict(mode=1.2, fast=0.1, high=0.3)),
    ("triumphant victory hero heroic epic anthem anthemic soaring big stadium glory flying", dict(mode=0.8, fast=0.3, high=0.9, grooves=["pop", "rock"], sounds=["strings", "piano"])),
    ("love romantic tender wedding kiss heart", dict(mode=0.7, fast=-0.5, grooves=["ballad", "r&b"], sounds=["piano", "electric piano"])),
    ("sad heartbreak heartbroken lonely alone crying tears lost goodbye grief weeping missing", dict(mode=-1.6, fast=-0.9, busy=-0.5, grooves=["ballad", "r&b"], sounds=["piano", "strings"])),
    ("rain rainy night midnight moon moonlight city blue melancholy bittersweet wistful nostalgic nostalgia memory autumn", dict(mode=-0.8, fast=-0.3, grooves=["r&b", "pop", "ballad"], sounds=["electric piano", "piano"])),
    ("dark spooky ghost haunted mysterious mystery mystical magic eerie shadow winter cold", dict(mode=-2, fast=-0.2, sounds=["harp", "organ", "strings"], scales=["phrygian", "harmonic minor"])),
    ("angry fierce fight battle danger tense storm stormy villain boss intense urgent", dict(mode=-2, fast=0.8, busy=0.4, grooves=["rock", "dance", "hip-hop"], sounds=["organ", "strings"])),
    ("dreamy dream floating space stars calm gentle peaceful quiet soft lullaby sleepy chill relaxed mellow", dict(mode=0.3, fast=-0.8, busy=-0.6, grooves=["ballad", "r&b"], sounds=["harp", "electric piano", "strings"], scales=["lydian"])),
    ("driving energetic fast running racing chase adventure exciting upbeat road", dict(fast=0.9, busy=0.3, grooves=["rock", "pop", "dance"])),
    ("wind windy breeze breezy airy gust gusty sail sailing sky light billowing", dict(mode=0.4, fast=0.2, high=0.4, sounds=["harp", "strings", "piano"])),
    ("bouncy bounce playful cheeky silly spinning swirling whirling", dict(mode=0.8, fast=0.5, busy=0.1, grooves=["island", "pop", "dance", "swing", "waltz"])),
    ("sea ship ocean water drowned sunken underwater deep waves", dict(mode=-0.8, fast=-0.3, grooves=["ballad", "waltz", "jig"], sounds=["harp", "organ", "strings"], scales=["dorian"])),
    ("clock clockwork ticking tick pendulum watch precise mechanical windup chime gear", dict(mode=-0.6, fast=0.2, busy=0.2, grooves=["tango", "waltz", "swing"], sounds=["harp", "piano"], scales=["dorian", "harmonic minor"], leads=["pizzicato", "marimba", "music box", "clarinet"])),
    ("machine machinery factory engine industrial", dict(mode=-0.6, fast=0.3, busy=0.2, grooves=["march", "dance", "rock"], sounds=["organ", "piano"], scales=["dorian"], leads=["tuba", "calliope", "marimba"])),
    ("coal cellar basement underground cave", dict(mode=-0.8, busy=0.1, grooves=["sneaky", "swing"], sounds=["organ", "piano", "harp"], scales=["dorian", "blues"], leads=["tuba", "clarinet", "pizzicato"])),
    ("dizzy tilting wobbly drunk", dict(mode=-0.2, fast=0.3, high=0.3, grooves=["waltz", "jig"], scales=["lydian", "harmonic minor"])),
    ("sneaky sneaking sneak creeping tiptoe stealthy prowling mischievous mischief naughty thief", dict(mode=-1.4, fast=-0.4, busy=-0.4, grooves=["sneaky"], sounds=["harp", "piano", "organ"], scales=["harmonic minor", "blues", "dorian"], leads=["pizzicato", "clarinet", "tuba"])),
    ("furnace fire flame ember embers burning hot lava", dict(mode=-1, fast=0.4, grooves=["rock", "hip-hop"], sounds=["organ", "piano"])),
    ("cart carts train rails rolling riding ride mine chute chutes tunnel tunnels", dict(mode=-0.3, fast=0.5, grooves=["rock", "dance", "pop"], sounds=["piano", "organ"])),
    ("theatre theater stage curtain spotlight spotlights drama dramatic", dict(mode=-1, high=0.4, grooves=["tango", "waltz", "sneaky"], sounds=["piano", "strings"], scales=["harmonic minor"])),
    ("strange weird odd curious quirky goofy funny alien surreal peculiar", dict(mode=-0.4, grooves=["sneaky", "waltz", "tango"], sounds=["harp", "electric piano", "organ"], scales=["lydian", "phrygian", "harmonic minor"], leads=["clarinet", "kalimba", "marimba", "pizzicato"])),
    ("anticipating anticipation anticipate waiting wait suspense suspenseful nervous anxious restless expecting brewing", dict(mode=-1, fast=0.1, busy=-0.6, high=-0.3, grooves=["sneaky", "tango"], sounds=["strings", "organ", "harp"], scales=["dorian", "harmonic minor", "phrygian"], leads=["pizzicato", "clarinet", "marimba"])),
    ("creepy scary horror evil haunting sinister menacing", dict(mode=-2, fast=-0.3, busy=-0.3, sounds=["organ", "strings", "harp"], scales=["phrygian", "harmonic minor"])),
    ("wonder magical discovery discover exploring explore journey travel wander wandering", dict(mode=0.6, fast=0.1, high=0.4, sounds=["harp", "strings"], scales=["lydian", "mixolydian", "major"], leads=["flute", "harp", "music box"])),
    ("forest jungle mountain river valley nature stone earth ancient primitive tribal tribe clan", dict(mode=-0.4, fast=0.1, grooves=["afrobeat", "march", "highlife"], sounds=["harp", "piano"], scales=["dorian", "pentatonic"], leads=["flute", "kalimba", "marimba"])),
    ("digging dig building build working work labor chopping", dict(mode=0.4, fast=0.2, grooves=["march", "rock", "country"], sounds=["piano", "organ"], scales=["mixolydian", "dorian", "major"])),
    ("desert sand", dict(mode=-1.2, scales=["phrygian", "harmonic minor"], leads=["clarinet", "flute"])), ("snow snowy ice icy", dict(mode=0.2, fast=-0.3, high=0.4, sounds=["harp", "strings"], leads=["music box"])),
    ("sorrow regret longing yearning mourning", dict(mode=-1.6, fast=-0.8, busy=-0.5, grooves=["ballad"], sounds=["piano", "strings"])), ("lazy sunset", dict(mode=0.6, fast=-0.7, busy=-0.4, sounds=["electric piano"])),
    ("proud brave bold determined courage", dict(mode=0.6, fast=0.2, high=0.3, grooves=["march", "rock"], sounds=["strings", "organ"], leads=["trumpet"])), ("dangerous heavy metal", dict(mode=-1.6, fast=0.5, grooves=["rock"], sounds=["organ"])),
    ("robot futuristic scifi sci-fi synth synthwave", dict(mode=-0.3, fast=0.3, grooves=["dance"], sounds=["electric piano", "strings"], leads=["synth lead"])), ("gospel", dict(mode=1.2, high=0.5, grooves=["r&b"], sounds=["organ", "piano"])),
    ("slow", dict(fast=-1.2)), ("catchy hooky simple", dict(busy=-0.2, hook=1)), ("duet choir harmony harmonies together", dict(duet=1)), ("busy wordy", dict(busy=1)), ("sparse spacious", dict(busy=-1)), ("high", dict(high=1)),
    ("dance club disco edm house electronic", dict(fast=0.5, grooves=["dance"], sounds=["piano", "strings", "organ"], tags=["EDM/Dance"])),
    ("hiphop hip-hop rap trap swagger cool", dict(grooves=["hip-hop"], sounds=["electric piano", "strings", "piano"], tags=["Hip-hop"])), ("r&b rnb soul soulful smooth sexy funk funky groovy", dict(grooves=["r&b"], sounds=["electric piano"], tags=["R&B", "Funk/Soul"])),
    ("rock punk guitar grunge garage", dict(grooves=["rock"], tags=["Rock"])), ("pumpkin harvest scarecrow barn farm hay hayride cornfield", dict(sounds=["piano", "harp", "strings"], mode=0.4, fast=0.1, grooves=["country", "country waltz", "hoedown"], leads=["fiddle", "banjo"])),
    ("horse pony gallop galloping cowboy cowgirl rodeo saddle", dict(sounds=["piano", "harp", "strings"], mode=0.3, fast=0.6, grooves=["hoedown", "country"], scales=["major", "mixolydian"], leads=["banjo", "steel string"])),
    ("crow raven halloween", dict(mode=-1.2, scales=["dorian", "blues"], leads=["fiddle", "clarinet"])),
    ("country folk campfire", dict(mode=1, grooves=["country", "hoedown", "country waltz"], sounds=["piano"], scales=["major", "mixolydian", "pentatonic"], tags=["Country"])),
    ("pop radio", dict(grooves=["pop"], tags=["Pop"])), ("tropical island beach latin reggaeton", dict(mode=0.3, grooves=["island"], tags=["Reggae", "Latin"])), ("caribbean carnival calypso soca", dict(mode=1.5, fast=0.4, grooves=["soca", "reggae"], scales=["major", "pentatonic"], leads=["steel drum"], tags=["Reggae"])),
    ("reggae dub", dict(fast=-0.8, grooves=["reggae"], sounds=["organ", "piano"], tags=["Reggae"])), ("african africa afrobeat", dict(mode=0.4, grooves=["afrobeat", "highlife"], scales=["pentatonic", "dorian"])), ("highlife", dict(mode=1.5, grooves=["highlife"], scales=["major", "pentatonic"])),
    ("brazilian brazil samba rio", dict(mode=0.3, grooves=["samba"], sounds=["electric piano", "piano"], scales=["major", "dorian"])), ("bossa nova", dict(mode=0.2, fast=-0.9, grooves=["bossa"], sounds=["electric piano", "piano"], scales=["major", "dorian"])),
    ("swing jazz jazzy big-band", dict(fast=0.4, grooves=["swing"], sounds=["piano"], scales=["blues", "dorian", "major"])), ("waltz ballroom", dict(grooves=["waltz"])), ("jig irish celtic pirate pirates sailor shanty tavern", dict(fast=0.4, grooves=["jig"], scales=["dorian", "mixolydian", "major"])),
    ("march marching parade army soldier soldiers", dict(grooves=["march"], sounds=["organ", "piano"])), ("tango", dict(mode=-2, grooves=["tango"], sounds=["piano"], scales=["harmonic minor"])), ("blues bluesy", dict(mode=-1, grooves=["swing"], scales=["blues"])),
    ("level game dungeon platformer retro videogame", dict(level=1)), ("circus fair clown", dict(mode=0.8, fast=0.4, grooves=["waltz", "march"], sounds=["organ"], leads=["calliope", "tuba"])), ("ballad", dict(fast=-0.8, grooves=["ballad"])),
    ("major", dict(mode=9)), ("minor", dict(mode=-9)), ("60s sixties 1960s", dict(mode=0.5, fast=0.3, grooves=["rock", "pop"], sounds=["organ", "piano"])),
    ("70s seventies 1970s", dict(fast=0.1, grooves=["rock", "pop", "dance"], sounds=["electric piano", "organ"])),
    ("80s eighties 1980s", dict(mode=0.6, fast=0.4, high=0.4, grooves=["rock", "dance", "pop"], sounds=["electric piano", "strings"], leads=["synth lead"])), ("90s nineties 1990s", dict(tags=["1990"])), ("2000s aughts", dict(tags=["2000"])), ("2010s", dict(tags=["2010"])), ("2020s modern", dict(tags=["2020"])),
]
SMALL = set("a an the and or of in on at to for with like but very really song something some about my me i it is that feel feeling sound sounds music kind".split())


def model(cache={}):
    """The statistics: hits.json if it was made on this computer, else open.json, which comes with the tool. HUM_MODEL picks another file."""
    if not cache:
        file = Path(os.environ.get("HUM_MODEL") or (hits.MODEL if hits.MODEL.exists() else hits.MODEL.with_name("open.json")))
        cache.update(json.loads(file.read_text()))
        cache["known"] = set(cache["known"])
    return cache


def wishes(words):
    """What the words ask for, and the words it does not know."""
    w = {"mode": 0.0, "fast": 0.0, "busy": 0.0, "high": 0.0, "hook": 0.0, "duet": 0.0, "level": 0, "named": False, "grooves": {}, "sounds": {}, "scales": {}, "leads": {}, "tags": []}
    odd, asked = [], {"fast": [], "busy": [], "high": []}
    for word in re.findall(r"[a-z0-9&'-]+", words.lower()):
        found = next((m for names, m in MEANING if word in names.split() or word.rstrip("s") in names.split()), None)
        if not found:
            if word not in SMALL:
                odd.append(word)
            continue
        w["named"] |= bool(found.get("tags")) or any(g in feels.WIDER for g in found.get("grooves", []))
        for k, v in found.items():
            if k in ("grooves", "sounds", "scales", "leads"):
                for q in v:
                    w[k][q] = w[k].get(q, 0) + 1
            elif k == "tags":
                w[k] += v
            elif k in asked:
                asked[k].append(v)
            else:
                w[k] += v
    for k, there in asked.items():  # the strongest word leads and others only nudge it: three quick words don't make it frantic
        there.sort(key=abs, reverse=True)
        w[k] = float(np.clip(there[0] + 0.25 * sum(there[1:]), -1.5, 1.5)) if there else 0.0
    return w, odd


def pick(rng, items, weights):
    weights = np.asarray(weights, float)
    return items[rng.choice(len(items), p=weights / weights.sum())]


class Tables:
    """What composing looks up again and again, worked out once for a wish."""

    def __init__(self, wish):
        m, self.wish, self.pitches = model(), wish, np.arange(-9, 20)
        self.bars, self.forms, self.moves, self.ends, self.fits = {}, {}, {}, {}, {}
        for kind in ("verse", "chorus"):
            bank = m["rhythm"][kind]
            usual, wide = m["numbers"][kind]["notes a bar"]
            aim = usual + wish["busy"] * wide * 0.7
            weights = np.array([(n + 3 * sum(tags.get(t, 0) for t in wish["tags"])) * np.exp(-(((q.count(":") - aim) / (wide * 0.8)) ** 2) / 2) for q, n, tags in bank])
            self.bars[kind] = [[tuple(map(int, n.split(":"))) for n in q.split()] for q, *_ in bank], np.cumsum(weights / weights.sum())
            forms = [([tuple(map(int, q)) for q in f.split()], n) for f, n in m["forms"][kind] if len(f) == 3 * BARS - 1 and f.replace(" ", "").isdigit()]
            weights = np.array([n * (1.0 + (2 + 3 * wish["hook"]) * (len({t for _, t in f}) <= 5)) for f, n in forms])
            self.forms[kind] = [f for f, _ in forms], np.cumsum(weights / weights.sum())

    def move(self, mode, here, before):
        """How likely each pitch is after `here`, reached by a step or leap `before`."""
        way = int(np.sign(before)) * (1 if abs(before) < 3 else 2)
        if (mode, here, way) not in self.moves:
            out = np.full(len(self.pitches), 0.004)
            for key, share in ((f"{mode} {here % 12} {way}", 0.6), (f"{mode} {here % 12}", 0.4)):
                seen = model()["steps"].get(key, {})
                total = sum(seen.values()) + 8
                for j, n in seen.items():
                    if 0 <= here + int(j) + 9 < len(out):
                        out[here + int(j) + 9] += share * n / total
            self.moves[mode, here, way] = out
        return self.moves[mode, here, way]

    def fit(self, mode, chord, strength, held):
        """How likely each pitch is over a chord."""
        if (mode, chord, strength, held) not in self.fits:
            inside, there = hits.MAJOR if mode == "major" else hits.MINOR, hits.tones(chord)
            a, b = model()["fit"][mode][strength]
            self.fits[mode, chord, strength, held] = np.array([(a / 3 if q % 12 in there else b / 9) ** (1.7 if held else 1.0) * (1 if q % 12 in inside or q % 12 in there else 0.02) for q in self.pitches])
        return self.fits[mode, chord, strength, held]

    def end(self, mode, kind, chord):
        if (mode, kind, chord) not in self.ends:
            seen, there = model()["last"][f"{mode} {kind}"], hits.tones(chord)
            self.ends[mode, kind, chord] = np.array([(seen.get(str(q % 12), 0) + 0.5) * (3 if q % 12 in there else 1) for q in self.pitches])
        return self.ends[mode, kind, chord]


def draw(rng, table):
    items, upto = table
    return items[min(len(items) - 1, int(np.searchsorted(upto, rng.random() * upto[-1])))]


def tune(rng, mode, loop, kind, tables, centre):
    """One tune of eight bars over a loop of chords: [[(slot, long, pitch above the tonic)]]."""
    form = draw(rng, tables.forms[kind])
    rhythms, tunes, bars, pitches = {}, {}, [], tables.pitches.tolist()
    here, before, near = None, 0, np.exp(-(((tables.pitches - centre) / 3.6) ** 2) / 2)
    for i, (r, t) in enumerate(form):
        chord = loop[i % 4]
        if r not in rhythms:
            rhythms[r] = draw(rng, tables.bars[kind])
        if t in tunes:  # the same again, bent to the chord where it would clash
            bar = refit([tunes[t]], [chord])[0]
        else:
            bar = []
            for k, (slot, long) in enumerate(rhythms[r]):
                weight = tables.fit(mode, chord, hits.strong(slot), long >= 4) * near
                if here is not None:
                    weight = weight * tables.move(mode, here, before)
                if i == BARS - 1 and k == len(rhythms[r]) - 1:
                    weight = weight * tables.end(mode, kind, chord)
                q = draw(rng, (pitches, np.cumsum(weight)))
                before, here = (q - here if here is not None else 0), q
                bar.append((slot, long, q))
            tunes[t] = bar
        if bar:
            here = bar[-1][2]
        bars.append(bar)
    return bars


def refit(bars, loop):
    """The tune over these chords: long notes on the beat that clash go to the nearest note of the chord."""
    out = []
    for i, bar in enumerate(bars):
        chord = hits.tones(loop[i % len(loop)])
        out.append([(s, long, min((q for q in range(p - 3, p + 4) if q % 12 in chord), key=lambda q: abs(q - p)) if (long >= 4 or s % 8 == 0) and p % 12 not in chord and min((p - c) % 12 for c in chord) != 0 else p) for s, long, p in bar])
    return out


def flow(bars, rows=16):
    """The tune for a voice without words. The hits repeat a note for each syllable; with no words that is only banging, so a quick repeat
    becomes one held note, and a short gap is sung through. A repeat a beat or more later stays, but not a third in a row."""
    row, out = [(rows * i + s, long, p) for i, bar in enumerate(bars) for s, long, p in bar], []
    again = 0
    for at, long, p in row:
        if out and out[-1][2] == p:
            gap = at - out[-1][3]
            if gap < 4 or gap < 8 and again:
                out[-1][1], out[-1][3] = max(out[-1][1], at + long - out[-1][0]), at
                continue
            again += 1
        else:
            again = 0
        out.append([at, long, p, at])
    for a, b in zip(out, out[1:]):
        if b[0] - a[0] - a[1] < 4:
            a[1] = b[0] - a[0]
    new = [[] for _ in bars]
    for at, long, p, _ in out:
        new[at // rows].append((at % rows, long, p))
    return new


def banging(bars, bpm):
    """The share of notes that only repeat the one before within half a beat, and of those too short to be sung well (under a sixth of a second)."""
    row = [(16 * i + s, p) for i, bar in enumerate(bars) for s, _, p in bar]
    pairs = list(zip(row, row[1:]))
    return (np.mean([a[1] == b[1] and b[0] - a[0] < 4 for a, b in pairs]), np.mean([a[1] != b[1] and (b[0] - a[0]) * 15 / bpm < 0.17 for a, b in pairs])) if pairs else (0.0, 0.0)


def score(bars, mode, loop, kind, wish):
    """How much like a hit: 0 is typical, lower is odder. None if it shares a run of notes with one."""
    got = hits.measures(bars, mode)
    if not got or got["notes a bar"] < 1.5 or hits.grams(bars) & model()["known"]:
        return None
    total = 0
    for k, v in got.items():
        usual, wide = model()["numbers"][kind][k]
        if k == "notes a bar":
            usual += wish["busy"] * wide * 0.7
        total -= min(3, abs(v - usual) / (wide + 0.05)) ** 2 / 2
    row = [(s, long, p, loop[i % 4]) for i, bar in enumerate(bars) for s, long, p in bar]
    clash = sum(min(long, 8) for s, long, p, c in row if long >= 4 and p % 12 not in hits.tones(c)) / sum(min(long, 8) for _, long, _, _ in row)
    return total - 14 * clash + (1.5 + wish["hook"]) * (got["tunes"] <= 0.63) - 2 * (not bars[0])


def _rest(chord):
    """The notes a tune can rest on over this chord: home if the chord has it, or else the note the chord is named after."""
    return {0} if 0 in hits.tones(chord) else {chord[0]}


def landed(bars, loop, rows=16):
    """A sung part comes to rest: its last note is close to the one before, belongs to the chord and is held. Endings that jump or break off sound wrong."""
    row = [(rows * i + s, long, p) for i, bar in enumerate(bars) for s, long, p in bar]
    if len(row) < 3 or row[-1][1] >= 4 and abs(row[-1][2] - row[-2][2]) <= 4 and row[-1][2] % 12 in _rest(loop[(row[-1][0] // rows) % 4]):
        return bars
    while len(row) > 3 and row[-1][0] > rows * len(bars) - rows // 2:  # room to hold it
        row.pop()
    at, _, _ = row.pop()
    while True:
        i, chord, before = at // rows, loop[(at // rows) % 4], row[-1][2]
        near = range(before - 4, before + 5)
        near = [q for q in near if q % 12 in _rest(chord)] or [q for q in near if q % 12 in hits.tones(chord)]
        p = min(near, key=lambda q: (q == before, abs(q - before)))
        if p != before or len(row) < 3:
            break
        at = row.pop()[0]  # already there: hold it from here, don't strike it again
    row.append((at, min(16, rows * (i + 1) - at), p))
    new = [[] for _ in bars]
    for at, long, p in row:
        new[at // rows].append((at % rows, long, p))
    return new


def rough(bars, loop, groove):
    """What is wrong with a finished tune, 0 for nothing: notes held against the chord (also one held over into the next bar) that don't step on, and in a straight beat, notes between the eighths."""
    rows = 12 if GROOVES[groove]["feel"] == "three" else 16
    row = [(rows * i + s, long, p) for i, bar in enumerate(bars) for s, long, p in bar]
    if not row:
        return 9.0
    wrong = 0
    for (at, long, p), after in zip(row, [*row[1:], None]):
        end = min(at + long, after[0]) if after else at + long
        for bar in range(at // rows, (end - 1) // rows + 1):
            held = min(end, (bar + 1) * rows) - max(at, bar * rows)
            if held >= 2 and p % 12 not in hits.tones(loop[bar % 4]) and not (after and 0 < abs(after[2] - p) <= 2):
                wrong += held
    odd = np.mean([at % 2 for at, _, _ in row]) if groove in feels.STRAIGHT else 0
    sour = sum(abs(b[2] - a[2]) == 6 for a, b in zip(row, row[1:]))  # a jump of a tritone: one move in a thousand in the hits
    cut = sum(b[1] <= 2 and a[1] > b[1] and (after is None or after[0] - b[0] - b[1] >= 2) for a, b, after in zip(row, row[1:], [*row[2:], None]))  # a phrase that ends long, short
    return 10 * wrong / sum(n[1] for n in row) + 6 * float(odd) + 2 * sour + 0.7 * cut


def without_words(bars, worth, bpm):
    """The score, less for a tune that lives by its words: little is left of it once they are gone."""
    if worth is None:
        return None
    again, hasty = banging(bars, bpm)
    left = [len(bar) for bar in flow(bars)]
    return worth - 5 * again - 6 * hasty - 1.5 * max(0, 2.6 - np.mean(left)) - 2 * (sum(n == 0 for n in left) > 2)


def liking(idea, taste):
    """How much more this is like what the player liked than what they did not."""
    if not taste:
        return 0.0
    f = facts(idea)
    near = lambda q: np.exp(-sum((f[k] - q["facts"].get(k, 0)) ** 2 for k in f) / 4)
    return float(np.clip(sum(q["like"] * near(q) for q in taste), -2, 2)) * 1.5


def facts(idea):
    got = {k: hits.measures(idea[k], idea["mode"]) or {} for k in ("verse", "chorus")}
    return {"mode": 1.0 if idea["mode"] == "major" else -1.0, "tempo": (idea["bpm"] - 105) / 22, "busy": (got["chorus"].get("notes a bar", 5) - 5.6) / 2, "tunes": (got["chorus"].get("tunes", 0.6) - 0.6) / 0.2, "leaps": (got["chorus"].get("leaps", 0.1) - 0.1) / 0.09}


def fitted(bars, groove):
    """A sung rhythm made to fit the beat: three beats only, or without what lies between the swung notes."""
    feel = GROOVES[groove]["feel"]
    if feel == "swing":
        return [[(s, long, p) for s, long, p in bar if s % 2 == 0] for bar in bars]
    return [[(s, min(long, 12 - s), p) for s, long, p in bar if s < 12] for bar in bars] if feel == "three" else bars


def coloured(bars, scale, loop):
    """Major or minor turned into another scale: the notes that differ move, unless the chord has them."""
    moves = SCALES[scale][2]
    return [[(s, long, p + moves[p % 12] - p % 12 if p % 12 in moves and p % 12 not in hits.tones(loop[i % 4]) else p) for s, long, p in bar] for i, bar in enumerate(bars)]


def loops_of(scale):
    """[(chords, how common)] for a scale."""
    if SCALES[scale][3]:
        return [(tuple(hits.chord(c) for c in q.split()), 1.0) for q in SCALES[scale][3].split("|")]
    return [(tuple(map(tuple, q)), s) for q, s in model()["loops"][scale]]


def choose(rng, wish, out, avoid, given):
    """The plan for one idea: its scale, beat, tempo and sounds."""
    m, mode, scale, groove, style = model(), given.get("mode"), given.get("scale"), given.get("groove"), given.get("style") or ("level" if wish["level"] else "hit")
    if style == "both":
        style = ("hit", "level")[len(out) % 2]
    if scale:
        key = SCALES[scale][0]
    else:
        major = mode == "major" if mode else rng.random() < 1 / (1 + np.exp(-1.6 * wish["mode"]))
        if not mode and abs(wish["mode"]) < 1 and out:  # nothing said about it: some of each
            major = sum(q["mode"] == "major" for q in [*avoid, *out]) * 2 <= len(out) + len(avoid)
        key = "major" if major else "minor"
        asked = [q for q in wish["scales"] if SCALES[q][0] == key]
        others = asked or [q for q in SCALES if SCALES[q][0] == key and q != key]
        scale = str(rng.choice(others)) if rng.random() < (0.65 if asked else 0.35 if style == "level" else 0.0) else key
    low, usual, high = m["tempo"][key][0], m["tempo"][key][2], m["tempo"][key][4]
    speed = usual + wish["fast"] * ((high - usual) if wish["fast"] > 0 else (usual - low))
    other = 0.01 if (wish["named"] or style == "level") and wish["grooves"] else 0.25  # a style by name means that style
    weights = []
    names = [groove] if groove else list(GROOVES)
    for g in names:
        a, b = GROOVES[g]["tempo"]
        plain = other if (g in feels.HIT) == (style == "hit") else 0.004 if style == "hit" else 0.02  # unasked, a hit has a hit's beat and a level one of the wider ones
        far = max(0, a - speed, speed - b) / (30 if g in wish["grooves"] else 14)
        weights.append((plain + 2 * wish["grooves"].get(g, 0)) * np.exp(-(far**2)) / (1 + sum(q["groove"] == g for q in out)) + 1e-9)
    g = pick(rng, names, weights)
    a, b = GROOVES[g]["tempo"]
    inside = min(max(speed, a), b) if style == "hit" or not a <= speed <= b else speed
    if inside in (a, b):  # don't always end up at the very edge
        inside += (b - a) * 0.15 * (1 if inside == a else -1)
    beat = given.get("bpm") or round(float(np.clip(inside + rng.normal(0, 7), a, b)))
    pad = given.get("sound") or pick(rng, SOUNDS, [(0.25 + 2 * wish["sounds"].get(s, 0)) / (1 + 2 * sum(q["sound"] == s for q in out)) for s in SOUNDS])
    lead = given.get("lead")
    if not lead and style == "hit":
        lead = "singer"
    if not lead:
        suits = GROOVES[g].get("leads", ["marimba", "synth lead", "flute", "trumpet"])
        there = list(dict.fromkeys([*suits, *wish["leads"]]))
        lead = pick(rng, there, [((q in suits) + 1.5 * wish["leads"].get(q, 0)) / (1 + 4 * sum(o["lead"] == q for o in out)) for q in there])
    return {"mode": key, "scale": scale, "bpm": beat, "groove": g, "sound": pad, "lead": lead, "style": style}


GUITAR = {"minor": (69, 64, 62, 71), "major": (67, 62, 69, 64)}  # Am Em Dm Bm, G D A E


def given_tonic(key):
    """"Am" or "F#" as the note a tune is written around."""
    note = {"C": 0, "D": 2, "E": 4, "F": 5, "G": 7, "A": 9, "B": 11}[key[0].upper()] + key.count("#") - key[1:].count("b")
    return 60 + (note % 12)


def compose(words, count=4, seed=None, tries=50, taste=(), avoid=(), theme=None, voices=None, backing=False, **given):
    """The ideas, each different from the others and from `avoid`; and the words it does not know. `given`: mode, scale, bpm, groove, sound, lead or style, if decided.
    `theme`: the name of a tune in the library to make variations on. `backing`: no tune, only beat, bass and chords for the player to hum or play over, in this key or (True) in keys that suit a guitar."""
    rng = np.random.default_rng(seed)
    wish, odd = wishes(words)
    tables = Tables(wish)
    base = riffs.theme(theme) if theme else None
    if base:
        given = {**given, "style": "level"}
        if not given.get("scale") and not given.get("mode"):
            given["mode"] = base["mode"]
    out, used = [], {tuple(map(tuple, q["loops"]["chorus"])) for q in avoid if "loops" in q}
    avoid = [q for q in avoid if "loops" in q]
    for n in range(count):
        plan = choose(rng, wish, out, avoid, given)
        key, g, scale = plan["mode"], plan["groove"], plan["scale"]
        if backing:
            free = [(q, s) for q, s in loops_of(scale) if q not in used] or loops_of(scale)
            verse = pick(rng, [q for q, _ in free], [s for _, s in free])
            rest = [(q, s) for q, s in free if q != verse and set(q) != set(verse)] or [(q, s) for q, s in loops_of(scale) if q != verse]
            chorus = pick(rng, [q for q, _ in rest], [s * (3 if q[0] != verse[0] else 1) for q, s in rest])  # the second part should open up somewhere else
            used |= {verse, chorus}
            keys = GUITAR[key]
            tonic = given_tonic(backing) if isinstance(backing, str) else keys[len(out) % len(keys)]
            out.append(plan | {"loops": {"verse": [list(c) for c in verse], "chorus": [list(c) for c in chorus]}, "verse": [[] for _ in range(BARS)], "chorus": [[] for _ in range(BARS)], "voices": "solo", "backing": True, "score": 0.0, "tonic": tonic})
            continue
        loops, best, rows = loops_of(scale), None, 12 if GROOVES[g]["feel"] == "three" else 16
        done = lambda q, loop: landed(flow(coloured(q, scale, loop), rows), loop, rows)  # what will really be sung: that is what has to fit
        for _ in range(4):
            free = [(q, s) for q, s in loops if q not in used] or loops
            chorus = pick(rng, [q for q, _ in free], [s for _, s in free])
            verse = chorus if rng.random() < 0.4 else pick(rng, [q for q, _ in loops], [s for _, s in loops])
            pairs = {"verse": verse, "chorus": chorus}
            if plan["style"] == "level":
                sung = level(rng, plan, pairs, wish, base, tries)
            else:
                sung = {}
                floor = float(rng.uniform(1.5, 4))
                lift = max(1.0, float(rng.normal(model()["lift"][1] + 1 + wish["high"], 1.2)))
                for kind, centre in (("verse", floor), ("chorus", floor + lift)):
                    loop = pairs[kind]
                    found = [(worded, q) for q in (fitted(tune(rng, key, loop, kind, tables, centre), g) for _ in range(tries)) if (worded := without_words(q, score(q, key, loop, kind, wish), plan["bpm"])) is not None]
                    found = [(worded - rough(q, loop, g), q) for worded, q in ((w, done(q, loop)) for w, q in found)]
                    sung[kind] = max(found, key=lambda q: q[0]) if found else None
            if not all(sung.values()):
                continue
            heights = [np.mean([p for bar in sung[k][1] for *_, p in bar]) for k in ("verse", "chorus")]
            idea = plan | {"loops": {k: [list(c) for c in q] for k, q in pairs.items()}} | {k: sung[k][1] if plan["style"] == "hit" else flow(coloured(sung[k][1], scale, pairs[k]), rows) for k in pairs}
            worth = sung["verse"][0] + 1.5 * sung["chorus"][0] - 1.5 * max(0, 1 - (heights[1] - heights[0])) + liking(idea, taste)
            if best is None or worth > best["score"]:
                best = idea | {"score": round(float(worth), 2)}
        if best is None:
            raise ValueError("no tune was good enough; try other words")
        used.add(tuple(map(tuple, best["loops"]["chorus"])))
        if plan["style"] == "level":
            best["voices"] = voices or "solo"
            if GROOVES[g]["bass"][1] in ("riff", "push", "eighth", "kick", "long") and GROOVES[g]["feel"] == "four":
                best["riff"] = riffs.bass(rng, g, int(rng.integers(1, 3)))
            if base:
                best["theme"] = base["title"]
        else:
            duets = sum(q["voices"] == "duet" for q in out)
            best["voices"] = voices or pick(rng, ["solo", "doubled", "duet"], [0.5, 0.3, 3.0 if wish["duet"] else 0 if duets else 0.2])
        out.append(settle(best))
    return out, odd


def level(rng, plan, pairs, wish, base, tries):
    """Both sections as hooks, the second a step up; the first can come from a theme."""
    steps, out = SCALES[plan["scale"]][1], {}
    seed = None
    if base:
        rows = 12 if GROOVES[plan["groove"]]["feel"] == "three" else 16
        seed = [[(s * rows // base["rows"], long, riffs.degree_of(steps, p)) for s, long, p in bar] for bar in base["bars"][:2]]
        seed = [[n for k, n in enumerate(bar) if k == 0 or n[0] != bar[k - 1][0]] for bar in seed]
    for kind, middle in (("verse", 3), ("chorus", 5)):
        found = []
        for _ in range(tries * (2 if kind == "verse" else 1)):  # the first part is what is heard first: look harder
            q = fitted(riffs.hook(rng, steps, pairs[kind], plan["groove"], wish["busy"], middle * len(steps) // 7, seed if kind == "verse" else None), plan["groove"])
            if all(len(b) for b in q) and not hits.grams(q) & model()["known"]:
                keep = q[:2]
                q = refit(q, pairs[kind])
                if seed and kind == "verse":  # the theme itself stays as it is
                    q[:len(seed)] = keep[:len(seed)]
                found.append((riffs.worth(q, pairs[kind], wish["busy"]) - rough(flow(coloured(q, plan["scale"], pairs[kind]), 12 if GROOVES[plan["groove"]]["feel"] == "three" else 16), pairs[kind], plan["groove"]), q))
        out[kind] = max(found, key=lambda f: f[0]) if found else None
    return out


def compose_riffs(words, count=20, seed=None, part="hook", theme=None, **given):
    """Two-bar hooks or bass riffs, all in one key, scale and beat: ({plan, "tonic", "riffs": [[bar, bar]]}, the words it does not know)."""
    rng = np.random.default_rng(seed)
    wish, odd = wishes(words)
    base = riffs.theme(theme) if theme else None
    if base and not given.get("scale") and not given.get("mode"):
        given["mode"] = base["mode"]
    plan = choose(rng, wish, [], [], {"style": "level", **given})
    steps, home, found, seen = SCALES[plan["scale"]][1], [(0, "maj" if plan["mode"] == "major" else "min")] * 4, [], set()
    seeds = [[(s, long, riffs.degree_of(steps, p)) for s, long, p in bar] for bar in base["bars"][:2]] if base else None
    for _ in range(count * 40):
        if part == "bass":
            line = riffs.bass(rng, plan["groove"], 1)[0]
            q = [[(s, long, riffs.pitch(steps, d)) for s, long, d in bar] for bar in (line, riffs.surprise(rng, line, plan["groove"]))]
        else:
            if base:
                q = riffs.hook(rng, steps, home, plan["groove"], wish["busy"], 3 * len(steps) // 7, seeds)[2:4]
            else:
                q = riffs.riff(rng, steps, home[0], plan["groove"], wish["busy"], 3 * len(steps) // 7)
        q = fitted(q, plan["groove"])
        shape = str(q)
        if all(q) and shape not in seen and not hits.grams(q) & model()["known"]:
            seen.add(shape)
            found.append((riffs.worth(q * 2, home, wish["busy"]) if part == "hook" else -abs(len(q[0]) + len(q[1]) - 9) * 0.3 + len({p for b in q for *_, p in b}) * 0.4 + rng.normal(0, 0.5), q))
    found.sort(key=lambda f: -f[0])
    chosen = []
    for _, q in found:  # the best that also differ from one another
        notes = {(i, s, p) for i, bar in enumerate(q) for s, _, p in bar}
        if all(len(notes & o) / len(notes | o) < 0.5 for o in (c[1] for c in chosen)):
            chosen.append((q, notes))
        if len(chosen) == count:
            break
    tonic = settle({"verse": [b for q, _ in chosen for b in q], "chorus": [], "lead": plan["lead"]})["tonic"]
    return plan | {"part": part, "tonic": tonic if part == "hook" else 57 + tonic % 12 - 9, "riffs": [q for q, _ in chosen]}, odd


def settle(idea):
    """Chooses the key: the one that puts the tune where the singer sounds best."""
    pitches = [p for k in ("verse", "chorus") for bar in idea[k] for *_, p in bar]
    top, bottom, middle = max(pitches), min(pitches), band.MIDDLE.get(idea.get("lead"), 75)
    idea["tonic"] = min(range(36, 84), key=lambda t: 3 * max(0, t + top - min(83, middle + 12)) + max(0, max(48, middle - 8) - t - bottom) + 0.2 * abs(t + (top + bottom) / 2 - middle))
    return idea


def mix(chords, melody):
    """The chords, beat and sounds of one idea with the melody of another."""
    if chords.get("backing") or melody.get("backing"):
        raise ValueError("there is no tune to mix yet")
    shift = 0 if chords["mode"] == melody["mode"] else 9 if chords["mode"] == "major" else 3  # a minor key and its major neighbour share their notes
    shift -= 12 if shift == 9 else 0
    new = {k: chords[k] for k in ("mode", "bpm", "groove", "sound", "lead", "voices", "loops", "scale", "style", "riff") if k in chords}
    scale, rows = chords.get("scale", chords["mode"]), 12 if GROOVES[chords["groove"]]["feel"] == "three" else 16
    for k in ("verse", "chorus"):
        loop = [tuple(c) for c in chords["loops"][k]]
        new[k] = flow(coloured(refit(fitted([[(s, long, p + shift) for s, long, p in bar] for bar in melody[k]], chords["groove"]), loop), scale, loop), rows)
    return settle(new | {"score": 0.0})


# --- making it sound ---


def voicing(chord, tonic, before):
    """Three notes near the ones before."""
    pcs = [(tonic + q) % 12 for q in ((chord[0], chord[0] + 4, chord[0] + 7) if chord[1] == "maj" else (chord[0], chord[0] + 3, chord[0] + 7))]
    options = [sorted(next(n for n in range(low, low + 12) if n % 12 == q) for q in pcs) for low in range(53, 62)]
    return min(options, key=lambda v: sum(abs(a - b) for a, b in zip(v, before)))


def score_sheet(idea):
    """{voice 1 to 8: {row: (what, note, loud)}} and how many rows it has."""
    g, tonic = GROOVES[idea["groove"]], idea["tonic"]
    v = {i: {} for i in range(1, 9)}
    chord_before = [57, 60, 64]
    BAR = feels.bar_rows(idea["groove"])
    size = BARS * BAR
    steps = SCALES[idea.get("scale", idea["mode"])][1]
    scale = [(tonic + q) % 12 for q in steps]
    for part, kind in enumerate(("verse", "chorus")):
        for bar in range(BARS):
            at = part * size + bar * BAR
            chord = tuple(idea["loops"][kind][bar % len(idea["loops"][kind])])
            drums(v, g, part, at, idea.get("voices") == "solo" or not part)
            if part == 0 and bar == BARS - 1:  # a fill into the second section
                for r, push in ((BAR - 6, 0.5), (BAR - 4, 0.65), (BAR - 3, 0.7), (BAR - 2, 0.85), (BAR - 1, 1)):
                    v[1][at + r] = ("snare", None, push)
            if part and bar % 4 == 0:
                v[2][at] = ("crash", None, 1 if bar == 0 else 0.7)
            shape = voicing(chord, tonic, chord_before)
            chord_before = shape
            style = idea.get("strum", g["chords"])[part]
            if style == "arp":
                for r, k in ((0, 0), (2, 1), (4, 2), (6, 1), (8, 0), (10, 1), (12, 2), (14, 1))[:BAR // 2]:
                    v[4 + k][at + r] = ("pad", shape[k], 1 if r == 0 else 0.8)
            else:
                for r, push in (OOMPAH[g["feel"]] if style == "oompah" else STRUM[style]).items():
                    for k in range(3):
                        v[4 + k][at + r] = ("pad", shape[k], push)
            root = 57 + (tonic + chord[0] - 57) % 12  # sounds two octaves lower
            how = idea.get("low") or g["bass"][part]
            if idea.get("riff") and not idea.get("low"):
                line = idea["riff"][bar % len(idea["riff"])]
                first = riffs.degree_of(steps, chord[0])
                line = [(r, riffs.pitch(steps, first + d) - riffs.pitch(steps, first)) for r, _, d in line]
            else:
                line = [(r, 0) for r in range(BAR) if g[kind][0][r] != "."] if how in ("kick", "riff") else LOW[how]
            third = 4 if chord[1] == "maj" else 3
            for r, up in line:
                note = root + {"3": third, "6": 9}.get(up, up)
                v[3][at + r] = ("bass", note - 12 if note > 76 else note, 1 if r % 8 == 0 else 0.85)
        line = [(part * size + i * BAR + (at := feels.place(idea["groove"], s)), max(1, long * 3 // 4) if g["feel"] == "swing" else long, tonic + p) for i, bar in enumerate(idea[kind]) for s, long, p in bar]
        for k, (row, long, note) in enumerate(line):
            after = line[k + 1][0] if k + 1 < len(line) else (part + 1) * size
            v[7][row] = ("lead", note, 1 if row % 4 == 0 else 0.9)
            sung, held = [7], after - row - long < 4
            if part and idea.get("voices") == "doubled":  # the same singer twice, a hair apart: thicker, not a harmony
                v[8][row] = ("lead", note, 0.4)
                if after - row > 1:
                    v[8][row + 1] = ("effect", "E21", 0)
                sung.append(8)
            elif part and idea.get("voices") == "duet" and row >= size + size // 2:  # a second voice below joins for the last half of the chorus
                below = next(q for q in range(note - 3, note - 6, -1) if q % 12 in scale) if note % 12 in scale else note - 12
                v[8][row] = ("lead", below, 0.45)
                sung.append(8)
            if not held:  # the end of a phrase dies away
                for voice in sung:
                    for late, what in enumerate((("effect", "A04", 0), ("effect", "A04", 0), ("effect", "A04", 0), ("rest", None, 0))):
                        if row + long + late < after:
                            v[voice][row + long + late] = what
    end = 2 * size
    home = (0, "maj" if idea["mode"] == "major" else "min")
    v[1][end], v[2][end], v[3][end] = ("kick", None, 1), ("crash", None, 0.8), ("bass", 57 + (tonic - 57) % 12, 1)
    for k, note in enumerate(voicing(home, tonic, chord_before)):
        v[4 + k][end] = ("pad", note, 1)
    for voice in () if idea.get("backing") else (7, 8) if any(c[0] == "lead" for c in v[8].values()) else (7,):  # the last note dies away over the last chord
        for late in range(8):
            v[voice][end + late] = ("effect", "A01", 0)
        v[voice][end + 8] = ("rest", None, 0)
    return v, end + 2 * BAR


def drums(v, g, part, at, extra=True):
    """One bar of the beat, on voices 1 and 2, and more percussion on voice 8 if that is free."""
    from .perc import TUNED

    kick, snare, hat = g[("verse", "chorus")[part]]
    for r in range(len(kick)):
        if kick[r] != "." and (snare[r] == "." or kick[r] >= snare[r]):
            v[1][at + r] = ("kick", None, int(kick[r]) / 9)
        elif snare[r] != ".":
            v[1][at + r] = ("snare", None, int(snare[r]) / 9)
        if hat[r] != ".":
            v[2][at + r] = ("hat", None, int(hat[r]) / 9)
        if "extra" in g and extra and (c := g["extra"][1 + part][r]) != ".":
            v[8][at + r] = ("extra", TUNED.get(c, 0), 0.8 if c in TUNED else int(c) / 9)


def slurred(voice, bpm, reach=4):
    """Close notes on one breath: off the beat, the voice glides to the next note instead of starting again from silence."""
    began = before = None  # (row, note) of the last fresh start, and the note sounding now
    for row in sorted(voice):
        what, note, loud = voice[row]
        if what == "lead":
            if before is not None and row % 4 and 0 < abs(note - before) <= 3 and abs(note - began[1]) <= reach and (row - began[0]) * 15 / bpm < (1.8 if reach == 4 else 9):
                voice[row] = ("slur", note, loud)
            else:
                began = (row, note)
            before = note
        elif what in ("rest", "lead2") or what == "effect" and note.startswith("A"):
            before = None


def singers():
    """The singer's samples from the library, as {the note she sang: sound}."""
    from . import instruments
    from .tracker import NAMES

    out = {}
    for i in instruments.of_library():
        if found := re.fullmatch(r"The singer: singer ([A-G][-#])(\d)", i.name):
            out[NAMES.index(found[1]) + 12 * (int(found[2]) + 3)] = i
    return out


# How loud each part is at its loudest (0 to 64).
LOUD = {"kick": 60, "snare": 48, "hat": 44, "crash": 34, "bass": 38, "lead": 62}
PAD = {"piano": 34, "electric piano": 30, "strings": 17, "organ": 17, "harp": 38}


def write(idea, path, title):
    """The idea as a song file of 8 voices."""
    sheet, rows = score_sheet(idea)
    return save(idea, sheet, rows, path, title)


def riff_sheet(idea):
    """All the riffs one after another, each played twice over the beat, one to a pattern."""
    g, tonic, rows = GROOVES[idea["groove"]], idea["tonic"], feels.bar_rows(idea["groove"])
    v = {i: {} for i in range(1, 9)}
    what, voice = ("lead", 7) if idea["part"] == "hook" else ("bass", 3)
    for n, riff in enumerate(idea["riffs"]):
        for bar in range(4):
            at = (4 * n + bar) * rows
            drums(v, g, 1 if bar > 1 else 0, at)
            for s, _, p in riff[bar % 2]:
                v[voice][at + feels.place(idea["groove"], s)] = (what, tonic + p, 1 if s % 8 == 0 else 0.9)
            if idea["part"] == "hook":
                v[3][at] = ("bass", 57 + (tonic - 57) % 12, 0.9)
    return v, 4 * rows * len(idea["riffs"])


def save(idea, sheet, rows, path, title, more=None):
    """Writes the cells as a song. `more`, for a whole song: a second lead, marks {row: effects for the game} and names {hidden section: order position}."""
    more = more or {}
    from . import instruments, kit, perc
    from .song import widen
    from .tracker import Tracker, name

    g, bar = GROOVES[idea["groove"]], feels.bar_rows(idea["groove"])
    leads = singers() if idea["lead"] == "singer" else {}
    loud = LOUD["lead"]
    if not leads:
        sound, loud = band.get("synth lead" if idea["lead"] == "singer" else idea["lead"])
        leads = {72: sound}
    held = idea["lead"] == "singer" or next(iter(leads.values())).loop
    for voice in (7, 8) if held else ():
        slurred(sheet[voice], idea["bpm"] * 6 / feels.speed(idea["groove"]), reach=4 if idea["lead"] == "singer" else 24)
    low, low_loud = band.get(g.get("low", "bass"))
    pad = band.get(idea["sound"])[0]
    swap = g.get("kit", {})
    size = 4 * bar  # rows of a pattern: always four bars
    with tempfile.TemporaryDirectory() as d:
        t = Tracker()
        try:
            t("song_new", title=title[:20])
            t("song_save", path=f"{d}/four.mod")
            Path(f"{d}/eight.mod").write_bytes(widen(Path(f"{d}/four.mod").read_bytes(), 8))
            t("song_load", path=f"{d}/eight.mod")
            full = {1: LOUD["kick"], 2: LOUD["snare"], 3: LOUD["hat"], 4: LOUD["crash"], 5: low_loud, 6: PAD[idea["sound"]]}
            if idea["lead"] != "singer":  # an instrument carries less far than she does: the rest makes room
                full[6] = round(full[6] * 0.68)
                full[5] = round(low_loud * (0.72 if g.get("low", "bass") == "bass" else 1))
            fixed = {"kick": ("C-3", 1), "snare": ("A-3", 2), "hat": ("A-3", 3), "crash": ("A-3", 4)}
            for kind in ("kick", "snare", "hat"):
                if other := swap.get(kind):
                    perc.add(t, kit.PLACE[kind][0], other, 64)
                    fixed[kind], full[fixed[kind][1]] = (perc.SOUNDS[other].note, fixed[kind][1]), {"ride": 30, "shaker": 34, "cowbell": 20, "rim": 44}.get(other, 34)
                else:
                    t.sample(kit.PLACE[kind][0], kit.NAMES[kind], kit.make(kind), 64)
            perc.add(t, 4, "crash", 64)
            for i, sound in ((5, low), (6, pad)):
                instruments.put(t, i, sound)
            numbers = {}
            for i, (sung, sound) in enumerate(sorted(leads.items()), 7):
                instruments.put(t, i, sound)
                numbers[sung], full[i] = i, loud
            if "extra" in g:
                perc.add(t, 12, g["extra"][0], 64)
                full[12] = {"conga": 42, "tambourine": 48, "cowbell": 36, "castanets": 52}.get(g["extra"][0], 40)
            if more:
                sound, full[13] = band.get(more["lead"])
                instruments.put(t, 13, sound)
                for i, (n, at) in enumerate(more["names"].items(), 28):
                    t("sample_set", sample=i, name=f"@{n}={at}")
            for i, volume in full.items():
                t("sample_set", sample=i, volume=volume)
            if bar != 16:
                t("sample_set", sample=31, name=f"@bar={bar}")

            def cell(what, note, loud):
                if what == "slur":
                    return f"{name(min(83, max(48, note)))} .. 30C"
                if what == "rest":
                    return "... .. C00"
                if what == "effect":
                    return f"... .. {note}"
                if what in fixed:
                    written, number = fixed[what]
                elif what == "extra":
                    written, number = name({"C-3": 72, "A-3": 81}[perc.SOUNDS[g["extra"][0]].note] + note), 12
                elif what == "lead2":
                    written, number = name(min(83, max(48, note))), 13
                elif what == "lead":
                    note = min(83, max(48, note))
                    written, number = name(note), numbers[min(numbers, key=lambda q: abs(q - note))]
                else:
                    written, number = name(min(83, max(48, note))), 5 if what == "bass" else 6
                return f"{written} {number:02d} " + ("..." if loud == 1 else f"C{max(1, round(full[number] * loud)):02X}")

            count = -(-rows // size)
            for p in range(count):
                if p:
                    t("pattern_copy", **{"from": 0, "to": p})
                    t("pattern_clear", pattern=p)
                lines, last = [], min(size, rows - p * size) - 1
                for r in range(last + 1):
                    there = [cell(*sheet[k][p * size + r]) if p * size + r in sheet[k] else "... .. ..." for k in range(1, 9)]
                    extra = more.get("marks", {}).get(p * size + r, [])
                    for effect in extra:
                        k = next((k for k in range(7, -1, -1) if there[k].endswith("...")), None)
                        if k is None:
                            raise ValueError(f"no room for {effect} in pattern {p}, row {r}")
                        there[k] = there[k][:-3] + effect
                    if r == last and r < 63 and not any(e[0] == "B" for e in extra):  # a short pattern: the break goes where there is no effect yet
                        k = next((k for k in range(7, -1, -1) if there[k].endswith("...")), 7)
                        there[k] = there[k][:-3] + "D00"
                    lines.append(f"{r:02d} | " + " | ".join(there))
                t("pattern_write", pattern=p, first_voice=1, rows="\n".join(lines))
            t("order_set", orders=list(range(count)))
            t("song_set_tempo", bpm=round(idea["bpm"]), speed=feels.speed(idea["groove"]))
            t("song_save", path=str(Path(path).resolve()))
        finally:
            t.close()
    return path


def cells(idea):
    """The riffs as text to paste into a tracker, one voice; sample 01 stands for any sound."""
    from .tracker import name

    out = [f"# {names(idea)}, {idea['groove']} beat, {idea['bpm']} BPM, speed {feels.speed(idea['groove'])}, {feels.bar_rows(idea['groove'])} rows a bar; {'hooks' if idea['part'] == 'hook' else 'bass riffs, written two octaves above how they sound'}"]
    for n, riff in enumerate(idea["riffs"], 1):
        out.append(f"\n# riff {n}")
        for i, bar in enumerate(riff):
            out += [f"{i * feels.bar_rows(idea['groove']) + feels.place(idea['groove'], s):02d} | {name(min(83, max(48, idea['tonic'] + p)))} 01 ..." for s, _, p in bar]
    return "\n".join(out) + "\n"


def tune_cells(idea, n):
    """The tune of an idea as text to paste, and its chords, for arranging it by hand."""
    from .tracker import name

    bar = feels.bar_rows(idea["groove"])
    out = [f"# {text(idea, n)}", f"# speed {feels.speed(idea['groove'])}, {bar} rows a bar, one chord a bar; sample 01 stands for any sound"]
    for kind, label in (("verse", "first part"), ("chorus", "second part")):
        out.append(f"\n# {label}: {changes(idea, kind)}, twice")
        for i, notes in enumerate(idea[kind]):
            out += [f"{i % 4 * bar + feels.place(idea['groove'], s):02d} | {name(min(83, max(48, idea['tonic'] + p)))} 01 ..." + (f"   # bars {i + 1} to {i + 4}" if i % 4 == 0 and s == notes[0][0] else "") for s, _, p in notes]
    return "\n".join(out) + "\n"


FLATS, SHARPS = "C Db D Eb E F Gb G Ab A Bb B".split(), "C C# D D# E F F# G G# A A# B".split()


def spelled(idea):
    """Note names as musicians write them in this key: sharps or flats, not both."""
    home = (idea["tonic"] + (3 if idea["mode"] == "minor" else 0)) % 12  # a minor key is written like its major neighbour
    return SHARPS if home in (7, 2, 9, 4, 11, 6) else FLATS


def names(idea):
    return f"{spelled(idea)[idea['tonic'] % 12]} {idea.get('scale', idea['mode'])}"


def changes(idea, kind):
    """The chords by name, like Am F C G."""
    return " ".join(spelled(idea)[(idea["tonic"] + r) % 12] + ("m" if q == "min" else "") for r, q in idea["loops"][kind])


VOICED = {"solo": "one voice", "doubled": "doubled voice in the chorus", "duet": "second voice at the end of the chorus"}


def about(idea):
    """What is special about it: who plays the tune and how."""
    if idea.get("backing"):
        return "no tune yet"
    lead = idea.get("lead", "singer")
    return (VOICED[idea.get("voices", "duet")] if lead == "singer" else f"tune on the {lead}") + (f", from {idea['theme']}" if "theme" in idea else "")


def text(idea, n):
    return f"{n}. {names(idea)}, {idea['bpm']} BPM, {idea['groove']} beat, {idea['sound']}, {about(idea)}. {'First part' if idea.get('style') == 'level' else 'Verse'} {changes(idea, 'verse')}; {'second' if idea.get('style') == 'level' else 'chorus'} {changes(idea, 'chorus')}"
