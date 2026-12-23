"""A lasting TLS link is closed only by the thread reading it. Closed by another one, its file number would be free
for the next file opened (the controller's database, say) while OpenSSL still reads and writes that number: on Linux
its alert then lands in the file. And one TLS connection is never read and written by two threads at once: the read
would end as if the link had broken."""

import os
import socket
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from controller.analytics import AnalyticsStore  # noqa: E402
from controller.real_devices import RealDevices  # noqa: E402
from drivers._core.sockets import hang_up  # noqa: E402
from drivers._core.tlsmock import server_context  # noqa: E402
from drivers.androidtv import connection as androidtv  # noqa: E402
from drivers.cast.connection import CastConnection  # noqa: E402
from drivers.cast.mock import MockCast  # noqa: E402
from drivers.hue.connection import HueConnection  # noqa: E402
from drivers.hue.mock import MockHueBridge  # noqa: E402
from drivers.p1.connection import P1Connection  # noqa: E402
from drivers.p1.mock import MockP1, MockP1Server  # noqa: E402


def wait_for(ready, seconds=5):
    deadline = time.monotonic() + seconds
    while time.monotonic() < deadline:
        found = ready()
        if found:
            return found
        time.sleep(0.01)
    raise AssertionError("it did not happen in %d s" % seconds)


class LinkClosingTest(unittest.TestCase):
    def closes_on_its_thread(self, sock, end, thread):
        """`end()` from here: the link's own thread closes the socket, and ends."""
        closers, close = [], sock.close
        sock.close = lambda: (closers.append(threading.current_thread()), close())
        time.sleep(0.05)  # its thread waits in a read
        end()
        thread.join(3)
        self.assertFalse(thread.is_alive(), "woken from its read, it ended")
        self.assertEqual(set(closers), {thread})
        self.assertEqual(sock.fileno(), -1)

    def test_cast(self):
        mock = MockCast()
        self.addCleanup(mock.close)
        link = CastConnection(mock.address, log=lambda *args: None)
        link.connect()
        self.assertTrue(link.wait_connected(5))
        self.closes_on_its_thread(link._sock, link.close, link._thread)

    def test_the_simulated_cast_device(self):
        before = set(threading.enumerate())
        mock = MockCast()
        link = CastConnection(mock.address, log=lambda *args: None)
        self.addCleanup(link.close)
        link.connect()
        self.assertTrue(link.wait_connected(5))
        served = [thread for thread in set(threading.enumerate()) - before if thread is not link._thread]
        self.assertEqual(len(served), 2, "the one taking links and the one serving this link")
        server = next(thread for thread in served if not thread.name.startswith("mock-cast"))
        self.closes_on_its_thread(mock.sockets[0], mock.close, server)
        for thread in served:
            thread.join(3)
            self.assertFalse(thread.is_alive(), thread.name)

    def test_hue(self):
        bridge = MockHueBridge()
        self.addCleanup(bridge.close)
        link = HueConnection(bridge.address, bridge.username, log=lambda *args: None)
        link.connect()
        self.assertTrue(link.wait_ready(5))
        self.closes_on_its_thread(link._stream, link.close, link._thread)

    def silent_tv(self):
        """A Remote with its link up, to a TV that says nothing (the TV's end of the link is given too)."""
        listener = socket.create_server(("127.0.0.1", 0))
        self.addCleanup(listener.close)
        served = []
        accepting = threading.Thread(target=lambda: served.append(
            server_context().wrap_socket(listener.accept()[0], server_side=True)), daemon=True)
        accepting.start()
        connect, port = androidtv._connect, listener.getsockname()[1]
        androidtv._connect = lambda ip, _port, _credentials: connect(ip, port)
        self.addCleanup(setattr, androidtv, "_connect", connect)
        remote = androidtv.Remote("127.0.0.1", None, log=lambda *args: None)
        remote.start()
        sock = wait_for(lambda: served and remote.sock)  # a TV that says nothing: the read waits without an end
        self.addCleanup(served[0].close)
        self.addCleanup(remote.stop)
        return remote, sock, served[0]

    def test_android_tv(self):
        remote, sock, _ = self.silent_tv()
        self.closes_on_its_thread(sock, remote.stop, remote.thread)

    def test_p1_reader(self):
        server = MockP1Server(MockP1())
        self.addCleanup(server.close)
        link = P1Connection(server.address, timeout=3)
        self.addCleanup(link.close)
        link.request()
        port, thread, closers = link._port, link._thread, []
        close = port.close
        port.close = lambda: (closers.append(threading.current_thread()), close())
        link.close()
        self.assertFalse(thread.is_alive())
        self.assertEqual(closers, [thread])
        self.assertTrue(link.request().startswith(b"/"), "opened again after closing")

    def test_hanging_up_a_closed_or_missing_socket_is_nothing(self):
        hang_up(None)
        sock = socket.socket()
        hang_up(sock)  # never connected
        sock.close()
        hang_up(sock)


class OneThreadAtATimeTest(unittest.TestCase):
    silent_tv = LinkClosingTest.silent_tv

    def watched(self, sock):
        """Notes each read or write of `sock` begun while another thread was in one."""
        inside, overlaps, lock = [], [], threading.Lock()

        def watch(name):
            call = getattr(sock, name)

            def run(*args):
                with lock:
                    overlaps.extend("%s during %s" % (name, other) for other in inside)
                    inside.append(name)
                try:
                    return call(*args)
                finally:
                    with lock:
                        inside.remove(name)
            setattr(sock, name, run)
        watch("recv")
        watch("sendall")
        return overlaps

    def test_cast_and_its_simulated_device(self):
        mock = MockCast()
        self.addCleanup(mock.close)
        links = []
        for _ in range(2):
            link = CastConnection(mock.address, log=lambda *args: None)
            self.addCleanup(link.close)
            link.connect()
            self.assertTrue(link.wait_connected(5))
            links.append(link)
        ours, theirs = self.watched(links[0]._sock), self.watched(mock.sockets[0])
        for level in range(20):  # from this thread, while the links' own threads wait for the device's news
            links[level % 2].set_volume(level)
            time.sleep(0.005)
        self.assertEqual((ours, theirs), ([], []))
        self.assertEqual(round(mock.volume), 19)

    def test_android_tv(self):
        remote, sock, tv = self.silent_tv()
        overlaps = self.watched(sock)
        for _ in range(20):
            tv.sendall(b"\x02\x12\x00")  # a message this link does not use: its thread reads on
            time.sleep(0.005)
            remote._send({androidtv.R_PONG: {1: 1}})
            time.sleep(0.005)
        self.assertEqual(overlaps, [])
        tv.settimeout(3)
        self.assertTrue(tv.recv(100), "what was sent arrived")


class ClosedControllerTest(unittest.TestCase):
    def test_a_read_still_under_way_ends_quietly_after_closing(self):
        """Closed while a device is being read: that read (and one asked for later) touches no closed database."""
        with tempfile.TemporaryDirectory() as folder:
            devices = RealDevices(Path(folder) / "a.sqlite3", AnalyticsStore(Path(folder) / "analytics.sqlite3"),
                                  log=lambda *args: None, discovery=False)
            added = devices.request({"op": "simulate", "driver": "tuya", "name": "Dugalj",
                                     "model": "Tuya Wi-Fi smart plug (generic)"})
            self.assertTrue(added["ok"], added)
            device_id = added["data"]["device"]["id"]
            driver, reading, go_on = devices.sim.host.driver("tuya"), threading.Event(), threading.Event()
            read = driver.read_state

            def slow(record):
                model = read(record)
                reading.set()
                go_on.wait(5)
                return model
            driver.read_state = slow
            failed = []
            hook, threading.excepthook = threading.excepthook, lambda args: failed.append(args.exc_value)
            self.addCleanup(setattr, threading, "excepthook", hook)
            thread = threading.Thread(target=devices._refresh_model, args=(device_id,))
            thread.start()
            self.assertTrue(reading.wait(5))
            devices.close()
            go_on.set()
            thread.join(5)
            devices._refresh_model(device_id)
            devices.poll(device_id)
            self.assertEqual(failed, [])


if __name__ == "__main__":
    unittest.main()
