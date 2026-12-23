"""What belongs to one driver when it goes to the repository: only its own folder's files, nothing else of the
contributor's working copy, and checked first. The publish command (publish.py) uses it today; the GitHub upload
after registration will send the very same list.

A driver needs nothing outside its folder: the central ships every drivers/*/ folder by itself
(pairing.driver_files), so no shared file is touched and two contributions never collide.
"""

import re
import sys
from pathlib import Path

# What a driver folder may hold; anything else is left out (and named).
ALLOWED_SUFFIXES = (".py", ".json", ".md")
SKIPPED_PARTS = {"__pycache__", ".pytest_cache", ".mypy_cache", ".ruff_cache", ".vscode", ".idea", ".git"}
SKIPPED_NAMES = {".DS_Store", "Thumbs.db", "desktop.ini"}
REQUIRED = ("__init__.py", "manifest.json", "models.json", "driver.py", "mock.py", "strings.hu.json")
MAX_FILE_BYTES = 512 * 1024
DRIVER_ID = re.compile(r"[a-z][a-z0-9_]{1,31}")
# Things that must never reach a repository (a pasted key, a token, a password in the code).
SECRETS = (
    (re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----"), "a private key"),
    (re.compile(r"\b(ghp|gho|ghs|github_pat)_[A-Za-z0-9_]{20,}"), "a GitHub token"),
    (re.compile(r"\bAKIA[0-9A-Z]{16}\b"), "an AWS key"),
    (re.compile(r"(?i)\b(password|passwd|secret|api_key|apikey|token)\b\s*[:=]\s*[\"'][^\"'\s]{6,}[\"']"), "a password or token"),
)


def _skipped(relative):
    return bool(SKIPPED_PARTS & set(relative.parts)) or relative.name in SKIPPED_NAMES or relative.suffix not in ALLOWED_SUFFIXES


def collect(root, driver_id):
    """{"files": [paths inside the repository], "skipped": [...], "problems": [...]} for drivers/<driver_id>/."""
    root = Path(root)
    folder = root / "drivers" / driver_id
    result = {"files": [], "skipped": [], "problems": []}
    if not DRIVER_ID.fullmatch(driver_id or ""):
        result["problems"].append("the driver id must be lower-case letters, digits and _, from a letter")
        return result
    if not folder.is_dir():
        result["problems"].append("there is no drivers/%s folder" % driver_id)
        return result
    for path in sorted(folder.rglob("*")):
        if not path.is_file():
            continue
        relative = path.relative_to(folder)
        inside = (Path("drivers") / driver_id / relative).as_posix()
        if _skipped(relative):
            result["skipped"].append(inside)
            continue
        if path.stat().st_size > MAX_FILE_BYTES:
            result["problems"].append("%s is larger than %d kB" % (inside, MAX_FILE_BYTES // 1024))
            continue
        text = path.read_text(encoding="utf-8", errors="replace")
        for pattern, what in SECRETS:
            if pattern.search(text):
                result["problems"].append("%s seems to hold %s" % (inside, what))
        result["files"].append(inside)
    names = {Path(item).relative_to(Path("drivers") / driver_id).as_posix() for item in result["files"]}
    result["problems"] += ["%s is missing" % name for name in REQUIRED if name not in names]
    if not result["problems"]:
        result["problems"] += _rules(folder)
    return result


def _rules(folder):
    """The integration rules (schema.py with the catalogue), as the controllers apply them."""
    here = Path(__file__).resolve().parents[2]
    if str(here) not in sys.path:
        sys.path.insert(0, str(here))
    from drivers._core.schema import SchemaError, load_driver_folder
    try:
        manifest, _ = load_driver_folder(str(folder))
    except (SchemaError, ValueError, OSError) as error:
        return [str(error)]
    if manifest.get("id") != folder.name:
        return ["manifest.json: its id (%s) is not the folder's name (%s)" % (manifest.get("id"), folder.name)]
    return []
