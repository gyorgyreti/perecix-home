"""An admin of a new home gives it a Home Assistant's backup, as the web UI does (tools/boot_env.py take)."""

import http.client
import json
import sys
import time

ORIGIN = {"Origin": "http://127.0.0.1"}


def call(method, path, body=None, cookie="", kind="application/json"):
    link = http.client.HTTPConnection("127.0.0.1", 80, timeout=60)
    link.request(method, path, body=json.dumps(body) if isinstance(body, dict) else body,
                 headers={**ORIGIN, "Content-Type": kind, "Cookie": cookie})
    answer = link.getresponse()
    return answer.status, json.loads(answer.read()), answer.getheader("Set-Cookie", "").split(";")[0]


_, _, cookie = call("POST", "/api/setup", {"email": "first@example.com", "password": "a-long-password", "language": "hu"})
time.sleep(5)  # its own controller reports in
with open("/backups/protected.tar", "rb") as file:
    protected = call("POST", "/api/home-import", file.read(), cookie, "application/x-tar")
with open("/backups/open.tar", "rb") as file:
    raw = file.read()
nobody = call("POST", "/api/home-import", raw, "", "application/x-tar")[0]
status, home, _ = call("POST", "/api/home-import", raw, cookie, "application/x-tar")
print("the backup:", status, home["name"], home["rooms"], "keys told to the browser:", "sample-key" in json.dumps(home))
target = call("GET", "/api/state", cookie=cookie)[1]["edges"][0]["id"]
for index, device in enumerate(home["devices"]):
    print(device["name"], call("POST", "/api/home-import/device", {"id": home["id"], "index": index, "target": target}, cookie)[:2])
time.sleep(5)
devices = call("GET", "/api/state", cookie=cookie)[1]["edges"][0]["devices"]
for device in devices:
    print("in the home: %s %s, online: %s" % (device["name"], device.get("tags"), device.get("online")))
good = (protected[0], protected[1].get("code"), nobody) == (400, "encrypted_backup", 401) and "sample-key" not in json.dumps(home) \
    and {device["name"]: device["tags"] for device in devices} \
    == {"Kitchen switch": ["Kitchen"], "Hue bridge": [], "Living room speaker": ["Living room"]}
print("as expected:", good, protected[:2], nobody)
sys.exit(not good)
