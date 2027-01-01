"""The fretboard: where a guitarist's hand can be for each chord, and which notes that makes."""
import numpy as np

NAMES = ["C", "C#", "D", "Eb", "E", "F", "F#", "G", "Ab", "A", "Bb", "B"]
SHAPES = {"": (0, 4, 7), "m": (0, 3, 7), "7": (0, 4, 7, 10), "m7": (0, 3, 7, 10), "maj7": (0, 4, 7, 11), "sus4": (0, 5, 7), "sus2": (0, 2, 7)}

SHARPS = {"Eb": "D#", "Ab": "G#", "Bb": "A#"}

STRINGS = (40, 45, 50, 55, 59, 64)
X = None
OPEN = {"C": (X, 3, 2, 0, 1, 0), "D": (X, X, 0, 2, 3, 2), "Dm": (X, X, 0, 2, 3, 1), "G": (3, 2, 0, 0, 0, 3), "C7": (X, 3, 2, 3, 1, 0),
        "G7": (3, 2, 0, 0, 0, 1), "D7": (X, X, 0, 2, 1, 2), "B7": (X, 2, 1, 2, 0, 2), "Cmaj7": (X, 3, 2, 0, 0, 0), "Dmaj7": (X, X, 0, 2, 2, 2),
        "Gmaj7": (3, 2, 0, 0, 0, 2), "Dm7": (X, X, 0, 2, 1, 1), "Fmaj7": (X, X, 3, 2, 1, 0), "Dsus4": (X, X, 0, 2, 3, 3), "Dsus2": (X, X, 0, 2, 3, 0)}
ON_E = {"": (0, 2, 2, 1, 0, 0), "m": (0, 2, 2, 0, 0, 0), "7": (0, 2, 0, 1, 0, 0), "m7": (0, 2, 0, 0, 0, 0), "maj7": (0, 2, 1, 1, 0, 0), "sus4": (0, 2, 2, 2, 0, 0)}
ON_A = {"": (X, 0, 2, 2, 2, 0), "m": (X, 0, 2, 2, 1, 0), "7": (X, 0, 2, 0, 2, 0), "m7": (X, 0, 2, 0, 1, 0), "maj7": (X, 0, 2, 1, 2, 0),
        "sus4": (X, 0, 2, 2, 3, 0), "sus2": (X, 0, 2, 2, 0, 0)}


def name(chord, sharps=False):
    """`sharps`: spell it as in a sharp key, G#m rather than Abm."""
    root = NAMES[chord[0]]
    return (SHARPS.get(root, root) if sharps else root) + chord[1]


def shapes(chord):
    """The usual ways to hold a chord, as frets from the low string up, nearest the nut first."""
    if name(chord) in OPEN:
        yield OPEN[name(chord)]
    ways = [((chord[0] - low) % 12, table[chord[1]]) for low, table in ((4, ON_E), (9, ON_A)) if chord[1] in table]
    for fret, shape in sorted(ways, key=lambda w: w[0]):
        yield tuple(X if f is X else f + fret for f in shape)


def sounding(frets):
    return [s + f for s, f in zip(STRINGS, frets) if f is not None]


def fingers(chord):
    """The notes under a guitarist's hand, low to high."""
    return sounding(next(shapes(chord)))


def grips(chords, low, high):
    """Every hold of every chord: (which chord, its notes as a row from `low` to `high`, whether the low string rings under the root).
    A bar chord rooted on the A string with the B string's finger left off is a sus2. The bar also holds the low string there,
    a fifth under the root, and it often rings: without this, that chord passes for a sus4 on the low note."""
    who, rows, under = [], [], []
    for i, chord in enumerate(chords):
        ways = [(s, False) for s in shapes(chord)]
        ways += [((min(f for f in s if f is not X), *s[1:]), True) for s, _ in ways if chord[1] == "sus2" and s[0] is X and s[1] == s[-1] and s[1]]
        for shape, caught in ways:
            row = np.zeros(high - low + 1)
            row[[n - low for n in sounding(shape) if n <= high]] = 1
            who.append(i)
            rows.append(row / np.linalg.norm(row))
            under.append(caught)
    return np.array(who), np.array(rows), np.array(under)
