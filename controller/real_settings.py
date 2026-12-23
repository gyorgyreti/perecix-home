"""A device's settings page (relayed by the central's settings_request), its maker account, what is shown of it.

A part of RealDevices (controller/real_devices.py): its methods use the state that class sets up."""

import json

from controller import simulated_devices
from controller.real_common import (
    ACCOUNT_DRIVERS,
    CONTRIBUTED,
    LOGGED_OUT,
    PAIRING_ERRORS,
    PAIRING_SECONDS,
    PROTOCOLS,
    STANDARD_DRIVERS,
    DeviceError,
    account_name,
    logged_out,
    pairing_hint,
)
from drivers import androidtv, triones
from drivers._core import registry
from drivers._core.errors import DriverError


class Settings:
    def describe(self, message):
        return {"device": self._public(message.get("device_id"))}

    def settings(self, message):
        """The device settings request of the central (`settings_request`), in the shape the settings page shows."""
        device_id = message.get("device_id")
        logged = shared = None
        try:
            if message.get("op") == "action" and message.get("action") in ("protect", "unprotect"):
                self.protect({"device_id": device_id, "protected": message["action"] == "protect"})
            elif message.get("op") == "action" and message.get("action") == "account":
                shared = self.set_account(device_id, message.get("params") or {})
            elif message.get("op") == "action" and message.get("action") == "account_logout":
                logged = self.logout_account(device_id)
            elif message.get("op") == "action" and message.get("action") == "address":
                self.set_address(device_id, message.get("params") or {})
            elif message.get("op") == "action" and message.get("action") == "tv_pair_start":
                self.tv_pair_start(device_id)
            elif message.get("op") == "action" and message.get("action") == "tv_pair":
                self.tv_pair_finish(device_id, message.get("params") or {})
            elif message.get("op") == "action" and message.get("action") == "camera_account":
                self.set_camera_account(device_id, message.get("params") or {})
            elif message.get("op") not in ("get", "action"):
                raise DeviceError(400, "invalid_request")
            elif message.get("op") == "action":
                raise DeviceError(400, "unsupported_action")
            public = self._public(device_id)
        except DeviceError as error:
            return error.reply()
        with self.lock:
            sighting = self.sightings.get((public["driver"], public["address"]))
        tv = public["driver"] == androidtv.DRIVER
        data = {
            "device_id": device_id, "kind": public["kind"], "sections": [], "values": {},
            "connection": {"protocol": "simulated" if public["simulated"] else "android_tv_remote" if tv
                           else PROTOCOLS.get(public["driver"], "local"),
                           "controller": "edge",
                           "address": public["ip"] or None, "paired": True,
                           "online": public["online"], "signal_dbm": None,
                           "last_seen": sighting["last_seen"] if sighting else None,
                           "firmware": (self.state.get(device_id) or {}).get("firmware") or (
                               public["product"] if public["simulated"] else (public["product"] or "Android TV") if tv
                               else public["product"] if public["driver"] in STANDARD_DRIVERS or public["driver"] == triones.DRIVER
                               else "Tuya %s" % public["version"])},
            "actions": [{"id": "unprotect" if public["protected"] else "protect"}],
            "extra": {"real": True, "simulated": public["simulated"], "protected": public["protected"], "product": public["product"],
                      "added_at": public["added_at"]},
            "job": None, "updated_at": None,
        }
        if public["driver"] in ACCOUNT_DRIVERS:
            # Its account (the maker's, e.g. the TP-Link ID) can be given anew here: never shown, only replaced.
            data["actions"].append({"id": "account", "custom": True})
            key = self._account_key(device_id)
            data["extra"]["account"] = {"name": self.host.driver(public["driver"]).manifest.get("account"),
                                        "given": bool(key) and not logged_out(key),
                                        "problem": (self.state.get(device_id) or {}).get("problem") == "auth_failed"}
            if account_name(key):  # every device here on the same account: a logout logs them all out
                data["extra"]["account"]["devices"] = [{"id": row["id"], "name": row["name"]}
                                                       for row in self._account_devices(public["driver"], key)]
            if public["simulated"]:  # what its (simulated) account is now, as its app would tell
                hints = self.sim.mocks[public["address"]].pairing_hints() if public["address"] in self.sim.mocks else {}
                data["extra"]["account"]["hints"] = hints
        if addressed(public["driver"]):
            # Added by its address: a new one (a meter moved to another port, an inverter's new IP) is given here.
            data["actions"].append({"id": "address", "custom": True})
            data["extra"]["address"] = {"value": public["address"]}
            if public["simulated"]:  # where it could move: the same driver's devices on the simulated network
                data["extra"]["address"]["simulated"] = [item["address"] for item in self.sim.placed_devices()
                                                         if item["driver"] == public["driver"]]
        if public["driver"] == androidtv.DRIVER:
            # A TV that forgot this controller (reset, its list cleared) is paired again here, staying the same device
            # (ATV-19): the TV shows a code, typed here.
            with self.lock:
                started = self.pairings.get(("tv", device_id))
            pairing = data["extra"]["tv_pair"] = {
                "problem": public["problem"] == "not_paired",
                "started": started is not None and self.now() - started["started"] <= PAIRING_SECONDS}
            data["actions"].append({"id": "tv_pair", "custom": True})
            if public["simulated"] and public["address"] in self.sim.mocks:  # what the simulated TV's screen shows
                pairing["simulated_code"] = self.sim.mocks[public["address"]].pairing_hints().get("code")
        camera = self._camera_account_status(device_id)
        if camera is not None:  # a camera's own account (its video): given here, never shown
            data["actions"].append({"id": "camera_account", "custom": True})
            data["extra"]["camera_account"] = dict(camera)
            if public["simulated"] and public["address"] in self.sim.mocks:
                hints = self.sim.mocks[public["address"]].pairing_hints()
                data["extra"]["camera_account"]["hints"] = {"username": hints.get("camera_username"),
                                                            "password": hints.get("camera_password")}
        if logged:  # the devices that a logout just took the account of (the central drops it from their records)
            data["extra"]["logged_out"] = logged
        if shared:  # the other devices that took the account just given (the central takes it into their records)
            data["extra"]["account_shared"] = shared
        return {"ok": True, "status": 200, "data": data}

    def _camera_device(self, device_id):
        """(driver, its record) of a device whose driver keeps a camera account, else None."""
        with self.lock:
            row = self.db.execute("SELECT * FROM devices WHERE id = ?", (device_id,)).fetchone()
        if row is None:
            return None
        driver = self._host(dict(row)).driver(row["driver"])
        if not hasattr(driver, "camera_account_status"):
            return None
        return driver, self._driver_record(dict(row))

    def _camera_account_status(self, device_id):
        found = self._camera_device(device_id)
        return found[0].camera_account_status(found[1]) if found else None

    def set_camera_account(self, device_id, params):
        """A camera's own account (its video's, e.g. the Tapo camera account): tried on the camera, then kept by its
        driver on this controller."""
        found = self._camera_device(device_id)
        if found is None or found[0].camera_account_status(found[1]) is None:
            raise DeviceError(400, "unsupported_action")
        try:
            found[0].set_camera_account(found[1], params.get("username"), params.get("password"))
        except DriverError as error:
            if error.code == "invalid_value":
                raise DeviceError(400, "invalid_account")
            raise DeviceError(409, error.code if error.code in PAIRING_ERRORS else "unsupported_device")
        self.log("%s: its camera account was given" % device_id)
        self._refresh_model(device_id)
        self.changed.set()

    def _row_key(self, device_id):
        with self.lock:
            row = self.db.execute("SELECT key FROM devices WHERE id = ?", (device_id,)).fetchone()
        return row["key"] if row else ""

    def set_account(self, device_id, params):
        """A device's maker account given anew (its password changed): its driver checks it against the device
        (its own pairing), then it is kept and the device read again."""
        username, password = params.get("username"), params.get("password")
        with self.lock:
            found = self.db.execute("SELECT driver FROM devices WHERE id = ?", (device_id,)).fetchone()
        # A key alone (manifest account_login "key", e.g. a meter's decryption key) has no name.
        nameless = bool(found) and found["driver"] in ACCOUNT_DRIVERS and \
            registry.manifest(found["driver"]).get("account_login") == "key"
        if not isinstance(username, str) or not isinstance(password, str) or not password.strip() \
                or not (username.strip() or nameless):
            raise DeviceError(400, "invalid_account")
        key = json.dumps({"username": username.strip(), "password": password}, separators=(",", ":"))
        if len(key) > 200:
            raise DeviceError(400, "invalid_account")
        with self.lock:
            row = self.db.execute("SELECT * FROM devices WHERE id = ?", (device_id,)).fetchone()
        if row is None:
            raise DeviceError(404, "unknown_device")
        row = dict(row)
        if row["driver"] not in ACCOUNT_DRIVERS:
            raise DeviceError(400, "unsupported_action")
        host = self._host(row)
        record = self._driver_record(dict(row, key=key))
        # The code the maker sent (it asked for one: "verify_code") or a captcha's text ("captcha_needed"); never kept.
        extra = {name: params[name].strip() for name in ("code", "captcha")
                 if isinstance(params.get(name), str) and 0 < len(params[name].strip()) <= 12}
        given = json.dumps(dict(json.loads(key), **extra), separators=(",", ":")) if extra else key
        step = host.driver(row["driver"]).pair_step("confirm_device", {"address": row["address"], "ip": record["ip"],
                                                                         "key": given})
        if step.kind != "done":
            raise DeviceError(409, step.code if step.code in PAIRING_ERRORS else "unsupported_device", pairing_hint(step))
        kept = step.data.get("key") or key
        # The other devices here on that account take it too: those logged out with it (a logout logs out every device
        # on the account), and those on it with an old password (it was changed).
        name = account_name(kept)
        others = [other for other in self._account_devices(row["driver"], kept, logged_out_too=True)
                  if other["id"] != device_id] if name and not nameless else []
        with self.lock, self.db:
            for target in [device_id] + [other["id"] for other in others]:
                self.db.execute("UPDATE devices SET key = ? WHERE id = ?", (kept, target))
                self._forget_logout(target)
        for target in [row] + others:
            self._host(target).forget(target["id"])
        self.log("%s: its account was given anew%s" % (device_id, " (and to %d more devices on it)" % len(others) if others else ""))
        for target in [device_id] + [other["id"] for other in others]:
            self._refresh_model(target)
        self.changed.set()
        return [other["id"] for other in others]

    def _account_key(self, device_id):
        """A device's account as its driver gets it: a simulated one with no key of its own has its mock's."""
        with self.lock:
            row = self.db.execute("SELECT * FROM devices WHERE id = ?", (device_id,)).fetchone()
        if row is None:
            return ""
        if row["key"] or not row["simulated"]:
            return row["key"] or ""
        return self._driver_record(dict(row)).get("key") or ""

    def _account_devices(self, driver, key, logged_out_too=False):
        """The devices of a driver on this controller bound to the same account as `key` (its user name, any case);
        `logged_out_too`: and those a logout took that account of (they kept its name: `logged_out_of`)."""
        name = account_name(key)
        with self.lock:
            rows = self.db.execute("SELECT * FROM devices WHERE driver = ? ORDER BY name", (driver,)).fetchall()
        found = []
        for row in rows:
            row = dict(row)
            out_of = (json.loads(row["extra"] or "{}") if row.get("extra") else {}).get("logged_out_of")
            if name and (account_name(self._account_key(row["id"])) == name
                         or logged_out_too and isinstance(out_of, str) and out_of == name):
                found.append(row)
        return [{key_: row[key_] for key_ in ("id", "name", "simulated", "address", "driver", "ip")} for row in found]

    def _forget_logout(self, device_id):
        """Drops the account name a logout left on a device (`logged_out_of`); in the caller's transaction."""
        row = self.db.execute("SELECT extra FROM devices WHERE id = ?", (device_id,)).fetchone()
        extra = json.loads(row["extra"] or "{}") if row and row["extra"] else {}
        if "logged_out_of" in extra:
            extra.pop("logged_out_of")
            self.db.execute("UPDATE devices SET extra = ? WHERE id = ?", (json.dumps(extra) if extra else None, device_id))

    def logout_account(self, device_id):
        """Logs this controller out of a device's maker account: every device here on that account loses it (its key
        is emptied; it gets an account again in its settings) and the driver drops the account's login."""
        with self.lock:
            row = self.db.execute("SELECT * FROM devices WHERE id = ?", (device_id,)).fetchone()
        if row is None:
            raise DeviceError(404, "unknown_device")
        row = dict(row)
        if row["driver"] not in ACCOUNT_DRIVERS or registry.manifest(row["driver"]).get("account_login") == "key":
            raise DeviceError(400, "unsupported_action")
        key = self._account_key(device_id)
        name = account_name(key)
        if not name or logged_out(key):
            raise DeviceError(409, "no_account")
        devices = self._account_devices(row["driver"], key)
        with self.lock, self.db:
            for device in devices:  # a simulated one would take its mock's account for an empty key: an empty one
                self.db.execute("UPDATE devices SET key = ? WHERE id = ?", (LOGGED_OUT if device["simulated"] else "", device["id"]))
                # Which account it was on (its user name): given again on one device, they all take it back.
                found = self.db.execute("SELECT extra FROM devices WHERE id = ?", (device["id"],)).fetchone()
                extra = json.loads(found["extra"] or "{}") if found and found["extra"] else {}
                self.db.execute("UPDATE devices SET extra = ? WHERE id = ?",
                                (json.dumps(dict(extra, logged_out_of=name)), device["id"]))
        for device in devices:
            host = self._host(device)
            host.forget(device["id"])
            host.driver(row["driver"]).forget_account(name, [device["id"]])
        self.log("%s: logged out of its account (%d devices)" % (device_id, len(devices)))
        for device in devices:
            self._refresh_model(device["id"])
        self.changed.set()
        return [device["id"] for device in devices]

    def set_address(self, device_id, params):
        """A device added by its address given a new one (a meter on another port, a reader at a new IP address):
        its driver's own pairing tries it there with the device's key; only then is it kept."""
        address = params.get("address")
        if not isinstance(address, str) or not 0 < len(address.strip()) <= 120:
            raise DeviceError(400, "invalid_address")
        address = address.strip()
        with self.lock:
            row = self.db.execute("SELECT * FROM devices WHERE id = ?", (device_id,)).fetchone()
        if row is None:
            raise DeviceError(404, "unknown_device")
        row = dict(row)
        if not addressed(row["driver"]):
            raise DeviceError(400, "unsupported_action")
        if row["simulated"] and address not in {item["address"] for item in self.sim.placed_devices()
                                                if item["driver"] == row["driver"]}:
            raise DeviceError(409, "unreachable")  # nothing of its kind there on the simulated network
        host = self._host(row)
        record = self._driver_record(row)  # its key as its driver knows it (a simulated one's from its mock)
        step = host.driver(row["driver"]).pair_step("confirm_device", {
            "address": address, "ip": address if row["simulated"] else row["ip"], "key": record.get("key") or row["key"],
            "model": row["product"]})
        if step.kind != "done":
            raise DeviceError(409, step.code if step.code in PAIRING_ERRORS else "unsupported_device")
        with self.lock, self.db:
            self.db.execute("UPDATE devices SET address = ?, key = ?, product = ? WHERE id = ?",
                            (address, step.data.get("key") or row["key"], step.data.get("model") or row["product"], device_id))
        host.forget(device_id)
        self.log("%s: moved to a new address" % device_id)
        self._refresh_model(device_id)
        self.changed.set()

    def _tv_pairing(self, device_id):
        """(its row, the driver host, the address and IP its pairing goes to) of a TV here."""
        with self.lock:
            row = self.db.execute("SELECT * FROM devices WHERE id = ?", (device_id,)).fetchone()
        if row is None:
            raise DeviceError(404, "unknown_device")
        row = dict(row)
        if row["driver"] != androidtv.DRIVER:
            raise DeviceError(400, "unsupported_action")
        if row["simulated"]:
            if row["address"] in self.sim.cut:
                raise DeviceError(409, "unreachable")
            return row, self.sim.host, simulated_devices.pairing_address(androidtv.DRIVER, row["address"]), row["address"]
        return row, self.host, row["address"], row["ip"]

    def tv_pair_start(self, device_id):
        """ATV-19: a TV that no longer trusts this controller paired again in place: its screen shows a code."""
        row, host, address, ip = self._tv_pairing(device_id)
        step = host.driver(androidtv.DRIVER).pair_step("confirm_device", {"address": address, "ip": ip})
        if step.kind == "error":
            raise DeviceError(409, "unreachable" if step.code == "unreachable" else "pairing_failed")
        with self.lock:
            self.pairings[("tv", device_id)] = {"started": self.now()}
        self.log("%s: pairing again, the TV shows its code" % device_id)

    def tv_pair_finish(self, device_id, params):
        """The code the TV showed: its new certificate is kept, and the same device links with it (its name, place,
        automations and history stay)."""
        code = params.get("code")
        if not isinstance(code, str):
            raise DeviceError(400, "invalid_request")
        row, host, address, _ip = self._tv_pairing(device_id)
        with self.lock:
            started = self.pairings.get(("tv", device_id))
        if started is None or self.now() - started["started"] > PAIRING_SECONDS:
            with self.lock:
                self.pairings.pop(("tv", device_id), None)
            raise DeviceError(409, "pairing_expired")
        step = host.driver(androidtv.DRIVER).pair_step("code", {"address": address, "code": code.strip()})
        if step.kind == "error":
            if step.data.get("retry"):
                raise DeviceError(409, "bad_code")  # a typo caught before asking the TV: it can be typed again
            with self.lock:
                self.pairings.pop(("tv", device_id), None)
            raise DeviceError(409, "bad_code" if step.data.get("reason") == "bad_code" else "pairing_failed")
        with self.lock:
            self.pairings.pop(("tv", device_id), None)
        if row["simulated"]:
            self.sim.host.forget(device_id)  # a new link to the simulated TV, which trusts it now
            self.log("%s: paired again (simulated)" % device_id)
            self._refresh_model(device_id)
            self.changed.set()
            return
        credentials = step.data["key"]
        with self.lock, self.db:
            self.db.execute("UPDATE devices SET key = ? WHERE id = ?", (json.dumps(credentials), device_id))
        remote = androidtv.Remote(row["ip"], credentials, log=self.log,
                                  on_change=lambda state: self._tv_changed(device_id, state))
        with self.lock:
            old = self.tvs.get(device_id)
            self.tvs[device_id] = remote
        if old is not None:
            old.stop()
        self.host.forget(device_id)  # its driver's link wrapped the old remote connection
        remote.start()
        remote.wait_connected(8)
        self._tv_check(device_id)
        self.log("%s: paired again" % device_id)
        self.changed.set()

    def _public(self, device_id):
        """What the device settings show: no key."""
        with self.lock:
            row = self.db.execute("SELECT * FROM devices WHERE id = ?", (device_id,)).fetchone()
            if row is None:
                raise DeviceError(404, "unknown_device")
            state = self.state[device_id]
            return {"id": row["id"], "name": row["name"], "kind": row["kind"], "driver": row["driver"],
                    "address": row["address"], "ip": row["ip"], "version": row["version"], "product": row["product"],
                    "protected": bool(row["protected"]), "added_at": row["added_at"], "online": state["online"],
                    "waiting": state["waiting"], "problem": state["problem"], "simulated": bool(row["simulated"])}


def addressed(driver_id):
    """Whether a driver's devices are added by their address, so it can be changed later: a contributed driver
    without discovery, or one whose manifest tells what to type as the address ("address_hint", e.g. a Fronius
    inverter: found by its network card, or added as "host:modbus port")."""
    manifest = registry.manifest(driver_id) if driver_id in CONTRIBUTED else {}
    return driver_id in CONTRIBUTED and (not manifest.get("discovery") or bool(manifest.get("address_hint")))
