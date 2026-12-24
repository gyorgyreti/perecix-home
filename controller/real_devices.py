"""The real devices of one controller: what it found on the network, the keys it got, the devices it manages.

Everything here stays on the controller; the central only relays the requests (`devices_request`) and keeps
an encrypted copy of each added device, so the device can be handed to another controller even when this
one is offline. A device is managed by exactly one controller at a time.

Drivers: Tuya smart plugs (drivers/tuya.py) and Android TVs (drivers/androidtv.py). A "protected" device is
never switched, whoever asks (e.g. the plug the controller's own machine is powered from).

A device's `key` is what the controller needs to reach it: a Tuya plug's local key, or a TV's paired
certificate (JSON). It moves with the device record (through the central, encrypted), never to the browser.
"""

import json
import os
import queue
import re
import sqlite3
import sys
import threading
import time

from controller import simulated_devices
from controller.real_adding import Adding
from controller.real_cameras import Cameras

# Taken from here by the tests and the central's directory.
from controller.real_common import (  # noqa: F401,I001
    ACCOUNT_DRIVERS,
    BLE_FIND_SECONDS,
    CONTRIBUTED,
    EXTENDER_SECONDS,
    KEYED_DRIVERS,
    NEW_IP_HEARD_SECONDS,
    OFFLINE_AFTER,
    OPTIONAL_KEY_DRIVERS,
    POLL_SECONDS,
    REPORT_GAP,
    SCENES_ADDRESS,
    SHELLY_WS_PORT,
    SIGHTING_WRITE_SECONDS,
    STANDARD_DRIVERS,
    TV_VERSION,
    VERIFY_SECONDS,
    DeviceError,
    clean_record,
    tuya_kind,
    weather_readings,
    with_demo,
)
from controller.real_handover import Handover
from controller.real_live import LiveControl
from controller.real_settings import Settings
from controller.storage import open_db
from drivers import androidtv, triones, tuya
from drivers._core import ble_proxy, legacy, registry
from drivers._core.address import Address
from drivers._core.camera import camera_key, split_key
from drivers._core.errors import DriverError
from drivers._core.host import DriverHost


class RealDevices(LiveControl, Adding, Handover, Cameras, Settings):
    def __init__(self, path, analytics, log=print, now=time.time, discovery=True):
        self.analytics, self.log, self.now = analytics, log, now
        self.reports_seen = {}  # device id -> (its report time, its states) last logged (see _log_report)
        self.lock = threading.RLock()
        self.db = open_db(path)
        self.db.row_factory = sqlite3.Row
        with self.db:
            self.db.execute("""CREATE TABLE IF NOT EXISTS devices (
                id TEXT PRIMARY KEY, name TEXT NOT NULL, kind TEXT NOT NULL, driver TEXT NOT NULL, address TEXT NOT NULL,
                ip TEXT NOT NULL, version TEXT NOT NULL, key TEXT NOT NULL, protected INTEGER NOT NULL DEFAULT 0,
                product TEXT, added_at REAL NOT NULL, UNIQUE (driver, address))""")
            # Keys the admin gave this controller (e.g. the tinytuya wizard's devices.json): devices with a
            # known key can be added with one click.
            self.db.execute("""CREATE TABLE IF NOT EXISTS known_keys (
                driver TEXT NOT NULL, address TEXT NOT NULL, name TEXT, key TEXT NOT NULL, version TEXT,
                category TEXT, product TEXT, imported_at REAL NOT NULL, PRIMARY KEY (driver, address))""")
            # The Tuya cloud account the admin chose to keep here (Access ID, Secret, data centre): sleeping battery
            # sensors and devices not on this network are read through it, and the app's scenes run. Never sent back.
            # A Tuya device's own DP map (codes, types, values) as the cloud gave it with its key (see tuya.dp_spec).
            if "mapping" not in {row[1] for row in self.db.execute("PRAGMA table_info(known_keys)")}:
                self.db.execute("ALTER TABLE known_keys ADD COLUMN mapping TEXT")
            self.db.execute("""CREATE TABLE IF NOT EXISTS tuya_cloud (
                id INTEGER PRIMARY KEY CHECK (id = 1), access_id TEXT NOT NULL, secret TEXT NOT NULL,
                region TEXT NOT NULL, kept_at REAL NOT NULL)""")
            # A device added before the controller heard it: it is tried when it first announces itself.
            if "waiting" not in {row[1] for row in self.db.execute("PRAGMA table_info(devices)")}:
                self.db.execute("ALTER TABLE devices ADD COLUMN waiting INTEGER NOT NULL DEFAULT 0")
            # What the controller heard on its network, and when (battery devices are heard only now and then).
            self.db.execute("""CREATE TABLE IF NOT EXISTS sightings (
                driver TEXT NOT NULL, address TEXT NOT NULL, ip TEXT NOT NULL, version TEXT, product TEXT,
                first_seen REAL NOT NULL, last_seen REAL NOT NULL, PRIMARY KEY (driver, address))""")
            # The name a device announces (a TV's own name; Tuya devices tell none).
            if "name" not in {row[1] for row in self.db.execute("PRAGMA table_info(sightings)")}:
                self.db.execute("ALTER TABLE sightings ADD COLUMN name TEXT")
            # A driver's own fields of a device (e.g. a Shelly's app and channel names, as JSON), and whether the
            # device is simulated (a driver's mock, added by an admin to try a device without having it).
            columns = {row[1] for row in self.db.execute("PRAGMA table_info(devices)")}
            if "extra" not in columns:
                self.db.execute("ALTER TABLE devices ADD COLUMN extra TEXT")
            if "simulated" not in columns:
                self.db.execute("ALTER TABLE devices ADD COLUMN simulated INTEGER NOT NULL DEFAULT 0")
            # The controller's own notes (e.g. that a simulated controller got its starting devices).
            self.db.execute("CREATE TABLE IF NOT EXISTS meta (key TEXT PRIMARY KEY, value TEXT NOT NULL)")
        self.sightings = {(row["driver"], row["address"]): dict(row) for row in self.db.execute("SELECT * FROM sightings")}
        self.written = {}
        self.state = {}
        self.plugs = {}
        self.failures = {}
        self.results = queue.Queue()
        self.changed = threading.Event()
        self.listening = False
        self.listen_lock = threading.Lock()
        self.listen_started = self.listen_until = 0.0
        self.verify_tried = {}
        self.tvs = {}
        self.leds = {}  # device id -> Bluetooth address
        # Dragged colours: the newest to write per strip, who writes it, and the drag's colour and brightness so far.
        self.live_values, self.live_writers, self.live_last = {}, set(), {}
        # Bluetooth only where the package is there (the Mac's runtime); elsewhere these devices are not offered.
        # On macOS only from inside the Perecix Home app (run.sh says so): a plain process that touches Bluetooth
        # there is stopped by the system at once, before it could even report in.
        allowed = sys.platform != "darwin" or os.environ.get("GEORGE_HOME_BLUETOOTH") == "1"
        self.local_ble = discovery and allowed and triones.available()
        # The Bluetooth work's own loop: the machine's Bluetooth, and the LED strips an ESPHome Bluetooth proxy hears
        # (LEDBLE-14: no Bluetooth needed here for those).
        self.ble = triones.Runner() if discovery else None
        self.ble_via = {}  # a Bluetooth address -> the proxy it was heard through lately (shown when adding it)
        # The driver host: commands and live values go through the standard drivers (the LED strips first; the
        # others follow). Finding, adding and reading the state still go the old way for now.
        self.host = DriverHost()
        if self.ble is not None:
            from drivers.triones.connection import TrionesConnection
            from drivers.triones.driver import TrionesDriver
            self.host.add(TrionesDriver(connection_factory=lambda address: TrionesConnection(address, self.ble)))
        from drivers.tuya.connection import TuyaConnection
        from drivers.tuya.driver import TuyaDriver
        # A plug's link is the one this controller already holds (with its key) for reading it (self.plugs); with the
        # Tuya cloud account kept, a device without an address here (or not answering) goes through the cloud.
        def tuya_link(record):
            plug = self.plugs.get(record["id"])
            link = TuyaConnection.around(plug if plug is not None and plug.ip else None)
            link.address, link.cloud = record["address"], record.get("cloud")
            link.scene_sources = list(record.get("scene_sources") or [])
            return link
        # A sleeping Tuya sensor's last report is kept next to the database (shown after a restart until it wakes).
        self.host.add(TuyaDriver(connection_factory=tuya_link,
                                 data_dir=os.path.dirname(os.path.abspath(path)) if path != ":memory:" else None))
        from drivers.androidtv.connection import TvConnection
        from drivers.androidtv.driver import AndroidTvDriver
        # A TV's remote link is the one this controller already runs for its state (self.tvs).
        self.host.add(AndroidTvDriver(connection_factory=lambda record: TvConnection.around(self.tvs[record["id"]]),
                                      pairing_factory=lambda ip, credentials: androidtv.Pairing(ip, credentials), log=log))
        from drivers.cast.driver import CastDriver
        self.host.add(CastDriver(log=log))
        from drivers.hue.driver import HueDriver
        self.host.add(HueDriver(log=log))
        from drivers.shelly.driver import ShellyDriver
        self.host.add(ShellyDriver())
        from drivers.ecowitt.driver import EcowittDriver
        self.host.add(EcowittDriver())
        from drivers.gree.driver import GreeDriver
        self.host.add(GreeDriver())
        if self.local_ble:
            # A baby swing over Bluetooth: its lasting link on the shared Bluetooth runner (user commands first).
            from drivers.mamaroo.driver import MamarooDriver
            self.host.add(MamarooDriver(runner=self.ble))
            # Key finders (iTag, Blow KL01): a lasting link each for their button, on the same runner.
            from drivers.itag.driver import ItagDriver
            self.host.add(ItagDriver(runner=self.ble, log=log))
        # Contributed drivers (drivers/<id>/ on the disk): each with its own connection.py; one that does not load
        # is left out (and logged), the others and the controller go on.
        # A contributed driver may keep its own files (a camera's settings and event pictures) next to the database.
        data_dir = os.path.dirname(os.path.abspath(path)) if path != ":memory:" else None
        for driver_id in CONTRIBUTED:
            try:
                self.host.add(registry.load(driver_id, log=log, data_dir=data_dir))
            except Exception as error:  # a contributed driver's own code: anything may go wrong
                log("driver %s not loaded: %s" % (driver_id, error))
        # Simulated devices: the drivers' own mocks, on a host of their own (see simulated_devices.py).
        self.sim = simulated_devices.Simulator(log=log)
        # A standard driver tells when a device changed by itself (a push): its new model is read at once.
        # Cameras: one stream gateway for every camera here, real and simulated (drivers/_core/streams.py).
        from drivers._core.streams import Gateway
        self.streams = Gateway(self._stream_source, data_dir=data_dir, log=log, replay_source=self._replay_source)
        # Copies of other controllers' event clips (the central mirrors them here: CAM-H5); no camera is read.
        self.mirror = Gateway(None, data_dir=data_dir, log=log, folder="camera-mirror")
        for host in (self.host, self.sim.host):
            for driver in host.drivers.values():
                if hasattr(driver, "on_update"):
                    driver.on_update = self._pushed
                if hasattr(driver, "camera_streams"):
                    driver.camera_streams = self.streams
        self.pairings = {}
        self.closed = False  # its databases are closed: background reads stop
        self.tuya_models = set()  # real Tuya devices followed by their channel model (every one, when the host has the driver)
        # Each read (a plug's poll, a channel model's read) is numbered when it starts: a slow read begun before a
        # command or a change must not overwrite what a later one already put in the state.
        self.reads_started = {}
        self.reads_applied = {}
        self.finding = threading.Lock()
        self.tuya_cloud = None  # the kept Tuya cloud account's link (a real one), or None
        self.tuya_account = None  # {"access_id", "region", "simulated"} of the kept one (no secret), or None
        self._load_cloud()
        self._keep_categories()
        for row in self.db.execute("SELECT * FROM devices"):
            self._load(dict(row))
        # One shared discovery for every driver, as their manifests ask (UDP for Tuya, mDNS for TVs, Bluetooth for
        # the LED strips); each driver reads its own hits.
        if discovery:
            from drivers._core.discovery import DiscoveryService
            from drivers.triones.connection import scan_all
            local = (lambda: self.ble.run(scan_all(6), 30)) if self.local_ble else (lambda: [])
            # What the ESPHome Bluetooth proxies hear joins the machine's own scan (and comes at once when new).
            self.discovery = DiscoveryService(list(self.host.drivers.values()), self._candidate, log,
                                              ble_scan=lambda: local() + self._proxies_heard(ble_proxy.heard()))
            ble_proxy.listen(self._proxy_news)
            if self.host.handles("shelly"):
                # The Gen1 devices' CoIoT and the battery devices' WebSocket (they wake up and report).
                self.host.driver("shelly").start_listeners(SHELLY_WS_PORT, log=log)
        else:
            self.discovery = None
        self.find_tvs = discovery

    # ---- running ---------------------------------------------------------------------------------

    def close(self):
        """Closes its databases under their locks: a background read or command still running meanwhile is never in
        the middle of a query (closing a connection under a running query crashes Python itself), and such a thread
        ends quietly at its next step. The lasting links to the devices are ended too."""
        with self.lock:
            self.closed = True
            self.db.close()
            remotes, devices = list(self.tvs.values()), list(self.state)
        if self.analytics:
            self.analytics.close()
        for remote in remotes:
            remote.stop()
        for device_id in devices:
            self.host.forget(device_id)
            self.sim.host.forget(device_id)

    def start(self):
        if self.discovery:
            self.listening = self.discovery.start()
        threading.Thread(target=self._poll_loop, daemon=True, name="real-devices").start()
        if self.ble:
            threading.Thread(target=self._ble_loop, daemon=True, name="led-refresh").start()
        for remote in list(self.tvs.values()):
            remote.start()

    def _load(self, row, start=False):
        device_id = row["id"]
        self.host.forget(device_id)  # paired again: the drivers' links of the old one go
        self.sim.host.forget(device_id)
        base = {"id": device_id, "name": row["name"], "kind": row["kind"], "on": False, "online": False,
                "real": True, "driver": row["driver"], "protected": bool(row["protected"]),
                "meter": None, "waiting": bool(row.get("waiting", 0)), "problem": None,
                "simulated": bool(row.get("simulated", 0))}
        if row.get("simulated") or row["driver"] in STANDARD_DRIVERS:
            # A driver's mock or a standard driver's device: it reports its own channel model (below).
            if row["kind"] == "tv":
                base.update(on=None, volume=None, muted=None, channel=None, input=None, app=None, state_source="reported")
        elif row["driver"] == androidtv.DRIVER:
            remote = androidtv.Remote(row["ip"], json.loads(row["key"]), log=self.log,
                                      on_change=lambda state, device_id=device_id: self._tv_changed(device_id, state))
            self.tvs[device_id] = remote
            base.update(on=None, volume=None, muted=None, channel=None, input=None, app=None, state_source="reported")
        elif row["driver"] == triones.DRIVER:
            self.leds[device_id] = row["address"]
            base.update(color="#ffffff", brightness=100, effect=None, effect_speed=50)
        else:
            # Marked first: the poll loop must never read it as a bare plug, even between these two lines.
            if self._tuya_channels(row):
                self.tuya_models.add(device_id)  # its channel model (a plug's extras, a strip's sockets, a vacuum), read below
            self.plugs[device_id] = tuya.Plug(row["address"], row["ip"], row["key"], row["version"])
        self.state[device_id] = base
        self.failures[device_id] = OFFLINE_AFTER
        if self.analytics:
            self.analytics.track(device_id, row["kind"])
        if start and device_id in self.tvs:
            self.tvs[device_id].start()  # after its state exists: the TV's first report goes there
        if row.get("simulated") or row["driver"] in STANDARD_DRIVERS or device_id in self.tuya_models:
            threading.Thread(target=self._refresh_model, args=(device_id,), daemon=True).start()

    def _load_cloud(self):
        """The kept Tuya cloud account -> its link (a simulated account's is only shown, it reaches no device)."""
        with self.lock:
            row = self.db.execute("SELECT * FROM tuya_cloud WHERE id = 1").fetchone()
        if row is None:
            self.tuya_cloud, self.tuya_account = None, None
        else:
            simulated = (row["access_id"], row["secret"]) == simulated_devices.SIM_CLOUD
            self.tuya_account = {"access_id": row["access_id"], "region": row["region"], "simulated": simulated}
            self.tuya_cloud = None if simulated else tuya.CloudLink(
                {"access_id": row["access_id"], "secret": row["secret"], "region": row["region"]})
        if self.host.handles(tuya.DRIVER):
            with self.lock:
                ids = [row["id"] for row in self.db.execute("SELECT id FROM devices WHERE driver = ? AND simulated = 0",
                                                            (tuya.DRIVER,))]
            for device_id in ids:
                self.host.driver(tuya.DRIVER).forget(device_id)  # its link is made again, with the account or without

    def cloud_forget(self, message=None):
        """Forgets the kept Tuya cloud account: devices then answer on the home network only."""
        with self.lock, self.db:
            self.db.execute("DELETE FROM tuya_cloud")
        self._load_cloud()
        self.log("the Tuya cloud account is no longer kept")
        return {"kept": False}

    def _keep_categories(self):
        """Every real Tuya device keeps its Tuya category (a bulb, a thermometer…) in its record, from the keys the cloud
        gave (a device added before it was kept, or before its keys were fetched): what kind it is for its driver."""
        with self.lock, self.db:
            known = {row["address"]: (row["category"], json.loads(row["mapping"]) if row["mapping"] else None)
                     for row in self.db.execute("SELECT address, category, mapping FROM known_keys WHERE driver = ?",
                                                (tuya.DRIVER,))}
            for row in self.db.execute("SELECT id, address, extra FROM devices WHERE driver = ? AND simulated = 0",
                                       (tuya.DRIVER,)).fetchall():
                extra = json.loads(row["extra"] or "{}")
                category, spec = known.get(row["address"]) or (None, None)
                changed = dict(extra, **({"category": category} if category else {}), **({"dp_spec": spec} if spec else {}))
                if changed != extra:
                    self.db.execute("UPDATE devices SET extra = ? WHERE id = ?", (json.dumps(changed), row["id"]))
                if category and tuya_kind(category) != "switch":  # its own view (an air conditioner's)
                    self.db.execute("UPDATE devices SET kind = ? WHERE id = ? AND kind = 'switch'",
                                    (tuya_kind(category), row["id"]))

    def _tuya_channels(self, row):
        """A real Tuya device followed through its channel model: every one (a plug with its countdown, power-on state,
        LED and child lock, a power strip's sockets, a robot vacuum), as a simulated one is."""
        return row.get("driver") == tuya.DRIVER and not row.get("simulated") and self.host.handles(tuya.DRIVER)

    def _seen(self, address, ip, version, product, driver=tuya.DRIVER, name=None):
        key = (driver, address)
        now = self.now()
        heard = not simulated_devices.ADDRESS.fullmatch(str(address))  # a simulated one is no sighting to list
        with self.lock:
            previous = self.sightings.get(key) if heard else None
            sighting = {"driver": driver, "address": address, "ip": ip, "version": version or (previous or {}).get("version"),
                        "product": product or (previous or {}).get("product"),
                        "first_seen": previous["first_seen"] if previous else now, "last_seen": now,
                        "name": name or (previous or {}).get("name")}
            if heard:
                self.sightings[key] = sighting
            moved = previous is not None and previous["ip"] != ip
            if heard and (previous is None or moved or now - self.written.get(key, 0) >= SIGHTING_WRITE_SECONDS):
                self.written[key] = now
                with self.db:
                    self.db.execute("""INSERT OR REPLACE INTO sightings (driver, address, ip, version, product, first_seen,
                        last_seen, name) VALUES (?, ?, ?, ?, ?, ?, ?, ?)""", tuple(sighting[field] for field in (
                        "driver", "address", "ip", "version", "product", "first_seen", "last_seen", "name")))
            # A device that got a new address from the router is followed there.
            row = self.db.execute("SELECT id, ip, version, key, simulated FROM devices WHERE driver = ? AND address = ?",
                                  key).fetchone()
            follow = False
            if row and row["ip"] != ip:
                with self.db:
                    self.db.execute("UPDATE devices SET ip = ? WHERE id = ?", (ip, row["id"]))
                link = self.plugs.get(row["id"]) or self.tvs.get(row["id"])
                if link is not None:
                    link.ip = ip  # a standard driver follows the record's ip by itself
                if row["id"] in self.tuya_models and self.host.handles(tuya.DRIVER):
                    self.host.driver(tuya.DRIVER).forget(row["id"])  # its channel model's link: made again at the new ip
                follow = bool(row["simulated"])  # the mock host's link: made again with the record's new ip
                if row["ip"]:
                    self.log("%s has a new address: %s" % (row["id"], ip))
            # A Tuya device speaks the protocol version it announces (one added through the cloud was taken as 3.3).
            if row and driver == tuya.DRIVER and not row["simulated"] and version in tuya.VERSIONS                     and row["version"] != version and row["id"] in self.plugs:
                with self.db:
                    self.db.execute("UPDATE devices SET version = ? WHERE id = ?", (version, row["id"]))
                old = self.plugs[row["id"]]
                self.plugs[row["id"]] = tuya.Plug(address, ip, row["key"], version)
                if getattr(old, "close", None):
                    old.close()
                if self.host.handles(tuya.DRIVER):
                    self.host.driver(tuya.DRIVER).forget(row["id"])
                self.log("%s speaks protocol %s" % (row["id"], version))
            waiting = row and self.state.get(row["id"], {}).get("waiting")
            due = waiting and now - self.verify_tried.get(row["id"], 0) >= VERIFY_SECONDS
            if due:
                self.verify_tried[row["id"]] = now
        if due and driver == tuya.DRIVER:
            threading.Thread(target=self._verify, args=(row["id"], version), daemon=True).start()
        if row and driver == tuya.DRIVER and not row["simulated"] and not waiting and self.host.handles(tuya.DRIVER):
            # It announced itself: a sleeping battery sensor is awake for some seconds and is read now (locally).
            self.host.driver(tuya.DRIVER).woke(row["id"])
        if follow:
            self.sim.host.forget(row["id"])
            threading.Thread(target=self._refresh_model, args=(row["id"],), daemon=True).start()

    # ---- Android TVs ------------------------------------------------------------------------------

    def _candidate(self, candidate):
        """A device the shared discovery found (a driver's candidate) -> a sighting."""
        driver = candidate.get("driver")
        version = {androidtv.DRIVER: TV_VERSION, triones.DRIVER: "ble"}.get(driver, driver if driver in STANDARD_DRIVERS
                                                                         else candidate.get("version"))
        self._seen(candidate["address"], candidate.get("ip") or "", version,
                   candidate.get("product") or candidate.get("model"), driver=driver, name=candidate.get("name"))

    def _proxies_heard(self, items):
        """What a real ESPHome Bluetooth proxy hears (for the shared discovery, noting the proxy); a simulated one's
        go onto the simulated network instead (as the devices behind a simulated Range Extender)."""
        real = []
        for item in items:
            if item.get("simulated"):
                self._place_heard(item)
                continue
            self.ble_via[item["address"]] = item.get("via")
            real.append({key: item[key] for key in ("address", "local_name", "rssi")})
        return real

    def _proxy_news(self, items):
        """A proxy heard something new: the discovery takes it now, not at its next Bluetooth scan."""
        found = self._proxies_heard(items)
        if self.discovery is not None and found:
            self.discovery.ble_heard(found)

    def _place_heard(self, item):
        """A simulated proxy hears a strip: a simulated one, found through it, to add from the simulated network."""
        if not triones.looks_like_triones(item.get("local_name")):
            return
        address = "sim-" + item["address"].replace(":", "").lower()
        if self.sim.place_found({"driver": triones.DRIVER, "ip": address, "address": address,
                                 "product": simulated_devices.LAMP[1], "model": simulated_devices.LAMP[1], "via": item.get("via")}):
            self.log("a simulated LED strip heard through the simulated proxy %s" % item.get("via"))

    def _find(self, seconds):
        """One mDNS question now (e.g. while the admin is looking for devices to add)."""
        if self.discovery:
            threading.Thread(target=self.discovery.scan_udp, daemon=True).start()  # air conditioners answer a scan
            self.discovery.ask_mdns(seconds)

    def _ble_loop(self):
        """The LED strips' state, read now and then (the Bluetooth scan itself is the shared discovery's)."""
        time.sleep(10)  # the first Bluetooth scan has heard the strips by then
        while True:
            for device_id, address in list(self.leds.items()):
                self._led_refresh(device_id, address)
            time.sleep(BLE_FIND_SECONDS)

    def _scan_extenders(self, hosts=None):
        """The devices behind the Shelly Range Extenders: found like the discovery's (a simulated one onto the
        simulated network)."""
        for host in hosts or (self.host, self.sim.host):
            if not host.handles("shelly"):
                continue
            simulated = host is self.sim.host
            with self.lock:
                rows = [dict(row) for row in self.db.execute("SELECT * FROM devices WHERE driver = 'shelly' AND simulated = ?",
                                                            (int(simulated),))]
            try:
                found = host.driver("shelly").extender_clients([self._driver_record(row) for row in rows])
            except Exception as error:  # the extenders are asked over the network: never stops the loop
                self.log("shelly: Range Extender clients not read (%s)" % error)
                continue
            for candidate in found:
                if simulated:
                    self.sim.place_found(candidate)
                else:
                    self._candidate(candidate)

    def _poll_loop(self):
        last_extenders = 0
        while not self.closed:
            if time.time() - last_extenders > EXTENDER_SECONDS:
                last_extenders = time.time()
                self._scan_extenders()
            for device_id in list(self.plugs):
                if device_id not in self.tuya_models:
                    self.poll(device_id)
            for device_id in list(self.tvs):
                self._tv_check(device_id)
            for device_id in [key for key, device in list(self.state.items())
                              if device.get("simulated") or device["driver"] in STANDARD_DRIVERS or key in self.tuya_models]:
                self._refresh_model(device_id)
            time.sleep(POLL_SECONDS)

    def poll(self, device_id):
        if device_id in self.tuya_models:
            self._refresh_model(device_id)  # followed by its channel model (every Tuya device, a plug too)
            return
        plug = self.plugs.get(device_id)
        if plug is None or self.state.get(device_id, {}).get("waiting"):
            return  # a waiting device is tried when it announces itself
        with self.lock:
            number = self.reads_started[device_id] = self.reads_started.get(device_id, 0) + 1
        status = self._plug_status(device_id)
        with self.lock:
            device = self.state.get(device_id)
            if self.closed or device is None or device_id in self.tuya_models:
                return  # gone, or read by its channel model meanwhile: a plug's read must not overwrite it
            if number < self.reads_applied.get(device_id, 0):
                return  # a later read is already in: this older one is stale (it would reset the missed answers)
            self.reads_applied[device_id] = number
            before = dict(device)
            if status is None:
                self.failures[device_id] = self.failures.get(device_id, 0) + 1
                if self.failures[device_id] >= OFFLINE_AFTER:
                    device["online"] = False
            else:
                self.failures[device_id] = 0
                device.update(online=True, on=status["on"],
                              meter={key: status[key] for key in ("power_w", "voltage_v", "current_ma")})
            if before != device:
                if before["online"] != device["online"]:
                    self.log("%s -> %s" % (device_id, "online" if device["online"] else "offline"))
                if self.analytics:
                    self.analytics.record(device_id, "online", 1 if device["online"] else 0)
                    if device["online"]:
                        self.analytics.record(device_id, "on", 1 if device["on"] else 0)
                self.changed.set()
            if status is not None and self.analytics:
                self.analytics.record_power(device_id, status["power_w"])

    def _plug_status(self, device_id):
        """A plug's state through the Tuya driver (its DPs mapped by the model table), in today's form:
        {"on", "power_w", "voltage_v", "current_ma"}; None when it was not read."""
        with self.lock:
            device = None if self.closed else self.state.get(device_id)
            row = self.db.execute("SELECT product FROM devices WHERE id = ?", (device_id,)).fetchone() if device else None
        if device is None:
            return None
        record = {"id": device_id, "driver": device["driver"], "name": device["name"],
                  "product": row["product"] if row else None}
        try:
            model = self.host.driver(tuya.DRIVER).read_state(record)
        except Exception:
            return None
        if not model.online:
            return None
        found = {item.type: item.state for channel in model.channels for item in channel.capabilities}
        if type((found.get("switch") or {}).get("on")) is not bool:
            return None
        meter = found.get("power_meter") or {}
        current = meter.get("current")
        return {"on": found["switch"]["on"], "power_w": meter.get("power"), "voltage_v": meter.get("voltage"),
                "current_ma": None if current is None else round(current * 1000, 1)}

    def snapshot(self):
        with self.lock:
            return [dict(device, meter=dict(device["meter"]) if device["meter"] else None) for device in self.state.values()]

    def owns(self, device_id):
        with self.lock:
            return device_id in self.state

    def execute(self, command):
        """Switches a device in the background; the result goes to `results` (sent with the next heartbeat)."""
        with self.lock:
            device = self.state.get(command["device_id"])
            error = None
            simulated = device is not None and device.get("simulated")
            tv = device is not None and device["driver"] == androidtv.DRIVER and not simulated
            params = command.get("params") or {}
            # A TV (a simulated one too) switched on, or its power key: it may be woken over Cast while offline.
            wakes = device is not None and device["driver"] == androidtv.DRIVER and (
                command.get("on") is True or params.get("key") == "power"
                or params.get("capability") == "media" and (params.get("set") or {}).get("on") is True)
            led = device is not None and device["driver"] == triones.DRIVER and not simulated
            # One set of rules for every device: the catalogue, by its capability and its driver's options.
            try:
                if device is None:
                    raise KeyError(command["device_id"])
                legacy.check_command(device, {key: command[key] for key in ("on", "brightness", "action", "params")
                                              if key in command})
                valid = not led or self.ble is not None
            except (DriverError, KeyError, TypeError, AttributeError):
                valid = False
            if not valid:
                error = "invalid"
            elif device["protected"]:
                error = "protected"
            elif not device["online"] and not wakes:
                error = "offline"  # a TV in deep standby can still be woken (over Cast)
            elif self.now() >= command["expires_at"]:
                error = "expired"
        if error:
            self.log("%s -> %s (%s) failed: %s" % (command["device_id"], command.get("on"), command["id"], error))
            self.results.put({"id": command["id"], "ok": False, "error": error})
            self.changed.set()
            return
        standard = device is not None and (device["driver"] in STANDARD_DRIVERS or command["device_id"] in self.tuya_models)
        runner = self._capability_command if command.get("action") == "capability" or simulated or standard else \
            self._led_command if led else self._tv_command if tv else self._switch
        threading.Thread(target=runner, args=(command,), daemon=True).start()

    def _capability_command(self, command):
        """A command for one capability of one channel (devices with their own channel model), through the host."""
        device_id, params = command["device_id"], command.get("params") or {}
        result = {"id": command["id"], "ok": True}
        what = params.get("capability")
        try:
            with self.lock:
                row = self.db.execute("SELECT * FROM devices WHERE id = ?", (device_id,)).fetchone()
            if command.get("action") == "capability":
                address = Address(device_id, params["channel"], params["capability"], params.get("instance", 1))
                inner = {key: params[key] for key in ("set", "action", "args") if key in params}
            else:  # today's command (a scene, an automation) for a channel-model device: its first channel
                with self.lock:
                    device = dict(self.state[device_id])
                capability, inner = legacy.capability_command(device, command)
                address = Address(device_id, 1, capability)
                what = capability
            answer = self._host(dict(row)).execute(self._driver_record(dict(row)), address, inner)
            self._remember(device_id, answer)
            self._refresh_model(device_id)
        except (DriverError, KeyError, TypeError, ValueError) as error:
            result = {"id": command["id"], "ok": False, "error": getattr(error, "reason", getattr(error, "code", "invalid"))}
        self.log("%s -> %s (%s) %s" % (device_id, what, command["id"],
                                        "executed" if result["ok"] else "failed: %s" % result["error"]))
        self.results.put(result)
        self.changed.set()

    # A driver's own settings kept for a device (not on the device itself, e.g. its battery's nominal voltage): at most
    # this many, each a short name with a number, a short text or a truth value.
    REMEMBER_KEYS = 16

    def _remember(self, device_id, answer):
        """A command's answer may ask the controller to keep some of the driver's own settings of the device
        ({"remember": {name: value}}): they are kept in its record (extra "remembered"), and the driver gets them with
        every record after (a restart too); they never replace the record's own fields."""
        values = answer.get("remember") if isinstance(answer, dict) else None
        if not isinstance(values, dict) or not values:
            return
        clean = {name: value for name, value in values.items()
                 if isinstance(name, str) and re.fullmatch(r"[a-z][a-z0-9_]{0,39}", name)
                 and (type(value) in (int, float, bool) or isinstance(value, str) and len(value) <= 200)}
        with self.lock, self.db:
            row = self.db.execute("SELECT extra FROM devices WHERE id = ?", (device_id,)).fetchone()
            if row is None or not clean:
                return
            extra = json.loads(row["extra"] or "{}")
            remembered = {**(extra.get("remembered") or {}), **clean}
            if len(remembered) > self.REMEMBER_KEYS:
                return
            self.db.execute("UPDATE devices SET extra = ? WHERE id = ?", (json.dumps(dict(extra, remembered=remembered)), device_id))

    def _driver_record(self, row):
        """What a channel-model driver gets of a stored device: its record with the extra fields it saved."""
        extra = json.loads(row.get("extra") or "{}") if row.get("extra") else {}
        remembered = extra.pop("remembered", None) or {}
        record = {**{key: row[key] for key in ("id", "name", "driver", "address", "ip", "version", "product")}, **extra}
        for name, value in remembered.items():  # the driver's own kept settings (see _remember), never over the record's
            record.setdefault(name, value)
        if (row.get("driver") in KEYED_DRIVERS or row.get("driver") in CONTRIBUTED or row.get("driver") in OPTIONAL_KEY_DRIVERS) \
                and not row.get("simulated"):
            record["key"] = row.get("key") or ""  # its secret (e.g. a Hue application key): for the driver only
        if row.get("simulated") and row.get("key"):
            record["key"] = row["key"]  # what its pairing on the simulated network gave (a key, a password)
        if row.get("driver") == tuya.DRIVER and not row.get("simulated") and self.tuya_cloud is not None:
            record["cloud"] = self.tuya_cloud  # not on the home network (asleep, elsewhere): through the cloud
            if record.get("category") == "scenes":
                with self.lock:
                    record["scene_sources"] = [item["address"] for item in self.db.execute(
                        "SELECT address FROM known_keys WHERE driver = ?", (tuya.DRIVER,))
                        if not simulated_devices.simulated_tuya_id(item["address"])][:20]
        return self.sim.driver_record(record) if row.get("simulated") else record

    def _stream_source(self, device_id):
        """Where a camera's video is ({"url", "username", "password"}), from its driver (the gateway asks); `device_id`
        is a camera's key (camera.camera_key: another lens is "<device id>~<channel>")."""
        device_id, channel = split_key(device_id)
        with self.lock:
            row = self.db.execute("SELECT * FROM devices WHERE id = ?", (device_id,)).fetchone()
        if row is None:
            raise DriverError("unsupported", "no such device")
        record = dict(row)
        driver = self._host(record).driver(record["driver"])
        if not hasattr(driver, "stream_source"):
            raise DriverError("unsupported", "%s gives no video" % record["driver"])
        if channel == 1:
            return driver.stream_source(self._driver_record(record))
        if "channel" not in driver.stream_source.__code__.co_varnames:
            raise DriverError("unsupported", "%s gives one lens" % record["driver"])
        return driver.stream_source(self._driver_record(record), channel=channel)

    def _replay_source(self, device_id, start):
        """Where a camera's own recording plays from `start` ({"url", "username", "password", "replay_from"})."""
        device_id, channel = split_key(device_id)
        if channel != 1:
            raise DriverError("unsupported", "the camera's own recording is its first lens's")
        with self.lock:
            row = self.db.execute("SELECT * FROM devices WHERE id = ?", (device_id,)).fetchone()
        if row is None:
            raise DriverError("unsupported", "no such device")
        record = dict(row)
        driver = self._host(record).driver(record["driver"])
        if not hasattr(driver, "replay_source"):
            raise DriverError("unsupported", "%s plays no recordings of the camera" % record["driver"])
        return driver.replay_source(self._driver_record(record), start)

    def _host(self, device):
        """The driver host of a device (a stored row or its state): the mock host for a simulated one."""
        return self.sim.host if device.get("simulated") else self.host

    def _reads_from_now(self, device_id):
        """Every read begun so far is stale (the device changed under it, e.g. its key): only later ones count.
        Called under the lock."""
        number = self.reads_started[device_id] = self.reads_started.get(device_id, 0) + 1
        self.reads_applied[device_id] = number

    def _refresh_model(self, device_id):
        """Reads a channel-model device through its driver and keeps its model in the state."""
        with self.lock:
            if self.closed:
                return
            row = self.db.execute("SELECT * FROM devices WHERE id = ?", (device_id,)).fetchone()
        host = self._host(dict(row)) if row is not None else self.host
        if row is None or not host.handles(row["driver"]):
            return
        if self.state.get(device_id, {}).get("waiting"):
            return  # a waiting device (no address yet) is tried when it announces itself
        with self.lock:
            number = self.reads_started[device_id] = self.reads_started.get(device_id, 0) + 1
        try:
            model = host.driver(row["driver"]).read_state(self._driver_record(dict(row)))
        except Exception as error:
            self.log("%s: read failed (%s)" % (device_id, error))
            return
        with self.lock:
            device = self.state.get(device_id)
            if self.closed or device is None or number < self.reads_applied.get(device_id, 0):
                return  # gone, or a later read is already in: this older one is stale
            self.reads_applied[device_id] = number
            if device_id in self.tuya_models:
                # One missed answer is not an outage (as a plug's poll counts it): what it showed stays until the
                # next one is missed too. A wrong key is told at once.
                self.failures[device_id] = 0 if model.online else self.failures.get(device_id, 0) + 1
                if not model.online and model.problem in ("unreachable", "timeout") and device.get("online") \
                        and self.failures[device_id] < OFFLINE_AFTER:
                    return
            before = dict(device)
            data = model.to_dict()
            # Today's fields from the first channel: whether it is on, and the problems today's list knows.
            first = next((item for channel in model.channels for item in channel.capabilities
                          if type(item.state.get("on")) is bool), None)
            on = first.state["on"] if first else None
            climate = next((item for channel in model.channels for item in channel.capabilities if item.type == "climate"), None)
            if on is None and climate is not None and climate.state.get("mode") is not None:
                on = climate.state["mode"] != "off"  # an air conditioner is on in any mode but "off"
            if on is None and device["kind"] not in ("tv", "weather_station", "media_player", "climate"):
                on = bool(device.get("on"))
            known = {"tv": ("not_paired",), "media_player": (), "climate": ("not_paired",)}.get(device["kind"], ("wrong_key",))
            if row["driver"] in ACCOUNT_DRIVERS:
                known += ("auth_failed",)  # its account no longer fits (the password changed): its settings take it anew
            if model.firmware:
                device["firmware"] = model.firmware  # what the device itself tells (shown in its settings)
            device.update(online=bool(model.online), on=on, problem=model.problem if model.problem in known else None)
            if data["channels"]:  # a device never read yet reports none: it keeps what it had (the central wants some)
                device["channels"] = data["channels"]
            # A camera preloaded (its stream kept open) while it shows a picture.
            # Each lens of it is a camera of its own (camera.camera_key).
            cameras = {camera_key(device_id, channel.index): item for channel in model.channels
                       for item in channel.capabilities if item.type == "camera"}
            for key, camera in cameras.items():
                keep = camera.state.get("preload") is True and camera.state.get("on") is not False \
                    and camera.state.get("privacy") is not True and bool(model.online)
                if keep != (key in self.streams.preloaded):
                    threading.Thread(target=self.streams.preload, args=(key, keep), daemon=True).start()
                # Its recording mode, while it shows a picture: "events" and "continuous" keep its stream open.
                mode = camera.state.get("recording") if camera.state.get("on") is not False \
                    and camera.state.get("privacy") is not True and bool(model.online) else "off"
                if (mode or "off") != self.streams.mode(key):
                    self.streams.set_mode(key, mode or "off")
                trigger = camera.state.get("recording_trigger") or "any"
                if trigger != self.streams.trigger(key):
                    self.streams.set_trigger(key, trigger)
                after = camera.state.get("record_after")  # seconds a clip goes on after the last motion
                if type(after) in (int, float) and float(after) != self.streams.after(key):
                    self.streams.set_after(key, after)
            if device["kind"] == "switch":
                # Today's fields of a switch-kind device from its first channel (automations start from them): what
                # it measures, and a light's brightness (a dimmer, a bulb).
                device["meter"] = self._first_meter(model) if model.online else device.get("meter")
                if first is not None and first.type == "light" and type(first.state.get("brightness")) is int:
                    device["brightness"] = first.state["brightness"]
                else:
                    device.pop("brightness", None)
            if model.online:
                # When it last reported (a sensor's tile tells how fresh its readings are), to the minute: a poll
                # does not change the state every time.
                reported = model.reported_at if model.reported_at is not None else self.now()
                device["reported_at"] = int(reported // 60 * 60)
            if model.queued:
                device["queued"] = list(model.queued)  # asked while it slept: sent when it wakes (shown as waiting)
            else:
                device.pop("queued", None)
            if model.online and self.analytics:
                self._log_report(device_id, model)
            if row["simulated"]:  # its "Simulation" (full view)
                device["simulations"] = with_demo(self.sim.simulations(row["address"]), device_id, device.get("channels"))
            readings = weather_readings(model, self.now()) if device["kind"] == "weather_station" else None
            if readings or device["kind"] == "weather_station" and model.online:
                # Today's form of a station's readings (automations, the central's checks), the last ones kept offline.
                device["readings"] = readings
            if readings and self.analytics:
                self.analytics.record_weather(device_id, readings)
            if device["kind"] == "switch" and model.online and (device.get("meter") or {}).get("power_w") is not None                     and self.analytics:
                self.analytics.record_power(device_id, device["meter"]["power_w"])  # its power over time (analytics)
            if before != device:
                if self.analytics:
                    # Availability, and "on" while any channel is on (a 2-relay Shelly counts as on with one).
                    any_on = any(item.state.get("on") is True for channel in model.channels for item in channel.capabilities)
                    was_on = any(item.get("state", {}).get("on") is True for channel in before.get("channels") or []
                                 for item in channel.get("capabilities", []))
                    if before["online"] != device["online"]:
                        self.analytics.record(device_id, "online", 1 if device["online"] else 0)
                    if device["online"] and (any_on != was_on or "channels" not in before):
                        self.analytics.record(device_id, "on", 1 if any_on else 0)
                self.changed.set()

    def _log_report(self, device_id, model):
        """A sensor's report into its log (the Analytics tab), as the maker's app lists it: when one of its states
        changed (smoke, tamper, a choice), or when a device that tells its report time (a sleeping sensor) reported
        again, even with nothing changed (it woke). A line holds what that report told (the device says which), else
        what changed."""
        items = [[channel.index, item.type, item.instance, item.state.get("value")]
                 for channel in model.channels for item in channel.capabilities
                 if (item.type.startswith("sensor:") or item.type in ("binary", "enum"))
                 and type(item.state.get("value")) in (bool, int, float, str)]
        states = [entry for entry in items if type(entry[3]) in (bool, str)]
        if not states:
            return  # only numbers (a thermometer): its charts tell them
        if model.reports is not None:  # the device's own log (a cloud's): each report with what it told then
            for at, part in model.reports:
                told = set(part.reported or [])
                self.analytics.record_report(device_id, at, [
                    [channel.index, item.type, item.instance, item.state.get("value")]
                    for channel in part.channels for item in channel.capabilities
                    if "%s/%s%s" % (channel.index, item.type, "" if item.instance == 1 else "#%s" % item.instance) in told
                    and type(item.state.get("value")) in (bool, int, float, str)], replace=True)
            self.reports_seen[device_id] = (model.reported_at, states)
            return
        held = None
        if model.reported is not None:
            told = set(model.reported)
            held = [entry for entry in items
                    if "%s/%s%s" % (entry[0], entry[1], "" if entry[2] == 1 else "#%s" % entry[2]) in told] or None
        last = self.reports_seen.get(device_id)
        if last is None:
            self.reports_seen[device_id] = (model.reported_at, states)
            if model.reported_at is not None:  # after a restart: its report (kept once, by its time)
                self.analytics.record_report(device_id, model.reported_at, held or items)
            return  # the controller just started: what it had before is no news
        changed = last[1] != states
        # Read again while it is awake (a wake is 10-15 s): the same report, not a new one.
        reported = model.reported_at is not None and model.reported_at - (last[0] or 0) >= REPORT_GAP
        if not changed and not reported:
            return
        at = model.reported_at if reported else self.now()
        if held is None:  # not told what the report held: what changed (all of it when nothing did)
            held = [entry for entry in states if entry not in last[1]] or items
        self.reports_seen[device_id] = (at, states)
        self.analytics.record_report(device_id, at, held)

    @staticmethod
    def _first_meter(model):
        """The first channel's power meter in today's form ({"power_w", "voltage_v", "current_ma"}), or None (none, or
        a value today's form cannot hold, e.g. power fed back)."""
        channels = sorted(model.channels, key=lambda channel: channel.index)
        meter = next((item.state for item in (channels[0].capabilities if channels else []) if item.type == "power_meter"), None)
        if meter is None:  # one meter for the whole device (a power strip's): on a channel of its own
            meters = [item.state for channel in channels for item in channel.capabilities if item.type == "power_meter"]
            meter = meters[0] if len(meters) == 1 else None
        if not meter or type(meter.get("power")) not in (int, float):
            return None
        found = {"power_w": meter.get("power"), "voltage_v": meter.get("voltage"),
                 "current_ma": round(meter["current"] * 1000) if type(meter.get("current")) in (int, float) else None}
        if any(value is not None and not 0 <= value <= 100000 for value in found.values()):
            return None
        return found

    def _switch(self, command):
        """A plug switched through the driver host (its DPs come from the Tuya model table)."""
        device_id, on = command["device_id"], command["on"]
        result = {"id": command["id"], "ok": True}
        try:
            with self.lock:
                device = dict(self.state[device_id])
                row = self.db.execute("SELECT product FROM devices WHERE id = ?", (device_id,)).fetchone()
            record = {"id": device_id, "driver": device["driver"], "name": device["name"],
                      "product": row["product"] if row else None}
            capability, capability_command = legacy.capability_command(device, command)
            self.host.execute(record, Address(device_id, 1, capability), capability_command)
            with self.lock:
                if device_id in self.state:
                    self.state[device_id]["on"] = on
            if self.analytics:
                self.analytics.record(device_id, "on", 1 if on else 0)
        except DriverError as error:
            result = {"id": command["id"], "ok": False, "error": getattr(error, "reason", error.code)}
        except KeyError:
            result = {"id": command["id"], "ok": False, "error": "unknown"}
        self.log("%s -> %s (%s) %s" % (device_id, "on" if on else "off", command["id"],
                                        "executed" if result["ok"] else "failed: %s" % result["error"]))
        self.results.put(result)
        self.changed.set()
        self.poll(device_id)

    def take_results(self):
        results = []
        while True:
            try:
                results.append(self.results.get_nowait())
            except queue.Empty:
                return results

    # ---- requests from the central -----------------------------------------------------------------

    def request(self, message):
        """Answers a `devices_request`; returns the reply ({"ok", "data"} or {"ok": False, "status", "error"})."""
        operations = {"discover": self.discover, "import_keys": self.import_keys, "add": self.add, "adopt": self.adopt,
                      "remove": self.remove, "protect": self.protect, "take": self.take, "release": self.release,
                      "export_history": self.export_history, "import_history": self.import_history,
                      "export_record": self.export_record, "cloud_keys": self.cloud_keys, "export_keys": self.export_keys,
                      "describe": self.describe, "pair_start": self.pair_start, "pair_finish": self.pair_finish,
                      "diagnostics": self.diagnostics, "simulate": self.simulate, "simulate_place": self.simulate_place,
                      "simulate_unplace": self.simulate_unplace, "simulate_event": self.simulate_event,
                      "cloud_forget": self.cloud_forget, "camera": self.camera}
        try:
            operation = operations.get(message.get("op"))
            if operation is None:
                raise DeviceError(400, "invalid_request")
            return {"ok": True, "status": 200, "data": operation(message)}
        except DeviceError as error:
            return error.reply()

