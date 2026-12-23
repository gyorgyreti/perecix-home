import argparse
import base64
import binascii
import json
import os
import signal
import sqlite3
import sys
import threading
import time
from contextlib import closing
from pathlib import Path

from websockets.exceptions import WebSocketException
from websockets.sync.client import connect

from controller import cluster, simulated_devices
from controller import plugins as plugins_module
from controller.analytics import AnalyticsStore, analytics_path
from controller.controller_log import ControllerLog, log_path
from controller.machine import Machine
from controller.node import Follower
from controller.real_common import DeviceError, registry_path
from controller.real_devices import RealDevices
from controller.shared import APP_VERSION, follow_timezone, lan_address, load_config, system_info, timezone_path
from controller.updater import Updater
from drivers._core import clips
from drivers._core.camera import split_key


def run(config_path, edge_id, prefix="", follower=None):
    """One local controller: its devices, settings and history, connected to the central over WebSocket.
    Runs on its own (`python edge.py --id ...`) or inside a node (node.py), which may also hold the central role.
    It looks for the central among every node that can hold the role, and follows only the newest one."""

    def say(text, flush=True):
        print(prefix + text, flush=flush)

    config = load_config(config_path)
    follower = follower or Follower(config, edge_id, config_path)
    secrets = load_config(Path(config_path).resolve().parent / config["secrets_file"])
    if edge_id in config["edge_ids"]:
        token = secrets["edge_tokens"][edge_id]
    else:
        db_path = Path(config_path).resolve().parent / config["database_file"]
        with closing(sqlite3.connect(db_path.resolve().as_uri() + "?mode=ro", uri=True)) as db:
            row = db.execute("SELECT token FROM simulated_controllers WHERE id = ?", (edge_id,)).fetchone()
        if row is None:
            raise ValueError("Edge ID is not registered")
        token = row[0]
    # A simulated controller (DEV) starts with devices from the drivers' own mocks; a real one only has what was
    # added to it. Any controller may have real devices too.
    simulated = edge_id not in config.get("real_edge_ids", [])
    # Device history is stored here, on the local controller; the central only queries it.
    analytics = AnalyticsStore(analytics_path(config_path, config, edge_id))
    # The machine this controller runs on (any machine with Python can be one) and its own run log.
    machine = Machine()
    run_log = ControllerLog(log_path(config_path, config, edge_id), machine.snapshot()["booted_at"])


    def log(text):
        say("[%s] %s" % (time.strftime("%H:%M:%S"), text), flush=True)


    # The devices (found on the network or simulated, added through the central); commands run in the background.
    real = RealDevices(registry_path(config_path, config, edge_id), analytics, log=log)
    if simulated:
        real.seed(simulated_devices.seed_for(edge_id))
    real.start()


    def settings_reply(message):
        """Answers the central's settings request; the values never leave this controller otherwise."""
        if real.owns(message.get("device_id")):
            return real.settings(message)
        return {"ok": False, "status": 404, "error": "unknown_device"}


    started_at = time.time()
    data_dir = Path(config_path).resolve().parent
    say("%s edge %s started (%s)" % ("Simulated" if simulated else "Real", edge_id, APP_VERSION), flush=True)
    # An installed controller is updated by its central; one run from the source (DEV) never.
    def restart(code):
        # Restarting into a new release is a clean stop (not a crash) in the run log; an unconfirmed one is not.
        if code == 0:
            run_log.stopped()
        os._exit(code)

    def reload():
        # Run from the source: start again with the code now in the folder (tee_run.py restarts on code 75).
        run_log.stopped()
        if os.name == "nt":
            os._exit(75)
        os.execv(sys.executable, [sys.executable] + sys.argv)

    updater = Updater(APP_VERSION, log=log, exit=restart, reload=reload)
    # Its plugins (controller/plugins.py): offered by the central, asked for piece by piece, kept beside its data.
    # An installed controller that takes only signed releases takes only the plugin packages its release names.
    plugins = plugins_module.Store(
        plugins_module.folder_for(config_path, config, edge_id), log=log,
        trusted=plugins_module.trusted_packages(updater.source) if updater.dir and updater.signed_only() else None)
    follower.reload_for_update = reload  # a node whose central updates itself restarts the same way
    try:
        connect_loop(follower, analytics, run_log, machine, simulated, started_at, data_dir, token, log, settings_reply,
                     real, updater, plugins)
    finally:
        run_log.stopped()


def answer_devices_request(ws, real, message):
    """Device finding, adding and handing over: may wait for a device for seconds, so not in the loop."""
    reply = real.request(message)
    try:
        ws.send(json.dumps({"type": "devices_response", "id": message["id"], **reply}))
    except (OSError, WebSocketException):
        pass


def answer_settings_action(ws, settings_reply, message):
    """A device's settings action (its account given, its address changed…): may wait for the device, so not in the
    loop."""
    reply = settings_reply(message)
    try:
        ws.send(json.dumps({"type": "settings_response", "id": message["id"], **reply}))
    except (OSError, WebSocketException):
        pass


def camera_live(ws, real, message, sessions):
    """A browser wants a camera's live video (through the central): its fMP4 pieces go back as camera_chunk
    messages until camera_live stop, or the link breaks. Started in a thread (the stream may take seconds)."""
    import base64
    session, device_id = message.get("session"), message.get("device_id")
    start = message.get("from")  # the camera's own recording from then (Unix seconds) instead of live
    # A camera's key: another lens of a device is "<device id>~<channel>" (camera.camera_key).
    if not isinstance(session, str) or not isinstance(device_id, str) or not real.owns(split_key(device_id)[0]) \
            or start is not None and (
            type(start) not in (int, float) or not 0 < start < time.time() + 60):
        return

    def send(data):
        try:
            ws.send(json.dumps({"type": "camera_chunk", "session": session, "data": base64.b64encode(data).decode("ascii")}))
        except (OSError, WebSocketException):
            handle = sessions.pop(session, None)
            if handle is not None:
                real.camera_live_end(handle)
    try:
        sessions[session] = real.camera_live(device_id, send, start=start)
    except DeviceError as error:
        try:
            ws.send(json.dumps({"type": "camera_end", "session": session, "error": error.code}))
        except (OSError, WebSocketException):
            pass


def connect_loop(follower, analytics, run_log, machine, simulated, started_at, data_dir, token, log, settings_reply,
                 real, updater, plugins=None):
    results = []
    searching_logged = False
    while True:
        for central_id, ws_url in follower.candidates():
            try:
                # Large messages come only from the central: its data copy for a standby controller.
                # Another machine's central: over the encrypted link, to its pinned certificate only.
                tls = follower.ssl_context() if ws_url.startswith("wss://") else None
                with connect(ws_url, additional_headers={"Authorization": "Bearer " + token}, proxy=None, open_timeout=4, ssl=tls,
                             ping_interval=5, ping_timeout=5, max_size=64 * 1024 * 1024, compression=None) as ws:
                    next_heartbeat = 0
                    accepted = False
                    live = {}  # session -> a camera stream handle (its browser's live video)
                    while True:
                        done = real.take_results()
                        if done or real.changed.is_set():
                            real.changed.clear()
                            results.extend(done)
                            next_heartbeat = 0
                        analytics.prune()
                        if time.monotonic() >= next_heartbeat:
                            run_log.alive()
                            if plugins is not None:
                                plugins.stalled()
                            ws.send(json.dumps({"type": "heartbeat", "devices": real.snapshot(), "results": results,
                                                "system": system_info(started_at, data_dir, machine.snapshot(), simulated,
                                                                     install=updater.info(), update=updater.report(),
                                                                     plugins=plugins.report() if plugins else None),
                                                "epoch": follower.epoch}))
                            next_heartbeat = time.monotonic() + 2
                        try:
                            message = json.loads(ws.recv(timeout=0.5))
                        except TimeoutError:
                            continue
                        if message["type"] == "ack":
                            epoch = message.get("epoch", 0)
                            if not follower.accept(message.get("central", central_id), epoch, message.get("standby", False)):
                                log("ignoring %s: an older central (epoch %s < %s)" % (central_id, epoch, follower.epoch))
                                break
                            if not accepted:
                                accepted, searching_logged = True, False
                                log("connected to the central on %s (epoch %s)" % (message.get("central", central_id), epoch))
                                updater.confirm()
                            follower.hold_failover(message.get("hold_failover"))
                            acknowledged = set(message["results"])
                            results = [result for result in results if result["id"] not in acknowledged]
                            continue
                        if message["type"] == "replica":
                            # A standby controller keeps the central's latest data, to take over if needed.
                            # Written in the background (it is large); acknowledged from there once it is on disk.
                            follower.store_replica(message["bundle"], lambda seq, ws=ws: ws.send(
                                json.dumps({"type": "replica_ack", "seq": seq})))
                            continue
                        if message["type"] == "update_offer":
                            updater.offer(message, lambda reply, ws=ws: ws.send(json.dumps(reply)))
                            continue
                        if message["type"] == "update_chunk":
                            updater.chunk(message)
                            continue
                        # Plugins (controller/plugins.py): sent only to a controller that told it knows them.
                        if message["type"] == "plugin_offer" and plugins is not None:
                            plugins.offer(message, lambda reply, ws=ws: ws.send(json.dumps(reply)))
                            next_heartbeat = 0
                            continue
                        if message["type"] == "plugin_chunk" and plugins is not None:
                            plugins.chunk(message)
                            continue
                        if message["type"] == "plugin_remove" and plugins is not None:
                            plugins.remove(message.get("id"))
                            next_heartbeat = 0
                            continue
                        if message["type"] == "live":
                            # A dragged colour, brightness or animation: no result, the newest wins.
                            if real.owns(message.get("device_id")):
                                real.live(message)
                            continue
                        if message["type"] == "promote":
                            ok = follower.handover(message["epoch"], message["seq"])
                            ws.send(json.dumps({"type": "promote_ack", "ok": ok}))
                            continue
                        if message["type"] == "analytics_request":
                            # Aggregated on the controller; only the summary goes to the central.
                            try:
                                reply = {"ok": True, "data": analytics.query(message["device_id"], message["range"])}
                            except KeyError:
                                reply = {"ok": False, "error": "unknown_device"}
                            except ValueError:
                                reply = {"ok": False, "error": "invalid_range"}
                            ws.send(json.dumps({"type": "analytics_response", "id": message["id"], **reply}))
                            continue
                        if message["type"] == "controller_log_request":
                            # The controller's own run log (when it was on), kept here like the devices' history.
                            ws.send(json.dumps({"type": "controller_log_response", "id": message["id"], "ok": True,
                                                "data": {"runs": run_log.runs(), "tail": updater.recent_log()}}))
                            continue
                        if message["type"] == "camera_live":
                            if message.get("op") == "start":
                                threading.Thread(target=camera_live, args=(ws, real, message, live), daemon=True).start()
                            else:
                                handle = live.pop(message.get("session"), None)
                                if handle is not None:
                                    real.camera_live_end(handle)
                            continue
                        if message["type"] == "media_clip":
                            # A spoken announcement for a speaker here (CAST-13), before the command that plays it;
                            # sent only to a controller of 0.110.0 or newer (central.py CLIP_VERSION).
                            try:
                                clips.put(message["clip"], base64.b64decode(message["data"], validate=True),
                                          message.get("content_type", "audio/wav"))
                                reply = {"ok": True}
                            except (ValueError, TypeError, binascii.Error):
                                reply = {"ok": False, "error": "invalid_clip"}
                            ws.send(json.dumps({"type": "media_clip_response", "id": message["id"], **reply}))
                            continue
                        if message["type"] == "devices_request":
                            threading.Thread(target=answer_devices_request, args=(ws, real, message), daemon=True).start()
                            continue
                        if message["type"] == "settings_request":
                            if message.get("op") == "action":
                                # An action may try something on the device for seconds (an account: the maker's
                                # cloud, then the device): not in the loop, commands and heartbeats go on meanwhile.
                                threading.Thread(target=answer_settings_action, args=(ws, settings_reply, message),
                                                 daemon=True).start()
                                continue
                            ws.send(json.dumps({"type": "settings_response", "id": message["id"], **settings_reply(message)}))
                            next_heartbeat = 0
                            continue
                        if message["type"] != "command":
                            raise ValueError("Invalid central message")
                        command = message["command"]
                        if real.owns(command["device_id"]):
                            real.execute(command)
                        else:  # removed meanwhile (or never here)
                            log("%s -> %s failed: unknown device" % (command["device_id"], command["id"]))
                            results.append({"id": command["id"], "ok": False, "error": "unknown"})
                            next_heartbeat = 0
            except (OSError, ValueError, KeyError, TypeError, WebSocketException) as error:
                if follower.connected or not searching_logged:
                    log("no central on %s (%s); searching" % (central_id, error.__class__.__name__))
                    searching_logged = True
            follower.lost()
        time.sleep(0.5)


if __name__ == "__main__":
    if hasattr(signal, "SIGBREAK"):  # Windows: tools/dev.py stops a process with Ctrl+Break, a clean stop like Ctrl+C
        signal.signal(signal.SIGBREAK, signal.default_int_handler)
    parser = argparse.ArgumentParser()
    parser.add_argument("--config", default="config.json")
    parser.add_argument("--id", required=True)
    parser.add_argument("--prefer-central", action="store_true",
                        help="take the central role at start unless another central runs (cluster nodes only)")
    parser.add_argument("--lan-address", type=lan_address, default=None,
                        help="DEV only: when this node is the central, also serve the web UI on this LAN address")
    args = parser.parse_args()
    config = load_config(args.config)
    if config.get("home_machine"):
        follow_timezone(timezone_path(args.config, config))
    if cluster.is_node(config, args.id):
        from controller import node
        # The first installed Pi (config central_edge_id) takes the role at start if nobody has it yet.
        node.run_node(args.config, args.id, args.prefer_central or args.id == config.get("central_edge_id"),
                      args.lan_address)
    else:
        run(args.config, args.id)
