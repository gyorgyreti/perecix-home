"""ONVIF cameras: the capability layer (docs/driver-standard.md, the cameras' starting feature set, v1).

One channel: the `camera` capability (switched on, privacy mode, motion detection, its streams; the picture is asked
for by the controller through snapshot()), the camera's events (`event`), its pan/tilt/zoom with presets (`ptz`)
when it has them, its infrared light and wiper when its PTZ node offers them, and buttons to restart it and to set
its clock. Switching off, privacy mode and motion detection are kept by the controller (ONVIF has no common command
for them): the picture is then not given and the events are left out, as the user chose.
"""

import os
import threading
import time

from drivers._core import camera as shared
from drivers._core.catalog import default_catalog
from drivers._core.driver import Driver, PairStep
from drivers._core.errors import DriverError
from drivers._core.model import CapabilityInstance, Channel, DeviceModel
from drivers.onvif import diagnostics, protocol

DESCRIBE_SECONDS = 600      # profiles, services and the snapshot address are asked again after this long
PRESETS_SECONDS = 60
SUBSCRIPTION = "PT10M"      # a pull point lasts this long; renewed before it ends
SUBSCRIPTION_SECONDS = 600
LONG_PULL = 50              # seconds a PullMessages waits for news on the listener thread (the camera answers at once)
LISTEN_RETRY = (5, 15, 30)  # seconds before the listener tries again after a failure, growing
EVENT_PICTURE_GAP = 10      # seconds: one event picture per kind at most this often
NEAR = 0.02                 # the camera is "at a preset" within this much of its position
DETECTIONS = {"motion", "person", "vehicle", "animal", "package", "face", "license_plate", "line_cross", "intrusion",
              "loitering", "object_left", "object_removed", "sound", "cry", "glass_break", "bark", "speak"}
BASE_EVENTS = ["motion"]
MAX_RELAYS = 4
# The camera's own state (ONVIF-28), shown among its diagnostics when it reports the topic: (key, label).
MOMENT_LABELS = (("last_reboot", "Last restart"), ("last_reset", "Last factory reset"),
                 ("last_clock_sync", "Last clock synchronisation"), ("last_backup", "Last backup"))
BUTTONS = (("reboot", "Restart"), ("set_time", "Set the clock"), ("wiper", "Wiper"))
H265_NOTE = ("The camera sends H.265: its live video plays where the browser decodes H.265 (Safari; Chrome and Edge on "
             "most computers), elsewhere a picture each second. An H.264 stream set in its own app plays everywhere.")


class OnvifDriver(Driver):
    FOLDER = os.path.dirname(os.path.abspath(__file__))

    def __init__(self, connection_factory=None, catalog=None, log=None, data_dir=None):
        """connection_factory(target) -> a link with request(service, body, to) and fetch(url)
        (target: {"ip", "key"}); data_dir: where the controller keeps its own settings and the event pictures."""
        super().__init__()
        self.catalog = catalog or default_catalog()
        self._factory = connection_factory
        self.log = log or (lambda *args: None)
        self.on_update = None
        self.camera_streams = None  # the controller's stream gateway (drivers/_core/streams.py), when it has one
        self.settings = shared.SettingsStore(data_dir)
        self.pictures = shared.EventPictures(data_dir)
        self._links = {}
        self._described = {}    # device id -> (when, description)
        self._events = {}       # device id -> {"pull", "until", "event", "count", "at", "last": {event: when}}
        self._listeners = {}    # device id -> {"device", "stop" (Event), "thread"}: events as they happen
        self.threads = True     # False where there are none (the browser's Python): events are pulled with each read
        self._lock = threading.RLock()

    # ---- links ------------------------------------------------------------------------------------------------

    def _link(self, target):
        if self._factory:
            return self._factory(target)
        from drivers.onvif.connection import OnvifConnection
        return OnvifConnection(target)

    def setup(self, device):
        with self._lock:
            link = self._links.get(device["id"])
            if link is None or getattr(link, "ip", device["ip"]) != device["ip"]:
                link = self._links[device["id"]] = self._link({"ip": device["ip"], "key": device.get("key") or ""})
                self._described.pop(device["id"], None)
                if hasattr(link, "on_change"):  # a simulated camera tells its events itself: read it again at once
                    link.on_change(lambda state, device_id=device["id"]: self._heard(device_id, state))
            return link

    def forget(self, device_id):
        super().forget(device_id)
        with self._lock:
            self._described.pop(device_id, None)
            self._events.pop(device_id, None)
            listener = self._listeners.pop(device_id, None)
        if listener is not None:
            listener["stop"].set()

    def _ask(self, link, service, body, to=None):
        return protocol.parse(link.request(service, body, to))

    # ---- what the camera is -----------------------------------------------------------------------------------

    def _describe(self, link):
        """Everything about the camera that rarely changes: who it is, its services, profiles, picture address,
        PTZ node (auxiliary commands, home position) and the events it can report."""
        info = protocol.device_information(self._ask(link, "device", protocol.operation("device", "GetDeviceInformation")))
        services = protocol.capabilities(self._ask(link, "device", protocol.operation(
            "device", "GetCapabilities", "<tds:Category>All</tds:Category>")))
        if hasattr(link, "set_services"):
            link.set_services(services)
        if "media" not in services:
            raise DriverError("unsupported", "the camera has no media service")
        profiles = protocol.profiles(self._ask(link, "media", protocol.operation("media", "GetProfiles")))
        main, sub = protocol.choose_profiles(profiles)
        if main is None:
            raise DriverError("unsupported", "the camera has no video profile")
        # Each profile's picture address: the main one's for the full view, the sub's (smaller) for a small request.
        snapshots = {}
        for role, profile in (("main", main), ("sub", sub)):
            if profile is None:
                continue
            try:
                found = protocol.uri(self._ask(link, "media", protocol.uri_body("snapshot", profile["token"])))
            except (DriverError, protocol.OnvifError):
                found = None
            if found:
                snapshots[role] = found
        snapshot = snapshots.get("main") or snapshots.get("sub")
        focus = None
        if "imaging" in services and main.get("source"):
            try:
                focus = protocol.autofocus(self._ask(link, "imaging", protocol.imaging_settings_body(main["source"])))
            except (DriverError, protocol.OnvifError):
                focus = None
        ptz = None
        if "ptz" in services and main.get("ptz"):
            try:
                nodes = self._ask(link, "ptz", protocol.operation("ptz", "GetNodes"))
                ptz = {"profile": main["token"], "aux": protocol.auxiliary_commands(nodes), "home": protocol.has_home(nodes)}
            except (DriverError, protocol.OnvifError):
                ptz = None
        events, status, relays = list(BASE_EVENTS), [], []
        if "events" in services:
            try:
                properties = self._ask(link, "events", protocol.operation("events", "GetEventProperties"))
                for topic in protocol.topic_paths(properties):
                    event = protocol.topic_event(topic)
                    if event and event not in events:
                        events.append(event)
                    key = protocol.status_key(topic)
                    if key and key not in status:
                        status.append(key)
            except (DriverError, protocol.OnvifError):
                pass
        if "relay" in status:  # its relay outputs by token (one capability each); one when it does not tell them
            try:
                relays = protocol.relay_tokens(self._ask(link, "device", protocol.operation("device", "GetRelayOutputs")))
            except (DriverError, protocol.OnvifError):
                relays = []
            relays = relays[:MAX_RELAYS] or [""]
        return {"info": info, "services": services, "main": main, "sub": sub, "snapshot": snapshot, "snapshots": snapshots,
                "ptz": ptz, "autofocus": focus, "speaker": bool(main.get("speaker")), "stream": None,
                "storage": all(name in services for name in ("recording", "search", "replay")),
                "events": [event for event in shared.EVENTS if event in events], "presets": [], "presets_at": 0,
                "status": [key for key in protocol.STATUS_KEYS if key in status], "relays": relays,
                "all_h264": all((item.get("encoding") or "").upper() == "H264" for item in (main, sub) if item),
                # its video goes through the gateway as it is: H.264, or H.265 for a browser that decodes it
                "streamable": (main.get("encoding") or "").upper() in ("H264", "H265")}

    def _description(self, device, link, fresh=False):
        with self._lock:
            known = self._described.get(device["id"])
        if known and not fresh and time.time() - known[0] < DESCRIBE_SECONDS:
            return known[1]
        try:
            description = self._describe(link)
        except protocol.OnvifError as error:
            raise DriverError(error.code, str(error))
        with self._lock:
            self._described[device["id"]] = (time.time(), description)
        return description

    def _presets(self, device, link, description, fresh=False):
        if description["ptz"] is None:
            return []
        if fresh or time.time() - description["presets_at"] > PRESETS_SECONDS:
            try:
                body = self._ask(link, "ptz", protocol.ptz_body("GetPresets", description["ptz"]["profile"]))
                description["presets"] = protocol.presets(body)
                description["preset_positions"] = protocol.preset_positions(body)
            except (DriverError, protocol.OnvifError):
                pass
            description["presets_at"] = time.time()
        return description["presets"]

    def _status(self, link, description):
        """Where the camera looks now (GetStatus), and the preset it is at (within NEAR of its position)."""
        ptz = description.get("ptz")
        if not ptz:
            return
        try:
            body = self._ask(link, "ptz", protocol.operation(
                "ptz", "GetStatus", "<tptz:ProfileToken>%s</tptz:ProfileToken>" % protocol.escape(ptz["profile"])))
        except (DriverError, protocol.OnvifError):
            ptz["position"] = (None, None, None)
            return
        ptz["position"] = protocol.ptz_status(body)

    def _at_preset(self, description):
        position = (description.get("ptz") or {}).get("position") or (None, None, None)
        if position[0] is None:
            return None
        for token, place in (description.get("preset_positions") or {}).items():
            if place[0] is not None and all(abs((a or 0) - (b or 0)) <= NEAR for a, b in zip(position, place)):
                return token
        return None

    def model_for(self, description):
        """The model table's entry: a doorbell, a PTZ camera or a fixed one."""
        kind = "doorbell" if "doorbell" in description["events"] else "ptz" if description["ptz"] else "fixed"
        return next((model for model in self.models["models"] if model["match"].get("kind") == kind), self.models["models"][0])

    # ---- events -----------------------------------------------------------------------------------------------

    def _state(self, device_id):
        return self._events.setdefault(device_id, {"pull": None, "until": 0, "event": None, "count": 0, "at": None,
                                                   "last": {}, "status": {}})

    def _subscribe(self, link, state):
        """A pull point when there is none or it ends soon: renewed (Renew) while it lasts, else made again."""
        if state["pull"] and time.time() < state["until"] - 60:
            return
        if state["pull"]:
            try:
                self._ask(link, "events", protocol.renew_body(SUBSCRIPTION), to=state["pull"])
                state["until"] = time.time() + SUBSCRIPTION_SECONDS
                return
            except (DriverError, protocol.OnvifError):
                state["pull"] = None  # not renewable (some cameras): a new one
        body = self._ask(link, "events", protocol.operation(
            "events", "CreatePullPointSubscription",
            "<tev:InitialTerminationTime>%s</tev:InitialTerminationTime>" % SUBSCRIPTION))
        state["pull"], _ = protocol.subscription(body)
        state["until"] = time.time() + SUBSCRIPTION_SECONDS

    def _pull(self, device, link, description, wait=0):
        """The events since the last pull (PullMessages; `wait`: seconds the camera may hold the answer until
        something happens). Each event that starts counts once; with motion detection off, detections are left
        out. The camera's status messages (ONVIF-28) are kept. -> whether anything counted or a status changed.
        DriverError "unreachable" when the camera does not answer."""
        if "events" not in description["services"]:
            return False
        state = self._state(device["id"])
        try:
            self._subscribe(link, state)
            if not state["pull"]:
                return False
            body = protocol.parse(link.request("events", protocol.pull_body(wait), to=state["pull"], timeout=wait + 15)
                                  if wait else link.request("events", protocol.pull_body(0), to=state["pull"]))
        except (DriverError, protocol.OnvifError) as error:
            state["pull"] = None  # made again next time (the camera may have restarted)
            if getattr(error, "code", None) == "unreachable":
                raise DriverError("unreachable", str(error))
            return False
        counted = False
        for key, source, value in protocol.statuses(body):
            with self._lock:
                status = state.setdefault("status", {})
                if key in ("relay", "recording_job"):  # one per relay output / recording job, by its token
                    known = status.setdefault(key, {})
                    changed, known[source] = known.get(source) != value, value
                else:
                    changed, status[key] = status.get(key) != value, value
            counted = counted or changed
        detect = self.settings.get(device["id"], "motion_detection", True)
        for event, active, _ in protocol.notifications(body):
            if not active or (event in DETECTIONS and not detect):
                continue
            now = time.time()
            with self._lock:
                state["event"], state["count"], state["at"] = event, state["count"] + 1, now
            counted = True
            if self.camera_streams is not None and self._showing(device):
                self.camera_streams.event(device["id"], event)  # a clip, when the camera records at its events
            if now - state["last"].get(event, 0) >= EVENT_PICTURE_GAP:
                state["last"][event] = now
                self._keep_picture(device, link, description, event, now)
        return counted

    def _heard(self, device_id, state=None):
        if isinstance(state, dict) and state.get("reconfigured"):  # its profiles changed: asked again
            with self._lock:
                self._described.pop(device_id, None)
        if self.on_update:
            try:
                self.on_update(device_id)
            except Exception as error:  # the controller's own trouble must not reach the device's side
                self.log("onvif %s: %s" % (device_id, error))

    def _listen(self, device, link, description):
        """Events as they happen: a thread per camera keeps a PullMessages waiting (LONG_PULL s), and the controller
        reads the camera again at once when one comes (on_update). Only on a link that can wait (the real one,
        `waits`); -> False else, and where threads cannot run (the browser's Python): the caller pulls with each
        read then. A webhook is not used: the camera would have to reach the controller (an open port and a
        firewall rule on the controller's machine)."""
        if not self.threads or not getattr(link, "waits", False) or "events" not in description["services"]:
            return False
        with self._lock:
            listener = self._listeners.get(device["id"])
            if listener is not None and listener["thread"].is_alive():
                listener["device"] = device
                return True
            listener = {"device": device, "stop": threading.Event(), "thread": None}
            listener["thread"] = threading.Thread(target=self._listener, args=(device["id"], listener), daemon=True,
                                                  name="onvif-events-%s" % device["id"])
            try:
                listener["thread"].start()
            except RuntimeError:  # no threads here
                self.threads = False
                return False
            self._listeners[device["id"]] = listener
        return True

    def _listener(self, device_id, listener):
        failures = 0
        while not listener["stop"].is_set():
            device = listener["device"]
            try:
                link = self.setup(device)
                description = self._description(device, link)
                if description is None or "events" not in description["services"]:
                    return
                counted = self._pull(device, link, description, wait=LONG_PULL)
                failures = 0
            except DriverError:
                counted = False
                failures += 1
                listener["stop"].wait(LISTEN_RETRY[min(failures, len(LISTEN_RETRY)) - 1])
                continue
            if listener["stop"].is_set():
                return
            if counted:
                self._heard(device_id)
            state = self._events.get(device_id) or {}
            if not state.get("pull"):  # the camera refused the pull point: not every second
                listener["stop"].wait(LISTEN_RETRY[0])

    def _keep_picture(self, device, link, description, event, at):
        if not self._showing(device) or not description.get("snapshot"):
            return
        try:
            data, _ = link.fetch(description["snapshot"])
        except DriverError:
            return
        self.pictures.add(device["id"], event, data, at)

    # ---- state ------------------------------------------------------------------------------------------------

    def _showing(self, device):
        return self.settings.get(device["id"], "on", True) and not self.settings.get(device["id"], "privacy", False)

    def read_state(self, device):
        link = self.setup(device)
        try:
            description = self._description(device, link)
            if not self._listen(device, link, description):
                self._pull(device, link, description)
            presets = self._presets(device, link, description)
            self._status(link, description)
        except DriverError as error:
            with self._lock:
                known = self._described.get(device["id"])
            result = self._build(device, known[1] if known else None, [])
            result.online, result.problem = False, error.code
            return result
        return self._build(device, description, presets)

    def _build(self, device, description, presets):
        settings = lambda name, default: self.settings.get(device["id"], name, default)  # noqa: E731
        events = self._events.get(device["id"]) or {}
        streams = {}
        if description:
            for role in ("main", "sub"):
                profile = description[role]
                if profile:
                    size = "%s×%s " % (profile["width"], profile["height"]) if profile.get("width") else ""
                    streams[role] = ("%s%s" % (size, profile.get("encoding") or "")).strip() or profile["token"]
        supported = ["on_off", "privacy", "motion_detection"]
        if description and description.get("snapshot"):
            supported[1:1] = ["snapshot", "mjpeg"]
        if description and description.get("streamable", description.get("all_h264", True)) and self.camera_streams is not None:
            supported[1:1] = ["stream", "record"]
            if description.get("speaker"):
                supported.insert(1, "talk")
            if description.get("storage"):  # its own recordings (an SD card, an NVR) played back (Profile G)
                supported.append("playback")
        model = self.model_for(description) if description else self.models["models"][0]
        doorbell = model["match"].get("kind") == "doorbell"
        camera = CapabilityInstance("camera", device_class="doorbell" if doorbell else "camera",
                                    options={"supported": supported, "streams": streams, "mode": "video",
                                             "events": list(description["events"]) if description else list(BASE_EVENTS)},
                                    state={"on": settings("on", True), "privacy": settings("privacy", False),
                                           "state": self.camera_streams.status(device["id"]) if self.camera_streams is not None else "idle",
                                           "preload": settings("preload", False),
                                           "motion_detection": settings("motion_detection", True),
                                           "recording": settings("recording", "off") if self.camera_streams is not None and "stream" in supported else None,
                                           "record_after": settings("record_after", 10) if self.camera_streams is not None and "stream" in supported else None,
                                           "last_event_at": events.get("at"), "rotation": settings("rotation", "0"),
                                           "mirror": settings("mirror", False)})
        if description and not description.get("all_h264", True):
            camera.options["note"] = H265_NOTE
        capabilities = [camera,
                        CapabilityInstance("event", options={"label": "Camera events",
                                                             "events": list(description["events"]) if description
                                                             else list(BASE_EVENTS)},
                                           state={"event": events.get("event"), "count": events.get("count", 0),
                                                  "at": events.get("at")})]
        ptz = description.get("ptz") if description else None
        if ptz:
            supported_ptz = ["continuous", "relative", "absolute", "pan", "tilt", "zoom", "presets"] + (["home"] if ptz["home"] else [])
            tokens = [token for token, _ in presets if shared_id(token)]
            capabilities.append(CapabilityInstance("ptz", options={
                "supported": supported_ptz, "presets": tokens,
                "preset_titles": {token: (name or token)[:80] for token, name in presets if shared_id(token)}},
                state={"preset": self._at_preset(description) if shared_id(self._at_preset(description) or "") else None,
                       "pan": _round(ptz.get("position"), 0), "tilt": _round(ptz.get("position"), 1),
                       "zoom": _round(ptz.get("position"), 2), "patrol": None, "tracking": None}))
            if any(command.lower().startswith("tt:irlamp") for command in ptz["aux"]):
                capabilities.append(CapabilityInstance("binary", category="config", assumed=True,
                                                       options={"label": "Infrared light", "access": ["read", "write"]},
                                                       state={"value": settings("ir_lamp", False)}))
        if description and description.get("autofocus") is not None:
            capabilities.append(CapabilityInstance("binary", instance=2, category="config",
                                                   options={"label": "Autofocus", "access": ["read", "write"]},
                                                   state={"value": description["autofocus"]}))
        instance = 0
        for action, label in BUTTONS:
            if action == "wiper" and not (ptz and any(command.lower().startswith("tt:wiper") for command in ptz["aux"])):
                continue
            instance += 1
            options = {"label": label}
            if action == "reboot":
                options["confirm"] = True
            capabilities.append(CapabilityInstance("button", instance=instance, category="config", options=options, state={}))
        capabilities += self._status_capabilities(description, events.get("status") or {})
        info = (description or {}).get("info") or {}
        name = " ".join(part for part in (info.get("manufacturer"), info.get("model")) if part)
        return DeviceModel(device["id"], self.id, [Channel(1, capabilities, name=(device.get("channel_names") or {}).get("1"))],
                           model=model["name"] if not name else "%s (%s)" % (model["name"], name),
                           firmware=info.get("firmware"), online=True)

    @staticmethod
    def _status_capabilities(description, status):
        """The camera's own state among its diagnostics (ONVIF-28): its relay outputs, the recording job, the
        processor's load and the last restart / factory reset / clock synchronisation / backup. Only what the
        camera reports (its event topics); a value it has not told yet is unknown (None)."""
        keys = (description or {}).get("status") or []
        found = []
        if "relay" in keys:
            relays = description.get("relays") or [""]
            told = status.get("relay") or {}
            for index, token in enumerate(relays):
                value = told.get(token)
                if value is None and len(relays) == 1 and told:  # one relay, its events by another (or no) token
                    value = next(iter(told.values()))
                found.append(CapabilityInstance("binary", instance=10 + index, category="diagnostic", options={
                    "label": "Relay output" if index == 0 else "Relay output %d" % (index + 1), "access": ["read"]},
                    state={"value": value}))
        if "recording_job" in keys:
            jobs = status.get("recording_job") or {}
            found.append(CapabilityInstance("binary", instance=20, category="diagnostic", options={
                "label": "Recording job running", "access": ["read"]},
                state={"value": any(jobs.values()) if jobs else None}))
        if "processor" in keys:
            found.append(CapabilityInstance("number", instance=1, category="diagnostic", options={
                "label": "Processor load", "access": ["read"], "min": 0, "max": 100, "step": 1, "unit": "%"},
                state={"value": status.get("processor")}))
        for instance, (key, label) in enumerate(MOMENT_LABELS, start=1):
            if key in keys:
                moment = status.get(key)
                found.append(CapabilityInstance("text", instance=instance, category="diagnostic", options={
                    "label": label, "access": ["read"]},
                    state={"value": time.strftime("%Y-%m-%d %H:%M", time.localtime(moment)) if moment else None}))
        return found

    # ---- commands ---------------------------------------------------------------------------------------------

    def _buttons(self, description):
        ptz = description.get("ptz") if description else None
        return [action for action, _ in BUTTONS
                if action != "wiper" or (ptz and any(command.lower().startswith("tt:wiper") for command in ptz["aux"]))]

    def execute(self, device, address, command):
        link = self.setup(device)
        description = self._description(device, link)
        capability = address.capability
        if capability == "camera":
            if "set" in command:
                for name, value in command["set"].items():
                    if name in ("on", "privacy", "motion_detection", "rotation", "mirror", "preload"):
                        self.settings.set(device["id"], name, value)
                    elif name in ("recording", "record_after") and self.camera_streams is not None and value is not None:
                        self.settings.set(device["id"], name, value)  # the controller follows it (set_mode)
                    else:
                        raise DriverError("unsupported", "camera.%s cannot be set on this camera" % name)
                if "preload" in command["set"] and self.camera_streams is not None:
                    self.camera_streams.preload(device["id"], bool(command["set"]["preload"]) and self._showing(device))
            elif command.get("action") == "snapshot":
                data, _ = self.snapshot(device)
                self.pictures.add(device["id"], "snapshot", data)
            elif command.get("action") == "record":
                if self.camera_streams is None:
                    raise DriverError("unsupported", "no stream gateway here")
                if not self._showing(device):
                    raise DriverError("unsupported", "the camera is off or in privacy mode")
                self.camera_streams.record(device["id"], command["args"]["duration"], command["args"]["lookback"])
            else:
                raise DriverError("unsupported", "camera.%s is not supported" % command.get("action"))
        elif capability == "ptz":
            self._ptz(link, description, command)
        elif capability == "binary" and address.instance == 2:
            value = bool(command.get("set", {}).get("value"))
            self._ask(link, "imaging", protocol.set_autofocus_body(description["main"]["source"], value))
            description["autofocus"] = value
        elif capability == "binary":
            value = command.get("set", {}).get("value")
            self._aux(link, description, "tt:IRLamp|%s" % ("On" if value else "Off"))
            self.settings.set(device["id"], "ir_lamp", bool(value))
        elif capability == "button":
            buttons = self._buttons(description)
            if not 1 <= address.instance <= len(buttons):
                raise DriverError("unsupported", "no such button")
            action = buttons[address.instance - 1]
            if action == "reboot":
                self._ask(link, "device", protocol.operation("device", "SystemReboot"))
            elif action == "set_time":
                self._ask(link, "device", protocol.set_time_body())
            else:
                self._aux(link, description, "tt:Wiper|On")
        else:
            raise DriverError("unsupported", "%s is not a camera capability" % capability)
        return self.read_state(device)

    def _aux(self, link, description, data):
        ptz = description.get("ptz")
        if not ptz:
            raise DriverError("unsupported", "the camera has no PTZ node")
        self._ask(link, "ptz", protocol.ptz_body("SendAuxiliaryCommand", ptz["profile"], data=data))

    def _ptz(self, link, description, command):
        ptz = description.get("ptz")
        if not ptz:
            raise DriverError("unsupported", "the camera cannot pan or tilt")
        profile, action, args = ptz["profile"], command.get("action"), command.get("args") or {}
        if action == "move":
            body = protocol.ptz_move(profile, args["mode"], args["pan"], args["tilt"], args["zoom"], args["speed"])
        elif action == "stop":
            body = protocol.ptz_body("Stop", profile)
        elif action == "home":
            body = protocol.ptz_body("GotoHomePosition", profile)
        elif action == "goto_preset":
            body = protocol.ptz_body("GotoPreset", profile, preset=args["preset"])
        elif action == "save_preset":
            name = args["name"].strip()[:60]
            if not name:
                raise DriverError("invalid_value", "a preset needs a name")
            body = protocol.ptz_body("SetPreset", profile, name=name)
        elif action == "delete_preset":
            body = protocol.ptz_body("RemovePreset", profile, preset=args["preset"])
        else:
            raise DriverError("unsupported", "ptz.%s is not supported by ONVIF" % action)
        self._ask(link, "ptz", body)
        if action in ("save_preset", "delete_preset"):
            description["presets_at"] = 0

    # ---- pictures ---------------------------------------------------------------------------------------------

    def snapshot(self, device, width=None):
        """The camera's picture now -> (bytes, content type); with `width` (a tile's), the sub-profile's smaller
        picture when that is wide enough (Home Assistant scales; the camera's own small picture costs nothing).
        DriverError("unsupported") while it is switched off or in privacy mode, or when it gives no picture."""
        if not self._showing(device):
            raise DriverError("unsupported", "the camera is off or in privacy mode")
        link = self.setup(device)
        description = self._description(device, link)
        if not description.get("snapshot"):
            raise DriverError("unsupported", "the camera gives no picture address")
        sub = description.get("sub") or {}
        small = width and description["snapshots"].get("sub") and (sub.get("width") or 0) >= min(width, 10000)
        data, kind = link.fetch(description["snapshots"]["sub"] if small else description["snapshot"])
        kind = shared.picture_type(data) or (kind if kind.startswith("image/") else None)
        if kind is None:
            raise DriverError("protocol_error", "the camera's answer is not a picture")
        return data, kind

    def stream_source(self, device):
        """Where the camera's video is (its main H.264 profile's RTSP address) and the account to read it with."""
        if not self._showing(device):
            raise DriverError("unsupported", "the camera is off or in privacy mode")
        link = self.setup(device)
        description = self._description(device, link)
        if description.get("stream") is None:
            uri = protocol.uri(self._ask(link, "media", protocol.uri_body("stream", description["main"]["token"])))
            if not uri:
                raise DriverError("unsupported", "the camera gives no stream address")
            description["stream"] = uri
        return {"url": link.stream_url(description["stream"]), "username": getattr(link, "username", ""),
                "password": getattr(link, "password", "")}

    def storage(self, device):
        """What the camera holds of its own recordings (an SD card, an NVR; ONVIF Profile G): {"from", "until"}
        (Unix seconds), or None when it records nothing."""
        link = self.setup(device)
        description = self._description(device, link)
        if not description.get("storage"):
            return None
        try:
            summary = protocol.recording_summary(self._ask(link, "search", protocol.operation("search", "GetRecordingSummary")))
        except protocol.OnvifError as error:
            raise DriverError(error.code, str(error))
        return {"from": summary["from"], "until": summary["until"]} if summary else None

    def replay_source(self, device, start):
        """Where the camera's own recording is played from `start` (Unix seconds): its replay address (RTSP with
        onvif-replay), the account, and the moment."""
        if not self._showing(device):
            raise DriverError("unsupported", "the camera is off or in privacy mode")
        link = self.setup(device)
        description = self._description(device, link)
        if not description.get("storage"):
            raise DriverError("unsupported", "the camera keeps no recordings of its own")
        try:
            tokens = protocol.recording_tokens(self._ask(link, "recording", protocol.operation("recording", "GetRecordings")))
            if not tokens:
                raise DriverError("unsupported", "the camera has no recording")
            uri = protocol.uri(self._ask(link, "replay", protocol.replay_uri_body(tokens[0])))
        except protocol.OnvifError as error:
            raise DriverError(error.code, str(error))
        if not uri:
            raise DriverError("unsupported", "the camera gives no replay address")
        return {"url": link.stream_url(uri), "username": getattr(link, "username", ""),
                "password": getattr(link, "password", ""), "replay_from": start}

    def event_pictures(self, device):
        return self.pictures.list(device["id"])

    def event_picture(self, device, picture_id):
        found = self.pictures.get(device["id"], picture_id)
        if found is None:
            raise DriverError("unsupported", "no such picture")
        return found

    # ---- finding and adding -----------------------------------------------------------------------------------

    def scan_query(self, port):
        return protocol.probe().encode("utf-8")

    def discover(self, match):
        hit = match.get("udp_scan") if isinstance(match, dict) else None
        if not hit:
            return None
        found = protocol.probe_match(hit.get("data") or b"")
        if not found:
            return None
        host = next((protocol.host_of(item) for item in found["xaddrs"] if protocol.host_of(item)), None)
        address = protocol.device_id(found["address"])
        if not host or not address:
            return None
        name = protocol.scope_value(found["scopes"], "name")
        hardware = protocol.scope_value(found["scopes"], "hardware")
        return {"driver": self.id, "address": address, "ip": host,
                "name": name, "product": " ".join(part for part in (name, hardware) if part) or "ONVIF camera"}

    def pair_step(self, step, data):
        """confirm_device: the camera is read with the account given; auth_failed until the right one is given
        (the UI asks for the camera's user name and password)."""
        if step != "confirm_device":
            return PairStep("error", code="unsupported")
        if not isinstance(data, dict) or not isinstance(data.get("ip"), str) or not 0 < len(data["ip"].strip()) <= 128:
            return PairStep("error", code="invalid_value")
        key = data.get("key") if isinstance(data.get("key"), str) else ""
        link = self._link({"ip": data["ip"].strip(), "key": key})
        try:
            description = self._describe(link)
        except protocol.OnvifError as error:
            return PairStep("error", code=error.code)
        except DriverError as error:
            return PairStep("error", code=error.code)
        finally:
            link.close()
        serial = description["info"].get("serial")
        address = data.get("address") or (protocol.device_id(serial) if serial else None) or data["ip"].strip()
        return PairStep("done", data={"driver": self.id, "address": address, "ip": data["ip"].strip(),
                                      "model": self.model_for(description)["name"], "key": key,
                                      "firmware": description["info"].get("firmware")})

    def diagnostics(self, device):
        known = self._described.get(device["id"])
        return diagnostics.collect(self.id, device, self._links.get(device["id"]), known[1] if known else None,
                                   self._events.get(device["id"]), self.pictures.list(device["id"]))


def _round(position, index):
    """One coordinate of a PTZ position, rounded and kept in the catalogue's range, or None."""
    value = (position or (None, None, None))[index]
    if value is None:
        return None
    low = 0.0 if index == 2 else -1.0
    return round(max(low, min(1.0, value)), 3)


def shared_id(token):
    """A preset token usable as an id (the catalogue's enum values)."""
    import re
    return bool(token) and re.fullmatch(r"[A-Za-z0-9_.:-]{1,64}", token) is not None
