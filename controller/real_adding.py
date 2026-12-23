"""Finding devices (the network's sightings, the drivers' discovery), their keys (imported, from the maker's
cloud), adding them, simulated devices, pairing (a TV's code), and trying and storing a new device.

A part of RealDevices (controller/real_devices.py): its methods use the state that class sets up."""

import json
import re
import threading
import time
import uuid

from controller import simulated_devices
from controller.real_common import (
    ACCOUNT_DRIVERS,
    AUTO_STEPS,
    BLE_VISIBLE_SECONDS,
    BLUETOOTH_DRIVERS,
    BUILTIN_MANUAL,
    CONTRIBUTED,
    KEYED_DRIVERS,
    MAX_IMPORT,
    MAX_LISTEN_SECONDS,
    NEW_IP_HEARD_SECONDS,
    OPTIONAL_KEY_DRIVERS,
    OTHER_TUYA_CATEGORIES,
    PAIRING_ERRORS,
    PAIRING_SECONDS,
    SCENES_ADDRESS,
    STANDARD_DRIVERS,
    SUPPORTED_CATEGORIES,
    TV_VERSION,
    TV_VISIBLE_SECONDS,
    VISIBLE_SECONDS,
    DeviceError,
    account_name,
    camera_keys,
    clean_name,
    clean_record,
    manual_drivers,
    pairing_hint,
    tuya_kind,
    with_demo,
)
from drivers import androidtv, triones, tuya
from drivers._core import registry
from drivers._core.errors import DriverError

# The drivers whose devices another system's backup tells enough about to be added without the user (adopt).
ADOPTED = ("shelly", "hue", "cast", "gree", "onvif", "fronius", "goodwe")


class Adding:
    def discover(self, message=None):
        """What this controller can see: devices heard now or before, devices with a known key, its own.
        With `listen` (seconds) it listens afresh first: then only what it heard meanwhile counts as visible
        (nothing can be asked: a device without its key is never sent anything)."""
        listen = (message or {}).get("listen") or 0
        if type(listen) is not int or not 0 <= listen <= MAX_LISTEN_SECONDS:
            raise DeviceError(400, "invalid_request")
        started = self.now()
        if listen and self.find_tvs:
            # TVs answer a question (they do not announce themselves): asked meanwhile.
            threading.Thread(target=self._find, args=(min(listen, 4),), daemon=True).start()
        if listen:
            # Requests during a running listen join it (several tabs, repeated clicks): one listen at a time.
            with self.listen_lock:
                if self.listen_until > started:
                    started, until = self.listen_started, self.listen_until
                else:
                    until = started + listen
                    self.listen_started, self.listen_until = started, until
            time.sleep(max(0.0, until - self.now()))
        now = self.now()
        window = lambda sighting: BLE_VISIBLE_SECONDS if sighting["driver"] in (triones.DRIVER, *BLUETOOTH_DRIVERS) \
            else TV_VISIBLE_SECONDS if sighting["driver"] in (androidtv.DRIVER, *STANDARD_DRIVERS) else VISIBLE_SECONDS
        # Bluetooth devices are looked for on their own schedule (not during a listen): their own window counts.
        ble = lambda sighting: sighting["driver"] in (triones.DRIVER, *BLUETOOTH_DRIVERS)
        heard = lambda sighting: sighting["last_seen"] >= started if listen and not ble(sighting) \
            else now - sighting["last_seen"] < window(sighting)
        with self.lock:
            # A simulated device's key (from the simulated cloud) is no real device to list.
            known = {(row["driver"], row["address"]): dict(row) for row in self.db.execute("SELECT * FROM known_keys")
                     if not simulated_devices.simulated_tuya_id(row["address"])}
            added = {(row["driver"], row["address"]): row["id"] for row in self.db.execute("SELECT id, driver, address FROM devices")}
            items = []
            for key in sorted(set(self.sightings) | set(known)):
                sighting, entry = self.sightings.get(key), known.get(key)
                category = entry["category"] if entry else None
                if key[0] == triones.DRIVER:
                    items.append({
                        "driver": key[0], "address": key[1], "ip": None, "version": None,
                        "first_seen": sighting["first_seen"], "last_seen": sighting["last_seen"],
                        "visible": heard(sighting), "name": sighting.get("name"), "product": "Triones LED (Bluetooth)",
                        # Nothing to get: Bluetooth LED controllers need no key, they connect with one click.
                        "key_known": True, "supported": True, "device_id": added.get(key), "kind": "lamp", "ble": True,
                        # Heard through an ESPHome Bluetooth proxy (LEDBLE-14): its name.
                        **({"via": self.ble_via[key[1]]} if getattr(self, "ble_via", {}).get(key[1]) else {})})
                    continue
                if key[0] in STANDARD_DRIVERS:
                    items.append({
                        "driver": key[0], "address": key[1], "ip": sighting["ip"], "version": None,
                        "first_seen": sighting["first_seen"], "last_seen": sighting["last_seen"],
                        "visible": heard(sighting), "name": sighting.get("name"), "product": sighting.get("product"),
                        # Nothing to get: the device needs no key and no pairing, it is added with one click.
                        "key_known": True, "supported": True, "device_id": added.get(key), "kind": STANDARD_DRIVERS[key[0]],
                        **({"ble": True} if key[0] in BLUETOOTH_DRIVERS else {}),
                        # Paired by pressing the device's own button first (a Hue Bridge).
                        **({"press_button": True} if "press_button" in self.host.driver(key[0]).manifest["pairing"] else {})})
                    continue
                if key[0] == androidtv.DRIVER:
                    items.append({
                        "driver": key[0], "address": key[1], "ip": sighting["ip"], "version": None,
                        "first_seen": sighting["first_seen"], "last_seen": sighting["last_seen"],
                        "visible": heard(sighting), "name": sighting.get("name"), "product": sighting.get("product"),
                        "key_known": False, "supported": True, "device_id": added.get(key), "kind": "tv",
                        # Connected by pairing (a code on the TV), not with a key.
                        "pairing": True})
                    continue
                items.append({
                    "driver": key[0], "address": key[1],
                    "ip": sighting["ip"] if sighting else None,
                    "version": (sighting or {}).get("version") or (entry or {}).get("version"),
                    "first_seen": sighting["first_seen"] if sighting else None,
                    "last_seen": sighting["last_seen"] if sighting else None,
                    "visible": bool(sighting and heard(sighting)),
                    "name": entry["name"] if entry else None,
                    # A product the model table knows by its product key (a robot vacuum) is named by it.
                    "product": (entry or {}).get("product") or (self.host.driver(tuya.DRIVER).model_for(
                        (sighting or {}).get("product")) or {}).get("name")
                    if self.host.driver(tuya.DRIVER).has_channels((sighting or {}).get("product")) else (entry or {}).get("product"),
                    **({"kind": "vacuum"} if self.host.driver(tuya.DRIVER).has_channels((sighting or {}).get("product")) else {}),
                    # What to do when adding this model (its models.json line), shown in the add dialog.
                    **({"setup": (self.host.driver(tuya.DRIVER).model_for((sighting or {}).get("product")) or {})["setup"],
                        "model": (self.host.driver(tuya.DRIVER).model_for((sighting or {}).get("product")) or {})["name"]}
                       if "setup" in (self.host.driver(tuya.DRIVER).model_for((sighting or {}).get("product")) or {}) else {}),
                    "key_known": entry is not None,
                    # A category the plugs' handling knows, or a product the model table knows (a robot vacuum).
                    "supported": category in SUPPORTED_CATEGORIES or self.host.driver(tuya.DRIVER).has_channels(
                        (sighting or {}).get("product")) if category else True,
                    "device_id": added.get(key),
                    # Not heard here, but its key is known and the Tuya cloud account is kept: added through the cloud.
                    **({"cloud": True} if entry is not None and self.tuya_cloud is not None
                       and not (sighting and heard(sighting)) else {}),
                })
        if self.tuya_cloud is not None:
            # The Tuya app's scenes, as a device of the kept cloud account (a button each).
            items.append({"driver": tuya.DRIVER, "address": SCENES_ADDRESS, "ip": None, "version": None, "first_seen": None,
                          "last_seen": None, "visible": False, "name": None, "product": "Tuya app scenes",
                          "model": "Tuya app scenes", "key_known": True, "supported": True, "cloud": True, "scenes": True,
                          "device_id": added.get((tuya.DRIVER, SCENES_ADDRESS)), "kind": "switch"})
        # The simulated network: what an admin placed there, found as a real device would be (always in range).
        with self.lock:
            known = {row["address"] for row in self.db.execute("SELECT address FROM known_keys WHERE driver = ?", (tuya.DRIVER,))}
        for entry in self.sim.placed_devices():
            driver = entry["driver"]
            items.append({
                "driver": driver, "address": entry["address"], "ip": None, "version": None,
                "first_seen": entry["placed_at"], "last_seen": now, "visible": entry["online"], "name": None,
                "product": entry["product"], "supported": True, "device_id": None,
                "key_known": driver != tuya.DRIVER or simulated_devices.pairing_address(driver, entry["address"]) in known,
                "kind": simulated_devices.KINDS[driver], "simulated": True, "hints": entry["hints"],
                "model": entry["model"], **({"setup": entry["setup"]} if entry.get("setup") else {}),
                "simulations": entry["simulations"],
                **({"pairing": True} if driver == androidtv.DRIVER else {}),
                **({"press_button": True} if driver == "hue" else {}),
                **({"ble": True} if driver in (triones.DRIVER, *BLUETOOTH_DRIVERS) else {}),
                **({"via": entry["via"]} if entry.get("via") else {})})
        return {"driver_available": tuya.available(), "listening": self.listening, "devices": items,
                # The Tuya cloud account kept here (no secret): shown with a way to forget it.
                **({"cloud_kept": {"access_id": self.tuya_account["access_id"][:4] + "…", "region": self.tuya_account["region"],
                                   "simulated": self.tuya_account["simulated"]}} if self.tuya_account else {}),
                "simulators": self.sim.offer(), "manual": self.manual_drivers()}

    def manual_drivers(self):
        """The drivers whose devices are added by typing their address (contributed ones, found on the disk)."""
        offered = []
        for driver_id in manual_drivers():
            if self.host.handles(driver_id):
                manifest = self.host.driver(driver_id).manifest
                offered.append({"driver": driver_id, "name": manifest["name"], "kind": STANDARD_DRIVERS[driver_id],
                                "quality": manifest.get("quality")})
        return offered

    def import_keys(self, message):
        """Keys from the tinytuya wizard's devices.json (a list of {"id", "key", "name", ...})."""
        entries = message.get("entries")
        if not isinstance(entries, list) or not 0 < len(entries) <= MAX_IMPORT:
            raise DeviceError(400, "invalid_file")
        now, imported, skipped = self.now(), 0, 0
        with self.lock, self.db:
            for entry in entries:
                address, key = (entry.get("id"), entry.get("key")) if isinstance(entry, dict) else (None, None)
                if not tuya.valid_address(address) or not tuya.valid_key(key):
                    skipped += 1
                    continue
                text = lambda name, limit: (str(entry.get(name) or "").strip()[:limit] or None)  # noqa: B023 (called at once, in this round)
                version = str(entry.get("version") or "")
                # Its DP map (the wizard's "mapping"): its codes, so a device numbering its DPs its own way is read
                # right; one coming without it keeps what was known.
                spec = tuya.dp_spec(entry.get("mapping"))
                before = self.db.execute("SELECT mapping FROM known_keys WHERE driver = ? AND address = ?",
                                         (tuya.DRIVER, address)).fetchone()
                mapping = json.dumps(spec) if spec else (before["mapping"] if before else None)
                self.db.execute("INSERT OR REPLACE INTO known_keys (driver, address, name, key, version, category, "
                                "product, imported_at, mapping) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)", (
                                    tuya.DRIVER, address, text("name", 80), key, version if version in tuya.VERSIONS else None,
                                    text("category", 16), text("product_name", 80), now, mapping))
                imported += 1
        if not imported:
            raise DeviceError(400, "no_keys")
        self.log("imported %d device key(s), skipped %d" % (imported, skipped))
        self._keep_categories()  # an added device learns what kind it is (its category came with its key)
        adopted = self._adopt_keys({entry["id"]: entry["key"] for entry in entries if isinstance(entry, dict)
                                    and tuya.valid_address(entry.get("id")) and tuya.valid_key(entry.get("key"))})
        return {"imported": imported, "skipped": skipped, "adopted": adopted}

    def _adopt_keys(self, keys):
        """An added Tuya device whose key changed (it was paired again, e.g. from another phone): it takes the new
        key at once and is connected again, without being removed and added. -> how many took a new key."""
        adopted = []
        with self.lock:
            rows = self.db.execute("SELECT * FROM devices WHERE driver = ?", (tuya.DRIVER,)).fetchall()
            for row in rows:
                if row["simulated"]:  # its account knows it by its Tuya id; its link is the simulator's
                    key = keys.get(simulated_devices.pairing_address(tuya.DRIVER, row["address"]))
                    if key and key != row["key"]:
                        with self.db:
                            self.db.execute("UPDATE devices SET key = ? WHERE id = ?", (key, row["id"]))
                        self.sim.host.forget(row["id"])
                        self._reads_from_now(row["id"])
                        if self.state.get(row["id"], {}).get("problem") == "wrong_key":
                            self.state[row["id"]]["problem"] = None
                        adopted.append(row["id"])
                    continue
                key = keys.get(row["address"])
                if not key or key == row["key"] or row["id"] not in self.plugs:
                    continue
                with self.db:
                    self.db.execute("UPDATE devices SET key = ? WHERE id = ?", (key, row["id"]))
                old = self.plugs[row["id"]]
                self.plugs[row["id"]] = tuya.Plug(row["address"], old.ip, key, old.version)
                if getattr(old, "close", None):
                    old.close()
                if self.host.handles(tuya.DRIVER):
                    self.host.driver(tuya.DRIVER).forget(row["id"])  # its channel model's link: on the new key
                self._reads_from_now(row["id"])  # a read begun on the old key would tell "wrong_key" again
                if row["id"] in self.state and self.state[row["id"]].get("problem") == "wrong_key":
                    self.state[row["id"]]["problem"] = None
                adopted.append(row["id"])
        for device_id in adopted:
            self.log("%s took its new key (it was paired again)" % device_id)
            read = self.poll if device_id in self.plugs and device_id not in self.tuya_models else self._refresh_model
            threading.Thread(target=read, args=(device_id,), daemon=True).start()
        if adopted:
            self.changed.set()
        return len(adopted)

    def cloud_keys(self, message):
        """Fetches the keys of every device of the Tuya account from the cloud, with the project's Access ID and
        Secret (what the tinytuya wizard does, without a computer). The secret is used once and never stored."""
        access_id, secret, region = message.get("access_id"), message.get("access_secret"), message.get("region", "eu")
        if not isinstance(access_id, str) or not re.fullmatch(r"[A-Za-z0-9]{10,64}", access_id.strip())                 or not isinstance(secret, str) or not re.fullmatch(r"[A-Za-z0-9]{16,128}", secret.strip())                 or region not in tuya.CLOUD_REGIONS:
            raise DeviceError(400, "invalid_credentials")
        try:
            if (access_id.strip(), secret.strip()) == simulated_devices.SIM_CLOUD:
                devices = self.sim.cloud_entries()  # the simulated cloud: the simulated Tuya devices here
            else:
                devices = tuya.cloud_keys(access_id.strip(), secret.strip(), region)
        except tuya.TuyaError as error:
            raise DeviceError(501 if error.reason == "unavailable" else 409,
                              "driver_unavailable" if error.reason == "unavailable" else error.reason)
        entries = [{"id": item.get("id"), "key": item.get("key"), "name": item.get("name"),
                    "category": item.get("category"), "product_name": item.get("product_name"),
                    **({"mapping": item["mapping"]} if isinstance(item.get("mapping"), dict) else {})}
                   for item in devices if isinstance(item, dict)]
        if not entries:
            # The token was fine but no device came: the app account is not linked to the project.
            raise DeviceError(409, "cloud_no_devices")
        result = self.import_keys({"entries": entries})
        self.log("fetched the keys of %d device(s) from the Tuya cloud (%s)" % (result["imported"], region))
        if message.get("keep") is True:
            # Kept for cloud access (the admin ticked it): sleeping sensors, devices not on this network, scenes.
            with self.lock, self.db:
                self.db.execute("INSERT OR REPLACE INTO tuya_cloud VALUES (1, ?, ?, ?, ?)",
                                (access_id.strip(), secret.strip(), region, self.now()))
            self._load_cloud()
            self.log("the Tuya cloud account is kept for cloud access")
            result = dict(result, kept=True)
        # The keys also go to the central (the home's key store, encrypted): another controller of the home can then
        # connect these devices too. The central does not pass them on to the browser. A simulated device's do not.
        return dict(result, entries=[entry for entry in entries
                                     if tuya.valid_address(entry["id"]) and tuya.valid_key(entry["key"])
                                     and not simulated_devices.simulated_tuya_id(entry["id"])])

    def export_keys(self, message=None):
        """The keys this controller knows, for the home's key store at the central (only the central asks)."""
        with self.lock:
            rows = self.db.execute("SELECT * FROM known_keys").fetchall()
        return {"entries": [{"id": row["address"], "key": row["key"], "name": row["name"], "version": row["version"],
                             "category": row["category"], "product_name": row["product"],
                             **({"mapping": json.loads(row["mapping"])} if row["mapping"] else {})} for row in rows
                            if not simulated_devices.simulated_tuya_id(row["address"])]}

    def add(self, message):
        """Adds a device this controller can see; the key is the given one or a known one. Tried before saved.
        Asked again for one already here (the central gave up waiting while a slow pairing, e.g. Bluetooth, went
        on), it answers with the device it has, so the central keeps its record and the user sees it added."""
        try:
            return self._add(message)
        except DeviceError as error:
            if error.code != "already_added":
                raise
            with self.lock:
                # Asked by its address, or (a device added by its IP and kept by its MAC, e.g. a Gree) by its IP.
                address, driver = message.get("address"), message.get("driver")
                row = self.db.execute("SELECT id FROM devices WHERE (address = ? OR ip = ?) AND (? IS NULL OR driver = ?) "
                                      "ORDER BY address = ? DESC, added_at DESC",
                                      (address, address, driver, driver, address)).fetchone()
            if row is None:
                raise
            self.log("%s: asked to add again, answered with the one added" % row["id"])
            return {"device": self._public(row["id"]), **self.export_record({"device_id": row["id"]})}

    def _add(self, message):
        address = message.get("address")
        if isinstance(address, str) and address in self.sim.placed:
            return self._add_placed(message)
        if (androidtv.DRIVER, address) in self.sightings:
            raise DeviceError(400, "pairing_required")
        if (triones.DRIVER, address) in self.sightings:
            return self._add_led(message)
        for driver in STANDARD_DRIVERS:
            if (driver, address) in self.sightings:
                return self._add_standard(driver, message)
        if message.get("driver") in manual_drivers():
            return self._add_by_address(message["driver"], message)
        if address == SCENES_ADDRESS:
            return self._add_scenes(message)
        if not tuya.valid_address(address):
            raise DeviceError(400, "invalid_address")
        name = clean_name(message.get("name"))
        protected = message.get("protected", False)
        if type(protected) is not bool:
            raise DeviceError(400, "invalid_request")
        with self.lock:
            if self.db.execute("SELECT 1 FROM devices WHERE driver = ? AND address = ?", (tuya.DRIVER, address)).fetchone():
                raise DeviceError(409, "already_added")
            entry = self.db.execute("SELECT * FROM known_keys WHERE driver = ? AND address = ?", (tuya.DRIVER, address)).fetchone()
            sighting = self.sightings.get((tuya.DRIVER, address))
        key = message.get("key") or (entry["key"] if entry else None)
        if not key:
            raise DeviceError(400, "key_required")
        if self.host.driver(tuya.DRIVER).pair_step("credentials", {"address": address, "key": key}).kind != "done":
            raise DeviceError(400, "invalid_key")
        # Not heard now: added as waiting only when asked to; it is tried when it announces itself. With the Tuya
        # cloud account kept here it is added through the cloud instead (a sleeping sensor), and answers there.
        through_cloud = not self._visible(sighting) and self.tuya_cloud is not None and message.get("waiting") is not True
        waiting = message.get("waiting") is True and not self._visible(sighting)
        if not waiting and not through_cloud and not self._visible(sighting):
            raise DeviceError(409, "not_visible")
        record = {"id": "d-" + uuid.uuid4().hex[:12], "name": name, "kind": tuya_kind(entry["category"] if entry else None),
                  "driver": tuya.DRIVER, "address": address, "ip": sighting["ip"] if sighting else "",
                  "version": (sighting or {}).get("version") or (entry["version"] if entry else None) or "3.3",
                  "key": key, "protected": protected,
                  # A product the model table knows as more than a plug (a robot vacuum) keeps its product key: its
                  # data points come from that line; a plug keeps the name the key file gave.
                  "product": (sighting or {}).get("product") if self.host.driver(tuya.DRIVER).has_channels((sighting or {}).get("product"))
                  else entry["product"] if entry else None,
                  # Its Tuya category (from the cloud's key list): what kind it is (a bulb, a sensor, a cover…); and
                  # its DP map (its codes, read right whatever numbers it uses).
                  **({"extra": {**({"category": entry["category"]} if entry["category"] else {}),
                                **({"dp_spec": json.loads(entry["mapping"])} if entry["mapping"] else {})}}
                     if entry and (entry["category"] or entry["mapping"]) else {})}
        if through_cloud:
            try:
                if not self.tuya_cloud.dps(address):
                    raise DeviceError(409, "unreachable")
            except tuya.TuyaError as error:
                raise DeviceError(409, error.reason if error.reason.startswith("cloud_") else "unreachable")
            record["ip"] = ""
        elif not waiting:
            self._try(record)
        self._store(record, waiting=waiting)
        if message.get("key") and not entry:
            with self.lock, self.db:
                self.db.execute("INSERT OR REPLACE INTO known_keys (driver, address, name, key, version, category, "
                                "product, imported_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?)", (
                                    tuya.DRIVER, address, name, key, record["version"], None, None, self.now()))
        self.log("added %s (%s %s)" % (record["id"], name, "waiting for it to announce itself" if waiting
                                       else "through the Tuya cloud" if through_cloud else "at " + record["ip"]))
        return {"device": self._public(record["id"]), "record": record}

    def _add_scenes(self, message):
        """The Tuya app's scenes as a device (a button each), through the kept cloud account."""
        if self.tuya_cloud is None:
            raise DeviceError(409, "cloud_not_kept")
        name = clean_name(message.get("name"))
        with self.lock:
            if self.db.execute("SELECT 1 FROM devices WHERE driver = ? AND address = ?", (tuya.DRIVER, SCENES_ADDRESS)).fetchone():
                raise DeviceError(409, "already_added")
        record = {"id": "d-" + uuid.uuid4().hex[:12], "name": name, "kind": "switch", "driver": tuya.DRIVER,
                  "address": SCENES_ADDRESS, "ip": "", "version": "3.3", "key": "", "protected": False, "product": None,
                  "extra": {"category": "scenes"}}
        self._store(record)
        self.log("added %s (%s, the Tuya app's scenes)" % (record["id"], name))
        return {"device": self._public(record["id"]), "record": record}

    def seed(self, specs):
        """A simulated controller's starting devices (simulated_devices.seed_for), added once: the first time it
        starts, and a device added to the list later at the next start. Removed ones do not come back."""
        with self.lock:
            seeded = self.db.execute("SELECT 1 FROM meta WHERE key = 'seeded'").fetchone() is not None
            row = self.db.execute("SELECT value FROM meta WHERE key = 'seed_version'").fetchone()
        done = int(row["value"]) if row else (1 if seeded else 0)
        for spec in specs:
            if spec.get("since", 1) > done:  # only what was added since this controller got its devices
                self.simulate({key: value for key, value in spec.items() if key != "since"})
        with self.lock, self.db:
            self.db.execute("INSERT OR REPLACE INTO meta VALUES ('seeded', ?)", (str(self.now()),))
            self.db.execute("INSERT OR REPLACE INTO meta VALUES ('seed_version', ?)",
                            (str(max([done] + [spec.get("since", 1) for spec in specs])),))

    def simulate(self, message):
        """Adds a simulated device: a driver's own mock as the chosen model (for trying a device without it)."""
        name = clean_name(message.get("name"))
        protected = message.get("protected", False)
        if type(protected) is not bool or not isinstance(message.get("driver"), str) \
                or not isinstance(message.get("model"), str) or type(message.get("flaky", False)) is not bool:
            raise DeviceError(400, "invalid_request")
        try:
            product, extra = self.sim.record(message["driver"], message["model"])
        except ValueError as error:
            raise DeviceError(400, str(error))
        if message.get("flaky"):
            extra["flaky"] = True
        driver = message["driver"]
        address = simulated_devices.new_address()
        kind = tuya_kind(extra.get("category")) if driver == tuya.DRIVER else simulated_devices.KINDS[driver]
        record = {"id": "d-" + uuid.uuid4().hex[:12], "name": name, "kind": kind,
                  "driver": driver, "address": address, "ip": self.sim.ip_of(address) if driver in simulated_devices.IP_DRIVERS else "",
                  "version": "sim", "key": "",
                  "protected": protected, "product": product, "simulated": True, "extra": extra}
        self._store(record)
        self.log("added simulated %s (%s, %s)" % (record["id"], name, product))
        return {"device": self._public(record["id"]), "record": record}

    def simulate_place(self, message):
        """Puts a simulated device on the simulated network (found by the discovery, added through its pairing)."""
        if not isinstance(message.get("driver"), str) or not isinstance(message.get("model"), str):
            raise DeviceError(400, "invalid_request")
        try:
            address = self.sim.place(message["driver"], message["model"], message.get("password") or None,
                                     message.get("protocol") or None)
        except ValueError as error:
            raise DeviceError(409 if str(error) == "too_many" else 400, str(error))
        return {"address": address}

    def simulate_unplace(self, message):
        try:
            self.sim.unplace(message.get("address"))
        except ValueError:
            raise DeviceError(404, "unknown_device")
        return {"removed": True}

    def simulate_event(self, message):
        """Something a person does at a simulated device (a button pressed on it, its power cut): its mock does it,
        then the device is read again (what a real one would tell, the driver hears or reads)."""
        device_id, address, action = message.get("device_id"), message.get("address"), message.get("action")
        if not isinstance(action, str) or len(action) > 64:
            raise DeviceError(400, "invalid_request")
        if device_id is not None:
            with self.lock:
                row = self.db.execute("SELECT address, simulated FROM devices WHERE id = ?", (device_id,)).fetchone()
            if row is None or not row["simulated"]:
                raise DeviceError(404, "unknown_device")
            address = row["address"]
        elif not isinstance(address, str) or address not in self.sim.placed:
            raise DeviceError(404, "unknown_device")
        if action == "demo_recordings" and device_id is not None:
            return self._demo_recordings(device_id, address)
        try:
            self.sim.act(address, action)
        except ValueError as error:
            raise DeviceError(404 if str(error) == "unknown_device" else 400, str(error))
        self.log("simulated event %s on %s" % (action, device_id or address))
        if device_id is not None:
            self._refresh_model(device_id)
            with self.lock:
                if device_id in self.state:
                    self.state[device_id]["simulations"] = with_demo(self.sim.simulations(address), device_id,
                                                                     self.state[device_id].get("channels"))
            self.changed.set()
            if action == "extender_join":
                self._scan_extenders([self.sim.host])  # the new client shows on the simulated network at once
            if action == "new_ip":
                # Its next announcement (or the next scan) is heard from its new address a moment later: the
                # controller follows it there by its id, as a real one (the discovery's own path).
                with self.lock:
                    row = self.db.execute("SELECT driver, address FROM devices WHERE id = ?", (device_id,)).fetchone()
                timer = threading.Timer(NEW_IP_HEARD_SECONDS, self._seen, args=(
                    row["address"], self.sim.ip_of(row["address"]), None, None), kwargs={"driver": row["driver"]})
                timer.daemon = True
                timer.start()
        return {"simulations": self.sim.simulations(address)}

    def _demo_recordings(self, device_id, address):
        """A simulated camera's made-up recordings, each lens's (its stream read for a few seconds first: in the
        background, they show in its recordings a moment later)."""
        with self.lock:
            channels = (self.state.get(device_id) or {}).get("channels")
        keys = camera_keys(device_id, channels)
        if not keys:
            raise DeviceError(400, "unknown_action")

        now = time.time()  # the same moments on every lens (one event, seen by each)

        def make():
            for key in keys:
                try:
                    self.streams.demo_recordings(key, now=now)
                except DriverError as error:
                    self.log("camera %s: no made-up recordings (%s)" % (key, error.code))
        threading.Thread(target=make, daemon=True, name="demo-recordings").start()
        self.log("simulated event demo_recordings on %s" % device_id)
        return {"simulations": with_demo(self.sim.simulations(address), device_id, channels)}

    def _add_placed(self, message):
        """A device of the simulated network: the driver's own pairing runs against its mock, then it is kept as a
        simulated device (with what the pairing gave: a key, a password)."""
        address = message["address"]
        name = clean_name(message.get("name"))
        if type(message.get("protected", False)) is not bool:
            raise DeviceError(400, "invalid_request")
        entry = self.sim.placed.get(address)
        if entry is None:
            raise DeviceError(409, "not_visible")
        driver = entry["driver"]
        if driver == androidtv.DRIVER:
            raise DeviceError(400, "pairing_required")
        if address in self.sim.cut:
            raise DeviceError(409, "unreachable")
        given = message.get("key") if isinstance(message.get("key"), str) and 0 < len(message["key"]) <= 200 else None
        if given is None and driver == tuya.DRIVER:  # a key fetched before (a key file, the simulated cloud)
            with self.lock:
                row = self.db.execute("SELECT key FROM known_keys WHERE driver = ? AND address = ?",
                                      (tuya.DRIVER, simulated_devices.pairing_address(driver, address))).fetchone()
            given = row["key"] if row else None
        step = self.sim.pair(address, given)
        if step.kind == "next" and step.step == "credentials":
            raise DeviceError(400, "key_required")
        if step.kind != "done":
            if step.data.get("reason") == "press_button":
                raise DeviceError(409, "press_button")
            if step.code == "invalid_value" and driver == tuya.DRIVER:
                raise DeviceError(400, "invalid_key")
            raise DeviceError(409, step.code if step.code in (*PAIRING_ERRORS, "wrong_key")
                              else "unsupported_device", pairing_hint(step))
        extra = dict(entry["extra"])
        if driver == "gree" and step.data.get("gcm") is not None:
            extra["gcm"] = bool(step.data["gcm"])
        key = step.data.get("key") or given or ""
        kind = tuya_kind(extra.get("category")) if driver == tuya.DRIVER else simulated_devices.KINDS[driver]
        record = {"id": "d-" + uuid.uuid4().hex[:12], "name": name, "kind": kind,
                  "driver": driver, "address": address, "version": "sim",
                  "ip": self.sim.ip_of(address) if driver in simulated_devices.IP_DRIVERS else "",
                  "key": key if isinstance(key, str) and len(key) <= 200 else "",
                  "protected": message.get("protected") is True, "product": entry["product"], "simulated": True,
                  "extra": extra}
        self._store(record)
        self.sim.paired(address)
        self.log("paired and added simulated %s (%s, %s)" % (record["id"], name, entry["product"]))
        return {"device": self._public(record["id"]), "record": record}

    def _add_led(self, message):
        address = message["address"]
        name = clean_name(message.get("name"))
        with self.lock:
            sighting = self.sightings.get((triones.DRIVER, address))
            if self.db.execute("SELECT 1 FROM devices WHERE driver = ? AND address = ?", (triones.DRIVER, address)).fetchone():
                raise DeviceError(409, "already_added")
        if self.ble is None:
            raise DeviceError(501, "driver_unavailable")
        if not self._visible(sighting):
            raise DeviceError(409, "not_visible")
        step = self.host.driver(triones.DRIVER).pair_step("confirm_device", {"address": address, "name": sighting.get("name")})
        if step.kind != "done":
            raise DeviceError(409, "unsupported_device")
        record = {"id": "d-" + uuid.uuid4().hex[:12], "name": name, "kind": "lamp", "driver": triones.DRIVER,
                  "address": address, "ip": "", "version": "ble", "key": "", "protected": message.get("protected") is True,
                  "product": sighting.get("name")}
        self._try(record)
        self._store(record)
        self.log("added %s (%s, Bluetooth %s)" % (record["id"], name, address))
        return {"device": self._public(record["id"]), "record": record}

    def _add_standard(self, driver, message):
        """A standard driver's device the discovery found: its driver confirms it, then it is stored."""
        address = message["address"]
        name = clean_name(message.get("name"))
        if type(message.get("protected", False)) is not bool:
            raise DeviceError(400, "invalid_request")
        with self.lock:
            sighting = dict(self.sightings[(driver, address)])
            if self.db.execute("SELECT 1 FROM devices WHERE driver = ? AND address = ?", (driver, address)).fetchone():
                raise DeviceError(409, "already_added")
        if not self._visible(sighting):
            raise DeviceError(409, "not_visible")
        first = self.host.driver(driver).manifest["pairing"][0]
        given = message.get("key") if driver in OPTIONAL_KEY_DRIVERS and isinstance(message.get("key"), str) else None
        step = self.host.driver(driver).pair_step(first, {"address": address, "ip": sighting["ip"],
                                                          "model": sighting.get("product"), **({"key": given} if given else {})})
        while step.kind == "next" and step.step in AUTO_STEPS:
            step = self.host.driver(driver).pair_step(step.step, {**step.data, **AUTO_STEPS[step.step]})
        if step.kind != "done":
            if step.data.get("reason") == "press_button":
                raise DeviceError(409, "press_button")  # the bridge's button first, then again
            raise DeviceError(409, step.code if step.code in PAIRING_ERRORS else "unsupported_device", pairing_hint(step))
        extra = {key: step.data[key] for key in ("class", "app", "channel_names", "gcm", "gen", "sleep_period")
                 if step.data.get(key) is not None}
        key = (step.data.get("key") or "") if driver in KEYED_DRIVERS or driver in CONTRIBUTED or driver in OPTIONAL_KEY_DRIVERS else ""
        if not isinstance(key, str) or len(key) > 200 or (driver in KEYED_DRIVERS and not key):
            raise DeviceError(409, "unsupported_device")
        # A contributed driver's pairing may tell the model better than its discovery could (an inverter's family
        # is read from the inverter, not from its broadcast answer): a model of its models.json wins.
        named = step.data.get("model")
        product = named if driver in CONTRIBUTED and isinstance(named, str) and any(
            model.get("name") == named for model in (self.host.driver(driver).models or {}).get("models", [])) \
            else sighting.get("product")
        record = {"id": "d-" + uuid.uuid4().hex[:12], "name": name, "kind": STANDARD_DRIVERS[driver], "driver": driver,
                  "address": address, "ip": sighting["ip"], "version": driver, "key": key,
                  "protected": message.get("protected") is True, "product": product, "extra": extra}
        self._store(record)
        self.log("added %s (%s, %s at %s)" % (record["id"], name, driver, record["ip"]))
        return {"device": self._public(record["id"]), "record": record}

    def _add_by_address(self, driver, message):
        """A contributed driver's device, by the address the user typed (it has no discovery of its own): its
        driver confirms the device answers there (the first pairing step), then it is stored."""
        address = message.get("address").strip() if isinstance(message.get("address"), str) else ""
        name = clean_name(message.get("name"))
        if not registry.valid_address(address):
            raise DeviceError(400, "invalid_address")
        if type(message.get("protected", False)) is not bool:
            raise DeviceError(400, "invalid_request")
        if not self.host.handles(driver):
            raise DeviceError(501, "driver_unavailable")
        with self.lock:
            if self.db.execute("SELECT 1 FROM devices WHERE driver = ? AND address = ?", (driver, address)).fetchone():
                raise DeviceError(409, "already_added")
        handler = self.host.driver(driver)
        first = (handler.manifest["pairing"] or ["confirm_device"])[0]
        given = message.get("key") if driver in OPTIONAL_KEY_DRIVERS and isinstance(message.get("key"), str) \
            and 0 < len(message["key"]) <= 200 else None
        try:
            step = handler.pair_step(first, {"address": address, "ip": address, **({"key": given} if given else {})})
        except Exception as error:  # a contributed driver's own code
            self.log("%s: pairing %s failed (%s)" % (driver, address, error))
            raise DeviceError(409, "unsupported_device")
        if step.kind != "done":
            raise DeviceError(409, step.code if step.code in PAIRING_ERRORS else "unsupported_device", pairing_hint(step))
        key = step.data.get("key") or ""
        if not isinstance(key, str) or len(key) > 200:
            raise DeviceError(409, "unsupported_device")
        # The device's own id when its pairing tells one (a Gree unit's MAC: its IP may change), else the address.
        own = step.data.get("address")
        if driver in BUILTIN_MANUAL and registry.valid_address(own) and own != address:
            with self.lock:
                if self.db.execute("SELECT 1 FROM devices WHERE driver = ? AND address = ?", (driver, own)).fetchone():
                    raise DeviceError(409, "already_added")
            address_kept = own
        else:
            address_kept = address
        extra = {name: step.data[name] for name in ("gcm",) if driver in BUILTIN_MANUAL and name in step.data}
        record = {"id": "d-" + uuid.uuid4().hex[:12], "name": name, "kind": STANDARD_DRIVERS[driver], "driver": driver,
                  "address": address_kept, "ip": address, "version": driver, "key": key,
                  "protected": message.get("protected") is True,
                  "product": str(step.data.get("model") or handler.manifest["name"])[:80], "extra": extra}
        self._store(record)
        self.log("added %s (%s, %s at %s)" % (record["id"], name, driver, address))
        return {"device": self._public(record["id"]), "record": record}

    def adopt(self, message):
        """A device that another system on the home network already used (a Home Assistant backup): its driver, address
        on the network and key are known, so nothing is asked of the user. Its driver tries it before it is stored."""
        driver, host, key = message.get("driver"), message.get("host"), message.get("key")
        if driver not in ADOPTED or not (host is None or registry.valid_address(host)) \
                or not (key is None or isinstance(key, str) and 0 < len(key) <= 200):
            raise DeviceError(400, "invalid_request")
        name = clean_name(message.get("name"))
        address = message.get("address")  # the device's own id, where the other system knew it
        if driver in manual_drivers() and host:
            return self.add({"driver": driver, "address": host, "name": name, **({"key": key} if key else {})})
        with self.lock:  # it may have a newer address by now than in the backup
            seen = self.sightings.get((driver, address)) if isinstance(address, str) else None
        host = seen["ip"] if seen and self._visible(seen) else host
        if not host:
            raise DeviceError(409, "not_visible")
        if driver == "hue":
            return self._adopt_hue(address, host, key, name)
        if driver == "shelly":
            step = self.host.driver(driver).pair_step("confirm_device", {"ip": host, **({"key": key} if key else {})})
            if step.kind == "error":
                raise DeviceError(409, step.code if step.code in PAIRING_ERRORS else "unsupported_device", pairing_hint(step))
            address = step.data.get("address")
        if not isinstance(address, str):
            raise DeviceError(400, "invalid_request")
        product = message.get("model") if isinstance(message.get("model"), str) else None
        self._seen(address, host, driver, (seen or {}).get("product") or (product or "")[:80] or None, driver)
        return self.add({"driver": driver, "address": address, "name": name, **({"key": key} if key else {})})

    def _adopt_hue(self, address, host, key, name):
        """A Hue Bridge knows the other system's application key already: no button press."""
        with self.lock:
            known = self.db.execute("SELECT id FROM devices WHERE driver = 'hue' AND address = ?", (address,)).fetchone()
        if known:
            return {"device": self._public(known["id"]), **self.export_record({"device_id": known["id"]})}
        record = clean_record({"id": "d-" + uuid.uuid4().hex[:12], "name": name, "kind": STANDARD_DRIVERS["hue"],
                               "driver": "hue", "address": address, "ip": host, "key": key})
        from drivers.hue.connection import request
        try:
            status, _ = request(host, "GET", "/clip/v2/resource/bridge", key=key)
        except DriverError as error:
            raise DeviceError(409, error.code if error.code in PAIRING_ERRORS else "unreachable")
        if status != 200:
            raise DeviceError(409, "auth_failed")
        self._store(record)
        self.log("adopted %s (%s, hue at %s)" % (record["id"], name, host))
        return {"device": self._public(record["id"]), "record": record}

    def _pushed(self, device_id):
        """A standard driver heard a change from the device itself: its model is read again now."""
        if self.owns(device_id):
            self._refresh_model(device_id)

    def _visible(self, sighting):
        window = BLE_VISIBLE_SECONDS if sighting and sighting["driver"] in (triones.DRIVER, *BLUETOOTH_DRIVERS) \
            else TV_VISIBLE_SECONDS if sighting and sighting["driver"] in (androidtv.DRIVER, *STANDARD_DRIVERS) else VISIBLE_SECONDS
        return bool(sighting and self.now() - sighting["last_seen"] < window)

    def pair_start(self, message):
        """Starts pairing a TV this controller sees: the TV shows a 6-character code for `pair_finish`."""
        address = message.get("address")
        if isinstance(address, str) and (self.sim.placed.get(address) or {}).get("driver") == androidtv.DRIVER:
            return self._pair_start_placed(address)
        with self.lock:
            sighting = self.sightings.get((androidtv.DRIVER, address))
            if self.db.execute("SELECT 1 FROM devices WHERE driver = ? AND address = ?", (androidtv.DRIVER, address)).fetchone():
                raise DeviceError(409, "already_added")
        if not androidtv.valid_address(address) or sighting is None:
            raise DeviceError(404, "not_visible")
        self.pairings.pop(address, None)
        step = self.host.driver(androidtv.DRIVER).pair_step("confirm_device", {"address": address, "ip": sighting["ip"]})
        if step.kind == "error":
            raise DeviceError(409, "unreachable" if step.code == "unreachable" else "pairing_failed")
        self.pairings[address] = {"started": self.now(), "ip": sighting["ip"]}
        self.log("pairing %s (%s): the TV shows its code" % (address, sighting["ip"]))
        return {"started": True, "expires_in": PAIRING_SECONDS}

    def pair_finish(self, message):
        """The code from the TV: pairs (through the TV driver), connects and adds the TV."""
        address, code = message.get("address"), message.get("code")
        name = clean_name(message.get("name"))
        protected = message.get("protected", False)
        if type(protected) is not bool or not isinstance(code, str):
            raise DeviceError(400, "invalid_request")
        started = self.pairings.get(address)
        if started is None or self.now() - started["started"] > PAIRING_SECONDS:
            self.pairings.pop(address, None)
            raise DeviceError(409, "pairing_expired")
        if started.get("simulated"):
            return self._pair_finish_placed(address, code, name, protected)
        step = self.host.driver(androidtv.DRIVER).pair_step("code", {"address": address, "code": code})
        if step.kind == "error":
            if step.data.get("retry"):
                raise DeviceError(409, "bad_code")  # a typo caught before asking the TV: the same code can be retyped
            self.pairings.pop(address, None)
            raise DeviceError(409, "bad_code" if step.data.get("reason") == "bad_code" else "pairing_failed")
        self.pairings.pop(address, None)
        with self.lock:
            sighting = self.sightings.get((androidtv.DRIVER, address))
        record = {"id": "d-" + uuid.uuid4().hex[:12], "name": name, "kind": "tv", "driver": androidtv.DRIVER,
                  "address": address, "ip": sighting["ip"] if sighting else step.data["ip"], "version": TV_VERSION,
                  "key": json.dumps(step.data["key"]), "protected": protected,
                  "product": (sighting or {}).get("product")}
        self._store(record)
        self.log("paired and added %s (%s at %s)" % (record["id"], name, record["ip"]))
        return {"device": self._public(record["id"]), "record": record}

    def _pair_start_placed(self, address):
        """A TV of the simulated network: its driver pairs with the mock TV, which shows its code (in the dialog)."""
        if address in self.sim.cut:
            raise DeviceError(409, "unreachable")
        step = self.sim.host.driver(androidtv.DRIVER).pair_step("confirm_device", {
            "address": simulated_devices.pairing_address(androidtv.DRIVER, address), "ip": address})
        if step.kind == "error":
            raise DeviceError(409, "unreachable" if step.code == "unreachable" else "pairing_failed")
        self.pairings[address] = {"started": self.now(), "ip": address, "simulated": True}
        self.log("pairing simulated TV %s: it shows its code" % address)
        code = (self.sim.mocks.get(address).pairing_hints() if address in self.sim.mocks else {}).get("code")
        return {"started": True, "expires_in": PAIRING_SECONDS, "simulated_code": code}

    def _pair_finish_placed(self, address, code, name, protected):
        step = self.sim.host.driver(androidtv.DRIVER).pair_step("code", {
            "address": simulated_devices.pairing_address(androidtv.DRIVER, address), "code": code})
        if step.kind == "error":
            if step.data.get("retry"):
                raise DeviceError(409, "bad_code")
            self.pairings.pop(address, None)
            raise DeviceError(409, "bad_code" if step.data.get("reason") == "bad_code" else "pairing_failed")
        self.pairings.pop(address, None)
        entry = self.sim.placed.get(address) or {}
        record = {"id": "d-" + uuid.uuid4().hex[:12], "name": name, "kind": "tv", "driver": androidtv.DRIVER,
                  "address": address, "ip": "", "version": "sim", "key": "", "protected": protected,
                  "product": entry.get("product"), "simulated": True, "extra": dict(entry.get("extra") or {})}
        self._store(record)
        self.sim.paired(address)
        self.log("paired and added simulated %s (%s)" % (record["id"], name))
        return {"device": self._public(record["id"]), "record": record}

    def _try(self, record):
        """One read before a device is taken: the key fits and the device answers."""
        if record["driver"] in KEYED_DRIVERS or (record["driver"] in CONTRIBUTED and record.get("key")):
            return {}  # it comes with the key it was paired with: its driver follows it when it is loaded
        if record["driver"] in STANDARD_DRIVERS:
            step = self.host.driver(record["driver"]).pair_step("confirm_device", {
                "address": record["address"], "ip": record["ip"], "model": record.get("product")})
            if step.kind != "done":
                raise DeviceError(409, "unreachable")
            return step.data
        if record["driver"] == triones.DRIVER:
            if self.ble is None:
                raise DeviceError(501, "driver_unavailable")
            try:
                return self.ble.run(triones.read_state(record["address"]), 40, priority=True)
            except Exception:
                raise DeviceError(409, "unreachable")
        if record["driver"] == androidtv.DRIVER:
            remote = androidtv.Remote(record["ip"], json.loads(record["key"]), log=self.log)
            remote.start()
            try:
                if not remote.wait_connected(8):
                    raise DeviceError(409, "wrong_key" if remote.error == "not_paired" else "unreachable")
                return dict(remote.state)
            finally:
                remote.stop()
        try:
            plug = tuya.Plug(record["address"], record["ip"], record["key"], record["version"])
            category = (record.get("extra") or {}).get("category")
            if self.host.driver(tuya.DRIVER).has_channels(record.get("product")) or category in OTHER_TUYA_CATEGORIES:
                # More than a plug (a robot vacuum, a bulb, a sensor): its own DPs answering is the proof (no plug
                # switch in them).
                driver = self.host.driver(tuya.DRIVER)
                status = plug.dps(sorted({dp for model in driver._candidates(record.get("product"), category)
                                          for dp in driver.wanted(model)}, key=lambda dp: int(dp) if dp.isdigit() else 0))
                if not status:
                    raise tuya.TuyaError("bad_key")
            else:
                status = plug.status()
        except tuya.TuyaError as error:
            raise DeviceError(409 if error.reason != "unavailable" else 501,
                              {"bad_key": "wrong_key", "unreachable": "unreachable"}.get(error.reason, "driver_unavailable"))
        return status

    def _store(self, record, waiting=False):
        with self.lock:
            if self.db.execute("SELECT 1 FROM devices WHERE driver = ? AND address = ?",
                               (record["driver"], record["address"])).fetchone():
                raise DeviceError(409, "already_added")
            with self.db:
                self.db.execute("""INSERT INTO devices (id, name, kind, driver, address, ip, version, key, protected, product,
                    added_at, waiting, extra, simulated) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""", (
                    record["id"], record["name"], record["kind"], record["driver"], record["address"], record["ip"],
                    record["version"], record["key"], int(record["protected"]), record["product"], self.now(), int(waiting),
                    json.dumps(record["extra"]) if record.get("extra") else None, int(bool(record.get("simulated")))))
            self._load(dict(record, waiting=waiting, extra=json.dumps(record.get("extra") or {}),
                            simulated=int(bool(record.get("simulated")))), start=True)
        self.changed.set()
        if record.get("simulated") or record["driver"] in STANDARD_DRIVERS:
            pass  # read by _load through its driver
        elif record["driver"] == tuya.DRIVER:
            threading.Thread(target=self.poll, args=(record["id"],), daemon=True).start()
        elif record["driver"] == triones.DRIVER:
            threading.Thread(target=self._led_refresh, args=(record["id"], record["address"]), daemon=True).start()
        else:
            self.tvs[record["id"]].wait_connected(8)
            self._tv_check(record["id"])

    def _forget(self, device_id):
        with self.lock:
            found = self.db.execute("SELECT driver FROM devices WHERE id = ?", (device_id,)).fetchone()
        # Its account (a maker's): logged out of when this was its last device here.
        account = account_name(self._account_key(device_id)) if found and found["driver"] in ACCOUNT_DRIVERS else None
        with self.lock:
            if device_id not in self.state:
                raise DeviceError(404, "unknown_device")
            row = self.db.execute("SELECT driver, address, simulated FROM devices WHERE id = ?", (device_id,)).fetchone()
            with self.db:
                self.db.execute("DELETE FROM devices WHERE id = ?", (device_id,))
            others = [item["id"] for item in self.db.execute("SELECT id FROM devices WHERE driver = ?", (row["driver"],))] \
                if account and row is not None else []
            for table in (self.state, self.plugs, self.failures):
                table.pop(device_id, None)
            remote = self.tvs.pop(device_id, None)
            self.leds.pop(device_id, None)
        self.host.forget(device_id)
        if account and any(account_name(self._account_key(item)) == account for item in others):
            account = None  # another device here still uses the account: its login stays
        if account and row is not None:  # its account's last device here: the controller logs out of it
            host = self._host(dict(row))
            if host.handles(row["driver"]):
                host.driver(row["driver"]).forget_account(account, [device_id])
        if self.host.handles(tuya.DRIVER):
            self.host.driver(tuya.DRIVER).removed(device_id)  # a sleeping sensor's kept report too
        self.streams.forget(device_id)
        self.tuya_models.discard(device_id)
        if row is not None and row["simulated"]:
            self.sim.forget(device_id, row["address"])  # its simulated device goes too
        if remote:
            remote.stop()
        self.changed.set()
