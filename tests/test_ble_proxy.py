"""ESPHome Bluetooth proxies (LEDBLE-14): the Noise handshake against the published test vectors, the real API
link against a simulated proxy on a socket (encrypted and plaintext, a wrong key), the GATT calls through it, a
Triones strip read and switched through a proxy (the strip's own driver code, unchanged), and the proxy's driver."""

import json
import sys
import time
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from drivers._core import ble_proxy  # noqa: E402
from drivers._core.errors import DriverError  # noqa: E402
from drivers.esphome_proxy import protocol  # noqa: E402
from drivers.esphome_proxy.driver import EspHomeProxyDriver  # noqa: E402
from drivers.esphome_proxy.mock import MockProxy, MockProxyConnection, socket_pair  # noqa: E402

VECTOR = json.loads((ROOT / "drivers" / "esphome_proxy" / "fixtures" / "noise_vector.json").read_text())["vector"]


def until(check, seconds=3):
    deadline = time.time() + seconds
    while time.time() < deadline:
        if check():
            return True
        time.sleep(0.01)
    return False


class NoiseTest(unittest.TestCase):
    def test_the_published_vectors(self):
        """Noise_NNpsk0_25519_ChaChaPoly_SHA256 (the cacophony vectors): both sides make and read every message of
        the handshake and of the transport after it."""
        h = bytes.fromhex
        initiator = ble_proxy.NoiseHandshake(h(VECTOR["init_psks"][0]), True, h(VECTOR["init_prologue"]), h(VECTOR["init_ephemeral"]))
        responder = ble_proxy.NoiseHandshake(h(VECTOR["resp_psks"][0]), False, h(VECTOR["resp_prologue"]), h(VECTOR["resp_ephemeral"]))
        messages = VECTOR["messages"]
        first = initiator.write_first(h(messages[0]["payload"]))
        self.assertEqual(first.hex(), messages[0]["ciphertext"])
        self.assertEqual(responder.read_first(first).hex(), messages[0]["payload"])
        second = responder.write_second(h(messages[1]["payload"]))
        self.assertEqual(second.hex(), messages[1]["ciphertext"])
        self.assertEqual(initiator.read_second(second).hex(), messages[1]["payload"])
        self.assertEqual(initiator.h.hex(), VECTOR["handshake_hash"])
        ours, theirs = initiator.split(), responder.split()
        for index, message in enumerate(messages[2:], 2):
            sender, receiver = (ours[0], theirs[1]) if index % 2 == 0 else (theirs[0], ours[1])
            sealed = sender.encrypt(h(message["payload"]))
            self.assertEqual(sealed.hex(), message["ciphertext"], "transport message %d" % index)
            self.assertEqual(receiver.decrypt(sealed).hex(), message["payload"])

    def test_another_key_is_refused(self):
        initiator = ble_proxy.NoiseHandshake(b"\x01" * 32, True)
        responder = ble_proxy.NoiseHandshake(b"\x02" * 32, False)
        with self.assertRaises(DriverError) as caught:
            responder.read_first(initiator.write_first())
        self.assertEqual(caught.exception.code, "auth_failed")


class LinkTest(unittest.TestCase):
    """The real ProxyLink against the simulated proxy speaking the API on a socket."""

    def link(self, proxy, key):
        link = ble_proxy.ProxyLink("proxy.test", key=key, socket_factory=lambda host, port: socket_pair(proxy))
        self.addCleanup(link.close)
        return link

    def test_encrypted_and_what_it_hears(self):
        proxy = MockProxy(key=ble_proxy.new_key())
        link = self.link(proxy, proxy.key)
        link.connect()
        self.assertEqual((link.info["name"], link.info["esphome_version"]), ("bluetooth-proxy-sim", "2026.11.0"))
        strip = next(iter(proxy.nearby.values()))
        self.assertTrue(until(lambda: link.hears(strip.address)), "the raw advertisement came")
        self.assertEqual(link.hears(strip.address)["local_name"], strip.name)
        self.assertTrue(until(lambda: link.free == 3 and link.limit == 3))
        self.assertIs(ble_proxy.route(strip.address), link, "registered: the strip is reached through it")
        self.assertIn(strip.address, {item["address"] for item in ble_proxy.heard()})
        link.close()
        self.assertIsNone(ble_proxy.route(strip.address), "left: no route")

    def test_plaintext_and_the_wrong_keys(self):
        plain = MockProxy(key="")
        link = self.link(plain, "")
        link.connect()
        self.assertTrue(link.connected)
        for proxy, key in ((MockProxy(key=ble_proxy.new_key()), ble_proxy.new_key()),  # another key
                           (MockProxy(key=ble_proxy.new_key()), ""),                   # none for an encrypted one
                           (MockProxy(key=""), ble_proxy.new_key()),                   # one for a plaintext one
                           (MockProxy(key=""), "not base64!")):
            with self.assertRaises(DriverError, msg=key) as caught:
                self.link(proxy, key).connect()
            self.assertEqual(caught.exception.code, "auth_failed")

    def test_gatt_through_the_proxy(self):
        proxy = MockProxy(key=ble_proxy.new_key())
        link = self.link(proxy, proxy.key)
        strip = next(iter(proxy.nearby.values()))
        self.assertTrue(until(lambda: (link.connect() or True) and link.hears(strip.address)))
        self.assertEqual(link.ble_connect(strip.address), 247)
        self.assertTrue(until(lambda: link.free == 2), "a slot taken")
        found = link.ble_services(strip.address)
        chars = {char["uuid"]: char for service in found for char in service["characteristics"]}
        write, notify = chars["0000ffd9-0000-1000-8000-00805f9b34fb"], chars["0000ffd4-0000-1000-8000-00805f9b34fb"]
        self.assertEqual(write["properties"], ["write-without-response", "write"])
        self.assertEqual(notify["descriptors"], [{"uuid": ble_proxy.CCCD, "handle": 23}])
        heard = []
        link.ble_notify(strip.address, notify["handle"], lambda handle, data: heard.append(data), cccd=23)
        link.ble_write(strip.address, write["handle"], bytes([0xEF, 0x01, 0x77]), response=True)  # the state, please
        self.assertTrue(until(lambda: heard), "the state notified back through the proxy")
        self.assertEqual(heard[0][0], 0x66)
        link.ble_disconnect(strip.address)
        self.assertTrue(until(lambda: link.free == 3))
        with self.assertRaises(DriverError):
            link.ble_connect("11:22:33:44:55:66")  # nobody there


class TrionesThroughProxyTest(unittest.TestCase):
    """LEDBLE-14: the Triones driver's own Bluetooth code reaches a strip the proxy hears (no local Bluetooth)."""

    def test_read_and_switch(self):
        from drivers.triones import connection
        proxy = MockProxy(key=ble_proxy.new_key())
        link = ble_proxy.ProxyLink("proxy.test", key=proxy.key, socket_factory=lambda host, port: socket_pair(proxy))
        self.addCleanup(link.close)
        link.connect()
        strip = next(iter(proxy.nearby.values()))
        self.assertTrue(until(lambda: ble_proxy.route(strip.address) is link))
        runner = connection.Runner()
        state = runner.run(connection.read_state(strip.address), 20)
        self.assertEqual((state["on"], state["rgb"]), (False, (255, 255, 255)))
        runner.run(connection.apply(strip.address, on=True, rgb=(255, 0, 0)), 20)
        self.assertTrue(until(lambda: strip.strip.on and strip.strip.rgb == (255, 0, 0)))
        self.assertEqual(runner.run(connection.read_state(strip.address), 20)["rgb"], (255, 0, 0))

    def test_in_memory_link_too(self):
        """The simulated proxy's own link (no socket, no thread: a simulated controller, the Dev Tool)."""
        from drivers.triones import connection
        proxy = MockProxy.for_record({"address": "sim-0123456789ab"})
        link = MockProxyConnection({"key": proxy.key}, proxy)
        link.connect()
        self.addCleanup(link.close)
        strip = next(iter(proxy.nearby.values()))
        self.assertIs(ble_proxy.route(strip.address), link)
        runner = connection.Runner()
        runner.run(connection.apply(strip.address, on=True), 20)
        self.assertTrue(strip.strip.on)
        self.assertIs(runner.run(connection.read_state(strip.address), 20)["on"], True)
        proxy.simulate("strip_away")
        self.assertIsNone(ble_proxy.route(strip.address), "out of range: no route")


class ControllerTest(unittest.TestCase):
    """A real controller without Bluetooth of its own: the strip a (real) proxy hears is listed "through the proxy",
    added with one click and switched, all through the proxy."""

    def test_found_added_and_switched_through_the_proxy(self):
        import os
        import tempfile
        from unittest import mock

        from controller import real_devices
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        environment = mock.patch.dict(os.environ, {"GEORGE_HOME_BLUETOOTH": "0"})
        environment.start()
        self.addCleanup(environment.stop)
        devices = real_devices.RealDevices(Path(folder.name) / "d.sqlite3", None, log=lambda text: None, discovery=True)
        self.addCleanup(devices.close)
        proxy = MockProxy(key=ble_proxy.new_key(), name="garden-proxy")
        link = ble_proxy.ProxyLink("proxy.test", key=proxy.key, socket_factory=lambda host, port: socket_pair(proxy))
        self.addCleanup(link.close)
        link.connect()
        strip = next(iter(proxy.nearby.values()))
        listed = lambda: [item for item in devices.request({"op": "discover"})["data"]["devices"]  # noqa: E731
                          if item["driver"] == "triones" and item["address"] == strip.address]
        self.assertTrue(until(listed), "heard through the proxy: listed at once")
        self.assertEqual((listed()[0]["via"], listed()[0]["ble"]), ("garden-proxy", True))
        added = devices.request({"op": "add", "address": strip.address, "name": "Kerti szalag"})
        self.assertTrue(added["ok"], added)
        device_id = added["data"]["device"]["id"]
        online = lambda: next(item for item in devices.snapshot() if item["id"] == device_id)["online"]  # noqa: E731
        self.assertTrue(until(online, 10), "read through the proxy: online")
        devices.execute({"id": "c", "device_id": device_id, "expires_at": 10 ** 12, "on": True})
        results = []
        self.assertTrue(until(lambda: results.extend(devices.take_results()) or results, 10))
        self.assertTrue(results[0]["ok"], results)
        self.assertTrue(until(lambda: strip.strip.on, 10), "switched on through the proxy")


class DriverTest(unittest.TestCase):
    def driver(self, proxy):
        return EspHomeProxyDriver(connection_factory=lambda target: MockProxyConnection(target, proxy))

    def test_its_state_and_a_wrong_key(self):
        proxy = MockProxy.for_record({"address": "sim-0123456789ab"})
        driver = self.driver(proxy)
        record = {"id": "d-proxy", "address": "sim-0123456789ab", "ip": "sim-0123456789ab", "key": proxy.key}
        self.addCleanup(driver.forget, record["id"])
        model = driver.read_state(record)
        values = {item.options["label"]: item.state["value"] for item in model.channels[0].capabilities}
        self.assertEqual(values, {"Free Bluetooth connections": 3, "Bluetooth devices heard": 1, "Bluetooth connections in all": 3,
                                  "ESPHome version": "2026.11.0", "Board": "esp32dev", "Encrypted connection": True})
        for item in model.channels[0].capabilities:
            driver.catalog.check_instance(item)
        wrong = dict(record, id="d-wrong", key=ble_proxy.new_key())
        self.addCleanup(driver.forget, wrong["id"])
        model = driver.read_state(wrong)
        self.assertEqual((model.online, model.problem), (False, "auth_failed"))
        with self.assertRaises(DriverError):
            driver.execute(record, None, {"set": {}})

    def test_pairing_and_discovery(self):
        proxy = MockProxy.for_record({"address": "sim-0123456789ab"})
        driver = self.driver(proxy)
        refused = driver.pair_step("confirm_device", {"address": "sim-0123456789ab", "ip": "sim-0123456789ab"})
        self.assertEqual((refused.kind, refused.code), ("error", "auth_failed"))
        step = driver.pair_step("confirm_device", {"address": "sim-0123456789ab", "ip": "sim-0123456789ab",
                                                   "key": json.dumps({"username": "", "password": proxy.key})})
        self.assertEqual((step.kind, step.data["key"]), ("done", proxy.key))
        records = [("192.168.1.60", "_esphomelib._tcp.local", "PTR", "bt-proxy._esphomelib._tcp.local"),
                   ("192.168.1.60", "bt-proxy._esphomelib._tcp.local", "SRV", (6053, "bt-proxy.local")),
                   ("192.168.1.60", "bt-proxy._esphomelib._tcp.local", "TXT",
                    {"mac": "246f28aabbcc", "friendly_name": "Garden proxy", "api_encryption": "Noise_NNpsk0_25519_ChaChaPoly_SHA256"})]
        self.assertEqual(driver.discover({"mdns": {"ip": "192.168.1.60", "records": records}}), [{
            "driver": "esphome_proxy", "address": "246f28aabbcc", "ip": "192.168.1.60", "name": "Garden proxy",
            "product": "ESPHome Bluetooth proxy", "model": "ESPHome Bluetooth proxy"}])
        self.assertEqual(protocol.split_address("bt-proxy.local:6054"), ("bt-proxy.local", 6054))
        with self.assertRaises(ValueError):
            protocol.split_address("not a host/")


if __name__ == "__main__":
    unittest.main()
