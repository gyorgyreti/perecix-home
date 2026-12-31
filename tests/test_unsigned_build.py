"""No daemon, downloads or signing keys."""

import json
import os
import shutil
import subprocess
import sys
import tarfile
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from boot.update import package
from tools import boot_env, controller_packages


class UnsignedBuild(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        (self.root / "VERSION").write_text("1.2.3")

    def test_controller_parts(self):
        (self.root / "edge.py").write_bytes(b"app")
        (self.root / "requirements-controller.txt").write_bytes(b"pins")
        for target in controller_packages.TARGETS:
            dist = self.root / "dist" / target
            (dist / "wheels").mkdir(parents=True)
            (dist / "wheels" / "test.whl").write_bytes(b"wheel")
            (dist / "python.tar.gz").write_bytes(target.encode())
        with patch.object(controller_packages, "CONTROLLER_FILES", ("edge.py",)):
            controller_packages.export(self.root)
        out = self.root / "data/controller"
        with tarfile.open(out / "app.tar.gz") as app:
            self.assertEqual(app.getnames(), ["app/VERSION", "app/edge.py"])
        for target in ("macos-arm64", "macos-x64", "windows-x64"):
            with tarfile.open(out / target / "runtime.tar.gz") as runtime:
                self.assertEqual(runtime.getnames(), ["python.tar.gz", "requirements-controller.txt", "wheels/test.whl"])
                self.assertEqual(runtime.extractfile("python.tar.gz").read(), target.encode())

    def test_pinned_image_cli(self):
        image = "sha256:" + "a" * 64
        tag = ":deploy-" + "b" * 32
        row = dict(Id=image, Os="linux", Architecture="arm64", RepoTags=["perecix-boot/workshop" + tag])
        archive = self.root / "payload.tar.gz"
        archive.write_bytes(b"fixture")
        (self.root / "payload.json").write_text(package.statement("1.2.3", "3.13", archive, 42))
        with (patch.object(boot_env, "STATE", self.root), patch.object(boot_env, "ROOT", self.root),
              patch.dict(os.environ, PERECIX_BOOT_TAG=tag), patch.object(subprocess, "run") as run,
              patch.object(subprocess, "check_output") as inspect,
              patch.object(sys, "argv", ["boot_env", "image", "--reuse-payload"])):
            os.environ.pop("HOME_WORKSHOP_ID", None)
            for bad in (None, "", image.upper(), image + "\n", image[:-1]):
                if bad is not None:
                    os.environ["HOME_WORKSHOP_ID"] = bad
                with self.assertRaises(ValueError):
                    boot_env.main()
            inspect.assert_not_called()
            os.environ["HOME_WORKSHOP_ID"] = image
            for change in (dict(Id="sha256:" + "c" * 64), dict(RepoTags=["stale"]), dict(Architecture="amd64"), dict(Os="windows")):
                inspect.return_value = json.dumps([row | change]).encode()
                with self.assertRaises(ValueError):
                    boot_env.main()
            run.assert_not_called()
            inspect.return_value = json.dumps([row]).encode()
            self.assertEqual(boot_env.main(), 0)
            with patch.object(sys, "argv", ["boot_env", "payload"]), patch.object(boot_env, "app_files", return_value=[]):
                self.assertEqual(boot_env.main(), 0)
            for call in inspect.call_args_list:
                self.assertEqual(call.args[0], ["docker", "image", "inspect", image])
            volume = "perecix-boot-work-" + tag[1:]
            self.assertEqual(run.call_args_list[0].args[0], ["docker", "volume", "inspect", volume])
            self.assertEqual(run.call_count, 7)
            for call in run.call_args_list[1:]:
                cmd = call.args[0]
                self.assertEqual(cmd[:2], ["docker", "run"])
                self.assertIn("--pull=never", cmd)
                self.assertEqual(cmd[-4], image)
                self.assertIn(volume + ":/work", cmd)

    def test_image_cli(self):
        archive = self.root / "payload.tar.gz"
        archive.write_bytes(b"fixture")
        (self.root / "payload.json").write_text(package.statement("1.2.3", "3.13", archive, 42))
        with (patch.object(boot_env, "STATE", self.root), patch.object(boot_env, "ROOT", self.root),
              patch.dict(os.environ, PERECIX_BOOT_TAG=":fixture"), patch.object(boot_env, "payload") as build,
              patch.object(boot_env, "docker") as docker, patch.object(sys, "argv", ["boot_env", "image", "--reuse-payload"])):
            self.assertEqual(boot_env.main(), 0)
            build.assert_not_called()
            self.assertEqual(docker.call_args_list[0].args, ("volume", "inspect", boot_env.WORK))
            runs = [call.args for call in docker.call_args_list if call.args[0] == "run"]
            self.assertEqual(len(runs), 4)
            self.assertTrue(all(boot_env.WORK + ":/work" in run and boot_env.WORKSHOP in run for run in runs))
            self.assertEqual(runs[0][-1], boot_env.VERIFY_PAYLOAD)
            self.assertIn("UNPACKED=42", runs[0])
            self.assertIn("--privileged", runs[2])
            self.assertTrue(runs[2][-1].startswith(boot_env.VERIFY_PAYLOAD))
            archive.write_bytes(b"corrupt")
            docker.reset_mock()
            with self.assertRaises(ValueError):
                boot_env.main()
            docker.assert_not_called()

    @unittest.skipUnless(shutil.which("sh") and shutil.which("cmp"), "requires POSIX shell and cmp")
    def test_volume_bytes(self):
        verified = self.root / "verified"
        verified.mkdir()
        for name in ("payload.tar.gz", "payload.json"):
            (verified / name).write_bytes(b"fixture")
            (self.root / name).write_bytes(b"fixture")
        (self.root / "payload.unpacked").write_bytes(b"42")

        def verify():
            return subprocess.run(["sh", "-euc", boot_env.VERIFY_PAYLOAD.replace("/verified/", "verified/")],
                                  cwd=self.root, env=dict(os.environ, UNPACKED="42"), capture_output=True).returncode

        self.assertEqual(verify(), 0)
        for name in ("payload.tar.gz", "payload.json", "payload.unpacked"):
            path = self.root / name
            original = path.read_bytes()
            path.write_bytes(b"changed")
            self.assertNotEqual(verify(), 0)
            path.write_bytes(original)
