"""The controller's own sounds for Cast devices (a doorbell, a notification, an alarm): made here as WAV (no file
to ship, no download) and served over HTTP on the controller, at an address the device can reach.

A Cast device plays only what it fetches itself, so a sound is a URL: http://<the controller's address towards the
device>:<port>/chime/<name>.wav. The server starts at the first sound and serves only these few files, and the
central's spoken announcements while they are kept (drivers/_core/clips.py): /clip/<id>.wav.
"""

import io
import math
import socket
import struct
import threading
import wave
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from drivers._core import clips

RATE = 22050
# name -> [(frequency Hz, seconds)], a 0 frequency is silence.
SOUNDS = {
    "doorbell": [(659.3, 0.45), (523.3, 0.7)],
    "notify": [(880.0, 0.12), (0, 0.06), (1318.5, 0.18)],
    "alarm": [(988.0, 0.25), (740.0, 0.25)] * 4,
}
# What the speaker's screen shows while it plays (a Nest Hub): its English name; the Hungarian in strings.hu.json.
TITLES = {"doorbell": "Doorbell", "notify": "Notification", "alarm": "Alarm", "announcement": "Announcement"}


def render(name):
    """The sound as WAV bytes (mono, 16 bit), each tone with a short fade so it does not click."""
    frames = bytearray()
    for frequency, seconds in SOUNDS[name]:
        count = int(RATE * seconds)
        fade = max(1, int(RATE * 0.02))
        for index in range(count):
            envelope = min(1.0, index / fade, (count - index) / fade)
            value = 0.0 if not frequency else math.sin(2 * math.pi * frequency * index / RATE) * 0.6 * envelope
            frames += struct.pack("<h", int(value * 32767))
    out = io.BytesIO()
    with wave.open(out, "wb") as file:
        file.setnchannels(1)
        file.setsampwidth(2)
        file.setframerate(RATE)
        file.writeframes(bytes(frames))
    return out.getvalue()


def address_towards(host):
    """This machine's address on the way to `host` (no packet is sent: a UDP socket only picks the route)."""
    probe = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        probe.connect((host, 9))
        return probe.getsockname()[0]
    except OSError:
        return "127.0.0.1"
    finally:
        probe.close()


class ChimeServer:
    def __init__(self):
        self._server = None
        self._lock = threading.Lock()
        self._cache = {}

    def _start(self):
        with self._lock:
            if self._server is not None:
                return self._server.server_address[1]
            server = self

            class Handler(BaseHTTPRequestHandler):
                def log_message(self, *args):
                    pass

                def do_GET(self):
                    path = self.path.strip("/")
                    if path.startswith("clip/"):
                        found = clips.get(path.removeprefix("clip/").removesuffix(".wav"))
                        content_type, data = found if found else (None, None)
                    else:
                        name = path.removeprefix("chime/").removesuffix(".wav")
                        content_type, data = ("audio/wav", server.sound(name)) if name in SOUNDS else (None, None)
                    if data is None:
                        self.send_response(404)
                        self.end_headers()
                        return
                    self.send_response(200)
                    self.send_header("Content-Type", content_type)
                    self.send_header("Content-Length", str(len(data)))
                    self.end_headers()
                    self.wfile.write(data)

            # Every interface: the Cast device fetches it over the home network.
            self._server = ThreadingHTTPServer(("0.0.0.0", 0), Handler)
            threading.Thread(target=self._server.serve_forever, daemon=True, name="cast-chime").start()
            return self._server.server_address[1]

    def sound(self, name):
        if name not in self._cache:
            self._cache[name] = render(name)
        return self._cache[name]

    def url(self, name, device_host):
        if name not in SOUNDS:
            raise KeyError(name)
        port = self._start()
        return "http://%s:%d/chime/%s.wav" % (address_towards(device_host), port, name)

    def clip_url(self, clip_id, device_host):
        """A kept clip's address for the device (KeyError: none such, or it is gone)."""
        if clips.get(clip_id) is None:
            raise KeyError(clip_id)
        port = self._start()
        return "http://%s:%d/clip/%s.wav" % (address_towards(device_host), port, clip_id)

    def close(self):
        with self._lock:
            if self._server is not None:
                self._server.shutdown()
                self._server.server_close()
                self._server = None
