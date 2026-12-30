import fnmatch
import json
import runpy
import unittest
from pathlib import Path

GITHUB = Path(__file__).resolve().parents[1] / ".github"
verify = runpy.run_path(str(GITHUB / "verify_source.py"))["verify"]


class SourceWorkflow(unittest.TestCase):
    def test_identity(self):
        run, step, sha = "a" * 32, "b" * 32, "c" * 40
        for job in ("python311", "python313", "windows", "api"):
            inputs = dict(step=job, run_id=run, step_id=step, sha=sha, version="1.2.3")
            env = dict(
                GITHUB_REF=f"refs/heads/deploy-home-source/{run}/{job}/{step}/{sha}",
                GITHUB_REPOSITORY="gyorgyreti/perecix-home",
                GITHUB_SHA=sha,
                GITHUB_EVENT_NAME="workflow_dispatch",
                SOURCE_INPUTS=json.dumps(inputs),
            )
            verify(job, env, sha, "1.2.3")
            for key in env.keys() - {"SOURCE_INPUTS"}:
                with self.subTest(key=key), self.assertRaises(SystemExit):
                    verify(job, {**env, key: "wrong"}, sha, "1.2.3")
            for key, value in inputs.items():
                with self.subTest(key=key), self.assertRaises(SystemExit):
                    changed = json.dumps({**inputs, key: "d" * len(value)})
                    verify(job, dict(env, SOURCE_INPUTS=changed), sha, "1.2.3")
            with self.assertRaises(SystemExit):
                verify(job, env, "f" * 40, "1.2.3")

    def test_ci_triggers(self):
        ci = (GITHUB / "workflows/ci.yml").read_text(encoding="utf-8")
        triggers = ci.split("\non:\n")[1].split("\n\n")[0]
        self.assertEqual(triggers, """  push:
    branches-ignore:
      - 'deploy-home-source/**'
    tags:
      - '**'
  pull_request:
  workflow_dispatch:""")
        branch, tag = triggers.split("'")[1::2]
        for name in ("main", "feature/x", "deploy-home-source-other/x", "deploy-home-source"):
            self.assertFalse(fnmatch.fnmatchcase(name, branch))
        self.assertTrue(fnmatch.fnmatchcase("deploy-home-source/run/api/id/sha", branch))
        for name in ("v1", "release/v1", "deploy-home-source/v1"):
            self.assertTrue(fnmatch.fnmatchcase(name, tag))

    def test_ci_parity(self):
        ci = (GITHUB / "workflows/ci.yml").read_text(encoding="utf-8")
        source = (GITHUB / "workflows/source.yml").read_text(encoding="utf-8")
        for job, original in (("python311", "python"), ("python313", "python"), ("windows", "windows"), ("api", "web")):
            baseline = ci.split(f"\n  {original}:\n")[1].split("\n\n")[0]
            actual = source.split(f"\n  {job}:\n")[1].split("\n\n")[0]
            self.assertIn(f"&& inputs.step == '{job}'", actual)
            self.assertIn("runs-on: " + baseline.split("runs-on: ")[1].splitlines()[0], actual)
            expected = baseline.split("      - uses: actions/checkout@v4\n")[1]
            if original == "python":
                expected = expected.replace("${{ matrix.python }}", f'"3.{job[-2:]}"')
            self.assertEqual(actual.split(f"verify_source.py {job}\n")[1].rstrip(), expected.rstrip())
