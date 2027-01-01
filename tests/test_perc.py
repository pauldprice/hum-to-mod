"""The extra percussion."""
import numpy as np

from humtool import perc


def test_every_sound_can_be_made():
    for kind, s in perc.SOUNDS.items():
        x = perc.make(kind)
        assert np.isfinite(x).all() and abs(np.abs(x).max() - 1) < 1e-6, kind
        assert len(x) < 131000 and len(s.rhythm) == 16 and perc.beats(s.rhythm), kind


def test_a_swell_grows_and_a_tom_falls():
    x = perc.make("swell")
    assert np.abs(x[: len(x) // 3]).max() < 0.15
    x = perc.make("tom")
    assert np.abs(x[len(x) // 2:]).max() < 0.2
