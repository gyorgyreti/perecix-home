"""How the databases are opened: fast on slow storage (an SD card, a hard disk).

WAL mode: a change is appended to a log file (one sequential write) instead of rewriting the database
through a rollback journal, and readers do not wait for the writer. With synchronous=NORMAL a commit does
not wait for the disk; the log is synced at checkpoints. A power cut may lose the last moment's changes,
but the database stays intact. On a slow disk a commit goes from hundreds of milliseconds to microseconds.
"""

import sqlite3
from pathlib import Path

# Bytes 18 and 19 of an SQLite file: the format versions for writing and reading (1: rollback journal, 2: WAL).
_VERSION_BYTES = slice(18, 20)


def open_db(path, **options):
    db = sqlite3.connect(path, check_same_thread=False, **options)
    if str(path) != ":memory:":
        db.execute("PRAGMA journal_mode=WAL")
        db.execute("PRAGMA synchronous=NORMAL")
    return db


def rollback_image(db):
    """The database as one file image (for the central's copies and backups), marked as a plain database:
    an image in WAL format cannot be loaded into memory, and must not meet another log file."""
    image = bytearray(db.serialize())
    if image[_VERSION_BYTES] == b"\x02\x02":
        image[_VERSION_BYTES] = b"\x01\x01"
    return bytes(image)


def drop_log_files(path):
    """Removes the WAL files of a database about to be replaced (they belong to the old content)."""
    for suffix in ("-wal", "-shm"):
        Path(str(path) + suffix).unlink(missing_ok=True)
