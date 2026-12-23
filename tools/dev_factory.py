"""DEV: the factory's part of remote-access registration.

Every real Pi leaves the factory with a serial number and a claim code printed on its label; the relays
know the serial and a hash of the code (their device list), so only a genuine device can register.
This script plays the factory for the configured controllers:
- the secrets file gets "devices": {controller id: {"serial", "claim_code"}} (the label, on the Pi),
- relay-data/devices.json gets {serial: SHA-256 of the claim code} (the relays' list).

    python -m tools.dev_factory [--config config.json]

Idempotent: existing codes are kept; only missing ones are made.
"""

import argparse
import hashlib
import json
import secrets
from pathlib import Path

CODE_ALPHABET = "ABCDEFGHJKMNPQRSTUVWXYZ23456789"


def claim_code():
    raw = "".join(secrets.choice(CODE_ALPHABET) for _ in range(12))
    return "-".join(raw[i:i + 4] for i in range(0, 12, 4))  # as printed on a label: XXXX-XXXX-XXXX


def provision(config_path, relay_folder=None):
    """Makes the missing labels; returns {controller id: serial}."""
    config_path = Path(config_path).resolve()
    config = json.loads(config_path.read_text(encoding="utf-8"))
    secrets_path = config_path.parent / config["secrets_file"]
    credentials = json.loads(secrets_path.read_text(encoding="utf-8"))
    devices = credentials.setdefault("devices", {})
    changed = False
    for edge_id in config["edge_ids"]:
        if edge_id not in devices:
            devices[edge_id] = {"serial": "GH-" + secrets.token_hex(4).upper(), "claim_code": claim_code()}
            changed = True
    if changed:
        secrets_path.write_text(json.dumps(credentials, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    remote = config.get("remote")
    if remote:
        folder = Path(relay_folder) if relay_folder else config_path.parent / remote.get("relay_data_dir", "relay-data")
        folder.mkdir(parents=True, exist_ok=True)
        listing_path = folder / "devices.json"
        try:
            listing = json.loads(listing_path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            listing = {}
        for device in devices.values():
            listing[device["serial"]] = hashlib.sha256(device["claim_code"].encode("utf-8")).hexdigest()
        listing_path.write_text(json.dumps(listing, indent=2) + "\n", encoding="utf-8")
    return {edge_id: device["serial"] for edge_id, device in devices.items()}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--config", default="config.json")
    args = parser.parse_args()
    for edge_id, serial in provision(args.config).items():
        print("%s: %s" % (edge_id, serial))
