"""The boot drive's page (boot/drive/page): what is on the machine, the switch, the backups. It runs on the machine that was
started from the drive, on the home network, and has no accounts.

The drive has a code of its own: made on the first phone that ever opens the page, written on the drive by its user, and
asked for at every start. The phone that gave it last holds the drive. Whoever has lost it puts a folder named
perecix-new-code on the drive's small partition with a computer. The commands come sealed (boot/wifi/server.py), numbered, so
what is heard on the network cannot be read or sent again; the backups' recovery codes too are made on the phone.

    python -m boot.drive.server <the drive's folder> [--disk /dev/...]
"""

import argparse
import base64
import hashlib
import hmac
import ipaddress
import json
import os
import shutil
import subprocess
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from boot.drive import backup, disk, switch
from boot.wifi import radio
from boot.wifi.server import Sealing

PAGE = Path(__file__).resolve().parent / "page" / "dist" / "index.html"
MODEL = Path("/proc/device-tree/model")
MAX_BODY = 8192
FIRMWARE, NEW_CODE = Path("/boot/firmware"), "perecix-new-code"  # the partition that every computer can open
CODE_LENGTH, WRONG_CODE_SECONDS = 8, 2  # 40 bits, and a guess every two seconds
HOME_NAMES = (".local", ".lan", ".home", ".home.arpa", ".internal", ".localdomain")  # endings nobody can have on the internet


def at_home(host):
    """Whether the browser asked by an address or a name of the home network. A web page of somebody else can lead its own
    name to this address, and would then be let in as this page is (DNS rebinding)."""
    host = (host or "").strip().lower()
    name = host[1:].partition("]")[0] if host.startswith("[") else host.partition(":")[0].rstrip(".")
    try:
        return bool(ipaddress.ip_address(name))
    except ValueError:
        return bool(name) and ("." not in name or name.endswith(HOME_NAMES))


def switch_off():
    """The drive goes on to other homes, so it does not take this one's Wi-Fi password with it."""
    subprocess.run(["nmcli", "connection", "delete", radio.HOME], check=False, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    subprocess.run(["systemctl", "poweroff"], check=False)


def forget_code(folder, firmware=FIRMWARE):
    """A new code when the drive's owner asked for it on a computer. Who holds the drive in the hand may do anything with it."""
    for asked in [path for path in firmware.glob("*") if path.name.lower().startswith(NEW_CODE)]:
        shutil.rmtree(asked) if asked.is_dir() else asked.unlink()  # first, or every start would forget the code
        (Path(folder) / "page-code.json").unlink(missing_ok=True)
        disk.sync_folder(folder)


def machine_disks(listing, root):
    """`lsblk -J -b -o PATH,TYPE,SIZE,MODEL,SERIAL,RO` -> the disks a system can be on; never the one this drive runs from."""
    found = []
    for item in json.loads(listing)["blockdevices"]:
        if item["type"] == "disk" and item["path"] != root and not item["ro"] and int(item["size"] or 0) >= 4 << 30 \
                and not item["path"].startswith(("/dev/loop", "/dev/ram", "/dev/zram")) and "boot" not in item["path"]:
            found.append({"path": item["path"], "size": int(item["size"]), "model": (item.get("model") or "").strip()[:60],
                          "serial": (item.get("serial") or "").strip()[:60]})
    return found


def find_disks():
    source = disk.run("findmnt", "-n", "-o", "SOURCE", "/").strip()
    root = "/dev/" + (disk.run("lsblk", "-n", "-o", "PKNAME", source).split() or [""])[0]
    if root == "/dev/":
        raise OSError("this drive's own disk was not found")  # then no disk may be written
    return machine_disks(disk.run("lsblk", "-J", "-b", "-o", "PATH,TYPE,SIZE,MODEL,SERIAL,RO"), root)


def image_for(folder, system, model):
    """The system's image on the drive that this machine starts from, or None."""
    if system == "ph":
        names = ["ph"]
    else:
        names = ["ha-rpi5"] if "Raspberry Pi 5" in model else ["ha-rpi4"] if "Raspberry Pi 4" in model else ["ha"]
    return next((path for name in names for ending in (".img.xz", ".img") if (path := Path(folder) / "images" / (name + ending)).is_file()), None)


class Desk:
    """One phone's work with one drive. A job runs on its own thread; the page asks how it goes."""

    def __init__(self, folder, disks=find_disks, model=None, power=switch_off, log=print):
        self.folder, self.disks, self.power, self.log = Path(folder), disks, power, log
        self.model = model if model is not None else MODEL.read_text(errors="replace").strip("\0\n") if MODEL.exists() else ""
        self.sealing, self.lock = Sealing(), threading.Lock()
        self.holder, self.last, self.chosen, self.job, self.seen = None, {}, None, None, None
        self.code_file, self.wait_until = self.folder / "page-code.json", 0

    # ---- the phone that holds it
    def command(self, sealed):
        """A sealed command -> its message; PermissionError when this phone does not hold the drive."""
        message = self.sealing.open(sealed)
        token, number = message.get("token"), message.get("number")
        if not isinstance(token, str) or not 20 <= len(token) <= 100 or type(number) is not int:
            raise ValueError("token")
        with self.lock:
            if number <= self.last.get(token, 0):
                raise ValueError("sent again")
            if self.holder is None or not hmac.compare_digest(self.holder.encode(), token.encode()):
                if message.get("action") != "hello":
                    raise PermissionError
                self._check_code(message)
                self.holder = token
            self.last[token] = number
        return message

    def _check_code(self, message):
        """The drive's own code, or its first one ever; ValueError when it is not that."""
        code = message.get("drive_code")
        if not isinstance(code, str) or len(backup.plain_code(code)) != CODE_LENGTH:
            raise ValueError("drive_code")
        if not self.code_file.exists():
            if message.get("new") is not True:
                raise ValueError("drive_code")
            salt = os.urandom(16)
            temporary = self.code_file.with_name("page-code.new")
            with open(temporary, "w", encoding="utf-8") as file:
                os.chmod(temporary, 0o600)
                json.dump({"salt": salt.hex(), "key": backup.stretched(code, salt).hex()}, file)
                file.flush()
                os.fsync(file.fileno())
            temporary.replace(self.code_file)
            disk.sync_folder(self.folder)
            return
        if time.monotonic() < self.wait_until:
            raise ValueError("slow")
        kept = json.loads(self.code_file.read_text(encoding="utf-8"))
        if not hmac.compare_digest(backup.stretched(code, bytes.fromhex(kept["salt"])), bytes.fromhex(kept["key"])):
            self.wait_until = time.monotonic() + WRONG_CODE_SECONDS
            raise ValueError("drive_code")

    def may_see(self, mark):
        """The mark that the page sends with its questions: made from the token, so hearing it allows no command."""
        return self.holder is not None and isinstance(mark, str) and hmac.compare_digest(mark.encode(), self.mark().encode())

    def mark(self):
        return hashlib.sha256(b"perecix drive mark " + self.holder.encode()).hexdigest()

    # ---- what it tells
    def drive(self):
        found = self.disks()
        paths = [item["path"] for item in found]
        path = self.chosen if self.chosen in paths else paths[0] if len(paths) == 1 else None
        return found, switch.Drive(self.folder, path) if path else None

    def state(self):
        with self.lock:
            job = dict(self.job) if self.job else None
        if job and job["running"]:
            return {"job": job}  # the disk is being worked on
        found, drive = self.drive()
        if self.seen is None or self.seen["disks"] != found:  # a card may be put in while the drive runs
            here = None
            if drive:
                try:
                    here = {"disk": drive.disk, **drive.look()}
                except (OSError, ValueError, KeyError) as problem:
                    self.log("the disk could not be read: %s" % problem)
                    here = {"disk": drive.disk, "system": "other", "version": None, "backups": drive.list(), "unfinished": None,
                            "goes": {"rooms": [], "devices": [], "left": [], "rules": {"moves": [], "left": []}}, "disk_size": disk.size_of(drive.disk)}
            self.seen = {"disks": found, "machine": here, "model": self.model,
                         "images": [system for system in switch.NAMES if image_for(self.folder, system, self.model)]}
        return {"job": job, **self.seen}

    # ---- what it does
    def do(self, message):
        action = message.get("action")
        if action == "hello":
            return
        with self.lock:
            if self.job and self.job["running"]:
                raise ValueError("busy")
            if action == "forget":  # the end of a job was read
                self.job = None
                return
        if action == "choose":
            if message.get("disk") not in [item["path"] for item in self.disks()]:
                raise ValueError("disk")
            self.chosen, self.seen = message["disk"], None
            return
        if action == "off":
            threading.Timer(1, self.power).start()
            return
        work = {"switch": self._switch, "save": self._save, "restore": self._restore}.get(action)
        code = message.get("code")
        if work is None:
            raise ValueError("action")
        if code is not None and (not isinstance(code, str) or len(backup.plain_code(code)) != backup.CODE_GROUPS * backup.CODE_GROUP):
            raise ValueError("wrong_code")
        found, drive = self.drive()
        if drive is None:
            raise ValueError("disk")
        # What it will do was said on the page about this disk with this system: anything else there now is refused.
        seen = self.seen
        if (seen and seen["disks"] != found) or disk.system_on(drive.disk)["system"] != message.get("found"):
            self.seen = None
            raise ValueError("changed")
        with self.lock:
            if self.job and self.job["running"]:
                raise ValueError("busy")
            self.job = {"action": action, "running": True, "step": "start", "share": 0, "error": None, "since": time.time()}
        threading.Thread(target=self._run, args=(work, drive, message), daemon=True).start()

    def _run(self, work, drive, message):
        error = None
        try:
            work(drive, message)
        except (switch.CannotSwitch, backup.BadBackup) as reason:
            error = str(reason)
        except Exception as problem:  # whatever it was, the page has to tell the end
            self.log("%s failed: %s: %s" % (message["action"], type(problem).__name__, problem))
            error = "failed"
        # Whether the machine still has a whole system on it: the page says something else for the two.
        try:
            touched = drive.cut() is not None
        except OSError:
            touched = True
        if drive.not_given:
            self.log("the devices did not get into the new system: %s" % drive.not_given)
        self.seen = None
        with self.lock:
            self.job.update(running=False, error=error, touched=touched, given=drive.not_given is None)
        self.log("%s: %s" % (message["action"], error or "done"))

    def _progress(self, step):
        def told(done, whole):
            with self.lock:
                self.job.update(step=step, share=done / whole if whole else None)
        told(0, 1)
        return told

    def _save(self, drive, message):
        if not message.get("code"):
            raise backup.BadBackup("wrong_code")
        drive.save(message["code"], self._progress("saving"))

    def _switch(self, drive, message):
        system = message.get("system")
        image = image_for(self.folder, system, self.model) if system in switch.NAMES else None
        if image is None:
            raise switch.CannotSwitch("no_image")
        here = disk.system_on(drive.disk)["system"]
        if here == system:
            raise switch.CannotSwitch("same_system")
        if here in switch.NAMES:
            self._save(drive, message)
        drive.change(image, system, self._progress("writing"))

    def _restore(self, drive, message):
        drive.restore(message.get("file"), message.get("code") or "", message.get("bring") is not False, self._progress("restoring"))


def serve(desk, bind=("0.0.0.0", 80), page=PAGE):
    html = page.read_bytes()

    class Handler(BaseHTTPRequestHandler):
        timeout = 15

        def log_message(self, *args):
            pass

        def answer(self, status, body, kind="application/json"):
            body = body if isinstance(body, bytes) else json.dumps(body).encode()
            self.send_response(status)
            for name, value in {"Content-Type": kind, "Content-Length": str(len(body)), "Cache-Control": "no-store", "X-Frame-Options": "DENY",
                                "X-Content-Type-Options": "nosniff", "Connection": "close"}.items():
                self.send_header(name, value)
            self.end_headers()
            self.wfile.write(body)
            self.close_connection = True

        def do_GET(self):
            if not at_home(self.headers.get("Host")):
                return self.answer(403, {"error": "host"})
            if self.path == "/":
                return self.answer(200, html, "text/html; charset=utf-8")
            if self.path == "/api/key":
                return self.answer(200, {"key": base64.b64encode(desk.sealing.public).decode(), "new": not desk.code_file.exists()})
            if self.path == "/api/state":
                return self.answer(200, desk.state()) if desk.may_see(self.headers.get("X-Perecix-Mark")) else self.answer(403, {"error": "code"})
            return self.answer(404, {"error": "unknown"})

        def do_POST(self):
            if not at_home(self.headers.get("Host")):
                return self.answer(403, {"error": "host"})
            try:
                length = int(self.headers.get("Content-Length") or 0)
                if self.path != "/api/do" or not 0 < length <= MAX_BODY or not (self.headers.get("Content-Type") or "").startswith("application/json"):
                    raise ValueError("request")
                desk.do(desk.command(json.loads(self.rfile.read(length))))
            except PermissionError:
                return self.answer(403, {"error": "code"})
            except (ValueError, OSError) as problem:
                return self.answer(400, {"error": str(problem) if str(problem) in ("busy", "changed", "disk", "wrong_code", "drive_code", "slow") else "invalid"})
            return self.answer(202, {"ok": True})

    class Server(ThreadingHTTPServer):
        daemon_threads = True

        def handle_error(self, request, client_address):
            pass

    return Server(bind, Handler)


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("folder")
    parser.add_argument("--disk", help="only this one (the trials' virtual disk)")
    parser.add_argument("--port", type=int, default=80)
    args = parser.parse_args()
    only = (lambda: [{"path": args.disk, "size": os.path.getsize(args.disk), "model": ""}]) if args.disk else find_disks
    switch.Drive(args.folder, "").tidy()
    forget_code(args.folder)
    server = serve(Desk(args.folder, only), ("0.0.0.0", args.port))
    print("The boot drive's page is on port %d" % args.port, flush=True)
    server.serve_forever()


if __name__ == "__main__":
    main()
