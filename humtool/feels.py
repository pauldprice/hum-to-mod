"""Beats and scales for idea mode.
A groove: `feel` is how a bar is counted (four: 16 rows; swing: 12 rows, three to a beat; three: 12 rows, for waltzes and jigs), drums for the first and
second section as kick, snare and hi-hat (1 to 9 is how hard, one character a row), how chords and bass are played, the tempos it likes. More: `kit` puts another sound in
the snare's or hat's place, `extra` adds a percussion sound, `leads` are instruments that suit it, `low` is the bass sound, `rhythms` a bank of its own for hooks."""


def _g(tempo, verse, chorus, chords, bass, feel="four", **more):
    rows = 16 if feel == "four" else 12
    verse, chorus = (tuple(q.ljust(rows, ".") if q.strip(".") else "." * rows for q in part) for part in (verse, chorus))
    return dict(tempo=tempo, verse=verse, chorus=chorus, chords=chords, bass=bass, feel=feel) | more


HIT = {
    "ballad": _g((66, 92), ("8.......5.......", "........6.......", "3...3...3...3..."), ("9.....5.8.......", "....8.......8...", "5.3.5.3.5.3.5.3."), ("arp", "hold"), ("long", "push")),
    "pop": _g((92, 128), ("9.......8.......", "....7.......7...", "4...4...4...4..."), ("9.....6.9.6.....", "....9.......9...", "5.3.5.3.5.3.5.3."), ("hold", "push"), ("push", "eighth")),
    "dance": _g((112, 130), ("9...9...9...9...", "............5...", "..4...4...4...4."), ("9...9...9...9...", "....8.......8...", "..7...7...7...7."), ("push", "stab"), ("long", "offbeat")),
    "hip-hop": _g((76, 100), ("9.....7...8.....", "....8.......8...", "4.4.4.444.4.4.4."), ("9..7..7...8..5..", "....9.......9...", "5.454.545.454.55"), ("hold", "stab"), ("kick", "kick")),
    "r&b": _g((70, 104), ("9......6..7.....", "....7.......7...", "4.2.4.2.4.2.4.22"), ("9..6...6..8.....", "....8.......8..3", "5.3.5.3.5.3.5.33"), ("hold", "push"), ("kick", "kick")),
    "rock": _g((100, 152), ("9.......8.8.....", "....8.......8...", "5.4.5.4.5.4.5.4."), ("9.8...8.9.8.....", "....9.......9...", "7.5.7.5.7.5.7.5."), ("pulse", "pulse"), ("eighth", "eighth")),
    "island": _g((84, 106), ("9.......9.......", "...6..6....6..6.", "4...4...4...4..."), ("9...8...9...8...", "...8..8....8..8.", "5.3.5.3.5.3.5.3."), ("stab", "stab"), ("push", "push"), leads=["steel drum", "flute", "marimba"]),
}
WIDER = {
    # for levels
    "swing": _g((112, 168), ("7.....6.....", "...5.....5..", "6..6.46..6.4"), ("9.....8..5..", "...8.....8.4", "7..7.57..7.5"), ("back", "back"), ("walk", "walk"), "swing", kit={"hat": "ride"}, leads=["clarinet", "trumpet", "piano"], low="plucked bass"),
    "sneaky": _g((88, 122), ("6...........", "...5.....5..", "......3....."), ("8.....5.....", "...7.....7..", "3..3.33..3.3"), ("back", "back"), ("tiptoe", "walk"), "swing", kit={"snare": "rim"}, leads=["pizzicato", "clarinet", "tuba"], low="plucked bass"),
    "waltz": _g((96, 168), ("8...........", "....4...4...", "............"), ("9...........", "....6...6...", "5...3...3.3."), ("oompah", "oompah"), ("long", "long"), "three", leads=["clarinet", "accordion", "music box", "fiddle"], low="tuba bass", rhythms="waltz"),
    "jig": _g((108, 150), ("8.....7.....", "........4...", "4...4.4...4."), ("9.....8.....", "......7...4.", "6.4.4.6.4.4."), ("jig", "jig"), ("jig", "jig"), "three", extra=("tambourine", "4.....7.....", "5.3.3.9.3.3."), leads=["fiddle", "tin whistle", "accordion"], low="plucked bass", rhythms="jig"),
    "march": _g((100, 132), ("8.......8.......", "....6.44....6.66", "............"), ("9...7...9...7...", "4.446.444.446666", "....5.......5..."), ("oompah", "oompah"), ("two", "two"), leads=["trumpet", "tin whistle", "low brass"], low="tuba bass"),
    # from around the world
    "tango": _g((108, 132), ("8.....6.8...7...", "..............56", "............"), ("9.....7.9...8...", "......5.....6.68", "4...4...4...4..."), ("tango", "tango"), ("tango", "tango"), extra=("castanets", "............5.55", "7..555..7.5.5..."), leads=["accordion", "fiddle", "piano"], low="plucked bass"),
    "country": _g((96, 132), ("8.......8.......", "3.334.333.334.33", "............"), ("9.......9.......", "4.448.444.448.44", "..4...4...4...4."), ("oompah", "oompah"), ("two", "two"), leads=["fiddle", "steel string", "banjo"], low="plucked bass"),
    "hoedown": _g((122, 152), ("9...8...9...8...", "..5...5...5...5.", "............"), ("9...8...9...8...", "..7...7.4.7.4.7.", "4.6.4.6.4.6.4.66"), ("offbeats", "offbeats"), ("two", "two"), leads=["banjo", "fiddle"], low="plucked bass"),
    "country waltz": _g((84, 126), ("8...........", "....4...4...", "............"), ("9.........5.", "....6...6.3.", "4...3.3.3.3."), ("oompah", "oompah"), ("long", "long"), "three", leads=["fiddle", "steel string", "accordion"], low="plucked bass", rhythms="waltz"),
    "samba": _g((92, 118), ("4...8..44...8..4", "............", "7354735473547354"), ("5...9..55...9..5", "....4..4..4..4.4", "9365936593659365"), ("samba", "samba"), ("samba", "samba"), kit={"hat": "shaker", "snare": "rim"}, extra=("cowbell", "................", "6.6..66.6.6..6.6"), leads=["flute", "steel string", "trumpet"]),
    "bossa": _g((64, 84), ("7.....5.7.....5.", "6..6..6...6..6..", "4343434343434343"), ("8.....6.8.....6.", "7..7..7...7..7..", "5353535353535353"), ("samba", "samba"), ("samba", "samba"), kit={"hat": "shaker", "snare": "rim"}, leads=["flute", "clarinet", "steel string"], low="plucked bass"),
    "soca": _g((108, 132), ("9...9...9...9...", "...6..6....6..6.", "............"), ("9...9...9...9...", "...8..8....8..8.", "..6...6...6...6."), ("stab", "stab"), ("samba", "samba"), extra=("cowbell", "6...6...6...6...", "8.5.8.558.5.8.55"), leads=["steel drum", "trumpet", "marimba"]),
    "reggae": _g((66, 88), ("........9.......", "........6.......", "4.3.4.3.4.3.4.3."), ("8.......9.......", "........8.....3.", "5.4.5.4.5.4.5.44"), ("skank", "skank"), ("reggae", "reggae"), leads=["organ", "trumpet", "flute"]),
    "afrobeat": _g((96, 122), ("8..5..6.8..5..6.", "....5..3....5.3.", "5354535453545354"), ("9..6..7.9..6..7.", "....8..4....8.4.", "6365636563656365"), ("afro", "afro"), ("riff", "riff"), kit={"hat": "shaker"}, extra=("conga", "c..b..c.a.b.c.b.", "c.bb.ac.a.bbc.a."), leads=["trumpet", "organ", "marimba"]),
    "highlife": _g((104, 140), ("8.....6.....", "......5.....", "5.5.55.5.5.5"), ("9.....7..5..", "...4..8..4..", "7.7.77.7.7.7"), ("jig", "jig"), ("jig", "jig"), "three", kit={"hat": "cowbell"}, extra=("conga", "c..b.ac..b.a", "c.bb.ac.bb.a"), leads=["kalimba", "marimba", "steel string"], rhythms="jig"),
}
STRAIGHT = ("country", "hoedown", "country waltz", "march")  # tunes over these stay on the eighths
GROOVES = HIT | WIDER

# How chords are struck and what the bass plays: {row: how loud}, [(row, semitones above the chord's root; "3" is its third, "6" its sixth)].
STRUM = {"hold": {0: 1}, "push": {0: 1, 6: 0.8, 12: 0.85}, "stab": {2: 0.8, 6: 0.9, 10: 0.8, 14: 0.9}, "pulse": {i: 1 if i % 8 == 0 else 0.75 for i in range(0, 16, 2)},
         "back": {3: 0.8, 9: 0.9}, "tango": {0: 1, 4: 0.7, 6: 0.85, 8: 0.9, 12: 0.8}, "samba": {0: 0.9, 3: 0.7, 6: 0.85, 10: 0.8, 13: 0.7}, "skank": {4: 1, 12: 1}, "offbeats": {2: 0.75, 6: 0.85, 10: 0.75, 14: 0.85}, "afro": {3: 0.8, 6: 0.7, 11: 0.85, 14: 0.6}, "jig": {4: 0.7, 10: 0.8}}
LOW = {"long": [(0, 0)], "push": [(0, 0), (6, 0), (8, 0), (14, 7)], "eighth": [(i, 0) for i in range(0, 16, 2)], "offbeat": [(2, 0), (6, 0), (10, 0), (14, 0)],
       "walk": [(0, 0), (3, "3"), (6, 7), (9, "6")], "tiptoe": [(0, 0), (3, 7), (6, 12), (9, 7), (11, 6)], "two": [(0, 0), (8, 7)], "jig": [(0, 0), (6, 7)], "tango": [(0, 0), (6, 0), (8, 7), (12, 0)],
       "samba": [(0, 0), (6, 0), (8, 7), (14, 7)], "reggae": [(0, 0), (3, 0), (6, "3"), (8, 7), (12, 7), (14, "3")]}
OOMPAH = {"four": {4: 0.8, 12: 0.85}, "three": {4: 0.8, 8: 0.75}}

# A scale: the hit statistics know major and minor; the others are one of those with some notes moved, and have chord loops of their own.
SCALES = {
    "major": ("major", (0, 2, 4, 5, 7, 9, 11), {}, ""), "minor": ("minor", (0, 2, 3, 5, 7, 8, 10), {}, ""),
    "dorian": ("minor", (0, 2, 3, 5, 7, 9, 10), {8: 9}, "i IV i IV|i bIII IV i|i bVII IV i|i v IV i|i ii bIII IV"),
    "phrygian": ("minor", (0, 1, 3, 5, 7, 8, 10), {2: 1}, "i bII i bII|i bII bIII bII|i bVI bII i|i iv bII i"),
    "harmonic minor": ("minor", (0, 2, 3, 5, 7, 8, 11), {10: 11}, "i iv V i|i V i V|i bVI V i|i iv bVI V|i bVI iv V|i i V V"),
    "mixolydian": ("major", (0, 2, 4, 5, 7, 9, 10), {11: 10}, "I bVII IV I|I IV bVII IV|I v IV I|I bVII I bVII|I I bVII IV"),
    "lydian": ("major", (0, 2, 4, 6, 7, 9, 11), {5: 6}, "I II I II|I II V I|I V II I|I iii II I"),
    "pentatonic": ("major", (0, 2, 4, 7, 9), {5: 4, 11: 9}, "I IV I V|I V IV I|I IV V IV|I vi IV V|I I IV V"),
    "blues": ("minor", (0, 3, 5, 6, 7, 10), {2: 3, 8: 7}, "i i iv i|i iv i V|i bVII iv i|i bIII iv i"),
}

# One-bar rhythms for hooks, x is a note.
RHYTHMS = {
    "four": "x.x.x...x.x.x...|x..x..x.x...x...|x...x.x.x.x.x...|..x.x.x.x...x...|x.xxx.x.x...x...|x..x..x...x.x...|x.....x.x.x.x...|x...x...x.x.x.x.|x.x...x.x.x...x.|x..xx.x.x.......|x..x..x..x..x.x.|x.x.x.x.x.......",
    "swing": "x.x.x...x.x.x...|x...x.x.x...x...|..x.x.x.x...x...|x.....x.x.x.x...|x.x.x.x.x.......|x...x...x.x.x.x.|x...x.....x.x...|..x...x.x.x.x...|x.x...x...x.x...",
    "waltz": "x...x...x...|x.......x...|x...x.x.x.x.|x.....x.x...|x.x.x.x.x...|x...x.......|x.......x.x.",
    "jig": "x.x.x.x.x.x.|x...x.x...x.|x...x.x.x.x.|x.....x...x.|x.x.x.x.....|x.x.x.x...x.|x...x.x.....",
}


def bar_rows(groove):
    return 16 if GROOVES[groove]["feel"] == "four" else 12


def speed(groove):
    """Ticks a row, so that the tempo still counts beats: in swing a beat has 3 rows."""
    return 8 if GROOVES[groove]["feel"] == "swing" else 6


def row_seconds(groove, bpm):
    return speed(groove) * 2.5 / bpm


def place(groove, slot):
    """The row of a bar where a sixteenth (0 to 15) falls."""
    return slot // 4 * 3 + (0, 1, 2, 2)[slot % 4] if GROOVES[groove]["feel"] == "swing" else slot
