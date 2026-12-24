"""Renames a configured controller's id everywhere. Stop every Perecix Home process first.

    python -m tools.rename_controller --old edge-other-home --new edge-home-2

    python -m tools.rename_controller --old-names      the simulated controllers' old Hungarian ids (OLD_NAMES)

tools/dev.py does the second by itself before it starts anything.

What changes, after a backup into migration-backup-<random>/:
- config.json: edge_ids, central_edge_id, cluster.nodes; the secrets file: the controller's token key,
- the central's database and every controller's copy of it (cluster-data/*/george-home.sqlite3): every text
  value equal to the id, and the id inside JSON values (orders, scenes, automations, notifications, ...),
- the controller's own files in mock-state/ (named after a hash of the id): state, history, settings, devices, log,
- cluster-data/<old>/ -> cluster-data/<new>/, and the id inside the JSON files there.
"""

import argparse
import hashlib
import json
import re
import shutil
import socket
import sqlite3
import uuid
from contextlib import closing
from pathlib import Path

# The simulated controllers' ids until December 2026 and their names since: a config.json made then still holds them.
OLD_NAMES = {"edge-otthon": "edge-home", "edge-nyaralo": "edge-holiday-home", "edge-otthon-2": "edge-home-2"}


def digest(text):
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def state_files(state_dir, edge_id):
    return [state_dir / ("edge-%s.sqlite3" % digest(edge_id))] + [
        state_dir / ("%s-%s.sqlite3" % (kind, digest(edge_id)[:16])) for kind in ("analytics", "settings", "devices", "controller")]


def rename_in_json_text(text, old, new):
    """The id as a whole JSON string, or as the start of a "<id>/<device>" key."""
    return re.sub(r'"%s(?=["/])' % re.escape(old), '"' + new, text)


def rename_in_value(value, old, new):
    if value == old:
        return new
    if isinstance(value, str) and ('"' + old) in value:
        return rename_in_json_text(value, old, new)
    return value


def migrate_database(path, old, new):
    """Every text column of every table; returns the number of changed values."""
    changed = 0
    with closing(sqlite3.connect(path, timeout=2)) as db:
        with db:
            tables = [row[0] for row in db.execute("SELECT name FROM sqlite_master WHERE type = 'table' AND name NOT LIKE 'sqlite_%'")]
            for table in tables:
                columns = [row[1] for row in db.execute('PRAGMA table_info("%s")' % table)]
                for column in columns:
                    rows = db.execute('SELECT rowid, "%s" FROM "%s" WHERE "%s" = ? OR "%s" LIKE ?' % (column, table, column, column),
                                      (old, '%"' + old + '%')).fetchall()
                    for rowid, value in rows:
                        updated = rename_in_value(value, old, new)
                        if updated != value:
                            db.execute('UPDATE "%s" SET "%s" = ? WHERE rowid = ?' % (table, column), (updated, rowid))
                            changed += 1
    return changed


def ports_free(config):
    ports = [port for node in config.get("cluster", {}).get("nodes", [])
                                       for port in (node["central_port"], node["websocket_port"], node.get("node_port")) if port]
    for port in ports or [config["central_port"], config["websocket_port"]]:
        with closing(socket.socket()) as probe:
            probe.settimeout(0.3)
            if probe.connect_ex(("127.0.0.1", int(port))) == 0:
                raise RuntimeError("Something answers on port %s: stop every Perecix Home process first." % port)


def migrate(config_path, old, new):
    config_path = config_path.resolve()
    base = config_path.parent
    config = json.loads(config_path.read_text(encoding="utf-8"))
    secrets_path = base / config["secrets_file"]
    secrets = json.loads(secrets_path.read_text(encoding="utf-8"))
    if old not in config["edge_ids"] or old not in secrets["edge_tokens"]:
        raise ValueError("%s is not a configured controller" % old)
    if new in config["edge_ids"] or new in secrets["edge_tokens"] or not re.match(r"^[a-z0-9][a-z0-9-]{1,62}$", new):
        raise ValueError("%s is taken or not a valid id" % new)
    ports_free(config)

    state_dir = base / config.get("mock_state_dir", "mock-state")
    data = base / config.get("data_dir", ".")  # cluster-data/ and the backups (the dev setup: data/)
    old_files, new_files = state_files(state_dir, old), state_files(state_dir, new)
    if any(path.exists() for path in new_files) or (data / "cluster-data" / new).exists():
        raise ValueError("Files of %s already exist" % new)
    databases = [base / config["database_file"]] + sorted((data / "cluster-data").glob("*/george-home.sqlite3"))

    backup = data / ("migration-backup-" + uuid.uuid4().hex[:12])
    backup.mkdir()
    shutil.copy2(config_path, backup / "config.json")
    shutil.copy2(secrets_path, backup / "secrets.json")
    for index, path in enumerate(databases):
        with closing(sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True)) as source, \
                closing(sqlite3.connect(backup / ("database-%d.sqlite3" % index))) as target:
            source.backup(target)
    for path in old_files:
        for file in (path, path.with_name(path.name + "-wal")):
            if file.exists():
                shutil.copy2(file, backup / file.name)
    if (data / "cluster-data").is_dir():
        shutil.copytree(data / "cluster-data", backup / "cluster-data",
                        ignore=shutil.ignore_patterns("*.sqlite3", "*.sqlite3-wal", "*.sqlite3-shm"))
    (backup / "manifest.json").write_text(json.dumps({"old": old, "new": new, "config": str(config_path),
                                                      "databases": [str(path) for path in databases]}, indent=2),
                                          encoding="utf-8")

    for path in databases:
        print("%s: %d values" % (path.relative_to(base), migrate_database(path, old, new)))
    for source, target in zip(old_files, new_files):
        for log in ("-wal", "-shm"):  # what a stopped process had not written into the file yet goes with it
            if source.with_name(source.name + log).exists():
                source.with_name(source.name + log).rename(target.with_name(target.name + log))
        if source.exists():
            source.rename(target)
            print("%s -> %s" % (source.name, target.name))
    folder = data / "cluster-data" / old
    if folder.is_dir():
        folder.rename(data / "cluster-data" / new)
    for path in (data / "cluster-data").glob("*/*.json"):
        text = path.read_text(encoding="utf-8")
        updated = rename_in_json_text(text, old, new)
        if updated != text:
            path.write_text(updated, encoding="utf-8")

    config["edge_ids"] = [new if item == old else item for item in config["edge_ids"]]
    if config.get("central_edge_id") == old:
        config["central_edge_id"] = new
    for node in config.get("cluster", {}).get("nodes", []):
        if node["id"] == old:
            node["id"] = new
    if old in config.get("real_edge_ids", []):
        config["real_edge_ids"] = [new if item == old else item for item in config["real_edge_ids"]]
    secrets["edge_tokens"] = {(new if key == old else key): value for key, value in secrets["edge_tokens"].items()}
    # Other maps keyed by the controller's id (e.g. the dev devices' credentials): renamed the same way.
    for name, value in list(secrets.items()):
        if name != "edge_tokens" and isinstance(value, dict) and old in value and new not in value:
            secrets[name] = {(new if key == old else key): item for key, item in value.items()}
    secrets_path.write_text(json.dumps(secrets, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    config_path.write_text(json.dumps(config, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print("Renamed %s -> %s. Backup: %s" % (old, new, backup))


def migrate_old_names(config_path):
    """The simulated controllers' old ids get their new names; returns the renamed ones ([] when there are none)."""
    found = [old for old in json.loads(Path(config_path).read_text(encoding="utf-8"))["edge_ids"] if old in OLD_NAMES]
    for old in found:
        migrate(Path(config_path), old, OLD_NAMES[old])
    return found


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--config", default="config.json")
    parser.add_argument("--old")
    parser.add_argument("--new")
    parser.add_argument("--old-names", action="store_true", help="every old id of the simulated controllers")
    args = parser.parse_args()
    if not args.old_names and not (args.old and args.new):
        parser.error("give --old and --new, or --old-names")
    try:
        if args.old_names:
            print("Renamed: %s" % (", ".join(migrate_old_names(args.config)) or "nothing, there is no old name"))
        else:
            migrate(Path(args.config), args.old, args.new)
    except (OSError, sqlite3.Error, ValueError, RuntimeError, KeyError) as error:
        raise SystemExit("Rename failed: %s" % error)
