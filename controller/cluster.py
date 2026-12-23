"""The controllers that can take over the central role, and where each keeps its copy of the central's data.

Every node runs a controller (its own devices). At most one of them also runs the central; the others keep a
copy of the central's database (sent by the central every few seconds), so any of them can take over.
Each takeover raises the cluster's epoch: controllers only follow the central with the highest epoch,
and a central that learns of a higher one steps down. That keeps two centrals from running side by side.
"""

import base64
import hashlib
import hmac
import json
import os
import sqlite3
import time
import zlib
from pathlib import Path

from controller.storage import drop_log_files

DEFAULT_FAILOVER_SECONDS = 6
# Exit code of a central process that handed over its role or found a newer central: not a crash.
EXIT_STEPPED_DOWN = 3
# Exit code of a central that updates itself: its node restarts into the new code and takes the role again.
EXIT_UPDATE = 75


def cluster_config(config):
    """{"nodes": [{id, central_port, websocket_port, node_port}], "failover_seconds", "automatic"}.
    Without a "cluster" section the configured central controller is the only node (no failover); without
    that either, there are no nodes: a plain central without a controller of its own (as in the tests)."""
    cluster = config.get("cluster") or {}
    nodes = cluster.get("nodes") or ([{"id": config["central_edge_id"], "central_port": config["central_port"],
                                       "websocket_port": config["websocket_port"], "node_port": None}]
                                     if config.get("central_edge_id") else [])
    ids = [node["id"] for node in nodes]
    if None in ids or len(set(ids)) != len(ids):
        raise ValueError("cluster.nodes must list unique controller ids")
    ports = [port for node in nodes for port in (node["central_port"], node["websocket_port"], node.get("node_port")) if port]
    if len(set(ports)) != len(ports):
        raise ValueError("cluster.nodes must use distinct ports")
    return {"nodes": nodes, "failover_seconds": float(cluster.get("failover_seconds", DEFAULT_FAILOVER_SECONDS)),
            # Automatic takeover needs a majority vote, so it is only possible with three or more nodes.
            "automatic": bool(cluster.get("automatic", True)) and len(nodes) >= 3}


def edge_port(node):
    """The node's port for controllers on other machines (encrypted link): its own, or the one after its WebSocket."""
    return node.get("edge_port") or node["websocket_port"] + 1


def node_entry(config, node_id):
    return next((node for node in cluster_config(config)["nodes"] if node["id"] == node_id), None)


def is_node(config, node_id):
    return node_entry(config, node_id) is not None


def data_paths(config_path, config, node_id):
    """Where a node keeps the central's data: the original central uses the configured files (as before),
    every other node a folder of its own."""
    base = Path(config_path).resolve().parent
    data = base / config.get("data_dir", ".")  # the dev setup keeps its data in data/; an installed one beside its config
    if node_id is None or node_id == config.get("central_edge_id"):
        node_id = node_id or "central"
        return {"dir": data, "db": base / config["database_file"],
                "mail_key": base / config.get("mail_key_file", "mail-secret.key"),
                "tokens": data / "cluster-data" / node_id / "edge-tokens.json",
                "state": data / "cluster-data" / node_id / "node.json"}
    folder = data / "cluster-data" / node_id
    return {"dir": folder, "db": folder / "george-home.sqlite3", "mail_key": folder / "mail-secret.key",
            "tokens": folder / "edge-tokens.json", "state": folder / "node.json"}


def cluster_key(secrets):
    """Shared secret of the nodes (votes and status between them). A configured one is used if present,
    otherwise one derived from the controllers' tokens, which every node already has."""
    if secrets.get("cluster_key"):
        return secrets["cluster_key"]
    material = "\n".join("%s=%s" % item for item in sorted(secrets["edge_tokens"].items()))
    return hashlib.sha256(("george-home-cluster\n" + material).encode("utf-8")).hexdigest()


def authorized(header, key):
    return hmac.compare_digest((header or "").encode("utf-8"), ("Bearer " + key).encode("utf-8"))


def read_json(path, default):
    try:
        with open(path, encoding="utf-8") as file:
            return json.load(file)
    except (OSError, ValueError):
        return default


def write_atomic(path, data):
    """Writes a file so that a crash leaves either the old or the new content, never half of it."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(path.name + ".tmp")
    with open(temporary, "wb") as file:
        file.write(data)
        file.flush()
        os.fsync(file.fileno())
    for attempt in range(20):
        try:
            os.replace(temporary, path)
            return
        except PermissionError:
            # Windows: someone is reading the file this moment (e.g. a node's status); try again shortly.
            if attempt == 19 or path.suffix == ".sqlite3":
                raise
            time.sleep(0.05)


def write_json(path, value):
    write_atomic(path, json.dumps(value, ensure_ascii=False, indent=2).encode("utf-8"))


# --- The central's data as one bundle: replicas and backups ---------------------------------------------

BUNDLE_FORMAT = "george-home-central/1"


def make_bundle(database_image, mail_key, edge_tokens, epoch, seq, central, created_at):
    """The central's whole state: the SQLite database image, the key of the stored email password and the
    controllers' tokens. Holds secrets: it only goes to controllers marked as standby, or to an admin."""
    return {"format": BUNDLE_FORMAT, "epoch": epoch, "seq": seq, "central": central, "created_at": created_at,
            "db": base64.b64encode(zlib.compress(database_image, 6)).decode("ascii"),
            "mail_key": base64.b64encode(mail_key).decode("ascii") if mail_key else None,
            "edge_tokens": dict(edge_tokens)}


def check_bundle(bundle):
    if not isinstance(bundle, dict) or bundle.get("format") != BUNDLE_FORMAT:
        raise ValueError("Not a Perecix Home central bundle")
    for key in ("epoch", "seq"):
        if type(bundle.get(key)) is not int or bundle[key] < 0:
            raise ValueError("Invalid bundle %s" % key)
    tokens = bundle.get("edge_tokens")
    if not isinstance(tokens, dict) or not all(isinstance(k, str) and isinstance(v, str) for k, v in tokens.items()):
        raise ValueError("Invalid bundle tokens")
    image = zlib.decompress(base64.b64decode(bundle["db"]))
    if not image.startswith(b"SQLite format 3\x00"):
        raise ValueError("Invalid bundle database")
    mail_key = base64.b64decode(bundle["mail_key"]) if bundle.get("mail_key") else None
    return image, mail_key, tokens


def store_bundle(paths, bundle):
    """Saves a bundle as this node's copy of the central's data; returns its {epoch, seq, central, created_at}."""
    image, mail_key, tokens = check_bundle(bundle)
    try:
        # A log file left from an earlier run as the central belongs to the old content.
        drop_log_files(paths["db"])
        write_atomic(paths["db"], image)
    except PermissionError:
        # Windows: the file is open elsewhere (e.g. a database viewer), so it cannot be replaced;
        # copy into it through SQLite instead, which waits for the other readers.
        Path(paths["db"]).with_name(Path(paths["db"]).name + ".tmp").unlink(missing_ok=True)
        source = sqlite3.connect(":memory:")
        target = sqlite3.connect(paths["db"], timeout=5)
        try:
            source.deserialize(image)
            source.backup(target)
        finally:
            source.close()
            target.close()
    if mail_key:
        write_atomic(paths["mail_key"], mail_key)
    write_json(paths["tokens"], tokens)
    meta = {key: bundle.get(key) for key in ("epoch", "seq", "central", "created_at")}
    write_json(paths["state"].with_name("replica.json"), meta)
    return meta


def replica_meta(paths):
    return read_json(paths["state"].with_name("replica.json"), None)
