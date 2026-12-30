import argparse
import base64
import calendar
import collections
import datetime
import errno
import hashlib
import hmac
import ipaddress
import json
import math
import mimetypes
import os
import queue
import re
import secrets
import shutil
import socket
import sqlite3
import sys
import threading
import time
import uuid
from http import HTTPStatus
from http.cookies import CookieError, SimpleCookie
from pathlib import Path
from urllib.parse import parse_qs, unquote, urlsplit

from websockets.exceptions import ConnectionClosed
from websockets.sync.server import serve as serve_websocket

from controller import cluster, updater
from controller import plugins as plugin_standard
from controller.shared import (
    APP_VERSION,
    Handler,
    clean_system_info,
    correct_clock,
    follow_timezone,
    lan_address,
    load_config,
    local_or_private_client,
    serve,
    set_timezone,
    timezone_path,
)
from controller.storage import open_db, rollback_image
from drivers._core import legacy
from drivers._core.catalog import default_catalog
from drivers._core.errors import DriverError
from server import ai_chat as ai_chat_module
from server import ai_guard as ai_guard_module
from server import ai_oauth as ai_oauth_module
from server import ai_policy as ai_policy_module
from server import api_tokens as api_tokens_module
from server import api_v1, event_log, remote, routes
from server import ha_import as ha_import_module
from server import plugins as plugins_module
from server import screens as screens_module
from server import voice as voice_module
from server.accounts import Accounts, ApiFailure
from server.api_router import NoRoute
from server.automations import (
    CLIMATE_CHOICES,
    CLIMATE_SWITCHES,
    Automations,
    climate_capability,
    settable_features,
    swing_capability,
    watchable_features,
)
from server.camera_mirror import CameraMirror
from server.device_directory import DeviceDirectory
from server.home_update import HomeUpdate
from server.labels import apply_labels
from server.mailer import Mailer
from server.pairing import PLATFORMS, Pairing, install_script, install_script_windows
from server.two_factor import TwoFactor

# This module itself: the web UI's routes (server/routes) reach the central's services and state through it.
central = sys.modules[__name__]

parser = argparse.ArgumentParser()
parser.add_argument("--config", default="config.json")
parser.add_argument("--lan-address", type=lan_address, default=None,
                    help="DEV only: also serve the web UI on this private LAN address (plain HTTP, e.g. for testing on a phone)")
# Without --serve this starts the configured central's node (node.py), which runs the central below as its child.
parser.add_argument("--serve", action="store_true", help=argparse.SUPPRESS)
parser.add_argument("--node-id", default=None, help=argparse.SUPPRESS)
parser.add_argument("--epoch", type=int, default=0, help=argparse.SUPPRESS)
parser.add_argument("--reason", choices=("startup", "failover", "handover"), default="startup", help=argparse.SUPPRESS)
parser.add_argument("--restore", metavar="BACKUP_FILE", default=None,
                    help="restore a downloaded backup as this node's central data, then exit (stop the node first)")
args = parser.parse_args()
config_path = Path(args.config).resolve()
config = load_config(config_path)
cluster_settings = cluster.cluster_config(config)
# Addresses the browser UI (HTTP + WebSocket) listens on; the LAN one only when explicitly given.
listen_addresses = ("127.0.0.1",) + ((args.lan_address,) if args.lan_address else ())
# An installed home (tools/home_machine.py, the Raspberry Pi image): the machine is there for this, so it serves the
# home network on whatever address the router gives it. {"hostname": "perecix"} is its name on the network.
home_machine = config.get("home_machine")
installed_home = bool(home_machine)
if home_machine:
    listen_addresses = ("0.0.0.0",)
    follow_timezone(timezone_path(config_path, config))
browser_hosts = frozenset({"localhost", "127.0.0.1"} | ({args.lan_address} if args.lan_address else set()))
edge_ids = set(config["edge_ids"])
fixed_edge_ids = frozenset(edge_ids)
# Controllers on a real machine with real devices only (no mock devices); any machine can be one.
real_edge_ids = set(config.get("real_edge_ids", []))
if not real_edge_ids <= fixed_edge_ids:
    raise ValueError("real_edge_ids must be configured controllers")
fixed_display_names = {
    "edge-home": "Home (mock)",
    "edge-holiday-home": "Holiday home (mock)",
    "edge-home-2": "Home 2",
    "edge-dev": "Dev machine",  # the developer's own machine (the Hungarian UI has its own word for it)
}
if home_machine and config.get("central_edge_id"):
    fixed_display_names[config["central_edge_id"]] = "Perecix Home"  # until its admin gives it another name
if not edge_ids or len(edge_ids) != len(config["edge_ids"]):
    raise ValueError("edge_ids must be nonempty and unique")
# The central is a controller like the others (its own devices), plus the one reachable from outside.
# Its controller runs inside this process and connects like any other one.
preferred_central_id = config.get("central_edge_id")
if preferred_central_id is not None and preferred_central_id not in edge_ids:
    raise ValueError("central_edge_id must be one of edge_ids")
# The node this central runs on (any node can take the role); its controller runs in the node, not here.
central_edge_id = args.node_id or preferred_central_id
if any(item["id"] not in edge_ids for item in cluster_settings["nodes"]):
    raise ValueError("cluster nodes must be configured controllers")
node_config = cluster.node_entry(config, central_edge_id) if central_edge_id else None
if central_edge_id and node_config is None:
    raise ValueError("%s is not a cluster node" % central_edge_id)
if node_config:
    config["central_port"], config["websocket_port"] = node_config["central_port"], node_config["websocket_port"]
    config["central_url"] = "http://127.0.0.1:%s" % node_config["central_port"]
data_paths = cluster.data_paths(config_path, config, central_edge_id)
epoch = args.epoch
credentials = load_config(config_path.parent / config["secrets_file"])
if set(credentials["edge_tokens"]) != edge_ids:
    raise ValueError("Edge credentials do not match configured edge IDs; regenerate credentials")
# A node that took over uses the controllers' tokens it got with the central's data.
credentials["edge_tokens"].update({key: value for key, value in cluster.read_json(data_paths["tokens"], {}).items()
                                   if key in edge_ids})
lock = threading.Lock()
# Browser sessions are stored (as token hashes) in the database, so they move with the central role.
# A controller's heartbeat carries every device's channel model: a home with many multi-channel devices (Shelly)
# needs room (64 KB was too little for ~35 devices).
EDGE_MESSAGE_MAX = 8 * 1024 * 1024
# A device's channels (a driver's DeviceModel): a Hue Bridge has a channel per light, room, sensor and switch.
MAX_DEVICE_CHANNELS = 512
MAX_CHANNELS_JSON = 512 * 1024
SESSION_SECONDS = 12 * 3600
# Changes are refused while the central hands its role to another controller.
handing_over = False
# The data copies sent to the standby controllers: the latest seq and what each controller acknowledged.
replica_seq = 0
replica_acks = {}
replica_lock = threading.Lock()
# Set on every change: the standbys get the new data within about a second, not only every few seconds.
replica_wake = threading.Event()
replica_state = {"changes": None, "at": 0.0, "message": None, "message_seq": 0, "sent": {}}
# Controllers that were online under the previous central (from its last data); used after a takeover.
previously_online = set()
# Answers of a controller to "take over the central role": edge id -> {"event", "ok"}.
promote_waiters = {}
# Remote access (remote.py): the config section, the tunnel, and the stored settings kept in memory too.
remote_config = remote.remote_config(config)
remote_ca_file = (config_path.parent / remote_config["ca_file"]) if remote_config and remote_config.get("ca_file") else None
# Requests from the tunnel carry this (per process) secret: only they may use the public host name.
tunnel_secret = secrets.token_hex(24)
tunnel = None
remote_cache = None
remote_lock = threading.Lock()
# Failed sign-ins: (address, email) -> times, and per address; old ones are dropped after LOGIN_WINDOW.
login_failures = {}
LOGIN_WINDOW, LOGIN_LIMIT, LOGIN_ADDRESS_LIMIT = 15 * 60, 5, 20
edge_sockets = {}
# The last heartbeat of each connected controller, in memory: it is written to the database only when the
# devices change, when the controller leaves, and every HEARTBEAT_WRITE_SECONDS (each write is a database
# change, copied to the standby controllers; on an SD card that adds up).
edge_seen = {}
edge_written = {}
HEARTBEAT_WRITE_SECONDS = 30
# Each controller's last self-report (version, uptime, temperature, disk); kept in memory only.
edge_systems = {}
# Requests (analytics, device settings) waiting for an edge's answer: request id -> {"event", "reply", "edge_id"}.
controller_waiters = {}
revision_lock = threading.Lock()
revision = 0
db = None
directory = None
camera_mirror = None  # CameraMirror: cameras' clips copied to another controller
pairing = None
accounts = None
api_tokens = None  # personal API tokens for /api/v1 (api_tokens.py)
mailer = None
automations = None
ha_imports = ha_import_module.Imports()  # the homes read from a Home Assistant's backup (ha_import.py)
screens = None  # each user's own Screens (screens.py)
events = None  # the event log: who did what and when (event_log.py)
two_factor = None  # two-step sign-in (two_factor.py)
ai_policy = None  # what an AI may do with each function (ai_policy.py)
plugins = None  # the plugins: what is on, where each goes, their packages (plugins.py)
ai_chat = None  # the user's own AI in the assistant's chat (ai_chat.py)
voice = None  # "Hé, Perec" on the central's microphone (voice.py; the wakeword and whisper plugins)
voice_sample = None  # a sample sentence in a chosen voice (the Piper plugin's "Try it")
satellites = None  # the voice satellites in the other rooms (satellites.py)
announce_wav = None  # text -> WAV bytes in the central's voice (Piper, or the machine's own), for announcements
ai_oauth = None  # the user's own AI signing in from the internet (ai_oauth.py)
ai_guard = None  # an AI token's approvals, limits and emergency stop (ai_guard.py)


def browser_host_allowed(host, reached):
    """Whether the browser UI answers to this host name; `reached`: the address of this machine the request came in on.
    An installed home answers to its own name and to that very address, so a foreign name pointed at it (DNS
    rebinding) is still refused."""
    if host in browser_hosts:
        return True
    if not home_machine:
        return False
    name = re.escape(home_machine["hostname"].lower())
    # avahi numbers the second machine of the same name on a network: perecix-2.local
    return host == reached or re.fullmatch(name + r"(-[0-9]{1,3})?(\.local)?", host) is not None


def use_timezone(name):
    """The home's time zone, from the browser of its first admin; a development setup keeps the machine's."""
    if home_machine and set_timezone(timezone_path(config_path, config), name):
        print("Time zone: %s" % name, flush=True)


def use_clock(now):
    """The right time from an admin's browser, for an installed home that has no internet to ask."""
    if home_machine and correct_clock(now):
        print("Clock set from the browser", flush=True)


def origin_of(host, port):
    """The browser's Origin for this central's page: the port is left out when it is HTTP's own."""
    return "http://%s" % host if int(port) == 80 else "http://%s:%s" % (host, port)


def changed():
    global revision
    with revision_lock:
        revision += 1
    replica_wake.set()


def session_token(headers):
    try:
        cookie = SimpleCookie(headers.get("Cookie", ""))
        return cookie["session"].value if "session" in cookie else ""
    except CookieError:
        return ""


def token_hash(token):
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def session_user(token):
    """The signed-in user of a session token, or None."""
    if not token:
        return None
    with lock:
        row = db.execute("SELECT user_id, expires FROM sessions WHERE token_hash = ?", (token_hash(token),)).fetchone()
    if row is None or row["expires"] <= time.time():
        return None
    return accounts.user(row["user_id"])


def start_session(user_id, secure=False):
    token = secrets.token_urlsafe(32)
    now = time.time()
    with lock, db:
        db.execute("DELETE FROM sessions WHERE expires <= ?", (now,))
        db.execute("INSERT INTO sessions (token_hash, user_id, expires) VALUES (?, ?, ?)",
                   (token_hash(token), user_id, now + SESSION_SECONDS))
    replica_wake.set()  # a new sign-in should survive a takeover right after it
    # Over the internet (HTTPS through the tunnel) the cookie is never sent on plain HTTP.
    return {"Set-Cookie": "session=%s; HttpOnly; SameSite=Strict; Path=/; Max-Age=%d%s" % (
        token, SESSION_SECONDS, "; Secure" if secure else "")}


def end_session(token):
    with lock, db:
        db.execute("DELETE FROM sessions WHERE token_hash = ?", (token_hash(token),))


def end_sessions(user_id, keep=None):
    with lock, db:
        db.execute("DELETE FROM sessions WHERE user_id = ? AND token_hash != ?",
                   (user_id, token_hash(keep) if keep else ""))


def initialize_pairing():
    directory = data_paths["dir"] if central_edge_id else config_path.parent / config.get("data_dir", ".")
    service = Pairing(db, lock, config_path.parent, directory, releases=controller_releases)
    service.initialize()
    return service


def initialize_database():
    global db, accounts, mailer, automations, directory, pairing, api_tokens, screens, events, two_factor, camera_mirror, ai_policy, ai_guard, ai_oauth, ai_chat, plugins, voice, voice_sample, announce_wav, satellites
    data_paths["db"].parent.mkdir(parents=True, exist_ok=True)
    db = open_db(data_paths["db"])
    db.row_factory = sqlite3.Row
    with db:
        db.execute("CREATE TABLE IF NOT EXISTS sessions (token_hash TEXT PRIMARY KEY, user_id TEXT NOT NULL, expires REAL NOT NULL)")
        # Which central is the current one (the epoch rises at every change of the role) and which
        # controllers may take the role over (they get a copy of this database).
        db.execute("""CREATE TABLE IF NOT EXISTS cluster_state (id INTEGER PRIMARY KEY CHECK(id = 1), epoch INTEGER NOT NULL,
            central TEXT NOT NULL, since REAL NOT NULL, reason TEXT NOT NULL, previous TEXT)""")
        db.execute("CREATE TABLE IF NOT EXISTS cluster_nodes (id TEXT PRIMARY KEY, standby INTEGER NOT NULL)")
        # Remote access: the home's name at the relays, its token and certificate (moves with the central role).
        db.execute("""CREATE TABLE IF NOT EXISTS remote_access (id INTEGER PRIMARY KEY CHECK(id = 1),
            enabled INTEGER NOT NULL, home TEXT, hostname TEXT, token TEXT, cert TEXT, key TEXT, updated_at REAL)""")
        for item in cluster_settings["nodes"]:
            db.execute("INSERT OR IGNORE INTO cluster_nodes (id, standby) VALUES (?, 1)", (item["id"],))
        before = db.execute("SELECT * FROM cluster_state WHERE id = 1").fetchone()
        if before is None or before["central"] != (central_edge_id or "central"):
            # A new central: remember which one it replaced and why (shown to the admins).
            db.execute("""INSERT OR REPLACE INTO cluster_state (id, epoch, central, since, reason, previous)
                VALUES (1, ?, ?, ?, ?, ?)""", (epoch, central_edge_id or "central", time.time(), args.reason,
                                               before["central"] if before else None))
        else:
            db.execute("UPDATE cluster_state SET epoch = ? WHERE id = 1", (epoch,))
        db.execute("CREATE TABLE IF NOT EXISTS edges (id TEXT PRIMARY KEY, seen REAL NOT NULL, devices TEXT NOT NULL)")
        db.execute("""CREATE TABLE IF NOT EXISTS commands (
            id TEXT PRIMARY KEY, edge_id TEXT NOT NULL, device_id TEXT NOT NULL, on_value INTEGER NOT NULL,
            status TEXT NOT NULL, expires_at REAL NOT NULL, created_at REAL NOT NULL)""")
        command_columns = {row["name"] for row in db.execute("PRAGMA table_info(commands)")}
        if "brightness_value" not in command_columns:
            db.execute("ALTER TABLE commands ADD COLUMN brightness_value INTEGER CHECK(brightness_value BETWEEN 0 AND 100)")
        # General device actions (e.g. a TV remote key) and the controller's failure reason.
        for column in ("action", "params", "error"):
            if column not in command_columns:
                db.execute("ALTER TABLE commands ADD COLUMN %s TEXT" % column)
        # `seen` is the live heartbeat (0 = disconnected); `last_seen` keeps the time of the last report.
        if "last_seen" not in {row["name"] for row in db.execute("PRAGMA table_info(edges)")}:
            db.execute("ALTER TABLE edges ADD COLUMN last_seen REAL")
            db.execute("UPDATE edges SET last_seen = NULLIF(seen, 0)")
        db.execute("CREATE TABLE IF NOT EXISTS rooms (id TEXT PRIMARY KEY, name TEXT NOT NULL)")
        db.execute("""CREATE TABLE IF NOT EXISTS device_settings (
            target TEXT NOT NULL, device_id TEXT NOT NULL, name TEXT NOT NULL, room_id TEXT,
            PRIMARY KEY (target, device_id), FOREIGN KEY (room_id) REFERENCES rooms(id))""")
        db.execute("CREATE TABLE IF NOT EXISTS controller_names (id TEXT PRIMARY KEY, name TEXT NOT NULL)")
        # A TV's own app list (package or link -> name), set by an admin: one tap opens them.
        db.execute("""CREATE TABLE IF NOT EXISTS device_apps (target TEXT NOT NULL, device_id TEXT NOT NULL, apps TEXT NOT NULL,
            PRIMARY KEY (target, device_id))""")
        # Where a camera's lenses' pictures are on its page (an admin's, see server/camera_layout.py).
        db.execute("""CREATE TABLE IF NOT EXISTS camera_layout (target TEXT NOT NULL, device_id TEXT NOT NULL,
            layout TEXT NOT NULL, PRIMARY KEY (target, device_id))""")
        # Where a controller physically is ("Study, under the desk"): typed by an admin, a machine cannot know it.
        db.execute("CREATE TABLE IF NOT EXISTS controller_locations (id TEXT PRIMARY KEY, location TEXT NOT NULL)")
        # Account-level UI preferences (language, location and widget order) as JSON values.
        db.execute("CREATE TABLE IF NOT EXISTS ui_preferences (key TEXT PRIMARY KEY, value TEXT NOT NULL)")
        # Widget size chosen in the UI per device; absent = the device's default size.
        db.execute("""CREATE TABLE IF NOT EXISTS widget_layout (
            target TEXT NOT NULL, device_id TEXT NOT NULL,
            size TEXT NOT NULL CHECK(size IN ('small', 'medium', 'large')),
            PRIMARY KEY (target, device_id))""")
        db.execute("CREATE TABLE IF NOT EXISTS simulated_controllers (id TEXT PRIMARY KEY, token TEXT NOT NULL)")
        # real = 1: a controller on another machine (Mac, PC, Pi), added with a pairing code.
        if "real" not in {row["name"] for row in db.execute("PRAGMA table_info(simulated_controllers)")}:
            db.execute("ALTER TABLE simulated_controllers ADD COLUMN real INTEGER NOT NULL DEFAULT 0")
        for row in db.execute("SELECT id, token, real FROM simulated_controllers"):
            if row["id"] in fixed_edge_ids:
                raise ValueError("Simulated controller ID conflicts with configuration")
            edge_ids.add(row["id"])
            credentials["edge_tokens"][row["id"]] = row["token"]
            if row["real"]:
                real_edge_ids.add(row["id"])
        # The mock cloud's devices are gone (0.36.0): what the central kept of them goes too.
        db.execute("DELETE FROM edges WHERE id = 'cloud'")
        tables = {row["name"] for row in db.execute("SELECT name FROM sqlite_master WHERE type = 'table'")}
        for table in ("device_settings", "widget_layout", "user_widget_layout", "grants", "access_requests", "commands"):
            if table in tables:
                db.execute("DELETE FROM %s WHERE %s = 'cloud'" % (table, "edge_id" if table == "commands" else "target"))
        seen = {row["id"]: row["seen"] for row in db.execute("SELECT id, seen FROM edges")}
        latest = max(seen.values(), default=0)
        # The stored heartbeats are up to HEARTBEAT_WRITE_SECONDS old.
        previously_online.update(edge_id for edge_id, at in seen.items() if at and latest - at < HEARTBEAT_WRITE_SECONDS + 10)
        previous_central = db.execute("SELECT central FROM cluster_state WHERE id = 1").fetchone()
        if previous_central and previous_central["central"] != central_edge_id:
            previously_online.add(previous_central["central"])
        db.execute("UPDATE edges SET seen = 0")
        db.execute("UPDATE commands SET status = 'failed' WHERE status IN ('queued', 'delivered')")
        for edge_id in edge_ids:
            db.execute("INSERT OR IGNORE INTO edges (id, seen, devices) VALUES (?, 0, '[]')", (edge_id,))
    # The key that encrypts the email account's password; kept beside the secrets, never in the database.
    mailer = Mailer(db, lock, data_paths["mail_key"],
                    origin_of(home_machine["hostname"] + ".local", config["central_port"]) if home_machine else config["central_url"])
    mailer.initialize()
    accounts = Accounts(db, lock, config, credentials, changed, catalog, mailer)
    accounts.labels = stored_labels
    api_tokens = api_tokens_module.ApiTokens(db, lock)
    ai_oauth = ai_oauth_module.AiOAuth(db, lock, api_tokens)
    accounts.initialize()
    # After a takeover the controllers reconnect within seconds: the rules wait for them, and a controller
    # that is still offline then is news (it was online under the previous central), so its alerts fire.
    automations = Automations(db, lock, changed, controllers_state, queue_device_command, accounts,
                              takeover=args.reason == "failover")
    automations.initialize()
    events = event_log.EventLog(db, lock)
    events.initialize()
    two_factor = TwoFactor(db, lock, lambda: mailer.fernet)
    two_factor.initialize()
    project = Path(__file__).resolve().parent
    plugins = plugins_module.Plugins(db, lock, [project / "plugins", *(Path(item) for item in config.get("plugin_roots", []))],
                                     Path(config.get("plugin_dist") or project / "dist"), APP_VERSION)
    # The user's own GitHub Copilot in the chat: the `copilot` plugin on the central's own controller (an admin turns it
    # on), its runtime unpacked into the central's data folder at the first use.
    from server import copilot as copilot_module
    own_plugins = plugin_standard.Store(
        plugin_standard.folder_for(config_path, config, central_edge_id or config.get("central_edge_id") or "central"))
    copilot_bridge = copilot_module.Bridge(copilot_module.Runtime(
        data_paths["state"].parent / "copilot", plugin=lambda: own_plugins.path(copilot_module.PLUGIN),
        enabled=lambda: copilot_module.PLUGIN in plugins.enabled()))
    ai_chat = ai_chat_module.AiChat(db, lock, lambda: mailer.fernet, api_tokens, copilot=copilot_bridge)
    # "Hé, Perec": both voice plugins on the central's own controller, turned on; the listening's own settings.

    def voice_plugin(pid):
        return own_plugins.path(pid) if pid in plugins.enabled() else None

    def voice_speak(text):
        """The answer aloud: a Piper voice when that plugin is here, else the machine's own voice."""
        piper = voice_plugin(voice_module.PIPER_PLUGIN)
        if piper is not None:
            try:
                plugin_standard.activate_python(piper)
                return voice_module.piper_say(piper, text, plugins.settings(voice_module.PIPER_PLUGIN))
            except Exception as error:  # the machine's own voice says it then
                print("voice: Piper did not speak: %s" % error, flush=True)
        return voice_module.say(text)

    def voice_sample(settings):
        """A sentence in the chosen (not yet saved) voice and speed, on the central's speaker -> False without Piper."""
        piper = voice_plugin(voice_module.PIPER_PLUGIN)
        if piper is None:
            return False
        name = {"anna": "Anna", "berta": "Berta", "imre": "Imre"}.get(settings.get("voice"), "Anna")
        plugin_standard.activate_python(piper)
        voice_module.piper_say(piper, voice_module.spoken("sample") % name, settings)
        return True
    def announce_wav(text):
        """An announcement (CAST-13) as WAV: a Piper voice when that plugin is here, else the machine's own (macOS),
        else None (no voice on this central)."""
        piper = voice_plugin(voice_module.PIPER_PLUGIN)
        if piper is not None:
            try:
                plugin_standard.activate_python(piper)
                return voice_module.piper_wav(piper, text, plugins.settings(voice_module.PIPER_PLUGIN))
            except Exception as error:  # the machine's own voice says it then
                print("announce: Piper did not speak: %s" % error, flush=True)
        return voice_module.say_wav(text)
    # One Whisper and one "who heard it the clearest" for the central's own microphone and the satellites'.
    from server import satellites as satellites_module
    whisper, arbiter = voice_module.SharedWhisper(), voice_module.Arbiter()
    voice = voice_module.Listener(voice_plugin, lambda: plugins.settings(voice_module.WAKE_PLUGIN), voice_answer,
                                  speak=voice_speak, activate=plugin_standard.activate_python, changed=lambda: changed(),
                                  mute_file=data_paths["state"].parent / "voice-muted", whisper_factory=whisper, arbiter=arbiter)

    def satellite_ears():
        """What makes a satellite's ears (the wake word model, Whisper), or None without the two plugins."""
        wake, whisper_folder = voice_plugin(voice_module.WAKE_PLUGIN), voice_plugin(voice_module.WHISPER_PLUGIN)
        if wake is None or whisper_folder is None:
            return None

        def threshold():
            wanted = plugins.settings(voice_module.WAKE_PLUGIN).get("sensitivity")
            return voice_module.THRESHOLDS.get(wanted, voice_module.THRESHOLDS["medium"])
        return lambda: satellites_module.PluginEars(wake, whisper_folder, whisper, plugin_standard.activate_python, threshold)

    satellites = satellites_module.Satellites(
        db, lock, lambda: mailer.fernet, answer=satellite_answer, plugin_ears=satellite_ears,
        sound=lambda text: announce_wav(text), clip_url=satellite_clip, arbiter=arbiter, changed=lambda: changed(),
        log=lambda text: print(text, flush=True), sim_speed=config.get("satellite_sim_speed", 1.0))  # faster in tests
    satellites.initialize()
    ai_policy = ai_policy_module.AiPolicy(db, lock)
    ai_policy.initialize()
    ai_guard = ai_guard_module.AiGuard(db, lock)
    ai_guard.initialize()
    automations.on_run = automation_ran
    screens = screens_module.Screens(db, lock, accounts, device_keys, changed)
    directory = DeviceDirectory(db, lock, ask_edge, automations, accounts, changed, lambda: mailer.fernet,
                                controller_index, log=lambda text: print(text, flush=True))
    automations.camera_pictures = lambda target, device_id: directory.camera(target, device_id, "events").get("pictures")
    directory.initialize()
    camera_mirror = CameraMirror(db, lock, directory, lambda: controllers_state()["edges"],
                                 log=lambda text: print(text, flush=True))
    camera_mirror.initialize()
    pairing = initialize_pairing()


def device_keys():
    """(target, device id) of every device now, and (target, "<id>#<n>") of each channel, for the Screens' tiles."""
    keys = set()
    for edge in controllers_state()["edges"]:
        for device in edge["devices"]:
            keys.add((edge["id"], device["id"]))
            for channel in device.get("channels") or [] if isinstance(device.get("channels"), list) else []:
                if isinstance(channel, dict) and type(channel.get("index")) is int:
                    keys.add((edge["id"], "%s#%d" % (device["id"], channel["index"])))
    return keys


def controller_index():
    """Every controller's name and whether it is online (for handing devices over)."""
    return {edge["id"]: {"name": edge["name"], "online": edge["online"]} for edge in controllers_state()["edges"]}


def command_dict(row):
    command = {"id": row["id"], "edge_id": row["edge_id"], "device_id": row["device_id"],
               "status": row["status"], "expires_at": row["expires_at"], "created_at": row["created_at"]}
    if row["action"] is not None:
        command["action"] = row["action"]
        command["params"] = json.loads(row["params"] or "{}")
    elif row["brightness_value"] is None:
        command["on"] = bool(row["on_value"])
    else:
        command["brightness"] = row["brightness_value"]
    if row["error"]:
        command["error"] = row["error"]
    return command


def expire_commands(now):
    db.execute("UPDATE commands SET status = 'expired' WHERE status IN ('queued', 'delivered') AND expires_at <= ?", (now,))


def stored_labels(target, device_id):
    """{channel: [tags]} of a device, as the admins set them (for access by tag)."""
    with lock:
        rows = db.execute("SELECT channel, tags FROM channel_settings WHERE target = ? AND device_id = ?",
                          (target, device_id)).fetchall()
    return {row["channel"]: json.loads(row["tags"]) for row in rows}


# An app a TV opens: its package name (com.example.app) or a link with a scheme (https://…, plex://…).


def event_names(target, device_id=None):
    """(controller name, device name) for the event log, as they are now (a later rename does not change it)."""
    if not target:
        return None, None
    with lock:
        row = db.execute("SELECT devices FROM edges WHERE id = ?", (target,)).fetchone()
        name_row = db.execute("SELECT name FROM controller_names WHERE id = ?", (target,)).fetchone()
    controller = (name_row["name"] if name_row else None) or fixed_display_names.get(target) or target
    device = None
    if row is not None and device_id:
        device = next((item.get("name") for item in json.loads(row["devices"] or "[]") if item.get("id") == device_id), None)
    return controller, device


def automation_ran(source, item, started_by, ok):
    """An automation started by its trigger (one started by hand is recorded with its request)."""
    if started_by is None and events is not None:
        events.record("automation", "%s_triggered" % source, actor=item["name"], source="automation", ok=ok,
                      details={"id": item["id"]})


def controllers_state():
    """Every controller and device with live state, plus the recent commands (no per-user data)."""
    now = time.time()
    with lock, db:
        expire_commands(now)
        rows = {row["id"]: row for row in db.execute("SELECT * FROM edges")}
        names = {row["id"]: row["name"] for row in db.execute("SELECT id, name FROM controller_names")}
        locations = {row["id"]: row["location"] for row in db.execute("SELECT id, location FROM controller_locations")}
        simulated_ids = {row["id"] for row in db.execute("SELECT id FROM simulated_controllers")}
        edge_data = [{"id": edge_id,
                      "name": names.get(edge_id) or fixed_display_names.get(edge_id, edge_id) if edge_id in real_edge_ids
                      else fixed_display_names.get(edge_id, names.get(edge_id, edge_id)) if edge_id in fixed_edge_ids
                      else names.get(edge_id, edge_id),
                      "created_in_ui": edge_id in simulated_ids,
                      "real": edge_id in real_edge_ids,
                      "fixed": edge_id in fixed_edge_ids,
                      "central": edge_id == central_edge_id,
                      "online": now - edge_seen.get(edge_id, 0) < 6,
                      # Only once it is gone: a reachable controller's heartbeat time would change the state
                      # every few seconds for nothing (the UI says "now" for an online controller).
                      "last_seen": None if now - edge_seen.get(edge_id, 0) < 6 else rows[edge_id]["last_seen"] or rows[edge_id]["seen"] or None,
                      "system": edge_systems.get(edge_id),
                      "location": locations.get(edge_id),
                      "devices": json.loads(rows[edge_id]["devices"])} for edge_id in sorted(edge_ids)]
        settings = {(row["target"], row["device_id"]): row for row in db.execute("SELECT * FROM device_settings")}
        split = {(row["target"], row["device_id"]) for row in db.execute("SELECT target, device_id FROM device_split")}
        own_apps = {(row["target"], row["device_id"]): json.loads(row["apps"]) for row in db.execute("SELECT * FROM device_apps")}
        lens_layouts = {(row["target"], row["device_id"]): json.loads(row["layout"]) for row in db.execute("SELECT * FROM camera_layout")}
        labels = {}
        for row in db.execute("SELECT * FROM channel_settings"):
            labels.setdefault((row["target"], row["device_id"]), {})[row["channel"]] = (
                row["name"], json.loads(row["tags"]), json.loads(row["aliases"] or "[]"))
        for edge in edge_data:
            for device in edge["devices"]:
                device.setdefault("online", True)
                setting = settings.get((edge["id"], device["id"]))
                if setting:
                    device["name"] = setting["name"]
                apply_labels(device, labels.get((edge["id"], device["id"]), {}))
                if (edge["id"], device["id"]) in own_apps:
                    device["custom_apps"] = own_apps[(edge["id"], device["id"])]
                if (edge["id"], device["id"]) in lens_layouts:
                    device["camera_layout"] = lens_layouts[(edge["id"], device["id"])]
                if (edge["id"], device["id"]) in split and len(device.get("channels") or []) > 1:
                    device["split"] = True  # its channels are tiles of their own
        recent = db.execute("SELECT * FROM commands ORDER BY rowid DESC LIMIT 50").fetchall()
        return {"edges": edge_data, "commands": [command_dict(row) for row in reversed(recent)]}


def load_remote():
    """Reads the stored remote access settings into memory (the tunnel asks for them often)."""
    global remote_cache
    with lock:
        row = db.execute("SELECT * FROM remote_access WHERE id = 1").fetchone()
    with remote_lock:
        remote_cache = dict(row) if row and row["token"] else None


def remote_settings():
    """For the tunnel: the home's name, token and certificate while remote access is on, else None."""
    with remote_lock:
        return remote_cache if remote_cache and remote_cache["enabled"] else None


def remote_url(hostname):
    port = remote_config["public_port"]
    return "https://%s%s" % (hostname, "" if port == 443 else ":%s" % port)


def describe_remote():
    with remote_lock:
        stored = dict(remote_cache) if remote_cache else None
    if not remote_config:
        return {"available": False}
    return {"available": True, "enabled": bool(stored and stored["enabled"]),
            "url": remote_url(stored["hostname"]) if stored else None,
            "since": stored["updated_at"] if stored else None,
            "relays": tunnel.describe() if tunnel else []}


REMOTE_MESSAGES = {
    "no_device_claim": "This Pi has no device code (the code on its label), so it cannot register.",
    "unknown_device": "The remote access server does not know this device.",
    "unauthorized": "The remote access server did not accept the home's identity.",
    "relay_unreachable": "The remote access server cannot be reached right now.",
}


def remote_failure(error):
    return ApiFailure(502 if error.code == "relay_unreachable" else 409, error.code,
                      REMOTE_MESSAGES.get(error.code, "The remote access server refused the request."))


def store_remote(registered, enabled=True):
    with lock, db:
        db.execute("""INSERT OR REPLACE INTO remote_access (id, enabled, home, hostname, token, cert, key, updated_at)
            VALUES (1, ?, ?, ?, ?, ?, ?, ?)""", (int(enabled), registered["home"], registered["hostname"],
                                                registered["token"], registered["cert"], registered["key"], time.time()))
    load_remote()
    changed()


def set_remote(data):
    """Turns remote access on or off. The first time the home registers at the relays with this Pi's label
    (serial + claim code) and gets a random address from them; it is not chosen here."""
    if not remote_config:
        raise ApiFailure(404, "not_available", "Remote access is not set up in this installation.")
    enabled = data.get("enabled")
    if type(enabled) is not bool or set(data) - {"enabled"}:
        raise ValueError("Invalid remote access settings")
    with remote_lock:
        stored = dict(remote_cache) if remote_cache else None
    if enabled and stored is None:
        try:
            registered = remote.register(remote_config, remote_ca_file,
                                         credentials.get("devices", {}).get(central_edge_id))
        except remote.RemoteError as error:
            raise remote_failure(error)
        store_remote(registered)
        print("Remote access on: %s" % remote_url(registered["hostname"]), flush=True)
    elif stored is not None:
        with lock, db:
            db.execute("UPDATE remote_access SET enabled = ? WHERE id = 1", (int(enabled),))
        load_remote()
        changed()
        print("Remote access %s" % ("on" if enabled else "off"), flush=True)
    return describe_remote()


def rotate_remote():
    """A new random address (e.g. if the old one got into the wrong hands); the old one stops for good."""
    with remote_lock:
        stored = dict(remote_cache) if remote_cache else None
    if not remote_config or stored is None:
        raise ApiFailure(409, "not_registered", "Remote access is not turned on yet.")
    try:
        registered = remote.rotate(remote_config, remote_ca_file, stored["home"], stored["token"])
    except remote.RemoteError as error:
        raise remote_failure(error)
    store_remote(registered, enabled=bool(stored["enabled"]))
    print("Remote access: new address %s (the old one is retired)" % remote_url(registered["hostname"]), flush=True)
    return describe_remote()


USAGE_DAYS = 30
USAGE_MINUTES = 60
USAGE_CACHE_SECONDS = 10
usage_cache = {"at": 0.0, "home": None, "value": None}


def summarize_usage(reports, now=None):
    """The relays' hourly counts (UTC) added up into this Pi's local days: today, this month, the last 30 days
    and each relay's share of this month."""
    now = now or time.time()
    today = datetime.datetime.fromtimestamp(now).date()
    first_day = today - datetime.timedelta(days=USAGE_DAYS - 1)
    days = {first_day + datetime.timedelta(days=offset): [0, 0] for offset in range(USAGE_DAYS)}
    month, today_total, relays = [0, 0, 0], [0, 0, 0], []
    for report in reports:
        share = [0, 0]
        for hour, value in report["hours"].items():
            try:
                moment = datetime.datetime.strptime(hour, "%Y-%m-%dT%H").replace(tzinfo=datetime.timezone.utc)
                down, up, connections = (int(number) for number in value[:3])
            except (ValueError, TypeError):
                continue
            day = moment.astimezone().date()
            if day in days:
                days[day][0] += down
                days[day][1] += up
            if (day.year, day.month) == (today.year, today.month):
                month[0] += down
                month[1] += up
                month[2] += connections
                share[0] += down
                share[1] += up
            if day == today:
                today_total[0] += down
                today_total[1] += up
                today_total[2] += connections
        relays.append({"name": report["name"], "ok": report["ok"], "error": report["error"],
                       "down": share[0], "up": share[1]})
    # The last hour, minute by minute (the relays keep these in memory only), ending with the current minute.
    current = int(now // 60) * 60
    minutes = {current - 60 * offset: [0, 0] for offset in range(USAGE_MINUTES)}
    for report in reports:
        for minute, value in report.get("minutes", {}).items():
            try:
                start = calendar.timegm(time.strptime(minute, "%Y-%m-%dT%H:%M"))
                down, up = int(value[0]), int(value[1])
            except (ValueError, TypeError, IndexError):
                continue
            if start in minutes:
                minutes[start][0] += down
                minutes[start][1] += up
    as_dict = lambda value: {"down": value[0], "up": value[1], "connections": value[2]}
    return {"registered": True, "measured_at": now, "month": as_dict(month), "today": as_dict(today_total),
            "days": [{"date": day.isoformat(), "down": value[0], "up": value[1]} for day, value in sorted(days.items())],
            "minutes": [{"start": start, "down": value[0], "up": value[1]} for start, value in sorted(minutes.items())],
            "relays": relays}


def remote_usage():
    """Remote traffic of this home as counted by the relays (the Pi cannot change these numbers)."""
    if not remote_config:
        raise ApiFailure(404, "not_available", "Remote access is not set up in this installation.")
    with remote_lock:
        stored = dict(remote_cache) if remote_cache else None
    if stored is None:
        return {"registered": False}
    now = time.time()
    with remote_lock:
        if usage_cache["home"] == stored["home"] and now - usage_cache["at"] < USAGE_CACHE_SECONDS:
            return usage_cache["value"]
    value = summarize_usage(remote.usage(remote_config, remote_ca_file, stored["home"], stored["token"]), now)
    with remote_lock:
        usage_cache.update(at=now, home=stored["home"], value=value)
    return value


def login_allowed(address, email):
    now = time.time()
    with lock:
        for key in [key for key, times in login_failures.items() if not times or now - times[-1] > LOGIN_WINDOW]:
            del login_failures[key]
        for_pair = [t for t in login_failures.get((address, email), []) if now - t < LOGIN_WINDOW]
        for_address = [t for t in login_failures.get(address, []) if now - t < LOGIN_WINDOW]
    return len(for_pair) < LOGIN_LIMIT and len(for_address) < LOGIN_ADDRESS_LIMIT


def login_failed(address, email):
    with lock:
        login_failures.setdefault((address, email), []).append(time.time())
        login_failures.setdefault(address, []).append(time.time())


def step_down(why):
    """Ends this central (its node keeps running as a controller); used after a handover or when a newer
    central exists. The exit code tells the node it was deliberate."""
    print("Central stepping down: %s" % why, flush=True)
    os._exit(cluster.EXIT_STEPPED_DOWN)


def standby_ids():
    with lock:
        return {row["id"] for row in db.execute("SELECT id FROM cluster_nodes WHERE standby = 1")}


def mail_key_bytes():
    try:
        return data_paths["mail_key"].read_bytes().strip()
    except OSError:
        return None


def current_bundle(seq):
    with lock:
        image = rollback_image(db)
        tokens = dict(credentials["edge_tokens"])
    return cluster.make_bundle(image, mail_key_bytes(), tokens, epoch, seq, central_edge_id, time.time())


def replicate(only=None, force=False):
    """Sends the central's current data to the standby controllers that do not have it yet; returns the seq.
    A new copy is made when the data changed (at most once a second) or every 30 seconds."""
    global replica_seq
    with replica_lock:
        standby = standby_ids()
        with lock:
            targets = {edge_id: ws for edge_id, ws in edge_sockets.items()
                       if edge_id in standby and edge_id != central_edge_id and (only is None or edge_id == only)}
            changes = db.total_changes
        fresh = force or replica_state["changes"] != changes or time.time() - replica_state["at"] > 30
        if fresh and (targets or replica_state["message"] is None):
            replica_seq += 1
            bundle = current_bundle(replica_seq)
            replica_state.update(changes=changes, at=time.time(), message_seq=replica_seq,
                                 message=json.dumps({"type": "replica", "bundle": bundle}))
            # This node's own copy is the live database; its version is what the other nodes compare with.
            cluster.write_json(data_paths["state"].with_name("replica.json"),
                               {"epoch": epoch, "seq": replica_seq, "central": central_edge_id, "created_at": time.time()})
        seq = replica_state["message_seq"]
        for edge_id, ws in targets.items():
            if replica_state["sent"].get(edge_id) == seq:
                continue
            try:
                ws.send(replica_state["message"])
                replica_state["sent"][edge_id] = seq
            except ConnectionClosed:
                pass
        return seq


def replication_loop():
    while True:
        replica_wake.wait(2)
        replica_wake.clear()
        try:
            replicate()
        except Exception as error:  # the copies must keep going
            print("Replication failed: %s" % error, flush=True)
        time.sleep(1)  # at most one copy a second


def handover(target):
    """Hands the central role to a standby controller: changes stop, it gets the very latest data, takes over,
    and this central ends. The browsers and controllers find the new central by themselves."""
    global handing_over
    if not valid_id(target):
        raise ValueError("Invalid controller")
    with lock:
        row = db.execute("SELECT standby FROM cluster_nodes WHERE id = ?", (target,)).fetchone()
        ws = edge_sockets.get(target)
        if row is None:
            raise ApiFailure(404, "unknown_controller", "This controller cannot take over the central's role.")
        if target == central_edge_id:
            raise ApiFailure(409, "already_central", "This controller is the central already.")
        if not row["standby"]:
            raise ApiFailure(409, "not_standby", "The controller is not marked as a standby central.")
        if ws is None:
            raise ApiFailure(409, "controller_offline", "The controller is offline.")
        if handing_over:
            raise ApiFailure(409, "handover_running", "The handover is already in progress.")
        handing_over = True
    waiter = {"event": threading.Event(), "ok": False}
    try:
        seq = replicate(only=target, force=True)
        deadline = time.monotonic() + 8
        while (replica_acks.get(target) or {}).get("seq") != seq:
            if time.monotonic() > deadline:
                raise ApiFailure(504, "handover_timeout", "The controller did not confirm the data.")
            time.sleep(0.05)
        promote_waiters[target] = waiter
        ws.send(json.dumps({"type": "promote", "epoch": epoch + 1, "seq": seq}))
        if not waiter["event"].wait(5) or not waiter["ok"]:
            raise ApiFailure(502, "handover_refused", "The controller did not take over the central's role.")
    except ConnectionClosed:
        handing_over = False
        raise ApiFailure(409, "controller_offline", "The controller is offline.")
    except BaseException:
        handing_over = False
        raise
    finally:
        promote_waiters.pop(target, None)
    print("Central role handed over to %s (epoch %s)" % (target, epoch + 1), flush=True)
    threading.Timer(1.0, step_down, args=("handed over to %s" % target,)).start()
    return {"ok": True, "central": target, "central_port": cluster.node_entry(config, target)["central_port"]}


def cluster_view(user):
    """Where the central role is. Everyone gets the addresses to look for it after a change; admins
    also the details (which controller, since when and why, standbys and their latest copies)."""
    with lock:
        row = db.execute("SELECT * FROM cluster_state WHERE id = 1").fetchone()
        standby = {item["id"]: bool(item["standby"]) for item in db.execute("SELECT * FROM cluster_nodes")}
    view = {"epoch": epoch, "nodes": [{"central_port": item["central_port"]} for item in cluster_settings["nodes"]]}
    if user["role"] != "admin":
        return view
    for entry, item in zip(view["nodes"], cluster_settings["nodes"]):
        ack = replica_acks.get(item["id"])
        entry.update(id=item["id"], standby=standby.get(item["id"], False),
                     # In 30 s steps: every acknowledged copy would otherwise change the state (the UI says
                     # "within a minute" for a fresh one).
                     replica_at=ack["at"] // 30 * 30 if ack and item["id"] != central_edge_id else None)
    view.update(central=central_edge_id, since=row["since"] if row else None, reason=row["reason"] if row else "startup",
                previous=row["previous"] if row else None, automatic=cluster_settings["automatic"],
                failover_seconds=cluster_settings["failover_seconds"])
    return view


def announce_takeover():
    """After a takeover the admins get an alert naming the controllers that did not come back."""
    time.sleep(12)
    try:
        state = controllers_state()
        names = {edge["id"]: edge["name"] for edge in state["edges"]}
        offline = [names[edge["id"]] for edge in state["edges"] if edge["id"] in previously_online and not edge["online"]]
        admins = [user["id"] for user in accounts.users() if user["role"] == "admin"]
        accounts.notify(admins, "failover", {"name": names.get(central_edge_id, central_edge_id),
                                             "target_name": ", ".join(offline) or "–"})
        print("Takeover announced to %d admin(s); offline: %s" % (len(admins), ", ".join(offline) or "none"), flush=True)
    except Exception as error:
        print("Takeover alert failed: %s" % error, flush=True)


def watch_parent():
    """The node keeps this process's stdin open; when the node ends (even killed), so does the central."""
    try:
        while sys.stdin.buffer.read(1024):
            pass
    except (OSError, ValueError):
        pass
    os._exit(0)


def snapshot(user):
    """The live state as one user sees it: only what they may access, with their own layout and preferences."""
    state = accounts.filter_state(controllers_state(), user)
    with lock:
        state["layout"] = {f'{row["target"]}/{row["device_id"]}': row["size"] for row in db.execute(
            "SELECT * FROM user_widget_layout WHERE user_id = ?", (user["id"],))}
        state["camera_layouts"] = {f'{row["target"]}/{row["device_id"]}': json.loads(row["layout"]) for row in db.execute(
            "SELECT * FROM user_camera_layout WHERE user_id = ?", (user["id"],))}
        state["preferences"] = {row["key"]: json.loads(row["value"]) for row in db.execute(
            "SELECT * FROM user_preferences WHERE user_id = ?", (user["id"],))}
    state.update(accounts.account_state(user))
    state["scenes"] = automations.visible_scenes(user)
    # Automations the central stopped for running too often: shown on the overview to whom it concerns.
    state["blocked_automations"] = automations.blocked_for(user)
    # What the user's AI asks and waits for their approval (the approval cards), and whether their AI is stopped.
    state["ai"] = {"approvals": ai_guard.pending(user["id"]), "stopped": ai_guard.stopped(user["id"])}
    state["websocket_port"] = config["websocket_port"]
    state["cluster"] = cluster_view(user)
    state["software"] = software_state()
    # Turned-on plugins the central lacks (yet): everyone sees what is not available and why (installing, no internet).
    state["plugin_notice"] = plugins.central_notice(state["edges"], edge_systems, central_edge_id) if plugins else []
    # Whether the central's microphone listens (everyone sees it), and what it heard and answered last (admins).
    if voice is not None:
        found = voice.status()
        state["voice"] = found if user.get("role") == "admin" else {"state": found["state"]}
        speaker = voice_user()
        if not speaker or speaker["id"] != user["id"]:  # only the voice's own user's chat opens on "Hé, Perec"
            state["voice"].pop("woke_at", None)
    if satellites is not None:  # where the home's other microphones are, and whether they listen (everyone sees it)
        state["satellites"] = satellites.status(user.get("role") == "admin")
    return state


def climate_choices(device):
    """What an automation may set on an air conditioner: its own lists (fan, louvres, presets) and the switches it
    reports (the others it does not have)."""
    item = climate_capability(device) or {}
    options, state = item.get("options") or {}, item.get("state") or {}
    return {**{listed: list(options[listed]) for listed in CLIMATE_CHOICES.values() if isinstance(options.get(listed), list)},
            "modes": [mode for mode in options.get("modes") or [] if mode != "off"],
            "switches": [name for name in CLIMATE_SWITCHES if state.get(name) is not None]}


def channel_events(channel):
    """A channel's button events (an automation can start from them): {"events": [...]}, or {} when it has none."""
    for item in channel.get("capabilities") or []:
        if item.get("type") == "event" and isinstance((item.get("options") or {}).get("events"), list):
            return {"events": list(item["options"]["events"])}
    return {}


def swing_choices(device):
    """What an automation may set on a baby swing while it runs: its own motion patterns and sound tracks."""
    options = (swing_capability(device) or {}).get("options") or {}
    return {key: list(options[key]) for key in ("patterns", "tracks") if isinstance(options.get(key), list)}


def catalog():
    """Names of every controller and device, e.g. for access requests and the admin's permission editor."""
    state = controllers_state()
    entries = [{"target": edge["id"], "name": edge["name"], "online": edge["online"],
                "devices": [{"id": device["id"], "name": device["name"], "kind": device.get("kind"),
                             # a plug that measures its power (it can start automations by it)
                             "metered": bool(device.get("meter")), "tags": device.get("tags") or [],
                             # a switch-kind device that is a light (a dimmer, a bulb): its brightness too
                             **({"dimmable": True} if device.get("kind") == "switch" and "brightness" in device else {}),
                             # what an automation may set on it besides on/off (its settings, buttons, effects)
                             "driver": device.get("driver"),
                             **({"features": settable_features(device)} if settable_features(device) else {}),
                             # what a condition may watch on it (any channel's reading or state)
                             **({"readings": watchable_features(device)} if watchable_features(device) else {}),
                             # a multi-channel device's channels (access can be given to one of them)
                             **({"channels": [{"index": channel["index"], "name": channel.get("name"),
                                               "tags": channel.get("tags") or [], **channel_events(channel)}
                                              for channel in device["channels"]]}
                                if isinstance(device.get("channels"), list) and (len(device["channels"]) > 1 or any(
                                    channel_events(channel) for channel in device["channels"])) else {}),
                             **({"climate": climate_choices(device)} if device.get("kind") == "climate" else {}),
                             **({"swing": swing_choices(device)} if device.get("kind") == "baby_swing" else {})}
                            for device in edge["devices"]]}
               for edge in state["edges"]]
    return entries


def valid_name(value):
    if not isinstance(value, str) or not value.strip() or len(value.strip()) > 80:
        raise ValueError("The name must be 1–80 characters long")
    return value.strip()


def dispatch_edge(edge_id):
    with lock, db:
        ws = edge_sockets.get(edge_id)
        if ws is None:
            return
        expire_commands(time.time())
        # Commands of a device being handed over wait; they go to its new controller afterwards.
        rows = [row for row in db.execute("SELECT * FROM commands WHERE edge_id = ? AND status = 'queued' ORDER BY rowid",
                                          (edge_id,)).fetchall() if row["device_id"] not in directory.holding]
        for row in rows:
            db.execute("UPDATE commands SET status = 'delivered' WHERE id = ?", (row["id"],))
        outgoing = [dict(command_dict(row), status="delivered") for row in rows]
    for command in outgoing:
        try:
            ws.send(json.dumps({"type": "command", "command": command}))
        except ConnectionClosed:
            break
    if outgoing:
        changed()


def update_edge(edge_id, message):
    devices, results = message["devices"], message["results"]
    if not isinstance(devices, list) or not isinstance(results, list):
        raise ValueError("Invalid edge heartbeat")
    for device in devices:
        if not isinstance(device, dict) or not isinstance(device.get("id"), str) or not isinstance(device.get("name"), str):
            raise ValueError("Invalid device state")
        if type(device.get("online", True)) is not bool:
            raise ValueError("Invalid device availability")
        device.setdefault("online", True)
        if device.get("kind") == "weather_station":
            readings = device.get("readings")
            if readings is None:
                continue
            bounds = {
                "temperature_c": (-100, 100), "humidity_percent": (0, 100),
                "pressure_hpa": (800, 1200), "wind_speed_kmh": (0, 500),
                "wind_direction_degrees": (0, 360), "rainfall_mm_per_hour": (0, 1000),
                "measured_at": (0, 10 ** 12),
            }
            if not isinstance(readings, dict) or any(
                type(readings.get(key)) not in (int, float) or not low <= readings[key] <= high
                or not math.isfinite(readings[key]) for key, (low, high) in bounds.items()
            ):
                raise ValueError("Invalid weather readings")
            continue
        job = device.get("job")
        if job is not None and (not isinstance(job, dict) or len(json.dumps(job)) > 2000):
            raise ValueError("Invalid device job")
        # A simulated device's "physical" events (its full view's "Simulation"): ids and their names.
        simulations = device.get("simulations")
        if simulations is not None and (not isinstance(simulations, list) or len(simulations) > 40 or any(
                not isinstance(item, dict) or not isinstance(item.get("id"), str) or not 0 < len(item["id"]) <= 64
                or not isinstance(item.get("label"), dict) or any(not isinstance(text, str) or len(text) > 120
                                                                  for text in item["label"].values())
                for item in simulations) or len(json.dumps(simulations)) > 8000):
            raise ValueError("Invalid device simulations")
        if "paired" in device and type(device["paired"]) is not bool:
            raise ValueError("Invalid pairing state")
        # When it last reported (a sensor's freshness on its tile): a time, or none yet.
        if device.get("reported_at") is not None and (type(device["reported_at"]) not in (int, float)
                                                      or not 0 < device["reported_at"] < 1e11):
            raise ValueError("Invalid report time")
        # A sleeping device's writes waiting for its wake: their addresses on it ("1/button#2").
        queued = device.get("queued")
        if queued is not None and (not isinstance(queued, list) or len(queued) > 40 or any(
                not isinstance(item, str) or not re.fullmatch(r"\d{1,3}/[a-z_:]{1,40}(#\d{1,4})?", item) for item in queued)):
            raise ValueError("Invalid queued writes")
        if device.get("kind") == "tv" and device.get("real") is True:
            # A real TV tells what it knows: unknown values are null (no channel or input over the network).
            maybe = lambda name, kinds: device.get(name) is None or type(device[name]) in kinds  # noqa: B023 (called at once, in this round)
            if not maybe("on", (bool,)) or not maybe("muted", (bool,)) or not maybe("volume", (int,)) \
                    or (device.get("volume") is not None and not 0 <= device["volume"] <= 100) \
                    or device.get("channel") is not None or device.get("input") is not None \
                    or not maybe("app", (str,)) or len(device.get("app") or "") > 80 \
                    or type(device.get("protected", False)) is not bool or device.get("problem") not in (None, "not_paired") \
                    or device.get("state_source", "reported") not in ("estimated", "reported"):
                raise ValueError("Invalid TV state")
            continue
        if device.get("kind") == "tv":
            raise ValueError("Invalid TV state")  # every TV is reached through its driver now
        # A media player, an air conditioner, a baby swing, a key finder, a camera, or a contributed driver's device
        # with nothing to switch (registry.kind_of: "sensor", "device"; e.g. a P1 meter): what it does is on its
        # channels (checked below); `on` may be unknown.
        player = device.get("kind") in ("media_player", "climate", "baby_swing", "key_finder", "camera", "sensor", "device")
        # A device just added has no channels yet (its first read is under way): not an error, it comes next.
        if player and (device.get("channels") is not None and not isinstance(device["channels"], list)
                       or device.get("on") is not None and type(device["on"]) is not bool):
            raise ValueError("Invalid %s state" % device["kind"].replace("_", " "))
        if not player and (device.get("kind") not in ("lamp", "switch") or type(device.get("on")) is not bool):
            raise ValueError("Invalid device state")
        # Real devices: whether it may be switched at all, and what a smart plug measures.
        if type(device.get("protected", False)) is not bool or type(device.get("real", False)) is not bool \
                or type(device.get("waiting", False)) is not bool \
                or device.get("problem") not in (None, "wrong_key", "unreachable", "auth_failed",
                                                 *(("not_paired",) if device.get("kind") == "climate" else ())):
            raise ValueError("Invalid device flags")
        meter = device.get("meter")
        if meter is not None and (not isinstance(meter, dict) or set(meter) - {"power_w", "voltage_v", "current_ma"} or any(
                value is not None and (type(value) not in (int, float) or not math.isfinite(value) or not 0 <= value <= 100000)
                for value in meter.values())):
            raise ValueError("Invalid device meter")
        if "brightness" in device and (device["kind"] not in ("lamp", "switch") or type(device["brightness"]) is not int
                                       or not 0 <= device["brightness"] <= 100):
            raise ValueError("Invalid device brightness")
        if "color" in device and (device["kind"] != "lamp" or not isinstance(device["color"], str)
                                  or not re.fullmatch(r"#[0-9a-f]{6}", device["color"])):
            raise ValueError("Invalid device colour")
        if device.get("effect") is not None and (not isinstance(device["effect"], str)
                                                 or not re.fullmatch(r"[a-z_]{1,32}", device["effect"])):
            raise ValueError("Invalid device effect")
        if "effect_speed" in device and (type(device["effect_speed"]) is not int or not 1 <= device["effect_speed"] <= 100):
            raise ValueError("Invalid device effect speed")
        if "channels" in device:
            # A device's own channel model (a driver's DeviceModel): checked against the catalogue, bounded.
            channels = device["channels"]
            if not isinstance(channels, list) or not 1 <= len(channels) <= MAX_DEVICE_CHANNELS \
                    or len(json.dumps(channels)) > MAX_CHANNELS_JSON:
                raise ValueError("Invalid device channels")
            try:
                for channel in legacy.describe(device).channels:
                    for item in channel.capabilities:
                        default_catalog().check_instance(item)
            except (DriverError, KeyError, TypeError, ValueError):
                raise ValueError("Invalid device channels")
    if any(not isinstance(result, dict) or not isinstance(result.get("id"), str) or type(result.get("ok")) is not bool
           or not isinstance(result.get("error", ""), str) or len(result.get("error", "")) > 64 for result in results):
        raise ValueError("Invalid result")
    # A device handed to another controller is not this one's any more (it lets it go soon).
    devices = directory.reconcile(edge_id, devices)
    # Older controllers send no self-report; theirs simply stays unknown.
    system = clean_system_info(message["system"]) if message.get("system") is not None else None
    with lock, db:
        if system is not None:
            edge_systems[edge_id] = system
        now = time.time()
        previous = db.execute("SELECT devices FROM edges WHERE id = ?", (edge_id,)).fetchone()
        devices_json = json.dumps(devices)
        devices_changed = previous["devices"] != devices_json
        state_changed = devices_changed or now - edge_seen.get(edge_id, 0) >= 6
        edge_seen[edge_id] = now
        expire_commands(now)
        if devices_changed or now - edge_written.get(edge_id, 0) >= HEARTBEAT_WRITE_SECONDS:
            edge_written[edge_id] = now
            db.execute("UPDATE edges SET seen = ?, last_seen = ?, devices = ? WHERE id = ?", (now, now, devices_json, edge_id))
        for result in results:
            updated = db.execute("UPDATE commands SET status = ?, error = ? WHERE id = ? AND edge_id = ? AND status = 'delivered'",
                                 ("completed" if result["ok"] else "failed", result.get("error"), result["id"], edge_id))
            state_changed = state_changed or updated.rowcount > 0
    if state_changed:
        changed()
    return [result["id"] for result in results]


def websocket_authorize(ws, incoming):
    if incoming.headers.get("X-George-Tunnel"):
        return websocket_authorize_remote(ws, incoming)
    host = incoming.headers.get("Host", "").lower()
    name, _, host_port = host.partition(":")
    if host_port != str(config["websocket_port"]) or not browser_host_allowed(name, ws.local_address[0]) or not local_or_private_client(ws.remote_address[0]):
        return ws.respond(HTTPStatus.FORBIDDEN, "Invalid host\n")
    parsed = urlsplit(incoming.path)
    if parsed.path == "/edge" and not ipaddress.ip_address(ws.remote_address[0]).is_loopback:
        # Edges stay local in DEV; only the browser UI may be opened to the LAN.
        return ws.respond(HTTPStatus.FORBIDDEN, "Edges must connect locally\n")
    if parsed.path == "/browser" and not parsed.query:
        origin = incoming.headers.get("Origin", "")
        expected_origin = origin_of(name, config["central_port"])
        if origin.lower() != expected_origin or session_user(session_token(incoming.headers)) is None:
            return ws.respond(HTTPStatus.FORBIDDEN, "Invalid browser session or origin\n")
        ws.role = "browser"
        ws.session_token = session_token(incoming.headers)
        return None
    if parsed.path == "/edge":
        ids = parse_qs(parsed.query).get("id", [])
        edge_id = ids[0] if len(ids) == 1 else None
        token = incoming.headers.get("Authorization", "")
        with lock:
            expected = credentials["edge_tokens"].get(edge_id) if edge_id in edge_ids else None
        if expected is None or not hmac.compare_digest(token.encode("utf-8"), ("Bearer " + expected).encode("utf-8")):
            return ws.respond(HTTPStatus.UNAUTHORIZED, "Invalid edge credentials\n")
        ws.role, ws.edge_id = "edge", edge_id
        return None
    return ws.respond(HTTPStatus.NOT_FOUND, "Not found\n")


def edge_link_authorize(ws, incoming):
    """The encrypted link of controllers on other machines: only /edge, from the home network, with a token."""
    if not local_or_private_client(ws.remote_address[0]):
        return ws.respond(HTTPStatus.FORBIDDEN, "Only from the home network\n")
    parsed = urlsplit(incoming.path)
    if parsed.path != "/edge":
        return ws.respond(HTTPStatus.NOT_FOUND, "Not found\n")
    ids = parse_qs(parsed.query).get("id", [])
    edge_id = ids[0] if len(ids) == 1 else None
    token = incoming.headers.get("Authorization", "")
    with lock:
        expected = credentials["edge_tokens"].get(edge_id) if edge_id in edge_ids else None
    if expected is None or not hmac.compare_digest(token.encode("utf-8"), ("Bearer " + expected).encode("utf-8")):
        return ws.respond(HTTPStatus.UNAUTHORIZED, "Invalid edge credentials\n")
    ws.role, ws.edge_id = "edge", edge_id
    return None


def paired_nodes(host):
    """Where a newly paired controller may find the central: every node, on the machine it runs on."""
    nodes = []
    for item in cluster_settings["nodes"] or [{"id": central_edge_id, "central_port": config["central_port"],
                                              "websocket_port": config["websocket_port"]}]:
        machine = (edge_systems.get(item["id"]) or {}).get("machine") or {}
        nodes.append({"id": item["id"], "central_port": item["central_port"], "websocket_port": item["websocket_port"],
                      "node_port": None, "edge_port": cluster.edge_port(item),
                      # the node's own address as it reports it; this central's as the new machine reached it
                      "host": host if item["id"] == central_edge_id else machine.get("local_ip") or host})
    return nodes


def from_tunnel(value, peer):
    """True for a request handed over by this central's own tunnel (remote access)."""
    return peer in ("127.0.0.1", "::1") and hmac.compare_digest((value or "").encode("utf-8", "replace"),
                                                                 tunnel_secret.encode("ascii"))


def websocket_authorize_remote(ws, incoming):
    """The live state over the internet: only the browser stream, on the public name, over HTTPS."""
    host = incoming.headers.get("Host", "").lower()
    with remote_lock:
        hostname = remote_cache["hostname"] if remote_cache and remote_cache["enabled"] else None
    token = session_token(incoming.headers)
    if not from_tunnel(incoming.headers.get("X-George-Tunnel"), ws.remote_address[0]) or hostname is None \
            or host.split(":")[0] != hostname or urlsplit(incoming.path).path != "/browser" \
            or incoming.headers.get("Origin", "").lower() != "https://" + host or session_user(token) is None:
        return ws.respond(HTTPStatus.FORBIDDEN, "Invalid remote browser session\n")
    ws.role, ws.session_token = "browser", token
    return None


UPDATE_OFFER_SECONDS = 120
update_offers = {}  # controller id -> (version, when it was last offered)

# The whole system's update, shown to everyone at the top of the page: a newer version in the central's folder is
# announced, counted down, then the central restarts into it (its node too) and the controllers follow.
UPDATE_COUNTDOWN_SECONDS = 10
UPDATE_HOLD_SECONDS = 90       # no takeover by another controller while the central restarts
UPDATE_FINISH_SECONDS = 300    # waiting for the controllers to report the new version
UPDATE_DONE_SECONDS = 60       # how long "updated" is shown
software_update = {}           # {"state": scheduled|updating|finishing|done, "version", "from", "at", ...}
update_hold_until = 0.0
home_update = None             # an installed home's own update (server/home_update.py)


def software_state():
    with lock:
        update = dict(software_update) if software_update else None
    return {"version": pairing.releases.version(), "update": update}


def _save_update(record):
    with lock, db:
        if record is None:
            db.execute("DELETE FROM central_settings WHERE key = 'software_update'")
        else:
            db.execute("INSERT OR REPLACE INTO central_settings VALUES ('software_update', ?)", (json.dumps(record),))


def announce_home_update(version):
    """An installed home's own update (server/home_update.py) runs, or it does not any more: everybody's page shows it."""
    with lock:
        software_update.clear()
        if version:
            software_update.update(state="updating", version=version, **{"from": APP_VERSION}, started_at=time.time())
    _save_update({"version": version, "from": APP_VERSION, "started_at": time.time(), "expected": []} if version else None)
    changed()


def daily_look():
    """Whether an installed home looks for a new version of itself every day (it does until its admin turns it off)."""
    with lock:
        row = db.execute("SELECT value FROM central_settings WHERE key = 'home_update_daily'").fetchone()
    return row is None or row["value"] == "1"


def set_daily_look(on):
    with lock, db:
        db.execute("INSERT OR REPLACE INTO central_settings VALUES ('home_update_daily', ?)", ("1" if on else "0",))


def own_controller_online():
    """The controller on the central's own machine is connected."""
    with lock:
        return time.time() - edge_seen.get(central_edge_id, 0) < 6


def software_watch():
    """Notices a newer version in the folder, counts down, restarts into it; afterwards follows the controllers."""
    running = APP_VERSION  # the code this process runs (its folder's VERSION when it started)
    with lock:
        row = db.execute("SELECT value FROM central_settings WHERE key = 'software_update'").fetchone()
    if row:
        record = json.loads(row["value"])
        if record.get("version") == running:  # this central is the update's result
            with lock:
                software_update.update(state="finishing", version=running, **{"from": record.get("from")},
                                       started_at=record.get("started_at"), expected=record.get("expected") or [],
                                       waiting=[])
        else:
            _save_update(None)
        changed()
    while True:
        time.sleep(2)
        now = time.time()
        with lock:
            current = dict(software_update)
        state = current.get("state")
        on_disk = updater.read_version(Path(__file__).resolve().parent)
        if state in (None, "done"):
            if state == "done" and now - current["done_at"] >= UPDATE_DONE_SECONDS:
                with lock:
                    software_update.clear()
                changed()
            if updater.newer(on_disk, running):
                print("Version %s is in the folder (running %s): updating in %d s" % (on_disk, running, UPDATE_COUNTDOWN_SECONDS), flush=True)
                with lock:
                    software_update.clear()
                    software_update.update(state="scheduled", version=on_disk, **{"from": running},
                                           at=now + UPDATE_COUNTDOWN_SECONDS)
                changed()
        elif state == "scheduled":
            if not updater.newer(on_disk, running):  # the folder went back: nothing to do
                with lock:
                    software_update.clear()
                changed()
            elif on_disk != current["version"]:  # an even newer one meanwhile: the same countdown, its version
                with lock:
                    software_update["version"] = on_disk
                changed()
            elif now >= current["at"]:
                begin_update(current["version"], running)
        elif state == "finishing":
            if updater.newer(on_disk, running):
                print("Version %s supersedes the unfinished update to %s" % (on_disk, running), flush=True)
                with lock:
                    software_update.clear()
                    software_update.update(state="scheduled", version=on_disk, **{"from": running},
                                           at=now + UPDATE_COUNTDOWN_SECONDS)
                changed()
                continue
            # Every controller that was online when the update began must come back on the new version (they
            # restart too, so "offline" here means "not back yet"); others count once they are online.
            expected = set(current.get("expected") or [])
            waiting = sorted(edge["name"] for edge in controllers_state()["edges"] if (
                (edge.get("system") or {}).get("version") != running or not edge["online"])
                and (edge["id"] in expected or edge["online"]))
            if home_update and home_update.trying():
                continue  # it may still go back to the version before
            if not waiting or now - (current.get("started_at") or now) >= UPDATE_FINISH_SECONDS:
                print("Update to %s finished%s" % (running, " (still on older versions: %s)" % ", ".join(waiting) if waiting else ""), flush=True)
                _save_update(None)
                with lock:
                    software_update.update(state="done", done_at=now, waiting=waiting)
                changed()
            elif waiting != current.get("waiting"):
                with lock:
                    software_update["waiting"] = waiting
                changed()


def begin_update(version, running):
    """The countdown is over: the controllers hold their failover, then this central (and its node) restarts."""
    global update_hold_until
    started = time.time()
    print("Updating to %s: restarting the central" % version, flush=True)
    expected = [edge["id"] for edge in controllers_state()["edges"] if edge["online"]]
    _save_update({"version": version, "from": running, "started_at": started, "expected": expected})
    with lock:
        software_update.update(state="updating", started_at=started)
        update_hold_until = started + UPDATE_HOLD_SECONDS
    changed()
    time.sleep(5)  # two heartbeats: every controller hears "hold", every browser "updating"
    os._exit(cluster.EXIT_UPDATE)


def offer_update(edge_id, ws):
    """A controller on an older version is offered the release this central runs, right away: an installed one
    takes it in the background, one run from the source reloads itself if its folder has it."""
    system = edge_systems.get(edge_id) or {}
    install, status = system.get("install"), system.get("update") or {}
    version = pairing.releases.version()
    if not system or not updater.newer(version, system.get("version")):
        return
    last = update_offers.get(edge_id)
    if not install:
        if installed_home and not pairing.releases.available():
            return
        # Run from the source: nothing to send; it reloads itself if its folder has this version.
        if not last or last[0] != version or time.time() - last[1] >= UPDATE_OFFER_SECONDS:
            update_offers[edge_id] = (version, time.time())
            ws.send(json.dumps({"type": "update_offer", "version": version}))
        return
    if not install.get("platform") or status.get("state") in ("downloading", "installing", "restarting"):
        return
    if status.get("state") == "rolled_back" and status.get("version") == version:
        return  # this release did not come up there: not offered again until a newer one (a failed download is)
    if last and last[0] == version and time.time() - last[1] < UPDATE_OFFER_SECONDS:
        return
    offer = pairing.releases.offer(install["platform"])
    if offer is None:
        return
    update_offers[edge_id] = (version, time.time())
    print("Offering %s to %s (running %s)%s" % (version, edge_id, system.get("version"),
                                                "" if offer.get("release") else ", not signed"), flush=True)
    ws.send(json.dumps(offer))


def websocket_edge(ws):
    edge_id = ws.edge_id
    with lock:
        duplicate = edge_id in edge_sockets
        if not duplicate:
            edge_sockets[edge_id] = ws
    if duplicate:
        ws.close(1008, "Edge ID already connected")
        return
    try:
        while True:
            message = json.loads(ws.recv(timeout=7))
            if isinstance(message, dict) and message.get("type") in (
                    "analytics_response", "settings_response", "controller_log_response", "devices_response",
                    "media_clip_response"):
                with lock:
                    waiter = controller_waiters.get(message.get("id"))
                if waiter and waiter["edge_id"] == edge_id:
                    waiter["reply"] = message
                    waiter["event"].set()
                continue
            if isinstance(message, dict) and message.get("type") in ("camera_chunk", "camera_end"):
                # A camera's live video (or its end) for one browser's stream (CentralHandler.camera_live).
                with lock:
                    stream = camera_streams.get(message.get("session"))
                if stream is not None and stream["edge"] == edge_id:
                    item = ("data", message.get("data")) if message["type"] == "camera_chunk" else ("end", message.get("error"))
                    try:
                        stream["queue"].put_nowait(item)
                    except queue.Full:
                        stream["dropped"] = True  # a viewer too slow: it ends and starts again at a keyframe
                continue
            if isinstance(message, dict) and message.get("type") == "replica_ack" and type(message.get("seq")) is int:
                replica_acks[edge_id] = {"seq": message["seq"], "at": time.time()}
                continue
            if isinstance(message, dict) and message.get("type") == "update_chunk_request":
                # A piece of a newer release, over this encrypted link (see updates.py).
                install = (edge_systems.get(edge_id) or {}).get("install") or {}
                ws.send(json.dumps(pairing.releases.chunk(install.get("platform"), message)))
                continue
            if isinstance(message, dict) and message.get("type") == "plugin_chunk_request":
                # A piece of a plugin's package, over this encrypted link (server/plugins.py).
                with lock:
                    row = db.execute("SELECT devices FROM edges WHERE id = ?", (edge_id,)).fetchone()
                edge = {"id": edge_id, "devices": json.loads(row["devices"]) if row else []}
                ws.send(json.dumps(plugins.chunk(edge, edge_systems.get(edge_id), message)))
                continue
            if isinstance(message, dict) and message.get("type") == "promote_ack":
                waiter = promote_waiters.get(edge_id)
                if waiter:
                    waiter["ok"] = message.get("ok") is True
                    waiter["event"].set()
                continue
            if not isinstance(message, dict) or message.get("type") != "heartbeat":
                raise ValueError("Invalid edge message")
            if type(message.get("epoch", 0)) is not int:
                raise ValueError("Invalid epoch")
            if message.get("epoch", 0) > epoch:
                # The controller already follows a newer central: this one is left over (e.g. after a split).
                step_down("%s follows a newer central (epoch %s > %s)" % (edge_id, message["epoch"], epoch))
            acknowledged = update_edge(edge_id, message)
            with lock:
                standby = db.execute("SELECT standby FROM cluster_nodes WHERE id = ?", (edge_id,)).fetchone()
            hold = update_hold_until - time.time()
            ws.send(json.dumps({"type": "ack", "results": acknowledged, "epoch": epoch, "central": central_edge_id,
                                **({"hold_failover": round(hold, 1)} if hold > 0 else {}),
                                "standby": bool(standby and standby["standby"])}))
            dispatch_edge(edge_id)
            offer_update(edge_id, ws)
            # Its plugins: what it lacks is offered, what it should not have removed (only a controller that knows them).
            plugins.tick({"id": edge_id, "devices": message.get("devices") or []}, edge_systems.get(edge_id),
                         central_edge_id, lambda reply, ws=ws: ws.send(json.dumps(reply)))
    except (ConnectionClosed, TimeoutError):
        pass
    except (ValueError, KeyError, TypeError) as error:
        print("Invalid edge message from %s: %s" % (edge_id, error), flush=True)
        ws.close(1008, "Invalid edge message")
    finally:
        with lock, db:
            if edge_sockets.get(edge_id) is ws:
                del edge_sockets[edge_id]
                last = edge_seen.pop(edge_id, None)
                edge_written.pop(edge_id, None)
                db.execute("UPDATE edges SET seen = 0, last_seen = COALESCE(?, last_seen) WHERE id = ?", (last, edge_id))
                replica_state["sent"].pop(edge_id, None)
        changed()


def browser_update(sent, state):
    """What a browser needs after `sent` (what it already has; None: nothing yet): the whole state the first
    time, later only what changed - {"$patch": {top-level key: new value}, "$edges": [changed controllers]}.
    Returns (message or None, the new `sent`)."""
    encode = lambda value: json.dumps(value, ensure_ascii=False, separators=(",", ":"))
    edges = state.get("edges", [])
    now_sent = {"keys": {key: encode(value) for key, value in state.items() if key != "edges"},
                "order": [edge["id"] for edge in edges], "edges": {edge["id"]: encode(edge) for edge in edges}}
    if sent is None:
        return encode(state), now_sent
    patch = {key: state[key] for key, value in now_sent["keys"].items() if sent["keys"].get(key) != value}
    changed_edges = []
    if now_sent["order"] != sent["order"]:
        patch["edges"] = edges  # a controller came or went: the whole list
    else:
        changed_edges = [edge for edge in edges if sent["edges"].get(edge["id"]) != now_sent["edges"][edge["id"]]]
    removed = set(sent["keys"]) - set(now_sent["keys"])
    if not patch and not changed_edges and not removed:
        return None, sent
    message = {"$patch": patch}
    if changed_edges:
        message["$edges"] = changed_edges
    if removed:
        message["$removed"] = sorted(removed)
    return encode(message), now_sent


def websocket_browser(ws):
    last_revision = -1
    sent = None
    next_check = 0
    try:
        while True:
            # Looked up every round: a role or permission change applies at once, sign-out ends the stream.
            user = session_user(ws.session_token)
            if user is None:
                break
            with revision_lock:
                current_revision = revision
            now = time.monotonic()
            if current_revision != last_revision or now >= next_check:
                data, sent = browser_update(sent, snapshot(user))
                if data is not None:
                    ws.send(data)
                last_revision = current_revision
                next_check = time.monotonic() + 3
            try:
                ws.recv(timeout=0.25)
            except TimeoutError:
                pass
        ws.close(1008, "Session expired")
    except ConnectionClosed:
        pass


def websocket_handler(ws):
    if ws.role == "edge":
        websocket_edge(ws)
    else:
        websocket_browser(ws)


def initialize_services():
    global tunnel, home_update
    listeners = []
    try:
        servers = []
        for address in listen_addresses:
            listener = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
            listeners.append(listener)
            if os.name == "nt":
                listener.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
            else:
                listener.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            try:
                listener.bind((address, int(config["websocket_port"])))
            except OSError as error:
                if error.errno != errno.EADDRNOTAVAIL or not servers:
                    raise
                # A LAN address the machine no longer has (a laptop on another network): localhost still serves.
                print("no WebSocket on %s: this machine has no such address now (%s)" % (address, error), flush=True)
                listener.close()
                listeners.remove(listener)
                continue
            listener.listen()
            servers.append(serve_websocket(websocket_handler, sock=listener, process_request=websocket_authorize,
                                           # Browsers get compressed messages (permessage-deflate, about 4x
                                           # smaller); controllers do not ask for it (their replicas are
                                           # compressed already), so their link stays as it was.
                                           ping_interval=5, ping_timeout=5, max_size=EDGE_MESSAGE_MAX, compression="deflate"))
        initialize_database()
        # Controllers on other machines: the encrypted link on its own port, on the home network.
        port = cluster.edge_port(node_config) if node_config else int(config["websocket_port"]) + 1
        listener = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        if os.name == "nt":
            listener.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
        else:
            listener.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        try:
            listener.bind(("0.0.0.0", port))
            listener.listen()
        except OSError as error:
            # The central runs on without it: only the controllers on other machines cannot reach it then.
            listener.close()
            print("WARNING: the controller link port %s is not available (error %s)" % (port, error.errno), flush=True)
        else:
            listeners.append(listener)
            servers.append(serve_websocket(websocket_handler, sock=listener, process_request=edge_link_authorize,
                                           ssl=pairing.server_context(), ping_interval=5, ping_timeout=5, max_size=EDGE_MESSAGE_MAX))
            print("Controller link (TLS) listening on port %s" % port, flush=True)
        accounts.start()
        mailer.start()
        automations.start()
        camera_mirror.start()
        for server in servers:
            threading.Thread(target=server.serve_forever, daemon=True).start()
        threading.Thread(target=replication_loop, daemon=True, name="replication").start()
        threading.Thread(target=software_watch, daemon=True, name="software-update").start()
        if installed_home:
            from server import controller_download

            home_update = HomeUpdate(config_path.parent, APP_VERSION, "%d.%d" % sys.version_info[:2], daily_look, set_daily_look,
                                     announce_home_update, ensure_controller=controller_download.ensure, log=lambda text: print(text, flush=True))
            threading.Thread(target=home_update.follow, daemon=True, name="home-update").start()
            threading.Thread(target=controller_download.prepare, args=(config_path.parent, APP_VERSION),
                             daemon=True, name="controller-download").start()
        threading.Thread(target=voice_watch, daemon=True, name="voice-watch").start()
        satellites.start()
        load_remote()
        if remote_config:
            tunnel = remote.Tunnel(remote_config, remote_settings, epoch, config["central_port"], config["websocket_port"],
                                   tunnel_secret, data_paths["state"].parent / "remote")
            tunnel.start()
        if args.serve:
            threading.Thread(target=watch_parent, daemon=True, name="parent").start()
        if args.reason == "failover":
            threading.Thread(target=announce_takeover, daemon=True).start()
        print("Central running on %s (epoch %s, %s)" % (central_edge_id, epoch, args.reason), flush=True)
        bound = [listener.getsockname()[0] for listener in listeners if listener.fileno() != -1]
        for address in listen_addresses:
            if address in bound:
                print("DEV WebSocket listening on ws://%s:%s" % (address, config["websocket_port"]), flush=True)
        if args.lan_address and args.lan_address in bound:
            print("DEV LAN access enabled on %s (plain HTTP; use only on a trusted network)" % args.lan_address, flush=True)
    except Exception:
        for listener in listeners:
            listener.close()
        raise


def ask_edge(target, message, timeout=6):
    """Sends a request to an edge over its WebSocket and waits for the answer.
    Returns (reply, None) or (None, (status, body)) when the edge is offline or silent."""
    request_id = uuid.uuid4().hex
    waiter = {"event": threading.Event(), "reply": None, "edge_id": target}
    with lock:
        ws = edge_sockets.get(target)
        if ws is not None:
            controller_waiters[request_id] = waiter
    if ws is None:
        return None, (503, {"error": "The controller is offline.", "code": "controller_offline"})
    try:
        ws.send(json.dumps({**message, "id": request_id}))
        answered = waiter["event"].wait(timeout=timeout)
    except ConnectionClosed:
        answered = False
    finally:
        with lock:
            controller_waiters.pop(request_id, None)
    if not answered:
        return None, (504, {"error": "The controller did not answer in time.", "code": "controller_timeout"})
    return waiter["reply"], None


# A controller from this version on takes a spoken announcement ("media_clip", CAST-13).
CLIP_VERSION = (0, 110, 0)
ANNOUNCE = re.compile(r"say:([^\x00-\x1f]{1,190})")


def announcement(target, operation):
    """A play of "say:<text>" (CAST-13): the text said in the central's voice, sent to the device's controller as a
    clip; the play command then names the clip ("clip:<id>", served to the speaker by the controller).
    -> (the operation to queue, None) or (None, (HTTP status, body)). Any other operation comes back as it is."""
    params = operation.get("params") if isinstance(operation.get("params"), dict) else {}
    args = params.get("args") if isinstance(params.get("args"), dict) else {}
    url = args.get("url")
    if operation.get("action") != "capability" or params.get("action") != "play_media" \
            or not isinstance(url, str) or not url.startswith("say:"):
        return operation, None
    found = ANNOUNCE.fullmatch(url.strip())
    if not found or not found.group(1).strip():
        return None, (400, {"error": "Announcement text: 1-190 characters.", "code": "invalid_value"})
    text = found.group(1).strip()
    version = updater.parse_version((edge_systems.get(target) or {}).get("version"))
    if version is None or version[:3] < CLIP_VERSION:
        return None, (409, {"error": "The controller is older: it announces after its update.",
                            "code": "controller_outdated"})
    data = announce_wav(text) if announce_wav else None
    if not data:
        return None, (409, {"error": "No voice on the central: turn on the Piper voices plugin.",
                            "code": "announce_no_voice"})
    clip = secrets.token_hex(16)
    reply, failure = ask_edge(target, {"type": "media_clip", "clip": clip, "content_type": "audio/wav",
                                       "data": base64.b64encode(data).decode("ascii")}, timeout=10)
    if failure:
        return None, failure
    if not reply.get("ok"):
        return None, (502, {"error": "The controller did not take the announcement.", "code": "controller_error"})
    title = (args.get("title") or "").strip() or text[:60]
    return dict(operation, params=dict(params, args=dict(args, url="clip:" + clip, title=title))), None


def queue_device_command(target, device_id, operation):
    """Queues one validated command ({"on"} | {"brightness"} | {"action", "params"}) for a device.
    Returns (HTTP status, body): 202 with the queued command."""
    operation, refused = announcement(target, operation)
    if refused:
        return refused
    has_on, has_brightness, has_action = "on" in operation, "brightness" in operation, "action" in operation
    now = time.time()
    command = {"id": str(uuid.uuid4()), "edge_id": target, "device_id": device_id,
               "status": "queued", "expires_at": now + 10, **operation}
    device_state = None
    with lock, db:
        expire_commands(now)
        edge = db.execute("SELECT * FROM edges WHERE id = ?", (target,)).fetchone()
        if target not in edge_ids or not edge or target not in edge_sockets or now - edge_seen.get(target, 0) >= 6:
            return (409, {"error": "Edge is offline or unknown"})
        device_state = next((device for device in json.loads(edge["devices"]) if device["id"] == device_id), None)
        if device_state is None:
            return (404, {"error": "Unknown device"})
        if device_state and device_state.get("kind") == "weather_station":
            return (400, {"error": "The weather station is read-only."})
        params = operation.get("params") or {}
        # A TV in deep standby looks offline: switching it on (its power key) still goes, the controller wakes it
        # over Cast (a simulated TV too).
        waking = bool(device_state and device_state.get("kind") == "tv" and (
            operation.get("on") is True or params.get("key") == "power"
            or params.get("capability") == "media" and isinstance(params.get("set"), dict) and params["set"].get("on") is True))
        if device_state and not device_state.get("online", True) and not waking:
            return (409, {"error": "The device is offline."})
        if device_state and device_state.get("protected"):
            return (409, {"error": "The device is protected: it cannot be switched.", "code": "protected"})
        if has_brightness and (device_state is None or device_state.get("kind") != "lamp"):
            return (404, {"error": "Brightness is only supported by known lamps"})
        colour_lamp = bool(device_state and device_state.get("kind") == "lamp" and device_state.get("real")
                           and "color" in device_state)
        channel_model = bool(device_state and isinstance(device_state.get("channels"), list))
        if has_action and operation["action"] == "capability":
            if not channel_model:
                return (404, {"error": "This device takes no capability commands"})
        elif has_action and operation["action"] in ("color", "effect") and not colour_lamp:
            return (404, {"error": "This lamp's colour cannot be set."})
        if has_action and operation["action"] not in ("color", "effect", "capability") and (device_state is None
                                                              or device_state.get("kind") != "tv"):
            return (404, {"error": "Remote keys are only supported by known TVs"})
        real_tv = bool(device_state and device_state.get("kind") == "tv" and device_state.get("real"))
        if has_action and operation["action"] not in ("key", "color", "effect", "capability") and not real_tv:
            return (404, {"error": "Only a real TV can do this."})
        # A real TV is switched on and off too (scenes, automations); the simulated one by its remote keys only.
        if not has_action and device_state and device_state.get("kind") == "tv" and not (real_tv and has_on):
            return (400, {"error": "The TV is controlled with remote control keys."})
        pending = db.execute("""SELECT id, status, action, brightness_value FROM commands
            WHERE edge_id = ? AND device_id = ? AND status IN ('queued','delivered')""", (target, device_id)).fetchall()
        # Dragging a colour or brightness sends a stream: the newest wins. One not yet sent is replaced by it
        # (counted as done), one under way is let finish; anything else still waits its turn.
        live = colour_lamp and (has_brightness or has_action and operation["action"] == "color")
        if pending and live and all(row["action"] == "color" or row["brightness_value"] is not None for row in pending):
            db.execute("UPDATE commands SET status = 'completed' WHERE status = 'queued' AND id IN (%s)"
                       % ",".join("?" * len(pending)), [row["id"] for row in pending])
        elif pending:
            return (409, {"error": "A command is already pending"})
        on_value = int(operation["on"]) if has_on else int(bool(device_state and device_state.get("on")))
        brightness_value = operation.get("brightness")
        db.execute("""INSERT INTO commands
            (id, edge_id, device_id, on_value, status, expires_at, created_at, brightness_value, action, params)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                   (command["id"], target, device_id, on_value, "queued", command["expires_at"], now, brightness_value,
                    operation.get("action"), json.dumps(operation["params"]) if has_action else None))
    changed()
    dispatch_edge(target)
    return 202, command


def valid_id(value):
    return isinstance(value, str) and 0 < len(value) <= 128


def device_visible(user, target, device_id):
    """Whether the user may see this device (any of its channels): the same rule as the overview's."""
    state = accounts.filter_state(controllers_state(), user)
    return any(edge["id"] == target and any(device.get("id") == device_id for device in edge.get("devices") or [])
               for edge in state["edges"])


camera_streams = {}  # session -> {"queue", "edge", "dropped"}: a browser's live video from a controller

CAMERA_VIEW_LOG_SECONDS = 600
camera_views = {}  # (user id, target, device id) -> when it was last written to the event log


def note_camera_view(user, target, device_id, ip, source):
    """Who looked at which camera's picture: into the event log once per CAMERA_VIEW_LOG_SECONDS per user and camera
    (a live view asks for a picture every second)."""
    key, now = (user["id"], target, device_id), time.time()
    with lock:
        if now - camera_views.get(key, 0) < CAMERA_VIEW_LOG_SECONDS:
            return
        camera_views[key] = now
    if events is not None:
        target_name, device_name = event_names(target, device_id)
        events.record("device", "camera_view", actor=user, source=source, ip=ip, target=target, target_name=target_name,
                      device_id=device_id, device_name=device_name)


def ai_log(user, action, ok, target=None, device_id=None, details=None, token=None, ip=None):
    """An AI's step in the event log (kind "ai"): denied, held for approval, approved, rejected, sent."""
    if events is None:
        return
    target_name, device_name = event_names(target, device_id)
    events.record("ai", action, actor=user, source="ai", ok=ok, ip=ip, target=target, target_name=target_name,
                  device_id=device_id, device_name=device_name,
                  details={**(details or {}), **({"token": token.get("name")} if token else {})})


class _ChatSender:
    """The chat's AI connection as a request's sender: its tool calls go through the MCP on an AI token's context, so
    the AI levels, approvals, limits and the emergency stop apply exactly as for the Claude app."""

    remote_address = None
    token_scope = "ai"

    def __init__(self, token, ip):
        self.token, self.ip = token, ip

    def client_ip(self):
        return self.ip


class _VoiceSender:
    """The central's microphone as a request's sender (the assistant's checks and the event log see "voice")."""

    remote_address = None
    token_scope = None
    token = None

    def client_ip(self):
        return "voice"


class _SatelliteSender(_VoiceSender):
    """A voice satellite as a request's sender: anyone in the room may be speaking (AssistHome holds back more)."""

    by_voice = True


def voice_user():
    """Who a spoken command acts as: the admin who last turned the listening on or changed it."""
    row = plugins.rows().get("wakeword") or {}
    user = accounts.user(row["changed_by"]) if row.get("changed_by") else None
    return user if user and user.get("role") == "admin" else None


VOICE_TALK_SECONDS = 300  # spoken commands this close to each other are one conversation ("make it yellow instead")
voice_talk = {"user": None, "assist": None, "ai": None, "at": 0.0}
voice_turns = collections.deque(maxlen=40)  # the spoken conversation, in memory only: the chat shows it to its user


def voice_answer(text):
    """A spoken command (voice.py) -> the assistant's answer, as if typed by the voice's user: the assistant first,
    the user's own AI as their chat setting says (all, or when not understood); in the event log. Commands within
    VOICE_TALK_SECONDS of each other go on one conversation, as typed ones do in the chat."""
    user = voice_user()
    if user is None:
        return voice_module.spoken("no_admin")
    now = time.time()
    if voice_talk["user"] != user["id"] or now - voice_talk["at"] > VOICE_TALK_SECONDS:
        voice_talk.update(user=user["id"], assist=None, ai=None)
    voice_talk["at"] = now
    reply = None

    # In the chat at once (what was asked, "answering…"), its answer when it comes.
    turn = {"id": uuid.uuid4().hex[:12], "user_id": user["id"], "at": now, "updated": now, "heard": text, "pending": True}
    voice_turns.append(turn)
    changed()

    def ask_ai():
        answer = ai_chat_ask(user, {"text": text, "language": "hu",
                                    **({"conversation_id": voice_talk["ai"]} if voice_talk["ai"] else {})}, "voice")
        voice_talk["ai"] = answer.get("conversation_id")
        turn.update(by="ai", provider=answer.get("provider"), actions=answer.get("actions") or [],
                    ai_conversation=voice_talk["ai"])
        return answer["text"]
    try:
        settings = ai_chat.settings(user["id"])
        use_ai = settings["connected"] and settings["mode"] in ("all", "fallback")
        if use_ai and settings["mode"] == "all":
            reply = ask_ai()
        else:
            answer = ApiContext(_VoiceSender(), user).assist(text, "hu", voice_talk["assist"], None)
            voice_talk["assist"] = answer.get("conversation_id")
            reply = answer.get("text")
            turn.update(by="assistant", answer_detail=answer, conversation=voice_talk["assist"])
            if use_ai and answer.get("understood") is False:
                reply = ask_ai()
    except Exception as error:  # told aloud; the listening goes on
        print("voice: no answer: %s: %s" % (type(error).__name__, error), flush=True)
        reply = voice_module.spoken("no_answer")
    turn.setdefault("by", "assistant")
    turn.update(answer=reply or "", answered_at=time.time(), updated=time.time(), pending=False)
    changed()
    if events is not None:  # that there was one, never what was said (it can be deleted from the chat; a log cannot)
        events.record("system", "voice_command", actor=user, source="voice", details={"answered": bool(reply)})
    return reply or ""


def satellite_user(row):
    """Who a satellite's commands act as (the user chosen for it), or None when they are gone."""
    return accounts.user(row["user_id"])


satellite_chimes = None  # the small HTTP server satellites with a media player fetch their answer from (chime.py)


def satellite_clip(wav, host):
    """An answer's address for a satellite that fetches its sound itself (kept 10 minutes, an unguessable name)."""
    global satellite_chimes
    from drivers._core import clips
    from drivers.cast.chime import ChimeServer
    if satellite_chimes is None:
        satellite_chimes = ChimeServer()
    clip_id = secrets.token_hex(16)
    clips.put(clip_id, wav)
    return satellite_chimes.clip_url(clip_id, host)


def satellite_answer(row, text, conversation):
    """A command said to a voice satellite -> (the assistant's words, the conversation, whether it asked back). The
    satellite's room is where it is about, its user's rights are what it may do, less what a voice never may
    (ai_policy.kept_from_voice). The user's own AI is not asked: what is said in a room stays at home."""
    user, now = satellite_user(row), time.time()
    if user is None:
        return voice_module.spoken("no_satellite_user"), None, False
    turn = {"id": uuid.uuid4().hex[:12], "user_id": user["id"], "at": now, "updated": now, "heard": text, "pending": True,
            "satellite": {"name": row["name"], "room": row["room"]}, "by": "assistant"}
    voice_turns.append(turn)
    changed()
    go_on, reply = False, None
    try:
        answer = ApiContext(_SatelliteSender(), user).assist(text, "hu", conversation, None, room=row["room"])
        conversation, reply = answer.get("conversation_id"), answer.get("text")
        go_on = ApiContext._assistant().waiting(user["id"], conversation)
        turn.update(answer_detail=answer, conversation=conversation)
    except Exception as error:  # told aloud
        print("satellite: no answer: %s: %s" % (type(error).__name__, error), flush=True)
        reply = voice_module.spoken("no_answer")
    turn.update(answer=reply or "", answered_at=time.time(), updated=time.time(), pending=False)
    changed()
    if events is not None:  # that there was one and where, never what was said
        events.record("system", "voice_command", actor=user, source="voice",
                      details={"answered": bool(reply), "satellite": row["name"]})
    return reply or "", conversation, go_on


def forget_assistant(user_id, one=False, turn_id=None):
    """A user's assistant conversations deleted everywhere the central keeps them: the spoken ones, the assistant's
    and their own AI's memory of them, the last heard on the microphone; their browsers delete theirs when they see
    the mark (preferences["assistant_cleared_at"]). `one`: a single sentence and its answer (the chat deletes it in
    the browser; here the spoken one with `turn_id`, and every memory it may be in: the AI's whole conversation)."""
    for turn in [turn for turn in voice_turns if turn["user_id"] == user_id and (not one or turn["id"] == turn_id)]:
        voice_turns.remove(turn)
    if voice_talk["user"] == user_id:
        voice_talk.update(user=None, assist=None, ai=None, at=0.0)
    satellites.forget(user_id)
    ai_chat.forget(user_id)
    try:
        ApiContext._assistant().forget_conversations(user_id)
    except ApiFailure:  # no assistant here: nothing it remembers
        pass
    voice_user_now = voice_user()
    if voice is not None and voice_user_now and voice_user_now["id"] == user_id:
        voice.forget()
    if one:
        changed()
        return
    with lock, db:
        db.execute("""INSERT INTO user_preferences (user_id, key, value) VALUES (?, 'assistant_cleared_at', ?)
            ON CONFLICT(user_id, key) DO UPDATE SET value = excluded.value""", (user_id, json.dumps(time.time())))
    changed()


def voice_turns_of(user, since):
    """The spoken conversation's turns of this user changed after `since` (unix seconds: a new one, or one answered
    since), oldest first, and when the user's conversations were last deleted (their browsers delete theirs too)."""
    with lock:
        row = db.execute("SELECT value FROM user_preferences WHERE user_id = ? AND key = 'assistant_cleared_at'",
                         (user["id"],)).fetchone()
    turns = [{key: value for key, value in turn.items() if key != "user_id"}
             for turn in list(voice_turns) if turn["user_id"] == user["id"] and turn["updated"] > since]
    return turns, json.loads(row["value"]) if row else None


def voice_watch():
    """Starts and stops the listening as the plugins and their settings change."""
    while True:
        try:
            voice.tick()
        except Exception as error:  # the next tick tries again
            print("voice: %s" % error, flush=True)
        time.sleep(3)


def ai_chat_ask(user, data, ip):
    """A question to the user's own AI in the chat (ai_chat.py): its answer, and what it did."""
    from server import mcp as mcp_module

    text, language = data.get("text"), data.get("language")
    if not isinstance(text, str) or not text.strip() or len(text) > 2000 or language not in ("hu", "en"):
        raise ValueError("The body is {text (1-2000 characters), language: hu or en, conversation_id}")
    settings = ai_chat.settings(user["id"])
    token = api_tokens.details_by_id(settings["connection_id"]) if settings["connected"] else None
    if ai_guard.stopped(user["id"]):
        raise ai_chat_module.ChatError("ai_stopped")
    context = ApiContext(_ChatSender(token, ip), user) if token else None
    tools = mcp_module.Mcp(context, api_v1) if context else None

    def run_tool(name, arguments):
        answer = tools.handle({"jsonrpc": "2.0", "id": 1, "method": "tools/call", "params": {"name": name, "arguments": arguments}})
        if "error" in answer:
            return {"error": "unknown_tool", "message": answer["error"].get("message")}, True
        result = answer["result"]
        picture = next((item for item in result.get("content") or [] if item.get("type") == "image"), None)
        if picture:
            note = next((item["text"] for item in result["content"] if item.get("type") == "text"), "")
            return {"image": {"data": picture["data"], "mime": picture["mimeType"], "note": note}}, False
        return result.get("structuredContent"), bool(result.get("isError"))

    def describe(name, arguments, value):
        """What the AI did, for the chat: the device (or scene, automation) and how it went."""
        value = value if isinstance(value, dict) else {}
        status = "waiting" if value.get("status") == "waiting_for_approval" else "sent" if value.get("status") == "sent" \
            else "denied" if str(value.get("error", "")).startswith("ai_") else "failed"
        if name == "control_device":
            target, device = api_v1.find(context.state(), arguments.get("device_id"))
            what = arguments.get("set") if arguments.get("set") is not None else {"action": arguments.get("action")}
            return {"kind": "device", "name": (device or {}).get("name") or str(arguments.get("device_id"))[:60],
                    "controller": target, "device_id": (device or {}).get("id"), "status": status,
                    "what": json.dumps(what, ensure_ascii=False)[:120],
                    **({"simulated": True} if device and api_v1.simulated(context.state(), target, device) else {})}
        if name.startswith("propose_"):
            kind = "scene" if name == "propose_scene" or arguments.get("kind") == "scene" else "automation"
            wanted = arguments.get("id") or arguments.get("scene_id") or arguments.get("automation_id")
            found = context.item(kind, wanted) if wanted else None
            return {"kind": kind, "name": str(arguments.get("name") or (found or {}).get("name") or wanted or "")[:60],
                    "status": status, "proposal": "delete" if name == "propose_deletion" else "edit" if wanted else "new"}
        items = context.scenes() if name == "run_scene" else context.automations_list()
        wanted = arguments.get("scene_id" if name == "run_scene" else "automation_id")
        found = next((item for item in items if item.get("id") == wanted), {})
        return {"kind": "scene" if name == "run_scene" else "automation", "name": found.get("name") or str(wanted)[:60],
                "status": status}

    try:
        answer = ai_chat.ask(user["id"], text.strip(), language, data.get("conversation_id"), run_tool, describe)
    except ai_chat_module.ChatError as failure:
        ai_log(user, "chat", False, details={"error": failure.code}, token=token, ip=ip)
        raise
    ai_log(user, "chat", True, details={"provider": answer["provider"], "model": answer["model"], "rounds": answer["rounds"]},
           token=token, ip=ip)
    return answer


def user_device(user, target, device_id):
    """The device as the user sees it (names, tags, protection, access), or None."""
    for edge in snapshot(user)["edges"]:
        if edge["id"] == target:
            return next((device for device in edge.get("devices") or [] if device.get("id") == device_id), None)
    return None


def ai_command(user, token, wanted, ip=None):
    """An AI token's device command, checked before it goes anywhere: None (let it through, the caller sends it),
    or the (status, body) it gets instead: refused (403, with the rule and the device's page), over its limit (429),
    or held for the user's approval (202)."""
    target, device_id = wanted.get("target"), wanted.get("device_id")
    command = {key: wanted[key] for key in ("on", "brightness", "action", "params") if key in wanted}
    if ai_guard.stopped(user["id"]):
        return 403, {"error": "The AI connections are stopped (emergency stop)", "code": "ai_stopped"}
    if (token.get("options") or {}).get("read_only"):
        return 403, {"error": "This AI connection may only ask, not switch", "code": "ai_read_only"}
    device = user_device(user, target, device_id) if isinstance(target, str) and isinstance(device_id, str) else None
    if device is None:
        return 404, {"error": "No such device", "code": "unknown_device"}
    level, levels, address = ai_policy.command_level(target, device, command)
    link = {"controller": target, "device_id": device_id}
    rule = {"device": device.get("name"), "capability": address[1] if address else None, "level": level,
            "reason": levels.get("reason"), "source": levels.get("source")}
    if level == "deny":
        ai_log(user, "denied", False, target, device_id, {"rule": rule}, token, ip)
        return 403, {"error": "%s: an AI may not do this (%s)" % (device.get("name"), rule["reason"]), "code": "ai_denied",
                     "rule": rule, "link": link}
    if not ai_guard.within_limit(token["id"], "%s/%s" % (target, device_id)):
        ai_log(user, "rate_limited", False, target, device_id, {}, token, ip)
        return 429, {"error": "Too many commands from this AI connection", "code": "ai_rate_limited"}
    if level == "confirm":
        try:
            approval = ai_guard.request(user["id"], token, "command", target, device_id, {"target": target,
                                        "device_id": device_id, **command}, ai_policy_module.describe_command(device, command))
        except OverflowError:
            return 429, {"error": "Too many requests wait for approval", "code": "ai_too_many_pending"}
        ai_log(user, "pending", True, target, device_id, {"approval": approval["id"], "rule": rule}, token, ip)
        changed()
        return 202, {"error": "Waits for the user's approval in Perecix Home", "code": "ai_pending", "approval": approval,
                     "rule": rule, "link": link}
    return None


def ai_steps(user, token, kind, item, ip=None):
    """A scene or automation an AI token starts: refused, held or let through (None) by its strictest step."""
    if ai_guard.stopped(user["id"]):
        return 403, {"error": "The AI connections are stopped (emergency stop)", "code": "ai_stopped"}
    if (token.get("options") or {}).get("read_only"):
        return 403, {"error": "This AI connection may only ask, not switch", "code": "ai_read_only"}
    state = snapshot(user)
    devices = {(edge["id"], device["id"]): device for edge in state["edges"] for device in edge.get("devices") or []}
    scenes = {scene["id"]: scene for scene in automations._scenes()}
    level = ai_guard_module.steps_level(ai_policy, item["actions"], devices, scenes)
    if level == "deny":
        ai_log(user, "denied", False, details={kind: item["name"]}, token=token, ip=ip)
        return 403, {"error": "%s: a step of it is not allowed for an AI" % item["name"], "code": "ai_denied",
                     "rule": {kind: item["name"], "level": level}}
    if not ai_guard.within_limit(token["id"], "%s/%s" % (kind, item["id"])):
        return 429, {"error": "Too many commands from this AI connection", "code": "ai_rate_limited"}
    if level == "confirm":
        try:
            approval = ai_guard.request(user["id"], token, kind, None, None, {"id": item["id"]}, {kind: item["name"]})
        except OverflowError:
            return 429, {"error": "Too many requests wait for approval", "code": "ai_too_many_pending"}
        ai_log(user, "pending", True, details={kind: item["name"], "approval": approval["id"]}, token=token, ip=ip)
        changed()
        return 202, {"error": "Waits for the user's approval in Perecix Home", "code": "ai_pending", "approval": approval}
    return None


def _ids_inside(state, value):
    """An AI's scene or automation (v1 device ids) -> the central's form ({target, device_id})."""
    if isinstance(value, list):
        return [_ids_inside(state, item) for item in value]
    if not isinstance(value, dict):
        return value
    found = {key: _ids_inside(state, item) for key, item in value.items()}
    if isinstance(found.get("device_id"), str) and "target" not in value:
        target, device = api_v1.find(state, found["device_id"])
        if device is None:
            raise ApiFailure(400, "unknown_device", "No such device: %s (list_devices finds them)" % found["device_id"])
        found["target"], found["device_id"] = target, device["id"]
    return found


def ids_outside(state, value):
    """The central's scene or automation -> v1 device ids (what an AI sees)."""
    if isinstance(value, list):
        return [ids_outside(state, item) for item in value]
    if not isinstance(value, dict):
        return value
    found = {key: ids_outside(state, item) for key, item in value.items()}
    if isinstance(found.get("device_id"), str) and isinstance(found.get("target"), str):
        edge = next((item for item in state.get("edges", []) if item["id"] == found["target"]), None)
        device = next((item for item in (edge or {}).get("devices") or [] if item["id"] == found["device_id"]), None)
        if device is not None:
            found["device_id"] = api_v1.device_id(found.pop("target"), device)
    return found


def ai_propose(user, token, state, kind, data, item_id=None, delete=False, ip=None):
    """A scene or automation an AI proposes (new, changed or deleted): checked as saving would check it, then held
    for its user's approval (always: it runs later without anyone watching). -> (status, body)."""
    if ai_guard.stopped(user["id"]):
        return 403, {"error": "The AI connections are stopped (emergency stop)", "code": "ai_stopped"}
    if (token.get("options") or {}).get("read_only"):
        return 403, {"error": "This AI connection may only ask, not change anything", "code": "ai_read_only"}
    if not ai_policy.options()["propose"]:
        return 403, {"error": "An admin turned off that an AI proposes scenes and automations", "code": "ai_propose_off"}
    current = None
    if item_id is not None:
        items = automations._scenes() if kind == "scene" else automations._automations()
        current = next((item for item in items if item["id"] == item_id), None)
        if current is None or current["owner_id"] != user["id"]:  # an AI changes its user's own ones only
            return 404, {"error": "No such %s of the user" % kind, "code": "not_found"}
    clean = None
    if not delete:
        try:
            draft = dict(_ids_inside(state, data if isinstance(data, dict) else {}), **({"id": item_id} if item_id else {}))
            clean = (automations.check_scene if kind == "scene" else automations.check_automation)(user, draft)
        except ApiFailure as failure:
            return failure.status, failure.body()
        devices = {(edge["id"], device["id"]): device for edge in state["edges"] for device in edge.get("devices") or []}
        scenes = {scene["id"]: scene for scene in automations._scenes()}
        denied = ai_guard_module.steps_level(ai_policy, clean["actions"], devices, scenes) == "deny"
        trigger = clean.get("trigger") or {}
        watched = devices.get((trigger.get("target"), trigger.get("device_id")))
        if watched is not None and all(level == "deny" for level in ai_policy.reading(trigger["target"], watched).values()):
            denied = True
        if denied:
            ai_log(user, "denied", False, details={kind: clean["name"]}, token=token, ip=ip)
            return 403, {"error": "A device in it is not allowed for an AI", "code": "ai_denied"}
    name = (clean or current)["name"]
    change = "delete" if delete else "edit" if item_id else "new"
    try:
        approval = ai_guard.request(user["id"], token, "%s_%s" % (kind, "delete" if delete else "save"), None, None,
                                    {"id": item_id, "data": clean},
                                    {kind: name, "change": change, "id": item_id, "draft": clean},
                                    seconds=ai_guard_module.PROPOSAL_SECONDS)
    except OverflowError:
        return 429, {"error": "Too many requests wait for approval", "code": "ai_too_many_pending"}
    ai_log(user, "pending", True, details={kind: name, "change": change, "approval": approval["id"]}, token=token, ip=ip)
    changed()
    return 202, {"error": "Waits for the user's approval in Perecix Home", "code": "ai_pending", "approval": approval}


def carry_out_approval(user, approval_id, approve, ip=None, override=None):
    """The user's decision on what their AI asked: approved ones are done now, with the user's own rights.
    `override`: a proposed scene or automation as the user edited it before saving (checked first: a wrong one is
    refused and the proposal keeps waiting)."""
    if approve and isinstance(override, dict):
        waiting = next((item for item in ai_guard.pending(user["id"]) if item["id"] == approval_id), None)
        if waiting is not None and waiting["kind"] in ("scene_save", "automation_save"):
            check = automations.check_scene if waiting["kind"] == "scene_save" else automations.check_automation
            check(user, dict(override, **({"id": waiting["summary"]["id"]} if waiting["summary"].get("id") else {})))
    request, record = ai_guard.take(user["id"], approval_id, approve)
    if request is None:
        ai_log(user, "rejected", True, record["target"], record["device_id"], {"approval": approval_id}, ip=ip)
        changed()
        return record
    try:
        if record["kind"] == "command":
            status, body = routes.devices.device_command(_Answered(), central, user, request)
            ok, result = 200 <= status < 300, {"status": status, **({"code": body.get("code")} if isinstance(body, dict) and body.get("code") else {})}
        elif record["kind"] in ("scene_save", "automation_save"):
            kind = record["kind"].split("_")[0]
            data = dict(override if isinstance(override, dict) else request["data"])
            data.pop("id", None)
            if request.get("id"):
                data["id"] = request["id"]
            saved = (automations.save_scene if kind == "scene" else automations.save_automation)(user, data)
            automations.mark_ai_source(kind + "s", saved, record["token_name"] or "AI")
            ok, result = True, {"id": saved, **({"edited": True} if isinstance(override, dict) else {})}
        elif record["kind"] in ("scene_delete", "automation_delete"):
            (automations.delete_scene if record["kind"] == "scene_delete" else automations.delete_automation)(user, request["id"])
            ok, result = True, {}
        elif record["kind"] == "scene":
            automations.run_scene(user, request["id"])
            ok, result = True, {}
        else:
            automations.run_automation(request["id"], user)
            ok, result = True, {}
    except ApiFailure as failure:
        ok, result = False, {"code": failure.code}
    except ValueError:
        ok, result = False, {"code": "invalid_value"}
    ai_guard.done(approval_id, ok, result)
    ai_log(user, "approved", ok, record["target"], record["device_id"], {"approval": approval_id, **result}, ip=ip)
    changed()
    return {**record, "status": "executed" if ok else "failed", "result": result}


class _Answered:
    """A stand-in for a request where a route's helper answers with req.send(status, body): the answer is returned."""

    def send(self, status, body=None, *_):
        return status, body


class _Captured(_Answered):
    """A stand-in that also tells who asks (a camera picture's helper notes the viewer) and keeps the content type."""

    def __init__(self, handler):
        self.handler = handler
        self.remote_address = getattr(handler, "remote_address", None)

    def client_ip(self):
        return self.handler.client_ip()

    def send(self, status, body=None, content_type="application/json", *_ignored, **_named):
        return status, body, content_type


class AssistHome:
    """The central's side of the assistant (server/assist, `engine.Home`): the user's state, scenes and automations,
    and commands through the same checks as the web UI's (access, protection, the value), each one in the event log."""

    def __init__(self, handler, user, may_control, ai_token=None):
        self.handler, self.user, self.may_control, self.ai_token = handler, user, may_control, ai_token
        self.by_voice = getattr(handler, "by_voice", False)  # said to a voice satellite: who speaks is not known

    def state(self):
        return snapshot(self.user)

    def scenes(self):
        return automations.visible_scenes(self.user)

    def automations(self):
        return [{"id": item["id"], "name": item["name"]} for item in automations.describe(self.user)["automations"]
                if item["enabled"]]

    def command(self, target, device_id, command):
        wanted = {"target": target, "device_id": device_id, **command}
        if self.ai_token is not None:  # the user's AI through the assistant: its levels first
            held = ai_command(self.user, self.ai_token, wanted, self.handler.client_ip())
            if held is not None:
                return False, held[1].get("code")
        if self.by_voice:
            device = user_device(self.user, target, device_id)
            if device is None or ai_policy_module.kept_from_voice(device, command):
                self._log("device", "command", False, target, device_id, event_log.details_of(command))
                return False, "voice_denied"
        try:
            status, body = routes.devices.device_command(_Answered(), central, self.user, wanted)
        except ApiFailure as failure:
            status, body = failure.status, {"code": failure.code}
        except ValueError:
            status, body = 400, {"code": "invalid_value"}
        ok = 200 <= status < 300
        self._log("device", "command", ok, target, device_id, event_log.details_of(command))
        return ok, None if ok else (body or {}).get("code") or "error_%s" % status

    def _ai_steps(self, kind, item_id):
        """None (go on), or the code an AI token (or a voice satellite) gets for a scene or automation."""
        if self.by_voice:
            devices = {(edge["id"], device["id"]): device for edge in controllers_state()["edges"] for device in edge["devices"]}
            scenes = {item["id"]: item for item in automations._scenes()}
            item = next((item for item in (scenes.values() if kind == "scene" else automations._automations())
                         if item["id"] == item_id), None)
            if item and ai_guard_module.steps_kept_from_voice(item["actions"], devices, scenes):
                return "voice_denied"
        if self.ai_token is None:
            return None
        found = next((item for item in (automations._scenes() if kind == "scene" else automations._automations())
                      if item["id"] == item_id), None)
        held = ai_steps(self.user, self.ai_token, kind, found, self.handler.client_ip()) if found else (404, {"code": "not_found"})
        return held and held[1].get("code")

    def run_scene(self, scene_id):
        refused = self._ai_steps("scene", scene_id)
        if refused:
            return False, refused
        try:
            automations.run_scene(self.user, scene_id)
        except ApiFailure as failure:
            return False, failure.code
        self._log("automation", "scene_run", True, None, None, {"id": scene_id})
        return True, None

    def run_automation(self, automation_id):
        """Started in the background (an automation may wait between its steps); "already running" is told now."""
        refused = self._ai_steps("automation", automation_id)
        if refused:
            return False, refused
        if automation_id in automations.running:
            return False, "already_running"

        def run():
            try:
                automations.run_automation(automation_id, self.user)
            except ApiFailure as failure:
                print("assistant: automation %s did not run (%s)" % (automation_id, failure.code), flush=True)
        threading.Thread(target=run, daemon=True, name="assistant-automation").start()
        self._log("automation", "automation_run", True, None, None, {"id": automation_id})
        return True, None

    def _log(self, kind, action, ok, target, device_id, details):
        if events is None:
            return
        target_name, device_name = event_names(target, device_id)
        events.record(kind, action, actor=self.user, source="assistant", ok=ok, ip=self.handler.client_ip(), target=target,
                      target_name=target_name, device_id=device_id, device_name=device_name, details=details)


class ApiContext:
    """What an /api/v1 handler (api_v1.py) may use: the user's state and the central's own actions on the request."""

    def __init__(self, handler, user, body=None):
        self.handler, self.user, self.body = handler, user, body
        self._state = None
        # An AI token's request: every command is checked against the AI levels (ai_policy.py, ai_guard.py).
        self.ai_token = getattr(handler, "token", None) if getattr(handler, "token_scope", None) == "ai" else None

    def ai_levels(self, target, device):
        """For an AI token: {(channel, "<type>#<instance>"): its levels} (see ai_policy.device_levels)."""
        return ai_policy.device_levels(target, device)

    def state(self):
        if self._state is None:
            self._state = snapshot(self.user)
        return self._state

    def command(self, wanted):
        if self.ai_token is not None:
            held = ai_command(self.user, self.ai_token, wanted, self.handler.client_ip())
            if held is not None:
                return held
            reply = routes.devices.device_command(_Answered(), central, self.user, wanted)
            ai_log(self.user, "sent", 200 <= reply[0] < 300, wanted.get("target"), wanted.get("device_id"),
                   event_log.details_of({key: wanted[key] for key in ("on", "brightness", "action", "params") if key in wanted}),
                   self.ai_token, self.handler.client_ip())
            return reply
        return routes.devices.device_command(self.handler, central, self.user, wanted)

    def run(self, kind, item_id):
        """A scene or an automation started through the API (an AI token: by its strictest step's level)."""
        items = automations._scenes() if kind == "scene" else automations._automations()
        item = next((item for item in items if item["id"] == item_id), None)
        if item is None:
            return 404, {"error": "No such %s" % kind, "code": "not_found"}
        if self.ai_token is not None:
            held = ai_steps(self.user, self.ai_token, kind, item, self.handler.client_ip())
            if held is not None:
                return held
        if kind == "scene":
            result = automations.run_scene(self.user, item_id)
        else:
            if item_id in automations.running:
                return 409, {"error": "The automation is running now", "code": "already_running"}
            threading.Thread(target=lambda: automations.run_automation(item_id, self.user), daemon=True).start()
            result = {"started": True}
        if self.ai_token is not None:
            ai_log(self.user, "sent", True, details={kind: item["name"]}, token=self.ai_token, ip=self.handler.client_ip())
        return 200, {"api_version": api_v1.API_VERSION, "ok": True, "result": result}

    def scenes(self):
        return automations.visible_scenes(self.user)

    def home_info(self):
        """The user, the language, the time zone and the units (the MCP's get_home)."""
        from server import mcp as mcp_module
        state = self.state()
        offset = datetime.datetime.now().astimezone().strftime("%z")
        language = (state.get("preferences") or {}).get("language") or "hu"
        return {"user": self.user.get("name"), **mcp_module.now_info(language, "UTC%s:%s" % (offset[:3], offset[3:]))}

    def aliases(self):
        """{v1 device id: its nicknames (every channel's)} (the MCP's search)."""
        found = {}
        for edge in self.state()["edges"]:
            for device in edge.get("devices") or []:
                names = list(device.get("aliases") or [])
                for channel in device.get("channels") or []:
                    names += channel.get("aliases") or []
                if names:
                    found[api_v1.device_id(edge["id"], device)] = names
        return found

    def approval(self, approval_id):
        """A request this AI token made (waiting, approved, rejected…), or None."""
        if self.ai_token is None:
            return None
        return next((item for item in ai_guard.recent(self.user["id"], 200)
                     if item["id"] == approval_id and item.get("token_id") == self.ai_token["id"]), None)

    def propose(self, kind, data, item_id=None, delete=False):
        """An AI's proposed scene or automation (MCP): held for the user's approval."""
        if self.ai_token is None:
            return 403, {"error": "Only an AI connection proposes", "code": "forbidden"}
        return ai_propose(self.user, self.ai_token, self.state(), kind, data, item_id, delete, self.handler.client_ip())

    def item(self, kind, item_id):
        """One of the user's own scenes or automations with v1 device ids, or None."""
        items = automations._scenes() if kind == "scene" else automations._automations()
        found = next((item for item in items if item["id"] == item_id and item["owner_id"] == self.user["id"]), None)
        if found is None:
            return None
        keys = ("id", "name", "actions") + (("enabled", "trigger", "loop_limit") if kind == "automation" else ())
        return ids_outside(self.state(), {key: found.get(key) for key in keys})

    def automation_options(self, device_id):
        """What an automation may watch and set on one device (v1 id): its readings, buttons' events and settings."""
        target, device = api_v1.find(self.state(), device_id)
        if device is None:
            return None
        from server import automation_features
        return {"settable": automation_features.settable_features(device),
                "watchable": automation_features.watchable_features(device)}

    def automations_list(self):
        return [{"id": item["id"], "name": item["name"], "enabled": item["enabled"]}
                for item in automations.describe(self.user)["automations"]]

    def live(self, wanted):
        return routes.devices.device_live(self.handler, central, self.user, wanted)

    def apply_tag(self, wanted):
        if self.ai_token is not None:  # an AI switches the devices one by one (each checked on its own)
            return [{"ok": False, "error": "ai_use_devices"}]
        return automations._apply_all(self.user, [{"type": "tag", **wanted}])

    def camera_picture(self, target, device_id, width=None):
        """A camera's picture for the MCP: (status, bytes or error body, content type), with the same checks."""
        refused = self._camera_refused(target, device_id)
        if refused:
            return refused[0], refused[1], "application/json"
        query = {"target": [target], "device_id": [device_id], **({"width": [str(width)]} if width else {})}
        return routes.camera.picture(_Captured(self.handler), central, self.user, "/api/camera/snapshot", query)

    def _camera_refused(self, target, device_id):
        """None, or the (status, body) an AI token gets for a camera's picture: the connection's own say (camera
        pictures yes/no) and the camera's AI read level (by default an AI may not see it)."""
        if self.ai_token is None:
            return None
        device = user_device(self.user, target, device_id)
        levels = ai_policy.pictures(target, device) if device else {}
        camera_allowed = (self.ai_token.get("options") or {}).get("camera") is True
        level_allowed = any(level == "allow" for level in levels.values())
        if camera_allowed and level_allowed:
            return None
        ai_log(self.user, "denied", False, target, device_id, {"read": "camera"}, self.ai_token, self.handler.client_ip())
        reason = "connection" if not camera_allowed else "level"
        return 403, {"error": "This AI connection may not see camera pictures" if reason == "connection" else
                     "An AI may not see this camera's picture (Admin > AI access: the camera's picture)",
                     "code": "ai_denied", "rule": {"read": "camera", "why": reason},
                     "link": {"controller": target, "device_id": device_id}}

    def camera_snapshot(self, target, device_id):
        refused = self._camera_refused(target, device_id)
        if refused:
            return refused
        return routes.camera.picture(self.handler, central, self.user, "/api/camera/snapshot",
                                     {"target": [target], "device_id": [device_id]})

    def events(self):
        return routes.devices.event_stream(self.handler, central, self.user,
                                           levels=self.ai_levels if self.ai_token is not None else None)

    @staticmethod
    def _assistant():
        try:  # loaded when first asked: a central without its packages (hassil) still runs, the assistant says so
            from server.assist import engine as assist_engine
        except ImportError as error:
            raise ApiFailure(503, "assistant_unavailable", "The assistant's packages are missing: %s" % error)
        return assist_engine

    def _may_control(self):
        """A read-only token, or an AI connection made to only ask, sends no command through the assistant."""
        return getattr(self.handler, "token_scope", None) != "read" and \
            not (self.ai_token is not None and (self.ai_token.get("options") or {}).get("read_only"))

    def assist_suggestions(self, language):
        home = AssistHome(self.handler, self.user, self._may_control(), self.ai_token)
        return self._assistant().suggestions(home, language)

    def assist(self, text, language, conversation_id, choice, room=None):
        assist_engine = self._assistant()
        home = AssistHome(self.handler, self.user, self._may_control(), self.ai_token)
        try:
            return assist_engine.answer(home, text, language, conversation_id, self.user["id"], choice, room)
        except Exception as error:  # a fault in understanding one sentence answers that request, nothing more
            print("assistant: a sentence could not be answered: %s: %s" % (type(error).__name__, error), flush=True)
            raise ApiFailure(500, "assistant_error", "The assistant could not answer this")


class CentralHandler(Handler):
    allowed_hosts = browser_hosts

    def host_allowed(self, host):
        return browser_host_allowed(host, self.connection.getsockname()[0])

    def current_user(self):
        """The session's user; on /api/v1 also a personal API token's (`self.token_scope` says which kind)."""
        self.token_scope, self.token = None, None
        bearer = api_tokens_module.bearer(self.headers)
        if bearer is not None:
            path = urlsplit(self.path).path
            found = (api_tokens.details(bearer) or ai_oauth.details(bearer)) \
                if path == "/api/v1" or path.startswith("/api/v1/") else None
            if found is None:
                return None
            user = accounts.user(found["user_id"])
            self.token_scope = found["scope"] if user else None
            self.token = found if user else None
            self.event_user = user
            return user
        user = session_user(session_token(self.headers))
        self.event_user = user
        return user

    def allowed(self):
        """Local and LAN requests as before; a request from the tunnel only on the public name over HTTPS."""
        self.remote_address = None
        if self.headers.get("X-George-Tunnel") is None:
            return super().allowed()
        if not from_tunnel(self.headers.get("X-George-Tunnel"), self.client_address[0]):
            return False
        host = self.headers.get("Host", "").lower()
        with remote_lock:
            hostname = remote_cache["hostname"] if remote_cache and remote_cache["enabled"] else None
        origin = self.headers.get("Origin")
        if hostname is None or host.split(":")[0] != hostname or (origin and origin.lower() != "https://" + host):
            return False
        self.remote_address = self.headers.get("X-George-Remote-Addr", "")[:64]
        return True

    def client_ip(self):
        return self.remote_address or self.client_address[0]

    def base_url(self):
        """This central's address as this request reached it: the relay's HTTPS name, or the local one."""
        return ai_oauth_module.valid_base("https" if self.remote_address is not None else "http", self.headers.get("Host", ""))

    def oauth_post(self, path):
        """The AI apps' sign-in endpoints (ai_oauth.py): the token (a form) and the registration (JSON)."""
        base, ip = self.base_url(), self.client_ip()
        try:
            length = int(self.headers.get("Content-Length", "0"))
            if base is None or not 0 < length <= 8192:
                raise ai_oauth_module.OAuthError(400, "invalid_request", "Invalid request")
            raw = self.rfile.read(length)
            if path == "/oauth/register":
                try:
                    data = json.loads(raw)
                except ValueError:
                    raise ai_oauth_module.OAuthError(400, "invalid_client_metadata", "The body is JSON")
                return self.send(201, ai_oauth.register(data, ip))
            if self.headers.get_content_type() != "application/x-www-form-urlencoded":
                raise ai_oauth_module.OAuthError(400, "invalid_request", "The body is a form (application/x-www-form-urlencoded)")
            body, event = ai_oauth.token(parse_qs(raw.decode("utf-8", "replace"), keep_blank_values=True), ip)
            if event:
                user = accounts.user(event["user_id"])
                if event["kind"] == "connected":
                    ai_log(user, "connected", True, details={"app": event["app"], "name": event["name"], "via": "oauth"}, ip=ip)
                else:
                    ai_log(user, "connection_ended", False, details={"reason": "refresh_token_reused"}, ip=ip)
                    changed()
                    raise ai_oauth_module.OAuthError(400, "invalid_grant", "The refresh token was used before")
                changed()
            return self.send(200, body, headers={"Pragma": "no-cache"})
        except ai_oauth_module.OAuthError as error:
            return self.send(error.status, error.body())

    def do_POST(self):
        path = urlsplit(self.path).path
        if path in ("/oauth/token", "/oauth/register"):
            if not self.allowed():
                return self.send(403, {"error": "Only same-origin local requests are allowed"})
            return self.oauth_post(path)
        if path == "/api/home-import":
            return self.read_home_backup()
        # A Screen's background picture comes as it is (not JSON: the JSON requests are limited to 64 KB).
        if path != "/api/screens/background":
            return super().do_POST()
        if not self.allowed():
            return self.send(403, {"error": "Only same-origin local requests are allowed"})
        try:
            user = self.signed_in()
            length = int(self.headers.get("Content-Length", "0"))
            if not 0 < length <= screens_module.MAX_IMAGE_BYTES:
                raise ApiFailure(413, "image_too_large", "At most 3 MB")
            data = self.rfile.read(length)
            screen_id = parse_qs(urlsplit(self.path).query).get("id", [""])[0]
            background = screens.upload_background(user, screen_id, data, self.headers.get_content_type())
            return self.send(200, {"background": background})
        except ApiFailure as failure:
            self.send(failure.status, failure.body())
        except ValueError as error:
            self.send(400, {"error": str(error)})

    def read_home_backup(self):
        """A Home Assistant's backup, read while it arrives (tens of gigabytes may come, nothing is stored of it)."""
        if not self.allowed():
            return self.send(403, {"error": "Only same-origin local requests are allowed"})
        body = None
        try:
            user = self.signed_in()
            if user["role"] != "admin" or self.remote_address is not None:
                raise ApiFailure(403, "forbidden", "Only an admin, from the home network")
            length = int(self.headers.get("Content-Length", "0"))
            if length <= 0:
                raise ValueError("Invalid request length")
            body = ha_import_module.Body(self.rfile, length)
            answer = 200, ha_imports.read(user["id"], body)
        except ApiFailure as failure:
            answer = failure.status, failure.body()
        except ha_import_module.BadBackup as error:
            answer = 400, {"error": "This backup cannot be read", "code": str(error)}
        except ValueError as error:
            answer = 400, {"error": str(error)}
        # What is left of the file is taken too: a browser that is still sending does not read the answer.
        if body is None or not body.finish():
            self.close_connection = True
        self.send(*answer)

    def do_GET(self):
        # "Is the central here?" Browsers ask every node after losing the connection, from another origin.
        if urlsplit(self.path).path == "/api/ping":
            host = self.headers.get("Host", "").split(":")[0].lower()
            through_tunnel = self.headers.get("X-George-Tunnel") is not None and self.allowed()
            if not through_tunnel and (not self.host_allowed(host) or not local_or_private_client(self.client_address[0])):
                return self.send(403, {"error": "Only local requests are allowed"})
            return self.send(200, {"role": "leaving" if handing_over else "central", "epoch": epoch,
                                   "port": config["central_port"]}, headers={"Access-Control-Allow-Origin": "*"})
        super().do_GET()

    def handle_get(self):
        try:
            self.route_get()
        except ApiFailure as failure:
            self.send(failure.status, failure.body())

    def handle_post(self, data):
        self.sent_status, self.event_user, self.event_reason = None, None, None
        try:
            self.route_post(data)
        except ApiFailure as failure:
            self.send(failure.status, failure.body())
        finally:
            try:
                self.log_event(data)
            except Exception as error:  # the log must never break the request it records
                print("event log: %s" % error, flush=True)

    def send(self, code, *args, **kwargs):
        self.sent_status = code
        return super().send(code, *args, **kwargs)

    def log_event(self, data):
        """The event log's entry for this write (event_log.ROUTES), when it succeeded; a sign-in also when not."""
        if events is None:
            return
        path, status = urlsplit(self.path).path, self.sent_status or 0
        data = data if isinstance(data, dict) else {}
        source = "remote" if getattr(self, "remote_address", None) is not None else "ui"
        if path == "/api/login":
            email = str(data.get("email") or "")[:80]
            reason = None if status == 200 and not self.event_reason else self.event_reason or (
                "too_many_attempts" if status == 429 else "invalid_credentials")
            events.record("account", "login", actor=self.event_user or email or None, source=source, ok=status == 200,
                          ip=self.client_ip(), details={"email": email} if reason is None else {"email": email, "reason": reason})
            return
        if path == "/api/pair":
            events.record("system", "controller_paired", source=source, ok=status == 200, ip=self.client_ip())
            return
        if path in ("/api/password/forgot", "/api/password/reset"):
            # Asked for an address with no account: recorded as not sent, under the address asked.
            email = str(data.get("email") or "")[:80] if path.endswith("forgot") else None
            known = self.event_user is not None
            events.record("account", "password_reset_request" if email is not None else "password_reset",
                          actor=self.event_user or email or None, source=source, ok=status == 200 and known, ip=self.client_ip(),
                          details={"email": email} if email is not None else {"reason": self.event_reason} if self.event_reason else {})
            return
        if path == "/api/v1/assist":
            return  # what it typed is not kept; each command it gave is logged on its own (source "assistant")
        if getattr(self, "token_scope", None) == "ai":
            return  # an AI token's steps are logged by the gate (kind "ai": denied, held, approved, sent)
        if path.startswith("/api/v1/"):
            kind, action = event_log.V1_COMMAND
            source = "api"
        elif path in event_log.ROUTES:
            kind, action = event_log.ROUTES[path]
        else:
            return
        if not 200 <= status < 300:
            return
        target = data.get("target") or (data.get("id") if path.startswith("/api/controllers/") else None)
        target = target if isinstance(target, str) else None
        device_id = data.get("device_id") if isinstance(data.get("device_id"), str) else None
        target_name, device_name = event_names(target, device_id)
        details = event_log.details_of(data)
        if path.startswith("/api/v1/"):
            details["path"] = path[:160]
        events.record(kind, action, actor=self.event_user, source=source, ip=self.client_ip(), target=target,
                      target_name=target_name, device_id=device_id, device_name=device_name, details=details)

    def signed_in(self):
        user = self.current_user()
        if user is None:
            raise ApiFailure(401, "login_required", "Login required")
        return user

    def route_get(self):
        path = urlsplit(self.path).path
        query = parse_qs(urlsplit(self.path).query)
        if self.path == "/":
            built_app = Path(__file__).with_name("central") / "dist" / "index.html"
            if not built_app.is_file():  # the UI is not built yet (cd central && npm run build)
                return self.send(503, b"Perecix Home: the web UI is not built (cd central && npm run build).",
                                 "text/plain; charset=utf-8")
            return self.send(200, built_app.read_bytes(), "text/html; charset=utf-8")
        if path in ("/install.sh", "/install.ps1") and not self.remote_address:
            try:
                pairing.require_available()
            except ApiFailure as failure:
                return self.send(failure.status, failure.body())
        if path == "/install.sh" and not self.remote_address:
            host = self.headers.get("Host", "")
            try:
                script = install_script("http://" + host)
            except ValueError:
                return self.send(400, {"error": "Invalid address", "code": "invalid_request"})
            return self.send(200, script.encode("utf-8"), "text/x-shellscript; charset=utf-8")
        if path == "/install.ps1" and not self.remote_address:
            # Windows: the pairing code rides in the address (PowerShell's `irm … | iex` passes no arguments).
            host = self.headers.get("Host", "")
            try:
                script = install_script_windows("http://" + host, query.get("code", [""])[0].strip().upper())
            except ValueError:
                return self.send(400, {"error": "Invalid address or pairing code", "code": "invalid_request"})
            return self.send(200, script.encode("utf-8"), "text/plain; charset=utf-8")
        if path == "/install/bundle.tar.gz" and self.remote_address is None:
            platform = query.get("platform", [""])[0]
            try:
                bundle = pairing.bundle(platform)
            except ValueError:
                if installed_home and platform in PLATFORMS:
                    return self.send(503, {"error": "Controller installer unavailable", "code": "installer_unavailable"})
                return self.send(404, {"error": "This machine is not supported yet.", "code": "unsupported_platform"})
            if isinstance(bundle, bytes):
                return self.send(200, bundle, "application/gzip")
            with bundle:
                try:
                    length = bundle.tell()
                    bundle.seek(0)
                except OSError:
                    return self.send(503, {"error": "Installer unavailable"})
                try:
                    self.send_response(200)
                    self.send_header("Content-Type", "application/gzip")
                    self.send_header("Content-Length", str(length))
                    self.send_header("Cache-Control", "no-store")
                    self.end_headers()
                    shutil.copyfileobj(bundle, self.wfile, length=65536)
                except OSError:
                    self.close_connection = True
            return
        if path.startswith("/.well-known/oauth-") or path == "/oauth/authorize":
            return self.oauth_get(path, query)
        if not path.startswith("/api/"):
            dist = (Path(__file__).with_name("central") / "dist").resolve()
            asset = (dist / unquote(path).lstrip("/")).resolve()
            if dist in asset.parents and asset.is_file():
                content_type = mimetypes.guess_type(asset.name)[0] or "application/octet-stream"
                if content_type.startswith("text/") or content_type in ("application/javascript", "application/json"):
                    content_type += "; charset=utf-8"
                return self.send(200, asset.read_bytes(), content_type)
            return self.send(404, {"error": "Not found"})
        return self.dispatch("GET", path, query=query)

    def oauth_get(self, path, query):
        """The sign-in's metadata (RFC 9728, 8414) and its start in the browser (to the consent page)."""
        base = self.base_url()
        if base is None:
            return self.send(400, {"error": "Invalid host"})
        if path in ("/.well-known/oauth-protected-resource", "/.well-known/oauth-protected-resource" + ai_oauth_module.MCP_PATH):
            return self.send(200, ai_oauth.resource_metadata(base))
        if path in ("/.well-known/oauth-authorization-server", "/.well-known/oauth-authorization-server" + ai_oauth_module.MCP_PATH):
            return self.send(200, ai_oauth.server_metadata(base))
        if path != "/oauth/authorize":
            return self.send(404, {"error": "Not found"})
        try:
            request_id = ai_oauth.authorize(query, base, self.client_ip())
        except ai_oauth_module.Redirect as back:
            return self.send(302, b"", "text/plain", {"Location": back.url})
        except ai_oauth_module.OAuthError as error:
            return self.send(error.status, ("Perecix Home: %s (%s)" % (error.description, error.code)).encode("utf-8"),
                             "text/plain; charset=utf-8")
        return self.send(302, b"", "text/plain", {"Location": "/#/ai-access/" + request_id})

    def dispatch(self, method, path, query=None, data=None):
        """Answers an /api/ request through its route (server/routes; the public API through api_v1)."""
        self.route_path, self.query, self.data, self.user = path, query or {}, data, None
        if path == ai_oauth_module.MCP_PATH and (self.current_user() is None or self.token is None):
            # Not (or no longer) signed in: the app learns where to sign in (or to refresh its token).
            base = self.base_url() or ""
            return self.send(401, {"error": "An AI connection's token is needed", "code": "invalid_token"},
                             headers={"WWW-Authenticate": ai_oauth_module.mcp_challenge(base)})
        if path == "/api/v1" or path.startswith("/api/v1/"):
            return self.api_v1(method, self.signed_in(), data)
        try:
            route, parameters = routes.WEB.match(method, path)
        except NoRoute:
            self.signed_in()  # who is not signed in learns nothing about the paths
            return self.send(404, {"error": "Not found"})
        if route.access != "public":
            self.user = self.signed_in()
            if route.access == "admin":
                accounts.require_admin(self.user)
        return route.handler(self, central, **parameters)

    def route_post(self, data):
        if handing_over:
            return self.send(503, {"error": "The central is just moving to another controller.", "code": "handover"})
        return self.dispatch("POST", urlsplit(self.path).path, data=data)

    def api_v1(self, method, user, data=None):
        """The public API: answered through api_v1's router (the route, the token's scope, the handler). A capability
        command becomes today's command, then the very same checks run (access, protection, the value) as for the
        web UI's own commands."""
        context = ApiContext(self, user, data)
        answer = api_v1.dispatch(method, urlsplit(self.path).path, context, getattr(self, "token_scope", None))
        return self.send(*answer) if isinstance(answer, tuple) else answer


def restore(path):
    """Puts a downloaded backup in place as this node's central data (the previous file is kept beside it)."""
    with socket.socket() as probe:
        probe.settimeout(0.5)
        if probe.connect_ex(("127.0.0.1", int(config["central_port"]))) == 0:
            raise SystemExit("A central is running on port %s: stop it before restoring." % config["central_port"])
    with open(path, encoding="utf-8") as file:
        bundle = json.load(file)
    cluster.check_bundle(bundle)
    if data_paths["db"].is_file():
        kept = data_paths["db"].with_name(data_paths["db"].name + ".before-restore-%s" % time.strftime("%Y%m%d-%H%M%S"))
        data_paths["db"].replace(kept)
        print("Previous database kept as %s" % kept.name)
    meta = cluster.store_bundle(data_paths, bundle)
    state = cluster.read_json(data_paths["state"], {})
    state["epoch"] = max(int(state.get("epoch", 0)), int(meta["epoch"] or 0))
    cluster.write_json(data_paths["state"], state)
    print("Restored the central data of %s (made %s) for %s." % (
        meta["central"], time.strftime("%Y-%m-%d %H:%M", time.localtime(meta["created_at"] or 0)), central_edge_id))


def capture_controllers():
    from server import updates
    from server.pairing import CONTROLLER_FILES

    project = Path(__file__).resolve().parent
    if installed_home:
        return updates.Releases.installed(project, config_path.parent, APP_VERSION)
    updates.capture(project, CONTROLLER_FILES)
    return None


controller_releases = None
if __name__ == "__main__":
    controller_releases = capture_controllers()
    if args.restore:
        restore(args.restore)
    elif args.serve or node_config is None:
        # A plain central (no controller of its own, no failover) also runs directly.
        serve(config["central_port"], CentralHandler, initialize_services, addresses=listen_addresses)
    else:
        from controller import node
        node.run_node(config_path, central_edge_id, prefer_central=True, lan_address=args.lan_address,
                      prefix="[%s] " % central_edge_id)
