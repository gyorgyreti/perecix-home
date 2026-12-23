"""Triones LED controllers: the Bluetooth link (bleak), one pooled connection per strip on its own loop.

The bytes are in protocol.py. Needs the `bleak` package (only imported when used, so a controller without it
still starts).
"""

import asyncio
import threading
import time

from drivers._core import ble_proxy
from drivers._core.driver import Connection
from drivers._core.errors import DriverError
from drivers.triones.protocol import (
    EFFECTS,
    NOTIFY_CHARACTERISTICS,
    STATUS_COMMAND,
    WRITE_CHARACTERISTICS,
    color_command,
    dream_command,
    effect_speed,
    looks_like_triones,
    mode_command,
    parse_status,
    power_command,
    white_command,
)

CONNECT_SECONDS = 15
DEVICE_CACHE_SECONDS = 180
CONNECTION_IDLE_SECONDS = 10
_device_cache = {}
_connections = {}
# The driver's own reasons -> the common error codes.
REASONS = {"unavailable": "unsupported", "not_found": "unreachable", "unreachable": "unreachable",
           "unsupported": "unsupported"}


class TrionesError(DriverError):
    """reason: "unavailable" (no bleak), "not_found", "unreachable", "unsupported" (no known characteristic)."""

    def __init__(self, reason, detail=""):
        super().__init__(REASONS.get(reason, "protocol_error"), detail)
        self.reason = reason


def _cached_device(address):
    entry = _device_cache.get(address)
    if entry and time.monotonic() - entry[0] < DEVICE_CACHE_SECONDS:
        return entry[1]
    _device_cache.pop(address, None)
    return None



# ---- talking to one controller ------------------------------------------------------------------------

def _bleak():
    try:
        import bleak
        return bleak
    except ImportError:
        raise TrionesError("unavailable", "the bleak package is not installed")


async def scan(seconds=8):
    """Triones controllers in range: [{"address", "name", "rssi"}], strongest first."""
    bleak = _bleak()
    found = await bleak.BleakScanner.discover(timeout=seconds, return_adv=True)
    result = []
    for device, advertisement in found.values():
        name = device.name or advertisement.local_name
        if looks_like_triones(name):
            _device_cache[device.address] = (time.monotonic(), device)
            result.append({"address": device.address, "name": name, "rssi": advertisement.rssi})
    return sorted(result, key=lambda item: -(item["rssi"] or -999))


class Controller:
    """One connection to one controller: `async with Controller(address) as led: await led.power(True)`."""

    def __init__(self, address):
        self.address = address
        self.client = None
        self.write_uuid = self.notify_uuid = None
        self.status_future = None

    async def __aenter__(self):
        via = ble_proxy.route(self.address)
        if via is not None:  # an ESPHome Bluetooth proxy hears it (LEDBLE-14): through the proxy
            self.client = ble_proxy.ProxyBleClient(via, self.address)
            try:
                await self.client.connect()
            except DriverError as error:
                raise TrionesError("unreachable", "through the proxy %s: %s" % (via.name, error))
            return await self._characteristics()
        bleak = _bleak()
        device = _cached_device(self.address)
        cached = device is not None
        if device is None:
            device = await bleak.BleakScanner.find_device_by_address(self.address, timeout=CONNECT_SECONDS)
        if device is None:
            raise TrionesError("not_found", self.address)
        self.client = bleak.BleakClient(device, timeout=CONNECT_SECONDS)
        try:
            await self.client.connect()
        except Exception as error:  # bleak raises backend-specific errors
            if not cached:
                raise TrionesError("unreachable", str(error))
            try:
                await self.client.disconnect()
            except Exception:
                pass
            try:
                device = await bleak.BleakScanner.find_device_by_address(self.address, timeout=CONNECT_SECONDS)
                if device is None:
                    raise TrionesError("not_found", self.address)
                self.client = bleak.BleakClient(device, timeout=CONNECT_SECONDS)
                await self.client.connect()
            except TrionesError:
                raise
            except Exception as retry_error:
                raise TrionesError("unreachable", str(retry_error))
        return await self._characteristics()

    async def _characteristics(self):
        """Its write and notify characteristics, from what the connection found (bleak's, or the proxy's)."""
        uuids = {characteristic.uuid.lower(): characteristic
                 for service in self.client.services for characteristic in service.characteristics}
        self.write_uuid = next((uuid for uuid in WRITE_CHARACTERISTICS if uuid in uuids), None)
        self.notify_uuid = next((uuid for uuid in NOTIFY_CHARACTERISTICS if uuid in uuids), None)
        if self.write_uuid is None:
            await self.client.disconnect()
            raise TrionesError("unsupported", "no known LED characteristic; found: %s" % ", ".join(sorted(uuids)))
        self.write_response = "write" in uuids[self.write_uuid].properties and \
            "write-without-response" not in uuids[self.write_uuid].properties
        return self

    async def __aexit__(self, *exc):
        if self.client is not None:
            try:
                await self.client.disconnect()
            except Exception:
                pass

    async def send(self, payload):
        await self.client.write_gatt_char(self.write_uuid, payload, response=self.write_response)

    async def power(self, on):
        await self.send(power_command(on))

    async def color(self, red, green, blue):
        await self.send(color_command(red, green, blue))

    async def white(self, level):
        await self.send(white_command(level))

    async def mode(self, mode, speed=10):
        await self.send(mode_command(mode, speed))

    async def status(self, seconds=3):
        """The controller's state, or None if this variant does not answer."""
        if self.notify_uuid is None:
            return None
        loop = asyncio.get_running_loop()
        self.status_future = loop.create_future()

        def received(_sender, data):
            parsed = parse_status(bytes(data))
            if parsed and not self.status_future.done():
                self.status_future.set_result(parsed)

        await self.client.start_notify(self.notify_uuid, received)
        try:
            await self.send(STATUS_COMMAND)
            return await asyncio.wait_for(self.status_future, seconds)
        except asyncio.TimeoutError:
            return None
        finally:
            try:
                await self.client.stop_notify(self.notify_uuid)
            except Exception:
                pass


async def _connected_controller(address):
    loop = asyncio.get_running_loop()
    key = (loop, address)
    while True:
        entry = _connections.get(key)
        if entry is None:
            controller = Controller(address)
            try:
                await controller.__aenter__()
            except Exception:
                await controller.__aexit__(None, None, None)
                raise
            _connections[key] = {
                "controller": controller, "lock": asyncio.Lock(), "idle_task": None,
                "idle_deadline": loop.time() + CONNECTION_IDLE_SECONDS,
            }
            return controller

        async with entry["lock"]:
            if _connections.get(key) is not entry:
                continue
            idle_task = entry["idle_task"]
            if idle_task:
                entry["idle_task"] = None
                idle_task.cancel()
                try:
                    await idle_task
                except asyncio.CancelledError:
                    pass
            controller = entry["controller"]
            if controller.client is not None and controller.client.is_connected:
                return controller
            _connections.pop(key, None)
            await controller.__aexit__(None, None, None)


def _disconnect_when_idle(address, controller):
    loop = asyncio.get_running_loop()
    key = (loop, address)
    entry = _connections.get(key)
    if not entry or entry["controller"] is not controller:
        return

    async def disconnect():
        try:
            await asyncio.sleep(max(0.0, entry["idle_deadline"] - loop.time()))
            async with entry["lock"]:
                if _connections.get(key) is entry:
                    entry["idle_task"] = None
                    _connections.pop(key, None)
                    await controller.__aexit__(None, None, None)
        except asyncio.CancelledError:
            return

    entry["idle_task"] = asyncio.create_task(disconnect())


def _mark_command(address, controller):
    loop = asyncio.get_running_loop()
    entry = _connections.get((loop, address))
    if entry and entry["controller"] is controller:
        entry["idle_deadline"] = loop.time() + CONNECTION_IDLE_SECONDS


async def _discard_connection(address, controller):
    key = (asyncio.get_running_loop(), address)
    entry = _connections.get(key)
    if entry and entry["controller"] is controller:
        async with entry["lock"]:
            if _connections.get(key) is entry:
                idle_task = entry["idle_task"]
                entry["idle_task"] = None
                if idle_task:
                    idle_task.cancel()
                    try:
                        await idle_task
                    except asyncio.CancelledError:
                        pass
                _connections.pop(key, None)
                await controller.__aexit__(None, None, None)
        return
    await controller.__aexit__(None, None, None)


# ---- for the controller (threads): one event loop of its own ----------------------------------------------

def available():
    try:
        import bleak  # noqa: F401
        return True
    except ImportError:
        return False


class Runner:
    """Runs the Bluetooth work on one background event loop; the controller's threads wait for the result.
    One device at a time (most Bluetooth adapters handle a single connection attempt at once). User commands
    take priority over background scans and state refreshes."""

    def __init__(self):
        self.loop = asyncio.new_event_loop()
        self.condition = threading.Condition()
        self.busy = False
        self.waiting_priority = 0
        threading.Thread(target=self.loop.run_forever, daemon=True, name="bluetooth").start()

    def run(self, coroutine, timeout=30, priority=False):
        with self.condition:
            if priority:
                self.waiting_priority += 1
            while self.busy or (not priority and self.waiting_priority):
                self.condition.wait()
            if priority:
                self.waiting_priority -= 1
            self.busy = True
        try:
            return asyncio.run_coroutine_threadsafe(coroutine, self.loop).result(timeout)
        finally:
            with self.condition:
                self.busy = False
                self.condition.notify_all()


async def read_state(address):
    for attempt in range(2):
        led = await _connected_controller(address)
        try:
            state = await led.status()
        except Exception:
            await _discard_connection(address, led)
            if attempt:
                raise
        else:
            _disconnect_when_idle(address, led)
            return state


async def apply(address, on=None, rgb=None, effect=None, speed=50, white=None, dream=None):
    """Sends a switch, the white LEDs' level (0-255), a colour, a built-in animation and/or a Dream effect
    ((number, speed, brightness)) over a persistent connection."""
    for attempt in range(2):
        led = await _connected_controller(address)
        try:
            if white is not None:
                await led.white(white)
            if rgb is not None:
                await led.color(*rgb)
            if effect is not None:
                await led.mode(EFFECTS[effect], effect_speed(speed))
            if dream is not None:
                await led.send(dream_command(*dream))
            if on is not None:
                await led.power(on)
            _mark_command(address, led)
            _disconnect_when_idle(address, led)
            return
        except Exception:
            await _discard_connection(address, led)
            if attempt:
                raise


class TrionesConnection(Connection):
    """The standard Connection for one strip: commands and state reads go through the shared Bluetooth runner
    (one device at a time; user commands first). The pooled link closes itself after CONNECTION_IDLE_SECONDS."""

    def __init__(self, address, runner):
        super().__init__()
        self.address = address
        self.runner = runner
        self._available = False

    def connect(self):
        self.status()  # reaching it once is what "connected" means for a strip

    def close(self):
        self._available = False  # the pooled link closes itself when idle

    @property
    def available(self):
        return self._available

    def _run(self, coroutine, timeout, priority):
        try:
            result = self.runner.run(coroutine, timeout, priority=priority)
        except DriverError:
            self._available = False
            raise
        except Exception as error:  # bleak raises backend-specific errors
            self._available = False
            raise TrionesError("unreachable", str(error))
        self._available = True
        return result

    def status(self, timeout=30):
        """The parsed state notification, or None when this variant does not answer."""
        return self._run(read_state(self.address), timeout, False)

    def send(self, on=None, rgb=None, effect=None, speed=50, timeout=30, priority=True, white=None, dream=None):
        self._run(apply(self.address, on=on, rgb=rgb, effect=effect, speed=speed, white=white, dream=dream), timeout, priority)


async def scan_all(seconds=6):
    """Every named Bluetooth device in range, for the shared discovery: [{"address", "local_name", "rssi"}]."""
    bleak = _bleak()
    found = await bleak.BleakScanner.discover(timeout=seconds, return_adv=True)
    result = []
    for device, advertisement in found.values():
        name = device.name or advertisement.local_name
        if name:
            _device_cache[device.address] = (time.monotonic(), device)  # a later connection finds it at once
            result.append({"address": device.address, "local_name": name, "rssi": advertisement.rssi})
    return result
