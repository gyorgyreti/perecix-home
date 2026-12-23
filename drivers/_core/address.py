"""The structured address of one capability (or one of its properties): device -> channel -> capability.

The text form (`d-123/2/switch`, `d-123/2/switch/on`, `d-9/1/sensor:temperature#2/value`) is only for display
and URLs; code passes `Address` objects or their dict form and never parses names apart.
"""

import builtins
import re
from dataclasses import dataclass

DEVICE_ID = re.compile(r"[A-Za-z0-9][A-Za-z0-9_-]{0,63}")
CAPABILITY = re.compile(r"[a-z][a-z_]{0,31}(:[a-z][a-z0-9_]{0,31})?")
PROPERTY = re.compile(r"[a-z][a-z0-9_]{0,31}")
# A Hue Bridge: lights by number, rooms from 1000, sensors from 2000, the bridge 3000, MotionAware areas from 4001,
# a gradient light's points from 5000.
MAX_CHANNEL = 8192
MAX_INSTANCE = 1024


@dataclass(frozen=True)
class Address:
    device: str
    channel: int
    capability: str
    instance: int = 1
    property: str | None = None

    def __post_init__(self):
        if not isinstance(self.device, str) or not DEVICE_ID.fullmatch(self.device):
            raise ValueError("Invalid device id in address")
        if type(self.channel) is not int or not 1 <= self.channel <= MAX_CHANNEL:
            raise ValueError("Invalid channel in address")
        if not isinstance(self.capability, str) or not CAPABILITY.fullmatch(self.capability):
            raise ValueError("Invalid capability in address")
        if type(self.instance) is not int or not 1 <= self.instance <= MAX_INSTANCE:
            raise ValueError("Invalid capability instance in address")
        if self.property is not None and (not isinstance(self.property, str) or not PROPERTY.fullmatch(self.property)):
            raise ValueError("Invalid property in address")

    @builtins.property  # (the field `property` hides the built-in here)
    def base(self):
        """The catalogue type of the capability: `sensor` for `sensor:temperature`."""
        return self.capability.split(":", 1)[0]

    def capability_address(self):
        """The same address without the property."""
        return Address(self.device, self.channel, self.capability, self.instance)

    def with_property(self, name):
        return Address(self.device, self.channel, self.capability, self.instance, name)

    def __str__(self):
        capability = self.capability if self.instance == 1 else "%s#%d" % (self.capability, self.instance)
        text = "%s/%d/%s" % (self.device, self.channel, capability)
        return text + "/" + self.property if self.property else text

    def to_dict(self):
        value = {"device": self.device, "channel": self.channel, "capability": self.capability}
        if self.instance != 1:
            value["instance"] = self.instance
        if self.property:
            value["property"] = self.property
        return value

    @classmethod
    def from_dict(cls, value):
        if not isinstance(value, dict) or not set(value) <= {"device", "channel", "capability", "instance", "property"}:
            raise ValueError("Invalid address")
        return cls(value.get("device"), value.get("channel"), value.get("capability"), value.get("instance", 1),
                   value.get("property"))

    @classmethod
    def parse(cls, text):
        """The text form back into an address (only for URLs and display input)."""
        if not isinstance(text, str) or len(text) > 200:
            raise ValueError("Invalid address")
        parts = text.split("/")
        if len(parts) not in (3, 4) or not parts[1].isdigit() or parts[1].startswith("0"):
            raise ValueError("Invalid address")
        capability, _, instance = parts[2].partition("#")
        if instance and (not instance.isdigit() or instance.startswith("0")):
            raise ValueError("Invalid address")
        return cls(parts[0], int(parts[1]), capability, int(instance) if instance else 1,
                   parts[3] if len(parts) == 4 else None)
