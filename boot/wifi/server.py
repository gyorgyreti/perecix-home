"""The page on the setup network (boot/wifi/page): shows the networks and takes the chosen one. It answers one thing only,
and is closed as soon as it was told."""

import base64
import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.asymmetric.x25519 import X25519PrivateKey, X25519PublicKey
from cryptography.hazmat.primitives.ciphers.aead import ChaCha20Poly1305
from cryptography.hazmat.primitives.hashes import SHA256
from cryptography.hazmat.primitives.kdf.hkdf import HKDF

PAGE = Path(__file__).resolve().parent / "page" / "dist" / "index.html"
MAX_BODY = 4096


class Sealing:
    """Opens what boot/wifi/page/seal.ts sealed. The key is new each time the setup network opens."""

    def __init__(self):
        self.secret = X25519PrivateKey.generate()
        self.public = self.secret.public_key().public_bytes_raw()

    def open(self, sealed):
        try:
            theirs, data = (base64.b64decode(sealed[name], validate=True) for name in ("key", "data"))
            shared = self.secret.exchange(X25519PublicKey.from_public_bytes(theirs))
            key = HKDF(SHA256(), 32, self.public + theirs, b"perecix wifi setup 1").derive(shared)
            message = json.loads(ChaCha20Poly1305(key).decrypt(bytes(12), data, None))
        except (InvalidTag, KeyError, TypeError, ValueError) as error:
            raise ValueError("not sealed for this machine") from error
        if not isinstance(message, dict):
            raise ValueError("not an object")
        return message


def clean_choice(message, countries):
    """What the radio may be given: {"ssid", "password", "country", "hidden"}."""
    ssid, password, country = (message.get(name) for name in ("ssid", "password", "country"))
    if not isinstance(ssid, str) or not 0 < len(ssid.encode()) <= 32 or not ssid.isprintable():
        raise ValueError("ssid")
    if not isinstance(password, str) or password and (not 8 <= len(password) <= 63 or not all(32 <= ord(char) < 127 for char in password)):
        raise ValueError("password")
    if country not in countries:
        raise ValueError("country")
    return {"ssid": ssid, "password": password, "country": country, "hidden": message.get("hidden") is True}


class SetupPage:
    def __init__(self, networks, countries, address, error=None, tried=None, bind=("0.0.0.0", 80), page=PAGE):
        self.sealing, self.choice, self.chosen = Sealing(), None, threading.Event()
        state = {"key": base64.b64encode(self.sealing.public).decode(), "address": address, "countries": countries,
                 "networks": [{name: network[name] for name in ("ssid", "signal", "secured", "supported")} for network in networks],
                 **({"error": error, "tried": tried} if error else {})}
        html, lock, outer = page.read_bytes(), threading.Lock(), self

        class Handler(BaseHTTPRequestHandler):
            timeout = 15

            def log_message(self, *args):
                pass

            def answer(self, status, body=b"", kind="application/json", **headers):
                self.send_response(status)
                for name, value in {"Content-Type": kind, "Content-Length": str(len(body)), "Cache-Control": "no-store",
                                    "X-Frame-Options": "DENY", "Connection": "close", **headers}.items():
                    self.send_header(name, value)
                self.end_headers()
                self.wfile.write(body)
                self.close_connection = True

            def do_GET(self):
                if self.path == "/":
                    return self.answer(200, html, "text/html; charset=utf-8")
                if self.path == "/api/state":
                    return self.answer(200, json.dumps(state).encode())
                # A phone asks its maker's address whether there is internet: sent here, it shows the page by itself.
                return self.answer(302, Location="http://%s:%d/" % self.connection.getsockname()[:2])

            def do_POST(self):
                try:
                    length = int(self.headers.get("Content-Length") or 0)
                    if self.path != "/api/join" or not 0 < length <= MAX_BODY \
                            or not (self.headers.get("Content-Type") or "").startswith("application/json"):
                        raise ValueError("request")
                    choice = clean_choice(outer.sealing.open(json.loads(self.rfile.read(length))), countries)
                except ValueError:
                    return self.answer(400, b'{"error": "invalid"}')
                self.answer(202, b'{"ok": true}')
                with lock:  # the first one counts
                    if not outer.chosen.is_set():
                        outer.choice = choice
                        outer.chosen.set()

        class Server(ThreadingHTTPServer):
            daemon_threads = True

            def handle_error(self, request, client_address):
                pass  # a phone that went away

        self.server = Server(bind, Handler)
        self.port = self.server.server_address[1]
        threading.Thread(target=self.server.serve_forever, daemon=True).start()

    def close(self):
        self.server.shutdown()
        self.server.server_close()
