"""Fixture-only tests. Never contact a daemon, device, or development server."""

import hashlib
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

from tests import e2e_devtool as ui
from tools import boot_env
from tools import update_trial as trial


class Isolation(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.key = "a" * 32
        self.boot = self.root / "data/boot"
        self.boot.mkdir(parents=True)
        self.manifest = self.boot / "trial.json"
        files = {}
        for name in ("payload.tar.gz", "payload.json", "perecix-home.img"):
            (self.boot / name).write_bytes(b"fixture")
            files[name] = dict(size=7, sha256=hashlib.sha256(b"fixture").hexdigest())
        self.manifest.write_text(json.dumps(files))

    def test_guest_required_at_cli(self):
        with (patch.object(sys, "argv", ["boot_env", "update", "--trial-id", self.key,
                                         "--manifest", str(self.manifest)]),
              patch.object(trial.platform, "system", return_value="Darwin"),
              patch.object(subprocess, "run") as run, self.assertRaises(ValueError)):
            boot_env.main()
        run.assert_not_called()

    def test_failed_cut_stops_and_cleans(self):
        job = Mock(cid="a" * 64, docker=["docker"])
        job.cuts.return_value.stdout.readline.return_value = "ready"
        job.cuts.return_value.wait.return_value = 1
        with (patch.object(boot_env, "docker", return_value=Mock(stdout='"controller": true')),
              self.assertRaisesRegex(SystemExit, "Power cut failed")):
            boot_env.run_trial(job)
        job.cuts.assert_called_once()
        job.clean.assert_called_once()

    def test_scope(self):
        for bad in ("", "a" * 31, self.key + "\n", "../work", "G" * 32):
            with self.assertRaises(ValueError):
                trial.trial_name(bad)
        self.assertNotEqual(trial.trial_name(self.key), trial.trial_name("b" * 32))
        trial.verify_inputs(self.boot, self.manifest)
        (self.boot / "perecix-home.img").write_bytes(b"changed")
        with self.assertRaises(ValueError):
            trial.verify_inputs(self.boot, self.manifest)

    def test_update_requires_guest_pin(self):
        with (patch.object(trial, "guest"), patch.object(boot_env, "ROOT", self.root),
              patch.object(sys, "argv", ["boot_env", "update", "--trial-id", self.key, "--manifest", str(self.manifest)]),
              patch.dict(os.environ, PERECIX_BOOT_TAG=":deploy-" + self.key),
              patch.object(subprocess, "check_output") as inspect, patch.object(trial, "scratch") as scratch):
            os.environ.pop("HOME_WORKSHOP_ID", None)
            with self.assertRaises(ValueError):
                boot_env.main()
            inspect.assert_not_called()
            os.environ["HOME_WORKSHOP_ID"] = "sha256:" + "1" * 64
            inspect.return_value = b"[]"
            with self.assertRaises(ValueError):
                boot_env.main()
            scratch.assert_not_called()

    def test_cleanup(self):
        image = "sha256:" + "1" * 64
        tag = ":deploy-" + self.key
        metadata = json.dumps([dict(Id=image, RepoTags=["perecix-boot/workshop" + tag],
                                    Os="linux", Architecture="arm64")]).encode()
        with (patch.object(trial, "guest"), patch.object(trial, "scratch", return_value=self.root / "private"),
              patch.object(shutil, "disk_usage", return_value=Mock(free=33 << 30)),
              patch.dict(os.environ, PERECIX_BOOT_TAG=tag, HOME_WORKSHOP_ID=image),
              patch.object(subprocess, "check_output", side_effect=[metadata, "f" * 64]) as start,
              patch.object(subprocess, "run") as run):
            with (patch.object(boot_env, "ROOT", self.root), patch.object(boot_env, "run_trial", return_value=True) as execute,
                  patch.object(sys, "argv", ["boot_env", "update", "--trial-id", self.key, "--manifest", str(self.manifest)])):
                self.assertEqual(boot_env.main(), 0)
            job = execute.call_args.args[0]
            self.assertEqual(start.call_args.args[0], [*job.docker, "image", "inspect", image])
            job.clean()
            run.assert_not_called()
            job.start()
            self.assertIn(trial.trial_name(self.key), start.call_args.args[0])
            self.assertIn("--pull=never", start.call_args.args[0])
            with patch.object(subprocess, "Popen") as child:
                child.return_value.poll.return_value = 0
                job.cuts("take", options=())
            job.clean()
            for cmd in (start.call_args.args[0], child.call_args.args[0], run.call_args.args[0]):
                self.assertEqual(cmd[cmd.index("sh") - 1], image)
                self.assertIn("--pull=never", cmd)
            self.assertEqual(run.call_args_list[0].args[0][-3:], ["rm", "-f", "f" * 64])
            self.assertTrue(run.call_args.args[0][-1].endswith("update_clean.sh"))
            job.work.rename(self.root / "old")
            job.work.mkdir()
            with self.assertRaises(ValueError):
                job.command("update_clean.sh")

    def test_devtool_entry(self):
        with (patch.object(sys, "argv", ["e2e_devtool", "--headless", "--isolated"]),
              patch.object(ui, "start_server") as legacy, patch.object(ui, "isolated_server") as private,
              patch.object(ui, "stop_child") as stop, patch.object(ui, "repository_drivers", return_value=[]),
              patch.object(ui, "sync_playwright", side_effect=RuntimeError("fixture")),
              self.assertRaisesRegex(RuntimeError, "fixture")):
            ui.main()
        legacy.assert_not_called()
        stop.assert_called_once_with(private.return_value)

    def test_private_vite(self):
        child = Mock()
        child.poll.return_value = None

        def spawn(command, **kwargs):
            self.assertNotEqual(command[2], "5180")
            Path(command[3]).touch()
            return child

        with (patch.object(ui, "URL", ui.URL), patch.object(ui, "port_open") as probe,
              patch.object(subprocess, "Popen", side_effect=spawn)):
            ui.stop_child(ui.isolated_server())
            probe.assert_not_called()
            child.terminate.assert_called_once()
            child.wait.assert_called_once()
            child.poll.return_value = 1
            with self.assertRaises(SystemExit):
                ui.isolated_server()
            child.terminate.assert_called_once()

    @unittest.skipUnless(shutil.which("sh"), "POSIX shell")
    def test_loop_ownership(self):
        scope = (boot_env.BOOT / "sample/update_scope.sh").read_text()
        script = """
stat() { echo 7; }
losetup() {
  case "$1" in
    -j) echo "$MATCH";;
    -n) echo "$INODE";;
    -d) echo detached;;
    *) exit 2;;
  esac
}
rm() { :; }
""" + scope.replace("cd /work", ":") + '\ndetach "trial"'
        (self.root / "trial").touch()
        (self.root / "trial.loop").write_text("/dev/loop7")
        for match, inode, allowed in [("/dev/loop7", "7", True), ("/dev/loop8", "7", False), ("/dev/loop7", "8", False)]:
            env = dict(os.environ, TRIAL_ID=self.key, WORK_ID="7", MATCH=match, INODE=inode)
            result = subprocess.run(["sh", "-ec", script], cwd=self.root, env=env, capture_output=True)
            self.assertEqual(result.returncode == 0, allowed, result.stderr)
            self.assertEqual(b"detached" in result.stdout, allowed)
