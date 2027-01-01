"""Runs the tests in parallel, without needing pytest."""
import sys
import traceback
import unittest
from concurrent.futures import ProcessPoolExecutor

from tests import test_chords, test_ideas, test_keyboard, test_noodle, test_marker, test_library, test_pluck, test_drums, test_listen, test_perc, test_sections, test_shelf, test_steps
from tests.needs import needs

try:
    from tests import own  # tests on the player's own music, not in the download
except ImportError:
    own = None

TESTS = {n: f for m in (test_listen, test_drums, test_chords, test_pluck, test_perc, test_sections, test_steps, test_library, test_keyboard, test_marker, test_shelf, test_ideas, test_noodle, own) if m for n, f in vars(m).items() if n.startswith("test_")}


def one(name):
    try:
        if TESTS[name].__module__ == "tests.test_ideas":
            needs("humtool/hits.json")
        TESTS[name]()
        return name, None
    except unittest.SkipTest as e:
        return name, e
    except Exception:
        return name, traceback.format_exc(limit=-2)


if __name__ == "__main__":
    names = list(TESTS)
    with ProcessPoolExecutor(5) as pool:
        results = list(pool.map(one, names))
    for name, error in results:
        skipped = isinstance(error, unittest.SkipTest)
        print("ok  " if error is None else "skip" if skipped else "FAIL", name, error or "")
    sys.exit(any(isinstance(e, str) for _, e in results))
