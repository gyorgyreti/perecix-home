"""Android TVs: the driver's wire formats, and pairing, power and handing over on a controller with a fake TV
(no network, no real TV is ever touched)."""
import json
import struct
import sys
import tempfile
import threading
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from controller import real_devices  # noqa: E402
from controller.analytics import AnalyticsStore  # noqa: E402
from drivers import androidtv  # noqa: E402

ADDRESS = "0123456789abcdef0123456789abcdef"
CODE = "5B71C4"
TV = {}  # the fake TV: {"on", "trusted" (certificates), "keys" (sent), "links", "reachable", "cast_awake"}


class FakePairing:
    def __init__(self, ip, credentials):
        self.ip, self.credentials, self.sock = ip, credentials, None

    def start(self):
        if not TV["reachable"]:
            raise androidtv.TvError("unreachable")
        self.sock = object()

    def finish(self, code):
        if code[:2] != CODE[:2]:
            raise androidtv.TvError("bad_code")  # caught locally: the connection stays open
        self.sock = None
        if code != CODE:
            raise androidtv.TvError("bad_code")
        TV["trusted"].add(self.credentials["cert"])

    def close(self):
        self.sock = None


class FakeRemote:
    def __init__(self, ip, credentials, on_change=None, log=print):
        self.ip, self.credentials, self.on_change = ip, credentials, on_change
        self.connected, self.error = threading.Event(), None
        self.state = {"on": None, "volume": None, "muted": None, "app_package": None}
        TV["remotes"].append(self)

    def start(self):
        if TV["reachable"] and self.credentials["cert"] in TV["trusted"]:
            self.connected.set()
            self.tell()
        else:
            self.error = "unreachable" if not TV["reachable"] else "not_paired"

    def tell(self):
        self.state = {"on": TV["on"], "volume": 20, "muted": False, "app_package": "com.plexapp.android" if TV["on"] else None}
        if self.on_change:
            self.on_change(dict(self.state))

    def stop(self):
        self.connected.clear()

    def wait_connected(self, seconds):
        return self.connected.is_set()

    def key(self, code, direction=3):
        TV["keys"].append(code)
        if code == androidtv.KEYCODES["power"]:
            TV["on"] = not TV["on"]
            for remote in TV["remotes"]:
                if remote.connected.is_set():
                    remote.tell()

    def open_link(self, link):
        TV["links"].append(link)


def ok(reply):
    assert reply["ok"], reply
    return reply["data"]


class WireFormatTest(unittest.TestCase):
    def test_protobuf_round_trip(self):
        message = {1: 2, 2: 200, 10: {1: "atvremote", 2: "George Home"}, 40: {1: b"\x00\xff"}}
        fields = androidtv.decode(androidtv.encode(message))
        self.assertEqual(fields[1], [2])
        self.assertEqual(fields[2], [200])
        self.assertEqual(androidtv.decode(fields[10][0]), {1: [b"atvremote"], 2: [b"George Home"]})
        self.assertEqual(androidtv.decode(fields[40][0]), {1: [b"\x00\xff"]})
        self.assertEqual(androidtv._varint(300), b"\xac\x02")

    def test_pairing_secret_follows_the_protocol(self):
        cert, _ = androidtv.new_certificate()
        from cryptography import x509
        client = x509.load_pem_x509_certificate(cert.encode("ascii"))
        secret = androidtv.pairing_secret(client, client, "003267")
        self.assertEqual(len(secret), 32)
        # The exponent goes in as 01 00 01 (65537), the modulus without a sign byte.
        numbers = client.public_key().public_numbers()
        self.assertEqual(androidtv._hex_bytes(numbers.e), b"\x01\x00\x01")
        self.assertEqual(len(androidtv._hex_bytes(numbers.n)), 256)

    def test_mdns_answers_make_one_tv_per_address(self):
        records = [
            ("192.168.0.249", androidtv.SERVICE_REMOTE, "PTR", "KIVI 4K Android TV." + androidtv.SERVICE_REMOTE),
            ("192.168.0.249", androidtv.SERVICE_CAST, "PTR", "KIVI-4K-x." + androidtv.SERVICE_CAST),
            ("192.168.0.249", "KIVI-4K-x." + androidtv.SERVICE_CAST, "TXT", {"id": ADDRESS.upper(), "fn": "Living room", "md": "KIVI 4K"}),
            ("192.168.0.30", androidtv.SERVICE_CAST, "PTR", "Speaker." + androidtv.SERVICE_CAST),  # no remote: not a TV
        ]
        self.assertEqual(androidtv._tvs(records), [{"address": ADDRESS, "ip": "192.168.0.249", "name": "Living room",
                                                    "model": "KIVI 4K", "port": 6466}])

    def test_mdns_packet_is_parsed(self):
        def name(text):
            return b"".join(bytes([len(part)]) + part.encode() for part in text.split(".")) + b"\x00"
        target = "TV." + androidtv.SERVICE_REMOTE
        answer = name(androidtv.SERVICE_REMOTE) + struct.pack(">HHIH", 12, 1, 120, len(name(target))) + name(target)
        packet = struct.pack(">HHHHHH", 0, 0x8400, 0, 1, 0, 0) + answer
        self.assertEqual(androidtv._parse_mdns(packet), [(androidtv.SERVICE_REMOTE, "PTR", target)])

    def test_credentials_are_checked(self):
        cert, key = androidtv.new_certificate()
        self.assertTrue(androidtv.valid_credentials({"cert": cert, "key": key}))
        self.assertFalse(androidtv.valid_credentials({"cert": cert, "key": "x" * 200}))
        self.assertFalse(androidtv.valid_credentials(None))


class TvControllerTest(unittest.TestCase):
    def setUp(self):
        self.originals = androidtv.Pairing, androidtv.Remote, androidtv.cast_wake, androidtv.cast_status, androidtv.cast_set_volume
        androidtv.Pairing, androidtv.Remote = FakePairing, FakeRemote
        androidtv.cast_wake = lambda ip: TV.update(on=True) or True if TV["cast_awake"] else False
        androidtv.cast_status = lambda ip: {"standby": not TV["on"], "app": None, "volume": 20, "muted": False}
        androidtv.cast_set_volume = lambda ip, level=None, muted=None: TV.update(volume=level) or True
        # The driver host's TV link calls Cast from the connection module: the same fakes there.
        link = androidtv.connection
        self.link_originals = link.cast_wake, link.cast_status, link.cast_set_volume
        link.cast_wake, link.cast_status, link.cast_set_volume = (androidtv.cast_wake, androidtv.cast_status,
                                                                  androidtv.cast_set_volume)
        TV.clear()
        TV.update(on=True, trusted=set(), keys=[], links=[], reachable=True, cast_awake=True, remotes=[])
        self.folder = tempfile.TemporaryDirectory()
        self.devices = self.controller("a")

    def controller(self, name):
        analytics = AnalyticsStore(Path(self.folder.name) / ("%s-analytics.sqlite3" % name))
        devices = real_devices.RealDevices(Path(self.folder.name) / ("%s.sqlite3" % name), analytics, log=lambda text: None,
                                           discovery=False)
        devices._seen(ADDRESS, "192.168.0.249", real_devices.TV_VERSION, "KIVI 4K", driver=androidtv.DRIVER, name="KIVI 4K Android TV")
        return devices

    def tearDown(self):
        (androidtv.Pairing, androidtv.Remote, androidtv.cast_wake, androidtv.cast_status, androidtv.cast_set_volume) = self.originals
        androidtv.connection.cast_wake, androidtv.connection.cast_status, androidtv.connection.cast_set_volume =             self.link_originals
        self.devices.close()
        self.folder.cleanup()

    def pair(self, devices=None, code=CODE):
        devices = devices or self.devices
        ok(devices.request({"op": "pair_start", "address": ADDRESS}))
        return devices.request({"op": "pair_finish", "address": ADDRESS, "code": code, "name": "Living room TV"})

    def command(self, device_id, **operation):
        command = {"id": "c%d" % len(TV["keys"]), "device_id": device_id, "expires_at": 10 ** 12, **operation}
        self.devices.execute(command)
        for _ in range(100):
            results = self.devices.take_results()
            if results:
                return results[0]
            threading.Event().wait(0.02)
        raise AssertionError("no result")

    def test_a_seen_tv_is_listed_for_pairing(self):
        found = ok(self.devices.request({"op": "discover"}))["devices"]
        self.assertEqual([(item["address"], item["pairing"], item["visible"], item["name"]) for item in found],
                         [(ADDRESS, True, True, "KIVI 4K Android TV")])
        refused = self.devices.request({"op": "add", "address": ADDRESS, "name": "TV", "key": "0123456789abcdef"})
        self.assertEqual(refused["error"], "pairing_required")

    def test_pairing_adds_the_tv_with_its_state(self):
        added = ok(self.pair())
        device_id = added["device"]["id"]
        self.assertEqual(added["record"]["driver"], androidtv.DRIVER)
        self.assertNotIn("key", added["device"])  # the certificate never goes to the browser
        state = next(item for item in self.devices.snapshot() if item["id"] == device_id)
        self.assertEqual((state["kind"], state["on"], state["online"], state["app"], state["volume"]), ("tv", True, True, "Plex", 20))
        found = ok(self.devices.request({"op": "discover"}))["devices"]
        self.assertEqual(found[0]["device_id"], device_id)

    def test_a_typo_can_be_corrected_without_a_new_code(self):
        ok(self.devices.request({"op": "pair_start", "address": ADDRESS}))
        typo = self.devices.request({"op": "pair_finish", "address": ADDRESS, "code": "4B71C4", "name": "TV"})
        self.assertEqual(typo["error"], "bad_code")
        ok(self.devices.request({"op": "pair_finish", "address": ADDRESS, "code": CODE, "name": "TV"}))

    def test_a_wrong_code_needs_a_new_pairing(self):
        ok(self.devices.request({"op": "pair_start", "address": ADDRESS}))
        self.assertEqual(self.devices.request({"op": "pair_finish", "address": ADDRESS, "code": "5B0000", "name": "TV"})["error"], "bad_code")
        self.assertEqual(self.devices.request({"op": "pair_finish", "address": ADDRESS, "code": CODE, "name": "TV"})["error"], "pairing_expired")

    def test_power_goes_by_the_state_never_the_other_way(self):
        device_id = ok(self.pair())["device"]["id"]
        self.assertTrue(self.command(device_id, on=True)["ok"])
        self.assertEqual(TV["keys"], [])  # already on: a toggle would have switched it off
        self.assertTrue(self.command(device_id, on=False)["ok"])
        self.assertFalse(TV["on"])
        self.assertTrue(self.command(device_id, action="key", params={"key": "power"})["ok"])
        self.assertTrue(TV["on"])
        self.assertTrue(self.command(device_id, action="key", params={"key": "vol_up"})["ok"])
        self.assertEqual(TV["keys"][-1], androidtv.KEYCODES["vol_up"])
        self.assertTrue(self.command(device_id, action="launch", params={"app": "youtube"})["ok"])
        self.assertEqual(TV["links"], [androidtv.APPS["youtube"]])
        self.assertTrue(self.command(device_id, action="volume", params={"level": 35})["ok"])
        self.assertEqual(TV["volume"], 35)
        self.assertEqual(self.command(device_id, action="launch", params={"app": "unknown"})["error"], "invalid")

    def test_a_tv_in_deep_standby_is_woken_over_cast(self):
        device_id = ok(self.pair())["device"]["id"]
        self.assertTrue(self.command(device_id, on=False)["ok"])
        for remote in TV["remotes"]:
            remote.connected.clear()  # deep standby: the remote connection is gone
        self.devices._tv_check(device_id)
        self.assertFalse(next(item for item in self.devices.snapshot() if item["id"] == device_id)["online"])
        self.assertTrue(self.command(device_id, on=True)["ok"])
        self.assertTrue(TV["on"])
        self.assertEqual(self.command(device_id, action="key", params={"key": "home"})["error"], "offline")

    def test_protected_tv_is_never_switched(self):
        device_id = ok(self.pair())["device"]["id"]
        ok(self.devices.request({"op": "protect", "device_id": device_id, "protected": True}))
        self.assertEqual(self.command(device_id, on=False)["error"], "protected")
        self.assertTrue(TV["on"])

    def test_the_pairing_moves_with_the_record(self):
        device_id = ok(self.pair())["device"]["id"]
        record = ok(self.devices.request({"op": "export_record", "device_id": device_id}))["record"]
        other = self.controller("b")
        try:
            taken = ok(other.request({"op": "take", "record": record}))
            self.assertEqual(taken["device"]["id"], device_id)
            self.assertTrue(next(item for item in other.snapshot() if item["id"] == device_id)["online"])
        finally:
            other.close()

    def test_a_record_with_a_broken_certificate_is_refused(self):
        device_id = ok(self.pair())["device"]["id"]
        record = ok(self.devices.request({"op": "export_record", "device_id": device_id}))["record"]
        record["key"] = json.dumps({"cert": "x" * 200, "key": "y" * 200})
        other = self.controller("c")
        try:
            self.assertEqual(other.request({"op": "take", "record": record})["error"], "invalid_record")
        finally:
            other.close()

    def test_a_tv_that_forgot_the_pairing_says_so(self):
        device_id = ok(self.pair())["device"]["id"]
        TV["trusted"].clear()
        remote = self.devices.tvs[device_id]
        remote.connected.clear()
        remote.start()
        self.devices._tv_check(device_id)
        state = next(item for item in self.devices.snapshot() if item["id"] == device_id)
        self.assertEqual((state["online"], state["problem"]), (False, "not_paired"))

    def test_a_tv_that_forgot_the_pairing_is_paired_again_in_place(self):
        """ATV-19: from its settings, a new certificate through the TV's code; kept, and the same device links with it."""
        device_id = ok(self.pair())["device"]["id"]
        old_key = self.devices.db.execute("SELECT key FROM devices WHERE id = ?", (device_id,)).fetchone()["key"]
        TV["trusted"].clear()
        remote = self.devices.tvs[device_id]
        remote.connected.clear()
        remote.start()
        self.devices._tv_check(device_id)
        ok(self.devices.settings({"device_id": device_id, "op": "action", "action": "tv_pair_start"}))
        wrong = self.devices.settings({"device_id": device_id, "op": "action", "action": "tv_pair", "params": {"code": "5B0000"}})
        self.assertEqual(wrong["error"], "bad_code")
        ok(self.devices.settings({"device_id": device_id, "op": "action", "action": "tv_pair_start"}))
        ok(self.devices.settings({"device_id": device_id, "op": "action", "action": "tv_pair", "params": {"code": CODE}}))
        state = next(item for item in self.devices.snapshot() if item["id"] == device_id)
        self.assertEqual((state["online"], state["problem"], state["name"]), (True, None, "Living room TV"))
        new_key = self.devices.db.execute("SELECT key FROM devices WHERE id = ?", (device_id,)).fetchone()["key"]
        self.assertNotEqual(new_key, old_key)
        self.assertIsNot(self.devices.tvs[device_id], remote, "a new remote link with the new certificate")
        self.assertTrue(self.command(device_id, action="key", params={"key": "home"})["ok"])


if __name__ == "__main__":
    unittest.main()
