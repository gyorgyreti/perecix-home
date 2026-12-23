"""4moms mamaRoo: the Bluetooth link (bleak). One lasting connection per swing: the swing reports its state about
once a second by itself, the link keeps the newest report, so reading the state costs nothing; commands go
through the controller's shared Bluetooth runner (one device at a time, user commands first).

The mamaRoo 4 needs no pairing and keeps the connection. Its address may be unknown to a fresh Bluetooth stack
(or change): then it is looked for by its name among the swings in range (when exactly one is in range).
Needs the `bleak` package (imported when used).
"""

import asyncio
import threading
import time

from drivers._core.driver import Connection
from drivers._core.errors import DriverError
from drivers.mamaroo import protocol

CONNECT_SECONDS = 15
REPORT_WAIT_SECONDS = 4
FRESH_SECONDS = 3  # a report this old is the state now (the swing reports every second)
CHANGE_FIELDS = ("pattern", "speed", "track", "volume", "power", "motion", "sound", "stopping")


def _bleak():
    try:
        import bleak
        return bleak
    except ImportError:
        raise DriverError("unsupported", "the bleak package is not installed")


def available():
    try:
        import bleak  # noqa: F401
        return True
    except ImportError:
        return False


class OwnRunner:
    """A Bluetooth loop of its own (the command line, a test): the controller passes its shared runner instead."""

    def __init__(self):
        self.loop = asyncio.new_event_loop()
        threading.Thread(target=self.loop.run_forever, daemon=True, name="mamaroo-bluetooth").start()

    def run(self, coroutine, timeout=30, priority=False):
        return asyncio.run_coroutine_threadsafe(coroutine, self.loop).result(timeout)


async def scan(seconds=8):
    """The swings in range: [{"address", "name", "rssi"}], strongest first."""
    bleak = _bleak()
    found = await bleak.BleakScanner.discover(timeout=seconds, return_adv=True)
    swings = [{"address": device.address, "name": advertisement.local_name or device.name, "rssi": advertisement.rssi,
               "device": device}
              for device, advertisement in found.values()
              if protocol.looks_like_mamaroo(advertisement.local_name or device.name)
              or protocol.SERVICE in [uuid.lower() for uuid in advertisement.service_uuids or []]]
    return sorted(swings, key=lambda item: -(item["rssi"] or -999))


class MamarooConnection(Connection):
    """One swing: `status()` the newest report (fields as protocol.parse_report gives them), `send(commands)`
    writes [(field, value)]. Listeners hear a report whenever something but the auto-off countdown changed."""

    def __init__(self, address, runner=None):
        super().__init__()
        self.address = address
        self.runner = runner or OwnRunner()
        self.client = None
        self.latest = None       # the newest report's fields
        self.latest_at = 0.0
        self.unknown = None      # the newest message we do not read (0x44), for the diagnostics
        self._report = None      # an asyncio.Event on the Bluetooth loop: a report came

    # ---- the Bluetooth side (runs on the runner's loop) ------------------------------------------------------

    def _heard(self, _characteristic, data):
        data = bytes(data)
        fields = protocol.parse_report(data)
        if fields is None:
            self.unknown = data.hex(" ")
            return
        before = self.latest
        self.latest, self.latest_at = fields, time.monotonic()
        if self._report is not None:
            self._report.set()
        if before is None or any(before[key] != fields[key] for key in CHANGE_FIELDS):
            # Told on a thread of its own: a listener may read the state again (through the runner, this loop).
            threading.Thread(target=self.notify, args=(fields,), daemon=True).start()

    def _gone(self, _client):
        self.client = None

    async def _find(self):
        bleak = _bleak()
        device = await bleak.BleakScanner.find_device_by_address(self.address, timeout=CONNECT_SECONDS)
        if device is not None:
            return device
        swings = await scan(6)
        if len(swings) == 1:
            return swings[0]["device"]  # its address changed (or this Bluetooth stack never saw it): the one in range
        raise DriverError("unreachable", "no mamaRoo answers at %s" % self.address)

    async def _ensure(self):
        if self.client is not None and self.client.is_connected:
            return
        bleak = _bleak()
        self._report = asyncio.Event()
        device = await self._find()
        client = bleak.BleakClient(device, timeout=CONNECT_SECONDS, disconnected_callback=self._gone)
        try:
            await client.connect()
            await client.start_notify(protocol.CONTROL, self._heard)
        except DriverError:
            raise
        except Exception as error:  # bleak's errors differ by system
            try:
                await client.disconnect()
            except Exception:
                pass
            raise DriverError("unreachable", str(error))
        self.client = client

    async def _status(self, fresh):
        await self._ensure()
        if self.latest is None or time.monotonic() - self.latest_at > fresh:
            self._report.clear()
            try:
                await asyncio.wait_for(self._report.wait(), REPORT_WAIT_SECONDS)
            except asyncio.TimeoutError:
                raise DriverError("timeout", "the swing sent no report")
        return dict(self.latest)

    async def _send(self, commands):
        await self._ensure()
        for field, value in commands:
            await self.client.write_gatt_char(protocol.CONTROL, protocol.command(field, value), response=True)
        self._report.clear()
        try:
            await asyncio.wait_for(self._report.wait(), REPORT_WAIT_SECONDS)  # the swing's answer: its next report
        except asyncio.TimeoutError:
            pass
        await asyncio.sleep(0.3)  # several commands: the report after the last one
        return dict(self.latest) if self.latest else None

    async def _close(self):
        client, self.client = self.client, None
        if client is not None:
            try:
                await client.disconnect()
            except Exception:
                pass

    # ---- the controller's side (threads) ---------------------------------------------------------------------

    def _run(self, coroutine, timeout, priority):
        try:
            return self.runner.run(coroutine, timeout, priority=priority)
        except DriverError:
            raise
        except Exception as error:  # a timeout of the runner, a backend error
            self.client = None
            raise DriverError("unreachable", str(error) or type(error).__name__)

    def connect(self):
        self.status()

    def close(self):
        if self.client is not None:
            try:
                self.runner.run(self._close(), 10)
            except Exception:
                self.client = None

    @property
    def available(self):
        return self.client is not None and time.monotonic() - self.latest_at < 10

    def status(self, timeout=30):
        """The newest report's fields; from memory while the link is up and the report fresh."""
        if self.client is not None and self.latest is not None and time.monotonic() - self.latest_at <= FRESH_SECONDS:
            return dict(self.latest)
        return self._run(self._status(FRESH_SECONDS), timeout, False)

    def send(self, commands, timeout=30):
        """Writes the commands in order -> the report after them (fields)."""
        return self._run(self._send(list(commands)), timeout, True)
