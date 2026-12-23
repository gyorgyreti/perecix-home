import asyncio
import hashlib
import json
import ssl
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from cryptography import x509  # noqa: E402
from cryptography.hazmat.primitives import hashes, serialization  # noqa: E402
from cryptography.hazmat.primitives.asymmetric import ec  # noqa: E402
from cryptography.x509.oid import NameOID  # noqa: E402

import relay  # noqa: E402
from server.remote import rewrite_head  # noqa: E402


def client_hello(server_name):
    """The first bytes a TLS client sends, as produced by Python's own TLS."""
    context = ssl.create_default_context()
    incoming, outgoing = ssl.MemoryBIO(), ssl.MemoryBIO()
    tls = context.wrap_bio(incoming, outgoing, server_hostname=server_name)
    try:
        tls.do_handshake()
    except ssl.SSLWantReadError:
        pass
    return outgoing.read()


def csr_for(hostname):
    key = ec.generate_private_key(ec.SECP256R1())
    return (x509.CertificateSigningRequestBuilder()
            .subject_name(x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, hostname)]))
            .sign(key, hashes.SHA256())).public_bytes(serialization.Encoding.PEM).decode("ascii")


class FakeWriter:
    def __init__(self):
        self.data, self.closed = b"", False

    def write(self, data):
        self.data += data

    async def drain(self):
        pass

    def close(self):
        self.closed = True

    def is_closing(self):
        return self.closed


class RemoteTest(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.relay = relay.Relay("relay-t", self.temp.name, "georgehome.test")

    def tearDown(self):
        self.temp.cleanup()

    def test_sni(self):
        self.assertEqual(relay.parse_sni(client_hello("kovacs.georgehome.test")), "kovacs.georgehome.test")
        with self.assertRaises(ValueError):
            relay.parse_sni(b"GET / HTTP/1.1\r\n\r\n")

    def device(self, serial="GH-0001", code="ABCD-EFGH-JKMN"):
        """Puts a device on the factory list (what dev_factory.py does) and returns its label."""
        path = Path(self.temp.name) / "devices.json"
        listing = json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}
        listing[serial] = hashlib.sha256(code.encode("utf-8")).hexdigest()
        path.write_text(json.dumps(listing), encoding="utf-8")
        return {"serial": serial, "claim": code}

    def test_register_and_certificate(self):
        label = self.device()
        self.assertEqual(self.relay.register({**label, "claim": "WRONG-CODE", "csr": csr_for("x")})["error"], "unknown_device")
        self.assertEqual(self.relay.register({"serial": "GH-9999", "claim": "X", "csr": csr_for("x")})["error"], "unknown_device")
        first = self.relay.register({**label, "csr": csr_for("x")})
        self.assertTrue(first["ok"])
        home = first["home"]
        self.assertRegex(home, r"^[a-z2-9]{16}$", "a random, meaningless name")
        self.assertEqual(first["hostname"], home + ".georgehome.test")
        cert = x509.load_pem_x509_certificate(first["cert"].encode())
        names = cert.extensions.get_extension_for_class(x509.SubjectAlternativeName).value.get_values_for_type(x509.DNSName)
        self.assertEqual(names, [home + ".georgehome.test"])
        again = self.relay.register({**label, "csr": csr_for("x")})
        self.assertEqual(again["home"], home, "the same device keeps its name")
        self.assertNotEqual(again["token"], first["token"], "with a new token (e.g. after a reset)")
        other = self.relay.register({**self.device("GH-0002", "QRST-UVWX-YZ23"), "csr": csr_for("x")})
        self.assertNotEqual(other["home"], home)
        self.assertEqual(self.relay.renew({"home": home, "token": first["token"], "csr": csr_for("x")})["error"],
                         "unauthorized", "the old token is gone")
        renewed = self.relay.renew({"home": home, "token": again["token"], "csr": csr_for("x")})
        self.assertEqual(renewed["home"], home)

    def test_rotate_retires_the_old_name(self):
        first = self.relay.register({**self.device(), "csr": csr_for("x")})
        rotated = self.relay.rotate({"home": first["home"], "token": first["token"], "csr": csr_for("x")})
        self.assertTrue(rotated["ok"])
        self.assertNotEqual(rotated["home"], first["home"])
        registry = self.relay.registry()
        self.assertNotIn("token", registry[first["home"]], "the old name has no token: no tunnel, no renewal")
        self.assertEqual(self.relay.renew({"home": first["home"], "token": first["token"], "csr": csr_for("x")})["error"],
                         "unauthorized")
        # The random source first offers the retired name: it is skipped.
        letters = iter(list(first["home"]) + ["z"] * 16)
        with mock.patch.object(relay.secrets, "choice", lambda alphabet: next(letters)):
            self.assertEqual(self.relay.new_name(registry), "z" * 16, "a retired name is never given again")

    def test_usage_counted_per_device(self):
        first = self.relay.register({**self.device(), "csr": csr_for("x")})
        account = self.relay.account(first["home"])
        self.assertEqual(account, "GH-0001", "counted for the device, not for the address")
        self.relay.count(account, down=1000, connections=1)
        self.relay.count(account, up=200)
        hour = relay.hour_key()
        report = self.relay.usage_report({"home": first["home"], "token": first["token"]})
        self.assertTrue(report["ok"])
        self.assertEqual(report["hours"][hour], [1000, 200, 1])
        self.assertEqual(self.relay.usage_report({"home": first["home"], "token": "guess"})["error"], "unauthorized",
                         "only the home itself may read its numbers")
        rotated = self.relay.rotate({"home": first["home"], "token": first["token"], "csr": csr_for("x")})
        self.relay.count(self.relay.account(rotated["home"]), down=5)
        report = self.relay.usage_report({"home": rotated["home"], "token": rotated["token"]})
        self.assertEqual(report["hours"][hour], [1005, 200, 1], "a new address keeps the count")
        # Kept on disk (the relay restarts), old hours dropped.
        self.relay.usage[account]["2000-01-01T00"] = [1, 1, 1]
        self.relay.save_usage()
        again = relay.Relay("relay-t", self.temp.name, "georgehome.test")
        self.assertEqual(again.usage, {account: {hour: [1005, 200, 1]}})
        # A damaged file (a power cut) is not taken as zero: the previous save is read instead.
        self.relay.count(account, down=1)
        self.relay.save_usage()
        self.assertTrue(self.relay.usage_backup_path().exists())
        self.relay.usage_path().write_bytes(b"")
        again = relay.Relay("relay-t", self.temp.name, "georgehome.test")
        self.assertEqual(again.usage, {account: {hour: [1005, 200, 1]}}, "one save older at most")

    def test_tunnel_auth_and_epochs(self):
        registered = self.relay.register({**self.device(), "csr": csr_for("k")})
        token, home = registered["token"], registered["home"]

        async def connect(epoch, secret):
            reader = asyncio.StreamReader()
            writer = FakeWriter()
            task = asyncio.create_task(self.relay.on_tunnel(reader, writer))
            await asyncio.sleep(0)
            nonce = writer.data.decode().split()[1]
            reader.feed_data(('{"home": "%s", "epoch": %d, "mac": "%s"}\n' % (home, epoch, relay.tunnel_mac(secret, nonce))).encode())
            await task
            return writer

        async def scenario():
            self.assertIn(b"ERR auth", (await connect(1, "wrong")).data)
            first = await connect(2, token)
            self.assertIn(b"OK", first.data)
            self.assertEqual(len(self.relay.pools[home]), 1)
            self.assertIn(b"ERR stale", (await connect(1, token)).data, "an older central is refused")
            newer = await connect(3, token)
            self.assertIn(b"OK", newer.data)
            self.assertTrue(first.closed, "the older central's idle connections are dropped")
            self.assertEqual(self.relay.take(home).writer, newer)
            self.assertIsNone(self.relay.take(home))
            for idle in [item for pool in self.relay.pools.values() for item in pool]:
                idle.watch.cancel()

        asyncio.run(scenario())

    def test_rewrite_head(self):
        head = (b"GET /browser HTTP/1.1\r\nHost: kovacs.georgehome.test\r\nX-George-Tunnel: guess\r\n"
                b"x-george-remote-addr: 1.2.3.4\r\nCookie: session=a\r\n\r\n")
        rewritten = rewrite_head(head, "secret", "203.0.113.9")
        self.assertTrue(rewritten.endswith(b"\r\n\r\n"))
        lines = rewritten.split(b"\r\n")
        self.assertEqual(lines[0], b"GET /browser HTTP/1.1")
        self.assertIn(b"Cookie: session=a", lines)
        self.assertEqual([line for line in lines if line.lower().startswith(b"x-george")],
                         [b"X-George-Tunnel: secret", b"X-George-Remote-Addr: 203.0.113.9"])


if __name__ == "__main__":
    unittest.main()
