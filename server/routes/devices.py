"""Controllers and devices: the state, commands and live values, analytics, settings and actions (relayed to the
device's controller), adding, simulating, pairing, handing over and removing devices, the controllers' names,
places, pairing codes and logs. Changing controllers or devices for everyone is for admins."""

import json
import re
import secrets
import time
import uuid

from websockets.exceptions import ConnectionClosed

from controller.real_common import clean_hint
from drivers._core import legacy
from drivers._core.errors import DriverError
from server import api_v1, ha_rules
from server import screens as screens_module
from server.accounts import ApiFailure
from server.camera_layout import clean_layout
from server.labels import clean_aliases, clean_tags
from server.pairing import install_command_windows
from server.routes import first, get, post

ANALYTICS_RANGES = ("24h", "7d", "30d")
APP_ICON = re.compile(r"https://[^\s\"'<>]{1,300}")  # an own app button's picture (as Home Assistant's app list)
APP_ID = re.compile(r"[A-Za-z][A-Za-z0-9_]*(\.[A-Za-z0-9_]+)+|[a-z][a-z0-9+.-]{1,20}:\S{1,280}")
NO_CONTROLLER = {"error": "The controller was not found.", "code": "unknown_controller"}


# ---- the state, commands, live values -------------------------------------------------------------------------------

@get("/api/state")
def state(req, app):
    return req.send(200, app.snapshot(req.user))


@get("/api/catalog")
def catalog(req, app):
    return req.send(200, {"controllers": app.catalog()})


def device_command(req, app, user, data, extra=None):
    """A command for a device (also the public API's, through api_v1): checked against the device's capabilities and
    the user's access, then queued for its controller. `extra`: fields added to a queued command's answer (a
    camera's cast: the address the player was given)."""
    target, device_id = data["target"], data["device_id"]
    has_on, has_brightness, has_action = "on" in data, "brightness" in data, "action" in data
    if has_on + has_brightness + has_action != 1 or not isinstance(device_id, str) or not isinstance(target, str):
        raise ValueError("Invalid command")
    device = next((item for edge in app.controllers_state()["edges"] if edge["id"] == target for item in edge["devices"]
                   if item["id"] == device_id), None)
    if device is not None:
        # One set of rules: the catalogue, by the device's capability (a TV's keys and apps come from its driver's
        # model table).
        try:
            legacy.check_command(device, {key: data[key] for key in ("on", "brightness", "action", "params") if key in data})
        except DriverError as error:
            raise ValueError("Invalid command: %s" % (error.detail or error.code))
        if legacy.installer_setting(device, {key: data[key] for key in ("on", "brightness", "action", "params") if key in data}):
            app.accounts.require_admin(user)  # an installer's setting (a grid protection limit): admins only
    # A capability command names its channel; today's commands switch the first one.
    params = data.get("params") if isinstance(data.get("params"), dict) else {}
    channel = params.get("channel") if data.get("action") == "capability" and type(params.get("channel")) is int else 1
    app.accounts.require(user, target, device_id, "control", channel)
    operation = {"on": data["on"]} if has_on else {"brightness": data["brightness"]} if has_brightness \
        else {"action": data["action"], "params": data["params"]}
    status, body = app.queue_device_command(target, device_id, operation)
    if extra and status < 300 and isinstance(body, dict):
        body = {**body, **extra}
    return req.send(status, body)


@post("/api/command")
def command(req, app):
    return device_command(req, app, req.user, req.data)


def _live_target(app, target, device_id):
    with app.lock:
        ws = app.edge_sockets.get(target)
        row = app.db.execute("SELECT devices FROM edges WHERE id = ?", (target,)).fetchone()
    device = next((item for item in json.loads(row["devices"]) if item["id"] == device_id), None) if row else None
    return ws, device


def _send_live(req, ws, message):
    try:
        ws.send(json.dumps(message))
    except ConnectionClosed:
        return req.send(202, {"ok": False})
    return req.send(202, {"ok": True})


def device_live(req, app, user, data):
    """A colour or brightness while a wheel or slider is dragged: passed straight to the controller, not queued, not
    stored, no answer awaited (the newest wins there). The value let go comes as an ordinary command."""
    target, device_id = data.get("target"), data.get("device_id")
    color, brightness, effect, speed = data.get("color"), data.get("brightness"), data.get("effect"), data.get("speed")
    if data.get("prepare") is True and set(data) == {"target", "device_id", "prepare"} \
            and isinstance(target, str) and isinstance(device_id, str):
        # The colour controls are about to be used: the controller opens the device's link ahead.
        app.accounts.require(user, target, device_id, "control")
        ws, device = _live_target(app, target, device_id)
        if ws is None or device is None or not device.get("online", True) or device.get("protected") \
                or device.get("kind") != "lamp" or not device.get("real"):
            return req.send(202, {"ok": False})
        return _send_live(req, ws, {"type": "live", "device_id": device_id, "prepare": True})
    if not isinstance(target, str) or not isinstance(device_id, str) \
            or [color, brightness, effect].count(None) != 2 or speed is not None and effect is None \
            or color is not None and (not isinstance(color, str) or not re.fullmatch(r"#[0-9a-fA-F]{6}", color)) \
            or brightness is not None and (type(brightness) is not int or not 1 <= brightness <= 100) \
            or effect is not None and (not isinstance(effect, str) or not re.fullmatch(r"[a-z_]{1,32}", effect)) \
            or speed is not None and (type(speed) is not int or not 1 <= speed <= 100):
        raise ValueError("Invalid live value")
    app.accounts.require(user, target, device_id, "control")
    ws, device = _live_target(app, target, device_id)
    # Brightness: any lamp; colour and animation: a lamp that has a colour.
    if ws is None or device is None or not device.get("online", True) or device.get("protected") \
            or device.get("kind") != "lamp" or (color or effect) and "color" not in device:
        return req.send(202, {"ok": False})  # fire and forget: the confirmed command follows and tells
    value = {"color": color.lower()} if color else {"brightness": brightness} if brightness else \
        {"effect": effect, **({"speed": speed} if speed is not None else {})}
    return _send_live(req, ws, {"type": "live", "device_id": device_id, **value})


@post("/api/devices/live")
def live(req, app):
    return device_live(req, app, req.user, req.data)


def event_stream(req, app, user, seconds=3600, levels=None):
    """The public API's Server-Sent Events: every device once at the start, then each device whose state changes
    (checked every second), and the removed ones. A comment line every 15 s keeps proxies from closing it."""
    req.send_response(200)
    req.send_header("Content-Type", "text/event-stream; charset=utf-8")
    req.send_header("Cache-Control", "no-store")
    req.send_header("X-Accel-Buffering", "no")
    req.end_headers()
    previous, started, last_ping = {}, time.time(), time.time()
    try:
        while time.time() - started < seconds:
            changes, previous = api_v1.event_changes(previous, app.snapshot(user), levels)
            for name, data in changes:
                req.wfile.write(("event: %s\ndata: %s\n\n" % (name, json.dumps(data, ensure_ascii=False))).encode())
            if time.time() - last_ping >= 15:
                req.wfile.write(b": ping\n\n")
                last_ping = time.time()
            req.wfile.flush()
            time.sleep(1)
    except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError, OSError):
        pass  # the client went away
    req.close_connection = True


# ---- asked from the device's controller ----------------------------------------------------------------------------

@get("/api/analytics")
def analytics(req, app):
    """Asks the device's controller for its analytics; the central stores none of it."""
    target, device_id, range_key = (first(req.query, key) for key in ("target", "device_id", "range"))
    if not isinstance(target, str) or not isinstance(device_id, str) or not 0 < len(target) <= 128 \
            or not 0 < len(device_id) <= 128 or range_key not in ANALYTICS_RANGES:
        return req.send(400, {"error": "Invalid analytics request"})
    app.accounts.require(req.user, target, device_id, "view")
    if target not in app.edge_ids:
        return req.send(404, NO_CONTROLLER)
    reply, failure = app.ask_edge(target, {"type": "analytics_request", "device_id": device_id, "range": range_key})
    if failure:
        return req.send(*failure)
    if not reply.get("ok"):
        return req.send(404, {"error": "The device was not found.", "code": reply.get("error", "unavailable")})
    return req.send(200, reply["data"])


@get("/api/controller-log", access="admin")
def controller_log(req, app):
    """When the controller was running: its own log, kept on the controller."""
    target = first(req.query, "target")
    if target not in app.edge_ids:
        return req.send(404, NO_CONTROLLER)
    reply, failure = app.ask_edge(target, {"type": "controller_log_request"})
    if failure:
        return req.send(*failure)
    data = reply.get("data") if isinstance(reply.get("data"), dict) else {}
    tail = data.get("tail")
    # The end of an installed controller's log (masked there); plain text only, bounded.
    tail = "".join(char for char in tail[-20000:] if char == "\n" or ord(char) >= 32) if isinstance(tail, str) else None
    return req.send(200, {"runs": data.get("runs") if isinstance(data.get("runs"), list) else [], "tail": tail or None})


SETTINGS_TIMEOUT, ACTION_TIMEOUT = 6, 40   # seconds the central waits for the controller


def device_settings(req, app, target, device_id, operation):
    """Relays a settings request to the device's controller, which stores and applies the settings."""
    if not app.valid_id(target) or not app.valid_id(device_id):
        return req.send(400, {"error": "Invalid device settings request", "code": "invalid_request"})
    if target not in app.edge_ids:
        return req.send(404, NO_CONTROLLER)
    # An action may try something on the device first (an account: the maker's cloud, then the device; a new
    # address): it gets the time adding a device gets, reading and saving settings the usual few seconds.
    reply, failure = app.ask_edge(target, {"type": "settings_request", "device_id": device_id, **operation},
                                  ACTION_TIMEOUT if operation.get("op") == "action" else SETTINGS_TIMEOUT)
    if failure:
        return req.send(*failure)
    if not reply.get("ok"):
        status = reply.get("status") if reply.get("status") in (400, 404, 409) else 502
        body = {"error": reply.get("error", "unavailable"), "code": reply.get("error", "unavailable")}
        if isinstance(reply.get("errors"), dict):
            body["errors"] = reply["errors"]
        if clean_hint(reply.get("hint")):  # an account's check: where its code went, or its captcha's picture
            body["hint"] = clean_hint(reply["hint"])
        return req.send(status, body)
    if operation.get("op") == "action" and operation.get("action") == "account":
        # Its new account goes with it when it is handed over; so with the others here on that account that took it.
        for item in [device_id] + list((reply["data"].get("extra") or {}).get("account_shared") or []):
            if isinstance(item, str):
                app.directory.refresh_record(target, item)
    if operation.get("op") == "action" and operation.get("action") == "tv_pair":
        app.directory.refresh_record(target, device_id)  # its new certificate goes with it when it is handed over
    if operation.get("op") == "action" and operation.get("action") == "account_logout":
        for item in (reply["data"].get("extra") or {}).get("logged_out") or [device_id]:
            if isinstance(item, str):
                app.directory.refresh_record(target, item)  # each logged-out device goes without its account
    app.changed()
    return req.send(200, reply["data"])


@get("/api/device-settings", access="admin")
def read_settings(req, app):
    return device_settings(req, app, first(req.query, "target"), first(req.query, "device_id"), {"op": "get"})


@post("/api/device-settings", access="admin")
def save_settings(req, app):
    values = req.data.get("values")
    if not isinstance(values, dict) or len(json.dumps(values)) > 4000:
        raise ValueError("Invalid settings values")
    return device_settings(req, app, req.data.get("target"), req.data.get("device_id"), {"op": "save", "values": values})


@post("/api/device-action", access="admin")
def device_action(req, app):
    action, params = req.data.get("action"), req.data.get("params") or {}
    if not app.valid_id(action) or not isinstance(params, dict) or len(json.dumps(params)) > 1000:
        raise ValueError("Invalid device action")
    return device_settings(req, app, req.data.get("target"), req.data.get("device_id"),
                           {"op": "action", "action": action, "params": params})


# ---- finding, adding, simulating, handing over devices (the device directory) ---------------------------------------

@get("/api/devices/discover", access="admin")
def discover(req, app):
    """What a controller sees on its network, and which of those it can add."""
    listen = first(req.query, "listen", "0")
    return req.send(200, app.directory.discover(first(req.query, "target"), int(listen) if listen.isdigit() else -1))


@get("/api/devices/handover", access="admin")
def handover_preview(req, app):
    return req.send(200, app.directory.preview(first(req.query, "target"), first(req.query, "device_id")))


@get("/api/devices/diagnostics", access="admin")
def diagnostics(req, app):
    return req.send(200, app.directory.diagnostics(first(req.query, "target"), first(req.query, "device_id")))


@post("/api/devices/cloud-keys", access="admin")
def cloud_keys(req, app):
    """The Access Secret passes through to the controller; it is not stored or logged here."""
    return req.send(200, app.directory.cloud_keys(req.data.get("target"), req.data))


@post("/api/devices/cloud-forget", access="admin")
def cloud_forget(req, app):
    return req.send(200, app.directory.cloud_forget(req.data.get("target")))


@post("/api/devices/keys", access="admin")
def import_keys(req, app):
    return req.send(200, app.directory.import_keys(req.data.get("target"), req.data.get("entries")))


@post("/api/devices/add", access="admin")
def add(req, app):
    return req.send(201, app.directory.add(req.data.get("target"), req.data))


@post("/api/home-import/device", access="admin")
def import_device(req, app):
    """One device of the home read from a Home Assistant's backup (POST /api/home-import, central.py): {"id", "index",
    "target"}. It gets its name, and its room as a tag."""
    device = app.ha_imports.device(req.user["id"], req.data.get("id"), req.data.get("index"))
    if device is None:
        raise ApiFailure(404, "unknown_import", "Read the backup again")
    target = req.data.get("target")
    device_id = app.directory.adopt(target, {**device["way"], "name": device["name"]})
    app.ha_imports.added(req.user["id"], req.data["id"], req.data["index"], target, device_id)
    # A bridge is in no room itself: its lamps are, each in its own.
    if device["room"] and device["way"]["driver"] != "hue":
        _tag_channels(app, target, device_id, device["room"])
        app.changed()
    return req.send(201, {"device_id": device_id})


@post("/api/home-import/rules", access="admin")
def import_rules(req, app):
    """The scenes and automations of the home read, after its devices: {"id"} -> {"moved", "left"} (server/ha_rules.py)."""
    found = app.ha_imports.rules(req.user["id"], req.data.get("id"))
    if found is None:
        raise ApiFailure(404, "unknown_import", "Read the backup again")
    home, places = found
    for index, device in enumerate(home["devices"]):
        if "way" in device and index not in places and (known := app.directory.known(device["way"])):
            places[index] = known  # it was here before
    channels = {place: _channels_of(app, *place) for place in places.values()}
    here = {(edge["id"], item["id"]): item for edge in app.controllers_state()["edges"] for item in edge["devices"]}
    devices = {index: {"target": place[0], "id": place[1], "kind": here[place].get("kind"), "name": here[place].get("name"),
                       "driver": home["devices"][index]["way"]["driver"], "channels": channels[place]} for index, place in places.items() if place in here}
    place = (home["rules"] or {}).get("place") or {}
    if any(place.values()) and not app.automations.has_location():
        try:
            app.automations.set_location(req.user, place)  # sunrise and sunset are where the home is
        except ApiFailure:
            pass

    def tag(target, device_id, channel, name):
        with app.lock, app.db:
            row = app.db.execute("SELECT tags FROM channel_settings WHERE target = ? AND device_id = ? AND channel = ?", (target, device_id, channel)).fetchone()
            tags = json.loads(row["tags"]) if row else []
            if name.casefold() not in [item.casefold() for item in tags]:
                app.db.execute("""INSERT INTO channel_settings (target, device_id, channel, tags) VALUES (?, ?, ?, ?)
                    ON CONFLICT(target, device_id, channel) DO UPDATE SET tags = excluded.tags""",
                               (target, device_id, channel, json.dumps([*tags, name], ensure_ascii=False)))
    result = ha_rules.bring(home["rules"], ha_rules.Home(app.automations, req.user, devices, tag))
    app.changed()
    return req.send(200, result)


def _channels_of(app, target, device_id, seconds=6):
    """A device's channels: one just added tells them with its controller's next report."""
    until = time.monotonic() + seconds
    while True:
        found = next((item for edge in app.controllers_state()["edges"] if edge["id"] == target for item in edge["devices"]
                      if item["id"] == device_id), None)
        if found is not None and isinstance(found.get("channels"), list) and found["channels"] or time.monotonic() >= until:
            return (found or {}).get("channels") or []
        time.sleep(0.2)


def _tag_channels(app, target, device_id, tag, seconds=6):
    """The tag onto every channel of a device just added: its controller tells them with its next report."""
    channels = [channel["index"] for channel in _channels_of(app, target, device_id, seconds)] or [1]
    with app.lock, app.db:
        app.db.executemany("""INSERT INTO channel_settings (target, device_id, channel, tags) VALUES (?, ?, ?, ?)
            ON CONFLICT(target, device_id, channel) DO NOTHING""",
                           [(target, device_id, channel, json.dumps([tag], ensure_ascii=False)) for channel in channels])


@post("/api/home-import/waiting", access="admin")
def import_waiting(req, app):
    """The home that the boot drive brought over from the machine's Home Assistant, as POST /api/home-import tells it."""
    home = app.ha_imports.waiting(req.user["id"], app.config_path.parent) if req.remote_address is None else None
    return req.send(200, {"home": home})


@post("/api/home-import/end", access="admin")
def import_end(req, app):
    app.ha_imports.end(req.user["id"], req.data.get("id"))
    return req.send(200, {"ok": True})


@post("/api/devices/simulate", access="admin")
def simulate(req, app):
    return req.send(201, app.directory.simulate(req.data.get("target"), req.data))


@post("/api/devices/simulate-place", access="admin")
def simulate_place(req, app):
    return req.send(201, app.directory.simulate_place(req.data.get("target"), req.data))


@post("/api/devices/simulate-unplace", access="admin")
def simulate_unplace(req, app):
    return req.send(200, app.directory.simulate_unplace(req.data.get("target"), req.data.get("address")))


@post("/api/devices/simulate-event", access="admin")
def simulate_event(req, app):
    return req.send(200, app.directory.simulate_event(req.data.get("target"), req.data))


@post("/api/devices/pair-start", access="admin")
def pair_start(req, app):
    return req.send(200, app.directory.pair_start(req.data.get("target"), req.data.get("address")))


@post("/api/devices/pair-finish", access="admin")
def pair_finish(req, app):
    return req.send(201, app.directory.pair_finish(req.data.get("target"), req.data))


@post("/api/devices/handover", access="admin")
def hand_over(req, app):
    data = req.data
    return req.send(200, app.directory.hand_over(data.get("target"), data.get("device_id"), data.get("to"),
                                                 data.get("keep_access", True)))


# ---- a device's names, tags, apps ----------------------------------------------------------------------------------

def _known_device(app, target, device_id):
    """Whether the controller reported the device (under the lock)."""
    row = app.db.execute("SELECT devices FROM edges WHERE id = ?", (target,)).fetchone()
    return target in app.edge_ids and any(device["id"] == device_id for device in (json.loads(row["devices"]) if row else []))


@post("/api/devices/settings", access="admin")
def device_name(req, app):
    """A device's own name."""
    target, device_id = req.data["target"], req.data["device_id"]
    name = app.valid_name(req.data["name"])
    if not isinstance(target, str) or not isinstance(device_id, str):
        raise ValueError("Invalid device settings")
    with app.lock, app.db:
        if not _known_device(app, target, device_id):
            return req.send(404, {"error": "The device was not found."})
        app.db.execute("""INSERT INTO device_settings (target, device_id, name) VALUES (?, ?, ?)
            ON CONFLICT(target, device_id) DO UPDATE SET name = excluded.name""", (target, device_id, name))
    app.changed()
    return req.send(200, {"ok": True})


@post("/api/devices/labels", access="admin")
def device_labels(req, app):
    """An admin's channel names, tags and aliases of a device: {"target", "device_id", "channels": [{"channel", "name"
    (None: the driver's own), "tags", "aliases" (left out: unchanged)}]}. A single-channel device has channel 1."""
    data = req.data
    target, device_id, channels = data.get("target"), data.get("device_id"), data.get("channels")
    if not app.valid_id(target) or not app.valid_id(device_id) or not isinstance(channels, list) \
            or not 0 < len(channels) <= app.MAX_DEVICE_CHANNELS:
        raise ValueError("Invalid device labels")
    device = next((item for edge in app.controllers_state()["edges"] if edge["id"] == target for item in edge["devices"]
                   if item["id"] == device_id), None)
    if device is None:
        return req.send(404, {"error": "The device was not found.", "code": "unknown_device"})
    known = {channel["index"] for channel in device["channels"]} if isinstance(device.get("channels"), list) else {1}
    rows = []
    for item in channels:
        if not isinstance(item, dict) or item.get("channel") not in known:
            raise ValueError("Unknown channel")
        name = item.get("name")
        if name is not None:
            name = app.valid_name(name)
            if not isinstance(device.get("channels"), list):
                raise ValueError("A single-channel device has no channel name (rename the device)")
        aliases = json.dumps(clean_aliases(item["aliases"]), ensure_ascii=False) if "aliases" in item else None
        rows.append((item["channel"], name, json.dumps(clean_tags(item.get("tags", [])), ensure_ascii=False), aliases))
    split = data.get("split")
    if split is not None and (type(split) is not bool or len(known) < 2):
        raise ValueError("Only a multi-channel device can show its channels as tiles of their own")
    with app.lock, app.db:
        if split is not None:
            if split:
                app.db.execute("INSERT OR IGNORE INTO device_split (target, device_id) VALUES (?, ?)", (target, device_id))
            else:
                app.db.execute("DELETE FROM device_split WHERE target = ? AND device_id = ?", (target, device_id))
        for channel, name, tags, aliases in rows:
            app.db.execute("""INSERT INTO channel_settings (target, device_id, channel, name, tags) VALUES (?, ?, ?, ?, ?)
                ON CONFLICT(target, device_id, channel) DO UPDATE SET name = excluded.name, tags = excluded.tags""",
                           (target, device_id, channel, name, tags))
            if aliases is not None:  # left out: the aliases stay as they were
                app.db.execute("UPDATE channel_settings SET aliases = ? WHERE target = ? AND device_id = ? AND channel = ?",
                               (aliases, target, device_id, channel))
    app.changed()
    return req.send(200, {"ok": True})


@post("/api/devices/apps", access="admin")
def device_apps(req, app):
    """A TV's own app buttons: a package name or a link, a name, an https icon."""
    target, device_id, apps = req.data.get("target"), req.data.get("device_id"), req.data.get("apps")
    if not isinstance(apps, list) or len(apps) > 30 or not all(
            isinstance(item, dict) and isinstance(item.get("app"), str) and APP_ID.fullmatch(item["app"].strip())
            and isinstance(item.get("name"), str) and 0 < len(item["name"].strip()) <= 40
            and (item.get("icon") in (None, "") or isinstance(item["icon"], str) and APP_ICON.fullmatch(item["icon"].strip()))
            for item in apps):
        raise ApiFailure(400, "invalid_apps", "Give up to 30 apps: a package name or a link, a name, an https icon")
    clean = [{"app": item["app"].strip(), "name": item["name"].strip(),
              **({"icon": item["icon"].strip()} if item.get("icon") else {})} for item in apps]
    with app.lock, app.db:
        if not _known_device(app, target, device_id):
            return req.send(404, {"error": "The device was not found."})
        app.db.execute("""INSERT INTO device_apps (target, device_id, apps) VALUES (?, ?, ?)
            ON CONFLICT(target, device_id) DO UPDATE SET apps = excluded.apps""", (target, device_id, json.dumps(clean)))
    app.changed()
    return req.send(200, {"ok": True, "apps": clean})


@post("/api/devices/camera-layout")
def device_camera_layout(req, app):
    """Where a camera's lenses' pictures are on its page: {"target", "device_id", "scope", "layout": {"columns",
    "lenses": [{"channel", "x", "y", "w"}]}} (server/camera_layout.py). "scope": "mine" (default) is the user's own,
    "home" an admin's for everyone without their own; "layout": null removes it (the home's, or the default, again)."""
    target, device_id, layout = req.data.get("target"), req.data.get("device_id"), req.data.get("layout")
    scope = req.data.get("scope", "mine")
    if not app.valid_id(target) or not app.valid_id(device_id) or scope not in ("mine", "home"):
        raise ValueError("Invalid device")
    if scope == "home":
        app.accounts.require_admin(req.user)  # everyone's default
    app.accounts.require(req.user, target, device_id, "view")
    device = next((item for edge in app.controllers_state()["edges"] if edge["id"] == target for item in edge["devices"]
                   if item["id"] == device_id), None)
    if device is None:
        return req.send(404, {"error": "The device was not found.", "code": "unknown_device"})
    lenses = {channel["index"] for channel in device.get("channels") or [] if isinstance(channel, dict)
              and any(isinstance(item, dict) and item.get("type") == "camera" for item in channel.get("capabilities") or [])}
    clean = None if layout is None else clean_layout(layout, lenses)
    table, owner = ("camera_layout", ()) if scope == "home" else ("user_camera_layout", (req.user["id"],))
    columns = "" if scope == "home" else "user_id = ? AND "
    with app.lock, app.db:
        if clean is None:
            app.db.execute("DELETE FROM %s WHERE %starget = ? AND device_id = ?" % (table, columns), (*owner, target, device_id))
        else:
            names = "target, device_id" if scope == "home" else "user_id, target, device_id"
            app.db.execute("""INSERT INTO %s (%s, layout) VALUES (%s) ON CONFLICT(%s) DO UPDATE SET layout = excluded.layout"""
                           % (table, names, ", ".join("?" * (len(owner) + 3)), names), (*owner, target, device_id, json.dumps(clean)))
    app.changed()
    return req.send(200, {"ok": True, "layout": clean})


@post("/api/devices/delete", access="admin")
def delete_device(req, app):
    """A real device its controller manages (the directory removes it there); others cannot be deleted here."""
    target = req.data["target"]
    if not isinstance(target, str):
        raise ValueError("Invalid target")
    if app.directory.owner(req.data.get("device_id")) == target:
        return req.send(200, app.directory.remove(target, req.data["device_id"]))
    with app.lock:
        known = target in app.edge_ids
    return req.send(404, {"error": "The controller was not found." if not known else "The device was not found."})


# ---- controllers ----------------------------------------------------------------------------------------------------

def pairing_offer(req, app, controller_id):
    """A new pairing code and the command to type on the new machine (it reaches this central as the browser did)."""
    code, expires_at = app.pairing.create_code(controller_id)
    base = "http://" + req.headers.get("Host", "")
    if req.headers.get("Host", "").split(":")[0] in ("127.0.0.1", "localhost") and app.args.lan_address:
        # Opened on this machine: the new machine reaches the central on its home network address instead.
        base = "http://%s:%s" % (app.args.lan_address, app.config["central_port"])
    try:
        windows = install_command_windows(base, code)
    except ValueError:
        windows = None  # an address no installer may carry (the browser's Host header): the UI says so
    return {"code": code, "expires_at": expires_at, "command": "curl -fsSL %s/install.sh | sh -s %s" % (base, code),
            "windows_command": windows, "base": base, "lan": not base.startswith(("http://127.0.0.1", "http://localhost"))}


@post("/api/controllers/create", access="admin")
def create_controller(req, app):
    """A simulated controller, or a real machine to pair (with a pairing code)."""
    name = app.valid_name(req.data["name"])
    real = req.data.get("real") is True
    if real:
        app.pairing.require_available()
    controller_id = ("edge-" + uuid.uuid4().hex[:10]) if real else "sim-" + uuid.uuid4().hex
    token = secrets.token_urlsafe(32)
    with app.lock:
        with app.db:
            app.db.execute("INSERT INTO simulated_controllers (id, token, real) VALUES (?, ?, ?)", (controller_id, token, int(real)))
            app.db.execute("INSERT INTO edges (id, seen, devices) VALUES (?, 0, '[]')", (controller_id,))
            app.db.execute("INSERT INTO controller_names (id, name) VALUES (?, ?)", (controller_id, name))
        app.edge_ids.add(controller_id)
        app.credentials["edge_tokens"][controller_id] = token
        if real:
            app.real_edge_ids.add(controller_id)
    app.changed()
    if not real:
        return req.send(201, {"id": controller_id, "name": name})
    return req.send(201, {"id": controller_id, "name": name, **pairing_offer(req, app, controller_id)})


@post("/api/controllers/pairing-code", access="admin")
def pairing_code(req, app):
    controller_id = req.data.get("id")
    if controller_id not in app.real_edge_ids or controller_id in app.fixed_edge_ids:
        return req.send(404, NO_CONTROLLER)
    return req.send(200, {"id": controller_id, **pairing_offer(req, app, controller_id)})


@post("/api/controllers/location", access="admin")
def controller_location(req, app):
    controller_id, location = req.data["id"], req.data.get("location")
    if controller_id not in app.edge_ids:
        return req.send(404, NO_CONTROLLER)
    if location is not None and (not isinstance(location, str) or len(location.strip()) > 120
                                 or any(ord(char) < 32 for char in location)):
        raise ValueError("Invalid location")
    with app.lock, app.db:
        if location is None or not location.strip():
            app.db.execute("DELETE FROM controller_locations WHERE id = ?", (controller_id,))
        else:
            app.db.execute("""INSERT INTO controller_locations (id, location) VALUES (?, ?)
                ON CONFLICT(id) DO UPDATE SET location = excluded.location""", (controller_id, location.strip()))
    app.changed()
    return req.send(200, {"ok": True})


@post("/api/controllers/rename", access="admin")
def rename_controller(req, app):
    name = app.valid_name(req.data["name"])
    controller_id = req.data["id"]
    if not isinstance(controller_id, str):
        raise ValueError("Invalid controller ID")
    if controller_id in app.fixed_edge_ids and controller_id not in app.real_edge_ids:
        return req.send(403, {"error": "The fixed mock controller cannot be renamed.", "code": "fixed"})
    if controller_id not in app.edge_ids:
        return req.send(404, {"error": "The controller was not found."})
    with app.lock, app.db:
        app.db.execute("""INSERT INTO controller_names (id, name) VALUES (?, ?)
            ON CONFLICT(id) DO UPDATE SET name = excluded.name""", (controller_id, name))
    app.changed()
    return req.send(200, {"id": controller_id, "name": name})


@post("/api/controllers/delete", access="admin")
def delete_controller(req, app):
    """A controller added in the app (simulated, or a paired machine): gone with its token, so it cannot connect
    again. A configured one is fixed; one that still manages real devices is kept (hand them over or remove them
    first)."""
    controller_id = req.data["id"]
    if not isinstance(controller_id, str):
        raise ValueError("Invalid target")
    with app.lock:
        if controller_id not in app.edge_ids:
            return req.send(404, {"error": "The controller was not found."})
        if controller_id in app.fixed_edge_ids:
            return req.send(403, {"error": "The fixed mock controller cannot be deleted.", "code": "fixed"})
        created = app.db.execute("SELECT 1 FROM simulated_controllers WHERE id = ?", (controller_id,)).fetchone()
        managed = app.db.execute("SELECT COUNT(*) FROM real_devices WHERE target = ?", (controller_id,)).fetchone()[0]
    if not created:
        return req.send(403, {"error": "This controller cannot be deleted.", "code": "fixed"})
    if managed:
        return req.send(409, {"error": "The controller still has devices: hand them over or remove them first.",
                              "code": "has_devices"})
    with app.lock:
        with app.db:
            for table, column in (("simulated_controllers", "id"), ("edges", "id"), ("controller_names", "id"),
                                  ("controller_locations", "id"), ("grants", "target"), ("device_settings", "target"),
                                  ("widget_layout", "target"), ("user_widget_layout", "target"), ("camera_layout", "target"),
                                  ("user_camera_layout", "target"), ("pairing_codes", "edge_id")):
                app.db.execute("DELETE FROM %s WHERE %s = ?" % (table, column), (controller_id,))
            screens_module.forget_controller(app.db, controller_id)
        app.edge_ids.discard(controller_id)
        app.real_edge_ids.discard(controller_id)
        app.credentials["edge_tokens"].pop(controller_id, None)
        app.edge_systems.pop(controller_id, None)
        ws = app.edge_sockets.get(controller_id)
    if ws is not None:
        try:
            ws.close(1008, "Controller deleted")
        except Exception:
            pass
    print("Controller %s deleted" % controller_id, flush=True)
    app.changed()
    return req.send(200, {"ok": True})
