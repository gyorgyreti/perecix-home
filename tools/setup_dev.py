import argparse
import getpass
import hashlib
import json
import os
import secrets
import shutil
from pathlib import Path

from controller.shared import load_config

parser = argparse.ArgumentParser(description="Generate local development credentials")
parser.add_argument("--config", default="config.json")
args = parser.parse_args()
config_path = Path(args.config).resolve()
example = Path(__file__).resolve().parent.parent / "config.example.json"
if not config_path.exists() and config_path.name == "config.json":  # each developer's own: made from the example
    shutil.copyfile(example, config_path)
    print("%s made from config.example.json" % config_path.name)
config = load_config(config_path)
target = config_path.parent / config["secrets_file"]
if target.exists():
    raise SystemExit("Credentials already exist; refusing to overwrite: %s" % target)
password = getpass.getpass("Dev password (at least 8 characters): ")
if len(password) < 8:
    raise SystemExit("Password must contain at least 8 characters")
if password != getpass.getpass("Repeat password: "):
    raise SystemExit("Passwords do not match")
salt = secrets.token_bytes(16)
data = {
    "password_salt": salt.hex(),
    "password_hash": hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt, 600000).hex(),
    "edge_tokens": {edge_id: secrets.token_urlsafe(32) for edge_id in config["edge_ids"]},
}
target.parent.mkdir(parents=True, exist_ok=True)
fd = os.open(target, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
with os.fdopen(fd, "w", encoding="utf-8") as file:
    json.dump(data, file, indent=2)
print("Development credentials created. Username: %s" % config["username"])
# The factory's part: a serial and a label code for every controller, known to the remote-access relays.
from tools import dev_factory  # noqa: E402

dev_factory.provision(config_path)
print("Device labels (serial + claim code) created for remote access.")
