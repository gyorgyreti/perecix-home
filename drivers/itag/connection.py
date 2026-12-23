"""iTag key finders: the Bluetooth link (bleak). One lasting connection per tag (its button is heard only over a
live link); everything runs on the controller's shared Bluetooth runner (one device at a time, user commands first).

A tag out of range is not an error here: `status()` says {"connected": False} and the link is tried again at most
every RETRY_SECONDS, with a short search, so a tag in someone's pocket never holds up the other Bluetooth devices.
On every new connection the link-loss level the driver wants is written (the tag forgets it, and most tags beep loud
when the link drops). Needs the `bleak` package (imported when used).
"""

import asyncio
import threading
import time

from drivers._core.driver import Connection
from drivers._core.errors import DriverError
from drivers.itag import protocol

FIND_SECONDS = 10
CONNECT_SECONDS = 12
RETRY_SECONDS = 30
POLL_SECONDS = 1.0     # a button that cannot notify is read this often while the link is up
POLL_LOG_CHANGES = 30  # its first changes are logged (what this tag's button reads like)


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
        threading.Thread(target=self.loop.run_forever, daemon=True, name="itag-bluetooth").start()

    def run(self, coroutine, timeout=30, priority=False):
        return asyncio.run_coroutine_threadsafe(coroutine, self.loop).result(timeout)


async def scan(seconds=8):
    """The tags in range: [{"address", "name", "rssi", "services"}], strongest first."""
    bleak = _bleak()
    found = await bleak.BleakScanner.discover(timeout=seconds, return_adv=True)
    tags = []
    for device, advertisement in found.values():
        name = advertisement.local_name or device.name
        services = [uuid.lower() for uuid in advertisement.service_uuids or []]
        if protocol.looks_like_tag(name) or protocol.BUTTON_SERVICE in services or protocol.IMMEDIATE_ALERT in services:
            tags.append({"address": device.address, "name": name, "rssi": advertisement.rssi, "services": services,
                         "device": device})
    return sorted(tags, key=lambda item: -(item["rssi"] or -999))


class ItagConnection(Connection):
    """One tag: `status()` {"connected", "battery", "rssi", "link_loss"}, `beep(level)`, `set_link_loss(level)`.
    Listeners hear {"press": <hex>} on every press of the tag's button."""

    def __init__(self, address, runner=None, log=None):
        super().__init__()
        self.address = address
        self.runner = runner or OwnRunner()
        self.log = log or (lambda text: None)
        self.client = None
        self.battery = None
        self.rssi = None
        self.link_loss = "off"   # what is written on every connection (the driver sets it)
        self.tried_at = 0.0
        self.last_error = None
        self.services = []       # what the tag offers (known after the first connection)
        self.connected_at = None
        self.button = []         # its FFE0 characteristics and whether they notify (for the diagnostics)
        self.poll = None         # the task reading a button that cannot notify
        self.poll_changes = 0

    # ---- the Bluetooth side (runs on the runner's loop) ------------------------------------------------------

    def _pressed(self, _characteristic, data):
        # Told on a thread of its own: a listener may read the state again (through the runner, this loop).
        threading.Thread(target=self.notify, args=({"press": bytes(data).hex()},), daemon=True).start()

    def _stop_poll(self):
        poll, self.poll = self.poll, None
        if poll is not None:
            poll.cancel()

    def _gone(self, _client):
        self._stop_poll()
        if self.client is not None:
            held = time.monotonic() - self.connected_at if self.connected_at else 0
            self.log("itag %s: the link dropped after %.0f s" % (self.address[:8], held))
        self.client = None

    @property
    def has_link_loss(self):
        """Whether the tag has the Link Loss service (None until its first connection tells)."""
        return protocol.LINK_LOSS in self.services if self.services else None

    async def _find(self):
        bleak = _bleak()
        # Heard a moment ago by the controller's shared Bluetooth search: connected to at once (a second search
        # at the same time finds nothing on some systems).
        try:
            from drivers.triones.connection import _cached_device
            cached = _cached_device(self.address)
        except ImportError:
            cached = None
        if cached is not None:
            return cached
        heard = {}

        def wanted(device, advertisement):
            if device.address == self.address:
                heard["rssi"] = advertisement.rssi
                return True
            return False

        device = await bleak.BleakScanner.find_device_by_filter(wanted, timeout=FIND_SECONDS)
        if device is None:
            raise DriverError("unreachable", "no tag answers at %s" % self.address)
        self.rssi = heard.get("rssi")
        return device

    def _characteristic(self, service, characteristic):
        found = self.client.services.get_service(service)
        return found.get_characteristic(characteristic) if found is not None else None

    async def _write_level(self, service, level):
        characteristic = self._characteristic(service, protocol.ALERT_LEVEL)
        if characteristic is None:
            raise DriverError("unsupported", "this tag has no %s service" % service[4:8])
        await self.client.write_gatt_char(characteristic, protocol.alert(level),
                                          response="write" in characteristic.properties)

    async def _ensure(self):
        if self.client is not None and self.client.is_connected:
            return True
        if time.monotonic() - self.tried_at < RETRY_SECONDS:
            return False
        self.tried_at = time.monotonic()
        bleak = _bleak()
        try:
            device = await self._find()
            client = bleak.BleakClient(device, timeout=CONNECT_SECONDS, disconnected_callback=self._gone)
            await client.connect()
        except DriverError as error:
            self._failed(error.detail)
            return False
        except Exception as error:  # bleak's errors differ by system
            self._failed("%s %s" % (type(error).__name__, error))
            return False
        self.client = client
        self.connected_at = time.monotonic()
        self.services = sorted(service.uuid for service in client.services)
        self.log("itag %s: connected (services %s)" % (self.address[:8], ", ".join(uuid[4:8] for uuid in self.services)))
        await self._listen_to_button()
        try:
            if self.has_link_loss:
                await self._write_level(protocol.LINK_LOSS, self.link_loss)
            battery = self._characteristic(protocol.BATTERY_SERVICE, protocol.BATTERY_LEVEL)
            self.battery = protocol.battery_from(await client.read_gatt_char(battery)) if battery is not None else None
        except Exception as error:  # a half-made link: dropped, tried again later
            self._failed("after connecting: %s %s" % (type(error).__name__, error))
            await self._close()
            return False
        self.last_error = None
        return True

    async def _listen_to_button(self):
        """Its button's notifications, from every characteristic of FFE0 that can notify (FFE1 on most tags; some,
        e.g. the Blow KL01, refuse FFE1's). Not having them does not drop the link: it still beeps and is in range."""
        service = self.client.services.get_service(protocol.BUTTON_SERVICE)
        if service is None:
            return
        self.button = []
        for characteristic in service.characteristics:
            properties = ",".join(characteristic.properties)
            if not {"notify", "indicate"} & set(characteristic.properties):
                self.button.append("%s(%s)" % (characteristic.uuid[4:8], properties))
                continue
            try:
                await self.client.start_notify(characteristic, self._pressed)
                self.button.append("%s(%s): listening" % (characteristic.uuid[4:8], properties))
            except Exception as error:  # this one cannot notify here: the next one may
                self.button.append("%s(%s): %s" % (characteristic.uuid[4:8], properties, type(error).__name__))
        self.log("itag %s: button characteristics %s" % (self.address[:8], "; ".join(self.button) or "none"))
        readable = [item for item in service.characteristics if "read" in item.properties]
        if not any(text.endswith("listening") for text in self.button) and readable:
            # No notification here (the Blow KL01's FFE1 refuses it): its value is read while the link is up.
            self.poll = asyncio.ensure_future(self._poll_button(readable[0]))

    async def _poll_button(self, characteristic):
        last = None
        while self.client is not None and self.client.is_connected:
            try:
                value = bytes(await self.client.read_gatt_char(characteristic))
            except Exception as error:
                self.log("itag %s: reading the button failed: %s" % (self.address[:8], type(error).__name__))
                return
            if last is not None and value != last:
                if self.poll_changes < POLL_LOG_CHANGES:
                    self.poll_changes += 1
                    self.log("itag %s: button read %s (was %s)" % (self.address[:8], value.hex() or "-", last.hex() or "-"))
                if any(value):
                    self._pressed(characteristic, value)
            last = value
            await asyncio.sleep(POLL_SECONDS)

    def _failed(self, text):
        if text != self.last_error:  # logged once while it stays the same
            self.log("itag %s: %s" % (self.address[:8], text))
        self.last_error = text

    async def _status(self):
        connected = await self._ensure()
        if connected:
            battery = self._characteristic(protocol.BATTERY_SERVICE, protocol.BATTERY_LEVEL)
            if battery is not None:
                try:
                    self.battery = protocol.battery_from(await self.client.read_gatt_char(battery))
                except Exception:
                    pass  # an old reading stays
        return self._fields(connected)

    def _fields(self, connected):
        return {"connected": bool(connected), "battery": self.battery, "rssi": self.rssi,
                "link_loss": self.link_loss if self.has_link_loss is not False else None}

    async def _beep(self, level):
        self.tried_at = 0.0  # asked now: a fresh try, not the next retry
        if not await self._ensure():
            raise DriverError("unreachable", "the tag is not in range")
        await self._write_level(protocol.IMMEDIATE_ALERT, level)
        self.log("itag %s: alert %s written" % (self.address[:8], level))

    async def _set_link_loss(self, level):
        if self.has_link_loss is False:
            raise DriverError("unsupported", "this tag has no Link Loss service")
        self.link_loss = level  # kept for the next connection too
        if self.client is not None and self.client.is_connected and self.has_link_loss:
            await self._write_level(protocol.LINK_LOSS, level)

    async def _close(self):
        self._stop_poll()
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
        return self.client is not None and self.client.is_connected

    def status(self, timeout=40):
        """The tag's state; from memory while the link is up (its button and the link's end come by themselves)."""
        if self.client is not None and self.client.is_connected:
            return self._fields(True)
        if time.monotonic() - self.tried_at < RETRY_SECONDS:
            return self._fields(False)
        return self._run(self._status(), timeout, False)

    def beep(self, level, timeout=40):
        self._run(self._beep(level), timeout, True)

    def set_link_loss(self, level, timeout=20):
        self._run(self._set_link_loss(level), timeout, True)
