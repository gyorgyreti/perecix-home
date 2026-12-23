"""Connections used by more than one thread: one reads all the time, others write to them or end them."""

import socket
import time


def read_shared(sock, lock, size, timeout=None):
    """Reads a TLS socket other threads write to. Each write takes the same lock and sets the socket's timeout
    first (this leaves it at 0). Waits for data without the lock; raises socket.timeout when none comes in `timeout`
    seconds (None: waits without an end).

    One OpenSSL connection must not be used by two threads at once: a write in the middle of a read makes the read
    fail as if the link had broken (about once in some thousand commands: a lost link, or an answer that never came)."""
    import ssl  # here: a mock using this module also runs in the browser, without ssl
    end = None if timeout is None else time.monotonic() + timeout
    while True:
        writing = False
        with lock:
            sock.settimeout(0)
            try:
                return sock.recv(size)
            except ssl.SSLWantReadError:
                pass
            except ssl.SSLWantWriteError:
                writing = True
        left = None if end is None else end - time.monotonic()
        if left is not None and left <= 0:
            raise socket.timeout("timed out")
        _wait(sock, writing, left)


def _wait(sock, writing, seconds):
    import select
    if hasattr(select, "poll"):  # select() takes no file number above 1023
        poll = select.poll()
        poll.register(sock, select.POLLOUT if writing else select.POLLIN)
        poll.poll(None if seconds is None else seconds * 1000)
    else:
        select.select([] if writing else [sock], [sock] if writing else [], [], seconds)


def hang_up(sock):
    """Ends the connection and wakes the thread reading it; that thread then closes the socket itself.

    Closing it here would free its file number while the other thread still reads: the next file opened (the
    controller's database, say) gets that number, and on Linux OpenSSL then reads from and writes its alert into that
    file."""
    if sock is None:
        return
    try:
        socket.socket.shutdown(sock, socket.SHUT_RDWR)  # the socket's own: an SSLSocket's would drop its TLS state too
    except OSError:  # not connected (any more)
        pass
