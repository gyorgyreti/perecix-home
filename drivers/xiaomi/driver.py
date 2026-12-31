"""Xiaomi (Mi Home) cameras: the capability layer.

- **The account**: the record's key is the Xiaomi account (`{"username", "password"}`, the Mi Home app's). The
  driver logs in once and keeps the login (its pass token, in the controller's data folder); Xiaomi may ask for a
  code by e-mail or SMS the first time: pairing answers `verify_code` and the add-device dialog asks for it.
- **The camera**: found in the account's device list (every region is asked; the camera's IP or its id tells which
  one), which gives its model, its id and its miIO token.
- **Settings** (night vision, the status light, the white light…) are MIoT properties (models.json: each
  capability's `driver` names its `prop` [siid, piid]): read and set on the home network (miIO), through the cloud
  when the camera does not answer there.
- **Events** (motion, a person…): the camera tells them only to Xiaomi's cloud. The driver reads Mi Home's own event
  list of the camera (no cloud plan needed) every EVENTS_EVERY s while it reads the camera: each lens's events are
  counted (the `event` capability, automations), the stream gateway is told with the event's own moment (a clip
  from just before it, though the cloud tells it seconds later) and a picture is kept.
- **Video** (camera.py): a MISS session per lens on the home network, with the keys the cloud gives for it (kept
  while the camera takes them). The stream gateway reads it (`stream_source` gives a reader), the pan/tilt steps
  and the speaker use the same session.
"""

import json
import os
import threading
import time

from drivers._core import camera as shared
from drivers._core.camera import camera_key
from drivers._core.catalog import default_catalog
from drivers._core.driver import Driver, PairStep
from drivers._core.errors import DriverError
from drivers._core.model import Channel, DeviceModel
from drivers._core.schema import capability_from
from drivers.xiaomi import diagnostics, protocol

LOCAL_EVERY = 5        # seconds between reads of the settings on the home network
CLOUD_EVERY = 60       # and through the cloud (it has limits)
KEYS_FOR = 6 * 3600    # seconds a session's keys are used before new ones are asked for
IDLE = 30              # seconds a video session stays open with nobody using it
LIST_EVERY = 300       # seconds between two searches of the account's device list for one camera
# A code Xiaomi sent or a captcha it showed is waited for this long: no new login meanwhile (it would send another
# code, or show another picture, while the user is typing the last one), unless the user gives it or a new password.
PENDING_FOR = 600
CARD_IN = (0, 2)       # memory card states whose sizes are real (normal, full)
PTZ_STEPS = 3          # steps of a full relative move (pan or tilt 1)
EVENTS_EVERY = 5       # seconds between two looks at the camera's event list (Mi Home's, in the cloud)
EVENTS_BACK = 300      # seconds of it asked for each time (an event comes into it 5-10 s after it began)
EVENT_PICTURE_GAP = 30  # seconds: an event's picture at most this often per lens
RECORDING = ("recording", "recording_trigger", "record_after")  # set once for the camera, whichever lens it is set on
RECORD_AFTER = 60      # seconds an event clip goes on after the last motion, unless set (the camera tells motion
                       # at most once per its alarm interval: 10 s would cut most of it off)
# The event an automation sees when the camera tells more at once ("motion" and "person"): the most telling one.
EVENT_RANK = ("person", "face", "vehicle", "animal", "cry", "intrusion", "motion")


class XiaomiDriver(Driver):
    FOLDER = os.path.dirname(os.path.abspath(__file__))

    def __init__(self, connection_factory=None, catalog=None, log=None, data_dir=None):
        """connection_factory(address) -> a link with request(message) and camera_address() (the mock's in
        tests); data_dir: where the controller keeps the login, the cameras' ids and its own camera settings."""
        super().__init__()
        self.catalog = catalog or default_catalog()
        self._factory = connection_factory
        self.log = log or (lambda *args: None)
        self.camera_streams = None   # the controller's stream gateway, when it has one
        self.settings = shared.SettingsStore(data_dir, "xiaomi-camera-settings.json")
        self.pictures = shared.EventPictures(data_dir)
        self.kept = shared.SettingsStore(data_dir, "xiaomi-cloud.json")   # logins and the cameras' ids
        self.data_dir = data_dir
        self._controller_id = None
        self._links = {}
        # username -> the check Xiaomi waits for: {"code": verify_code | captcha_needed, "state": what its answer
        # needs (the cookies), "password": its hash, "at": when}
        self._pending = {}
        self.hints = {}          # username -> what the user is shown with the error: {"sent_to"} or {"captcha"}
        # username -> how many times it was logged out of: a login that started before one is not kept (a read in
        # flight with the old key would log in again right after the logout)
        self._logouts = {}
        # usernames logged out of: no new login with the old key (a device's read that still has it) until the account
        # is given again (pair_step)
        self._logged_out = set()
        self._values = {}        # device id -> {"values": {(siid, piid): value}, "at", "cloud_at", "local"}
        self._sessions = {}      # (device id, lens) -> {"session", "users", "idle_at"}
        self._keys = {}          # device id -> (when, keys)
        # device id -> {"seen": [event ids], "at": when last asked, "lens": {lens: {"event", "count", "at", "pictured"}},
        # "failed": the last failure logged}
        self._events = {}
        self._listed = {}        # device id -> (when, key): the last search of the account's device list for it
        self._online_lists = {}  # (username, region) -> (when, {did: online}): the account's word on it (see _online)
        self._lock = threading.RLock()

    # ---- links --------------------------------------------------------------------------------------------------

    def _device_id(self):
        if self._controller_id is None:
            from drivers.xiaomi.connection import controller_id
            try:
                self._controller_id = controller_id(self.data_dir)
            except OSError:
                self._controller_id = controller_id(None)
        return self._controller_id

    def _link(self, address):
        if self._factory:
            return self._factory(address)
        from drivers.xiaomi.connection import XiaomiConnection
        return XiaomiConnection(address, device_id=self._device_id())

    def setup(self, device):
        with self._lock:
            link = self._links.get(device["id"])
            if link is None:
                link = self._links[device["id"]] = self._link(device.get("address") or device.get("ip") or "")
            return link

    def forget(self, device_id):
        with self._lock:
            link = self._links.pop(device_id, None)
            sessions = [key for key in self._sessions if key[0] == device_id]
            found = [self._sessions.pop(key)["session"] for key in sessions]
            self._values.pop(device_id, None)
            self._keys.pop(device_id, None)
            # Its account or address was just given: searched for at once, also when a read still under way with the
            # old one has just used up its turn (_may_list).
            self._listed.pop(device_id, None)
        for session in found:
            session.close()
        if link is not None:
            link.close()

    # ---- the account --------------------------------------------------------------------------------------------

    @staticmethod
    def account_of(key):
        """The record's key -> {"username", "password", "code"?} or None."""
        try:
            account = json.loads(key) if isinstance(key, str) and key else None
        except ValueError:
            return None
        if not isinstance(account, dict) or not isinstance(account.get("username"), str) \
                or not isinstance(account.get("password"), str) or not account["username"].strip():
            return None
        return {"username": account["username"].strip(), "password": account["password"],
                **{name: str(account[name]).strip()[:12] for name in ("code", "captcha") if account.get(name)}}

    @staticmethod
    def account_key(username, password):
        return json.dumps({"username": username, "password": password}, separators=(",", ":"))

    def _keep_session(self, name, logouts, value):
        """Keeps a login unless the account was logged out of since it started (DriverError auth_failed then)."""
        with self._lock:
            if self._logouts.get(name, 0) != logouts:
                raise DriverError("auth_failed", "the account was logged out of meanwhile")
            self.kept.set("account", name, value)

    def _session(self, link, account, stale=None):
        """The account's login: the kept one, or a new one (with the code when Xiaomi asked for one). `stale`: a login
        no longer taken; the new one takes its place in one step (another camera's read never finds the account
        without a login meanwhile)."""
        name = account["username"].lower()
        with self._lock:
            logouts, out = self._logouts.get(name, 0), name in self._logged_out
        kept = self.kept.get("account", name)
        if kept and kept.get("password") == protocol.password_hash(account["password"]) and kept["session"] != stale:
            return kept["session"]
        if out:
            raise DriverError("auth_failed", "the account was logged out of: given again in the settings")
        waiting = self._pending.get(name)
        if waiting and time.monotonic() - waiting["at"] > PENDING_FOR:
            self._pending.pop(name, None)
            waiting = None
        if waiting and waiting["password"] != protocol.password_hash(account["password"]):
            waiting = None  # another password logs in anew; what waits stays for the right one (a mistyped one)
        pending = waiting["state"] if waiting else {}
        if waiting and not account.get("captcha") and not account.get("code"):
            raise DriverError(waiting["code"], "Xiaomi still waits for the %s" % (
                "captcha" if waiting["code"] == "captcha_needed" else "code it sent"))
        message = {"username": account["username"], "password": account["password"]}
        if account.get("captcha") and pending.get("captcha_stage"):
            message.update(captcha=account["captcha"], pending=pending)
        elif account.get("code") and pending.get("flag"):
            message.update(code=account["code"], pending=pending)
        answer = link.request({"login": message})
        for kind, code in (("captcha", "captcha_needed"), ("verify", "verify_code")):
            if kind in answer:  # its picture / where the code went: to the add-device dialog or the settings
                self._pending[name] = {"code": code, "state": answer[kind]["pending"], "at": time.monotonic(),
                                       "password": protocol.password_hash(account["password"])}
                self.hints[name] = {"captcha": answer[kind]["image"]} if kind == "captcha" \
                    else {"sent_to": answer[kind].get("masked") or ""}
                raise DriverError(code, "Xiaomi asks for a captcha" if kind == "captcha" else
                                  "Xiaomi sent a code to %s" % (answer[kind].get("masked") or "the account"))
        self._pending.pop(name, None)
        self.hints.pop(name, None)
        self._keep_session(name, logouts, {"password": protocol.password_hash(account["password"]),
                                           "session": answer["session"]})
        return answer["session"]

    def forget_account(self, username, device_ids):
        with self._lock:
            self._logouts[username] = self._logouts.get(username, 0) + 1
            self._logged_out.add(username)
            self.kept.set("account", username, None)
        self._pending.pop(username, None)
        self.hints.pop(username, None)
        for device_id in device_ids:  # its token came from the account: found again at once after a new login
            self.kept.set("camera", device_id, None)
            self.forget(device_id)

    def _drop_session(self, account, stale):
        """Forgets a login no longer taken (not a newer one another read has just made)."""
        name = account["username"].lower()
        with self._lock:
            if (self.kept.get("account", name) or {}).get("session") == stale:
                self.kept.set("account", name, None)

    def _cloud(self, link, account, region, path, params, host=None):
        """One cloud call with the account's login (a new login once when the kept one is no longer taken);
        `host` "camera": the camera service (its event list)."""
        name = account["username"].lower()
        with self._lock:
            logouts = self._logouts.get(name, 0)
        session = self._session(link, account)
        extra = {"host": host} if host else {}
        try:
            return link.request({"cloud": path, "params": params, "session": session, "region": region, **extra})["result"]
        except DriverError as error:
            if error.code != "auth_failed":
                raise
        stale = session
        try:
            session = link.request({"token_login": stale})["session"]
        except DriverError:
            try:
                session = self._session(link, account, stale=stale)
            except DriverError:
                self._drop_session(account, stale)
                raise
        else:
            kept = self.kept.get("account", name)
            if kept:  # a renewed login kept (not one of an account logged out of meanwhile)
                self._keep_session(name, logouts, dict(kept, session=session))
        return link.request({"cloud": path, "params": params, "session": session, "region": region, **extra})["result"]

    def _online(self, link, account, info):
        """Whether the account's device list has the camera online (True / False), None when it cannot tell; the
        list of its region read at most every CLOUD_EVERY seconds (one for every camera of the account there)."""
        key = (account["username"].lower(), info.get("region"))
        with self._lock:
            listed = self._online_lists.get(key)
        if listed is None or time.monotonic() - listed[0] >= CLOUD_EVERY:
            try:
                page = self._cloud(link, account, info["region"], "/v2/home/device_list_page",
                                   {"get_split_device": True, "support_external": True, "limit": 200, "start_did": ""})
            except DriverError as error:
                if error.code in ("auth_failed", "verify_code", "captcha_needed"):
                    raise
                return None
            listed = (time.monotonic(), {item["did"]: item["online"] for item in protocol.devices_of(page)})
            with self._lock:
                self._online_lists[key] = listed
        return listed[1].get(str(info.get("did")))

    def _find(self, link, account, ip=None, did=None):
        """The camera in the account's device lists (every region): {"did", "model", "name", "ip", "token",
        "region"}, or None. By its device id when it is known (miIO's hello tells it), else by its IP address (an
        account with more homes may have the same address twice: the id first). "unsupported" when the device id is
        the account's but not a camera; the last error when no region answered."""
        by_ip, failed, other = None, [], None
        for region in protocol.REGIONS:
            try:
                devices, cameras, start = [], [], ""
                for _ in range(10):  # 200 devices a page: an account with more has more pages
                    page = self._cloud(link, account, region, "/v2/home/device_list_page",
                                       {"get_split_device": True, "support_external": True, "limit": 200,
                                        "start_did": start})
                    devices += protocol.listed(page)
                    cameras += protocol.devices_of(page)
                    start = (page or {}).get("max_did") if (page or {}).get("has_more") else None
                    if not start:
                        break
            except DriverError as error:
                if error.code in ("auth_failed", "verify_code", "captcha_needed"):
                    raise
                failed.append(error)
                self.log("xiaomi: the %s region's device list failed (%s: %s)" % (region, error.code, error))
                continue
            if devices:
                self.log("xiaomi: %s region: %d device(s); cameras: %s" % (region, len(devices), ", ".join(
                    "%s at %s" % (item["model"], item["ip"] or "?") for item in cameras) or "none"))
            for item in cameras:
                item["region"] = region
                if did and item["did"] == did:
                    return item
                if ip and item["ip"] == ip and by_ip is None:
                    by_ip = item
            other = other or next((item for item in devices if did and item["did"] == did), None)
        if other is not None:
            raise DriverError("unsupported", "this Xiaomi device (%s) is not a camera" % other["model"])
        if by_ip is None and len(failed) == len(protocol.REGIONS):
            raise failed[-1]
        return by_ip

    def _info(self, device):
        """What the driver knows of the camera: {"did", "model", "token", "region", "ip"} (kept; searched for in the
        account once when missing, and again when the camera is not where it was)."""
        known = self.kept.get("camera", device["id"])
        if known:
            return known
        account = self.account_of(device.get("key"))
        if account is None:
            raise DriverError("auth_failed", "the camera needs its Xiaomi account")
        if not self._may_list(device):
            raise DriverError("unreachable", "the camera was not found in the account a short while ago (searched "
                                             "again in %d minutes)" % (LIST_EVERY // 60))
        found = self._find(self.setup(device), account, ip=self._ip(device))
        if found is None:
            raise DriverError("unreachable", "the camera is not in the account's device list")
        self.kept.set("camera", device["id"], found)
        return found

    def _may_list(self, device):
        """Whether the account's device list may be read for this camera now (at most every LIST_EVERY seconds with the
        same account)."""
        with self._lock:
            searched, key = self._listed.get(device["id"], (-LIST_EVERY, None))
            if key == device.get("key") and time.monotonic() - searched < LIST_EVERY:
                return False
            self._listed[device["id"]] = (time.monotonic(), device.get("key"))
            return True

    def _relocated(self, device, info):
        """The camera did not answer where it was: the account's device list read again (by its id first) for a new
        address. The new {"did", ...} when it moved; None when it is where it was, when the list was read a short
        while ago or could not be read: what was known stays (it is offline, or the cloud is; not "not in the
        account")."""
        account = self.account_of(device.get("key"))
        if account is None or not self._may_list(device):
            return None
        try:
            found = self._find(self.setup(device), account, ip=self._ip(device), did=info.get("did"))
        except DriverError as error:
            if error.code in ("auth_failed", "verify_code", "captcha_needed"):
                raise
            self.log("xiaomi: %s did not answer; the account's device list could not be read (%s)" % (device["id"], error))
            return None
        if found is None or (found.get("ip"), found.get("did")) == (info.get("ip"), info.get("did")):
            return None
        self.log("xiaomi: %s found again in the account at %s" % (device["id"], found.get("ip") or "?"))
        self.kept.set("camera", device["id"], found)
        return found

    @staticmethod
    def _ip(device):
        return (device.get("ip") or device.get("address") or "").partition(":")[0]

    # ---- models -------------------------------------------------------------------------------------------------

    def model_for(self, device):
        """The models.json entry: by the record's product (or the Dev Tool's model), by the camera's MIoT model,
        else the last one (any other camera). A camera added as "other model" takes its own entry once the driver
        has one for its MIoT model (known from the account): no new adding after an update."""
        generic = self.models["models"][-1]
        if not isinstance(device, dict):
            return generic
        name = device.get("product") or device.get("model")
        found = next((model for model in self.models["models"]
                      if model["name"] == name or model["match"].get("miot_model") == name), generic)
        if found is generic and device.get("id"):
            miot = (self.kept.get("camera", device["id"]) or {}).get("model")
            found = next((model for model in self.models["models"] if miot and model["match"].get("miot_model") == miot),
                         generic)
        return found

    def _layout(self, model):
        """[(channel, label, [(raw capability, CapabilityInstance)])] of a model."""
        return [(channel["channel"], channel.get("label"),
                 [(raw, capability_from(raw, "models.json")) for raw in channel["capabilities"]])
                for channel in model["channels"]]

    def _props(self, model):
        """Every MIoT property a model's capabilities read: [(siid, piid)]."""
        wanted = []
        for _, _, items in self._layout(model):
            for raw, _ in items:
                driver = raw.get("driver") or {}
                for name in ("prop", "on", "motion_detection", "brightness", "card"):
                    if isinstance(driver.get(name), list) and tuple(driver[name]) not in wanted:
                        wanted.append(tuple(driver[name]))
        return wanted

    @staticmethod
    def _lens(raw):
        return (raw.get("driver") or {}).get("lens", 1)

    # ---- reading ------------------------------------------------------------------------------------------------

    def _read_values(self, device, model, info):
        wanted = self._props(model)
        cache = self._values.setdefault(device["id"], {"values": {}, "at": 0.0, "cloud_at": 0.0, "local": True})
        if not wanted:
            return cache["values"]
        now = time.monotonic()
        simulated = self._factory is not None
        if not simulated and now - cache["at"] < (LOCAL_EVERY if cache["local"] else CLOUD_EVERY):
            return cache["values"]
        link = self.setup(device)
        params = [{"did": info["did"], "siid": siid, "piid": piid} for siid, piid in wanted]
        try:
            result = link.request({"miio": "get_properties", "params": params, "token": info["token"],
                                   "did": info["did"]})["result"]
            cache["local"] = True
        except DriverError as error:
            if error.code not in ("timeout", "unreachable", "protocol_error"):
                raise
            account = self.account_of(device.get("key"))
            if account is None:
                raise
            # The cloud answers a camera's last values even when it is unplugged: its account's device list tells
            # whether it is online (asked at most every CLOUD_EVERY per region).
            if self._online(link, account, info) is False:
                raise DriverError("unreachable", "the camera is offline (its Xiaomi account lists it so)")
            result = self._cloud(link, account, info["region"], "/miotspec/prop/get",
                                 protocol.prop_get(info["did"], wanted))
            cache["local"] = False
        cache["values"].update(protocol.values_of(result))
        cache["at"] = now
        return cache["values"]

    def read_state(self, device):
        model = self.model_for(device)
        problem = None
        values = {}
        try:
            info = self._info(device)
            values = self._read_values(device, model, info)
            self._read_events(device, model, info)
        except DriverError as error:
            problem = error.code
        result = self._build(device, model, values)
        if problem is not None:
            result.online, result.problem = False, problem
        return result

    def _read_events(self, device, model, info):
        """The camera's new events in Mi Home's event list (every EVENTS_EVERY s; the first look only notes what is
        there): each counted on its lens, the stream gateway told, a picture kept. Its own failure is logged once
        and leaves the camera's state alone (the cloud's event list is not the camera)."""
        if not any(item.type == "event" for _, _, items in self._layout(model) for _, item in items):
            return
        account = self.account_of(device.get("key"))
        state = self._events.setdefault(device["id"], {"seen": None, "at": 0.0, "lens": {}, "failed": None})
        now = time.monotonic()
        if account is None or (self._factory is None and now - state["at"] < EVENTS_EVERY):
            return
        state["at"] = now
        wall = time.time()
        try:
            data = self._cloud(self.setup(device), account, info["region"], protocol.EVENT_LIST,
                               protocol.event_list_params(info["did"], info["model"], info["region"], wall - EVENTS_BACK,
                                                          wall + 60), host="camera")
        except DriverError as error:
            if state["failed"] != error.code:
                self.log("xiaomi %s: the event list: %s" % (device["id"], error))
            state["failed"] = error.code
            return
        state["failed"] = None
        first = state["seen"] is None
        seen = state["seen"] or []
        for event in reversed(protocol.camera_events(data)):  # oldest first
            if event["id"] in seen:
                continue
            seen.append(event["id"])
            if not first:
                self._event(device, state, event)
        state["seen"] = seen[-200:]

    def _event(self, device, state, event):
        lens = event["lens"]
        name = next((rank for rank in EVENT_RANK if rank in event["events"]), event["events"][0])
        kept = state["lens"].setdefault(lens, {"event": None, "count": 0, "at": None, "pictured": 0.0})
        kept.update(event=name, count=kept["count"] + 1, at=event["at"])
        if self.camera_streams is None:
            return
        # A motion seen by one lens is the camera's: every lens showing a picture starts its clip (the owner: what
        # happens beside the one that saw it is wanted too).
        for other in self._camera_channels(device):
            if other != lens and self._showing(device, other):
                self.camera_streams.event(camera_key(device["id"], other), ",".join(event["events"]), at=event["at"])
        if not self._showing(device, lens):
            return
        key = camera_key(device["id"], lens)
        clip = self.camera_streams.event(key, ",".join(event["events"]), at=event["at"])
        # A picture now and then (EVENT_PICTURE_GAP), and one of every new clip (its picture plays it).
        if time.time() - kept["pictured"] >= EVENT_PICTURE_GAP or clip and clip != kept.get("clip"):
            kept["pictured"], kept["clip"] = time.time(), clip or kept.get("clip")

            def picture():
                try:
                    self.pictures.add(device["id"], name, self.snapshot(device, channel=lens)[0], event["at"])
                except DriverError:
                    pass
            threading.Thread(target=picture, daemon=True, name="xiaomi-event-picture").start()

    def _camera_state(self, device, raw, values, channel):
        driver = raw.get("driver") or {}
        lens = self._lens(raw)
        key = camera_key(device["id"], channel)
        streaming = self.camera_streams is not None
        # On or off is the camera's (a lens is not switched alone): its switch, wherever the model has it.
        switch = self._camera_switch(device)
        on = values.get(tuple(switch)) if switch else None
        settings = lambda name, default: self.settings.get(key, name, default)  # noqa: E731
        # What the controller records is the camera's, not a lens's: every lens records alike (RECORDING).
        recording = lambda name, default: self.settings.get(device["id"], name, default)  # noqa: E731
        # A further lens of a camera that has its switch elsewhere: switched with the camera, not here.
        supported = ["on_off", "privacy"] if not switch or driver.get("on") else ["privacy"]
        if streaming:
            supported[1:1] = ["snapshot", "stream", "record"] + (["talk"] if lens == 1 else [])
        if driver.get("motion_detection"):
            supported.append("motion_detection")
        motion = values.get(tuple(driver["motion_detection"])) if driver.get("motion_detection") else None
        events = next((item.get("events") or [] for _, _, items in self._layout(self.model_for(device))
                       for item, _ in items if item["type"] == "event" and self._lens(item) == lens), [])
        told = ((self._events.get(device["id"]) or {}).get("lens") or {}).get(lens) or {}
        if streaming and events and hasattr(self.camera_streams, "set_lookback") \
                and key not in getattr(self.camera_streams, "lookbacks", {}):
            self.camera_streams.set_lookback(key)  # its events come from the cloud, seconds late
        return {"supported": supported, "streams": {"main": "H.265"}, "mode": "video", "events": list(events)}, {
            "on": bool(on) if on is not None else self.settings.get(device["id"], "on", True),
            "privacy": settings("privacy", False),
            "state": self.camera_streams.status(key) if streaming else "idle",
            # Preloading is the camera's: every lens's live video starts at once, or none.
            "preload": recording("preload", self.settings.get(key, "preload", False)),
            "motion_detection": bool(motion) if motion is not None else None,
            "recording": recording("recording", "off") if streaming else None,
            "recording_trigger": recording("recording_trigger", "any") if streaming and events else None,
            # A minute after the last motion: the camera tells a motion at most once per its alarm interval (minutes).
            "record_after": recording("record_after", RECORD_AFTER) if streaming else None,
            "last_event_at": told.get("at"), "rotation": settings("rotation", "0"), "mirror": settings("mirror", False)}

    def _build(self, device, model, values):
        names = device.get("channel_names") or {}
        channels = []
        for index, label, items in self._layout(model):
            built = []
            for raw, item in items:
                driver = raw.get("driver") or {}
                if item.type == "camera":
                    options, state = self._camera_state(device, raw, values, index)
                    item.options.update(options)
                    item.state = state
                elif item.type == "event":
                    told = ((self._events.get(device["id"]) or {}).get("lens") or {}).get(self._lens(raw)) or {}
                    item.state = {"event": told.get("event"), "count": told.get("count", 0), "at": told.get("at")}
                elif item.type == "ptz":
                    # The ways it turns: both, unless the model says one ("axes": ["pan"] in models.json).
                    item.options.update(supported=["relative"] + list(driver.get("axes") or ["pan", "tilt"]),
                                        presets=[], preset_titles={})
                    item.state = {"preset": None, "pan": None, "tilt": None, "zoom": None, "patrol": None,
                                  "tracking": None}
                elif item.type == "light":
                    on = values.get(tuple(driver["on"]))
                    item.state = {"on": bool(on) if on is not None else False, "color_mode": "brightness",
                                  "brightness": values.get(tuple(driver["brightness"]))}
                elif item.type == "button":
                    card = values.get(tuple(driver["card"])) if driver.get("card") else None
                    item.state = {"available": card in CARD_IN if driver.get("card") and card is not None else None}
                elif item.type in ("binary", "enum", "number", "text"):
                    raw_value = values.get(tuple(driver["prop"]))
                    if driver.get("card") and values.get(tuple(driver["card"])) not in CARD_IN:
                        raw_value = None  # no card (or not usable): its sizes mean nothing (a 026c02 says 2304)
                    item.state = {"value": self._value(driver, raw_value)}
                built.append(item)
            channels.append(Channel(index, built, name=names.get(str(index)), label=label))
        return DeviceModel(device["id"], self.id, channels, model=model["name"], online=True)

    @staticmethod
    def _value(driver, raw):
        if raw is None:
            return None
        if "map" in driver:
            return next((name for name, value in driver["map"].items() if value == raw), None)
        if "true" in driver:
            return raw == driver["true"]
        if "scale" in driver:  # a memory card's KB as GB
            return round(raw / driver["scale"], 1) if isinstance(raw, (int, float)) else None
        if driver.get("time"):  # the camera's "HH:MM:SS" as "HH:MM"
            return raw[:5] if isinstance(raw, str) and len(raw) >= 5 else None
        return raw

    @staticmethod
    def _raw(driver, value):
        if "map" in driver:
            return driver["map"][value]
        if "true" in driver:
            return driver["true"] if value else driver["false"]
        if driver.get("time"):
            return value + ":00"
        return value

    # ---- commands -----------------------------------------------------------------------------------------------

    def _find_capability(self, model, address):
        for index, _, items in self._layout(model):
            for raw, item in items:
                if index == address.channel and item.type == address.capability and item.instance == address.instance:
                    return raw, item
        raise DriverError("unsupported", "no such capability")

    def _set(self, device, writes):
        """Sets MIoT properties [(siid, piid, value)]: on the home network, else through the cloud."""
        info = self._info(device)
        link = self.setup(device)
        params = [{"did": info["did"], "siid": siid, "piid": piid, "value": value} for siid, piid, value in writes]
        try:
            result = link.request({"miio": "set_properties", "params": params, "token": info["token"],
                                   "did": info["did"]})["result"]
        except DriverError as error:
            if error.code not in ("timeout", "unreachable", "protocol_error"):
                raise
            account = self.account_of(device.get("key"))
            result = self._cloud(link, account, info["region"], "/miotspec/prop/set", {"params": params})
        failed = [item for item in result or [] if isinstance(item, dict) and item.get("code", 0) != 0]
        if failed:
            raise DriverError("invalid_value", "the camera refused the setting (%s)" % failed[0].get("code"))
        cache = self._values.setdefault(device["id"], {"values": {}, "at": 0.0, "cloud_at": 0.0, "local": True})
        for siid, piid, value in writes:
            cache["values"][(siid, piid)] = value

    def _action(self, device, siid, aiid):
        """Runs a MIoT action (format or eject the card, restart): on the home network, else through the cloud."""
        info = self._info(device)
        link = self.setup(device)
        params = {"did": info["did"], "siid": siid, "aiid": aiid, "in": []}
        try:
            result = link.request({"miio": "action", "params": params, "token": info["token"],
                                   "did": info["did"]})["result"]
        except DriverError as error:
            if error.code not in ("timeout", "unreachable", "protocol_error"):
                raise
            account = self.account_of(device.get("key"))
            if account is None:
                raise
            result = self._cloud(link, account, info["region"], "/miotspec/action", protocol.action(info["did"], siid, aiid))
        if isinstance(result, dict) and result.get("code", 0) != 0:
            raise DriverError("invalid_value", "the camera refused the action (%s)" % result.get("code"))
        self._values.get(device["id"], {})["at"] = 0.0  # its state changes: read it again at once

    def execute(self, device, address, command):
        model = self.model_for(device)
        raw, item = self._find_capability(model, address)
        driver = raw.get("driver") or {}
        if item.type == "camera":
            self._camera_command(device, raw, address.channel, command)
        elif item.type == "ptz":
            self._ptz(device, self._lens(raw), command)
        elif item.type == "light":
            values = self.catalog.check_set(item, command.get("set") or {})
            writes = []
            if "on" in values:
                writes.append((*driver["on"], bool(values["on"])))
            if "brightness" in values:
                writes.append((*driver["brightness"], int(values["brightness"])))
            if writes:
                self._set(device, writes)
        elif item.type in ("binary", "enum", "number", "text"):
            value = self.catalog.check_set(item, command.get("set") or {})["value"]
            self._set(device, [(*driver["prop"], self._raw(driver, value if item.type != "number" else int(value)))])
        elif item.type == "button" and command.get("action") == "press" and driver.get("action"):
            self._action(device, *driver["action"])
        else:
            raise DriverError("unsupported", "%s cannot be set" % item.type)
        return self.read_state(device)

    def _camera_command(self, device, raw, channel, command):
        driver = raw.get("driver") or {}
        key = camera_key(device["id"], channel)
        if "set" in command:
            switch = self._camera_switch(device)
            for name, value in command["set"].items():
                if name == "on" and switch:  # the camera's (every lens's)
                    self._set(device, [(*switch, bool(value))])
                elif name == "motion_detection" and driver.get("motion_detection"):
                    self._set(device, [(*driver["motion_detection"], bool(value))])
                elif name in ("on", "preload"):  # the camera's, kept at its first lens's key
                    self.settings.set(device["id"], name, value)
                elif name in ("privacy", "rotation", "mirror"):
                    self.settings.set(key, name, value)
                elif name in RECORDING and self.camera_streams is not None and value is not None:
                    self.settings.set(device["id"], name, value)   # every lens's; the controller follows it (set_mode)
                else:
                    raise DriverError("unsupported", "camera.%s cannot be set on this camera" % name)
            if "preload" in command["set"] and self.camera_streams is not None:
                for lens in self._camera_channels(device):
                    self.camera_streams.preload(camera_key(device["id"], lens),
                                                bool(command["set"]["preload"]) and self._showing(device, lens))
        elif command.get("action") == "snapshot":
            data, _ = self.snapshot(device, channel=channel)
            self.pictures.add(device["id"], "snapshot", data)
        elif command.get("action") == "record":
            if self.camera_streams is None or not self._showing(device, channel):
                raise DriverError("unsupported", "the camera is off, or there is no stream gateway here")
            self.camera_streams.record(key, command["args"]["duration"], command["args"]["lookback"])
        else:
            raise DriverError("unsupported", "camera.%s is not supported" % command.get("action"))

    def _ptz(self, device, lens, command):
        action, args = command.get("action"), command.get("args") or {}
        if action == "stop":
            return
        if action != "move" or args.get("mode") != "relative":
            raise DriverError("unsupported", "the camera moves in steps only")
        steps = []
        for amount, positive, negative in ((args.get("pan") or 0, "right", "left"), (args.get("tilt") or 0, "up", "down")):
            if amount:
                steps += [positive if amount > 0 else negative] * max(1, min(PTZ_STEPS, round(abs(amount) * PTZ_STEPS)))
        if not steps:
            return
        motor_step = getattr(self.setup(device), "motor_step", None) if self._factory else None
        if motor_step is not None:
            for direction in steps:
                motor_step(protocol.MOTOR_STEPS[direction])
            return
        session = self._acquire(device, lens, "ptz")
        try:
            for index, direction in enumerate(steps):
                if index:
                    time.sleep(0.4)
                session.motor(direction)
        finally:
            self._release(device["id"], lens, session, "ptz")

    # ---- video sessions -----------------------------------------------------------------------------------------

    def _showing(self, device, channel=1):
        """Whether the camera on the channel shows a picture: the camera on (its switch's last value, else the kept
        one), the lens not in privacy."""
        key = camera_key(device["id"], channel)
        switch = self._camera_switch(device)
        on = ((self._values.get(device["id"]) or {}).get("values") or {}).get(tuple(switch)) if switch else None
        if on is None:
            on = self.settings.get(device["id"], "on", True)
        return bool(on) and not self.settings.get(key, "privacy", False)

    def _camera_switch(self, device):
        """The camera's on/off property [siid, piid] (at its first lens in models.json), or None."""
        return next(((raw.get("driver") or {})["on"] for _, _, items in self._layout(self.model_for(device))
                     for raw, item in items if item.type == "camera" and (raw.get("driver") or {}).get("on")), None)

    def _session_keys(self, device, info, fresh=False):
        with self._lock:
            kept = self._keys.get(device["id"])
        if kept and not fresh and time.time() - kept[0] < KEYS_FOR:
            return kept[1]
        account = self.account_of(device.get("key"))
        if account is None:
            raise DriverError("auth_failed", "the camera needs its Xiaomi account")
        public, private = protocol.new_keys()
        answer = protocol.vendor_of(self._cloud(self.setup(device), account, info["region"], "/v2/device/miss_get_vendor",
                                                protocol.vendor_request(info["did"], public)))
        if answer["vendor"] != "cs2":
            raise DriverError("unsupported", "this camera talks %s, not CS2 (not supported yet)" % answer["vendor"])
        keys = {"app_public": public, "app_private": private, "device_public": answer["device_public"],
                "sign": answer["sign"]}
        with self._lock:
            self._keys[device["id"]] = (time.time(), keys)
        return keys

    def _open_session(self, device, lens):
        from drivers.xiaomi.camera import MissSession
        info = self._info(device)
        link = self.setup(device)
        host, port = link.camera_address() if hasattr(link, "camera_address") else (info["ip"], protocol.CS2_PORT)
        if not self._factory and info.get("ip") and info["ip"] != host:
            host = info["ip"]
        if ".cateye." in (info.get("model") or ""):  # a doorbell sleeps: woken through the cloud first
            try:
                self._cloud(link, self.account_of(device.get("key")), info["region"], "/home/rpc/%s" % info["did"],
                            {"id": 1, "method": "wakeup", "params": {"video": "1"}})
            except DriverError as error:
                self.log("xiaomi: waking %s failed (%s)" % (info["did"], error))
        for attempt in (False, True):
            keys = self._session_keys(device, info, fresh=attempt)
            session = MissSession(host, port, keys, info["model"], log=self.log)
            try:
                session.open()
            except DriverError as error:
                if error.code == "auth_failed" and not attempt:
                    continue   # the kept keys are no longer taken: new ones
                if error.code in ("timeout", "unreachable") and not attempt:
                    moved = self._relocated(device, info)   # it may have a new IP address
                    if moved is None:
                        raise
                    info = moved
                    host = info["ip"] if not self._factory else host
                    continue
                raise
            session.start(lens)
            return session
        raise DriverError("unreachable", "the camera's video could not be opened")

    def _acquire(self, device, lens, who="stream"):
        """The lens's open session (opened now when there is none), used once more. `who` (stream, picture, talk,
        ptz): what uses it, counted for the diagnostics (a session nobody gives back stays open)."""
        with self._lock:
            entry = self._sessions.get((device["id"], lens))
            if entry is not None and not entry["session"].running:
                self._sessions.pop((device["id"], lens), None)
                entry = None
            if entry is not None:
                entry["users"] += 1
                entry["holders"][who] = entry["holders"].get(who, 0) + 1
                return entry["session"]
        session = self._open_session(device, lens)
        with self._lock:
            entry = self._sessions.get((device["id"], lens))
            if entry is not None and entry["session"].running:  # opened by another meanwhile
                entry["users"] += 1
                entry["holders"][who] = entry["holders"].get(who, 0) + 1
                spare, session = session, entry["session"]
            else:
                self._sessions[(device["id"], lens)] = {"session": session, "users": 1, "idle_at": None, "holders": {who: 1}}
                spare = None
        if spare is not None:
            spare.close()
        return session

    def _release(self, device_id, lens, session, who="stream"):
        with self._lock:
            entry = self._sessions.get((device_id, lens))
            if entry is None or entry["session"] is not session:
                session.close()
                return
            entry["users"] -= 1
            entry["holders"][who] = entry["holders"].get(who, 0) - 1
            if entry["users"] > 0:
                return
            entry["idle_at"] = time.monotonic()
        timer = threading.Timer(IDLE, self._close_idle, args=(device_id, lens, session))
        timer.daemon = True
        timer.start()

    def _close_idle(self, device_id, lens, session):
        with self._lock:
            entry = self._sessions.get((device_id, lens))
            if entry is None or entry["session"] is not session or entry["users"] > 0 \
                    or time.monotonic() - (entry["idle_at"] or 0) < IDLE - 0.5:
                return
            self._sessions.pop((device_id, lens), None)
        session.close()

    def _camera_channels(self, device):
        """The channels of the device's lenses (1, and 2 for a camera with two)."""
        return [index for index, _, items in self._layout(self.model_for(device)) for _, item in items if item.type == "camera"]

    def _lens_of(self, device, channel):
        for index, _, items in self._layout(self.model_for(device)):
            for raw, item in items:
                if item.type == "camera" and index == channel:
                    return self._lens(raw)
        raise DriverError("unsupported", "no camera on channel %s" % channel)

    def stream_source(self, device, channel=1):
        """The stream gateway reads the lens with the driver's own reader (MISS), and talks to its speaker."""
        lens = self._lens_of(device, channel)
        if not self._showing(device, channel):
            raise DriverError("unsupported", "the camera is off or in privacy mode")
        from drivers.xiaomi.camera import MissReader
        device = dict(device)

        def reader(on_frame):
            return MissReader(lambda: self._acquire(device, lens), lens, on_frame,
                              release=lambda session: self._release(device["id"], lens, session))
        return {"reader": reader, "talker": lambda: Talker(self, device, lens)}

    def snapshot(self, device, width=None, channel=1):
        """A picture of the lens now: from its video being read, else from a short look at it (JPEG)."""
        from drivers._core import frames
        lens = self._lens_of(device, channel)
        if not self._showing(device, channel):
            raise DriverError("unsupported", "the camera is off or in privacy mode")
        found = self.camera_streams.keyframe(camera_key(device["id"], channel)) if self.camera_streams else None
        if found is None:
            from drivers.xiaomi.camera import MissReader
            picture = {}
            done = threading.Event()

            def frame(nals, _):
                if not done.is_set() and protocol.key_frame(protocol.CODEC_H265 if reader.codec == "H265"
                                                             else protocol.CODEC_H264, nals):
                    picture["nals"] = nals
                    done.set()
            reader = MissReader(lambda: self._acquire(device, lens, "picture"), lens, frame,
                                release=lambda session: self._release(device["id"], lens, session, "picture"))
            reader.open()
            thread = threading.Thread(target=self._run_quietly, args=(reader,), daemon=True)
            thread.start()
            got = done.wait(8)
            reader.stop()
            if not got:
                raise DriverError("timeout", "the camera sent no whole picture")
            parameters = [nal for nal in reader.parameters]
            found = (reader.codec, parameters + [nal for nal in picture["nals"] if nal not in parameters])
        return frames.jpeg_from_nals(found[0], found[1], width), "image/jpeg"

    @staticmethod
    def _run_quietly(reader):
        try:
            reader.run()
        except DriverError:
            pass

    def event_pictures(self, device):
        return self.pictures.list(device["id"])

    def event_picture(self, device, picture_id):
        found = self.pictures.get(device["id"], picture_id)
        if found is None:
            raise DriverError("unsupported", "no such picture")
        return found

    # ---- adding -------------------------------------------------------------------------------------------------

    @staticmethod
    def scan_query(port):
        """miIO's hello: every Xiaomi device on the network answers it with its id."""
        return protocol.HELLO

    def discover(self, match):
        hit = match.get("udp_scan") if isinstance(match, dict) else None
        if not isinstance(hit, dict) or not protocol.is_hello_answer(hit.get("data") or b""):
            return None
        # No name: "hello" does not tell which device it is, and a placeholder in the name field ends up in the
        # name the user gives ("Xiaomi device Garage").
        return {"driver": self.id, "address": hit.get("ip"), "ip": hit.get("ip"), "product": "Xiaomi device",
                "name": None}

    def pair_step(self, step, data):
        """confirm_device: the camera is looked up in the Xiaomi account given (the code Xiaomi sent, when it asked
        for one, comes with it): done with its model and the account as its key; auth_failed until the account is
        given; verify_code when Xiaomi sent a code."""
        if step != "confirm_device":
            return PairStep("error", code="unsupported")
        if not isinstance(data, dict) or not isinstance(data.get("address"), str):
            return PairStep("error", code="invalid_value")
        account = self.account_of(data.get("key"))
        if account is None:
            return PairStep("error", code="auth_failed")
        with self._lock:
            self._logged_out.discard(account["username"].lower())  # given (again) by the user
        address = data["address"].strip()
        link = self._link(address)
        try:
            try:  # what answers there: its device id (a camera, or another Xiaomi device at that address)
                did = link.request({"hello": True}).get("did")
            except DriverError:
                did = None  # it does not answer miIO (e.g. a battery camera asleep): by its address alone
            found = self._find(link, account, ip=(data.get("ip") or address).partition(":")[0], did=did)
        except DriverError as error:
            hint = self.hints.get(account["username"].lower()) if error.code in ("verify_code", "captcha_needed") else None
            return PairStep("error", code=error.code, data={"hint": hint} if hint else {})
        finally:
            link.close()
        if found is None:
            return PairStep("error", code="not_in_account")
        model = self.model_for({"model": found["model"]})
        return PairStep("done", data={"driver": self.id, "address": address, "model": model["name"],
                                      "key": self.account_key(account["username"], account["password"]),
                                      "name": found.get("name") or model["name"]})

    def diagnostics(self, device):
        with self._lock:
            sessions = {lens: entry["session"].transport for (device_id, lens), entry in self._sessions.items()
                        if device_id == device["id"]}
            users = {str(lens): {"users": entry["users"], "holders": {who: n for who, n in entry["holders"].items() if n},
                                 "idle_for": round(time.monotonic() - entry["idle_at"], 1) if entry["idle_at"] else None}
                     for (device_id, lens), entry in self._sessions.items() if device_id == device["id"]}
        info = self.kept.get("camera", device["id"])
        found = diagnostics.collect(self.id, device, info, self._values.get(device["id"]), sessions,
                                    firmware=self._firmware(device, info))
        found["video_session_users"] = users  # who keeps each lens's session (one nobody gives back stays open)
        return found

    def _firmware(self, device, info):
        """The camera's firmware (miIO.info on the home network; its MIoT device information answers -4003)."""
        if not info:
            return None
        try:
            answer = self.setup(device).request({"miio": "miIO.info", "params": [], "token": info["token"],
                                                 "did": info["did"]})["result"]
        except (DriverError, KeyError, TypeError):
            return None
        return answer.get("fw_ver") if isinstance(answer, dict) else None


class Talker:
    """The camera's speaker for the stream gateway (rtsp.Talker's shape): mu-law at 8 kHz from the browser, sent as
    the sound the camera itself sends (A-law, or Opus)."""

    def __init__(self, driver, device, lens):
        self.driver, self.device, self.lens = driver, device, lens
        self.session = None
        self.sent = 0
        self.codec = None
        self.encoder = None
        self.pending = b""
        self.flags, self.rate, self.last = 0, 8000, 0  # the camera's own sound's flags and rate (A-law, mu-law)

    def open(self):
        self.session = self.driver._acquire(self.device, self.lens, "talk")
        own = protocol.SPEAKER_CODECS.get(self.session.model)
        if own == "PCM":
            self.codec = protocol.CODEC_PCM
        elif own == "OPUS":
            self.codec = protocol.CODEC_OPUS
        else:  # the sound the camera sends itself (it comes with the video; a moment for its first piece)
            deadline = time.monotonic() + 2.0
            while getattr(self.session, "audio_codec", None) is None and time.monotonic() < deadline:
                time.sleep(0.05)
            self.codec = getattr(self.session, "audio_codec", None) or protocol.CODEC_PCMA
            if self.codec in (protocol.CODEC_PCMA, protocol.CODEC_PCMU):  # at its own rate (a 026c02: 16 kHz)
                self.flags = getattr(self.session, "audio_flags", 0) or 0
                self.rate = protocol.sample_rate(self.flags)
        answer = self.session.speaker_start()
        self.driver.log("xiaomi: %s speaker open: %s, %s" % (self.session.model, protocol.AUDIO_CODECS.get(self.codec, self.codec),
                                                         "answered %r" % (answer,) if answer is not None else "no answer"))
        return True

    def send(self, mulaw):
        """Sound in the camera's codec, in 40 ms pieces (Opus: packets of 40 ms, see sound.OpusEncoder)."""
        from drivers.xiaomi import sound
        if self.codec == protocol.CODEC_OPUS:
            if self.encoder is None:
                self.encoder = sound.OpusEncoder()
            for packet in self.encoder.encode(sound.mulaw_to_pcm(mulaw)):
                self.session.speaker(protocol.CODEC_OPUS, packet)
        elif self.rate == 16000:  # a 16 kHz camera: the browser's 8 kHz doubled, in its codec, 40 ms (640 bytes) a piece
            pcm, self.last = sound.doubled(sound.mulaw_to_pcm(mulaw), self.last)
            self.pending += sound.pcm_to_g711(pcm, protocol.AUDIO_CODECS[self.codec])
            while len(self.pending) >= 640:
                piece, self.pending = self.pending[:640], self.pending[640:]
                self.session.speaker(self.codec, piece, self.flags)
        else:
            pcm = self.codec == protocol.CODEC_PCM
            self.pending += sound.mulaw_to_pcm(mulaw) if pcm else \
                mulaw if self.codec == protocol.CODEC_PCMU else sound.mulaw_to_alaw(mulaw)
            size = 640 if pcm else 320  # 40 ms at 8 kHz: 16-bit samples, or A-law / mu-law bytes
            while len(self.pending) >= size:
                piece, self.pending = self.pending[:size], self.pending[size:]
                self.session.speaker(self.codec, piece, self.flags)
        self.sent += len(mulaw)

    def end(self):
        if self.session is not None:
            try:
                self.session.speaker_stop()
            except DriverError:
                pass
        self.close()

    def close(self):
        session, self.session = self.session, None
        if session is not None:
            self.driver._release(self.device["id"], self.lens, session, "talk")
