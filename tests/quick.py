"""The quick test (every change, at most 30 s): the fast unit tests in parallel, and the e2e's quick smoke at the
same time (sign-in, the overview, one switched simulated plug, and the simulated models being worked on), and the
linter (ruff).

    GEORGE_HOME_PASSWORD=... .venv/bin/python tests/quick.py [--models "Shelly Plus 2PM (cover)" ...] [--also test_hue_driver]
    .venv/bin/python tests/quick.py --no-e2e          the unit part only (no dev stack running)

The full test (every unit test, every device and feature in the e2e) runs only when the owner asks for it:
    .venv/bin/python -m unittest discover -s tests   and   tests/e2e_smoke.py (without --quick)

SLOW: the modules left out here (they start servers, wait for timeouts…); add one with --also when the change is in
its area. A module that grows slow belongs there too (the quick test must stay under 30 s).
"""

import argparse
import os
import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PYTHON = str(ROOT / ".venv" / "bin" / "python") if (ROOT / ".venv" / "bin" / "python").exists() else sys.executable
SLOW = {"test_integration", "test_migration", "test_updates", "test_cast_driver", "test_ecowitt_driver", "test_mailer",
        "test_hue_driver", "test_camera_streams"}
LIMIT = 30


def run(command):
    started = time.monotonic()
    # The children speak UTF-8 (on Windows too, where the console's code page would break on a Hungarian letter).
    done = subprocess.run(command, cwd=ROOT, capture_output=True, text=True, encoding="utf-8", errors="replace",
                          env={**os.environ, "PYTHONIOENCODING": "utf-8"})
    return command, done.returncode, done.stdout + done.stderr, time.monotonic() - started


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--models", nargs="*", default=[], help="the simulated models being worked on (e2e smoke)")
    parser.add_argument("--also", nargs="*", default=[], help="slow unit modules to run too (the change is in their area)")
    parser.add_argument("--no-e2e", action="store_true", help="the unit part only")
    args = parser.parse_args()
    modules = sorted(path.stem for path in (ROOT / "tests").glob("test_*.py") if path.stem not in SLOW or path.stem in args.also)
    commands = [[PYTHON, "-m", "unittest", "-q", module] for module in modules]
    commands.append([PYTHON, "-m", "ruff", "check", "--quiet", "."])  # the linter (pyproject.toml), as the CI runs it
    if not args.no_e2e:
        commands.append([PYTHON, "tests/e2e_smoke.py", "--quick", "--headless", *(["--models", *args.models] if args.models else [])])
    started = time.monotonic()
    os.environ.setdefault("PYTHONPATH", str(ROOT / "tests"))
    with ThreadPoolExecutor(max_workers=8) as pool:
        results = list(pool.map(run, commands))
    took = time.monotonic() - started
    failed = [(command, output) for command, code, output, _ in results if code != 0]
    for command, output in failed:
        print("HIBA: %s\n%s" % (" ".join(command[1:]), output[-3000:]))
    for command, _code, output, _ in results:
        if "--quick" in command:  # what the e2e smoke checked, in one line each for its failures and its result
            print("\n".join(line for line in output.splitlines() if " HIBA " in line or line.startswith("EREDMÉNY")))
    slowest = sorted(results, key=lambda item: -item[3])[:3]
    print("leglassabbak: " + ", ".join("%s %.1fs" % (item[0][4] if "unittest" in item[0] else "ruff" if "ruff" in item[0] else "e2e", item[3]) for item in slowest))
    over = took > LIMIT
    print("%s: %d egységteszt-modul%s, %.1fs%s" % ("HIBA" if failed or over else "OK", len(modules),
                                                  "" if args.no_e2e else " + e2e gyors smoke", took,
                                                  " (több, mint %d s: egy modul kerüljön a SLOW közé)" % LIMIT if over else ""))
    return 1 if failed or over else 0


if __name__ == "__main__":
    sys.exit(main())
