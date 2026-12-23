"""Tuya WiFi devices (Smart Life / Tuya Smart app) over their local protocol, without the Tuya cloud.

Folder layout per docs/driver-standard.md: protocol.py (broadcasts, DP rules), connection.py (network, plug
link, cloud key fetch), driver.py (capabilities from models.json), mock.py, diagnostics.py, manifest.json,
models.json, strings.hu.json, fixtures/, NOTES.md.

The names below keep today's callers (real_devices.py) working until they move to the driver host.
"""

from drivers.tuya.connection import (  # noqa: F401
                                     CLOUD_REGIONS,
                                     CLOUD_SECONDS,
                                     SOCKET_TIMEOUT,
                                     CloudLink,
                                     Discovery,
                                     Plug,
                                     TuyaError,
                                     _cloud_error,
                                     available,
                                     cloud_keys,
)
from drivers.tuya.protocol import (  # noqa: F401
                                     DP_CURRENT,
                                     DP_POWER,
                                     DP_SWITCH,
                                     DP_VOLTAGE,
                                     UDP_KEY,
                                     UDP_PORTS,
                                     VERSIONS,
                                     decode_broadcast,
                                     dp_spec,
                                     valid_address,
                                     valid_key,
)

DRIVER = "tuya"
