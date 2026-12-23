"""TP-Link Tapo and Kasa: the capability layer. A device is read in one go (a smart device's component list says
what to ask, then one multipleRequest; a legacy one's get_sysinfo, then its meter, cloud and clock), turned into one
view (protocol.normalise_*), and its channels made from that (protocol.channels): a plug's or switch's socket, a
strip's sockets, or the light; the device's own channel last (signal, cloud, LED, child lock, firmware, restart).

The TP-Link ID is the device record's key (asked for when a device refuses to be added without it). An account that
worked is remembered for the next device added (the same home usually has one), and for a device whose stored
account stopped working (its password changed, then given again when adding another).

models.json names the products; any Tapo or Kasa device works without one (its last row).
"""

import fnmatch
import os
import threading
import time

from drivers._core import camera as shared
from drivers._core import frames
from drivers._core.catalog import default_catalog
from drivers._core.driver import Driver, PairStep
from drivers._core.errors import DriverError
from drivers._core.model import Channel, DeviceModel
from drivers._core.schema import capability_from
from drivers.tapo import diagnostics, protocol

COMPONENTS_SECONDS = 600  # a smart device's component list is asked again this often
EVENT_PICTURE_GAP = 30    # seconds: a camera event's picture at most this often
CAMERA_ACCOUNT_NOTE = ("Its picture and video need the camera account: set it in the Tapo app (the camera's Advanced "
                       "settings, Camera account), then give it in this device's settings.")


class TapoDriver(Driver):
    FOLDER = os.path.dirname(os.path.abspath(__file__))

    def __init__(self, connection_factory=None, catalog=None, log=None, data_dir=None):
        """connection_factory(target) -> a connection with smart() / multi() / iot() (target: {"ip", "key"});
        data_dir: where the controller keeps the cameras' own settings (their camera account) and event pictures."""
        super().__init__()
        self.catalog = catalog or default_catalog()
        self._factory = connection_factory
        self.log = log or (lambda *args: None)
        self._links = {}
        self._views = {}        # device id -> the view read now (dropped when something changed: read again)
        self._known = {}        # device id -> the last view ever read (shown while it cannot be read)
        self._components = {}   # device id -> (read at, {component: version})
        self._transitions = {}  # device id -> seconds a legacy bulb's change takes (kept here, sent with each change)
        self._speeds = {}       # device id -> a light strip's effect speed (1-100)
        self._presses = {}      # device id -> {a hub button's id: {"last": log id, "event", "count", "at"}}
        self._accounts = []     # keys (account JSON) that a device took, newest first
        self._recovered = {}    # device id -> the key it is read with since its own stopped working
        self._lock = threading.RLock()
        self.on_update = None   # set by the controller: on_update(device_id) when the device told a change
        self.camera_streams = None  # the controller's stream gateway (drivers/_core/streams.py), when it has one
        self.settings = shared.SettingsStore(data_dir, "tapo-camera-settings.json")
        self.pictures = shared.EventPictures(data_dir)
        self._alarms = {}       # device id -> a camera's events: {"seen", "event", "count", "at", "pictured"}
        self._pairing = {}      # device id -> a hub's sensor pairing: {"state", "until", "categories"} (TAPO-58)
        self._account_problem = {}  # device id -> its camera account was refused

    # ---- the model table ------------------------------------------------------------------------------------

    def model_for(self, model):
        """The models.json entry of a reported model ("P110(EU)"); the last one ("*") fits any other."""
        for entry in self.models["models"]:
            patterns = str(entry["match"].get("model", "")).split("|")
            if isinstance(model, str) and any(fnmatch.fnmatchcase(model, pattern) for pattern in patterns):
                return entry
        return self.models["models"][-1]

    # ---- links ----------------------------------------------------------------------------------------------

    def _link(self, target):
        if self._factory:
            return self._factory(target)
        from drivers.tapo.connection import TapoConnection
        return TapoConnection(target["ip"], protocol.account_from(target.get("key")))

    def _remember(self, key):
        if key and protocol.account_from(key):
            with self._lock:
                if key in self._accounts:
                    self._accounts.remove(key)
                self._accounts.insert(0, key)
                del self._accounts[8:]

    def setup(self, device):
        with self._lock:
            link = self._links.get(device["id"])
            key = device.get("key") or ""
            if link is None or getattr(link, "_target", None) != (device["ip"], key):
                if link is not None:
                    link.close()
                link = self._links[device["id"]] = self._link({"ip": device["ip"], "key": key, "address": device.get("address")})
                link._target = (device["ip"], key)
                link.on_change(lambda message, device_id=device["id"]: self._told(device_id))
            self._remember(key)
            return link

    def forget(self, device_id):
        """Its link and what was read or recovered for it go (removed, or its account given anew)."""
        super().forget(device_id)
        for kept in (self._views, self._known, self._components, self._recovered, self._transitions, self._speeds,
                     self._presses, self._alarms, self._account_problem, self._pairing):
            kept.pop(device_id, None)

    def _told(self, device_id):
        """The device told a change itself (a simulated one's button): read it again now."""
        self._views.pop(device_id, None)
        if self.on_update:
            self.on_update(device_id)

    # ---- reading --------------------------------------------------------------------------------------------

    def _read(self, link, cache=None):
        """One device's view now (DriverError when it cannot be read)."""
        link.connect()
        if link.family == "iot":
            return self._read_iot(link)
        if link.family == "cam":
            return self._read_cam(link, cache)
        known = self._components.get(cache) if cache else None
        if known and time.time() - known[0] < COMPONENTS_SECONDS:
            found = known[1]
        else:
            found = protocol.components(link.smart("component_nego"))
            if cache:
                self._components[cache] = (time.time(), found)
        requests = protocol.smart_reads(found)
        try:
            answers = link.multi(requests)
        except DriverError as error:
            if error.code not in ("unsupported", "protocol_error"):
                raise
            answers = {}
            for method, params in requests:  # an old firmware without multipleRequest: one by one
                try:
                    answers[method] = link.smart(method, params)
                except DriverError as each:
                    answers[method] = each
        if isinstance(answers.get("get_device_info"), DriverError):
            raise answers["get_device_info"]
        reads = {method: answer for method, answer in answers.items() if not isinstance(answer, DriverError)}
        if "get_device_info" not in reads:
            reads["get_device_info"] = link.smart("get_device_info")
        self._read_children(link, reads)
        return protocol.normalise_smart(reads, found)

    @staticmethod
    def _read_children(link, reads):
        """A strip's sockets' or a hub's sensors' own reads (through control_child), into their child list entries."""
        listed = (reads.get("get_child_device_list") or {}).get("child_device_list") or []
        per_child = protocol.child_components(reads.get("get_child_device_component_list"))
        for child in listed:
            if not isinstance(child, dict) or not isinstance(child.get("device_id"), str):
                continue
            child["_reads"] = {}
            for method in protocol.child_reads(per_child.get(child["device_id"]) or {}):
                try:
                    child["_reads"][method] = link.smart(method, protocol.CHILD_PARAMS.get(method), child=child["device_id"])
                except DriverError:
                    continue

    def _read_cam(self, link, cache=None):
        """A cam-family device: a camera (normalise_camera), or the H200 hub (its own reads in the cam kind, its
        sensors as the H100's)."""
        known = self._components.get(cache) if cache else None
        if known and time.time() - known[0] < COMPONENTS_SECONDS:
            found = known[1]
        else:
            first = link.cam_multi(protocol.CAM_FIRST_READS)
            if isinstance(first.get("getDeviceInfo"), DriverError):
                raise first["getDeviceInfo"]
            found = protocol.cam_components(first)
            if cache:
                self._components[cache] = (time.time(), found)
        if protocol.cam_is_camera(found):
            answers = link.cam_multi(protocol.camera_reads(found))
            if isinstance(answers.get("getDeviceInfo"), DriverError):
                raise answers["getDeviceInfo"]
            return protocol.normalise_camera({method: answer for method, answer in answers.items()
                                              if not isinstance(answer, DriverError)}, found)
        answers = link.cam_multi(protocol.HUB_CAM_READS)
        if isinstance(answers.get("getDeviceInfo"), DriverError):
            raise answers["getDeviceInfo"]
        if not isinstance(answers.get("getDeviceInfo"), dict):
            raise DriverError("protocol_error", "no device info")
        reads = protocol.cam_hub_reads({method: answer for method, answer in answers.items()
                                        if not isinstance(answer, DriverError)})
        found = {"control_child": 1, "child_device": 1, "alarm": 1}
        if "get_led_info" in reads:
            found["led"] = 1
        self._read_children(link, reads)
        view = protocol.normalise_smart(reads, found)
        view["cam"] = True
        return view

    def _read_iot(self, link):
        sysinfo = protocol.iot_answer(link.iot({"system": {"get_sysinfo": {}}}), "system", "get_sysinfo")
        if sysinfo is None:
            raise DriverError("protocol_error", "no sysinfo")
        now = time.localtime()
        extra = link.iot(protocol.iot_reads(sysinfo, now.tm_year, now.tm_mon))
        children = {}
        if isinstance(sysinfo.get("children"), list) and "ENE" in str(sysinfo.get("feature") or ""):
            base = str(sysinfo.get("deviceId") or "")
            for child in sysinfo["children"]:
                own = str((child or {}).get("id") or "")
                full = own if len(own) > 2 else base + own
                children[full] = link.iot({"context": {"child_ids": [full]}, "emeter": {
                    "get_realtime": {}, "get_daystat": {"year": now.tm_year, "month": now.tm_mon}, "get_monthstat": {"year": now.tm_year}}})
        return protocol.normalise_iot(sysinfo, extra, children, now)

    def _layout(self, device, view):
        """[(index, label, name, [(CapabilityInstance, mapping)])] with the states filled in."""
        names = device.get("channel_names") or {}
        layout = []
        camera = self._camera_part(device, view) if view.get("kind") == "camera" else None
        if view.get("kind") == "hub":
            view = dict(view, pairing=(self._pairing.get(device["id"]) or {}).get("state"))
        for index, label, own, items in protocol.channels(view, self._transitions.get(device["id"], 0), self._speeds.get(device["id"]),
                                                          camera):
            built = []
            for spec, state, mapping in items:
                item = capability_from(spec, "tapo")
                item.state = state
                built.append((item, mapping))
            layout.append((index, label, names.get(str(index)) or own, built))
        return layout

    def _model(self, device, view, online=True, problem=None):
        entry = self.model_for(view.get("model")) if view else None
        channels = [Channel(index, [item for item, _ in items], name=name, label=label)
                    for index, label, name, items in self._layout(device, view)] if view else []
        if not online:
            for channel in channels:
                for item in channel.capabilities:
                    item.state = {key: None for key in item.state} if item.type != "button" else {}
        return DeviceModel(device["id"], self.id, channels, model=entry["name"] if entry else None,
                           firmware=view.get("firmware") if view else None, online=online, problem=problem)

    def _own(self, device):
        """The record with the account it is read with now (one recovered for it, else its stored one)."""
        key = self._recovered.get(device["id"])
        return dict(device, key=key) if key is not None else device

    def read_state(self, device):
        device = self._own(device)
        try:
            view = self._read(self.setup(device), device["id"])
        except DriverError as error:
            if error.code != "auth_failed" or not self._recover(device):
                return self._model(device, self._known.get(device["id"]), online=False, problem=error.code)
            device = self._own(device)
            try:
                view = self._read(self.setup(device), device["id"])
            except DriverError as again:
                return self._model(device, self._known.get(device["id"]), online=False, problem=again.code)
        if view.get("kind") == "hub" and self._pair_step(device["id"], self.setup(device), view):
            try:  # sensors were taken: read again (their channels now)
                view = self._read(self.setup(device), device["id"])
            except DriverError as error:
                return self._model(device, self._known.get(device["id"]), online=False, problem=error.code)
        self._views[device["id"]] = self._known[device["id"]] = self._pressed(device["id"], view)
        if view.get("kind") == "camera":
            self._camera_events(device, view)
        return self._model(device, view)

    def _pressed(self, device_id, view):
        """A hub's buttons: the presses in their log since the last look count up (the first look only notes where
        the log is: a press before the controller started is no news), the newest one is the button's event."""
        kept = self._presses.setdefault(device_id, {})
        for sensor in view.get("sensors") or []:
            if sensor["kind"] != "button":
                continue
            logs = sorted(sensor.get("logs") or [], key=lambda item: item["id"])
            seen = kept.get(sensor["child"])
            if seen is None:
                seen = kept[sensor["child"]] = {"last": logs[-1]["id"] if logs else 0, "event": None, "count": 0, "at": None}
            for log in logs:
                if log["id"] > seen["last"] and protocol.button_event(log):
                    seen.update(last=log["id"], event=protocol.button_event(log), count=seen["count"] + 1,
                                at=log.get("timestamp") if type(log.get("timestamp")) is int else int(time.time()))
            sensor["presses"] = {"event": seen["event"], "count": seen["count"], "at": seen["at"]}
        return view

    def _recover(self, device):
        """Its stored account stopped working (its password changed): an account another device took since (the new
        password, given when adding one) is tried; True when one fits (kept for it from now on)."""
        tried = device.get("key") or ""
        for key in list(self._accounts):
            if key == tried:
                continue
            link = self._link({"ip": device["ip"], "key": key, "address": device.get("address")})
            try:
                self._read(link)
            except DriverError:
                continue
            finally:
                link.close()
            self._recovered[device["id"]] = key
            return True
        return False

    # ---- commands -------------------------------------------------------------------------------------------

    def _target(self, device, address):
        link = self.setup(self._own(device))
        view = self._views.get(device["id"])
        if view is None:
            view = self._views[device["id"]] = self._pressed(device["id"], self._read(link, device["id"]))
        for index, _, _, items in self._layout(device, view):
            for item, mapping in items:
                if index == address.channel and item.type == address.capability and item.instance == (address.instance or 1):
                    return link, view, item, mapping
        raise DriverError("unsupported", "%s has no %s" % (device["id"], address))

    def execute(self, device, address, command):
        link, view, item, mapping = self._target(device, address)
        if mapping.get("op") in ("camera", "ptz"):
            return self._camera_execute(device, link, view, item, address, command)
        if "action" in command:
            self.catalog.check_action(item, command["action"], command.get("args") or {})
            values, action = {}, command["action"]
        else:
            values, action = self.catalog.check_set(item, command.get("set")), None
        if mapping.get("op") == "ptz_step":  # kept here: the camera knows no step (TAPO-59)
            self.settings.set(device["id"], "%s_step" % mapping["axis"], int(values["value"]))
            self._views.pop(device["id"], None)
            return dict(item.state, value=int(values["value"]))
        if mapping.get("op") == "pair":
            self._pair_start(device["id"], link, view)
            return {}
        if mapping.get("op") == "unpair":
            method, params = protocol.pair_call("remove", view.get("cam"), child=mapping["child"])
            self._hub_call(link, view, method, params)
            self._views.pop(device["id"], None)
            return {}
        if mapping.get("op") == "transition":
            self._transitions[device["id"]] = values["value"]  # sent with each later change, as Home Assistant's
            return dict(item.state, **values)
        if mapping.get("op") == "light" and "effect_speed" in values:
            self._speeds[device["id"]] = values["effect_speed"]
        calls = protocol.calls_for(view, mapping, values, action, int(self._transitions.get(device["id"], 0) * 1000),
                                   self._speeds.get(device["id"]))
        if calls is None:
            if mapping.get("op") == "light" and set(values) == {"effect_speed"}:
                return dict(item.state, **values)  # no effect runs: kept for the next one
            raise DriverError("unsupported", "%s cannot do that" % mapping.get("op"))
        for call in calls:
            if call[0] == "smart":
                link.smart(call[1], call[2], child=call[3])
            else:
                self._iot_call(link, call[1])
        self._views.pop(device["id"], None)  # the next read asks the device again
        return dict(item.state, **values)

    # ---- a hub's sensors paired (TAPO-58) --------------------------------------------------------------------

    def _hub_call(self, link, view, method, params):
        if view.get("cam"):
            return self._cam_call(link, method, params or {})
        return link.smart(method, params)

    def _pair_start(self, device_id, link, view):
        """The hub starts looking for sensors in pairing mode (python-kasa's ChildSetup.pair, without its wait: the
        next reads ask what it found, for PAIR_SECONDS, so it works where no thread can wait, too)."""
        cam = view.get("cam")
        method, params = protocol.pair_call("categories", cam)
        categories = protocol.categories_of(self._hub_call(link, view, method, params))
        if not categories:
            raise DriverError("unsupported", "the hub tells no sensor kind it can pair")
        method, params = protocol.pair_call("begin", cam, categories)
        self._hub_call(link, view, method, params)
        with self._lock:
            self._pairing[device_id] = {"state": "searching", "until": time.time() + protocol.PAIR_SECONDS,
                                        "categories": categories}
        self._views.pop(device_id, None)

    def _pair_step(self, device_id, link, view):
        """While a hub searches: what it found is taken at once ("added"); nothing within PAIR_SECONDS: "none_found".
        -> True when sensors were taken (read the hub again)."""
        with self._lock:
            pairing = self._pairing.get(device_id)
        if not pairing or pairing["state"] != "searching":
            return False
        cam = view.get("cam")
        try:
            method, params = protocol.pair_call("list", cam, pairing["categories"])
            found = protocol.scanned(self._hub_call(link, view, method, params))
            if found:
                method, params = protocol.pair_call("add", cam, found=found)
                self._hub_call(link, view, method, params)
                pairing["state"] = "added"
                return True
        except DriverError as error:
            self.log("tapo %s: pairing failed (%s)" % (device_id, error))
            pairing["state"] = "failed"
            return False
        if time.time() >= pairing["until"]:
            pairing["state"] = "none_found"
        return False

    @staticmethod
    def _iot_call(link, payload):
        answer = link.iot(payload)
        for module, calls in payload.items():
            if module == "context":
                continue
            for method in calls:
                part = ((answer or {}).get(module) or {}).get(method)
                if not isinstance(part, dict):
                    raise DriverError("protocol_error", "no answer to %s.%s" % (module, method))
                if part.get("err_code", 0) != 0:
                    raise DriverError("invalid_value" if part.get("err_code") == -3 else "unsupported",
                                      "%s.%s: %s" % (module, method, part.get("err_msg") or part.get("err_code")))
        return answer

    def live_write(self, device, address, values):
        """A dragged brightness or colour: sent at once (the device answers fast)."""
        return self.execute(device, address, {"set": values})

    # ---- a camera ---------------------------------------------------------------------------------------------

    def _camera_part(self, device, view):
        """What the camera capability says besides the camera's own answers: what works here (a picture needs the
        camera account and PyAV; the video, the controller's stream gateway too), the George-side settings, the
        events counted."""
        settings = lambda name, default: self.settings.get(device["id"], name, default)  # noqa: E731
        own = view["camera"]
        account = bool(self.settings.get(device["id"], "camera_account"))
        supported = ["on_off", "motion_detection"]
        if own["privacy"] is not None:
            supported.append("privacy")
        if account and frames.available():
            supported[1:1] = ["snapshot", "mjpeg"]
        if account and self.camera_streams is not None:
            supported[1:1] = ["stream", "record"]
        events = self._alarms.get(device["id"]) or {}
        state = {"on": settings("on", True), "privacy": own["privacy"],
                 "state": self.camera_streams.status(device["id"]) if self.camera_streams is not None else "idle",
                 "preload": settings("preload", False), "motion_detection": own["motion"],
                 "recording": settings("recording", "off") if "stream" in supported else None,
                 "record_after": settings("record_after", 10) if "stream" in supported else None,
                 "last_event_at": events.get("at"), "rotation": settings("rotation", "0"), "mirror": settings("mirror", False)}
        return {"supported": supported, "state": state, "note": None if account else CAMERA_ACCOUNT_NOTE,
                "events": {"event": events.get("event"), "count": events.get("count", 0), "at": events.get("at")},
                "steps": {"pan": settings("pan_step", protocol.PAN_STEP), "tilt": settings("tilt_step", protocol.TILT_STEP)}}

    def _showing(self, device, view=None):
        view = view or self._views.get(device["id"]) or self._known.get(device["id"]) or {}
        return self.settings.get(device["id"], "on", True) and not (view.get("camera") or {}).get("privacy")

    def _camera_events(self, device, view):
        """Its last alarm (getLastAlarmInfo) moved on: an event counted (the first look only notes it), a picture
        kept (at most one per EVENT_PICTURE_GAP), the stream gateway told (a clip, when it records at events)."""
        own = view.get("camera") or {}
        at = own.get("alarm_at")
        kept = self._alarms.setdefault(device["id"], {"seen": at, "event": None, "count": 0, "at": None, "pictured": 0})
        if at is None or at == kept["seen"]:
            return
        kept["seen"] = at
        if own.get("motion") is False:
            return
        event = own.get("alarm_event") or "motion"
        kept.update(event=event, count=kept["count"] + 1, at=at)
        if not self._showing(device, view):
            return
        if self.camera_streams is not None:
            self.camera_streams.event(device["id"], event)
        if time.time() - kept["pictured"] >= EVENT_PICTURE_GAP and self.settings.get(device["id"], "camera_account"):
            kept["pictured"] = time.time()
            try:
                self.pictures.add(device["id"], event, self.snapshot(device)[0], at)
            except DriverError:
                pass

    def _camera_execute(self, device, link, view, item, address, command):
        own = view["camera"]
        if address.capability == "camera":
            if "set" in command:
                for name, value in command["set"].items():
                    if name == "privacy" and own["privacy"] is not None and type(value) is bool:
                        self._cam_call(link, *protocol.lens_mask_call(value))
                    elif name == "motion_detection" and own["motion"] is not None and type(value) is bool:
                        self._cam_call(link, *protocol.detection_call(0, value))
                    elif name in ("on", "rotation", "mirror", "preload") or name in ("recording", "record_after") and value is not None:
                        self.settings.set(device["id"], name, value)
                    else:
                        raise DriverError("unsupported", "camera.%s cannot be set on this camera" % name)
                if "preload" in command["set"] and self.camera_streams is not None:
                    self.camera_streams.preload(device["id"], bool(command["set"]["preload"]) and self._showing(device))
            elif command.get("action") == "snapshot":
                self.pictures.add(device["id"], "snapshot", self.snapshot(device)[0])
            elif command.get("action") == "record":
                if self.camera_streams is None or not self._showing(device):
                    raise DriverError("unsupported", "no video here, or the camera is off or in privacy mode")
                self.camera_streams.record(device["id"], command["args"]["duration"], command["args"]["lookback"])
            else:
                raise DriverError("unsupported", "camera.%s is not supported" % command.get("action"))
        else:
            if not own["ptz"]:
                raise DriverError("unsupported", "the camera cannot pan or tilt")
            action, args = command.get("action"), command.get("args") or {}
            ids = [ident for ident, _ in own["presets"]]
            if action == "move" and args.get("mode") == "relative":
                link.cam_do(protocol.ptz_move(args.get("pan") or 0, args.get("tilt") or 0))
            elif action in ("goto_preset", "delete_preset") and args.get("preset") in ids:
                self._cam_call(link, *protocol.preset_call(action, args["preset"]))
            elif action == "save_preset" and isinstance(args.get("name"), str) and args["name"].strip():
                self._cam_call(link, *protocol.preset_call(action, args["name"].strip()))
            else:
                raise DriverError("unsupported", "ptz.%s is not supported by this camera" % action)
        self._views.pop(device["id"], None)  # the next read asks the camera again
        return dict(item.state, **(command.get("set") or {}))

    @staticmethod
    def _cam_call(link, method, params):
        answer = link.cam_multi([(method, params)]).get(method)
        if isinstance(answer, DriverError):
            raise answer
        return answer

    def _camera_account(self, device):
        account = self.settings.get(device["id"], "camera_account")
        if not isinstance(account, dict):
            raise DriverError("unsupported", "no camera account is given for this camera")
        return account["username"], account["password"]

    def stream_source(self, device, sub=False):
        """Where the camera's video is (RTSP, stream1; `sub`: stream2) and its camera account."""
        if not self._showing(device):
            raise DriverError("unsupported", "the camera is off or in privacy mode")
        username, password = self._camera_account(device)
        link = self.setup(self._own(device))
        url = link.stream_url(sub) if hasattr(link, "stream_url") else protocol.rtsp_url(device["ip"], sub)
        return {"url": url, "username": username, "password": password}

    def snapshot(self, device, width=None):
        """The camera's picture now (JPEG), cut from its video with PyAV (the SD stream for a small tile)."""
        source = self.stream_source(device, sub=bool(width) and width <= 640)
        try:
            data = frames.grab_jpeg(source["url"], source["username"], source["password"], width=width)
        except DriverError as error:
            if error.code == "auth_failed":
                self._account_problem[device["id"]] = True  # its settings ask for the camera account anew
            raise
        self._account_problem.pop(device["id"], None)
        return data, "image/jpeg"

    def event_pictures(self, device):
        return self.pictures.list(device["id"])

    def event_picture(self, device, picture_id):
        found = self.pictures.get(device["id"], picture_id)
        if found is None:
            raise DriverError("unsupported", "no such picture")
        return found

    def camera_account_status(self, device):
        """For the settings page: None when the device is no camera, else {"given", "problem"}."""
        view = self._views.get(device["id"]) or self._known.get(device["id"])
        if not view or view.get("kind") != "camera":
            return None
        return {"given": bool(self.settings.get(device["id"], "camera_account")),
                "problem": self._account_problem.get(device["id"], False)}

    def set_camera_account(self, device, username, password):
        """The camera account (Tapo app: Advanced settings -> Camera account) given: tried on its video first (where
        PyAV is), kept only when the camera takes it."""
        if not isinstance(username, str) or not isinstance(password, str) or not username.strip() or not password \
                or len(username) > 120 or len(password) > 120:
            raise DriverError("invalid_value", "a user name and a password are needed")
        link = self.setup(self._own(device))
        url = link.stream_url(False) if hasattr(link, "stream_url") else protocol.rtsp_url(device["ip"])
        if frames.available():
            frames.grab_jpeg(url, username.strip(), password, width=160)
        self.settings.set(device["id"], "camera_account", {"username": username.strip(), "password": password})
        self._account_problem.pop(device["id"], None)

    # ---- finding and adding ---------------------------------------------------------------------------------

    @staticmethod
    def scan_query(port):
        """The discovery broadcast of a port (the manifest's udp_scan "query": "driver")."""
        return protocol.tapo_discovery_query() if port == protocol.TAPO_DISCOVERY_PORT else protocol.kasa_discovery_query()

    def discover(self, match):
        hit = match.get("udp_scan") if isinstance(match, dict) else None
        if not isinstance(hit, dict):
            return None
        found = protocol.parse_discovery(hit.get("port"), hit.get("data"))
        if not found:
            return None
        entry = self.model_for(found["model"])
        return {"driver": self.id, "address": found["mac"], "ip": hit.get("ip"), "product": entry["name"],
                "model": entry["name"], "name": found.get("alias") or entry["name"]}

    def pair_step(self, step, data):
        """confirm_device: the device is read with the account given (else the ones that worked before, then the
        default ones): done with its record, or auth_failed (the UI asks for the TP-Link ID, then again)."""
        if step != "confirm_device":
            return PairStep("error", code="unsupported")
        if not isinstance(data, dict) or not isinstance(data.get("ip"), str):
            return PairStep("error", code="invalid_value")
        given = data.get("key") if isinstance(data.get("key"), str) and data["key"] else None
        if given is not None and protocol.account_from(given) is None:
            return PairStep("error", code="invalid_value")
        tries = [given] if given else list(self._accounts) + [""]
        refused = None
        for key in tries:
            link = self._link({"ip": data["ip"], "key": key or "", "address": data.get("address")})
            try:
                view = self._read(link)
            except DriverError as error:
                if error.code == "auth_failed":
                    refused = error
                    continue
                return PairStep("error", code=error.code)
            finally:
                link.close()
            used = getattr(link, "used_account", None)
            kept = key if key and used and tuple(used) == protocol.account_from(key) else ""
            self._remember(kept)
            entry = self.model_for(view.get("model"))
            return PairStep("done", data={"driver": self.id, "address": view.get("mac") or data.get("address"),
                                          "ip": data["ip"], "model": entry["name"], "key": kept})
        return PairStep("error", code=refused.code if refused else "auth_failed")

    def diagnostics(self, device):
        report = diagnostics.collect(self.id, device, self._links.get(device["id"]), self._views.get(device["id"]),
                                     self._components.get(device["id"]))
        report["model_entry"] = (self.model_for((self._views.get(device["id"]) or {}).get("model")) or {}).get("name")
        return report
