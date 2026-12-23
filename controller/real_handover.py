"""Removing and protecting a device, handing it to another controller (its record and its history), its
diagnostics.

A part of RealDevices (controller/real_devices.py): its methods use the state that class sets up."""

import json

from controller.real_common import STANDARD_DRIVERS, DeviceError, clean_record
from controller.shared import APP_VERSION
from drivers import tuya
from drivers._core.camera import split_key


class Handover:
    def remove(self, message):
        self._forget(message.get("device_id"))
        if self.analytics:
            self.analytics.forget(message.get("device_id"))
        self.log("removed %s" % message.get("device_id"))
        return {"ok": True}

    def protect(self, message):
        device_id, protected = message.get("device_id"), message.get("protected")
        if type(protected) is not bool:
            raise DeviceError(400, "invalid_request")
        with self.lock:
            if device_id not in self.state:
                raise DeviceError(404, "unknown_device")
            with self.db:
                self.db.execute("UPDATE devices SET protected = ? WHERE id = ?", (int(protected), device_id))
            self.state[device_id]["protected"] = protected
        self.changed.set()
        self.log("%s %s" % (device_id, "protected" if protected else "no longer protected"))
        return {"device": self._public(device_id)}

    def take(self, message):
        """Takes over a device from another controller (its record comes through the central)."""
        record = clean_record(message.get("record"))
        with self.lock:
            if record["id"] in self.state:
                return {"device": self._public(record["id"])}
            sighting = self.sightings.get((record["driver"], record["address"]))
        if sighting:  # this controller may know a newer address
            record["ip"] = sighting["ip"]
            record["version"] = sighting.get("version") or record["version"]
        # One still waiting where it came from waits here too (nothing to try yet).
        waiting = record["driver"] == tuya.DRIVER and not record["ip"] and not sighting and not record.get("simulated")
        if not waiting and not record.get("simulated"):  # a simulated one is its mock: nothing to try
            self._try(record)
        self._store(record, waiting=waiting)
        self.log("took over %s (%s)" % (record["id"], record["name"]))
        return {"device": self._public(record["id"]), "record": record}

    def release(self, message):
        """The device went to another controller: stop managing it and drop its history here."""
        device_id = message.get("device_id")
        with self.lock:
            known = device_id in self.state
        if known:
            self._forget(device_id)
            self.log("released %s (managed by another controller now)" % device_id)
        if self.analytics:
            self.analytics.forget(device_id)
        return {"released": known}

    def export_history(self, message):
        """A page of the device's history (oldest first, after `since`), to go with it to its new controller."""
        device_id, since, limit = message.get("device_id"), message.get("since"), message.get("limit", 1000)
        if not self.analytics or not self.analytics.tracks(device_id):
            raise DeviceError(404, "unknown_device")
        if (since is not None and type(since) not in (int, float)) or type(limit) is not int or not 0 < limit <= 1000:
            raise DeviceError(400, "invalid_request")
        events = self.analytics.events(device_id, since, limit + 1)
        return {"events": events[:limit], "more": len(events) > limit}

    def export_record(self, message):
        """The whole record, key included: only for the central, to hand the device to another controller."""
        device_id = message.get("device_id")
        with self.lock:
            row = self.db.execute("SELECT * FROM devices WHERE id = ?", (device_id,)).fetchone()
        if row is None:
            raise DeviceError(404, "unknown_device")
        record = {name: row[name] for name in ("id", "name", "kind", "driver", "address", "ip", "version", "key",
                                               "product")} | {"protected": bool(row["protected"])}
        if row["simulated"]:
            record.update(simulated=True, extra=json.loads(row["extra"] or "{}"))
        elif row["driver"] in STANDARD_DRIVERS:
            record["extra"] = json.loads(row["extra"] or "{}")
        return {"record": record}

    def import_history(self, message):
        device_id, events = message.get("device_id"), message.get("events")
        if not self.owns(device_id) or not isinstance(events, list):
            raise DeviceError(400, "invalid_request")
        return {"imported": self.analytics.import_events(device_id, events) if self.analytics else 0}

    def diagnostics(self, message):
        """What helps to debug one device, for a report: the driver's own diagnostics plus what the controller
        knows (state, last time heard). Never a key, token or certificate."""
        device_id = message.get("device_id")
        with self.lock:
            device = dict(self.state.get(device_id) or {})
            row = self.db.execute("SELECT * FROM devices WHERE id = ?", (device_id,)).fetchone()
        if not device or row is None:
            raise DeviceError(404, "unknown_device")
        record = dict(row)
        secret = record.get("key") or ""
        sighting = self.sightings.get((record["driver"], record["address"])) or {}
        report = {"device_id": device_id, "driver": record["driver"], "kind": record["kind"], "version": record["version"],
                  "product": record.get("product"), "state": device, "failures": self.failures.get(device_id, 0),
                  "last_heard": sighting.get("last_seen"), "app_version": APP_VERSION}
        report["simulated"] = bool(record.get("simulated"))
        if record["kind"] == "camera":  # its stream on this controller: open or not, what went to its speaker
            report["camera_stream"] = {"state": self.streams.status(device_id), "preloaded": device_id in self.streams.preloaded,
                                       "talk_sent": self.streams.talked.get(device_id, 0)}
            # Every lens of it: what keeps each lens's stream open (a stream nobody wants should close).
            lenses = sorted({key for key in self.streams.workers if split_key(key)[0] == device_id})
            report["camera_stream"]["lenses"] = {key: self.streams.holders(key) for key in lenses}
        host = self._host(record)
        if host.handles(record["driver"]):
            try:
                # Its record as its driver reads it (with its stored extras: a Tuya device's category).
                report["driver_report"] = host.driver(record["driver"]).diagnostics({**record, **self._driver_record(record)})
            except Exception as error:  # a diagnostics bug must not hide the rest of the report
                report["driver_report"] = {"error": str(error)}
        text = json.dumps(report, default=str)
        if secret and secret in text:  # belt and braces: the key never leaves, whatever a driver returned
            report = json.loads(text.replace(secret, "***"))
        return report
