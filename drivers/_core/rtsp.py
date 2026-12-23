"""RTSP for cameras, pure Python: a client that reads a camera's H.264 (RTP over the RTSP connection, "interleaved"
TCP: no UDP ports to open, the same through any network) and talks back to it (ONVIF's audio backchannel, G.711
mu-law), and a small server for the simulated cameras. Digest and Basic authentication. Only the standard library.

The client gives frames: (list of NAL units, RTP timestamp at 90 kHz, keyframe); nothing is decoded or re-encoded.
"""

import base64
import hashlib
import re
import secrets
import socket
import struct
import threading
import time
from urllib.parse import urlsplit, urlunsplit

from drivers._core import video

TIMEOUT = 8
KEEPALIVE = 25          # seconds between keep-alive requests (most cameras end a session after 60 s of silence)
BACKCHANNEL = "www.onvif.org/ver20/backchannel"
MAX_PACKET = 1200       # an RTP payload at most this long (a bigger NAL goes in FU-A pieces)


class RtspError(Exception):
    """`code`: one of the common driver error codes (unreachable, auth_failed, unsupported, protocol_error)."""

    def __init__(self, code, message):
        super().__init__(message)
        self.code = code


# ---- SDP ---------------------------------------------------------------------------------------------------------

def parse_sdp(text, base):
    """The media of an SDP: [{"kind": "video"|"audio", "payload", "codec", "rate", "control" (absolute URL),
    "fmtp", "sendonly"}]."""
    media, current = [], None
    for line in text.replace("\r\n", "\n").split("\n"):
        if line.startswith("m="):
            parts = line[2:].split()
            current = {"kind": parts[0], "payload": int(parts[3]) if len(parts) > 3 and parts[3].isdigit() else None,
                       "codec": None, "rate": None, "control": None, "fmtp": "", "sendonly": False}
            media.append(current)
        elif current is None:
            continue
        elif line.startswith("a=rtpmap:"):
            number, _, rest = line[9:].partition(" ")
            if number.isdigit() and int(number) == current["payload"]:
                codec = rest.split("/")
                current["codec"], current["rate"] = codec[0].upper(), int(codec[1]) if len(codec) > 1 and codec[1].isdigit() else None
        elif line.startswith("a=fmtp:"):
            current["fmtp"] = line.partition(" ")[2]
        elif line.startswith("a=control:"):
            control = line[10:].strip()
            current["control"] = control if control.startswith("rtsp://") else base.rstrip("/") + "/" + control.lstrip("/") \
                if control != "*" else base
        elif line.strip() == "a=sendonly":
            current["sendonly"] = True
    for item in media:
        if item["payload"] == 0 and not item["codec"]:
            item["codec"], item["rate"] = "PCMU", 8000
        item["control"] = item["control"] or base
    return media


def sprop(fmtp, codec="H264"):
    """The parameter sets of an fmtp: H.264's sprop-parameter-sets (SPS, PPS), H.265's sprop-vps, -sps and -pps
    (RFC 7798), or []."""
    names = ("sprop-parameter-sets",) if codec == "H264" else ("sprop-vps", "sprop-sps", "sprop-pps")
    nals = []
    for name in names:
        found = re.search(r"(?:^|[;\s])%s=([^;\s]+)" % name, fmtp or "")
        for part in found.group(1).split(",") if found else []:
            try:
                nals.append(base64.b64decode(part + "=" * (-len(part) % 4)))
            except ValueError:
                pass
    return [nal for nal in nals if nal]


# ---- authentication ----------------------------------------------------------------------------------------------

def authorization(challenge, method, uri, username, password):
    """The Authorization header for a WWW-Authenticate challenge (Digest MD5, or Basic)."""
    if challenge.lower().startswith("basic"):
        return "Basic " + base64.b64encode(("%s:%s" % (username, password)).encode()).decode()
    fields = dict(re.findall(r'(\w+)="?([^",]*)"?', challenge))
    realm, nonce = fields.get("realm", ""), fields.get("nonce", "")
    ha1 = hashlib.md5(("%s:%s:%s" % (username, realm, password)).encode()).hexdigest()
    ha2 = hashlib.md5(("%s:%s" % (method, uri)).encode()).hexdigest()
    if "auth" in (fields.get("qop") or "").split(","):
        cnonce, count = secrets.token_hex(8), "00000001"
        response = hashlib.md5(("%s:%s:%s:%s:auth:%s" % (ha1, nonce, count, cnonce, ha2)).encode()).hexdigest()
        return ('Digest username="%s", realm="%s", nonce="%s", uri="%s", response="%s", qop=auth, nc=%s, cnonce="%s"'
                % (username, realm, nonce, uri, response, count, cnonce))
    response = hashlib.md5(("%s:%s:%s" % (ha1, nonce, ha2)).encode()).hexdigest()
    return 'Digest username="%s", realm="%s", nonce="%s", uri="%s", response="%s"' % (username, realm, nonce, uri, response)


# ---- the client --------------------------------------------------------------------------------------------------

class RtspClient:
    """One RTSP session over TCP. `url` may hold no user (it is given apart)."""

    def __init__(self, url, username="", password="", timeout=TIMEOUT):
        parts = urlsplit(url)
        if parts.scheme != "rtsp" or not parts.hostname:
            raise RtspError("invalid_value", "not an rtsp:// address")
        self.url = urlunsplit(("rtsp", "%s:%d" % (parts.hostname, parts.port or 554), parts.path or "/", parts.query, ""))
        self.username = username or (parts.username or "")
        self.password = password or (parts.password or "")
        self.host, self.port = parts.hostname, parts.port or 554
        self.timeout = timeout
        self.sock = None
        self.buffer = b""
        self.cseq = 0
        self.session = None
        self.challenge = None
        self.lock = threading.Lock()   # writes (requests and RTP sent back) from two threads

    def connect(self):
        try:
            self.sock = socket.create_connection((self.host, self.port), timeout=self.timeout)
        except OSError as error:
            raise RtspError("unreachable", str(error))

    def close(self):
        if self.sock is not None:
            try:
                self.sock.close()
            except OSError:
                pass
            self.sock = None

    def _send(self, data):
        with self.lock:
            sock = self.sock  # closed meanwhile by the reading side (a stop while it ends)
            if sock is None:
                raise RtspError("unreachable", "the connection is closed")
            try:
                sock.sendall(data)
            except OSError as error:
                raise RtspError("unreachable", str(error))

    def _fill(self):
        try:
            chunk = self.sock.recv(65536)
        except socket.timeout:
            raise RtspError("timeout", "the camera sent nothing")
        except OSError as error:
            raise RtspError("unreachable", str(error))
        if not chunk:
            raise RtspError("unreachable", "the camera closed the connection")
        self.buffer += chunk

    def read_item(self):
        """The next thing on the connection: ("rtp", channel, payload) or ("response", status, headers, body)."""
        while True:
            if self.buffer[:1] == b"$":
                if len(self.buffer) >= 4:
                    channel, length = self.buffer[1], struct.unpack(">H", self.buffer[2:4])[0]
                    if len(self.buffer) >= 4 + length:
                        payload, self.buffer = self.buffer[4:4 + length], self.buffer[4 + length:]
                        return ("rtp", channel, payload)
            elif b"\r\n\r\n" in self.buffer:
                head, _, rest = self.buffer.partition(b"\r\n\r\n")
                lines = head.decode("latin-1").split("\r\n")
                if not lines[0].startswith("RTSP/"):
                    # Not a response (a stray byte): skip to the next "$" or "RTSP/".
                    index = min([index for index in (self.buffer.find(b"$", 1), self.buffer.find(b"RTSP/", 1)) if index > 0] or [len(self.buffer)])
                    self.buffer = self.buffer[index:]
                    continue
                headers = {}
                for line in lines[1:]:
                    name, _, value = line.partition(":")
                    headers[name.strip().lower()] = value.strip()
                length = int(headers.get("content-length") or 0)
                if len(rest) >= length:
                    body, self.buffer = rest[:length], rest[length:]
                    status = int(lines[0].split()[1]) if len(lines[0].split()) > 1 and lines[0].split()[1].isdigit() else 0
                    return ("response", status, headers, body)
            elif self.buffer and self.buffer[:1] not in (b"$", b"R"):
                index = min([index for index in (self.buffer.find(b"$"), self.buffer.find(b"RTSP/")) if index >= 0] or [len(self.buffer)])
                self.buffer = self.buffer[index:]
                continue
            self._fill()

    def request(self, method, url=None, headers=None, wait=True):
        """One request -> (status, headers, body); a 401 is answered once with the account. RTP arriving meanwhile
        is passed to on_rtp (playing) or dropped."""
        url = url or self.url
        for attempt in (1, 2):
            self.cseq += 1
            lines = ["%s %s RTSP/1.0" % (method, url), "CSeq: %d" % self.cseq, "User-Agent: GeorgeHome"]
            if self.session:
                lines.append("Session: %s" % self.session)
            if self.challenge and self.username:
                lines.append("Authorization: %s" % authorization(self.challenge, method, url, self.username, self.password))
            for name, value in (headers or {}).items():
                lines.append("%s: %s" % (name, value))
            self._send(("\r\n".join(lines) + "\r\n\r\n").encode("latin-1"))
            if not wait:
                return None
            while True:
                item = self.read_item()
                if item[0] == "rtp":
                    self.on_rtp(item[1], item[2])
                    continue
                _, status, answer, body = item
                break
            if status == 401 and attempt == 1 and self.username and answer.get("www-authenticate"):
                self.challenge = answer["www-authenticate"]
                continue
            if status == 401:
                raise RtspError("auth_failed", "the camera refused the account (RTSP 401)")
            if status == 404:
                raise RtspError("unsupported", "no such stream (RTSP 404)")
            if status >= 400 or status == 0:
                raise RtspError("protocol_error", "RTSP %s %s" % (status, method))
            if answer.get("session"):
                self.session = answer["session"].split(";")[0]
            return status, answer, body

    def on_rtp(self, channel, payload):
        """RTP that came while waiting for an answer (subclasses keep it)."""


class H264Depacketizer:
    """RTP payloads of one H.264 stream -> whole frames (NAL lists), by timestamp and marker bit (RFC 6184)."""

    def __init__(self, on_frame):
        self.on_frame = on_frame
        self.nals, self.timestamp, self.fragment = [], None, None

    def packet(self, data):
        if len(data) < 12 or data[0] >> 6 != 2:
            return
        csrc, extension, marker = data[0] & 0x0F, data[0] & 0x10, data[1] & 0x80
        timestamp = struct.unpack(">I", data[4:8])[0]
        offset = 12 + 4 * csrc
        if extension and len(data) >= offset + 4:
            offset += 4 + 4 * struct.unpack(">H", data[offset + 2:offset + 4])[0]
        payload = data[offset:]
        if data[0] & 0x20 and payload:  # padding
            payload = payload[:-payload[-1]]
        if not payload:
            return
        if self.timestamp is not None and timestamp != self.timestamp and self.nals:
            self._flush()
        self.timestamp = timestamp
        kind = payload[0] & 0x1F
        if 1 <= kind <= 23:
            self.nals.append(bytes(payload))
        elif kind == 24:  # STAP-A
            index = 1
            while index + 2 <= len(payload):
                size = struct.unpack(">H", payload[index:index + 2])[0]
                self.nals.append(bytes(payload[index + 2:index + 2 + size]))
                index += 2 + size
        elif kind == 28 and len(payload) > 2:  # FU-A
            start, end = payload[1] & 0x80, payload[1] & 0x40
            if start:
                self.fragment = bytearray([(payload[0] & 0xE0) | (payload[1] & 0x1F)]) + payload[2:]
            elif self.fragment is not None:
                self.fragment += payload[2:]
            if end and self.fragment is not None:
                self.nals.append(bytes(self.fragment))
                self.fragment = None
        if marker:
            self._flush()

    def _flush(self):
        nals, self.nals = [nal for nal in self.nals if nal], []
        if nals:
            self.on_frame(nals, self.timestamp)


class H265Depacketizer(H264Depacketizer):
    """RTP payloads of one H.265 stream -> whole frames (RFC 7798: single NAL units, aggregation packets (48) and
    fragmentation units (49); a two-byte NAL header; no DONL, as sprop-max-don-diff is 0 for cameras)."""

    def packet(self, data):
        if len(data) < 12 or data[0] >> 6 != 2:
            return
        csrc, extension, marker = data[0] & 0x0F, data[0] & 0x10, data[1] & 0x80
        timestamp = struct.unpack(">I", data[4:8])[0]
        offset = 12 + 4 * csrc
        if extension and len(data) >= offset + 4:
            offset += 4 + 4 * struct.unpack(">H", data[offset + 2:offset + 4])[0]
        payload = data[offset:]
        if data[0] & 0x20 and payload:  # padding
            payload = payload[:-payload[-1]]
        if len(payload) < 3:
            return
        if self.timestamp is not None and timestamp != self.timestamp and self.nals:
            self._flush()
        self.timestamp = timestamp
        kind = (payload[0] >> 1) & 0x3F
        if kind < 48:
            self.nals.append(bytes(payload))
        elif kind == 48:  # an aggregation packet
            index = 2
            while index + 2 <= len(payload):
                size = struct.unpack(">H", payload[index:index + 2])[0]
                self.nals.append(bytes(payload[index + 2:index + 2 + size]))
                index += 2 + size
        elif kind == 49:  # a fragmentation unit
            start, end, original = payload[2] & 0x80, payload[2] & 0x40, payload[2] & 0x3F
            if start:
                self.fragment = bytearray([(payload[0] & 0x81) | (original << 1), payload[1]]) + payload[3:]
            elif self.fragment is not None:
                self.fragment += payload[3:]
            if end and self.fragment is not None:
                self.nals.append(bytes(self.fragment))
                self.fragment = None
        if marker:
            self._flush()


REPLAY = "onvif-replay"


def clock_range(start):
    """An RTSP Range from a moment (Unix seconds) on, in absolute time: "clock=20261205T060000Z-"."""
    return "clock=%s-" % time.strftime("%Y%m%dT%H%M%SZ", time.gmtime(start))


def parse_clock(value):
    """The start of a "clock=...-" Range (Unix seconds), or None."""
    import calendar
    found = re.match(r"\s*clock=(\d{8}T\d{6})(?:\.\d+)?Z", value or "")
    if not found:
        return None
    return calendar.timegm(time.strptime(found.group(1), "%Y%m%dT%H%M%S"))


class StreamReader(RtspClient):
    """A camera's video: DESCRIBE, SETUP (interleaved), PLAY, then frames to on_frame(nals, timestamp) until stop().
    `replay_from`: a recording on the camera played from that moment (Unix seconds; ONVIF replay) instead of live."""

    def __init__(self, url, username="", password="", on_frame=None, timeout=TIMEOUT, replay_from=None):
        super().__init__(url, username, password, timeout)
        self.replay_from = replay_from
        self.parameters = []          # the parameter sets from the SDP (SPS, PPS; H.265: VPS, SPS, PPS)
        self.codec = None             # "H264" or "H265"
        self.on_frame = on_frame or (lambda nals, timestamp: None)
        self.depacketizer = H264Depacketizer(self.on_frame)
        self.stopped = threading.Event()

    def on_rtp(self, channel, payload):
        if channel == 0:
            self.depacketizer.packet(payload)

    def open(self):
        self.connect()
        require = {"Require": REPLAY} if self.replay_from is not None else {}
        _, _, body = self.request("DESCRIBE", headers=dict(require, Accept="application/sdp"))
        media = parse_sdp(body.decode("latin-1"), self.url)
        track = next((item for item in media if item["kind"] == "video"), None)
        if track is None:
            raise RtspError("unsupported", "the stream has no video")
        self.codec = {"HEVC": "H265"}.get(track["codec"], track["codec"])
        if self.codec not in ("H264", "H265"):
            raise RtspError("unsupported", "the stream is %s, not H.264 or H.265" % self.codec)
        if self.codec == "H265":
            self.depacketizer = H265Depacketizer(self.on_frame)
        self.parameters = sprop(track["fmtp"], self.codec)
        self.request("SETUP", track["control"], dict(require, Transport="RTP/AVP/TCP;unicast;interleaved=0-1"))
        if self.replay_from is not None:  # played at its own pace (Rate-Control), from that moment
            self.request("PLAY", headers=dict(require, Range=clock_range(self.replay_from), **{"Rate-Control": "yes"}))
        else:
            self.request("PLAY", headers={"Range": "npt=0.000-"})

    def run(self):
        """Reads until stop() or an error (RtspError)."""
        last = time.monotonic()
        self.sock.settimeout(self.timeout)
        while not self.stopped.is_set():
            item = self.read_item()
            if item[0] == "rtp":
                self.on_rtp(item[1], item[2])
            if time.monotonic() - last > KEEPALIVE:
                last = time.monotonic()
                self.request("GET_PARAMETER", wait=False)

    def stop(self):
        self.stopped.set()
        try:
            if self.sock is not None:
                self.request("TEARDOWN", wait=False)
        except RtspError:
            pass
        self.close()


class Talker(RtspClient):
    """Sound to a camera's speaker over ONVIF's audio backchannel: G.711 mu-law at 8 kHz, RTP over the RTSP
    connection. open() -> True when the camera has a backchannel; send(mu-law bytes) then; close()."""

    def __init__(self, url, username="", password="", timeout=TIMEOUT):
        super().__init__(url, username, password, timeout)
        self.channel, self.payload, self.sequence, self.timestamp = 2, 0, 0, 0
        self.ssrc = secrets.randbits(32)
        self.sent = 0

    def open(self):
        self.connect()
        require = {"Require": BACKCHANNEL}
        _, _, body = self.request("DESCRIBE", headers=dict(require, Accept="application/sdp"))
        media = parse_sdp(body.decode("latin-1"), self.url)
        track = next((item for item in media if item["kind"] == "audio" and item["sendonly"] and item["codec"] == "PCMU"), None)
        if track is None:
            return False
        self.payload = track["payload"] if track["payload"] is not None else 0
        self.request("SETUP", track["control"], dict(require, Transport="RTP/AVP/TCP;unicast;interleaved=2-3"))
        self.request("PLAY", headers=require)
        return True

    def send(self, mulaw):
        """mu-law samples (8 kHz): sent in 20 ms packets."""
        for index in range(0, len(mulaw), 160):
            chunk = mulaw[index:index + 160]
            header = struct.pack(">BBHII", 0x80, self.payload & 0x7F, self.sequence & 0xFFFF, self.timestamp & 0xFFFFFFFF, self.ssrc)
            packet = header + chunk
            self._send(b"$" + bytes([self.channel]) + struct.pack(">H", len(packet)) + packet)
            self.sequence += 1
            self.timestamp += len(chunk)
            self.sent += len(chunk)

    def end(self):
        try:
            self.request("TEARDOWN", wait=False)
        except RtspError:
            pass
        self.close()


# ---- RTP out (the server's side) ---------------------------------------------------------------------------------

def packetize(nals, timestamp, sequence, ssrc, payload_type=96, codec="H264"):
    """RTP packets of one frame (single NAL or fragments: H.264 FU-A, H.265 FU); the last carries the marker ->
    ([packets], next seq)."""
    packets = []
    for index, nal in enumerate(nals):
        last = index == len(nals) - 1
        if len(nal) <= MAX_PACKET:
            pieces = [nal]
        elif codec == "H265":
            kind, body = (nal[0] >> 1) & 0x3F, nal[2:]
            pieces = []
            for start in range(0, len(body), MAX_PACKET):
                part = body[start:start + MAX_PACKET]
                flags = (0x80 if start == 0 else 0) | (0x40 if start + MAX_PACKET >= len(body) else 0)
                pieces.append(bytes([(nal[0] & 0x81) | (49 << 1), nal[1], flags | kind]) + part)
        else:
            head, body = nal[0], nal[1:]
            pieces = []
            for start in range(0, len(body), MAX_PACKET):
                part = body[start:start + MAX_PACKET]
                flags = (0x80 if start == 0 else 0) | (0x40 if start + MAX_PACKET >= len(body) else 0)
                pieces.append(bytes([(head & 0xE0) | 28, flags | (head & 0x1F)]) + part)
        for number, piece in enumerate(pieces):
            marker = 0x80 if last and number == len(pieces) - 1 else 0
            packets.append(struct.pack(">BBHII", 0x80, marker | payload_type, sequence & 0xFFFF, timestamp & 0xFFFFFFFF, ssrc) + piece)
            sequence += 1
    return packets, sequence


# ---- a small server (the simulated cameras) ----------------------------------------------------------------------

class RtspServer:
    """Serves one H.264 picture source over RTSP (interleaved TCP), with Digest authentication by an account, and
    takes sound on ONVIF's backchannel (`heard` counts the mu-law bytes). `frame()` -> [NALs] of one picture; `fps`
    pictures a second. A PLAY with "Require: onvif-replay" and a clock Range is a replay of the recording from that
    moment: `frame(when)` gives the picture of then (`replays` keeps the asked starts). For tests and the simulated
    cameras; not a general server."""

    def __init__(self, frame, account, fps=4, backchannel=True, size=(320, 180), codec="H264"):
        """`codec`: what frame() gives, "H264" or "H265" (then the parameter sets are hevc's)."""
        import socketserver
        self.frame, self.account, self.fps, self.backchannel = frame, account, fps, backchannel
        self.width, self.height = size
        self.codec = codec
        if codec == "H265":
            from . import hevc
            self.vps, self.sps, self.pps = hevc.encoder_parameters(self.width, self.height)
        else:
            self.vps, (self.sps, self.pps) = None, video.encoder_parameters(self.width, self.height)
        self.heard = 0
        self.sessions = 0
        self.replays = []
        self.clients = set()
        self.realm, self.nonce = "camera", secrets.token_hex(8)
        server = self

        class Handler(socketserver.BaseRequestHandler):
            def handle(self):
                server._serve(self.request)

        class Threading(socketserver.ThreadingTCPServer):
            daemon_threads = True
            allow_reuse_address = True

        self.server = Threading(("127.0.0.1", 0), Handler)
        self.port = self.server.server_address[1]
        threading.Thread(target=self.server.serve_forever, daemon=True, name="rtsp-sim").start()

    @property
    def url(self):
        return "rtsp://127.0.0.1:%d/stream" % self.port

    def close(self):
        self.server.shutdown()
        self.server.server_close()
        for sock in list(self.clients):  # the sessions still playing end too
            try:
                sock.shutdown(2)
            except OSError:
                pass

    def _authorised(self, method, headers):
        given = headers.get("authorization") or ""
        if not given.startswith("Digest "):
            return False
        fields = dict(re.findall(r'(\w+)="?([^",]*)"?', given))
        username, password = self.account
        ha1 = hashlib.md5(("%s:%s:%s" % (username, self.realm, password)).encode()).hexdigest()
        ha2 = hashlib.md5(("%s:%s" % (method, fields.get("uri", ""))).encode()).hexdigest()
        if fields.get("qop") == "auth":
            expected = hashlib.md5(("%s:%s:%s:%s:auth:%s" % (ha1, self.nonce, fields.get("nc"), fields.get("cnonce"), ha2)).encode()).hexdigest()
        else:
            expected = hashlib.md5(("%s:%s:%s" % (ha1, self.nonce, ha2)).encode()).hexdigest()
        return fields.get("username") == username and fields.get("response") == expected

    def _sdp(self, backchannel):
        encoded = lambda nal: base64.b64encode(nal).decode()  # noqa: E731
        if self.codec == "H265":
            track = ["a=rtpmap:96 H265/90000", "a=fmtp:96 sprop-vps=%s;sprop-sps=%s;sprop-pps=%s"
                     % (encoded(self.vps), encoded(self.sps), encoded(self.pps))]
        else:
            track = ["a=rtpmap:96 H264/90000", "a=fmtp:96 packetization-mode=1;profile-level-id=%s;sprop-parameter-sets=%s"
                     % (video.codec_string(self.sps)[5:], ",".join(encoded(nal) for nal in (self.sps, self.pps)))]
        lines = ["v=0", "o=- 0 0 IN IP4 127.0.0.1", "s=Perecix Home simulated camera", "t=0 0",
                 "m=video 0 RTP/AVP 96", *track, "a=control:track1", "a=recvonly"]
        if backchannel:
            lines += ["m=audio 0 RTP/AVP 0", "a=rtpmap:0 PCMU/8000", "a=control:track2", "a=sendonly"]
        return ("\r\n".join(lines) + "\r\n").encode()

    def _serve(self, sock):
        self.clients.add(sock)
        try:
            self._session(sock)
        finally:
            self.clients.discard(sock)

    def _session(self, sock):
        sock.settimeout(30)
        buffer, playing, stop = b"", None, threading.Event()
        lock = threading.Lock()
        replay = []  # the moment a replay starts at (one item), when it is one

        def send(data):
            with lock:
                sock.sendall(data)

        def stream():
            sequence, ssrc, started = 0, secrets.randbits(32), time.monotonic()
            frame_number = 0
            while not stop.is_set():
                nals = self.frame(replay[0] + time.monotonic() - started) if replay else self.frame()
                timestamp = int((time.monotonic() - started) * 90000)
                packets, sequence = packetize(nals, timestamp, sequence, ssrc, codec=self.codec)
                try:
                    for packet in packets:
                        send(b"$\x00" + struct.pack(">H", len(packet)) + packet)
                except OSError:
                    return
                frame_number += 1
                stop.wait(max(0.0, started + frame_number / self.fps - time.monotonic()))
        try:
            while True:
                while not (buffer[:1] == b"$" and len(buffer) >= 4 and len(buffer) >= 4 + struct.unpack(">H", buffer[2:4])[0]) \
                        and b"\r\n\r\n" not in buffer:
                    chunk = sock.recv(65536)
                    if not chunk:
                        return
                    buffer += chunk
                if buffer[:1] == b"$":
                    length = struct.unpack(">H", buffer[2:4])[0]
                    packet, buffer = buffer[4:4 + length], buffer[4 + length:]
                    if len(packet) > 12:
                        self.heard += len(packet) - 12
                    continue
                head, _, buffer = buffer.partition(b"\r\n\r\n")
                lines = head.decode("latin-1").split("\r\n")
                method = lines[0].split()[0]
                headers = {}
                for line in lines[1:]:
                    name, _, value = line.partition(":")
                    headers[name.strip().lower()] = value.strip()
                cseq = headers.get("cseq", "0")
                if method not in ("OPTIONS", "GET_PARAMETER") and not self._authorised(method, headers):
                    send(("RTSP/1.0 401 Unauthorized\r\nCSeq: %s\r\nWWW-Authenticate: Digest realm=\"%s\", nonce=\"%s\"\r\n\r\n"
                          % (cseq, self.realm, self.nonce)).encode())
                    continue
                extra, body = "", b""
                if method == "OPTIONS":
                    extra = "Public: OPTIONS, DESCRIBE, SETUP, PLAY, TEARDOWN, GET_PARAMETER\r\n"
                elif method == "DESCRIBE":
                    body = self._sdp(self.backchannel and BACKCHANNEL in headers.get("require", ""))
                    extra = "Content-Type: application/sdp\r\nContent-Base: %s/\r\n" % self.url
                elif method == "SETUP":
                    extra = "Transport: %s\r\nSession: sim%d;timeout=60\r\n" % (headers.get("transport", ""), id(sock) % 100000)
                elif method == "PLAY":
                    self.sessions += 1
                    moment = parse_clock(headers.get("range")) if REPLAY in headers.get("require", "") else None
                    if moment is not None:
                        replay.append(moment)
                        self.replays.append(moment)
                        extra = "Range: %s\r\n" % headers.get("range")
                    if "track2" not in lines[0] and BACKCHANNEL not in headers.get("require", "") and playing is None:
                        playing = threading.Thread(target=stream, daemon=True)
                        playing.start()
                elif method == "TEARDOWN":
                    send(("RTSP/1.0 200 OK\r\nCSeq: %s\r\n\r\n" % cseq).encode())
                    return
                send(("RTSP/1.0 200 OK\r\nCSeq: %s\r\n%sContent-Length: %d\r\n\r\n" % (cseq, extra, len(body))).encode() + body)
        except OSError:
            return
        finally:
            stop.set()
            try:
                sock.close()
            except OSError:
                pass
