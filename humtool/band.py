"""More instruments for idea mode: made from scratch here, or taken from the library's voices."""
import numpy as np

from . import instruments
from .instruments import F, _held, _out, _struck, _time
from .synth import C3, Instrument


def _bow(partials, attack, shake=0.0):
    """A held sound whose loudness trembles a little, so that it lives: the tremble comes round exactly, 5 times in the second that repeats."""
    x, loop = _held(partials, attack)
    t = (np.arange(len(x)) - loop[0]) / (loop[1] - loop[0])
    return x * (1 - shake + shake * np.cos(2 * np.pi * 5 * t)), loop


def clarinet(base):
    return _bow([(base * k, a) for k, a in ((1, 1), (2, 0.04), (3, 0.5), (4, 0.05), (5, 0.28), (6, 0.05), (7, 0.16), (9, 0.09), (11, 0.05))], 0.03, 0.03)


def flute(base):
    return _bow([(base * k, a) for k, a in ((1, 1), (2, 0.32), (3, 0.1), (4, 0.04))], 0.05, 0.08)


def trumpet(base):
    return _bow([(base * k, 1 / (1 + ((k - 2.5) / 2.5) ** 2) / k**0.35) for k in range(1, 14)], 0.025, 0.03)


def tuba(base):
    return _bow([(base * k, a) for k, a in ((1, 1), (2, 0.75), (3, 0.42), (4, 0.22), (5, 0.12), (6, 0.06))], 0.04, 0.02)


def _pluck(base, seconds, dull, where):
    """A plucked string: partials by where it is plucked, the high ones dying first."""
    return _out(_struck(base, [(k, abs(np.sin(np.pi * k * where)) / k, 1.2 + dull * k) for k in range(1, 40)], seconds, 0.0015))


def banjo(base):
    x = _pluck(base, 0.9, 1.5, 0.09)
    t = _time(0.9)
    x = x * np.exp(-t * 3.5) + 0.12 * np.random.default_rng(5).normal(0, 1, len(x)) * np.exp(-t * 160)
    return _out(np.tanh(2.2 * x / np.abs(x).max())), None


def pizzicato(base):
    t = _time(0.55)
    return _out(_pluck(base, 0.55, 3.5, 0.22) * np.exp(-t * 6)), None


def steel_drum(base):
    return _struck(base, [(1, 1, 4.5), (2, 0.65, 6), (3, 0.3, 9), (4.02, 0.22, 12), (5.1, 0.08, 20)], 1.3, 0.003), None


def kalimba(base):
    return _struck(base, [(1, 1, 3.8), (2, 0.12, 7), (5.8, 0.2, 30), (8.9, 0.08, 45)], 1.3, 0.002), None


def plucked_bass(base):
    t = _time(1.3)
    return _out(_pluck(base / 4, 1.3, 1.3, 0.2) * np.exp(-t * 1.6)), None


def tuba_low(base):  # sounds two octaves below what is written, like the bass
    low = base / 4
    t = _time(0.9)
    x = sum(a * np.sin(2 * np.pi * low * k * t) for k, a in ((1, 1), (2, 0.8), (3, 0.5), (4, 0.3), (5, 0.18), (6, 0.1), (8, 0.05)))
    return _out(x * np.minimum(1, t / 0.03) * np.exp(-t * 1.5)), None


MADE = {"clarinet": (clarinet, 58), "flute": (flute, 54), "trumpet": (trumpet, 58), "tuba": (tuba, 60), "banjo": (banjo, 64), "pizzicato": (pizzicato, 64), "steel drum": (steel_drum, 64),
        "kalimba": (kalimba, 64), "plucked bass": (plucked_bass, 44), "tuba bass": (tuba_low, 40)}
FOUND = {"fiddle": "Fiddle", "accordion": "Accordion", "tin whistle": "Tin whistle", "steel string": "Steel string", "calliope": "Calliope", "low brass": "Low brass"}  # voices in the library
OWN = {"synth lead": 62, "piano": 64, "strings": 58, "music box": 64, "marimba": 64, "electric piano": 64, "organ": 48, "harp": 64}
MIDDLE = {"tuba": 57, "low brass": 60, "clarinet": 69, "trumpet": 70, "strings": 69, "banjo": 70, "pizzicato": 69, "piano": 72}  # where each plays its tunes best, as MIDI notes; the rest at 75
LEADS = ["singer", *OWN, *(k for k in MADE if not k.endswith("bass")), *FOUND]


def get(name):
    """(the sound, how loud it is at its loudest, 0 to 64)"""
    if name in MADE:
        how, loud = MADE[name]
        x, loop = how(F)
        return Instrument(name, x, loop, 64, make=lambda shift: how(round(F * 2 ** (shift / 12)))), loud
    if name in FOUND:
        found = next((i for i in instruments.of_library() if i.name == FOUND[name]), None)
        if found:
            if not found.loop and float(np.sqrt(np.mean(found.x**2))) < 0.2:  # a thin pluck: fuller, no louder at its peak
                found.x = np.tanh(2.2 * found.x / np.abs(found.x).max()).astype(np.float32)
            return found, 54 if name == "accordion" else 64
        name = "synth lead"  # a library without it
    mine = {i.name: i for i in instruments.own()}
    return mine[name], OWN.get(name, 36)
