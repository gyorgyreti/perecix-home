"""The device model every driver reports: a device has channels, a channel has capability instances."""

from dataclasses import dataclass, field

CATEGORIES = ("main", "config", "diagnostic")


@dataclass
class CapabilityInstance:
    type: str                       # from the catalogue, e.g. "light" or "sensor:temperature"
    instance: int = 1               # two of the same on one channel: 1, 2, ...
    device_class: str | None = None
    category: str = "main"
    assumed: bool = False           # the device cannot report this state back (IR, some BLE devices)
    options: dict = field(default_factory=dict)   # e.g. {"color_modes": ["rgb"], "effects": [...]}
    state: dict = field(default_factory=dict)     # property -> value, nothing else
    # What the device itself calls this part ("switch:0", a Hue light's id): another home system knows it by the same,
    # so a scene or an automation finds it again there (server/ha_features.py). Never needed to use the device.
    native: str | None = None

    def to_dict(self):
        value = {"type": self.type, "category": self.category, "state": dict(self.state)}
        if self.instance != 1:
            value["instance"] = self.instance
        if self.device_class:
            value["device_class"] = self.device_class
        if self.assumed:
            value["assumed"] = True
        if self.options:
            value["options"] = {key: list(item) if isinstance(item, (list, tuple)) else item
                                for key, item in self.options.items()}
        if self.native:
            value["native"] = self.native
        return value


@dataclass
class Channel:
    index: int                      # stable, from 1; the maker's own name ("l1", "left") is only a label
    capabilities: list = field(default_factory=list)
    name: str | None = None
    room: str | None = None
    label: str | None = None

    def to_dict(self):
        value = {"index": self.index, "capabilities": [item.to_dict() for item in self.capabilities]}
        for key in ("name", "room", "label"):
            if getattr(self, key):
                value[key] = getattr(self, key)
        return value


@dataclass
class DeviceModel:
    id: str
    driver: str
    channels: list = field(default_factory=list)
    model: str | None = None
    firmware: str | None = None
    online: bool | None = None
    problem: str | None = None      # an error code while it cannot be read (e.g. auth_failed)
    reported_at: float | None = None  # when the device last reported (a sleeping one: its last wake); None: now
    queued: list | None = None      # a sleeping device's writes waiting for its wake: "channel/capability[#instance]"
    reported: list | None = None    # what its last report held ("channel/capability[#instance]"); None: not told
    reports: list | None = None     # its reports since the last read [(when, DeviceModel)] (a cloud's log); None: not told

    def capability(self, address):
        """The capability instance an address points at, or None."""
        for channel in self.channels:
            if channel.index == address.channel:
                for item in channel.capabilities:
                    if item.type == address.capability and item.instance == address.instance:
                        return item
        return None

    def to_dict(self):
        value = {"id": self.id, "driver": self.driver, "channels": [item.to_dict() for item in self.channels]}
        for key in ("model", "firmware", "online", "problem"):
            if getattr(self, key) is not None:
                value[key] = getattr(self, key)
        return value
