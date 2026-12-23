"""The phone of the boot drive's start (drive_starts.sh): opens the page, gives the drive its first code, and asks what is on the machine."""

import base64
import hashlib
import json
import time
import urllib.request

from cryptography.hazmat.primitives.asymmetric.x25519 import X25519PrivateKey, X25519PublicKey
from cryptography.hazmat.primitives.ciphers.aead import ChaCha20Poly1305
from cryptography.hazmat.primitives.hashes import SHA256
from cryptography.hazmat.primitives.kdf.hkdf import HKDF

BASE, TOKEN = "http://127.0.0.1", "phone-of-the-trial-0123456789"


def ask(path, body=None, **headers):
    request = urllib.request.Request(BASE + path, body and json.dumps(body).encode(), {"Content-Type": "application/json", **headers})
    with urllib.request.urlopen(request, timeout=120) as answer:
        return answer.read()


for _ in range(600):
    try:
        ask("/api/key")
        break
    except OSError:
        time.sleep(1)
server = base64.b64decode(json.loads(ask("/api/key"))["key"])
secret = X25519PrivateKey.generate()
mine = secret.public_key().public_bytes_raw()
key = HKDF(SHA256(), 32, server + mine, b"perecix wifi setup 1").derive(secret.exchange(X25519PublicKey.from_public_bytes(server)))
said = ChaCha20Poly1305(key).encrypt(bytes(12), json.dumps({"action": "hello", "token": TOKEN, "number": 1, "drive_code": "TRYA-1234", "new": True}).encode(), None)
ask("/api/do", {"key": base64.b64encode(mine).decode(), "data": base64.b64encode(said).decode()})
state = json.loads(ask("/api/state", **{"X-Perecix-Mark": hashlib.sha256(b"perecix drive mark " + TOKEN.encode()).hexdigest()}))
machine = state["machine"] or {}
print("the page:", len(ask("/")), "bytes; the disks it offers:", [item["path"] for item in state["disks"]], "images:", state["images"])
print("on the machine:", machine.get("system"), machine.get("version"), json.dumps(machine.get("goes"), ensure_ascii=False))
good = [item["path"] for item in state["disks"]] == ["/dev/sda"] and machine.get("system") in ("ph", "ha")
print("DRIVE-TEST", "OK" if good else "FAILED", flush=True)
