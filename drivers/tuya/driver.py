"""Tuya WiFi devices: the capability layer. Which data point (DP) is which property comes from models.json,
so a new Tuya product with the usual DPs is a new line there, not new code. A capability's actions (a robot
vacuum's start, pause, return home…) are DP writes listed there too ("actions": {"start": {"1": true}})."""

import fnmatch
import hashlib
import os
import threading
import time

from drivers._core.camera import SettingsStore
from drivers._core.catalog import default_catalog
from drivers._core.driver import Driver, PairStep
from drivers._core.errors import DriverError
from drivers._core.model import Channel, DeviceModel
from drivers._core.schema import capability_from
from drivers.tuya import diagnostics, protocol

SCENES = "scenes"  # the app's scenes: a "device" of the kept Tuya cloud account (its category, ours)
# Battery Wi-Fi sensors (their models.json template): asleep off the network, they wake at an event (and now and then),
# announce themselves and answer on the home network for some seconds (a leak sensor: about 10), then sleep again.
SLEEPING_TEMPLATES = ("sensor_climate", "sensor_contact", "sensor_motion", "sensor_smoke", "sensor_leak")
AWAKE_SECONDS = 15        # after its announcement a sleeping sensor is taken as awake this long (read then)
SLEEP_TRUST = 25 * 3600   # a sleeping sensor's last report is shown this long (they report at least daily, it seems)
UNKNOWN_RETRY = 60        # a sleeping sensor never read yet (after a restart) is tried this often until it wakes


def scene_instance(scene_id):
    """A scene's button: the same number for the same scene, every time (automations name it)."""
    return int(hashlib.sha1(str(scene_id).encode()).hexdigest()[:6], 16) % 1000 + 10  # 10-1009 (MAX_INSTANCE 1024)


# How far back a cloud-read sensor's log is taken at the first look (the Tuya cloud keeps its log 7 days).
CLOUD_LOG_DAYS = 7
CLOUD_LOG_EVERY = 60  # its log is asked at most once a minute (the cloud's calls are counted)


def _typed(value, like):
    """A value from the cloud's log (always text: "false", "100") in the kind the device's DP has now."""
    if not isinstance(value, str):
        return value
    if isinstance(like, bool):
        return value.lower() in ("true", "1")
    if isinstance(like, int):
        try:
            return int(float(value))
        except ValueError:
            return like
    if isinstance(like, float):
        try:
            return float(value)
        except ValueError:
            return like
    return value


class TuyaDriver(Driver):
    FOLDER = os.path.dirname(os.path.abspath(__file__))

    def __init__(self, connection_factory=None, catalog=None, data_dir=None):
        """connection_factory(record) -> a connection with dps() / set_dp(); by default the network one. data_dir: where
        the controller keeps a sleeping sensor's last report (shown after a restart, until it wakes)."""
        super().__init__()
        self.catalog = catalog or default_catalog()
        self._factory = connection_factory
        self._links = {}
        self._raw = {}
        self._lock = threading.Lock()
        self.on_update = None   # set by the controller: on_update(device_id) to read a device now (it woke)
        self._sleepers = set()  # device ids of sleeping sensors (known from their model)
        self._woke = {}         # device id -> when it last announced itself (a sleeping sensor: awake for a while)
        self._heard_at = {}     # device id -> when it was last read (a sleeping sensor: its last report)
        self._logged = {}       # device id -> up to when the cloud's log of its reports was read (see _cloud_reports)
        self._log_asked = {}    # device id -> when its cloud log was last asked
        self._tried = {}        # device id -> when a sleeping sensor never read yet was last tried
        self._wake_start = {}   # device id -> when its current (or last) wake began
        self._reports = SettingsStore(data_dir, "tuya-sleeping-sensors.json")  # their last report, over restarts
        # A sleeping sensor's writes while it sleeps (its alarm muted, its self-test): device id -> {"writes": {dp:
        # value}, "targets": {dp: "channel/capability[#instance]" (what asked it)}}, sent when it wakes; kept over
        # restarts too.
        self._queued = {}

    # ---- models -------------------------------------------------------------------------------------------

    def model_for(self, product, dps=None, category=None):
        """The first models.json entry whose product pattern fits (the last one catches every product). A model that
        also names DPs ({"match": {"dps": ["2"]}}: a power strip's second socket) fits only a device that reports
        them as switches, so its kind is known from what it sends, without its product key; one that names Tuya
        categories ({"match": {"category": ["dj"]}}: a bulb) only a device the Tuya cloud listed in one of them."""
        for model in self.models["models"]:
            pattern = model["match"].get("product")
            needs = model["match"].get("dps")
            if needs and not (dps and all(type(dps.get(dp)) is bool for dp in needs)):
                continue
            kinds = model["match"].get("category")
            if kinds and category not in kinds:
                continue
            if pattern and fnmatch.fnmatchcase(product or "", pattern):
                return model
        return None

    def _candidates(self, product, category=None):
        """The models a product may turn out to be once its DPs are known (a plug or a power strip, a light)."""
        return [model for model in self.models["models"] if fnmatch.fnmatchcase(product or "", model["match"].get("product") or "")
                and (not model["match"].get("category") or category in model["match"]["category"])]

    @staticmethod
    def spec_of(device):
        """The device's own DP map (codes, types, values; from the Tuya cloud with its key), checked, or None."""
        return protocol.dp_spec(device.get("dp_spec")) if isinstance(device, dict) else None

    def _layout(self, model, spec=None):
        """[(channel, label, [(CapabilityInstance, its DP mapping, its actions)])] of a model, for a device with the
        DP map `spec` (None: none known): a rule naming codes takes the device's own DP (see protocol.resolve_rule),
        a capability left with nothing to read or do is left out."""
        layout = self.models["templates"][model["uses"]] if "uses" in model else model["channels"]
        channels = []
        for item in layout:
            built = []
            for template in item["capabilities"]:
                resolved = self._resolve(template, spec)
                if resolved is not None:
                    built.append((capability_from(resolved, "models.json"), (resolved.get("driver") or {}).get("dp", {}),
                                  (resolved.get("driver") or {}).get("actions", {})))
            channels.append((item["channel"], item.get("label"), built))
        return channels

    @staticmethod
    def _resolve(template, spec):
        """One capability of a template for a device's DP map (see _layout), or None. Its "spec_options" ({"modes":
        "mode"}) are the catalogue values the device's words of that property mean (its air conditioner's modes), its
        "spec_range" ("value") an integer's range and step from the device's spec."""
        driver = template.get("driver") or {}
        mapping, actions = driver.get("dp") or {}, driver.get("actions") or {}
        coded = any(isinstance(rule, dict) and "code" in rule for rule in mapping.values()) \
            or any(isinstance(dp, str) and dp.startswith("code:") for writes in actions.values() for dp in writes)
        if not coded and "spec_options" not in template and "spec_range" not in template:
            return template
        rules = {}
        for name, rule in mapping.items():
            resolved = protocol.resolve_rule(rule, spec)
            if resolved is not None:
                rules[name] = resolved
        done = {}
        for action, writes in actions.items():
            written = {}
            for dp, value in writes.items():
                if isinstance(dp, str) and dp.startswith("code:"):  # "code:control@1": control's DP; 1 without a map
                    codes, _, fallback = dp[5:].partition("@")
                    dp = protocol.spec_dp(spec, codes.split("|")) if spec is not None else (fallback or None)
                if dp is not None:
                    written[dp] = value
            if written and len(written) == len(writes):
                done[action] = written
        needs = template.get("needs") or []
        if not rules and not done or any(name not in rules for name in needs):
            return None
        result = {key: value for key, value in template.items() if key not in ("driver", "spec_options", "spec_range", "needs")}
        result["driver"] = {**driver, "dp": rules, "actions": done}
        for option, name in (template.get("spec_options") or {}).items():
            rule = rules.get(name)
            if isinstance(rule, dict) and isinstance(rule.get("map"), dict):
                words = list(dict.fromkeys(rule["map"].values()))
                result[option] = [word for word in template.get(option) or words if word in words]
            elif option in result and name not in rules:
                result.pop(option)
        found = protocol.spec_range(spec, rules.get(template.get("spec_range"))) if template.get("spec_range") else None
        if found:
            result["min"], result["max"], result["step"] = found
            unit = protocol.spec_unit(spec, rules.get(template["spec_range"]))
            if unit and "unit" in template:  # a reading's unit as the device tells it (a TVOC in ppm or mg/m³)
                result["unit"] = unit[:16]
        return result

    def wanted(self, model, spec=None):
        """The DP numbers a model reads and writes (what a "device22" kind of device is asked for by name)."""
        found = set()
        for _, _, items in self._layout(model, spec):
            for _, mapping, actions in items:
                for name, rule in mapping.items():
                    if name == "light":  # a light's DPs (on, mode, brightness, shade, colour)
                        found.update(dp for key, dp in rule.items() if key != "format")
                        continue
                    found.add(rule if isinstance(rule, str) else rule.get("dp") if isinstance(rule, dict) else rule[0])
                for writes in actions.values():
                    found.update(writes)
        return sorted((dp for dp in found if dp), key=lambda dp: int(dp) if dp.isdigit() else 0)

    @staticmethod
    def sleeps(model):
        """A battery sensor that sleeps off the network (read when it wakes, its last report shown meanwhile)."""
        return bool(model) and model.get("uses") in SLEEPING_TEMPLATES

    def woke(self, device_id, changed=False):
        """It announced itself (the controller heard it): a sleeping sensor is awake now and is read at once, once in
        a wake (it announces itself every few seconds while awake); changed: it told a change (a simulated one), read
        whatever came before."""
        now = time.time()
        if now - self._woke.get(device_id, 0) >= AWAKE_SECONDS:
            self._wake_start[device_id] = now  # a new wake
        self._woke[device_id] = now
        due = changed or self._heard_at.get(device_id, 0) < self._wake_start.get(device_id, now)
        if device_id in self._sleepers and due and self.on_update is not None:
            threading.Thread(target=self.on_update, args=(device_id,), daemon=True, name="tuya-wake").start()

    def awake(self, device_id):
        return time.time() - self._woke.get(device_id, 0) < AWAKE_SECONDS

    def has_channels(self, product):
        """Whether a product is more than a plug (a robot vacuum…): the controller then follows its channel model."""
        model = self.model_for(product)
        return bool(model) and model.get("uses") not in (None, "smart_plug") and model["match"].get("product") != "*"

    # ---- the link -------------------------------------------------------------------------------------------

    def setup(self, device):
        with self._lock:
            link = self._links.get(device["id"])
            if link is None:
                if self._factory:
                    link = self._factory(device)
                else:
                    from drivers.tuya.connection import TuyaConnection
                    link = TuyaConnection(device)
                # A simulated sensor tells its change (it woke): read now, as a real one is when it announces itself.
                if hasattr(link, "on_change"):
                    link.on_change(lambda state, device_id=device["id"]: self.woke(device_id, changed=True))
                self._links[device["id"]] = link
            return link

    # ---- state ----------------------------------------------------------------------------------------------

    def read_state(self, device):
        """The device model with what it reports now. A capability whose DPs the device never sends (e.g. a
        plug without a meter) is left out: the model table gives what to expect, the device what is there."""
        product, category = device.get("product"), device.get("category")
        if category == SCENES:
            return self._scenes_state(device)
        spec = self.spec_of(device)
        wanted = sorted({dp for model in self._candidates(product, category) for dp in self.wanted(model, spec)},
                        key=lambda dp: int(dp) if dp.isdigit() else 0)
        sleeping = self.sleeps(self.model_for(product, self._raw.get(device["id"]), category))
        kept = self._reports.get(device["id"], "report") if sleeping and device["id"] not in self._raw else None
        if isinstance(kept, dict) and isinstance(kept.get("dps"), dict) and type(kept.get("at")) in (int, float):
            self._raw[device["id"]], self._heard_at[device["id"]] = kept["dps"], kept["at"]  # after a restart
        if sleeping and device["id"] not in self._queued:
            waiting = self._reports.get(device["id"], "queued")
            if isinstance(waiting, dict) and isinstance(waiting.get("writes"), dict) and waiting["writes"]:
                targets = waiting.get("targets") if isinstance(waiting.get("targets"), dict) else {}
                first = (waiting.get("addresses") or ["1/button"])[0]  # 0.84.0 kept a list of addresses only
                self._queued[device["id"]] = {"writes": dict(waiting["writes"]),
                                              "targets": {dp: str(targets.get(dp) or first) for dp in waiting["writes"]}}
        if sleeping:
            self._sleepers.add(device["id"])
        else:
            self._sleepers.discard(device["id"])
        known = self._raw.get(device["id"])
        trusted = known is not None and time.time() - self._heard_at.get(device["id"], 0) < SLEEP_TRUST
        try:
            link = self.setup(device)
            asleep = sleeping and not self.awake(device["id"])
            if asleep and getattr(link, "cloud", None) is not None:
                dps = link.dps(wanted, local=False)  # the kept cloud account knows its last report
            elif asleep and (known is not None or time.time() - self._tried.get(device["id"], 0) < UNKNOWN_RETRY):
                # Asleep: not woken by a read (it would not answer); what it told when it was last awake is shown.
                # One never read yet (the controller just started) is tried now and then, not at every poll.
                raise DriverError("unreachable", "asleep")
            else:
                self._tried[device["id"]] = time.time()
                dps = link.dps(wanted)
        except DriverError as error:
            model = self.model_for(product, known, category)
            if sleeping and trusted:  # a sleeping sensor: what it told last, while recent
                self._prune_queue(device["id"], known)
                result = self._build(device, model, known, waiting=self._waiting(device["id"]))
                result.reported_at = self._heard_at.get(device["id"])
                result.queued = self._queued_addresses(device["id"])
                return result
            result = self._build(device, model, self._raw.get(device["id"]) or {}, keep_all=True)
            result.online = False
            # A key that does not read it (it was paired again): told as such, it is fixed by fetching the keys again.
            result.problem = "wrong_key" if getattr(error, "reason", None) == "bad_key" else error.code
            result.queued = self._queued_addresses(device["id"])
            return result
        told_dps = sorted(dps)  # what this read got (a waking sensor's own report: only what it tells)
        if sleeping and known and not getattr(link, "through_cloud", False):
            # A waking sensor may tell only what changed (the ZL-W-SJ-GW: its state, without its battery): the rest
            # is what it told before. The cloud tells every DP the device has: what it gives is the whole.
            dps = {**known, **dps}
        if sleeping and device["id"] in self._queued and not asleep:
            dps = {**dps, **self._send_queued(device, link)}  # awake now: what was asked while it slept
        self._raw[device["id"]] = dps
        cloud = getattr(link, "cloud", None) if getattr(link, "through_cloud", False) else None
        told = cloud.reported_at(getattr(link, "address", device.get("address"))) if cloud is not None and hasattr(cloud, "reported_at") else None
        # Through the cloud: when it last reported there (a sleeping sensor's wake), not when it was asked.
        self._heard_at[device["id"]] = min(told, time.time()) if type(told) in (int, float) else time.time()
        if sleeping:
            self._reports.set(device["id"], "report", {"dps": dps, "at": self._heard_at[device["id"]]})
        if sleeping:
            self._prune_queue(device["id"], dps)
        result = self._build(device, self.model_for(product, dps, category), dps, waiting=self._waiting(device["id"]))
        result.queued = self._queued_addresses(device["id"])
        if sleeping:
            result.reported_at = self._heard_at[device["id"]]  # its report (a wake), for its log and freshness
            # What that report held, for its log (as the maker's app lists it): the cloud's DPs told together, or
            # what the sensor itself sent at its wake.
            if cloud is None:
                held = told_dps
            else:
                held = cloud.reported_dps(getattr(link, "address", device.get("address")))                     if hasattr(cloud, "reported_dps") else None
            result.reported = self._addresses_of(self.model_for(product, dps, category), held)
            if cloud is not None and hasattr(cloud, "reports"):
                result.reports = self._cloud_reports(device, cloud, getattr(link, "address", device.get("address")),
                                                     self.model_for(product, dps, category), dps)
        return result

    def _cloud_reports(self, device, cloud, address, model, dps):
        """A cloud-read sensor's reports since the last look, from the cloud's log (what the maker's app lists):
        [(when, DeviceModel of what it told then)], or None (not known: its log takes the last report only). Asked
        only when it reported again; the first look takes the past days (the cloud keeps 7)."""
        newest = self._heard_at.get(device["id"])
        since = self._logged.get(device["id"])
        if since is not None and (newest is None or newest <= since):
            return []  # nothing new
        if time.time() - self._log_asked.get(device["id"], 0) < CLOUD_LOG_EVERY:
            return None  # asked a moment ago: its last report is logged now, the cloud's word on it comes later
        self._log_asked[device["id"]] = time.time()
        try:
            found = cloud.reports(address, (since or time.time() - CLOUD_LOG_DAYS * 86400) + 0.001)
        except Exception:  # an account without the log service: the last report is what is logged
            return None
        if not found:
            return None  # the cloud's log is a moment behind its state: asked again later
        self._logged[device["id"]] = max(at for at, _ in found)
        reports = []
        for at, told in found:
            told = {dp: _typed(value, dps.get(dp)) for dp, value in told.items()}
            part = self._build(device, model, {**dps, **told})
            part.reported = self._addresses_of(model, told)
            reports.append((at, part))
        return reports

    def _addresses_of(self, model, dps):
        """The capabilities ("channel/capability[#instance]") that read the given DPs, or None (not known)."""
        if dps is None:
            return None
        dps, found = {str(dp) for dp in dps}, []
        for index, _, items in self._layout(model):
            for item, mapping, _ in items:
                read = {str(rule if isinstance(rule, str) else rule.get("dp") if isinstance(rule, dict) else rule[0])
                        for name, rule in mapping.items() if name != "light"}
                if read & dps:
                    found.append("%s/%s%s" % (index, item.type, "" if item.instance == 1 else "#%s" % item.instance))
        return found

    # ---- writes to a sleeping sensor ------------------------------------------------------------------------

    def _prune_queue(self, device_id, dps):
        """A waiting write for a DP the sensor does not have (its button is not shown) is dropped: it would never go."""
        with self._lock:
            entry = self._queued.get(device_id)
            if entry is None or all(dp in dps for dp in entry["writes"]):
                return
            entry["writes"] = {dp: value for dp, value in entry["writes"].items() if dp in dps}
            entry["targets"] = {dp: entry["targets"][dp] for dp in entry["writes"] if dp in entry["targets"]}
            if not entry["writes"]:
                self._queued.pop(device_id, None)
                entry = None
            kept = self._kept(entry)
        self._reports.set(device_id, "queued", kept)

    def _waiting(self, device_id):
        with self._lock:
            return dict((self._queued.get(device_id) or {}).get("writes") or {})

    def _queued_addresses(self, device_id):
        with self._lock:
            targets = (self._queued.get(device_id) or {}).get("targets") or {}
            return list(dict.fromkeys(targets.values())) or None

    @staticmethod
    def _kept(entry):
        """A waiting write's form on the disk (None: nothing waits)."""
        return {"writes": dict(entry["writes"]), "targets": dict(entry["targets"])} if entry else None

    def _queue(self, device, address, dp, value):
        """A write to a sleeping sensor: kept (on the disk too) and sent when it wakes; the last one asked wins."""
        text = "%s/%s%s" % (address.channel, address.capability, "" if address.instance == 1 else "#%s" % address.instance)
        with self._lock:
            entry = self._queued.setdefault(device["id"], {"writes": {}, "targets": {}})
            entry["writes"][str(dp)] = value
            entry["targets"][str(dp)] = text
            kept = self._kept(entry)
        self._reports.set(device["id"], "queued", kept)

    def _send_queued(self, device, link):
        """It woke: the writes asked while it slept, in their order. What was sent is returned (its new DPs); one
        that fails (it fell asleep again) stays for the next wake with the rest."""
        sent = {}
        for dp, value in self._waiting(device["id"]).items():
            try:
                link.set_dp(dp, value)
            except DriverError:
                break
            sent[dp] = value
        with self._lock:
            entry = self._queued.get(device["id"])
            if entry is not None:
                for dp in sent:
                    entry["writes"].pop(dp, None)
                    entry["targets"].pop(dp, None)
                if not entry["writes"]:
                    self._queued.pop(device["id"], None)
                    entry = None
            kept = self._kept(entry)
        self._reports.set(device["id"], "queued", kept)
        return sent

    def _build(self, device, model, dps, keep_all=False, waiting=None):
        """waiting: a sleeping sensor's writes not sent yet, shown as if done (what it was told to become)."""
        sleeper = self.sleeps(model)
        shown = {**dps, **(waiting or {})}
        channels = []
        for index, label, items in self._layout(model, self.spec_of(device)):
            kept = []
            for item, mapping, actions in items:
                if not mapping and actions:  # a button (a consumable's reset, a remote's key): nothing to read
                    if sleeper and not keep_all and any(str(dp) not in dps for writes in actions.values() for dp in writes):
                        continue  # a sensor's button for a DP it does not have (a smoke detector without a self-test)
                    item.state = {}
                    kept.append(item)
                    continue
                if "light" in mapping:  # a light: its colour and brightness depend on its mode
                    state = protocol.light_state(dps, mapping["light"])
                    item.options = dict(item.options, color_modes=protocol.light_modes(dps, mapping["light"]))
                    empty = {"on": None}
                else:
                    state = protocol.state_from_dps(shown, mapping)
                    empty = {name: None for name in mapping}
                if state is None and not keep_all:
                    continue
                item.state = state or empty
                if item.type == "vacuum" and item.state.get("error"):
                    item.state["activity"] = "error"  # a fault wins over what it was doing
                kept.append(item)
            if not kept and not keep_all:
                continue  # a socket the strip does not have (a 3-socket one has no 4th)
            # A channel of its own (a vacuum's remote control) is named by what it is; the main one by the device.
            channels.append(Channel(index, kept, name=label if label and index != 1 else device.get("name"), label=label))
        return DeviceModel(device["id"], self.id, channels, model=model["name"], online=True)

    # ---- commands -------------------------------------------------------------------------------------------

    def _scenes_state(self, device):
        """The Tuya app's tap-to-run scenes (through the kept cloud account): a button each, on one channel; a scene's
        button keeps its number (from its id), so an automation that presses it keeps pressing the same scene."""
        model = self.model_for(None, None, SCENES)
        try:
            scenes = self.setup(device).scenes()
        except DriverError as error:
            return DeviceModel(device["id"], self.id, [], model=model["name"], online=False, problem=error.code)
        buttons, known = [], {}
        for scene in sorted(scenes, key=lambda item: item["name"].casefold()):
            instance = scene_instance(scene["id"])
            known[instance] = scene
            # A scene runs at once when pressed (no "are you sure": it is what the app's button does too).
            button = capability_from({"type": "button", "instance": instance, "label": scene["name"], "confirm": False},
                                     "models.json")
            button.state = {}
            buttons.append(button)
        self._raw[device["id"]] = {"scenes": known}
        return DeviceModel(device["id"], self.id, [Channel(1, buttons, name=device.get("name"))] if buttons else [],
                           model=model["name"], online=True)

    def _target(self, device, address):
        model = self.model_for(device.get("product"), self._raw.get(device["id"]), device.get("category"))
        for index, _, items in self._layout(model, self.spec_of(device)):
            if index != address.channel:
                continue
            for item, mapping, actions in items:
                if item.type == address.capability and item.instance == address.instance:
                    return item, mapping, actions
        raise DriverError("unsupported", "%s has no %s" % (device["id"], address))

    def execute(self, device, address, command):
        if device.get("category") == SCENES:  # one of the app's scenes run (its button pressed)
            scene = ((self._raw.get(device["id"]) or {}).get("scenes") or {}).get(address.instance)                 if address.channel == 1 else None
            if scene is None or address.capability != "button" or command.get("action") != "press":
                raise DriverError("unsupported", "no such scene")
            self.setup(device).run_scene(scene)
            return {}
        item, mapping, actions = self._target(device, address)
        link = self.setup(device)
        # Asleep (off the network): the write waits for its next wake (shown as such), as the maker's cloud does.
        queue = address if device["id"] in self._sleepers and not self.awake(device["id"]) else None
        if "action" in command:
            self.catalog.check_action(item, command["action"], command.get("args") or {})
            writes = actions.get(command["action"])
            if not writes:
                raise DriverError("unsupported", "%s cannot %s on this model" % (item.type, command["action"]))
            for dp, value in writes.items():  # in their order (a mode first, then the start)
                self._write(device, link, dp, value, queue)
            return {}
        if "set" not in command:
            raise DriverError("unsupported", "%s has no actions here" % item.type)
        values = self.catalog.check_set(item, command["set"])
        if "light" in mapping:
            for dp, value in protocol.light_writes(values, self._raw.get(device["id"]) or {}, mapping["light"]):
                self._write(device, link, dp, value, queue)
            return dict(values)
        for name, value in values.items():
            dp = protocol.dp_of(mapping, name)
            if dp is None:
                raise DriverError("unsupported", "%s.%s cannot be set on this model" % (item.type, name))
            self._write(device, link, dp, protocol.write_value(mapping, name, value, self._raw.get(device["id"])), queue)
        return dict(values)

    def forget(self, device_id):
        super().forget(device_id)
        self._raw.pop(device_id, None)  # its last DPs too (a new device under the id starts afresh)
        for kept in (self._heard_at, self._tried, self._woke, self._wake_start, self._queued):
            kept.pop(device_id, None)
        # A sleeping sensor's report kept on the disk stays: the controller makes every link again when it starts.

    def removed(self, device_id):
        """The device was removed (or another one comes under its id): its kept report goes too."""
        self.forget(device_id)
        self._reports.forget(device_id)

    def _write(self, device, link, dp, value, queue=None):
        """One DP written; kept as the device's last known value (the next write in a row builds on it). queue: the
        address written, when the device sleeps (the write waits for its wake)."""
        if queue is not None:
            self._queue(device, queue, dp, value)  # shown over what it told until sent; not what it told
            return
        link.set_dp(dp, value)
        self._raw.setdefault(device["id"], {})[dp] = value

    # ---- finding and adding ---------------------------------------------------------------------------------

    def discover(self, match):
        """An announcement ({"udp": {"gwId", "ip", "version", "productKey"}}) -> a candidate to add."""
        heard = match.get("udp") if isinstance(match, dict) else None
        if isinstance(heard, dict) and isinstance(heard.get("data"), (bytes, bytearray)):
            decoded = protocol.decode_broadcast(bytes(heard["data"]))  # a packet as the discovery service hears it
            heard = dict(decoded, ip=heard.get("ip") or decoded.get("ip")) if decoded else None
        if not isinstance(heard, dict) or not protocol.valid_address(heard.get("gwId")):
            return None
        version = str(heard.get("version") or "")
        model = self.model_for(heard.get("productKey"))
        return {"driver": self.id, "address": heard["gwId"], "ip": heard.get("ip"),
                "version": version if version in protocol.VERSIONS else None,
                "product": heard.get("productKey"), "model": model["name"] if model else None}

    def pair_step(self, step, data):
        if not isinstance(data, dict) or not protocol.valid_address(data.get("address")):
            return PairStep("error", code="invalid_value")
        if step == "confirm_device":
            return PairStep("next", step="credentials", data={"address": data["address"]})
        if step == "credentials":
            if not protocol.valid_key(data.get("key")):
                return PairStep("error", code="invalid_value")
            # The key goes into the controller's own record only; it is never sent back to the browser.
            return PairStep("done", data={"driver": self.id, "address": data["address"], "key": data["key"],
                                          "ip": data.get("ip"), "version": data.get("version")})
        return PairStep("error", code="unsupported")

    def diagnostics(self, device):
        model = self.model_for(device.get("product"), self._raw.get(device["id"]), device.get("category"))
        return diagnostics.collect(self.id, model["name"] if model else None, device,
                                   self._links.get(device["id"]), self._raw.get(device["id"]))
