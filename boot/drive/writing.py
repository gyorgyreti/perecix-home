"""A whole system onto a disk so that the disk never holds half of one.

The first thing written is the job's mark in the place of the partition table, the last one is the system's own beginning.
Between the two no machine starts from the disk, and the drive knows by the mark that this very disk is the one it was
working on: its journal alone cannot tell, because the drive goes from machine to machine.
"""

import hashlib
import os

from boot.drive import disk


def write(path, pieces, total, job, give=lambda first: None, progress=lambda done, whole: None):
    """`pieces`: (place, data) from the disk's beginning on, `total` bytes in all. Read back before it counts as written.
    `give(the system's beginning)` is called when all but the beginning is there: what it adds is in the system from its first start."""
    size = disk.size_of(path)
    head = min(disk.HEAD, size)
    with disk.writable(path) as target:
        def put(at, data):
            target.seek(at)
            target.write(data)

        def settle():
            target.flush()
            os.fsync(target.fileno())

        put(0, disk.mark(job))
        settle()
        put(len(disk.mark(job)), bytes(max(0, head - len(disk.mark(job)))))
        put(max(head, size - disk.MIB), bytes(size - max(head, size - disk.MIB)))  # the copy of an old GPT
        settle()
        first, written, done = None, [], 0
        for at, data in pieces:
            if first is None:
                if at != 0:
                    raise OSError("the system has no beginning")
                first = data
            else:
                put(at, data)
                written.append((at, len(data), hashlib.sha256(data).digest()))
            done += len(data)
            progress(done, total * 2)
        if first is None:
            raise OSError("there is nothing to write")
        settle()
        _read_back(path, written, lambda checked: progress(total + checked, total * 2))
        give(first)
        settle()
        put(0, first)
        settle()
        try:
            _read_back(path, [(0, len(first), hashlib.sha256(first).digest())], lambda checked: None)
        except OSError:
            put(0, disk.mark(job))  # it is not a system
            settle()
            raise
    progress(total * 2, total * 2)


def _read_back(path, written, progress):
    done = 0
    with open(path, "rb") as file:
        if hasattr(os, "posix_fadvise"):  # from the disk itself, not from memory
            os.posix_fadvise(file.fileno(), 0, 0, os.POSIX_FADV_DONTNEED)
        for at, size, digest in written:
            file.seek(at)
            if hashlib.sha256(file.read(size)).digest() != digest:
                raise OSError("the disk does not hold what was written to it")
            done += size
            progress(done)
