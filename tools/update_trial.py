"""Synthetic rollback in a single-use ARM64 Linux VM. The provider destroys the VM on every exit."""

import hashlib
import json
import os
import platform
import re
import shutil
import stat
import subprocess
from pathlib import Path


def require(ok):
    if not ok:
        raise ValueError("Unsafe update trial")


def trial_name(key):
    require(re.fullmatch("[0-9a-f]{32}", key))
    return "perecix-update-" + key


def guest(key):
    require(platform.system() == "Linux" and platform.machine() == "aarch64")
    marker = Path("/run/perecix-disposable")
    info = marker.lstat()
    require(stat.S_ISREG(info.st_mode) and info.st_uid == 0 and not info.st_mode & 0o022)
    boot = Path("/proc/sys/kernel/random/boot_id").read_text().strip()
    require(marker.read_text().strip() == f"{boot} {key}")
    require(not Path("/.dockerenv").exists() and os.geteuid() == 0)


def verify_inputs(folder, manifest):
    files = json.loads(manifest.read_text())
    require(set(files) == {"perecix-home.img", "payload.tar.gz", "payload.json"})
    for name, item in files.items():
        path = folder / name
        info = path.lstat()
        require(stat.S_ISREG(info.st_mode) and info.st_size == item["size"] > 0)
        with path.open("rb") as stream:
            require(hashlib.file_digest(stream, "sha256").hexdigest() == item["sha256"])
    require(files["perecix-home.img"]["size"] <= 7 << 30)


def scratch(name):
    return Path("/var/tmp") / name


class Trial:
    def __init__(self, key, manifest, root):
        self.name = trial_name(key)
        guest(key)
        tag = os.environ.get("PERECIX_BOOT_TAG", "")
        require(re.fullmatch(":deploy-[0-9a-f]{32}", tag))
        inputs = root / "data/boot"
        verify_inputs(inputs, manifest)
        self.work = scratch(self.name)
        # 7 GiB disk, at most twelve 1500 MiB snapshots and scratch space.
        require(shutil.disk_usage(self.work.parent).free >= 32 << 30)
        self.work.mkdir(mode=0o700)
        info = self.work.stat()
        self.identity = (info.st_dev, info.st_ino)
        self.cid = None
        self.children = []
        self.docker = ["docker", "--host", "unix:///var/run/docker.sock"]
        self.options = ["--pull=never", "--network", "none", "--privileged",
                        "--mount", f"type=bind,src={self.work},dst=/work",
                        "--mount", f"type=bind,src={root},dst=/src,readonly",
                        "-e", "TRIAL_ID=" + key, "-e", f"WORK_ID={info.st_dev}:{info.st_ino}"]
        self.image = "perecix-boot/workshop" + tag

    def command(self, script, *options):
        info = self.work.lstat()
        require(stat.S_ISDIR(info.st_mode) and (info.st_dev, info.st_ino) == self.identity)
        return [*self.docker, "run", "--rm", *self.options, *options, self.image, "sh", "/src/boot/sample/" + script]

    def start(self):
        cmd = self.command("update.sh", "-d", "--cgroupns", "private", "--name", self.name)
        cid = subprocess.check_output(cmd, text=True).strip()
        require(re.fullmatch("[0-9a-f]{64}", cid))
        self.cid = cid

    def cuts(self, what, *args, options):
        cmd = self.command("update_cuts.sh", "--name", f"{self.name}-cuts-{len(self.children)}", *options)
        child = subprocess.Popen([*cmd, what, *map(str, args)], stdout=subprocess.PIPE,
                                 stderr=subprocess.STDOUT, text=True)
        self.children.append(child)
        return child

    def clean(self):
        if not self.cid:
            return
        # A failed helper may still hold a snapshot. Leave it to VM disposal.
        if any(child.poll() is None for child in self.children):
            raise RuntimeError("Active snapshot helper, discard guest")
        subprocess.run([*self.docker, "rm", "-f", self.cid], check=True)
        subprocess.run(self.command("update_clean.sh", "--name", self.name + "-clean"), check=True)
