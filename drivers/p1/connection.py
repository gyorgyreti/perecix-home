"""P1 smart meters: the link to one meter's P1 port. Either a P1 cable on the controller (a USB serial adapter: its
port's name, e.g. "ttyUSB0", "cu.usbserial-A10K", "COM3") or a P1 reader on the network that passes the telegrams
on over TCP (ser2net, a Wi-Fi P1 dongle: "192.168.1.50:8088").

A meter talks by itself: a reader thread keeps what came last, and `request(b"telegram")` returns it (the raw
telegram, or an encrypted meter's frame). The serial port is opened with the standard library only (termios on
macOS and Linux, the Windows API through ctypes): no extra package on the controller.
"""

import os
import re
import sys
import threading
import time

from drivers._core.driver import Connection
from drivers._core.errors import DriverError
from drivers._core.sockets import hang_up
from drivers.p1 import protocol

TIMEOUT = 12          # a DSMR 2.2 / 4 meter sends a telegram every 10 s
WATCHDOG = 60         # no telegram for this long: the link is opened again (as Home Assistant does)
NETWORK = re.compile(r"^(?P<host>[A-Za-z0-9.\-\[\]:]+):(?P<port>\d{1,5})$")


def is_network(address: str) -> bool:
    return bool(NETWORK.match(address or "")) and not re.fullmatch(r"COM\d+", address or "", re.IGNORECASE)


def serial_path(address: str) -> str:
    """A port's name as the user gives it -> its path: "ttyUSB0" -> "/dev/ttyUSB0", "COM3" -> "\\\\.\\COM3"."""
    if sys.platform == "win32":
        return address if address.startswith("\\\\") else "\\\\.\\" + address
    return address if address.startswith("/") else "/dev/" + address


# ---- the serial port, with the standard library only -------------------------------------------------------

class _PosixSerial:
    def __init__(self, path: str, baud: int):
        import termios
        try:
            self.fd = os.open(path, os.O_RDONLY | os.O_NOCTTY | os.O_NONBLOCK)
        except OSError as error:
            raise DriverError("unreachable", "%s: %s" % (path, error.strerror)) from None
        speed = {115200: termios.B115200, 9600: termios.B9600}[baud]
        try:
            attrs = termios.tcgetattr(self.fd)
            # Raw 8N1, no flow control; the parity bit of a 7E1 meter arrives as the 8th bit and is masked off.
            attrs[0] = 0                                                  # iflag
            attrs[1] = 0                                                  # oflag
            attrs[2] = termios.CS8 | termios.CREAD | termios.CLOCAL       # cflag
            attrs[3] = 0                                                  # lflag
            attrs[4] = attrs[5] = speed
            termios.tcsetattr(self.fd, termios.TCSANOW, attrs)
        except (termios.error, OSError):
            pass  # not a terminal (a test's pipe): read it as it is
        self.closed = False

    def read(self, timeout: float) -> bytes:
        import select
        try:
            ready, _, _ = select.select([self.fd], [], [], timeout)
        except (OSError, ValueError):
            raise DriverError("unreachable", "the serial port was closed") from None
        if not ready:
            return b""
        try:
            data = os.read(self.fd, 4096)
        except BlockingIOError:
            return b""
        except OSError as error:
            raise DriverError("unreachable", "the serial port: %s" % error.strerror) from None
        if not data:
            raise DriverError("unreachable", "the serial port was closed")
        return data

    def wake(self):
        pass  # its read ends within a second

    def close(self):
        if not self.closed:
            self.closed = True
            os.close(self.fd)


class _WindowsSerial:
    def __init__(self, path: str, baud: int):
        import ctypes
        from ctypes import wintypes
        self.kernel = ctypes.WinDLL("kernel32", use_last_error=True)
        self.kernel.CreateFileW.restype = wintypes.HANDLE
        handle = self.kernel.CreateFileW(path, 0x80000000, 0, None, 3, 0, None)  # GENERIC_READ, OPEN_EXISTING
        if handle in (None, wintypes.HANDLE(-1).value):
            raise DriverError("unreachable", "%s: cannot open it (error %d)" % (path, ctypes.get_last_error()))
        self.handle = handle

        class DCB(ctypes.Structure):
            _fields_ = [("DCBlength", wintypes.DWORD), ("BaudRate", wintypes.DWORD), ("flags", wintypes.DWORD),
                        ("wReserved", wintypes.WORD), ("XonLim", wintypes.WORD), ("XoffLim", wintypes.WORD),
                        ("ByteSize", ctypes.c_ubyte), ("Parity", ctypes.c_ubyte), ("StopBits", ctypes.c_ubyte),
                        ("XonChar", ctypes.c_char), ("XoffChar", ctypes.c_char), ("ErrorChar", ctypes.c_char),
                        ("EofChar", ctypes.c_char), ("EvtChar", ctypes.c_char), ("wReserved1", wintypes.WORD)]

        class TIMEOUTS(ctypes.Structure):
            _fields_ = [(name, wintypes.DWORD) for name in ("ReadIntervalTimeout", "ReadTotalTimeoutMultiplier",
                        "ReadTotalTimeoutConstant", "WriteTotalTimeoutMultiplier", "WriteTotalTimeoutConstant")]

        dcb = DCB()
        dcb.DCBlength = ctypes.sizeof(DCB)
        self.kernel.GetCommState(handle, ctypes.byref(dcb))
        dcb.BaudRate, dcb.ByteSize, dcb.Parity, dcb.StopBits, dcb.flags = baud, 8, 0, 0, 1  # 8N1, binary
        if not self.kernel.SetCommState(handle, ctypes.byref(dcb)):
            self.close()
            raise DriverError("unreachable", "%s: the line settings were refused" % path)
        timeouts = TIMEOUTS(0xFFFFFFFF, 0xFFFFFFFF, 1000, 0, 0)  # return what came, or after 1 s
        self.kernel.SetCommTimeouts(handle, ctypes.byref(timeouts))
        self.ctypes, self.wintypes = ctypes, wintypes

    def read(self, timeout: float) -> bytes:
        buffer = self.ctypes.create_string_buffer(4096)
        count = self.wintypes.DWORD()
        if not self.kernel.ReadFile(self.handle, buffer, 4096, self.ctypes.byref(count), None):
            raise DriverError("unreachable", "the serial port (error %d)" % self.ctypes.get_last_error())
        return buffer.raw[:count.value]

    def wake(self):
        pass  # its read ends within a second

    def close(self):
        if self.handle is not None:
            self.kernel.CloseHandle(self.handle)
            self.handle = None


class _Tcp:
    def __init__(self, address: str, timeout: float):
        import socket
        match = NETWORK.match(address)
        try:
            self.sock = socket.create_connection((match.group("host").strip("[]"), int(match.group("port"))), timeout=timeout)
        except OSError as error:
            raise DriverError("unreachable", "%s: %s" % (address, error)) from None

    def read(self, timeout: float) -> bytes:
        import socket
        self.sock.settimeout(timeout)
        try:
            data = self.sock.recv(4096)
        except socket.timeout:
            return b""
        except OSError as error:
            raise DriverError("unreachable", "the P1 reader: %s" % error) from None
        if not data:
            raise DriverError("unreachable", "the P1 reader closed the connection")
        return data

    def wake(self):
        hang_up(self.sock)

    def close(self):
        try:
            self.sock.close()
        except OSError:
            pass


def _open(address: str, line: str, timeout: float):
    if is_network(address):
        return _Tcp(address, timeout)
    port = _WindowsSerial if sys.platform == "win32" else _PosixSerial
    return port(serial_path(address), int(line))


# ---- the link ----------------------------------------------------------------------------------------------

class P1Connection(Connection):
    """One meter. `line`: the serial speed ("115200" or "9600"; None: found out by `detect()`). What comes is a
    plain telegram or an encrypted meter's frame (bytes starting with 0xDB): `request()` returns either."""

    def __init__(self, address: str, line: str | None = None, timeout: float = TIMEOUT, watchdog: float = WATCHDOG):
        super().__init__()
        self.address, self.line = address, line or protocol.LINES[0]
        self.timeout, self.watchdog = timeout, watchdog
        self._port = None
        self._thread = None
        self._latest: bytes | None = None
        self._since = 0.0
        self._error: DriverError | None = None
        self._lock = threading.Condition()
        self._stop = threading.Event()

    # ---- the reader thread ---------------------------------------------------------------------------------

    def _read_loop(self, port, stop):
        """Reads until `stop`, then closes the port: only this thread does. Closed by another one, its file number
        would be free for the next file opened while this one still reads it."""
        try:
            self._read(port, stop)
        except DriverError as error:
            with self._lock:
                if not stop.is_set():  # closed by us: no failure, and maybe a new link is up already
                    self._error = error
                    self._lock.notify_all()
        finally:
            port.close()

    def _read(self, port, stop):
        buffer = b""
        while not stop.is_set():
            data = port.read(1.0)
            if not data:
                continue
            buffer = (buffer + data)[-65536:]
            # A 7E1 meter read as 8N1: the parity bit is the 8th; masked off, both are plain ASCII. An encrypted
            # meter's frames are binary: looked for in the bytes as they came.
            found, rest = protocol.split(bytes(byte & 0x7F for byte in buffer))
            if found:
                buffer = buffer[len(buffer) - len(rest):]
            elif b"\xdb" in buffer:
                found, buffer = protocol.split_encrypted(buffer)
            if found and not stop.is_set():
                with self._lock:
                    self._latest, self._since = found[-1], time.monotonic()
                    self._lock.notify_all()

    def connect(self):
        with self._lock:
            if self._thread is not None and self._thread.is_alive() and self._error is None:
                return
        self.close()
        port = _open(self.address, self.line, self.timeout)
        with self._lock:
            self._stop = threading.Event()
            self._port, self._error, self._latest = port, None, None
            self._since = time.monotonic()
            self._thread = threading.Thread(target=self._read_loop, args=(port, self._stop), daemon=True, name="p1-reader")
            self._thread.start()

    def close(self):
        self._stop.set()
        port, self._port = self._port, None
        if port is not None:
            port.wake()  # its reader closes it
        thread, self._thread = self._thread, None
        if thread is not None and thread is not threading.current_thread():
            thread.join(timeout=2)

    @property
    def available(self) -> bool:
        return self._thread is not None and self._thread.is_alive() and self._latest is not None

    def request(self, message=b"telegram") -> bytes:
        """The last telegram (or encrypted frame) the meter sent; waits for the first one. DriverError("timeout")
        when none comes, "unreachable" when the port or the reader is gone."""
        self.connect()
        with self._lock:
            deadline = time.monotonic() + self.timeout
            while self._latest is None and self._error is None:
                left = deadline - time.monotonic()
                if left <= 0:
                    break
                self._lock.wait(left)
            latest, error, since = self._latest, self._error, self._since
        if error is not None:
            self.close()
            raise error
        if latest is None:
            raise DriverError("timeout", "no telegram from %s in %d s" % (self.address, self.timeout))
        if time.monotonic() - since > self.watchdog:
            self.close()  # silent for too long: opened again on the next request
            raise DriverError("timeout", "no telegram from %s for %d s" % (self.address, self.watchdog))
        return latest

    def detect(self) -> str:
        """A serial meter's speed: the first one of protocol.LINES a whole telegram comes at (a network reader
        needs none). Returns it; DriverError when none does."""
        if is_network(self.address):
            self.request()
            return self.line
        last = None
        for line in protocol.LINES:
            self.close()
            self.line = line
            try:
                self.request()
                return line
            except DriverError as error:
                last = error
                if error.code == "unreachable":
                    raise
        raise last or DriverError("timeout", "no telegram from %s" % self.address)
