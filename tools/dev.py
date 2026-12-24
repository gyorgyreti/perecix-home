"""Starts the Perecix Home development stack on any machine (Windows, macOS, Linux), in one terminal.

    python -m tools.dev                    everything: the remote-access relays and every configured controller
    python -m tools.dev edge-dev relay-a    only these
    python -m tools.dev --verbose          the processes' output in this terminal too (prefixed with their name)

The first run makes what is missing: config.json (from config.example.json), the dev credentials
(tools/setup_dev.py asks for a password) and the web UI's build. Each process writes data/logs/<name>.log and is
started again when it exits with 75 (it updated itself). While it runs, type a command and Enter:

    r              restart everything         r edge-dev      restart one
    s              status                     q (or Ctrl+C)  stop everything

The web UI is on the central controller's port (config.json: central_edge_id, its central_port), e.g.
http://127.0.0.1:8795. Simulated devices only, except on the controllers listed in real_edge_ids: those find the
real devices of the local network. Optional in config.json: "dev_lan_address": "<this machine's LAN IP>" makes the
web UI reachable from the home network (e.g. a phone) over plain HTTP. "dev_bluetooth": true lets the central controller
use this machine's Bluetooth (the LED strips, key finders, the baby swing): on macOS a controller does so only inside
the Perecix Home app, or when started from an app that has the Bluetooth permission (a terminal, VS Code).
"""

import argparse
import json
import os
import shutil
import signal
import sqlite3
import subprocess
import sys
import threading
import time
from datetime import datetime
from pathlib import Path

from tools import rename_controller

ROOT = Path(__file__).resolve().parent.parent
CONFIG = ROOT / "config.json"
EXAMPLE = ROOT / "config.example.json"
UPDATED = 75  # edge.py's exit code after it installed an update: started again
STOP_SECONDS = 8


def ensure_config():
    """config.json is each developer's own (not in git): made from the example at the first run."""
    if not CONFIG.exists():
        shutil.copyfile(EXAMPLE, CONFIG)
        print("config.json made from config.example.json")
    return json.loads(CONFIG.read_text(encoding="utf-8"))


def ensure_credentials(config):
    if (ROOT / config["secrets_file"]).exists():
        return
    print("First run: the dev credentials. Choose a password (at least 8 characters) for the user '%s'."
          % config["username"])
    if subprocess.run([sys.executable, "-m", "tools.setup_dev"], cwd=ROOT).returncode != 0:
        raise SystemExit("tools/setup_dev.py failed")


def ensure_new_names():
    """A config.json made before 2027 may name the simulated controllers in Hungarian: renamed with their data."""
    try:
        rename_controller.migrate_old_names(CONFIG)
    except (OSError, sqlite3.Error, ValueError, RuntimeError, KeyError) as error:
        raise SystemExit("The simulated controllers could not get their new names: %s" % error)
    return json.loads(CONFIG.read_text(encoding="utf-8"))


def ensure_build():
    if (ROOT / "central" / "dist" / "index.html").exists():
        return
    npm = shutil.which("npm")
    if not npm:
        raise SystemExit("The web UI is not built and npm is not found: install Node.js, then npm install")
    if not (ROOT / "node_modules").exists():
        subprocess.run([npm, "install"], cwd=ROOT, check=True)
    print("Building the web UI (first run)...")
    subprocess.run([npm, "run", "build", "--workspace", "@george-home/central"], cwd=ROOT, check=True)


def commands(config):
    """(name, arguments) in starting order: the relays first (the central connects to them), then the central
    controller (it serves the web UI), then the other controllers."""
    found = [(relay["name"], ["relay.py", "--name", relay["name"]]) for relay in config.get("remote", {}).get("relays", [])]
    central = config.get("central_edge_id")
    lan = config.get("dev_lan_address")
    controllers = sorted(config["edge_ids"], key=lambda edge_id: edge_id != central)
    for edge_id in controllers:
        arguments = ["edge.py", "--id", edge_id]
        if lan and edge_id == central:
            arguments += ["--lan-address", lan]
        found.append((edge_id, arguments))
    return found


def environment(config, name):
    """The process's environment: the central controller gets the machine's Bluetooth when config.json says so
    ("dev_bluetooth"; macOS lets a controller use it only when asked, controller/real_devices.py)."""
    if config.get("dev_bluetooth") is True and name == config.get("central_edge_id"):
        return {**os.environ, "GEORGE_HOME_BLUETOOTH": "1"}
    return None


def accept_ctrl_c():
    """Started in the background (a script's "&"), this script has Ctrl+C ignored, and its processes would inherit that:
    they could not be stopped cleanly, only killed. A handled Ctrl+C is not inherited: they start with the usual one."""
    if signal.getsignal(signal.SIGINT) == signal.SIG_IGN:
        signal.signal(signal.SIGINT, signal.default_int_handler)


class Process:
    """One process of the stack: its log, its restarts after an update, stopped and started on demand."""

    def __init__(self, name, arguments, verbose, environment=None):
        self.name, self.arguments, self.verbose, self.environment = name, arguments, verbose, environment
        self.log = ROOT / "data" / "logs" / ("%s.log" % name)
        self.popen = None
        self.wanted = False
        self.lock = threading.Lock()

    def note(self, text):
        with self.log.open("a", encoding="utf-8") as file:
            file.write("%s ===== %s =====\n" % (datetime.now().strftime("%Y-%m-%d %H:%M:%S"), text))

    def start(self):
        with self.lock:
            if self.popen and self.popen.poll() is None:
                return
            self.wanted = True
            self.log.parent.mkdir(parents=True, exist_ok=True)
            self.note("start: python %s" % " ".join(self.arguments))
            # Its own process group: a Ctrl+C here reaches only this script, which stops each process cleanly.
            # No preexec_fn: a restart comes from the pump's thread, and there the new process could stand still before
            # it even started, with this lock held (accept_ctrl_c does what it was for).
            group = ({"creationflags": subprocess.CREATE_NEW_PROCESS_GROUP} if os.name == "nt"
                     else {"start_new_session": True})
            self.popen = subprocess.Popen([sys.executable, "-u", *self.arguments], cwd=ROOT, stdin=subprocess.DEVNULL,
                                          stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                                          encoding="utf-8", errors="replace", env=self.environment, **group)
            threading.Thread(target=self.pump, args=(self.popen,), daemon=True).start()

    def pump(self, popen):
        with self.log.open("a", encoding="utf-8") as file:
            for line in popen.stdout:
                file.write(line)
                file.flush()
                if self.verbose:
                    print("[%s] %s" % (self.name, line), end="", flush=True)
        code = popen.wait()
        self.note("exit code %s" % code)
        if self.wanted and popen is self.popen:
            if code == UPDATED:
                print("%s updated itself: starting it again" % self.name, flush=True)
                self.start()
            else:
                print("%s stopped (exit code %s, see %s); 'r %s' starts it again"
                      % (self.name, code, self.log.relative_to(ROOT), self.name), flush=True)

    def stop(self):
        with self.lock:
            self.wanted = False
            popen = self.popen
        if not popen or popen.poll() is not None:
            return
        # A clean stop (the controller's run log tells it from a crash): Ctrl+Break on Windows (edge.py and relay.py
        # take it as Ctrl+C), SIGINT elsewhere; killed if it does not end in time.
        popen.send_signal(signal.CTRL_BREAK_EVENT if os.name == "nt" else signal.SIGINT)
        try:
            popen.wait(STOP_SECONDS)
        except subprocess.TimeoutExpired:
            popen.kill()
            popen.wait()

    def running(self):
        return bool(self.popen and self.popen.poll() is None)


def main():
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("names", nargs="*", help="only these processes (default: all)")
    parser.add_argument("--verbose", "-v", action="store_true", help="their output in this terminal too")
    args = parser.parse_args()
    accept_ctrl_c()

    config = ensure_config()
    ensure_credentials(config)
    config = ensure_new_names()
    ensure_build()
    available = commands(config)
    unknown = set(args.names) - {name for name, _ in available}
    if unknown:
        raise SystemExit("Unknown: %s (known: %s)" % (", ".join(sorted(unknown)), ", ".join(name for name, _ in available)))
    processes = {name: Process(name, arguments, args.verbose, environment(config, name))
                 for name, arguments in available if not args.names or name in args.names}
    for process in processes.values():
        process.start()
        print("started %s (%s)" % (process.name, process.log.relative_to(ROOT)))
        time.sleep(0.3)
    central = next((node for node in config.get("cluster", {}).get("nodes", [])
                    if node["id"] == config.get("central_edge_id")), None)
    port = central["central_port"] if central else config["central_port"]
    print("\nWeb UI: http://127.0.0.1:%d   (r [name]: restart, reading config.json again; s: status; q or Ctrl+C: stop)" % port)

    try:
        for line in sys.stdin:
            words = line.split()
            if not words:
                continue
            chosen = [processes[name] for name in words[1:] if name in processes] or list(processes.values())
            if words[0] == "q":
                break
            if words[0] == "r":
                # config.json read again: a change there (e.g. dev_lan_address) counts from this restart on.
                try:
                    fresh = dict(commands(ensure_config()))
                except (OSError, ValueError, KeyError) as error:
                    print("config.json could not be read (%s): restarting with the old settings" % error)
                    fresh = {}
                for process in chosen:
                    process.arguments = fresh.get(process.name, process.arguments)
                    process.stop()
                    process.start()
                    print("restarted %s" % process.name)
            elif words[0] == "s":
                for process in chosen:
                    print("%-16s %s" % (process.name, "running" if process.running() else "stopped"))
            else:
                print("r [name]: restart, s: status, q: stop")
        else:
            while True:  # no input (started in the background): run until stopped
                time.sleep(3600)
    except KeyboardInterrupt:
        pass
    print("stopping...")
    for process in reversed(list(processes.values())):
        process.stop()


if __name__ == "__main__":
    main()
