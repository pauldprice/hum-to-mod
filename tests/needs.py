"""Some tests use songs or settings that are not part of the download; without them they are skipped, not failed."""
import unittest
from pathlib import Path

HOME = Path(__file__).resolve().parent.parent


def needs(*files):
    """Each is a path from the project folder."""
    for f in files:
        if not (HOME / f).exists():
            raise unittest.SkipTest(f"needs {f}")
