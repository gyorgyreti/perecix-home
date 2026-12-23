"""Triones / HappyLighting Bluetooth LED strips (advertised as "Triones-…", "LEDBlue…", "LEDBLE…").

Folder layout per docs/driver-standard.md: protocol.py (bytes), connection.py (Bluetooth), driver.py (the
`light` capability), mock.py, diagnostics.py, manifest.json, models.json, strings.hu.json, fixtures/, NOTES.md.

The names below keep today's callers (real_devices.py) working until they move to the driver host.
"""

from drivers.triones.connection import (  # noqa: F401
                                        CONNECTION_IDLE_SECONDS,
                                        Controller,
                                        Runner,
                                        TrionesError,
                                        apply,
                                        available,
                                        read_state,
                                        scan,
)
from drivers.triones.protocol import (  # noqa: F401
                                        COLORS,
                                        EFFECT_OF_MODE,
                                        EFFECTS,
                                        NAME_PREFIXES,
                                        STATUS_COMMAND,
                                        color_command,
                                        effect_speed,
                                        hex_color,
                                        looks_like_triones,
                                        mode_command,
                                        parse_color,
                                        parse_status,
                                        platform_speed,
                                        power_command,
                                        split_brightness,
                                        white_command,
                                        with_brightness,
)

DRIVER = "triones"
