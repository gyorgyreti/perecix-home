"""ONVIF: the HTTP link to one camera (SOAP requests, the snapshot picture). Standard library only.

The camera's clock may differ from ours and WS-Security's timestamp is checked against it: the link asks the camera's
time (GetSystemDateAndTime, which needs no user) when a request is refused, and signs with the difference after.
"""

import datetime
import json
import urllib.error
import urllib.request

from drivers._core.driver import Connection
from drivers._core.errors import DriverError
from drivers.onvif import protocol

TIMEOUT = 6
MAX_PICTURE = 8 * 1024 * 1024


def credentials(key):
    """The camera account kept as the record's key: JSON {"username", "password"} -> (username, password)."""
    try:
        value = json.loads(key) if key else {}
    except ValueError:
        value = {}
    if not isinstance(value, dict):
        value = {}
    return str(value.get("username") or ""), str(value.get("password") or "")


class OnvifConnection(Connection):
    """target: {"ip": host[:port], "key": the account as JSON}."""

    def __init__(self, target, timeout=TIMEOUT):
        super().__init__()
        self.ip = target["ip"]
        self.username, self.password = credentials(target.get("key"))
        self.timeout = timeout
        self.offset = datetime.timedelta(0)
        self._available = False
        self.services = {"device": "http://%s%s" % (self.ip, protocol.DEVICE_PATH)}

    def connect(self):
        self.request("device", protocol.operation("device", "GetDeviceInformation"))

    def close(self):
        self._available = False

    @property
    def available(self):
        return self._available

    def set_services(self, services):
        """The service addresses from GetCapabilities ({"media": URL, ...}), with the camera's own host kept: some
        cameras give an address another network sees them on."""
        from urllib.parse import urlsplit, urlunsplit
        for name, address in services.items():
            parts = urlsplit(address)
            self.services[name] = urlunsplit(("http", self.ip, parts.path or protocol.DEVICE_PATH, parts.query, ""))

    waits = True  # a PullMessages may wait for news here (the driver's event listener thread)

    def request(self, service, body, to=None, timeout=None):
        """One SOAP request (the operation's body) -> the answer's bytes. `to`: an address of its own (a pull
        point); `timeout`: seconds to wait for the answer when longer than usual (a PullMessages that waits).
        DriverError: unreachable / auth_failed / unsupported / protocol_error."""
        try:
            return self._post(service, body, to, timeout)
        except DriverError as error:
            if error.code != "auth_failed" or not self.username:
                raise
        self._sync_clock()  # refused: maybe our clocks differ; once more with the camera's time
        return self._post(service, body, to, timeout)

    def _post(self, service, body, to, timeout=None):
        address = to or self.services.get(service) or self.services["device"]
        created = (datetime.datetime.now(datetime.timezone.utc) + self.offset).strftime("%Y-%m-%dT%H:%M:%S.000Z")
        header = protocol.pull_header(address) if to else ""
        data = self._signed(service, body, header, created) if self.username else \
            protocol.envelope(service, body, header_extra=header)
        request = urllib.request.Request(address, data=data, method="POST",
                                         headers={"Content-Type": "application/soap+xml; charset=utf-8"})
        try:
            with urllib.request.urlopen(request, timeout=timeout or self.timeout) as response:
                answer = response.read()
        except urllib.error.HTTPError as error:
            answer = error.read() or b""
            if error.code in (401, 403) and b"Fault" not in answer:
                raise DriverError("auth_failed", "HTTP %s" % error.code)
            if error.code == 404:
                raise DriverError("unsupported", "no ONVIF service at %s" % address)
            if b"Fault" not in answer:
                raise DriverError("protocol_error", "HTTP %s" % error.code)
        except (urllib.error.URLError, OSError) as error:
            self._available = False
            raise DriverError("unreachable", str(error))
        try:
            protocol.parse(answer)
        except protocol.OnvifError as error:
            raise DriverError(error.code, str(error))
        self._available = True
        return answer

    def _signed(self, service, body, header, created):
        envelope = protocol.envelope(service, body, header_extra=header)
        security = protocol.security_header(self.username, self.password, created)
        inner = security[len("<s:Header>"):-len("</s:Header>")]
        if b"<s:Header>" in envelope:
            return envelope.replace(b"<s:Header>", b"<s:Header>" + inner.encode("utf-8"), 1)
        return envelope.replace(b"<s:Body>", security.encode("utf-8") + b"<s:Body>", 1)

    def _sync_clock(self):
        """The camera's clock (asked without a user) -> the offset our timestamps get."""
        try:
            answer = self._post_plain(protocol.operation("device", "GetSystemDateAndTime"))
            body = protocol.parse(answer)
            utc = protocol.find(body, "UTCDateTime")
            if utc is None:
                return
            values = {name: int(protocol.text(utc, name) or 0) for name in ("Year", "Month", "Day", "Hour", "Minute", "Second")}
            camera = datetime.datetime(values["Year"], values["Month"], values["Day"], values["Hour"], values["Minute"],
                                       values["Second"], tzinfo=datetime.timezone.utc)
            self.offset = camera - datetime.datetime.now(datetime.timezone.utc)
        except (DriverError, protocol.OnvifError, ValueError, TypeError):
            pass

    def _post_plain(self, body):
        request = urllib.request.Request(self.services["device"], data=protocol.envelope("device", body), method="POST",
                                         headers={"Content-Type": "application/soap+xml; charset=utf-8"})
        try:
            with urllib.request.urlopen(request, timeout=self.timeout) as response:
                return response.read()
        except (urllib.error.URLError, OSError) as error:
            raise DriverError("unreachable", str(error))

    def _on_camera(self, url):
        """The address with the camera's own host (its port kept): some cameras name a host only their own network
        knows."""
        from urllib.parse import urlsplit, urlunsplit
        parts = urlsplit(url)
        host = self.ip.rsplit(":", 1)[0] if self.ip.count(":") == 1 else self.ip
        netloc = host if parts.port is None else "%s:%d" % (host, parts.port)
        return urlunsplit((parts.scheme or "http", netloc, parts.path, parts.query, ""))

    def stream_url(self, uri):
        """The camera's RTSP address on its own host (as the picture's)."""
        return self._on_camera(uri)

    def fetch(self, url):
        """A picture from the camera (its snapshot address), with the account by Basic or Digest authentication
        -> (bytes, content type). DriverError: unreachable / auth_failed / protocol_error."""
        url = self._on_camera(url)
        manager = urllib.request.HTTPPasswordMgrWithDefaultRealm()
        if self.username:
            manager.add_password(None, url, self.username, self.password)
        opener = urllib.request.build_opener(urllib.request.HTTPDigestAuthHandler(manager),
                                             urllib.request.HTTPBasicAuthHandler(manager))
        try:
            with opener.open(url, timeout=self.timeout) as response:
                data = response.read(MAX_PICTURE + 1)
                kind = (response.headers.get("Content-Type") or "").split(";")[0].strip()
        except urllib.error.HTTPError as error:
            raise DriverError("auth_failed" if error.code in (401, 403) else "protocol_error", "HTTP %s" % error.code)
        except (urllib.error.URLError, OSError) as error:
            raise DriverError("unreachable", str(error))
        if len(data) > MAX_PICTURE:
            raise DriverError("protocol_error", "the picture is too large")
        return data, kind
