"""The first admin of a home that the boot drive put in the place of a Home Assistant (tools/boot_env.py drive)."""

import http.client
import json
import sys
import time

sys.path.insert(0, "/src")
from boot.sample.rules import MOVE  # noqa: E402

ORIGIN = {"Origin": "http://127.0.0.1"}


def call(method, path, body=None, cookie="", kind="application/json"):
    link = http.client.HTTPConnection("127.0.0.1", 80, timeout=60)
    link.request(method, path, body=json.dumps(body) if isinstance(body, dict) else body,
                 headers={**ORIGIN, "Content-Type": kind, "Cookie": cookie})
    answer = link.getresponse()
    return answer.status, json.loads(answer.read()), answer.getheader("Set-Cookie", "").split(";")[0]


_, _, cookie = call("POST", "/api/setup", {"email": "first@example.com", "password": "a-long-password", "language": "hu"})
time.sleep(5)  # its own controller reports in
home = call("POST", "/api/home-import/waiting", {}, cookie)[1]["home"]
print("the home that waits:", home and (home["name"], home["rooms"]))
target = call("GET", "/api/state", cookie=cookie)[1]["edges"][0]["id"]
for index, device in enumerate(home["devices"] if home else []):
    if "reason" not in device:
        print(device["name"], call("POST", "/api/home-import/device", {"id": home["id"], "index": index, "target": target}, cookie)[:2])
rules = call("POST", "/api/home-import/rules", {"id": home and home["id"]}, cookie)[1]
kept = call("GET", "/api/automations", cookie=cookie)[1]
print("scenes and automations:", sorted(item["name"] for item in kept["scenes"] + kept["automations"]), "left:", rules.get("left"))
time.sleep(5)
devices = {item["name"]: item for item in call("GET", "/api/state", cookie=cookie)[1]["edges"][0]["devices"]}
call("POST", "/api/home-import/end", {"id": home and home["id"]}, cookie)
gone = call("POST", "/api/home-import/waiting", {}, cookie)[1]["home"] is None
good = bool(home) and "sample-key" not in json.dumps(home) and gone and rules.get("left") == [] \
    and sorted(item["name"] for item in kept["scenes"] + kept["automations"]) == sorted(MOVE) and {name: (item["tags"], item["online"]) for name, item in devices.items()} \
    == {"Kitchen switch": (["Kitchen"], True), "Hue bridge": ([], True), "Living room speaker": (["Living room"], True)}
print("PH has the devices of HA, and nothing waits any more:", good, "" if good else (home, devices))
sys.exit(not good)
