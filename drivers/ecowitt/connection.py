"""Ecowitt gateways: the HTTP link (one short GET per call; the gateway keeps no session)."""

import json
import urllib.error
import urllib.request

from drivers._core.driver import Connection
from drivers._core.errors import DriverError

TIMEOUT = 5
PATHS = {"live": "get_livedata_info", "units": "get_units_info", "network": "get_network_info",
         "device": "get_device_info", "version": "get_version"}


class EcowittConnection(Connection):
    def __init__(self, ip, timeout=TIMEOUT):
        super().__init__()
        self.ip, self.timeout = ip, timeout
        self._available = False

    def connect(self):
        self.get("network")

    def close(self):
        self._available = False

    @property
    def available(self):
        return self._available

    def sensors(self, page=1):
        """get_sensors_info?page=N: the paired sensors (type, id, batt, rssi, signal): a list."""
        try:
            with urllib.request.urlopen("http://%s/get_sensors_info?page=%d" % (self.ip, page), timeout=self.timeout) as response:
                answer = json.load(response)
        except urllib.error.HTTPError as error:
            raise DriverError("unsupported" if error.code == 404 else "protocol_error", "HTTP %s from get_sensors_info" % error.code)
        except (urllib.error.URLError, OSError) as error:
            raise DriverError("unreachable", str(error))
        except ValueError as error:
            raise DriverError("protocol_error", "not JSON: %s" % error)
        return answer if isinstance(answer, list) else []

    def get(self, what):
        """One of PATHS -> its JSON answer. DriverError: unreachable / unsupported / protocol_error."""
        try:
            with urllib.request.urlopen("http://%s/%s" % (self.ip, PATHS[what]), timeout=self.timeout) as response:
                answer = json.load(response)
        except urllib.error.HTTPError as error:
            # An older gateway (GW1000) or another device on that address: no such page.
            raise DriverError("unsupported" if error.code == 404 else "protocol_error",
                              "HTTP %s from %s" % (error.code, PATHS[what]))
        except (urllib.error.URLError, OSError) as error:
            self._available = False
            raise DriverError("unreachable", str(error))
        except ValueError as error:
            raise DriverError("protocol_error", "not JSON: %s" % error)
        if not isinstance(answer, dict):
            raise DriverError("protocol_error", "%s is not an object" % PATHS[what])
        self._available = True
        return answer
