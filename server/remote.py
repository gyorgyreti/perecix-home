"""Remote access on the central's side: registration with the relays (relay.py) and the tunnel to them.

Only the current central runs the tunnel, to every relay at once: if a relay fails, the others still carry
the home; if the central fails, the controller that takes over opens the tunnel with the same name, token
and certificate (they are in the central's database, so in every standby's copy) and a higher epoch, which
the relays prefer. The browser's TLS ends here, on the Pi; the relay only copies encrypted bytes.

A request arriving through the tunnel is handed to the central's own HTTP or WebSocket port (by its path)
with two added headers: a per-process secret (so the central knows it came from the internet) and the
browser's address. Headers of that name sent by the browser are removed first.
"""

import json
import select
import socket
import ssl
import threading
import time
from pathlib import Path

from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.x509.oid import NameOID

from relay import tunnel_mac

POOL = 8  # idle connections kept open to each relay (a browser opens several at once)
TUNNEL_HEADER = b"x-george-tunnel"
ADDRESS_HEADER = b"x-george-remote-addr"


class RemoteError(Exception):
    def __init__(self, code, detail=""):
        super().__init__(detail or code)
        self.code = code


def remote_config(config):
    """The config's "remote" section, or None when remote access is not set up for this installation."""
    remote = config.get("remote")
    if not remote or not remote.get("relays") or not remote.get("domain"):
        return None
    return remote


def read_line(sock, limit=4096):
    """One line from a raw socket, byte by byte, so nothing after it is consumed (TLS follows)."""
    data = bytearray()
    while len(data) < limit:
        byte = sock.recv(1)
        if not byte:
            raise ConnectionError("closed")
        if byte == b"\n":
            return data.decode("ascii", "replace").strip()
        data += byte
    raise ValueError("line too long")


def _new_key_and_csr():
    """A fresh key pair (it never leaves this machine) and a certificate request; the relay fills in the name."""
    key = ec.generate_private_key(ec.SECP256R1())
    csr = (x509.CertificateSigningRequestBuilder()
           .subject_name(x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "george-home")]))
           .sign(key, hashes.SHA256()))
    return (key.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8,
                              serialization.NoEncryption()).decode("ascii"),
            csr.public_bytes(serialization.Encoding.PEM).decode("ascii"))


def _api_context(ca_file):
    return ssl.create_default_context(cafile=str(ca_file)) if ca_file else ssl.create_default_context()


def _request(relay, context, request, limit=65536):
    """One request to one relay's registration API (over TLS) and its JSON reply."""
    with socket.create_connection((relay["host"], relay["api_port"]), timeout=5) as raw, \
            context.wrap_socket(raw, server_hostname=relay["host"]) as sock:
        sock.sendall((json.dumps(request) + "\n").encode("utf-8"))
        with sock.makefile("rb") as stream:
            line = stream.readline(limit)
    if not line.endswith(b"\n"):
        raise ValueError("no complete reply")
    return json.loads(line)


def _ask(remote, ca_file, request):
    """Sends one request to the first relay that answers (over TLS); returns {"home", "hostname", "token",
    "cert", "key"} with the new private key."""
    key, csr = _new_key_and_csr()
    request = dict(request, csr=csr)
    context = _api_context(ca_file)
    last = None
    for relay in remote["relays"]:
        try:
            reply = _request(relay, context, request)
        except (OSError, ValueError) as error:
            last = error
            continue
        if not reply.get("ok"):
            raise RemoteError(reply.get("error", "refused"))
        return {"home": reply["home"], "hostname": reply["hostname"], "token": reply["token"],
                "cert": reply["cert"], "key": key}
    raise RemoteError("relay_unreachable", str(last or "no relay"))


def register(remote, ca_file, device):
    """First registration of this home, proved by the device's label ({"serial", "claim_code"}): the relay
    gives a random name. The claim code goes only to the relay, over TLS."""
    if not device or not device.get("serial") or not device.get("claim_code"):
        raise RemoteError("no_device_claim")
    return _ask(remote, ca_file, {"op": "register", "serial": device["serial"], "claim": device["claim_code"]})


def rotate(remote, ca_file, home, token):
    """A new random name for this home; the old one stops for good."""
    return _ask(remote, ca_file, {"op": "rotate", "home": home, "token": token})


def renew(remote, ca_file, home, token):
    """A new certificate for the same name."""
    return _ask(remote, ca_file, {"op": "renew", "home": home, "token": token})


def usage(remote, ca_file, home, token):
    """The traffic every relay counted for this home, asked in parallel: [{"name", "ok", "hours", "error"}],
    hours as {"2026-11-23T14" (UTC): [down, up, connections]}. The numbers come from the relays, not from here."""
    context = _api_context(ca_file)
    results = [{"name": relay["name"], "ok": False, "hours": {}, "minutes": {}, "error": "relay_unreachable"} for relay in remote["relays"]]

    def ask(index, relay):
        try:
            reply = _request(relay, context, {"op": "usage", "home": home, "token": token}, limit=8 * 1024 * 1024)
        except (OSError, ValueError):
            return
        hours = reply.get("hours") if isinstance(reply.get("hours"), dict) else {}
        minutes = reply.get("minutes") if isinstance(reply.get("minutes"), dict) else {}
        results[index] = {"name": relay["name"], "ok": bool(reply.get("ok")), "hours": hours, "minutes": minutes,
                          "error": None if reply.get("ok") else reply.get("error", "refused")}

    threads = [threading.Thread(target=ask, args=(index, relay), daemon=True) for index, relay in enumerate(remote["relays"])]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(8)
    return [dict(result) for result in results]


def rewrite_head(head, secret, address):
    """The request head with our two headers; the browser's own headers of those names are dropped."""
    lines = head.split(b"\r\n")
    kept = [line for line in lines[1:] if line and not line.lower().startswith((TUNNEL_HEADER, ADDRESS_HEADER))]
    added = [b"X-George-Tunnel: " + secret.encode("ascii"), b"X-George-Remote-Addr: " + address.encode("ascii")]
    return b"\r\n".join([lines[0]] + kept + added) + b"\r\n\r\n"


def read_head(sock, limit=65536):
    data = b""
    while b"\r\n\r\n" not in data:
        chunk = sock.recv(16384)
        if not chunk:
            raise ConnectionError("closed before the request")
        data += chunk
        if len(data) > limit:
            raise ValueError("request head too large")
    head, rest = data.split(b"\r\n\r\n", 1)
    return head + b"\r\n\r\n", rest


def pump(tls, backend):
    """Copies bytes both ways in one thread (an SSL socket must not be read and written from two)."""
    tls.settimeout(None)
    backend.settimeout(None)
    while True:
        ready = [tls] if tls.pending() else select.select([tls, backend], [], [], 300)[0]
        if not ready:
            return
        for source in ready:
            target = backend if source is tls else tls
            try:
                data = source.recv(65536)
            except ssl.SSLWantReadError:
                continue
            if not data:
                return
            target.sendall(data)


class Tunnel:
    def __init__(self, remote, settings, epoch, http_port, ws_port, secret, folder, log=print):
        """`settings()` -> {"home", "hostname", "token", "cert", "key"} while remote access is on, else None."""
        self.remote, self.settings, self.epoch = remote, settings, epoch
        self.http_port, self.ws_port, self.secret = http_port, ws_port, secret
        self.folder, self.log = Path(folder), log
        self.lock = threading.Lock()
        self.idle = {relay["name"]: [] for relay in remote["relays"]}
        self.status = {relay["name"]: {"connected": False, "idle": 0, "error": None, "since": None}
                       for relay in remote["relays"]}
        self.context = None
        self.loaded = None

    def start(self):
        for relay in self.remote["relays"]:
            threading.Thread(target=self.keep, args=(relay,), daemon=True, name="tunnel-" + relay["name"]).start()

    def describe(self):
        with self.lock:
            return [{"name": name, **dict(value, idle=len(self.idle[name]))} for name, value in self.status.items()]

    def tls_context(self, current):
        """The server TLS context with the home's certificate (reloaded when it changes)."""
        with self.lock:
            if self.loaded == current["cert"]:
                return self.context
        self.folder.mkdir(parents=True, exist_ok=True)
        cert_path, key_path = self.folder / "remote-cert.pem", self.folder / "remote-key.pem"
        cert_path.write_text(current["cert"], encoding="ascii")
        key_path.write_text(current["key"], encoding="ascii")
        context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        context.minimum_version = ssl.TLSVersion.TLSv1_2
        context.load_cert_chain(cert_path, key_path)
        with self.lock:
            self.context, self.loaded = context, current["cert"]
        return context

    def close_idle(self, name):
        with self.lock:
            sockets, self.idle[name] = self.idle[name], []
        for sock in sockets:
            try:
                sock.close()
            except OSError:
                pass

    def set_status(self, name, connected, error=None):
        with self.lock:
            state = self.status[name]
            if connected and not state["connected"]:
                state["since"] = time.time()
                self.log("remote access: connected to %s" % name)
            elif not connected and state["connected"]:
                self.log("remote access: lost %s (%s)" % (name, error))
            state.update(connected=connected, error=error)

    def keep(self, relay):
        """Keeps POOL idle connections open to one relay while remote access is on."""
        name, home, wait = relay["name"], None, 1
        while True:
            current = self.settings()
            if not current:
                self.close_idle(name)
                self.set_status(name, False)
                home = None
                time.sleep(1)
                continue
            if current["home"] != home:  # turned on, or another name: start over
                self.close_idle(name)
                home = current["home"]
            with self.lock:
                missing = POOL - len(self.idle[name])
            if missing <= 0:
                time.sleep(0.2)
                continue
            try:
                context = self.tls_context(current)
                sock = self.open(relay, current)
            except (OSError, ValueError, RemoteError) as error:
                code = error.code if isinstance(error, RemoteError) else error.__class__.__name__
                self.set_status(name, False, code)
                time.sleep(wait)
                wait = min(wait * 2, 10)
                continue
            wait = 1
            self.set_status(name, True)
            with self.lock:
                self.idle[name].append(sock)
            threading.Thread(target=self.serve, args=(name, sock, context), daemon=True).start()

    def open(self, relay, current):
        sock = socket.create_connection((relay["host"], relay["tunnel_port"]), timeout=5)
        try:
            greeting = read_line(sock)
            if not greeting.startswith("HELLO "):
                raise RemoteError("protocol")
            hello = {"home": current["home"], "epoch": self.epoch, "mac": tunnel_mac(current["token"], greeting[6:])}
            sock.sendall((json.dumps(hello) + "\n").encode("ascii"))
            answer = read_line(sock)
            if answer != "OK":
                raise RemoteError(answer.replace("ERR ", "") or "refused")
        except BaseException:
            sock.close()
            raise
        return sock

    def serve(self, name, sock, context):
        """Waits on one idle connection; when a browser arrives, serves it here."""
        try:
            sock.settimeout(3 * 20 + 15)  # the relay pings every 20 s
            while True:
                line = read_line(sock, 200)
                if line == "PING":
                    continue
                if line.startswith("OPEN "):
                    address = line.split()[1]
                    break
                raise ValueError("unexpected line")
        except (OSError, ValueError):
            with self.lock:
                if sock in self.idle[name]:
                    self.idle[name].remove(sock)
            sock.close()
            return
        with self.lock:
            if sock in self.idle[name]:
                self.idle[name].remove(sock)  # the keeper opens a new one
        backend = None
        try:
            sock.settimeout(15)
            tls = context.wrap_socket(sock, server_side=True)
            head, rest = read_head(tls)
            path = head.split(b" ", 2)[1] if head.count(b" ") >= 2 else b"/"
            port = self.ws_port if path == b"/browser" or path.startswith(b"/browser?") else self.http_port
            backend = socket.create_connection(("127.0.0.1", port), timeout=5)
            backend.sendall(rewrite_head(head, self.secret, address) + rest)
            pump(tls, backend)
        except (OSError, ValueError, ssl.SSLError):
            pass
        finally:
            for item in (backend, sock):
                try:
                    if item is not None:
                        item.close()
                except OSError:
                    pass
