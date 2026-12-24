"""The central's directory of real devices: which controller manages each one, and handing a device over.

A real device is managed by exactly one controller. The central keeps an encrypted copy of each device's
record (with its local key), so the device can be handed to another controller even when the one managing
it is offline. A handover moves every reference to the device (names, rooms, widget sizes, permissions,
scenes and automations) to the new controller in one transaction; the device's id does not change, so
nothing else notices. The old controller lets the device go (and hands over its history) when it is next
online: until then the central ignores the device in its reports.
"""

import json
import sqlite3
import threading
import time

from cryptography.fernet import InvalidToken

from controller.real_common import SUPPORTED_CATEGORIES, clean_hint
from drivers import tuya
from server import screens
from server.errors import ApiFailure

MESSAGES = {
    "wrong_key": "The key does not fit the device.",
    "unreachable": "The device did not answer this controller.",
    "not_visible": "This controller does not see the device on the network right now.",
    "key_required": "This device needs its local key.",
    "invalid_key": "The local key is 16 characters.",
    "already_added": "This device has been added already.",
    "driver_unavailable": "The device's driver is not installed on this controller.",
    "no_keys": "No device key was found in the file.",
    "invalid_file": "This is not the expected device list (devices.json).",
    "invalid_name": "The name must be 1–80 characters.",
    "invalid_credentials": "The Access ID or the Access Secret is not in the right form.",
    "cloud_auth": "Tuya did not accept the Access ID or the Secret (or it is another data center).",
    "cloud_expired": "The Tuya project's cloud trial has expired; it can be extended on iot.tuya.com.",
    "cloud_unreachable": "The controller did not reach the Tuya cloud.",
    "cloud_timeout": "The Tuya cloud did not answer in time.",
    "cloud_no_devices": "The project has no devices linked: link your app account to the project.",
    "unknown_device": "The device was not found.",
    "invalid_record": "The device's data is damaged.",
    "pairing_required": "This device is connected by pairing.",
    "unknown_driver": "This driver has no simulation on this controller.",
    "unknown_model": "This model is not in the driver's model table.",
    "pairing_failed": "Pairing failed. Start again: the TV shows a new code.",
    "pairing_expired": "The pairing has expired. Start again: the TV shows a new code.",
    "bad_code": "This is not the code on the TV.",
}
HANDOFF_RETRY_SECONDS = 30
HISTORY_PAGE = 1000


class DeviceDirectory:
    def __init__(self, db, lock, ask_edge, automations, accounts, changed, fernet, controllers, log=print):
        """`ask_edge(target, message, timeout)` -> (reply, failure); `fernet()` -> the central's secret key;
        `controllers()` -> {controller id: {"name", "online"}}."""
        self.db, self.lock, self.ask_edge = db, lock, ask_edge
        self.automations, self.accounts, self.changed = automations, accounts, changed
        self.fernet, self.controllers, self.log = fernet, controllers, log
        # Devices being handed over right now: their commands wait (they go to the new controller after).
        self.holding = set()
        self.handoffs = {}
        # Fresh listens running now, per controller: {"event", "result" | "error"}.
        self.listens = {}
        self.listen_lock = threading.Lock()
        self.keys_gathered = False  # the keys the controllers knew before the home's key store, collected once

    def initialize(self):
        with self.lock, self.db:
            self.db.execute("""CREATE TABLE IF NOT EXISTS real_devices (
                device_id TEXT PRIMARY KEY, target TEXT NOT NULL, record TEXT, updated_at REAL NOT NULL)""")
            # The home's key store: device keys any controller got (cloud, file), encrypted. A controller that sees
            # the device can then connect it, whichever controller got the key.
            # A channel's own name and tags (an admin's; tags are free words, e.g. "Living room", "Christmas", "Empty house").
            # A single-channel device has its tags on channel 1.
            self.db.execute("""CREATE TABLE IF NOT EXISTS channel_settings (
                target TEXT NOT NULL, device_id TEXT NOT NULL, channel INTEGER NOT NULL, name TEXT,
                tags TEXT NOT NULL DEFAULT '[]', PRIMARY KEY (target, device_id, channel))""")
            # Aliases (added later): other names the assistant knows the channel by ("telly", "TV").
            if "aliases" not in {row[1] for row in self.db.execute("PRAGMA table_info(channel_settings)")}:
                self.db.execute("ALTER TABLE channel_settings ADD COLUMN aliases TEXT NOT NULL DEFAULT '[]'")
            # A multi-channel device whose channels are shown as tiles of their own (an admin's choice).
            self.db.execute("""CREATE TABLE IF NOT EXISTS device_split (
                target TEXT NOT NULL, device_id TEXT NOT NULL, PRIMARY KEY (target, device_id))""")
            self.db.execute("""CREATE TABLE IF NOT EXISTS home_keys (
                driver TEXT NOT NULL, address TEXT NOT NULL, entry TEXT NOT NULL, updated_at REAL NOT NULL,
                PRIMARY KEY (driver, address))""")

    # ---- helpers -----------------------------------------------------------------------------------

    def _ask(self, target, op, timeout=8, **fields):
        reply, failure = self.ask_edge(target, {"type": "devices_request", "op": op, **fields}, timeout)
        if failure:
            status, body = failure
            raise ApiFailure(status, body.get("code", "unavailable"), body.get("error", "The controller cannot be reached."))
        if not reply.get("ok"):
            code = reply.get("error") or "unavailable"
            status = reply.get("status") if reply.get("status") in (400, 404, 409, 501) else 502
            raise ApiFailure(status, code, MESSAGES.get(code, "The controller refused the request."),
                             hint=clean_hint(reply.get("hint")))
        return reply.get("data") or {}

    def diagnostics(self, target, device_id):
        """A device's diagnostics report from its controller (no secrets in it)."""
        return self._ask(target, "diagnostics", timeout=15, device_id=device_id)

    def camera(self, target, device_id, what, picture_id=None, **extra):
        """A camera's picture now, its kept event pictures or one of them, its HLS, its recordings, sound for its
        speaker, from its controller (see RealDevices.camera): {"type", "data" (base64)} or a list."""
        fields = {"device_id": device_id, "what": what, **extra}
        if picture_id is not None:
            fields["picture"] = picture_id  # not "id": that is the request's own
        return self._ask(target, "camera", timeout=20, **fields)

    def owner(self, device_id):
        with self.lock:
            row = self.db.execute("SELECT target FROM real_devices WHERE device_id = ?", (device_id,)).fetchone()
        return row["target"] if row else None

    def _store(self, device_id, target, record):
        encrypted = self.fernet().encrypt(json.dumps(record).encode("utf-8")).decode("ascii") if record else None
        self.db.execute("""INSERT INTO real_devices (device_id, target, record, updated_at) VALUES (?, ?, ?, ?)
            ON CONFLICT(device_id) DO UPDATE SET target = excluded.target,
            record = COALESCE(excluded.record, real_devices.record), updated_at = excluded.updated_at""",
                        (device_id, target, encrypted, time.time()))

    def _record(self, device_id):
        with self.lock:
            row = self.db.execute("SELECT record FROM real_devices WHERE device_id = ?", (device_id,)).fetchone()
        if row is None or not row["record"]:
            return None
        try:
            return json.loads(self.fernet().decrypt(row["record"].encode("ascii")))
        except (InvalidToken, ValueError):
            return None

    def known(self, way):
        """(controller, id) of a device added before, by what another system knows of it (server/ha_import.py), or None."""
        with self.lock:
            rows = self.db.execute("SELECT device_id, target FROM real_devices WHERE record IS NOT NULL").fetchall()
        for row in rows:
            record = self._record(row["device_id"]) or {}
            if record.get("driver") == way["driver"] and (record.get("address") == way["address"] if way.get("address") else way.get("host") and record.get("ip") == way["host"]):
                return row["target"], row["device_id"]
        return None

    def _controller(self, target, online=True):
        controller = self.controllers().get(target)
        if controller is None:
            raise ApiFailure(404, "unknown_controller", "The controller was not found.")
        if online and not controller["online"]:
            raise ApiFailure(409, "controller_offline", "The controller is offline.")
        return controller

    def _managed(self, target, device_id):
        if not isinstance(device_id, str) or self.owner(device_id) != target:
            raise ApiFailure(404, "unknown_device", MESSAGES["unknown_device"])

    # ---- reports of the controllers ------------------------------------------------------------------

    def reconcile(self, edge_id, devices):
        """The devices of a heartbeat that count: a real device that was handed to another controller is left
        out (and that controller is asked to let it go); one the central does not know yet is taken as this
        controller's (e.g. after restoring an older backup)."""
        real = [device["id"] for device in devices if device.get("real") is True]
        if not real:
            return devices
        with self.lock:
            owners = {row["device_id"]: row["target"] for row in self.db.execute(
                "SELECT device_id, target FROM real_devices WHERE device_id IN (%s)" % ",".join("?" * len(real)), real)}
            new = [device_id for device_id in real if device_id not in owners]
            if new:
                with self.db:
                    for device_id in new:
                        self._store(device_id, edge_id, None)
        strays = {device_id for device_id in real if owners.get(device_id, edge_id) != edge_id}
        now = time.monotonic()
        for device_id in strays:
            key = (edge_id, device_id)
            if now - self.handoffs.get(key, -HANDOFF_RETRY_SECONDS) >= HANDOFF_RETRY_SECONDS:
                self.handoffs[key] = now
                threading.Thread(target=self._finish, args=(edge_id, device_id), daemon=True).start()
        return [device for device in devices if device["id"] not in strays]

    def _finish(self, source, device_id):
        """The old controller of a handed-over device: its history goes to the new one, then it lets go."""
        dest = self.owner(device_id)
        try:
            if dest and dest != source:
                if not self.controllers().get(dest, {}).get("online"):
                    return  # tried again later: the history must not be lost
                since = None
                while True:
                    page = self._ask(source, "export_history", device_id=device_id, since=since, limit=HISTORY_PAGE)
                    if page.get("events"):
                        self._ask(dest, "import_history", timeout=15, device_id=device_id, events=page["events"])
                        since = page["events"][-1][0]
                    if not page.get("more"):
                        break
            self._ask(source, "release", device_id=device_id)
            self.log("%s released %s (managed by %s)" % (source, device_id, dest))
            self.handoffs.pop((source, device_id), None)
        except ApiFailure as error:
            # Tried again with a later report of the old controller.
            self.log("handing %s over from %s failed for now: %s" % (device_id, source, error.code))

    # ---- finding and adding ---------------------------------------------------------------------------

    def discover(self, target, listen=0):
        """What a controller sees, with what the home knows: keys from the home's key store, and devices that
        another controller manages already (to be handed over, not connected again)."""
        return self._annotate(target, self._discover(target, listen))

    def _discover(self, target, listen=0):
        """`listen`: seconds the controller listens afresh before answering (the Refresh button). While one
        runs for a controller, further requests wait for its answer instead of asking again."""
        self._controller(target)
        if not listen:
            return self._ask(target, "discover")
        with self.listen_lock:
            running = self.listens.get(target)
            mine = running is None
            if mine:
                running = self.listens[target] = {"event": threading.Event()}
        if not mine:
            running["event"].wait(10 + listen)
            if "result" in running:
                return running["result"]
            raise running.get("error") or ApiFailure(504, "controller_timeout", "The controller did not answer in time.")
        try:
            running["result"] = self._ask(target, "discover", timeout=8 + listen, listen=listen)
            return running["result"]
        except ApiFailure as error:
            running["error"] = error
            raise
        finally:
            with self.listen_lock:
                self.listens.pop(target, None)
            running["event"].set()

    def import_keys(self, target, entries):
        self._controller(target)
        if not isinstance(entries, list):
            raise ApiFailure(400, "invalid_file", MESSAGES["invalid_file"])
        # Only what the controller uses goes on (devices.json has icons, MACs and more).
        keep = ("id", "key", "name", "version", "category", "product_name")
        entries = [{name: entry.get(name) for name in keep} for entry in entries[:500] if isinstance(entry, dict)]
        result = self._ask(target, "import_keys", entries=entries)
        self.remember_keys(entries)
        return dict(result, adopted=result.get("adopted", 0) + self._share_keys(target, entries))

    def cloud_keys(self, target, data):
        """The controller fetches the account's device keys from the Tuya cloud; the secret only passes through."""
        self._controller(target)
        fields = {name: data.get(name) for name in ("access_id", "access_secret", "region", "keep") if data.get(name) is not None}
        result = self._ask(target, "cloud_keys", timeout=40, **fields)
        entries = result.pop("entries", [])
        self.remember_keys(entries)  # into the home's key store; not to the browser
        return dict(result, adopted=result.get("adopted", 0) + self._share_keys(target, entries))

    def cloud_forget(self, target):
        """The controller forgets the Tuya cloud account it kept."""
        self._controller(target)
        return self._ask(target, "cloud_forget")

    def _share_keys(self, source, entries):
        """New keys fetched on one controller: a device added on another controller of the home whose key changed
        (it was paired again) takes its new key there too. -> how many took one."""
        wanted = {entry.get("id"): entry for entry in entries if isinstance(entry, dict)}
        by_target = {}
        with self.lock:
            rows = self.db.execute("SELECT device_id, target FROM real_devices").fetchall()
        for row in rows:
            record = self._record(row["device_id"])
            if not record or record.get("address") not in wanted:
                continue
            entry = wanted[record["address"]]
            if record.get("driver", "tuya") == "tuya" and tuya.valid_key(entry.get("key")) and record.get("key") != entry["key"]:
                with self.lock, self.db:  # the record the central keeps (a handover takes the device with it)
                    self._store(row["device_id"], row["target"], dict(record, key=entry["key"]))
            if row["target"] != source:
                by_target.setdefault(row["target"], []).append(entry)
        adopted = 0
        for target, subset in by_target.items():
            try:
                adopted += self._ask(target, "import_keys", timeout=6, entries=subset).get("adopted", 0)
            except ApiFailure:
                pass  # offline: it gets the key from the home's key store when the device is added there again
        return adopted

    # ---- the home's key store -----------------------------------------------------------------------

    def remember_keys(self, entries):
        keep = ("key", "name", "version", "category", "product_name")
        now = time.time()
        known = self.home_keys()
        with self.lock, self.db:
            for entry in entries:
                if not isinstance(entry, dict) or not tuya.valid_address(entry.get("id")) or not tuya.valid_key(entry.get("key")) \
                        or str(entry.get("id")).startswith("bfsim"):  # a simulated device's: not the home's
                    continue
                # What a newer entry does not tell (a controller's export has no category) stays as the store knew it.
                before = known.get(entry["id"]) or {}
                data = {name: entry.get(name) if entry.get(name) is not None else before.get(name) for name in keep}
                # Its DP map (codes, types, values; checked): another controller reads a device numbering its DPs
                # its own way right too.
                spec = tuya.dp_spec(entry.get("mapping"))
                data["mapping"] = spec if spec else before.get("mapping")
                encrypted = self.fernet().encrypt(json.dumps(data).encode("utf-8")).decode("ascii")
                self.db.execute("""INSERT INTO home_keys VALUES (?, ?, ?, ?) ON CONFLICT(driver, address) DO UPDATE
                    SET entry = excluded.entry, updated_at = excluded.updated_at""", (tuya.DRIVER, entry["id"], encrypted, now))

    def home_keys(self):
        """Device address -> {key, name, version, category, product_name}."""
        with self.lock:
            rows = self.db.execute("SELECT address, entry FROM home_keys").fetchall()
        keys = {}
        for row in rows:
            try:
                keys[row["address"]] = json.loads(self.fernet().decrypt(row["entry"].encode("ascii")))
            except (InvalidToken, ValueError):
                continue
        return keys

    def _gather_keys(self):
        """Once: the keys the controllers got before the home's key store existed."""
        if self.keys_gathered:
            return
        self.keys_gathered = True
        for target, controller in self.controllers().items():
            if controller["online"]:
                try:
                    self.remember_keys(self._ask(target, "export_keys", timeout=6).get("entries", []))
                except ApiFailure:
                    self.keys_gathered = False  # tried again with the next listing

    def _annotate(self, target, found):
        self._gather_keys()
        found = json.loads(json.dumps(found))  # a listen's result is shared between requests
        keys = self.home_keys()
        names = {item: controller["name"] for item, controller in self.controllers().items()}
        managed = {}
        with self.lock:
            rows = self.db.execute("SELECT device_id, target FROM real_devices").fetchall()
        for row in rows:
            record = self._record(row["device_id"])
            if record:
                managed[record["address"]] = (row["device_id"], row["target"])
        listed = set()
        for item in found.get("devices", []):
            listed.add(item["address"])
            entry = keys.get(item["address"])
            if entry and not item["key_known"]:
                item.update(key_known=True, name=item["name"] or entry.get("name"),
                            product=item["product"] or entry.get("product_name"),
                            # A category the plugs' handling knows, or a product the controller's model table knows
                            # as more than a plug (it says what it is: a robot vacuum).
                            supported=entry.get("category") in SUPPORTED_CATEGORIES or bool(item.get("kind"))
                            if entry.get("category") else item["supported"])
            owner = managed.get(item["address"])
            if owner and owner[1] != target and not item["device_id"]:
                item["managed_by"] = {"target": owner[1], "name": names.get(owner[1], owner[1]), "device_id": owner[0]}
        # Keys the home knows that this controller has not heard (yet).
        for address, entry in keys.items():
            if address in listed:
                continue
            owner = managed.get(address)
            found.setdefault("devices", []).append({
                "driver": tuya.DRIVER, "address": address, "ip": None, "version": entry.get("version"), "first_seen": None,
                "last_seen": None, "visible": False, "name": entry.get("name"), "product": entry.get("product_name"),
                "key_known": True, "supported": entry.get("category") in SUPPORTED_CATEGORIES if entry.get("category") else True,
                "device_id": owner[0] if owner and owner[1] == target else None,
                **({"managed_by": {"target": owner[1], "name": names.get(owner[1], owner[1]), "device_id": owner[0]}}
                   if owner and owner[1] != target else {})})
        return found

    def add(self, target, data):
        self._controller(target)
        fields = {name: data.get(name) for name in ("address", "name", "key", "protected", "waiting", "driver") if data.get(name) is not None}
        if "key" not in fields:  # the home's key store may have it (got by another controller)
            known = self.home_keys().get(fields.get("address"))
            if known:
                fields["key"] = known["key"]
        added = self._ask(target, "add", timeout=45, **fields)  # a Bluetooth pairing may take long
        record = added.get("record")
        if not isinstance(record, dict) or not isinstance(record.get("id"), str):
            raise ApiFailure(502, "invalid_record", MESSAGES["invalid_record"])
        with self.lock, self.db:
            self._store(record["id"], target, record)
        self.changed()
        return {"device": added.get("device")}

    def adopt(self, target, fields):
        """A device that another system used (server/ha_import.py), with what that knew about it; no question asked."""
        self._controller(target)
        added = self._ask(target, "adopt", timeout=45, **fields)
        record = added.get("record")
        if not isinstance(record, dict) or not isinstance(record.get("id"), str):
            raise ApiFailure(502, "invalid_record", MESSAGES["invalid_record"])
        with self.lock, self.db:
            self._store(record["id"], target, record)
        self.changed()
        return record["id"]

    def simulate(self, target, data):
        """A simulated device on a controller: a driver's own mock as one of its models (no device needed)."""
        self._controller(target)
        fields = {name: data.get(name) for name in ("driver", "model", "name", "protected") if data.get(name) is not None}
        added = self._ask(target, "simulate", timeout=15, **fields)
        record = added.get("record")
        if not isinstance(record, dict) or not isinstance(record.get("id"), str):
            raise ApiFailure(502, "invalid_record", MESSAGES["invalid_record"])
        with self.lock, self.db:
            self._store(record["id"], target, record)
        self.changed()
        return {"device": added.get("device")}

    def simulate_place(self, target, data):
        """A simulated device on a controller's simulated network: found by its discovery, added by its pairing."""
        self._controller(target)
        fields = {name: data.get(name) for name in ("driver", "model", "password", "protocol") if data.get(name) is not None}
        return self._ask(target, "simulate_place", timeout=15, **fields)

    def simulate_unplace(self, target, address):
        self._controller(target)
        return self._ask(target, "simulate_unplace", timeout=15, address=address)

    def simulate_event(self, target, data):
        """Something a person does at a simulated device (a button on it, its power): the controller's mock does it."""
        self._controller(target)
        if data.get("device_id") is not None:
            self._managed(target, data.get("device_id"))
        fields = {name: data.get(name) for name in ("device_id", "address", "action") if data.get(name) is not None}
        return self._ask(target, "simulate_event", timeout=15, **fields)

    def pair_start(self, target, address):
        """A TV this controller sees shows its pairing code."""
        self._controller(target)
        return self._ask(target, "pair_start", timeout=15, address=address)

    def pair_finish(self, target, data):
        """The code from the TV: the controller pairs and adds it; its record (the certificate) is kept here."""
        self._controller(target)
        fields = {name: data.get(name) for name in ("address", "code", "name", "protected") if data.get(name) is not None}
        added = self._ask(target, "pair_finish", timeout=25, **fields)
        record = added.get("record")
        if not isinstance(record, dict) or not isinstance(record.get("id"), str):
            raise ApiFailure(502, "invalid_record", MESSAGES["invalid_record"])
        with self.lock, self.db:
            self._store(record["id"], target, record)
        self.changed()
        return {"device": added.get("device")}

    def remove(self, target, device_id):
        self._managed(target, device_id)
        self._controller(target)
        self._ask(target, "remove", device_id=device_id)
        with self.lock, self.db:
            self.db.execute("DELETE FROM real_devices WHERE device_id = ?", (device_id,))
            for table in ("device_settings", "channel_settings", "device_split", "camera_layout", "user_camera_layout", "widget_layout", "user_widget_layout", "grants"):
                self.db.execute("DELETE FROM %s WHERE target = ? AND device_id = ?" % table, (target, device_id))
            # Access to one of its channels, and a channel tile's size ("<id>#<n>"), go too.
            for table in ("grants", "widget_layout", "user_widget_layout"):
                self.db.execute("DELETE FROM %s WHERE target = ? AND device_id LIKE ?" % table, (target, device_id + "#%"))
            if self._has_screens():
                screens.forget_device(self.db, target, device_id)
            self._forget_camera(target, device_id)
            self._drop_from_report(target, device_id)
        self.changed()
        return {"ok": True}

    def _forget_camera(self, target, device_id):
        """A removed camera: its pictures went with it, so the notifications no longer point to one (the bell would
        ask for a picture that is not there), and its clips' mirror setting goes."""
        try:
            self.db.execute("""UPDATE notifications SET data = json_remove(data, '$.camera_picture')
                WHERE json_extract(data, '$.camera_target') = ? AND json_extract(data, '$.camera_device_id') = ?""",
                            (target, device_id))
            self.db.execute("DELETE FROM camera_mirrors WHERE device_id = ?", (device_id,))
        except sqlite3.OperationalError:  # a store without those tables (tests)
            pass

    def _drop_from_report(self, target, device_id):
        row = self.db.execute("SELECT devices FROM edges WHERE id = ?", (target,)).fetchone()
        if row:
            devices = [device for device in json.loads(row["devices"]) if device.get("id") != device_id]
            self.db.execute("UPDATE edges SET devices = ? WHERE id = ?", (json.dumps(devices), target))

    # ---- handing over -----------------------------------------------------------------------------------

    def _address(self, source, device_id):
        record = self._record(device_id)
        if record:
            return record["address"]
        return self._ask(source, "describe", device_id=device_id)["device"]["address"]

    def preview(self, source, device_id):
        """What a handover would mean: which controllers can take it, what moves with it, whose access changes."""
        self._managed(source, device_id)
        address = self._address(source, device_id)
        record = self._record(device_id) or {}
        controllers = self.controllers()
        candidates, answers = [], {}

        def look(target):
            try:
                answers[target] = self._ask(target, "discover", timeout=6)
            except ApiFailure as error:
                answers[target] = error

        threads = [threading.Thread(target=look, args=(target,), daemon=True)
                   for target, controller in controllers.items() if target != source and controller["online"]]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join(8)
        for target, controller in sorted(controllers.items(), key=lambda item: item[1]["name"].lower()):
            if target == source:
                continue
            answer = answers.get(target)
            reason = None
            if not controller["online"]:
                reason = "offline"
            elif not isinstance(answer, dict):
                reason = "no_answer"
            elif record.get("simulated"):
                # A simulated device is its driver's mock: any controller that simulates that driver can take it.
                if not any(item.get("driver") == record.get("driver") for item in answer.get("simulators") or []):
                    reason = "no_driver"
            elif not answer.get("driver_available"):
                reason = "no_driver"
            elif not any(item["address"] == address and item["visible"] for item in answer.get("devices", [])):
                reason = "not_visible"
            candidates.append({"target": target, "name": controller["name"], "online": controller["online"],
                               "eligible": reason is None, "reason": reason})
        usage = self.automations.device_usage(source, device_id)
        names = {user["id"]: user["name"] for user in self.accounts.users()}
        with self.lock:
            device_grants = [names.get(row["user_id"], "?") for row in self.db.execute(
                "SELECT user_id FROM grants WHERE target = ? AND device_id = ?", (source, device_id))]
            explicit = {row["user_id"] for row in self.db.execute(
                "SELECT user_id FROM grants WHERE target = ? AND device_id = ?", (source, device_id))}
            through_controller = [names.get(row["user_id"], "?") for row in self.db.execute(
                "SELECT user_id FROM grants WHERE target = ? AND device_id = ''", (source,)) if row["user_id"] not in explicit]
        return {"device_id": device_id, "source": source, "source_online": controllers.get(source, {}).get("online", False),
                "candidates": candidates, "scenes": usage["scenes"], "automations": usage["automations"],
                "controller_rules": usage["controller_rules"], "device_access": sorted(device_grants),
                "controller_access": sorted(through_controller)}

    def refresh_record(self, target, device_id):
        """A device's record changed on its controller (its account given anew): the directory takes the new one
        (what a handover carries). False when the controller could not give it (the old one stays)."""
        try:
            record = self._ask(target, "export_record", device_id=device_id).get("record")
        except ApiFailure:
            return False
        if not isinstance(record, dict) or record.get("id") != device_id:
            return False
        with self.lock, self.db:
            self._store(device_id, target, record)
        return True

    def hand_over(self, source, device_id, dest, keep_access=True):
        self._managed(source, device_id)
        if type(keep_access) is not bool or not isinstance(dest, str) or dest == source:
            raise ApiFailure(400, "invalid_request", "Choose another controller.")
        self._controller(dest)
        with self.lock:
            if device_id in self.holding:
                raise ApiFailure(409, "handover_running", "The handover is already in progress.")
            self.holding.add(device_id)
        moved = False
        try:
            record = self._record(device_id)
            if record is None:  # only the controller managing it has the key (e.g. after an older backup)
                record = self._ask(source, "export_record", device_id=device_id)["record"]
            taken = self._ask(dest, "take", timeout=15, record=record)
            with self.lock, self.db:
                self._store(device_id, dest, taken.get("record") or record)
                self._move_rows(source, device_id, dest, keep_access)
            moved = True
        finally:
            with self.lock:
                self.holding.discard(device_id)
        self.log("device %s handed over: %s -> %s" % (device_id, source, dest))
        self.changed()
        return {"ok": moved, "device_id": device_id, "target": dest}

    def _has_screens(self):
        return self.db.execute("SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = 'screen_tiles'").fetchone() is not None

    def _move_rows(self, source, device_id, dest, keep_access):
        """Every reference to the device, to its new controller (called inside the handover's transaction)."""
        now = time.time()
        for table in ("device_settings", "channel_settings", "device_split", "camera_layout", "user_camera_layout", "widget_layout", "user_widget_layout", "grants"):
            self.db.execute("UPDATE %s SET target = ? WHERE target = ? AND device_id = ?" % table, (dest, source, device_id))
        for table in ("grants", "widget_layout", "user_widget_layout"):
            self.db.execute("UPDATE %s SET target = ? WHERE target = ? AND device_id LIKE ?" % table, (dest, source, device_id + "#%"))
        if self._has_screens():
            screens.move_device(self.db, source, device_id, dest)
        if keep_access:
            # Access to the whole old controller covered this device: it is kept as access to the device.
            for row in self.db.execute("SELECT user_id, level FROM grants WHERE target = ? AND device_id = ''", (source,)).fetchall():
                self.db.execute("""INSERT OR IGNORE INTO grants (user_id, target, device_id, level, granted_by, granted_at)
                    VALUES (?, ?, ?, ?, 'handover', ?)""", (row["user_id"], dest, device_id, row["level"], now))
        self.db.execute("UPDATE access_requests SET target = ? WHERE target = ? AND device_id = ? AND status = 'pending'",
                        (dest, source, device_id))
        self.db.execute("""UPDATE commands SET edge_id = ? WHERE edge_id = ? AND device_id = ? AND status = 'queued'""",
                        (dest, source, device_id))
        self.automations.move_device_rows(source, device_id, dest)
        self._drop_from_report(source, device_id)
