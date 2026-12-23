"""Makes an installed home's own configuration at its first start (the Raspberry Pi image, docs/dev/boot.md).

    python -m tools.home_machine /var/lib/perecix-home

Every machine gets its own controller id and keys here, so an image holds none. No account and no password is made: the
first account is made in the browser (POST /api/setup). What is already there is never changed.
"""

import argparse
import json
import os
import secrets
from pathlib import Path


def configuration(edge_id, hostname="perecix", port=80):
    return {
        "home_machine": {"hostname": hostname},
        "central_port": port, "central_url": "http://127.0.0.1:%d" % port, "websocket_port": 8767,
        "edge_ids": [edge_id], "central_edge_id": edge_id, "real_edge_ids": [edge_id],
        "username": "home", "data_dir": ".", "secrets_file": "secrets.json", "database_file": "perecix-home.sqlite3",
        "mock_state_dir": "mock-state", "mail_key_file": "mail-secret.key",
    }


def write_new(path, data):
    """Only for this user, and whole or not at all: a power cut must not leave half a file."""
    temporary = path.with_name(path.name + ".new")
    temporary.unlink(missing_ok=True)
    with os.fdopen(os.open(temporary, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "w", encoding="utf-8") as file:
        json.dump(data, file, indent=2)
        file.flush()
        os.fsync(file.fileno())
    temporary.replace(path)


def prepare(folder, hostname="perecix", port=80):
    """The path of config.json and the controller's id; made now if this is the first start."""
    folder = Path(folder).resolve()
    folder.mkdir(parents=True, exist_ok=True)
    config_path, secrets_path = folder / "config.json", folder / "secrets.json"
    if not config_path.exists():
        write_new(config_path, configuration("edge-" + secrets.token_hex(4), hostname, port))
    config = json.loads(config_path.read_text(encoding="utf-8"))
    if not secrets_path.exists():
        write_new(secrets_path, {"edge_tokens": {edge_id: secrets.token_urlsafe(32) for edge_id in config["edge_ids"]}})
    return config_path, config["central_edge_id"]


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("folder")
    parser.add_argument("--hostname", default="perecix")
    parser.add_argument("--port", type=int, default=80)
    args = parser.parse_args()
    config_path, edge_id = prepare(args.folder, args.hostname, args.port)
    print("%s\n%s" % (config_path, edge_id))


if __name__ == "__main__":
    main()
