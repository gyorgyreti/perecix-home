"""Known faults of a model by firmware (models.json "quirks"): which of them hold for one device.

A quirk: {"id", "firmware" (optional, e.g. "<1.4", ">=1.2,<1.5"), "assumed" (optional), "description"}. Without a
firmware range it holds for every device of the model. The driver's code refers to a quirk only by its id
(`driver.quirk(model, "cover_profile", firmware)`), so a new faulty firmware is a line in models.json.
"""

import re

RANGE = re.compile(r"^\s*(<=|>=|<|>|==)\s*(\d+(?:\.\d+)*)\s*$")


def version(text):
    """"1.3.3", "20240625-122251/1.3.3-gbdfd9b3" or "GW2000A_V3.1.4" -> (1, 3, 3) / (3, 1, 4); None if none."""
    if not isinstance(text, str):
        return None
    found = re.findall(r"(\d+(?:\.\d+)+)", text)
    return tuple(int(part) for part in found[-1].split(".")) if found else None


def valid_range(spec):
    return isinstance(spec, str) and all(RANGE.match(part) for part in spec.split(","))


def in_range(firmware, spec):
    """Whether a firmware version text falls in a range like "<1.4" or ">=1.2,<1.5" (unknown firmware: no)."""
    have = version(firmware)
    if have is None:
        return False
    for part in spec.split(","):
        operator, wanted = RANGE.match(part).groups()
        wanted = tuple(int(item) for item in wanted.split("."))
        width = max(len(have), len(wanted))
        a, b = have + (0,) * (width - len(have)), wanted + (0,) * (width - len(wanted))
        if not {"<": a < b, "<=": a <= b, ">": a > b, ">=": a >= b, "==": a == b}[operator]:
            return False
    return True


def active(model, firmware=None):
    """The quirks of a model that hold for this firmware: [{"id", ...}]."""
    return [quirk for quirk in (model or {}).get("quirks", [])
            if "firmware" not in quirk or in_range(firmware, quirk["firmware"])]
