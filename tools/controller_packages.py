"""Export unsigned installer parts using the same entries as the update server."""

from pathlib import Path

from devtool.python.build_runtime import TARGETS
from server.pairing import CONTROLLER_FILES
from server.updates import Releases


def export(root):
    releases = Releases(root, CONTROLLER_FILES)
    out = root / "data" / "controller"
    out.mkdir(parents=True)
    (out / "app.tar.gz").write_bytes(releases.app()["data"])
    for platform in TARGETS:
        releases = Releases(root, CONTROLLER_FILES)
        if not releases.ready(platform) or len(releases.runtime_entries(platform)) < 3:
            raise ValueError("Missing runtime files for " + platform)
        folder = out / platform
        folder.mkdir()
        (folder / "runtime.tar.gz").write_bytes(releases.runtime(platform)["data"])


if __name__ == "__main__":
    export(Path(__file__).resolve().parents[1])
