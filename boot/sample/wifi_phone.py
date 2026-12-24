"""The phone of the Wi-Fi trial (wifi.sh): finds the machine's own Wi-Fi, gives a wrong password first, then the right one."""

import base64
import json
import re
import socket
import struct
import subprocess
import sys
import time
import urllib.request

from cryptography.hazmat.primitives.asymmetric.x25519 import X25519PrivateKey, X25519PublicKey
from cryptography.hazmat.primitives.ciphers.aead import ChaCha20Poly1305
from cryptography.hazmat.primitives.hashes import SHA256
from cryptography.hazmat.primitives.kdf.hkdf import HKDF


def run(*command):
    return subprocess.run(command, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True).stdout


def seal(message, server):  # as boot/wifi/page/seal.ts
    secret = X25519PrivateKey.generate()
    mine = secret.public_key().public_bytes_raw()
    key = HKDF(SHA256(), 32, server + mine, b"perecix wifi setup 1").derive(secret.exchange(X25519PublicKey.from_public_bytes(server)))
    data = ChaCha20Poly1305(key).encrypt(bytes(12), json.dumps(message).encode(), None)
    return {"key": base64.b64encode(mine).decode(), "data": base64.b64encode(data).decode()}


def join_setup_network(limit=120):
    until = time.monotonic() + limit
    while time.monotonic() < until:
        run("ip", "link", "set", "wlan2", "up")
        seen = run("iw", "dev", "wlan2", "scan")
        name = re.search(r"SSID: (Perecix-[0-9A-F]{4})", seen)
        if name:
            run("iw", "dev", "wlan2", "connect", name[1])
            for _ in range(20):
                time.sleep(1)
                if "Connected to" in run("iw", "dev", "wlan2", "link"):
                    run("ip", "addr", "replace", "10.42.0.77/24", "dev", "wlan2")
                    return name[1]
        time.sleep(2)
    sys.exit("the setup Wi-Fi was not found\n" + seen[:800] + run("iw", "dev") + run("iw", "reg", "get") + run("rfkill"))


def name_leads_to_the_page():
    """The address that the setup network's name server gives for any name."""
    question = struct.pack(">6H", 7, 0x100, 1, 0, 0, 0) + b"\7example\3com\0" + struct.pack(">2H", 1, 1)
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as link:
        link.settimeout(10)
        link.sendto(question, ("10.42.0.1", 53))
        return socket.inet_ntoa(link.recv(512)[-4:])


for password in ("wrong-password", "right-password"):
    print("the phone is on", join_setup_network(), flush=True)
    for _attempt in range(20):
        try:
            with urllib.request.urlopen("http://10.42.0.1/api/state", timeout=10) as answer:
                state = json.load(answer)
            break
        except OSError:
            time.sleep(1)
    else:
        sys.exit("the page did not answer")
    print("it sees", [network["ssid"] for network in state["networks"]], "said:", state.get("error"), "names lead to", name_leads_to_the_page(), flush=True)
    request = urllib.request.Request("http://10.42.0.1/api/join", json.dumps(seal(
        {"ssid": "Home", "password": password, "country": "HU", "hidden": False}, base64.b64decode(state["key"]))).encode(),
        {"Content-Type": "application/json"})
    with urllib.request.urlopen(request, timeout=10) as answer:
        print("the choice was sent:", answer.status, flush=True)
    time.sleep(5)
    run("iw", "dev", "wlan2", "disconnect")
sys.exit(0)
