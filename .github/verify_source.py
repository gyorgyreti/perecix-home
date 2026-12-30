"""Check the dispatch against the actual Actions checkout before installing dependencies."""

import json
import os
import re
import subprocess
import sys
from pathlib import Path


def verify(job, env, head, version):
    data = json.loads(env["SOURCE_INPUTS"])
    run, step = data["run_id"], data["step_id"]
    if not (
        job in ("python311", "python313", "windows", "api")
        and data["step"] == job
        and re.fullmatch("[0-9a-f]{32}", run)
        and re.fullmatch("[0-9a-f]{32}", step)
        and re.fullmatch("[0-9a-f]{40}", head)
        and head == env["GITHUB_SHA"] == data["sha"]
        and version == data["version"]
        and env["GITHUB_EVENT_NAME"] == "workflow_dispatch"
        and env["GITHUB_REPOSITORY"] == "gyorgyreti/perecix-home"
        and env["GITHUB_REF"] == f"refs/heads/deploy-home-source/{run}/{job}/{step}/{head}"
    ):
        raise SystemExit("Source check identity mismatch")


if __name__ == "__main__":
    verify(
        sys.argv[1],
        os.environ,
        subprocess.check_output(["git", "rev-parse", "HEAD"], text=True).strip(),
        Path("VERSION").read_text(encoding="utf-8").strip(),
    )
