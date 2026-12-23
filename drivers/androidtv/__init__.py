"""Android TV / Google TV over the network (remote protocol v2, pairing, Cast, mDNS), no extra package.

Folder layout per docs/driver-standard.md: protocol.py (messages, formats), connection.py (TLS links, Cast,
finding), driver.py (the `media` capability), mock.py, diagnostics.py, manifest.json, models.json,
strings.hu.json, fixtures/, NOTES.md.

The names below keep today's callers (real_devices.py) working until they move to the driver host.
"""

from drivers.androidtv.connection import (  # noqa: F401
                                          DRIVER,
                                          SOCKET_TIMEOUT,
                                          Pairing,
                                          Remote,
                                          TvError,
                                          cast_set_volume,
                                          cast_status,
                                          cast_wake,
                                          find,
)
from drivers.androidtv.protocol import (  # noqa: F401
                                          APP_NAMES,
                                          APPS,
                                          CAST_PORT,
                                          KEYCODES,
                                          PAIRING_PORT,
                                          REMOTE_PORT,
                                          SERVICE_CAST,
                                          SERVICE_REMOTE,
                                          _hex_bytes,
                                          _parse_mdns,
                                          _tvs,
                                          _varint,
                                          decode,
                                          encode,
                                          new_certificate,
                                          pairing_secret,
                                          valid_address,
                                          valid_credentials,
)
