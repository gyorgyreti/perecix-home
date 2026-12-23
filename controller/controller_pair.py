"""Pairs a newly installed controller with the central (run by the installer, install.sh).

Sends the one-time pairing code; gets the controller's id and token, the central's certificate (pinned:
the controller's link is encrypted and goes to this central only) and where the central may be. Writes
config.json, secrets.json and central.pem next to it; nothing is sent about this machine here.
"""

import argparse
import json
import sys
import urllib.error
import urllib.request
from pathlib import Path


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--base", required=True, help="the central's address, e.g. http://192.168.0.213:8765")
    parser.add_argument("--code", required=True)
    parser.add_argument("--dir", required=True)
    args = parser.parse_args()
    folder = Path(args.dir)
    request = urllib.request.Request(args.base.rstrip("/") + "/api/pair", data=json.dumps({"code": args.code}).encode(),
                                     headers={"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(request, timeout=15) as response:
            paired = json.load(response)
    except urllib.error.HTTPError as error:
        try:
            message = json.load(error).get("error", "")
        except ValueError:
            message = ""
        sys.exit("A párosítás nem sikerült: %s" % (message or error.code))
    except OSError as error:
        sys.exit("A központ nem érhető el (%s): %s" % (args.base, error))

    edge_id = paired["edge_id"]
    (folder / "central.pem").write_text(paired["certificate"], encoding="ascii")
    secrets_path = folder / "secrets.json"
    secrets_path.write_text(json.dumps({"edge_tokens": {edge_id: paired["token"]}}), encoding="utf-8")
    try:
        secrets_path.chmod(0o600)
    except OSError:
        pass
    config = {
        # This machine runs one real controller; the central may be on any of the nodes (it can move).
        "edge_ids": [edge_id], "real_edge_ids": [edge_id],
        "central_url": "http://127.0.0.1:%s" % paired["nodes"][0]["central_port"],
        "websocket_port": paired["nodes"][0]["websocket_port"],
        "secrets_file": "secrets.json", "database_file": "unused.sqlite3", "mock_state_dir": "data",
        "central_certificate": "central.pem",
        "cluster": {"nodes": paired["nodes"], "automatic": False},
    }
    (folder / "config.json").write_text(json.dumps(config, indent=2), encoding="utf-8")
    (folder / "edge-id").write_text(edge_id, encoding="ascii")
    print("Párosítva: %s (%s)" % (paired.get("name", edge_id), edge_id))


if __name__ == "__main__":
    main()
