"""A simulated Ecowitt gateway.

MockEcowittDevice is the gateway in memory: it answers the real local API pages (get_livedata_info, get_units_info,
get_network_info, get_device_info, get_version, get_sensors_info) with an HTTP status and the JSON body, from the
fixture. The weather drifts slowly (a day's temperature curve, some wind), so the readings and the history move.
MockEcowittConnection has EcowittConnection's methods (get, sensors), so the driver runs on it unchanged;
MockEcowitt is a local HTTP server around the same gateway, for the tests of the real HTTP link (connection.py).
"""

import copy
import json
import math
import random
import time
from pathlib import Path

from drivers._core.errors import DriverError
from drivers._core.mock import MockConnection, MockDevice

FIXTURE = json.loads((Path(__file__).parent / "fixtures" / "gw2000.json").read_text(encoding="utf-8"))
PAGES = {"get_livedata_info": "livedata", "get_units_info": "units", "get_network_info": "network",
         "get_device_info": "device", "get_version": "version"}
PATHS = {"live": "get_livedata_info", "units": "get_units_info", "network": "get_network_info",
         "device": "get_device_info", "version": "get_version"}


class MockEcowittDevice(MockDevice):
    def __init__(self, fixture=None, drift=True, seed=None):
        super().__init__()
        self.data = copy.deepcopy(fixture or FIXTURE)
        self.drift = drift
        self.random = random.Random(seed)
        self.calls = []

    def respond(self, request):
        """("get", page, query) -> (HTTP status, JSON body), as the gateway's HTTP server answers."""
        _, page, query = request
        self.calls.append(page)
        if page == "get_sensors_info":
            number = query.split("page=")[-1] if "page=" in query else "1"
            number = int(number) if number.isdigit() else 1
            items = self.data.get("sensors") or []
            return 200, copy.deepcopy(items[:9] if number == 1 else items[9:] if number == 2 else [])
        if page not in PAGES:
            return 404, {}
        if page == "get_livedata_info" and self.drift:
            self._move()
        return 200, copy.deepcopy(self.data[PAGES[page]])

    def _set(self, item_id, text):
        for item in self.data["livedata"]["common_list"]:
            if item["id"] == item_id:
                item["val"] = text

    def _move(self):
        """A plausible moment of weather: warmest mid-afternoon, a little noise, wind that comes and goes."""
        hour = time.localtime().tm_hour + time.localtime().tm_min / 60
        temperature = 10 + 6 * math.sin((hour - 9) / 24 * 2 * math.pi) + self.random.uniform(-0.3, 0.3)
        wind = max(0.0, 8 + 6 * math.sin(time.time() / 900) + self.random.uniform(-2, 2))
        self._set("0x02", "%.1f" % temperature)
        self._set("0x07", "%d%%" % max(20, min(99, round(70 - (temperature - 10) * 2))))
        self._set("0x0B", "%.1f km/h" % wind)
        self._set("0x0C", "%.1f km/h" % (wind * 1.5))
        self._set("0x0A", "%d" % (round(200 + 40 * math.sin(time.time() / 1800)) % 360))


class MockEcowittConnection(MockConnection):
    """Drop-in for EcowittConnection: the same pages, answered by a MockEcowittDevice (the same errors too)."""

    def __init__(self, ip, device=None, **behaviour):
        super().__init__(device or MockEcowittDevice(), **behaviour)
        self.ip = ip

    def connect(self):
        super().connect()
        self.get("network")

    def _page(self, page, query=""):
        status, answer = self.request(("get", page, query))
        if status != 200:
            raise DriverError("unsupported" if status == 404 else "protocol_error", "HTTP %s from %s" % (status, page))
        return answer

    def sensors(self, page=1):
        answer = self._page("get_sensors_info", "page=%d" % page)
        return answer if isinstance(answer, list) else []

    def get(self, what):
        answer = self._page(PATHS[what])
        if not isinstance(answer, dict):
            raise DriverError("protocol_error", "%s is not an object" % PATHS[what])
        return answer


class MockEcowitt:
    """A MockEcowittDevice on a local port (HTTP), for the real link: `address` is what it takes as the "ip"."""

    def __init__(self, device=None, **options):
        import threading
        from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

        self.device = device or MockEcowittDevice(**options)
        mock = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *args):
                pass

            def do_GET(self):
                page, _, query = self.path.strip("/").partition("?")
                code, body = mock.device.respond(("get", page, query))
                data = json.dumps(body).encode()
                self.send_response(code)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.port = self.server.server_address[1]
        threading.Thread(target=self.server.serve_forever, daemon=True).start()

    data = property(lambda self: self.device.data)
    calls = property(lambda self: self.device.calls)

    @property
    def address(self):
        """What the driver's HTTP link takes as the gateway's "ip"."""
        return "127.0.0.1:%d" % self.port

    def close(self):
        self.server.shutdown()
        self.server.server_close()
