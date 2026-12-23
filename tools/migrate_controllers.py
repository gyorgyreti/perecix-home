import argparse
import hashlib
import json
import os
import shutil
import socket
import sqlite3
import uuid
from contextlib import ExitStack, closing
from pathlib import Path

RENAMES = {"edge-nappali": "edge-otthon", "edge-halo": "edge-nyaralo"}


def state_path(directory, edge_id):
    digest = hashlib.sha256(edge_id.encode("utf-8")).hexdigest()
    return directory / ("edge-%s.sqlite3" % digest)


def write_existing(path, content):
    with path.open("r+b") as file:
        file.seek(0)
        file.write(content)
        file.truncate()
        file.flush()
        os.fsync(file.fileno())


def backup_database(source, destination):
    with closing(sqlite3.connect(source.resolve().as_uri() + "?mode=ro", uri=True)) as reader:
        with closing(sqlite3.connect(destination)) as backup:
            reader.backup(backup)


def migrate(config_path):
    config_path = config_path.resolve()
    config = json.loads(config_path.read_text(encoding="utf-8"))
    secrets_path = config_path.parent / config["secrets_file"]
    credentials = json.loads(secrets_path.read_text(encoding="utf-8"))
    ids, tokens = config["edge_ids"], credentials["edge_tokens"]
    already_migrated = all(ids.count(new) == 1 and new in tokens and old not in ids and old not in tokens
                           for old, new in RENAMES.items())
    if (set(ids) != set(tokens) or (not already_migrated and
            any(ids.count(old) != 1 or old not in tokens or new in ids or new in tokens
                for old, new in RENAMES.items()))):
        raise ValueError("A konfiguráció és a tokenek nem a várt régi állapotban vannak; nem módosítottam őket.")

    database_path = (config_path.parent / config["database_file"]).resolve()
    state_dir = (config_path.parent / config.get("mock_state_dir", "mock-state")).resolve()
    pairs = [(state_path(state_dir, old), state_path(state_dir, new)) for old, new in RENAMES.items()]
    if not already_migrated and any(new.exists() for _, new in pairs):
        raise ValueError("Már létezik új nevű állapotfájl; az ütközést előbb rendezni kell.")
    if len({config_path, secrets_path.resolve(), database_path, *(path for pair in pairs for path in pair)}) != 7:
        raise ValueError("A konfigurált fájlok útvonalai ütköznek.")

    tables = (("edges", "id"), ("controller_names", "id"),
              ("device_settings", "target"), ("commands", "edge_id"),
              ("simulated_controllers", "id"))
    backup_dir = config_path.parent / config.get("data_dir", ".") / ("migration-backup-" + uuid.uuid4().hex)
    moved = []
    locked = {}
    with ExitStack() as stack:
        for port in (config["central_port"], config["websocket_port"]):
            listener = stack.enter_context(closing(socket.socket(socket.AF_INET, socket.SOCK_STREAM)))
            if os.name == "nt":
                listener.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
            try:
                listener.bind(("127.0.0.1", int(port)))
            except OSError as error:
                raise RuntimeError("Állítsd le az összes Perecix Home folyamatot a migráció előtt.") from error

        for path in [database_path] + [old for old, _ in pairs]:
            if path.exists():
                connection = sqlite3.connect(path, timeout=1)
                stack.callback(connection.close)
                connection.execute("BEGIN IMMEDIATE")
                locked[path] = connection

        db = locked.get(database_path)
        available = set()
        if db:
            available = {row[0] for row in db.execute("SELECT name FROM sqlite_master WHERE type = 'table'")}
        if already_migrated:
            if any(old.exists() for old, _ in pairs) or (db and any(
                    db.execute("SELECT 1 FROM %s WHERE %s = ? LIMIT 1" % (table, column), (old,)).fetchone()
                    for table, column in tables if table in available for old in RENAMES)):
                raise ValueError("A migráció hiányos; a biztonsági mentésből kell helyreállítani.")
            print("A migráció már megtörtént.")
            return
        if db:
            for table, column in tables:
                if table in available:
                    for new in RENAMES.values():
                        if db.execute("SELECT 1 FROM %s WHERE %s = ? LIMIT 1" % (table, column), (new,)).fetchone():
                            raise ValueError("Az új azonosító már szerepel az adatbázisban; migráció nem történt.")

        backup_dir.mkdir(mode=0o700)
        shutil.copy2(config_path, backup_dir / "config.json")
        shutil.copy2(secrets_path, backup_dir / "secrets.json")
        if os.name != "nt":
            (backup_dir / "secrets.json").chmod(0o600)
        backup_paths = {}
        for index, path in enumerate(locked):
            destination = backup_dir / ("database-%s.sqlite3" % index)
            backup_database(path, destination)
            backup_paths[path] = destination
        manifest = {"config": str(config_path), "secrets": str(secrets_path.resolve()),
                    "state_files": [{"old": str(old), "new": str(new)} for old, new in pairs],
                    "databases": {str(path): backup.name for path, backup in backup_paths.items()}}
        (backup_dir / "manifest.json").write_text(json.dumps(manifest, indent=2), encoding="utf-8")

        try:
            if db:
                for table, column in tables:
                    if table in available:
                        for old, new in RENAMES.items():
                            db.execute("UPDATE %s SET %s = ? WHERE %s = ?" % (table, column, column), (new, old))
            for old, new in pairs:
                if old.exists():
                    locked[old].rollback()
                    locked[old].close()
                    if any(Path(str(old) + suffix).exists() for suffix in ("-wal", "-shm")):
                        raise RuntimeError("Az egyik edge állapotfájljához WAL tartozik; állítsd le az edge-et.")
                    old.rename(new)
                    moved.append((old, new))
            config["edge_ids"] = [RENAMES.get(edge_id, edge_id) for edge_id in ids]
            credentials["edge_tokens"] = {RENAMES.get(key, key): value for key, value in tokens.items()}
            write_existing(secrets_path, (json.dumps(credentials, indent=2, ensure_ascii=False) + "\n").encode("utf-8"))
            write_existing(config_path, (json.dumps(config, indent=2, ensure_ascii=False) + "\n").encode("utf-8"))
            if db:
                db.commit()
        except Exception:
            if db:
                db.rollback()
            write_existing(secrets_path, (backup_dir / "secrets.json").read_bytes())
            write_existing(config_path, (backup_dir / "config.json").read_bytes())
            for old, new in reversed(moved):
                new.rename(old)
            raise
    print("Migráció kész. Biztonsági mentés: %s" % backup_dir)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Migrate the two built-in Perecix Home controller IDs.")
    parser.add_argument("--config", default="config.json")
    args = parser.parse_args()
    try:
        migrate(Path(args.config))
    except (OSError, sqlite3.Error, ValueError, RuntimeError, KeyError) as error:
        raise SystemExit("A migráció nem sikerült: %s" % error)
