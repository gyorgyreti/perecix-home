"""Builds the release's plugin packages (controller/plugins.py, docs/dev/plugins.md): for each plugin and each
machine type its package `dist/<platform>/plugins/<id>-<sha16>.tar.gz`, and the hashes in `plugins/<id>/packages.json`
(part of the release: a central offers, and fetches from the release host, only a package with that hash).

    .venv/bin/python devtool/python/build_plugins.py copilot                    every machine type it has sources for
    .venv/bin/python devtool/python/build_plugins.py copilot --platform macos-arm64

It downloads (the owner says yes first): each source from its pinned address, checked against the SHA-256 written in
plugin.json (a file with another hash is refused), and a `python` plugin's packages from PyPI as wheels for the target
machine type (pinned versions, no resolving). The same inputs give the same package bytes.
"""

import argparse
import hashlib
import io
import json
import subprocess
import sys
import tarfile
import tempfile
import urllib.request
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from controller import plugins as standard  # noqa: E402

PIP_TAGS = {  # machine type -> pip's platform tags (the controllers' Python 3.11)
    "macos-arm64": ["macosx_14_0_arm64", "macosx_11_0_arm64"],
    "macos-x64": ["macosx_11_0_x86_64", "macosx_10_12_x86_64"],
    "windows-x64": ["win_amd64"],
    "linux-arm64": ["manylinux_2_28_aarch64", "manylinux2014_aarch64"],
    "linux-x64": ["manylinux_2_28_x86_64", "manylinux2014_x86_64"],
}
PYTHON = standard.PYTHON


def download(url):
    from drivers._core.tls import public_context
    request = urllib.request.Request(url, headers={"User-Agent": "GeorgeHome-build"})
    with urllib.request.urlopen(request, timeout=300, context=public_context()) as response:  # noqa: S310 - pinned
        return response.read()


def fetched(item, cache, fetch=download):
    """A source's bytes: from the cache, else downloaded; refused unless its SHA-256 is the pinned one."""
    path = Path(cache) / item["sha256"]
    if path.is_file() and hashlib.sha256(path.read_bytes()).hexdigest() == item["sha256"]:
        return path.read_bytes()
    data = fetch(item["url"])
    if hashlib.sha256(data).hexdigest() != item["sha256"]:
        raise SystemExit("%s: the SHA-256 does not match the pinned one" % item["url"])
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data)
    return data


def source_entries(definition, item, cache, fetch=download, platform=None):
    """[(name in the package, bytes)] of one source."""
    folder = Path(definition["_folder"])
    if item.get("file"):
        return [("files/" + item.get("as", item["file"]), (folder / item["file"]).read_bytes())]
    data = fetched(item, cache, fetch)
    into, strip = item.get("into", "files").strip("/"), item.get("strip", "")
    found = []
    if item.get("extract") == "tar":
        with tarfile.open(fileobj=io.BytesIO(data)) as archive:
            for member in archive.getmembers():
                if not member.isfile() or not member.name.startswith(strip):
                    continue
                name = member.name[len(strip):].lstrip("/")
                found.append(("%s/%s" % (into, name), archive.extractfile(member).read(), member.mode))
    elif item.get("extract") == "zip":
        with zipfile.ZipFile(io.BytesIO(data)) as archive:
            for info in archive.infolist():
                if info.is_dir() or not info.filename.startswith(strip):
                    continue
                found.append(("%s/%s" % (into, info.filename[len(strip):].lstrip("/")), archive.read(info), 0o755))
    else:
        found.append(("%s/%s" % (into, item.get("as") or item["url"].rsplit("/", 1)[-1]), data))
    return found


def python_entries(definition, platform, cache):
    """A `python` plugin's packages installed for the target into site-packages/ (pinned, no dependencies resolved)."""
    requirements = definition.get("python") or []
    if not requirements:
        return []
    with tempfile.TemporaryDirectory() as folder:
        command = [sys.executable, "-m", "pip", "install", "--quiet", "--disable-pip-version-check", "--no-deps", "--only-binary=:all:", "--target", folder,
                   "--python-version", PYTHON, "--implementation", "cp", "--cache-dir", str(Path(cache) / "pip")]
        for tag in PIP_TAGS[platform]:
            command += ["--platform", tag]
        subprocess.run(command + list(requirements), check=True)
        return [("site-packages/" + path.relative_to(folder).as_posix(), path.read_bytes(), path.stat().st_mode)
                for path in sorted(Path(folder).rglob("*")) if path.is_file() and "__pycache__" not in path.parts]


def package_entries(definition, platform, cache, fetch=download):
    folder = Path(definition["_folder"])
    entries = [("plugin.json", (folder / "plugin.json").read_bytes())]
    for name in ("strings.hu.json", (definition.get("licence") or {}).get("file")):
        if name and (folder / name).is_file():
            entries.append((name, (folder / name).read_bytes()))
    sources = definition.get("sources") or {}
    for item in (sources.get("any") or []) + ((sources.get(platform) or []) if platform != "any" else []):
        entries += source_entries(definition, item, cache, fetch, platform)
    if definition.get("python"):
        entries += python_entries(definition, platform, cache)
    return entries


def pack(entries):
    """Deterministic tar.gz of [(name, bytes[, mode])]."""
    import gzip
    raw = io.BytesIO()
    with tarfile.open(fileobj=raw, mode="w", format=tarfile.PAX_FORMAT) as archive:
        for entry in sorted(entries, key=lambda item: item[0]):
            name, data = entry[0], entry[1]
            mode = entry[2] if len(entry) > 2 else 0o644
            info = tarfile.TarInfo(name)
            info.size, info.mtime, info.mode = len(data), 0, 0o755 if mode & 0o111 else 0o644
            info.uid = info.gid = 0
            info.uname = info.gname = ""
            archive.addfile(info, io.BytesIO(data))
    return gzip.compress(raw.getvalue(), compresslevel=6, mtime=0)


def platforms_of(definition):
    sources = definition.get("sources") or {}
    named = [name for name in sources if name != "any"]
    if named or definition.get("python"):
        return [name for name in standard.PLATFORMS if name in named or (not named and definition.get("python"))]
    return ["any"]


def build(definition, dist, cache, wanted=None, fetch=download):
    """Packages one plugin -> {platform: {"sha256", "size"}}; writes them and its packages.json."""
    built = {}
    for platform in platforms_of(definition):
        if wanted and platform not in wanted and platform != "any":
            continue
        data = pack(package_entries(definition, platform, cache, fetch))
        sha = hashlib.sha256(data).hexdigest()
        target = Path(dist) / platform / "plugins" / ("%s-%s.tar.gz" % (definition["id"], sha[:16]))
        target.parent.mkdir(parents=True, exist_ok=True)
        for old in target.parent.glob("%s-*.tar.gz" % definition["id"]):
            if old != target:
                old.unlink()
        target.write_bytes(data)
        built[platform] = {"sha256": sha, "size": len(data)}
    packages = Path(definition["_folder"]) / "packages.json"
    known = json.loads(packages.read_text(encoding="utf-8")) if packages.is_file() else {}
    known.update(built)
    packages.write_text(json.dumps(dict(sorted(known.items())), indent=2) + "\n", encoding="utf-8")
    return built


def main():
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("ids", nargs="+")
    parser.add_argument("--platform", action="append", choices=standard.PLATFORMS)
    parser.add_argument("--root", default=str(ROOT / "plugins"))
    parser.add_argument("--dist", default=str(ROOT / "dist"))
    args = parser.parse_args()
    definitions = standard.load(args.root)
    for pid in args.ids:
        definition = definitions.get(pid)
        if definition is None:
            raise SystemExit("no plugin %s in %s" % (pid, args.root))
        problems = standard.check(definition, definitions)
        if problems:
            raise SystemExit("%s: %s" % (pid, "; ".join(problems)))
        for platform, item in build(definition, args.dist, Path(args.dist) / ".cache", args.platform).items():
            print("%s %s: %s (%.1f MB)" % (pid, platform, item["sha256"][:16], item["size"] / 2 ** 20))


if __name__ == "__main__":
    main()
