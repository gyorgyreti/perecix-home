"""Remote access relay: lets a browser on the internet reach a home's central without any router setup.

The home's central keeps a few idle connections open to the relay (outbound, so it works behind any NAT).
A browser connects to https://<home>.<domain>; the relay reads only the server name from the TLS hello
(SNI), hands the still encrypted connection to one of that home's idle connections and copies bytes both
ways. TLS ends on the home's own Pi, with its own certificate: the relay never sees the content.

Ports (DEV defaults; production: public 443 on two relays in different zones or providers):
- public  8443: browsers (TLS passed through untouched)
- tunnel  8444: homes' idle connections (challenge-response with the home's token, never the token itself)
- api     8445: registration over TLS (a device's claim code -> a random home name, token + certificate)

A home's name is chosen by the relay: random, meaningless, and never given out again once dropped. A chosen
name would be public anyway (certificates are logged in Certificate Transparency) and could be abused
(another brand's name for phishing, a freed name reached through old bookmarks). Only a device whose serial
and claim code (on its label) are in the factory list can register; the name is bound to it.

In DEV the certificates come from a local test CA in the relay's data folder ("simulated ACME"); in
production the home's certificate would come from Let's Encrypt (DNS-01, the TXT record set by this API).
Several relays share one registry (here: the same data folder).

Traffic is counted here, not on the Pi: the Pi belongs to the user, the relay does not, so these numbers
cannot be changed from the home. Every relay counts the bytes it carries for a home (by the device's serial,
so a new address keeps the count) in hourly buckets of its own file; the home asks each relay with its token
("usage") and adds them up. The relay counts bytes only: what they were, it cannot see.

    python relay.py --name relay-a --bind 127.0.0.1
    python relay.py --name relay-b --bind 127.0.0.2
"""

import argparse
import asyncio
import datetime
import hashlib
import hmac
import ipaddress
import json
import os
import re
import secrets
import signal
import ssl
import time
from pathlib import Path

from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.x509.oid import NameOID

HOME_NAME = re.compile(r"^[a-z0-9](?:[a-z0-9-]{1,38}[a-z0-9])$")
# Random home names: 16 characters without look-alikes (no 0/o, 1/l): about 80 bits.
NAME_ALPHABET = "abcdefghijkmnpqrstuvwxyz23456789"
NAME_LENGTH = 16
PING_SECONDS = 20
CERT_DAYS = 90
USAGE_HOURS = 24 * 40  # hourly buckets kept: enough for the last 30 days and the current month
USAGE_FLUSH_SECONDS = 10


USAGE_MINUTES = 120  # per-minute buckets, kept in memory only (the last hour's load; lost at a restart)


def hour_key(moment=None):
    """The UTC hour a byte is counted in: "2026-11-23T14"."""
    return time.strftime("%Y-%m-%dT%H", time.gmtime(moment))


def minute_key(moment=None):
    """The UTC minute a byte is counted in: "2026-11-23T14:05"."""
    return time.strftime("%Y-%m-%dT%H:%M", time.gmtime(moment))


def tunnel_mac(token, nonce):
    """What a home proves itself with on the tunnel port: its token never travels there."""
    return hmac.new(token.encode("utf-8"), ("george-home-tunnel:" + nonce).encode("utf-8"), hashlib.sha256).hexdigest()


def parse_sni(record):
    """The server name of a TLS ClientHello record (bytes from its 5-byte header), or None."""
    if len(record) < 5 or record[0] != 0x16:
        raise ValueError("not a TLS handshake")
    body = record[5:5 + int.from_bytes(record[3:5], "big")]
    if not body or body[0] != 1:
        raise ValueError("not a ClientHello")
    p = 4 + 2 + 32  # handshake header, version, random
    p += 1 + body[p]  # session id
    p += 2 + int.from_bytes(body[p:p + 2], "big")  # cipher suites
    p += 1 + body[p]  # compression methods
    if p + 2 > len(body):
        return None
    end = p + 2 + int.from_bytes(body[p:p + 2], "big")
    p += 2
    while p + 4 <= min(end, len(body)):
        kind, length = int.from_bytes(body[p:p + 2], "big"), int.from_bytes(body[p + 2:p + 4], "big")
        p += 4
        if kind == 0 and length >= 5:  # server_name: list length, type 0 (host name), name length, name
            size = int.from_bytes(body[p + 3:p + 5], "big")
            return body[p + 5:p + 5 + size].decode("ascii").lower()
        p += length
    return None


# --- DEV certificate authority ("simulated ACME") ------------------------------------------------------

def _write_private(path, data, keep=None):
    """Writes the file whole or not at all, and only returns once it is on the disk (a power cut cannot leave it
    empty). With keep, the previous version is moved there first."""
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(path.name + ".tmp-%s" % secrets.token_hex(4))
    with open(temporary, "wb") as file:
        file.write(data)
        file.flush()
        os.fsync(file.fileno())
    if keep is not None and path.exists():
        os.replace(path, keep)
    os.replace(temporary, path)
    _sync_folder(path.parent)


def _sync_folder(folder):
    """The renames themselves on the disk too (not possible on Windows, where they are written at once)."""
    try:
        handle = os.open(folder, os.O_RDONLY)
    except OSError:
        return
    try:
        os.fsync(handle)
    except OSError:
        pass
    finally:
        os.close(handle)


def dev_ca(folder):
    """The local test CA (created once, shared by the relays of the folder): (certificate, key)."""
    cert_path, key_path = folder / "dev-ca.pem", folder / "dev-ca.key"
    folder.mkdir(parents=True, exist_ok=True)
    creator = False
    if not cert_path.exists():
        # Relays started together: one creates it (the lock file), the others wait for the certificate.
        try:
            os.close(os.open(folder / "dev-ca.lock", os.O_CREAT | os.O_EXCL | os.O_WRONLY))
            creator = True
        except FileExistsError:
            deadline = time.monotonic() + 15
            while not cert_path.exists() and time.monotonic() < deadline:
                time.sleep(0.1)
    if creator and not cert_path.exists():
        key = ec.generate_private_key(ec.SECP256R1())
        name = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "George Home DEV relay CA")])
        now = datetime.datetime.now(datetime.timezone.utc)
        cert = (x509.CertificateBuilder().subject_name(name).issuer_name(name).public_key(key.public_key())
                .serial_number(x509.random_serial_number()).not_valid_before(now - datetime.timedelta(minutes=5))
                .not_valid_after(now + datetime.timedelta(days=3650))
                .add_extension(x509.BasicConstraints(ca=True, path_length=0), critical=True)
                .add_extension(x509.KeyUsage(digital_signature=True, content_commitment=False, key_encipherment=False,
                                             data_encipherment=False, key_agreement=False, key_cert_sign=True,
                                             crl_sign=True, encipher_only=False, decipher_only=False), critical=True)
                .add_extension(x509.SubjectKeyIdentifier.from_public_key(key.public_key()), critical=False)
                .sign(key, hashes.SHA256()))
        _write_private(key_path, key.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8,
                                                   serialization.NoEncryption()))
        _write_private(cert_path, cert.public_bytes(serialization.Encoding.PEM))  # written last: the "ready" mark
        (folder / "dev-ca.lock").unlink(missing_ok=True)
    cert = x509.load_pem_x509_certificate(cert_path.read_bytes())
    key = serialization.load_pem_private_key(key_path.read_bytes(), password=None)
    return cert, key


def issue(ca, public_key, names, addresses=()):
    ca_cert, ca_key = ca
    now = datetime.datetime.now(datetime.timezone.utc)
    alternative = [x509.DNSName(name) for name in names] + [x509.IPAddress(ipaddress.ip_address(a)) for a in addresses]
    return (x509.CertificateBuilder()
            .subject_name(x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, (list(names) + list(addresses))[0])]))
            .issuer_name(ca_cert.subject).public_key(public_key).serial_number(x509.random_serial_number())
            .not_valid_before(now - datetime.timedelta(minutes=5)).not_valid_after(now + datetime.timedelta(days=CERT_DAYS))
            .add_extension(x509.SubjectAlternativeName(alternative), critical=False)
            .add_extension(x509.BasicConstraints(ca=False, path_length=None), critical=True)
            .add_extension(x509.ExtendedKeyUsage([x509.oid.ExtendedKeyUsageOID.SERVER_AUTH]), critical=False)
            .add_extension(x509.SubjectKeyIdentifier.from_public_key(public_key), critical=False)
            .add_extension(x509.AuthorityKeyIdentifier.from_issuer_public_key(ca_key.public_key()), critical=False)
            .sign(ca_key, hashes.SHA256()))


# --- the relay ---------------------------------------------------------------------------------------------

class Idle:
    """One idle connection of a home, waiting for a browser."""

    def __init__(self, reader, writer, epoch):
        self.reader, self.writer, self.epoch = reader, writer, epoch
        self.taken = False
        self.watch = None


class Relay:
    def __init__(self, name, folder, domain):
        self.name, self.folder, self.domain = name, Path(folder), domain.lower().strip(".")
        self.folder.mkdir(parents=True, exist_ok=True)
        self.ca = dev_ca(self.folder)
        self.pools = {}  # home -> [Idle]
        self.connections = set()  # every open connection's writer, closed when the relay stops
        self.epochs = {}  # home -> highest epoch seen: an older central is refused
        self.accounts = {}  # home name -> the account its traffic is counted for (the device's serial)
        self.usage = self.load_usage()  # account -> {hour: [down (to the browser), up (from it), connections]}
        self.usage_dirty = False
        self.minutes = {}  # account -> {minute: [down, up, connections]}, the last USAGE_MINUTES only

    def log(self, text):
        print("[%s] [%s] %s" % (time.strftime("%H:%M:%S"), self.name, text), flush=True)

    # Registry shared by the relays: home -> {"token", "created_at"}.
    def registry(self):
        try:
            return json.loads((self.folder / "homes.json").read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return {}

    def save_registry(self, value):
        _write_private(self.folder / "homes.json", json.dumps(value, indent=2).encode("utf-8"))

    # --- traffic ---------------------------------------------------------------------------------------

    def usage_path(self):
        return self.folder / self.name / "usage.json"

    def usage_backup_path(self):
        return self.usage_path().with_name("usage.json.bak")

    def load_usage(self):
        """The counts from the disk; a damaged file is never silently taken as zero: the previous version is read
        then (at most one save older, USAGE_FLUSH_SECONDS)."""
        for path in (self.usage_path(), self.usage_backup_path()):
            if not path.exists():
                continue
            try:
                value = json.loads(path.read_text(encoding="utf-8"))
                if not isinstance(value, dict):
                    raise ValueError("not an object")
            except (OSError, ValueError) as error:
                self.log("WARNING: the traffic counts in %s are unreadable (%s)" % (path, error))
                continue
            if path != self.usage_path():
                self.log("WARNING: traffic counts restored from %s" % path)
            return value
        if self.usage_path().exists() or self.usage_backup_path().exists():
            self.log("ERROR: no readable traffic counts; starting from zero")
        return {}

    def save_usage(self):
        oldest = hour_key(time.time() - USAGE_HOURS * 3600)
        for account in list(self.usage):
            hours = {hour: value for hour, value in self.usage[account].items() if hour >= oldest}
            if hours:
                self.usage[account] = hours
            else:
                del self.usage[account]
        _write_private(self.usage_path(), json.dumps(self.usage, separators=(",", ":")).encode("utf-8"),
                       keep=self.usage_backup_path())
        self.usage_dirty = False

    async def flush_usage(self):
        while True:
            await asyncio.sleep(USAGE_FLUSH_SECONDS)
            if self.usage_dirty:
                self.save_usage()

    def account(self, home):
        """Whose traffic a home's connection is: its device's serial (it outlives a new address)."""
        if home not in self.accounts:
            entry = self.registry().get(home) or {}
            self.accounts[home] = entry.get("serial") or home
        return self.accounts[home]

    def count(self, account, down=0, up=0, connections=0):
        now = time.time()
        minutes = self.minutes.setdefault(account, {})
        key = minute_key(now)
        if key not in minutes:
            oldest = minute_key(now - USAGE_MINUTES * 60)
            for old in [old for old in minutes if old < oldest]:
                del minutes[old]
        for bucket in (self.usage.setdefault(account, {}).setdefault(hour_key(now), [0, 0, 0]),
                       minutes.setdefault(key, [0, 0, 0])):
            bucket[0] += down
            bucket[1] += up
            bucket[2] += connections
        self.usage_dirty = True

    def usage_report(self, request):
        """{"home", "token"} -> the home's hourly traffic at this relay."""
        registry = self.registry()
        home = self.owned(registry, request)
        if home is None:
            return {"ok": False, "error": "unauthorized"}
        account = registry[home].get("serial") or home
        return {"ok": True, "relay": self.name, "hours": self.usage.get(account, {}),
                "minutes": self.minutes.get(account, {}), "now": time.time()}

    # --- homes' idle connections --------------------------------------------------------------------

    async def on_tunnel(self, reader, writer):
        self.connections.add(writer)
        pooled = False
        try:
            nonce = secrets.token_hex(16)
            writer.write(("HELLO %s\n" % nonce).encode("ascii"))
            await writer.drain()
            hello = json.loads(await asyncio.wait_for(reader.readline(), 10))
            home, epoch, mac = hello.get("home"), hello.get("epoch"), hello.get("mac")
            token = (self.registry().get(home) or {}).get("token") if isinstance(home, str) else None
            if token is None or not isinstance(mac, str) or not hmac.compare_digest(mac, tunnel_mac(token, nonce)):
                writer.write(b"ERR auth\n")
                await writer.drain()
                writer.close()
                return
            if type(epoch) is not int or epoch < self.epochs.get(home, -1):
                writer.write(b"ERR stale\n")
                await writer.drain()
                writer.close()
                return
            if epoch > self.epochs.get(home, -1):
                if home in self.epochs:
                    self.log("%s: central with epoch %s replaces epoch %s" % (home, epoch, self.epochs[home]))
                self.epochs[home] = epoch
                for old in [idle for idle in self.pools.get(home, []) if idle.epoch < epoch]:
                    self.drop(home, old)
            writer.write(b"OK\n")
            await writer.drain()
            idle = Idle(reader, writer, epoch)
            self.pools.setdefault(home, []).append(idle)
            idle.watch = asyncio.create_task(self.watch(home, idle))
            pooled = True
        except (OSError, ValueError, asyncio.TimeoutError, asyncio.IncompleteReadError):
            writer.close()
        finally:
            if not pooled:
                self.connections.discard(writer)

    async def watch(self, home, idle):
        """Keeps an idle connection alive (PING) and notices when it goes away."""
        try:
            while True:
                try:
                    await asyncio.wait_for(idle.reader.read(1), PING_SECONDS)
                except asyncio.TimeoutError:
                    idle.writer.write(b"PING\n")
                    await idle.writer.drain()
                    continue
                break  # EOF, or bytes from the home while idle: not expected
        except asyncio.CancelledError:
            if idle.taken:
                return
            raise
        except OSError:
            pass
        self.drop(home, idle)

    def drop(self, home, idle):
        pool = self.pools.get(home, [])
        if idle in pool:
            pool.remove(idle)
        if not idle.taken:
            idle.writer.close()
            self.connections.discard(idle.writer)

    def take(self, home):
        pool = self.pools.get(home, [])
        current = self.epochs.get(home)
        while pool:
            idle = pool.pop()
            if idle.epoch == current and not idle.writer.is_closing():
                idle.taken = True
                idle.watch.cancel()
                return idle
            idle.writer.close()
            self.connections.discard(idle.writer)
        return None

    async def take_waiting(self, home, seconds=5):
        """A browser opens several connections at once: it may wait a moment for the home to open more."""
        deadline = time.monotonic() + seconds
        while True:
            idle = self.take(home)
            if idle is not None or time.monotonic() >= deadline or home not in self.epochs:
                return idle
            await asyncio.sleep(0.05)

    # --- browsers -------------------------------------------------------------------------------------

    async def on_public(self, reader, writer):
        self.connections.add(writer)
        idle = None
        try:
            header = await asyncio.wait_for(reader.readexactly(5), 10)
            length = int.from_bytes(header[3:5], "big")
            if header[0] != 0x16 or not 0 < length <= 16384:
                raise ValueError("not TLS")
            record = header + await asyncio.wait_for(reader.readexactly(length), 10)
            host = parse_sni(record) or ""
            suffix = "." + self.domain
            home = host[:-len(suffix)] if host.endswith(suffix) else None
            idle = await self.take_waiting(home) if home else None
            if idle is None:
                writer.close()
                return
            try:
                await idle.watch  # its pending read must end before the connection is used
            except asyncio.CancelledError:
                pass
            peer = writer.get_extra_info("peername") or ("0.0.0.0", 0)
            account = self.account(home)
            self.count(account, up=len(record), connections=1)
            idle.writer.write(("OPEN %s %s\n" % (peer[0], peer[1])).encode("ascii") + record)
            await idle.writer.drain()
            await asyncio.gather(self.pipe(reader, idle.writer, lambda size: self.count(account, up=size)),
                                 self.pipe(idle.reader, writer, lambda size: self.count(account, down=size)))
        except (OSError, ValueError, asyncio.TimeoutError, asyncio.IncompleteReadError):
            writer.close()
        finally:
            self.connections.discard(writer)
            if idle is not None:
                self.connections.discard(idle.writer)

    @staticmethod
    async def pipe(reader, writer, counted=None):
        try:
            while True:
                data = await reader.read(65536)
                if not data:
                    break
                if counted:
                    counted(len(data))
                writer.write(data)
                await writer.drain()
        except OSError:
            pass
        finally:
            writer.close()

    # --- registration ---------------------------------------------------------------------------------

    def devices(self):
        """The factory list: device serial -> SHA-256 of its claim code (DEV: written by dev_factory.py)."""
        try:
            return json.loads((self.folder / "devices.json").read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return {}

    def new_name(self, registry):
        while True:
            name = "".join(secrets.choice(NAME_ALPHABET) for _ in range(NAME_LENGTH))
            if name not in registry:  # retired names stay in the registry: never given out again
                return name

    def certificate(self, request, home):
        csr = x509.load_pem_x509_csr(request["csr"].encode("ascii"))
        if not csr.is_signature_valid:
            raise ValueError("invalid_csr")
        hostname = "%s.%s" % (home, self.domain)
        return hostname, issue(self.ca, csr.public_key(), [hostname]).public_bytes(serialization.Encoding.PEM).decode("ascii")

    def owned(self, registry, request):
        """The home of a request that proves itself with the home's token, or None."""
        home = request.get("home")
        entry = registry.get(home) if isinstance(home, str) else None
        if entry is None or not entry.get("token") or not hmac.compare_digest(str(request.get("token") or ""), entry["token"]):
            return None
        return home

    def register(self, request):
        """{"serial", "claim", "csr"} -> {"home", "hostname", "token", "cert"}. A device registers once: the
        relay picks a random name for it. Registering again (e.g. after a reset) gives the same name with a
        new token, so a lost token can be replaced by whoever holds the device and its label."""
        serial, claim = request.get("serial"), request.get("claim")
        expected = self.devices().get(serial) if isinstance(serial, str) else None
        if expected is None or not isinstance(claim, str) or not hmac.compare_digest(
                hashlib.sha256(claim.encode("utf-8")).hexdigest(), expected):
            return {"ok": False, "error": "unknown_device"}
        registry = self.registry()
        home = next((name for name, entry in registry.items() if entry.get("serial") == serial and entry.get("token")), None)
        home = home or self.new_name(registry)
        hostname, cert = self.certificate(request, home)
        registry[home] = {"token": secrets.token_urlsafe(32), "serial": serial, "created_at": time.time()}
        self.save_registry(registry)
        self.log("registered %s (device %s)" % (home, serial))
        return {"ok": True, "home": home, "hostname": hostname, "token": registry[home]["token"], "cert": cert}

    def renew(self, request):
        """{"home", "token", "csr"} -> a new certificate for the same name."""
        registry = self.registry()
        home = self.owned(registry, request)
        if home is None:
            return {"ok": False, "error": "unauthorized"}
        hostname, cert = self.certificate(request, home)
        return {"ok": True, "home": home, "hostname": hostname, "token": registry[home]["token"], "cert": cert}

    def rotate(self, request):
        """{"home", "token", "csr"} -> a new random name (and token); the old name stops for good."""
        registry = self.registry()
        old = self.owned(registry, request)
        if old is None:
            return {"ok": False, "error": "unauthorized"}
        home = self.new_name(registry)
        hostname, cert = self.certificate(request, home)
        registry[home] = {"token": secrets.token_urlsafe(32), "serial": registry[old].get("serial"), "created_at": time.time()}
        registry[old] = {"retired_at": time.time(), "replaced": True}
        self.save_registry(registry)
        for idle in list(self.pools.pop(old, [])):
            self.drop(old, idle)
        self.epochs.pop(old, None)
        self.accounts.pop(old, None)
        self.log("%s replaced by %s; the old name is retired" % (old, home))
        return {"ok": True, "home": home, "hostname": hostname, "token": registry[home]["token"], "cert": cert}

    async def on_api(self, reader, writer):
        try:
            request = json.loads(await asyncio.wait_for(reader.readline(), 10))
            operations = {"register": self.register, "renew": self.renew, "rotate": self.rotate,
                          "usage": self.usage_report}
            operation = operations.get(request.get("op"))
            reply = operation(request) if operation else {"ok": False, "error": "unknown_op"}
        except ValueError as error:
            reply = {"ok": False, "error": "invalid_csr" if str(error) == "invalid_csr" else "invalid_request"}
        except (KeyError, TypeError, AttributeError) as error:
            reply = {"ok": False, "error": "invalid_request", "detail": str(error)[:200]}
        except (OSError, asyncio.TimeoutError, asyncio.IncompleteReadError):
            writer.close()
            return
        writer.write((json.dumps(reply) + "\n").encode("utf-8"))
        try:
            await writer.drain()
        finally:
            writer.close()

    def api_context(self, bind):
        """TLS of the registration API: a certificate from the DEV CA for this relay's address."""
        key = ec.generate_private_key(ec.SECP256R1())
        cert = issue(self.ca, key.public_key(), ["%s.%s" % (self.name, self.domain)], [bind])
        folder = self.folder / self.name
        _write_private(folder / "api.pem", cert.public_bytes(serialization.Encoding.PEM))
        _write_private(folder / "api.key", key.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8,
                                                             serialization.NoEncryption()))
        context = ssl.create_default_context(ssl.Purpose.CLIENT_AUTH)
        context.load_cert_chain(folder / "api.pem", folder / "api.key")
        return context

    async def serve(self, bind, public_port, tunnel_port, api_port):
        servers = [await asyncio.start_server(self.on_public, bind, public_port),
                   await asyncio.start_server(self.on_tunnel, bind, tunnel_port),
                   await asyncio.start_server(self.on_api, bind, api_port, ssl=self.api_context(bind))]
        self.log("relay on %s: browsers :%s, homes :%s, registration (TLS) :%s, domain %s" % (
            bind, public_port, tunnel_port, api_port, self.domain))
        flusher = asyncio.create_task(self.flush_usage())
        try:
            await asyncio.gather(*(server.serve_forever() for server in servers))
        finally:
            flusher.cancel()
            if self.usage_dirty:
                self.save_usage()
            # Ctrl+C: a server waits for its open connections before it stops, and the homes keep theirs
            # open, so close them all here (the homes reconnect to the other relay).
            for writer in list(self.connections):
                writer.close()
            for server in servers:
                server.close()
            self.log("relay stopped")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--config", default="config.json")
    parser.add_argument("--name", required=True, help="one of config remote.relays")
    args = parser.parse_args()
    config_path = Path(args.config).resolve()
    config = json.loads(config_path.read_text(encoding="utf-8"))
    remote = config["remote"]
    entry = next(item for item in remote["relays"] if item["name"] == args.name)
    folder = config_path.parent / remote.get("relay_data_dir", "relay-data")
    relay = Relay(args.name, folder, remote["domain"])
    try:
        asyncio.run(relay.serve(entry["host"], remote["public_port"], entry["tunnel_port"], entry["api_port"]))
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    if hasattr(signal, "SIGBREAK"):  # Windows: tools/dev.py stops a process with Ctrl+Break, a clean stop like Ctrl+C
        signal.signal(signal.SIGBREAK, signal.default_int_handler)
    main()
