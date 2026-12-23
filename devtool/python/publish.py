"""Puts one driver on a branch of its own, with nothing else of the working copy:

    python devtool/python/publish.py <driver id>            makes or updates the branch driver/<driver id>
    python devtool/python/publish.py <driver id> --push     ... and pushes it to origin

The branch starts from the newest origin/main (or carries on the driver's existing branch). It is made in a
temporary git worktree, so the working copy, its other changes and the current branch are never touched. Only the
driver's own folder goes in (package.collect: its code and data, no caches, checked for the rules and for secrets).
"""

import argparse
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import package  # noqa: E402


def git(root, *args, check=True):
    done = subprocess.run(["git", *args], cwd=root, capture_output=True, text=True)
    if check and done.returncode != 0:
        raise RuntimeError("git %s: %s" % (" ".join(args), (done.stderr or done.stdout).strip()))
    return done.stdout.strip()


def importable(root, driver_id, files):
    """Every module of the driver imports in a fresh Python (__main__.py is only compiled): a syntax error or a
    missing module shows here, also in a file the driver loads only later (e.g. its connection)."""
    modules = [Path(name).with_suffix("").as_posix().replace("/", ".") for name in files
               if name.endswith(".py") and not name.endswith("__main__.py")]
    script = "import importlib, py_compile, sys\nfor name in sys.argv[2:]: importlib.import_module(name)\n" \
             "py_compile.compile(sys.argv[1], doraise=True)"
    done = subprocess.run([sys.executable, "-c", script, "drivers/%s/__main__.py" % driver_id, *modules],
                          cwd=root, capture_output=True, text=True)
    return None if done.returncode == 0 else done.stderr.strip().splitlines()[-1]


def publish(root, driver_id, base="origin/main", push=False, fetch=True, out=print):
    """Makes the branch; returns its name. Raises RuntimeError with the reason when it cannot."""
    root = Path(git(root, "rev-parse", "--show-toplevel"))
    found = package.collect(root, driver_id)
    problem = importable(root, driver_id, found["files"]) if not found["problems"] else None
    if found["problems"] or problem:
        raise RuntimeError("the driver is not ready:\n  - " + "\n  - ".join(found["problems"] or [problem]))
    branch = "driver/%s" % driver_id
    if fetch and base.startswith("origin/"):
        git(root, "fetch", "origin", base.split("/", 1)[1])
    exists = git(root, "rev-parse", "--verify", "--quiet", branch, check=False)
    with tempfile.TemporaryDirectory(prefix="george-home-publish-") as temp:
        work = Path(temp) / "work"
        git(root, "worktree", "add", "--detach", str(work), branch if exists else base)
        try:
            target = work / "drivers" / driver_id
            shutil.rmtree(target, ignore_errors=True)  # a file deleted in the folder is deleted on the branch too
            for name in found["files"]:
                destination = work / name
                destination.parent.mkdir(parents=True, exist_ok=True)
                shutil.copyfile(root / name, destination)
            git(work, "add", "--all", "--", "drivers/%s" % driver_id)
            if not git(work, "status", "--porcelain", "--", "drivers/%s" % driver_id):
                out("Nothing changed since the last publish of %s." % branch)
            else:
                git(work, "commit", "-q", "-m", "%s: driver from the contributor tool" % driver_id)
                out("Committed %d file(s) of drivers/%s to %s." % (len(found["files"]), driver_id, branch))
            git(work, "branch", "-f", branch, "HEAD")
        finally:
            git(root, "worktree", "remove", "--force", str(work), check=False)
    for name in found["skipped"]:
        out("  left out: %s" % name)
    if push:
        git(root, "push", "-u", "origin", branch)
        out("Pushed %s. Open a pull request from it on GitHub." % branch)
    else:
        out("Next: git push -u origin %s   (then open a pull request)" % branch)
    return branch


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("driver")
    parser.add_argument("--push", action="store_true", help="push the branch to origin")
    parser.add_argument("--base", default="origin/main", help="where a new branch starts (default: origin/main)")
    parser.add_argument("--no-fetch", action="store_true", help="do not fetch the base first")
    parser.add_argument("--root", default=".", help="the repository (default: the current folder)")
    args = parser.parse_args(argv)
    try:
        publish(args.root, args.driver, args.base, args.push, fetch=not args.no_fetch)
    except RuntimeError as error:
        print("error: %s" % error, file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
