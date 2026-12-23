"""Google Cast: the capability layer. Channel 1 is the device's `media` (volume, mute, the app and what it plays,
playback); a speaker group has a channel more for each member speaker (its own volume and mute).

What the device does next is pushed by it over the lasting link: `on_update(device_id)` (set by the controller) is
called then, so the new state is read without polling. "on" means something runs on it (an app is cast to it).
"""

import os
import re
import threading
import time

from drivers._core.catalog import default_catalog
from drivers._core.driver import Driver, PairStep
from drivers._core.errors import DriverError
from drivers._core.model import Channel, DeviceModel
from drivers._core.schema import capability_from
from drivers.cast import diagnostics, protocol

URL = re.compile(r"https?://[^\s]{1,190}")
CHIME = re.compile(r"chime:([a-z_]{1,20})")
CLIP = re.compile(r"clip:([0-9a-f]{32})")  # a spoken announcement the central made (drivers/_core/clips.py)
CLASSES = ("speaker", "tv", "display", "group")
BACKDROP = "E8C28D3C"  # the idle screen: starting it wakes a TV from standby
IGNORE_CEC = "ignore_cec"  # kept by the controller for a TV ("remember"): its HDMI-CEC input news is not believed
PLAYING = ("playing", "paused", "buffering")


def cast_id(device):
    """The device's own Cast id: its address (a simulated one's address is the simulated one: its "cast_id")."""
    return device.get("cast_id") or device.get("address")


class CastDriver(Driver):
    FOLDER = os.path.dirname(os.path.abspath(__file__))

    def __init__(self, connection_factory=None, status_factory=None, catalog=None, log=print):
        """connection_factory(record) -> a connection like CastConnection; status_factory(ip) -> the receiver
        status of a device being added. By default the network ones."""
        super().__init__()
        self.catalog = catalog or default_catalog()
        self._factory, self._status_factory, self._log = connection_factory, status_factory, log
        self._links = {}
        self._members = {}   # device id -> {member's Cast id: channel index} (stable while the controller runs)
        self._records = {}   # device id -> its record (a group's news is a member speaker's too: CAST-18)
        self._ignore_cec = {}  # device id -> "ignore the TV's input" just set (before its record brings it back)
        self._lock = threading.Lock()
        self.on_update = None  # on_update(device_id): the device told something new
        self._chimes = None    # the controller's own sounds, served when first asked for (chime.py)

    # ---- the link -------------------------------------------------------------------------------------------

    @staticmethod
    def device_class(device):
        kind = device.get("class")
        return kind if kind in CLASSES else protocol.device_class(device.get("model") or device.get("product"), None)

    def setup(self, device):
        with self._lock:
            self._records[device["id"]] = device
            link = self._links.get(device["id"])
            if link is not None and getattr(link, "ip", device["ip"]) != device["ip"]:
                link.close()  # the device moved to another address
                link = None
            if link is None:
                if self._factory:
                    link = self._factory(device)
                else:
                    from drivers.cast.connection import CastConnection
                    link = CastConnection(device["ip"], device.get("port"), group=self.device_class(device) == "group",
                                          log=self._log)
                link.on_change(lambda state, device_id=device["id"]: self._changed(device_id))
                self._links[device["id"]] = link
                link.connect()
            return link

    def forget(self, device_id):
        with self._lock:
            self._records.pop(device_id, None)
            self._ignore_cec.pop(device_id, None)
            link = self._links.pop(device_id, None)
        if link is not None:
            link.close()

    def _changed(self, device_id):
        if not self.on_update:
            return
        told = [device_id]
        with self._lock:
            link = self._links.get(device_id)
            members = {member.get("id") for member in (getattr(link, "state", None) or {}).get("members") or []}
            told += [other for other, record in self._records.items() if other != device_id and cast_id(record) in members]
        for each in told:  # a group's news: its member speakers show what it plays (CAST-18)
            try:
                self.on_update(each)
            except Exception as error:  # the controller's problem must not stop the link's thread
                self._log("cast %s: update failed (%s)" % (each, error))

    def _shown_group(self, device, state):
        """(the group's record, its link's state) when this device shows what a group plays: it is not a group,
        plays nothing itself, and a group on this controller with it among its members plays (or is paused). As in
        Home Assistant: such a member speaker shows its group's media and takes its playback commands."""
        if self.device_class(device) == "group" or ((state.get("receiver") or {}).get("app_id")
                                                    and (state.get("media") or {}).get("playback") in PLAYING):
            return None
        own = cast_id(device)
        with self._lock:
            found = [(self._records.get(other), getattr(link, "state", None) or {}) for other, link in self._links.items()
                     if other != device["id"] and other in self._records]
        for record, state in found:
            if any(member.get("id") == own for member in state.get("members") or []) \
                    and (state.get("media") or {}).get("playback") in PLAYING \
                    and (state.get("receiver") or {}).get("app_id"):
                return record, state
        return None

    def model_for(self, device):
        kind = self.device_class(device)
        return next(model for model in self.models["models"] if model["match"]["class"] == kind)

    def _media(self, model):
        return capability_from(model["channels"][0]["capabilities"][0], "models.json")

    # ---- state ----------------------------------------------------------------------------------------------

    def read_state(self, device):
        link = self.setup(device)
        model = self.model_for(device)
        kind = self.device_class(device)
        state = getattr(link, "state", None) or {}
        receiver, media = state.get("receiver") or {}, state.get("media") or {}
        group = self._shown_group(device, state)
        if group is not None:  # what its group plays (CAST-18); its own volume stays its own
            state = dict(group[1], receiver=dict(receiver, app=group[1]["receiver"].get("app"),
                                                 app_id=group[1]["receiver"].get("app_id")))
            media, receiver = state.get("media") or {}, state["receiver"]
        item = self._media(model)
        position = media.get("position")
        if media.get("playback") == "playing" and position is not None and state.get("media_at"):
            position = round(position + time.time() - state["media_at"], 1)  # it moved on since the status came
            if media.get("duration"):
                position = min(position, media["duration"])
        item.options = dict(item.options, supported=media.get("supported") or [])
        # "on": something runs on it; a TV or a display is on too while it is out of standby (its idle screen).
        awake = kind in ("tv", "display") and receiver.get("standby") is False
        on = bool(receiver.get("app_id")) or awake if receiver else None
        # A TV's HDMI-CEC: not shown on the TV (off, or another input) is off, as Home Assistant has it, unless the
        # TV tells it wrong and the user chose to ignore it (CAST-17).
        ignore_cec = kind == "tv" and self._ignores_cec(device)
        if kind == "tv" and receiver.get("active_input") is False and not ignore_cec:
            on = False
        item.state = {
            "on": on, "volume": receiver.get("volume"),
            "muted": receiver.get("muted"), "app": receiver.get("app"), "source": None,
            "playback": media.get("playback") if receiver.get("app_id") else None,
            **{name: media.get(name) for name in ("title", "artist", "album", "image", "duration")},
            "position": position}
        capabilities = [item]
        if kind == "tv":
            setting = capability_from(model["channels"][0]["capabilities"][1], "models.json")
            setting.state = {"value": ignore_cec}
            capabilities.append(setting)
        channels = [Channel(1, capabilities, name=device.get("name"))]
        names = device.get("channel_names") or {}
        for member in state.get("members") or []:
            index = self._member_channel(device["id"], member["id"])
            speaker = capability_from({"type": "media", "device_class": "speaker"}, "cast")
            speaker.options = dict(speaker.options, supported=["volume", "mute"])  # a member takes its volume only
            speaker.state = {"on": None, "volume": member.get("volume"), "muted": member.get("muted"), "app": None,
                             "source": None}
            channels.append(Channel(index, [speaker], name=names.get(str(index)) or member.get("name"), label=member["id"]))
        return DeviceModel(device["id"], self.id, channels, model=model["name"], online=bool(link.available),
                           problem=None if link.available else getattr(link, "error", None) or "unreachable")

    def _ignores_cec(self, device):
        with self._lock:
            return bool(self._ignore_cec.get(device["id"], device.get(IGNORE_CEC, False)))

    def _member_channel(self, device_id, member_id):
        with self._lock:
            known = self._members.setdefault(device_id, {})
            if member_id not in known:
                known[member_id] = max(list(known.values()) + [1]) + 1
            return known[member_id]

    # ---- commands -------------------------------------------------------------------------------------------

    def execute(self, device, address, command):
        link = self.setup(device)
        if address.capability == "binary" and address.channel == 1 and self.device_class(device) == "tv":
            setting = self.read_state(device).channels[0].capabilities[1]
            value = self.catalog.check_set(setting, command.get("set"))["value"]
            with self._lock:
                self._ignore_cec[device["id"]] = bool(value)
            self._changed(device["id"])
            return {"value": bool(value), "remember": {IGNORE_CEC: bool(value)}}
        if address.capability != "media":
            raise DriverError("unsupported", "a Cast device has media channels only")
        if address.channel != 1:
            return self._member(device, link, address.channel, command)
        item = self.read_state(device).channels[0].capabilities[0]
        group = self._shown_group(device, getattr(link, "state", None) or {})
        own = link
        if group is not None:  # a member speaker showing its group: its playback is the group's, its volume its own
            link = self.setup(group[0])
        if "action" in command:
            action = command["action"]
            args = self.catalog.check_action(item, action, command.get("args") or {})
            if action in ("key", "launch"):
                raise DriverError("unsupported", "a Cast device has no remote keys or app shortcuts")
            if action == "play_media":
                url, title = self._playable(device, args["url"], args["title"] or None)
                image = args.get("image") or None
                if image and not URL.fullmatch(image):
                    raise DriverError("invalid_value", "a picture is an http(s) address")
                link.load(url, title, image)
            elif action == "stop" and item.state.get("playback") not in ("playing", "paused", "buffering"):
                link.stop_app()
            else:
                if action not in ("play", "stop") and action not in item.options.get("supported", []):
                    raise DriverError("unsupported", "what plays now cannot %s" % action)
                link.media({"play": "PLAY", "pause": "PAUSE", "stop": "STOP", "next": "QUEUE_NEXT",
                            "previous": "QUEUE_PREV", "seek": "SEEK"}[action],
                           **({"currentTime": max(0.0, float(args["position"]))} if action == "seek" else {}))
            return {}
        values = self.catalog.check_set(item, command.get("set"))
        if "volume" in values or "muted" in values:
            own.set_volume(values.get("volume"), values.get("muted"))
        if "on" in values and values["on"] != item.state.get("on"):
            if not values["on"]:
                if not item.state.get("app"):
                    raise DriverError("unsupported", "nothing runs on it: a TV goes to standby with its own remote")
                link.stop_app()
            elif item.state.get("playback") == "paused":
                link.media("PLAY")
            elif self.device_class(device) in ("tv", "display"):
                link.wake(BACKDROP)
            else:
                raise DriverError("unsupported", "a speaker is switched on by casting to it")
        return dict(values)

    def _playable(self, device, url, title):
        """(url, title) the device can fetch: an http(s) address as it is, "chime:<name>" and "clip:<id>" served by the
        controller."""
        sound, clip = CHIME.fullmatch(url), CLIP.fullmatch(url)
        if sound or clip:
            from drivers.cast import chime
            from drivers.cast.connection import split_address
            if sound and sound.group(1) not in chime.SOUNDS:
                raise DriverError("invalid_value", "no such sound %r" % sound.group(1))
            if self._chimes is None:
                self._chimes = chime.ChimeServer()
            host = split_address(device["ip"], device.get("port"))[0]
            if sound:
                return self._chimes.url(sound.group(1), host), title or chime.TITLES[sound.group(1)]
            try:
                return self._chimes.clip_url(clip.group(1), host), title or chime.TITLES["announcement"]
            except KeyError:
                raise DriverError("invalid_value", "the announcement is gone (older than %d s)" % 600) from None
        if not URL.fullmatch(url):
            raise DriverError("invalid_value", "only an http(s) address or a sound can be played")
        return url, title

    def _member(self, device, link, index, command):
        member = next((channel for channel in self.read_state(device).channels if channel.index == index), None)
        if member is None or "set" not in command:
            raise DriverError("unsupported", "no such member speaker")
        values = self.catalog.check_set(member.capabilities[0], command["set"])
        if set(values) - {"volume", "muted"}:
            raise DriverError("unsupported", "a member speaker takes its volume only")
        link.set_member_volume(member.label, values.get("volume"), values.get("muted"))
        return dict(values)

    def live_write(self, device, address, value):
        if address.capability != "media" or address.channel != 1:
            raise DriverError("unsupported", "live volume is the device's own")
        values = self.catalog.check_set(self._media(self.model_for(device)), value, live=True)
        self.setup(device).send_volume(values["volume"])

    # ---- finding and adding ---------------------------------------------------------------------------------

    def discover(self, match):
        """The mDNS answers of one machine -> its Cast devices (a speaker may lead groups too); none for an Android
        TV (its own driver has it)."""
        found = match.get("mdns") if isinstance(match, dict) else None
        if not isinstance(found, dict) or not isinstance(found.get("records"), list):
            return []
        devices, tv = protocol.from_mdns(found["records"])
        if tv:
            return []
        return [{"driver": self.id, "address": item["id"], "name": item["name"], "model": item["model"],
                 "product": item["model"], "class": item["class"],
                 # A group has a port of its own on its leader: it travels with the address.
                 "ip": item["ip"] if item["port"] == protocol.PORT else "%s:%d" % (item["ip"], item["port"])}
                for item in devices]

    def pair_step(self, step, data):
        """confirm_device: the device is asked for its status (Cast needs no pairing and no key)."""
        if step != "confirm_device" or not isinstance(data, dict) or not isinstance(data.get("ip"), str) \
                or not protocol.DEVICE_ID.fullmatch(str(data.get("address") or "")):
            return PairStep("error", code="invalid_value")
        try:
            if self._status_factory:
                self._status_factory(data["ip"])
            else:
                from drivers.cast.connection import ask_status
                ask_status(data["ip"])
        except DriverError as error:
            return PairStep("error", code=error.code)
        model = data.get("model") if isinstance(data.get("model"), str) else None
        return PairStep("done", data={"driver": self.id, "address": data["address"], "ip": data["ip"],
                                      "model": (model or "")[:80] or None,
                                      "class": protocol.device_class(model, data.get("capabilities"))})

    def diagnostics(self, device):
        return diagnostics.collect(self.id, device, self._links.get(device["id"]))
