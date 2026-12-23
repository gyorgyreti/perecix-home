"""Whether the built web UI (central/dist, edge/frontend/dist) is older than what it is built from: its TypeScript and
the driver files it bundles (models.json, manifest.json, strings.hu.json, the capability catalog). On a stale build
the e2e tries yesterday's UI: a new Hungarian text is "missing", a new field is "not there", or a fix seems to work.
"""

from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
BUILDS = ("central/dist/index.html", "edge/frontend/dist/index.html")
SOURCES = ("shared/ui/src/**/*", "packages/*/src/**/*", "central/src/**/*", "central/index.html", "edge/frontend/src/**/*",
           "edge/frontend/index.html", "drivers/*/models.json", "drivers/*/manifest.json", "drivers/*/strings.hu.json",
           "drivers/_core/catalog.json")


def stale(root: Path = ROOT) -> str | None:
    """None when the build is newer than every source; else what to tell (the newest source, or the missing build)."""
    builds = [root / name for name in BUILDS]
    missing = [str(path.relative_to(root)) for path in builds if not path.exists()]
    if missing:
        return "nincs felület-build (%s): npm run build" % ", ".join(missing)
    built = min(path.stat().st_mtime for path in builds)
    newest = max((path for pattern in SOURCES for path in root.glob(pattern) if path.is_file()),
                 key=lambda path: path.stat().st_mtime, default=None)
    if newest is not None and newest.stat().st_mtime > built:
        return "a felület-build régebbi, mint %s: npm run build" % newest.relative_to(root)
    return None
