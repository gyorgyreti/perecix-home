"""Tuya WiFi devices: the network side (listening for announcements, the plug link, the cloud key fetch).

Reading and switching needs the device's local key (fetched from the Tuya cloud once, in the app). The link
uses the `tinytuya` package for now (the encrypted framing of protocol versions 3.1-3.5); without it Tuya
devices are still found, but cannot be added. Replacing it with our own code is an open item (NOTES.md).
"""

import difflib
import json
import select
import socket
import threading
import time

from drivers._core.driver import Connection
from drivers._core.errors import DriverError
from drivers.tuya import protocol as session_protocol
from drivers.tuya.protocol import (
    CONTROL,
    CONTROL_NEW,
    DP_CURRENT,
    DP_POWER,
    DP_QUERY,
    DP_SWITCH,
    DP_VOLTAGE,
    LOCAL_PORT,
    OWN_VERSIONS,
    UDP_PORTS,
    VERSIONS,
    DataUnvalid,
    decode_broadcast,
    device22_payload,
    frame,
    read_frame,
    reply_message,
    request_payload,
    valid_address,
)

SOCKET_TIMEOUT = 3
# The DPs a "device22" kind of device is asked for when its model names none (a plug's usual ones and a few more).
DEVICE22_DPS = [str(dp) for dp in range(1, 21)]
# The driver's own reasons -> the common error codes.
REASONS = {"unreachable": "unreachable", "bad_key": "auth_failed", "unavailable": "unsupported", "device22": "protocol_error",
           "cloud_auth": "auth_failed", "cloud_expired": "auth_failed", "cloud_unreachable": "unreachable",
           "cloud_timeout": "timeout"}


STATUS_REPORT = 8  # a device tells its new state by itself (STATUS)


def tinytuya_available():
    try:
        import tinytuya  # noqa: F401
    except ImportError:
        return False
    return True


class TuyaError(DriverError):
    """reason: "unreachable" (no answer), "bad_key" (the key or version does not fit), "unavailable" (no
    tinytuya), or a cloud reason ("cloud_auth", "cloud_expired", "cloud_unreachable", "cloud_timeout")."""

    def __init__(self, reason, detail=""):
        super().__init__(REASONS.get(reason, "protocol_error"), detail)
        self.reason = reason


def available():
    try:
        import tinytuya  # noqa: F401
        return True
    except ImportError:
        return False


class Discovery:
    """Listens for announcements in the background; `on_seen(address, ip, version, product)` for each one."""

    def __init__(self, on_seen, log=print):
        self.on_seen = on_seen
        self.log = log
        self.sockets = []

    def start(self):
        for port in UDP_PORTS:
            sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
            # Several controllers on one machine may listen at the same time (a broadcast reaches each);
            # macOS and Linux need SO_REUSEPORT for that too, Windows has SO_REUSEADDR only.
            sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            if hasattr(socket, "SO_REUSEPORT"):
                sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEPORT, 1)
            try:
                sock.bind(("", port))
            except OSError as error:
                self.log("tuya: cannot listen on UDP %s (%s)" % (port, error))
                sock.close()
                continue
            self.sockets.append(sock)
        if self.sockets:
            threading.Thread(target=self._loop, daemon=True, name="tuya-discovery").start()
        return bool(self.sockets)

    def _loop(self):
        reported = set()
        while True:
            try:
                ready, _, _ = select.select(self.sockets, [], [], 5)
                for sock in ready:
                    data, (ip, _) = sock.recvfrom(4096)
                    message = decode_broadcast(data)
                    if message and valid_address(message["gwId"]):
                        version = str(message.get("version") or "")
                        self.on_seen(message["gwId"], ip, version if version in VERSIONS else None,
                                     str(message.get("productKey") or "")[:64] or None)
            except OSError as error:
                # Logged once per kind (e.g. a system's privacy setting refusing the network), not every second.
                if error.errno not in reported:
                    reported.add(error.errno)
                    self.log("tuya: listening failed (error %s): %s" % (error.errno, error.strerror))
                time.sleep(1)


# Tuya cloud data centres (the region of the user's app account), as tinytuya names them.
CLOUD_REGIONS = ("eu", "eu-w", "us", "us-e", "in", "sg", "cn")
CLOUD_SECONDS = 30


def cloud_keys(access_id, access_secret, region):
    """The devices (with their local keys) of the app accounts linked to a Tuya cloud project, like the
    tinytuya wizard fetches them; no files are written. The secret is used for this call only.
    Raises TuyaError: "cloud_auth" (wrong id/secret or region), "cloud_expired" (the free trial of the
    project's cloud service ended), "cloud_unreachable", "cloud_timeout", "unavailable" (no tinytuya)."""
    try:
        import tinytuya
    except ImportError:
        raise TuyaError("unavailable")
    outcome = {}

    def fetch():
        try:
            cloud = tinytuya.Cloud(apiRegion=region, apiKey=access_id, apiSecret=access_secret)
            if cloud.error or not cloud.token:
                outcome["error"] = _cloud_error(cloud.error)
                return
            devices = cloud.getdevices(include_map=True)  # each product's DP map too (codes, types, values)
            if isinstance(devices, dict):
                outcome["error"] = _cloud_error(devices)
                return
            outcome["devices"] = devices if isinstance(devices, list) else []
        except Exception:  # network errors of the cloud library (requests) come in many types
            outcome["error"] = "cloud_unreachable"

    worker = threading.Thread(target=fetch, daemon=True, name="tuya-cloud")
    worker.start()
    worker.join(CLOUD_SECONDS)
    if worker.is_alive():
        raise TuyaError("cloud_timeout")
    if "error" in outcome:
        raise TuyaError(outcome["error"])
    return outcome["devices"]


def _cloud_error(error):
    text = json.dumps(error or {}).lower()
    if "expire" in text or "subscription" in text or "permission deny" in text or "no permission" in text:
        return "cloud_expired"
    if "network" in text or "connection" in text or "timeout" in text:
        return "cloud_unreachable"
    return "cloud_auth"


class LocalLink:
    """Our own link to one Tuya device, protocol 3.2 / 3.3 (TCP 6668): a short connection per request."""

    def __init__(self, address, ip, key, version="3.3", timeout=SOCKET_TIMEOUT, port=LOCAL_PORT):
        self.address, self.ip, self.key, self.version, self.timeout = address, ip, key, version or "3.3", timeout
        self.port = port
        self.seq = 0
        self.device22 = False  # it refused the plain status query: its DPs are asked by name (see dps)

    def _exchange(self, command, payload):
        """Sends one request; returns the decrypted message of the reply that carries data (or {} for a plain
        acknowledgement). TuyaError("unreachable") / ("bad_key")."""
        self.seq += 1
        try:
            sock = socket.create_connection((self.ip, self.port), timeout=self.timeout)
        except OSError as error:
            raise TuyaError("unreachable", str(error))
        try:
            sock.sendall(frame(self.seq, command, payload))
            buffer, deadline, acknowledged = b"", time.monotonic() + self.timeout, None
            while time.monotonic() < deadline:
                try:
                    chunk = sock.recv(4096)
                except socket.timeout:
                    break
                if not chunk:
                    break
                buffer += chunk
                while True:
                    parsed = read_frame(buffer)
                    if parsed is None:
                        break
                    _, reply_command, reply, buffer = parsed
                    message = reply_message(self.key, reply)
                    if message and (command != CONTROL_NEW or isinstance(message.get("dps"), dict)):
                        return message
                    acknowledged = {}
                    if command == CONTROL and reply_command == CONTROL:
                        return acknowledged  # switched; the new state may follow, or come with the next read
            if acknowledged is not None:
                return acknowledged
            raise TuyaError("unreachable", "no answer")
        except DataUnvalid as error:
            raise TuyaError("device22", str(error))
        except (ValueError, UnicodeDecodeError) as error:
            raise TuyaError("bad_key", str(error))
        except OSError as error:
            raise TuyaError("unreachable", str(error))
        finally:
            sock.close()

    def _session(self, command, dps=None):
        """3.4 / 3.5: a session key agreed on a fresh connection, then one request with it -> the reply's message
        ({} for an acknowledgement). TuyaError("unreachable") / ("bad_key")."""
        import os
        p, version = session_protocol, self.version
        try:
            sock = socket.create_connection((self.ip, self.port), timeout=self.timeout)
        except OSError as error:
            raise TuyaError("unreachable", str(error))
        buffer = b""

        def receive(key, wanted):
            nonlocal buffer
            deadline = time.monotonic() + self.timeout
            while time.monotonic() < deadline:
                parsed = p.read_frame_session(version, key, buffer)
                if parsed is not None:
                    _, reply_command, plain, buffer = parsed
                    if reply_command in wanted:
                        return reply_command, plain
                    continue
                chunk = sock.recv(4096)
                if not chunk:
                    break
                buffer += chunk
            raise TuyaError("unreachable", "no answer")
        try:
            client_nonce = os.urandom(16)
            self.seq += 1
            sock.sendall(p.frame_session(version, self.key, self.seq, p.SESS_KEY_NEG_START, client_nonce))
            _, plain = receive(self.key, (p.SESS_KEY_NEG_RESP,))
            device_nonce = p.negotiation_reply(self.key, client_nonce, plain)
            self.seq += 1
            sock.sendall(p.frame_session(version, self.key, self.seq, p.SESS_KEY_NEG_FINISH,
                                         p._mac(p._key_bytes(self.key), device_nonce)))
            key = p.session_key(version, self.key, client_nonce, device_nonce)
            self.seq += 1
            sock.sendall(p.frame_session(version, key, self.seq, command, p.session_request(version, command, dps)))
            while True:
                reply_command, plain = receive(key, (command, STATUS_REPORT))
                message = p.session_message(plain)
                if message or command == p.CONTROL_NEW:
                    return message
        except (ValueError, UnicodeDecodeError) as error:
            raise TuyaError("bad_key", str(error))
        except socket.timeout:
            raise TuyaError("unreachable", "no answer")
        except OSError as error:
            raise TuyaError("unreachable", str(error))
        finally:
            sock.close()

    def dps(self, wanted=None):
        """Its DPs now. `wanted`: the DP numbers its model uses – asked by name when the device does not take the
        plain status query ("device22"; then only those come back)."""
        if self.version in session_protocol.SESSION_VERSIONS:
            message = self._session(session_protocol.DP_QUERY_NEW)
            dps = message.get("dps")
            if not isinstance(dps, dict):
                raise TuyaError("bad_key", "no data points in the answer")
            return {str(key): value for key, value in dps.items()}
        if not self.device22:
            try:
                message = self._exchange(DP_QUERY, request_payload(self.key, DP_QUERY, self.address, self.version))
            except TuyaError as error:
                if error.reason != "device22":
                    raise
                self.device22 = True
        if self.device22:
            message = self._exchange(CONTROL_NEW, device22_payload(self.key, self.address, wanted or DEVICE22_DPS,
                                                                   self.version))
        dps = message.get("dps")
        if not isinstance(dps, dict):
            raise TuyaError("bad_key", "no data points in the answer")
        return {str(key): value for key, value in dps.items()}

    def set_dp(self, dp, value):
        if self.version in session_protocol.SESSION_VERSIONS:
            self._session(session_protocol.CONTROL_NEW, {str(dp): value})
            return
        self._exchange(CONTROL, request_payload(self.key, CONTROL, self.address, self.version, dps={str(dp): value}))


class Plug:
    """One Tuya smart plug: its state and switching. Calls block for up to a few seconds."""

    def __init__(self, address, ip, key, version, port=LOCAL_PORT):
        """port: the device's TCP port (6668; a simulated device on the simulated network: its local mock server's)."""
        self.address, self.ip, self.key, self.version, self.port = address, ip, key, version, port
        self.lock = threading.Lock()
        # Every version over our own link (3.4 / 3.5 fall back to tinytuya on a reply it cannot read).
        self.own = LocalLink(address, ip, key, version, port=port) if (version or "3.3") in OWN_VERSIONS else None

    @property
    def ip(self):
        return self._ip

    @ip.setter
    def ip(self, value):
        """A plug that got a new address from the router is followed there (our own link too)."""
        self._ip = value
        if getattr(self, "own", None) is not None:
            self.own.ip = value

    def _device(self):
        try:
            import tinytuya
        except ImportError:
            raise TuyaError("unavailable")
        device = tinytuya.OutletDevice(self.address, self.ip, self.key, version=float(self.version or "3.3"),
                                       **({"port": self.port} if self.port != LOCAL_PORT else {}))
        device.set_socketTimeout(SOCKET_TIMEOUT)
        device.set_socketRetryLimit(1)
        return device

    @staticmethod
    def _check(result):
        if not isinstance(result, dict):
            raise TuyaError("unreachable")
        if "Err" in result or "Error" in result:
            # 904/914: the device answered, but not readably (wrong key or version); 901/905: no answer.
            raise TuyaError("bad_key" if str(result.get("Err")) in ("904", "914") else "unreachable")
        return result

    def status(self):
        """{"on", "power_w", "voltage_v", "current_ma"}; the values a plug does not measure are None."""
        dps = self.dps()
        if type(dps.get(DP_SWITCH)) is not bool:
            raise TuyaError("bad_key")
        number = lambda key, scale: round(dps[key] / scale, 1) if type(dps.get(key)) in (int, float) else None
        return {"on": dps[DP_SWITCH], "power_w": number(DP_POWER, 10), "voltage_v": number(DP_VOLTAGE, 10),
                "current_ma": number(DP_CURRENT, 1)}

    def set_on(self, on):
        self.set_dp(DP_SWITCH, bool(on))

    def _own(self, call):
        """Our own link; on 3.4 / 3.5 (not tried on a device yet) a reply it cannot read goes to tinytuya instead,
        when it is installed, and the link is not tried again for this plug."""
        try:
            return call()
        except TuyaError as error:
            if error.reason != "bad_key" or (self.version or "3.3") not in session_protocol.SESSION_VERSIONS \
                    or not tinytuya_available():
                raise
            self.own = None
            return None

    def dps(self, wanted=None):
        """All data points the device reports right now ({"1": True, "19": 123, ...}); `wanted`: the DP numbers
        its model uses (a "device22" kind of device is asked for exactly those)."""
        if self.own:
            with self.lock:
                found = self._own(lambda: self.own.dps(wanted))
            if found is not None:
                return found
        with self.lock:
            dps = self._check(self._device().status()).get("dps")
        if not isinstance(dps, dict):
            raise TuyaError("bad_key")
        return {str(key): value for key, value in dps.items()}

    def set_dp(self, dp, value):
        if self.own:
            with self.lock:
                if self._own(lambda: self.own.set_dp(dp, value) or True):
                    return None
        with self.lock:
            self._check(self._device().set_value(int(dp), value))


def _timed(call):
    """A cloud call in a thread of its own, at most CLOUD_SECONDS (the cloud library has no timeout of its own)."""
    outcome = {}

    def run():
        try:
            outcome["result"] = call()
        except TuyaError as error:
            outcome["error"] = error
        except Exception:  # network errors of the cloud library (requests) come in many types
            outcome["error"] = TuyaError("cloud_unreachable")

    worker = threading.Thread(target=run, daemon=True, name="tuya-cloud")
    worker.start()
    worker.join(CLOUD_SECONDS)
    if worker.is_alive():
        raise TuyaError("cloud_timeout")
    if "error" in outcome:
        raise outcome["error"]
    return outcome["result"]


# The DPs of one report reach the cloud within a moment of each other (a wake tells them in one go).
REPORT_SPREAD = 3


class CloudLink:
    """The Tuya cloud account a controller keeps (Access ID, Secret, data centre): devices read and set through it
    when they cannot be reached on the home network (a sleeping battery sensor), and the app's scenes. DP numbers in
    and out, as the local link: the cloud's "shadow" of a device has each DP's number and code."""

    def __init__(self, account):
        self.account = dict(account)
        self._api = None
        self._codes = {}  # device id -> {DP number: its code} (writes go by code)
        self._times = {}  # device id -> when the cloud last heard from it (its newest DP report, seconds)
        self._dp_times = {}  # device id -> {dp: when that DP was last reported (seconds)}
        self.log_seen = {}  # device id -> the last entries of its cloud log, as they came (its diagnostics tell)
        self.lock = threading.Lock()

    def _cloud(self):
        if self._api is None:
            try:
                import tinytuya
            except ImportError:
                raise TuyaError("unavailable")
            api = tinytuya.Cloud(apiRegion=self.account["region"], apiKey=self.account["access_id"],
                                 apiSecret=self.account["secret"])
            if api.error or not api.token:
                raise TuyaError(_cloud_error(api.error))
            self._api = api
        return self._api

    def _request(self, url, action=None, post=None, query=None):
        def call():
            with self.lock:
                api = self._cloud()
                answer = api.cloudrequest(url, action=action, post=post, query=query) if query is not None                     else api.cloudrequest(url, action=action, post=post)
            if not isinstance(answer, dict) or not answer.get("success"):
                if isinstance(answer, dict) and str(answer.get("code")) in ("1010", "1011"):  # the token expired
                    self._api = None
                raise TuyaError(_cloud_error(answer) if "permission" in json.dumps(answer or {}).lower() else "unreachable")
            return answer.get("result")
        return _timed(call)

    def dps(self, device_id):
        """A device's DPs as the cloud last heard them ({"1": True, ...})."""
        result = self._request("/v2.0/cloud/thing/%s/shadow/properties" % device_id) or {}
        found, codes, times, newest = {}, {}, {}, None
        for item in result.get("properties") or []:
            if isinstance(item, dict) and item.get("dp_id") is not None:
                found[str(item["dp_id"])] = item.get("value")
                codes[str(item["dp_id"])] = item.get("code")
                if type(item.get("time")) in (int, float) and item["time"] > 0:  # ms
                    times[str(item["dp_id"])] = item["time"] / 1000
                    newest = max(newest or 0, item["time"] / 1000)
        self._codes[device_id] = codes
        self._dp_times[device_id] = times
        if newest is not None:
            self._times[device_id] = newest
        return found

    def reported_at(self, device_id):
        """When the cloud last heard from a device (its newest DP report), or None."""
        return self._times.get(device_id)

    def reports(self, device_id, since, pages=5):
        """A device's reports the cloud logged since a time (seconds), as the maker's app lists them ("Record"):
        [(when, {dp: value})], oldest first; the DPs told together (within REPORT_SPREAD) are one report."""
        if device_id not in self._codes:
            self.dps(device_id)
        numbers = {code: dp for dp, code in (self._codes.get(device_id) or {}).items() if code}
        # Every kind of entry: a DP report is type 7, but an alarm's state may come as another kind (the app lists it).
        query = {"start_time": int(since * 1000), "end_time": int(time.time() * 1000), "type": "1,2,3,4,5,6,7,8,9,10",
                 "size": 100, "query_type": 1}
        logs = []
        for _ in range(pages):
            result = self._request("/v1.0/devices/%s/logs" % device_id, query=query) or {}
            logs += [item for item in result.get("logs") or [] if isinstance(item, dict)]
            if not result.get("has_next") or not result.get("next_row_key"):
                break
            query = dict(query, start_row_key=result["next_row_key"])
        logs.sort(key=lambda item: item.get("event_time") or 0)
        self.log_seen[device_id] = [{key: item.get(key) for key in ("code", "dp_id", "value", "event_time", "event_id",
                                                                     "event_from", "status") if key in item}
                                    for item in logs[-20:]]
        found = []
        for item in logs:
            dp = self._log_dp(device_id, numbers, item)
            at = item.get("event_time")
            if dp is None or type(at) not in (int, float):
                continue
            at /= 1000
            # A new report: a while after the last, or the same DP again (an alarm and its end a second apart).
            if not found or at - found[-1][0] > REPORT_SPREAD or dp in found[-1][1]:
                found.append((at, {}))
            found[-1][1][dp] = item.get("value")
        return found

    def _log_dp(self, device_id, numbers, item):
        """The DP number of a cloud log entry. The log may name a DP otherwise than the shadow (the product's own
        list: the DY-YG400A's "smoke_sensor_status" and "temper_alarm" for the shadow's "smoke_sensor_state" and
        "tamper_alarm"): then the shadow's closest code, if only one is close."""
        code = item.get("code")
        if code in numbers:
            return numbers[code]
        told = str(item.get("dp_id") if item.get("dp_id") is not None else code or "")
        if told in self._codes.get(device_id, {}):
            return told  # told by its number
        if not isinstance(code, str):
            return None
        close = difflib.get_close_matches(code, list(numbers), n=2, cutoff=0.8)
        if len(close) == 1 or len(close) == 2 and difflib.SequenceMatcher(None, code, close[0]).ratio() >                 difflib.SequenceMatcher(None, code, close[1]).ratio():
            return numbers[close[0]]
        return None

    def reported_dps(self, device_id, within=REPORT_SPREAD):
        """The DPs a device's last report held (those the cloud heard together with its newest one), or None."""
        times = self._dp_times.get(device_id) or {}
        newest = self._times.get(device_id)
        if not times or newest is None:
            return None
        return sorted(dp for dp, at in times.items() if newest - at <= within)

    def set_dp(self, device_id, dp, value):
        if str(dp) not in self._codes.get(device_id, {}):
            self.dps(device_id)
        code = self._codes.get(device_id, {}).get(str(dp))
        if not code:
            raise TuyaError("unreachable", "DP %s is unknown to the cloud" % dp)
        self._request("/v2.0/cloud/thing/%s/shadow/properties/issue" % device_id, action="POST",
                      post={"properties": json.dumps({code: value})})

    def scenes(self, device_ids):
        """The app's tap-to-run scenes of the homes the given devices are in: [{"id", "name", "home"}]."""
        homes = []
        for device_id in device_ids:
            owner = str((self._request("/v1.0/devices/%s" % device_id) or {}).get("owner_id") or "")
            if owner and owner not in homes:
                homes.append(owner)
            if homes:
                break  # one home is the usual case; the first device found tells it
        found = []
        for home in homes:
            for scene in self._request("/v1.0/homes/%s/scenes" % home) or []:
                if isinstance(scene, dict) and scene.get("scene_id") and scene.get("name"):
                    found.append({"id": str(scene["scene_id"]), "name": str(scene["name"])[:80], "home": home})
        return found

    def run_scene(self, home, scene_id):
        self._request("/v1.0/homes/%s/scenes/%s/trigger" % (home, scene_id), action="POST")


class TuyaConnection(Connection):
    """The standard Connection for one Tuya device (a stored record with its local key). With the controller's
    Tuya cloud account (record["cloud"]: a CloudLink) a device that does not answer on the home network, or has no
    address there (a sleeping battery sensor, one added through the cloud), is read and set through the cloud."""

    def __init__(self, record):
        super().__init__()
        self.address = record["address"]
        self.plug = Plug(record["address"], record["ip"], record["key"], record.get("version")) if record.get("ip")             and record.get("key") else None
        self.cloud = record.get("cloud")
        self.scene_sources = list(record.get("scene_sources") or [])  # devices whose home's scenes are listed
        self.through_cloud = False  # how it was last reached (its diagnostics tell)
        self._available = False

    @classmethod
    def around(cls, plug):
        """A Connection over a plug link the controller already holds (its key stays there)."""
        link = cls.__new__(cls)
        Connection.__init__(link)
        link.plug, link._available = plug, False
        link.address, link.cloud, link.through_cloud = getattr(plug, "address", None), None, False
        link.scene_sources = []
        return link

    def _call(self, method, *args):
        try:
            result = method(*args)
        except TuyaError:
            self._available = False
            raise
        self._available = True
        return result

    def connect(self):
        self.dps()

    def close(self):
        self._available = False  # tinytuya opens a socket per call

    @property
    def available(self):
        return self._available

    def _either(self, local, cloud):
        """The home network first; the cloud when it does not answer there (or has no address) and is kept."""
        if self.plug is not None:
            try:
                result = self._call(local)
                self.through_cloud = False
                return result
            except TuyaError as error:
                if self.cloud is None or error.reason == "bad_key":
                    raise
        if self.cloud is None:
            self._available = False
            raise TuyaError("unreachable", "no address on the home network")
        result = self._call(cloud)
        self.through_cloud = True
        return result

    def dps(self, wanted=None, local=True):
        """Its DPs: on the home network first, else through the kept cloud account; local=False: the cloud only (a
        sleeping sensor between its wakes: the cloud keeps its last report)."""
        if not local and self.cloud is not None:
            result = self._call(lambda: self.cloud.dps(self.address))
            self.through_cloud = True
            return result
        return self._either(lambda: self.plug.dps(wanted), lambda: self.cloud.dps(self.address))

    def set_dp(self, dp, value):
        return self._either(lambda: self.plug.set_dp(dp, value), lambda: self.cloud.set_dp(self.address, dp, value))

    def scenes(self):
        """The app's scenes (the "Tuya app scenes" device): through the kept cloud account only."""
        if self.cloud is None:
            raise TuyaError("cloud_auth", "no Tuya cloud account is kept on this controller")
        self.through_cloud = True
        return self._call(self.cloud.scenes, self.scene_sources)

    def run_scene(self, scene):
        if self.cloud is None:
            raise TuyaError("cloud_auth", "no Tuya cloud account is kept on this controller")
        return self._call(self.cloud.run_scene, scene["home"], scene["id"])
