"""Every unit test in one process, as the CI runs them: the same as `python -m unittest discover -s tests`, but a test
that stands still ends the run with every thread's stack in the log, instead of hanging until the job is cancelled.

    python tests/full.py
"""

import faulthandler
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
STANDS_STILL = 120  # seconds without a new test: far above the slowest one


class Result(unittest.TextTestResult):
    def startTest(self, test):
        # Started again at every test, never cancelled between them: a module's or a class's setup is watched too.
        faulthandler.dump_traceback_later(STANDS_STILL, exit=True)
        super().startTest(test)


def main():
    sys.path.insert(0, str(ROOT))
    faulthandler.dump_traceback_later(STANDS_STILL, exit=True)
    suite = unittest.defaultTestLoader.discover(str(ROOT / "tests"))
    result = unittest.TextTestRunner(resultclass=Result, warnings="default").run(suite)
    faulthandler.cancel_dump_traceback_later()
    return 0 if result.wasSuccessful() else 1


if __name__ == "__main__":
    sys.exit(main())
