import sys
import tarfile
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

from boot.sample import updates
from boot.update import package
from controller import release_signature as sig
from server import controller_companion as companion
from server import controller_store as store
from tools import boot_env


class TrialBundles(unittest.TestCase):
    def test_trial(self):
        with tempfile.TemporaryDirectory() as tmp:
            work = Path(tmp)
            base = "1.2.3"
            entries = []
            for name, content in {"VERSION": base, "edge.py": "# trial\n", "controller/release_keys.json": "{}",
                                  "boot/update/machine.py": "\nLIMIT_SECONDS = 600\n"}.items():
                path = work / name
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_bytes(content.encode())
                entries.append(("app/" + name, path))
            payload = work / "payload.tar.gz"
            size = package.pack(payload, entries)
            original = payload.read_bytes()
            (work / "payload.json").write_text(package.statement(base, "3.13", payload, size))
            out = work / "updates"
            updates.generate(work, out)
            self.assertEqual(original, payload.read_bytes())
            keys = sig.load_keys(out / "release_keys.json")
            for name, version in {"base": base, **updates.VERSIONS}.items():
                source = out / f"perecix-controller-{version}"
                self.assertEqual(set(companion.verify(source, keys, version)), set(store.LIMITS))
                with self.assertRaises(sig.Refused):
                    store.admit(source, work, keys, "2.0.0")
                store.admit(source, work, keys, version)
                store.lookup(work, keys, version)
                if name != "base":
                    with (out / f"{name}.update").open("rb") as stream:
                        found = package.check(package.read_head(stream), keys, base)
                        self.assertEqual(found["version"], version)
                        package.take_payload(stream, found, work / "candidate")
                with tarfile.open(source / companion.APP) as app, tarfile.open(
                        payload if name == "base" else work / "candidate") as home:
                    for member in app.getnames():
                        if name == "base" and member == sig.KEYS_IN_APP:
                            continue  # The clone alone gets the disposable public key.
                        self.assertEqual(app.extractfile(member).read(), home.extractfile(member).read())
                    self.assertEqual(app.extractfile(sig.KEYS_IN_APP).read(), (out / "release_keys.json").read_bytes())
                for runtime in companion.RUNTIMES.values():
                    with tarfile.open(source / runtime) as archive:
                        self.assertEqual(archive.getnames(), ["TEST-ONLY"])

    def test_update_cli(self):
        job = Mock(cid="a" * 64, docker=["docker"])
        cut = job.cuts.return_value
        cut.stdout.readline.return_value = "ready"
        cut.wait.return_value = cut.returncode = 0
        cut.communicate.return_value = ("", "")
        checks = []

        def guest(*args, **kwargs):
            script = args[-1]
            if "trial_controllers.sh" in script:
                checks.append(script)
                return Mock(stdout="verified")
            return Mock(stdout='{"version": "900.0.0", "controller": true}{"needed": false}'
                        '"result": {"state": "updated", "version": "900.0.0"'
                        '"result": {"state": "went_back", "version": "900.0.1"'
                        '"result": {"state": "went_back", "version": "900.0.2"')

        with (patch.object(sys, "argv", ["boot_env", "update", "--trial-id", "a" * 32, "--manifest", "fixture"]),
              patch("tools.update_trial.Trial", return_value=job), patch.object(boot_env, "docker", side_effect=guest)):
            self.assertEqual(boot_env.main(), 0)
        self.assertEqual(checks, [f"sh /opt/trial_controllers.sh check 900.0.0 {v} && echo verified"
                                  for v in updates.VERSIONS.values()])
        job.clean.assert_called_once()
