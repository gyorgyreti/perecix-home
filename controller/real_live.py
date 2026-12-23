"""Live control of the lamps and LED strips (a colour or brightness while it is dragged, written straight to the
device) and the Android TVs' state and commands; a waiting device's check.

A part of RealDevices (controller/real_devices.py): its methods use the state that class sets up."""

import threading
import time

from controller.real_common import BLE_VISIBLE_SECONDS
from drivers import androidtv, triones, tuya
from drivers._core import legacy
from drivers._core.address import Address
from drivers._core.errors import DriverError


class LiveControl:
    def _led_refresh(self, device_id, address, state=None, ok=None):
        """Reads a controller's state (or takes the one a command got back); online while it is heard."""
        if ok is None:
            sighting = self.sightings.get((triones.DRIVER, address))
            ok = bool(sighting and self.now() - sighting["last_seen"] < BLE_VISIBLE_SECONDS)
            light = None
            if ok and self.host.handles(triones.DRIVER):
                with self.lock:
                    current = dict(self.state.get(device_id) or {})
                    record = self._record(device_id) if current else None
                if record:
                    driver = self.host.driver(triones.DRIVER)
                    if not driver.knows(device_id):
                        driver.remember(device_id, current)
                    try:
                        model = driver.read_state(record)
                    except Exception:
                        model = None
                    # Not read this time (e.g. the phone app holds it): it stays as it was.
                    if model is not None and model.online:
                        light = model.channels[0].capabilities[0].state
                        read = model.to_dict()  # the driver's own channel model: every feature reaches the UI
            with self.lock:
                device = self.state.get(device_id)
                if device is None:
                    return
                before = dict(device)
                device["online"] = ok
                if light:
                    device.update(on=light["on"], color=light["color"], brightness=light["brightness"],
                                  effect=light["effect"], effect_speed=light["effect_speed"], channels=read["channels"])
                    if model.firmware:
                        device["firmware"] = model.firmware
                self._led_changed(device_id, before, device)
            return
        with self.lock:
            device = self.state.get(device_id)
            if device is None:
                return
            before = dict(device)
            device["online"] = ok
            if state:
                # A colour comes back scaled by the brightness; an animation's own mode byte names it.
                effect = state.get("effect", triones.EFFECT_OF_MODE.get(state.get("mode")))
                device.update(on=state["on"], effect=effect)
                if effect:
                    if state.get("speed"):
                        device["effect_speed"] = triones.platform_speed(state["speed"])
                elif "base" in state:  # what a command set: exact (a scaled colour rounds when it is split again)
                    device.update(color=triones.hex_color(state["base"]), brightness=state["brightness"])
                else:
                    color, brightness = triones.split_brightness(state["rgb"])
                    if brightness:
                        device.update(color=triones.hex_color(color), brightness=brightness)
            self._led_changed(device_id, before, device)

    def _led_changed(self, device_id, before, device):
        if before != device:
            if self.analytics:
                if before["online"] != device["online"]:
                    self.analytics.record(device_id, "online", 1 if device["online"] else 0)
                if device["online"] and before["on"] != device["on"]:
                    self.analytics.record(device_id, "on", 1 if device["on"] else 0)
            self.changed.set()

    def live(self, message):
        """A colour, brightness or animation while it is being dragged: written to the strip as fast as it takes
        them, only the newest kept (one writer per strip). Nothing is reported; the value let go comes as an
        ordinary command. The values are checked by the catalogue in the driver."""
        device_id = message.get("device_id")
        with self.lock:
            device = self.state.get(device_id)
            if device is None or not self._host(device).handles(device["driver"]) or device["protected"] or not device["online"]:
                return
            if message.get("prepare") is True:
                # The colour controls are about to be used: the device's link opens now (once at a time).
                if device_id in self.live_writers or device.get("simulated") or device_id not in self.leds:
                    return
                record = self._record(device_id)
                threading.Thread(target=self._prepare, args=(record,), daemon=True).start()
                return
            try:
                values = legacy.live_values(device, message)
            except DriverError:
                return
            # Still waiting values merge (a brightness drag after a colour drag keeps the colour); an animation
            # replaces a colour and the other way round.
            pending = self.live_values.get(device_id) or {}
            if ("effect" in values) != ("effect" in pending):
                pending = {}
            self.live_values[device_id] = {**pending, **values}
            if device_id in self.live_writers:
                return  # the running writer takes the newest value
            self.live_writers.add(device_id)
        threading.Thread(target=self._live_writer, args=(device_id,), daemon=True).start()

    def _prepare(self, record):
        try:
            self.host.prepare(record)
        except Exception:
            pass  # only a head start: the command opens the link itself if this did not

    def _record(self, device_id):
        """What a driver needs of a stored device (never more than the driver's own fields)."""
        device = self.state[device_id]
        return {"id": device_id, "driver": device["driver"], "name": device["name"], "address": self.leds.get(device_id)}

    def _live_writer(self, device_id):
        while True:
            with self.lock:
                value = self.live_values.pop(device_id, None)
                if value is None or device_id not in self.state:
                    self.live_writers.discard(device_id)
                    return
                device = self.state[device_id]
                host = self._host(device)
                if device.get("simulated"):
                    record = self._driver_record(dict(self.db.execute("SELECT * FROM devices WHERE id = ?",
                                                                      (device_id,)).fetchone()))
                else:
                    record = self._record(device_id)
                    driver = self.host.driver(record["driver"])
                    if not driver.knows(device_id):  # during a drag the driver's own values are the newest
                        driver.remember(device_id, device)
            try:
                host.live(record, Address(device_id, 1, "light" if device["kind"] == "lamp" else "media"), value)
            except Exception:
                pass  # a dropped live value is fine: the next one, or the final command, follows

    def _led_command(self, command):
        started = time.monotonic()
        device_id = command["device_id"]
        result = {"id": command["id"], "ok": True}
        with self.lock:
            current = dict(self.state[device_id])
            record = self._record(device_id)
        try:
            capability, capability_command = legacy.capability_command(current, command)
            driver = self.host.driver(record["driver"])
            driver.remember(device_id, current)
            state = self.host.execute(record, Address(device_id, 1, capability), capability_command)
            with self.lock:
                device = self.state.get(device_id)
                if device is not None:
                    before = dict(device)
                    device.update(online=True, on=state["on"], color=state["color"], brightness=state["brightness"],
                                  effect=state["effect"], effect_speed=state["effect_speed"])
                    if self.analytics and before["on"] != device["on"] and device["on"] is not None:
                        self.analytics.record(device_id, "on", 1 if device["on"] else 0)
        except DriverError as error:
            result = {"id": command["id"], "ok": False, "error": getattr(error, "reason", error.code)}
        except Exception as error:  # Bluetooth stacks raise their own errors
            result = {"id": command["id"], "ok": False, "error": "unreachable"}
            self.log("%s: %s" % (device_id, error))
        self.log("%s -> %s (%s) %s in %.2fs" %
                 (device_id, command.get("params") or ("on" if command.get("on") else "off" if "on" in command
                                                       else "brightness %s" % command.get("brightness")), command["id"],
                  "executed" if result["ok"] else "failed: %s" % result["error"], time.monotonic() - started))
        self.results.put(result)
        self.changed.set()

    def _tv_changed(self, device_id, remote_state):
        with self.lock:
            device = self.state.get(device_id)
            if device is None:
                return
            before = dict(device)
            package = remote_state.get("app_package")
            device.update(on=remote_state["on"], volume=remote_state["volume"], muted=remote_state["muted"],
                          app=androidtv.APP_NAMES.get(package, package) if package else None)
            record = self._record(device_id) if self.host.handles(androidtv.DRIVER) else None
        # The driver's own channel model too: every remote feature (keys, apps, text, channels) reaches the UI.
        channels = None
        if record is not None:
            channels = self.host.driver(androidtv.DRIVER).told(record, remote_state, True).to_dict()["channels"]
        with self.lock:
            device = self.state.get(device_id)
            if device is None:
                return
            if channels:
                device["channels"] = channels
            self._tv_record(device_id, before)

    def _tv_check(self, device_id):
        """Online while the remote connection lives; a TV that no longer trusts the certificate says so."""
        remote = self.tvs.get(device_id)
        with self.lock:
            device = self.state.get(device_id)
            if device is None or remote is None:
                return
            before = dict(device)
            online = remote.connected.is_set()
            device.update(online=online, problem="not_paired" if remote.error == "not_paired" else None)
            self._tv_record(device_id, before)

    def _tv_record(self, device_id, before):
        device = self.state[device_id]
        if before == device:
            return
        if before["online"] != device["online"]:
            self.log("%s -> %s" % (device_id, "online" if device["online"] else "offline"))
        if self.analytics:
            if before["online"] != device["online"]:
                self.analytics.record(device_id, "online", 1 if device["online"] else 0)
            if device["online"] and device["on"] is not None and before["on"] != device["on"]:
                self.analytics.record(device_id, "on", 1 if device["on"] else 0)
        self.changed.set()

    def _tv_command(self, command):
        """Remote keys, power (on/off by state, woken through Cast), app shortcuts and volume of a TV, through the
        driver host; in the background."""
        device_id = command["device_id"]
        action, params = command.get("action"), command.get("params") or {}
        result = {"id": command["id"], "ok": True}
        wanted = None
        try:
            with self.lock:
                device = dict(self.state[device_id])
                record = {"id": device_id, "driver": device["driver"], "name": device["name"],
                          "ip": self.tvs[device_id].ip}
            capability, capability_command = legacy.capability_command(device, command)
            wanted = (capability_command.get("set") or {}).get("on")
            driver = self.host.driver(record["driver"])
            driver.remember(device_id, device)
            self.host.execute(record, Address(device_id, 1, capability), capability_command)
            if self.analytics and wanted is not None:
                self.analytics.record(device_id, "on", 1 if wanted else 0)
        except DriverError as error:
            result = {"id": command["id"], "ok": False, "error": getattr(error, "reason", error.code)}
        except KeyError:
            result = {"id": command["id"], "ok": False, "error": "invalid"}
        what = "on" if command.get("on") is True else "off" if command.get("on") is False else             "%s %s" % (action, params.get("key") or params.get("app") or params.get("level"))
        self.log("%s -> %s (%s) %s" % (device_id, what, command["id"], "executed" if result["ok"] else "failed: %s" % result["error"]))
        self.results.put(result)
        self.changed.set()

    def _verify(self, device_id, version):
        """A waiting device announced itself: one read decides whether the key fits."""
        plug = self.plugs.get(device_id)
        if plug is None:
            return
        if version:
            plug.version = version
        try:
            plug.status()
        except tuya.TuyaError as error:
            if error.reason == "bad_key":
                with self.lock:
                    if device_id in self.state and self.state[device_id]["problem"] != "wrong_key":
                        self.state[device_id]["problem"] = "wrong_key"
                        self.changed.set()
                        self.log("%s announced itself, but its key does not fit" % device_id)
            return
        with self.lock:
            if device_id not in self.state:
                return
            with self.db:
                self.db.execute("UPDATE devices SET waiting = 0, version = ? WHERE id = ?", (plug.version, device_id))
            self.state[device_id].update(waiting=False, problem=None)
        self.log("%s announced itself at %s: connected" % (device_id, plug.ip))
        self.changed.set()
        (self._refresh_model if device_id in self.tuya_models else self.poll)(device_id)
