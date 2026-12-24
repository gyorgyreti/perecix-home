"""Invented devices on the test network, for Home Assistant to find: the drivers' own mocks (drivers/<id>/mock.py),
reachable from another container on the ports the real devices use. Runs in a container (tools/boot_env.py).

    python devices.py shelly|hue|cast
"""

import json
import socket
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

HOST = "0.0.0.0"
SHELLY_MORE = {
    "Shelly.GetComponents": {"components": [], "cfg_rev": 1, "offset": 0, "total": 0}, "Script.List": {"scripts": []},
    "Shelly.ListMethods": {"methods": ["Shelly.GetStatus", "Shelly.GetConfig", "Shelly.GetComponents", "Script.List",
                                       "Switch.Set"]}, "BLE.GetConfig": {"enable": False, "rpc": {"enable": False}}}


def pump(source, target):
    try:
        while data := source.recv(65536):
            target.sendall(data)
    except OSError:
        pass
    finally:
        for sock in (source, target):
            try:
                sock.shutdown(socket.SHUT_RDWR)
            except OSError:
                pass


def forward(port, choose):
    """Passes every link on `port` to the mock's own local port; `choose` gets the link's first bytes."""
    server = socket.create_server((HOST, port))
    print("listening on", port, flush=True)

    def serve(link):
        first = link.recv(65536, socket.MSG_PEEK)
        inner = socket.create_connection(("127.0.0.1", choose(first)))
        threading.Thread(target=pump, args=(inner, link), daemon=True).start()
        pump(link, inner)

    while True:
        threading.Thread(target=serve, args=(server.accept()[0],), daemon=True).start()


def complete_hue(resources):
    """What a real bridge sends too, and Home Assistant's library insists on; our driver has no use for it."""
    for number, item in enumerate(list(resources.values())):
        if item["type"] in ("entertainment_configuration", "behavior_instance"):
            del resources[item["id"]]
        elif item["type"] == "device":
            item["product_data"] = {"certified": True, "manufacturer_name": "Signify Netherlands B.V.", "model_id": "LCT015",
                                    "product_archetype": "sultan_bulb", "product_name": "Hue", "software_version": "1.0.0",
                                    **item.get("product_data", {})}
        elif item["type"] == "zigbee_connectivity":
            item.setdefault("mac_address", "00:17:88:01:00:00:00:%02x" % number)
        elif item["type"] == "light":
            item.setdefault("dynamics", {"status": "none", "status_values": ["none"], "speed": 0.0, "speed_valid": False})


def cast_information(cast_id):
    """The speaker's name and id over HTTP, which Home Assistant asks first."""
    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            body = json.dumps({"name": "Kitchen", "device_info": {
                "ssdp_udn": cast_id, "manufacturer": "Google Inc.", "model_name": "Google Nest Mini",
                "capabilities": {"audio_supported": True, "display_supported": False, "multizone_supported": False}}}).encode()
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
    ThreadingHTTPServer((HOST, 8008), Handler).serve_forever()


def main():
    kind = sys.argv[1]
    if kind == "shelly":
        from drivers.shelly.mock import MockShelly
        mock = MockShelly(kind=sys.argv[2] if len(sys.argv) > 2 else "PlusPlugS")
        mock.device.config.setdefault("sys", {"device": {"name": None, "mac": mock.device.device_info["mac"]}, "sleep": None,
                                              "cfg_rev": 1, "location": {"tz": "Europe/Budapest"}})
        mock.device.config.setdefault("wifi", {"sta": {"ssid": "sample", "enable": True}, "ap": {"enable": False}})
        for key in mock.device.status:
            mock.device.config.setdefault(key, {"id": 0, "name": None} if ":" in key else {})
        answer = mock.device.respond

        def respond(request):
            if request[:2] == ("rpc", "shelly"):  # a real device's /shelly: its Shelly.GetDeviceInfo, bare
                return 200, answer(("rpc", "Shelly.GetDeviceInfo", {}))[1]["result"]
            if request[1] in SHELLY_MORE:  # what our driver never asks
                return 200, {"id": 1, "result": SHELLY_MORE[request[1]]}
            told = answer(request)
            if request[1] == "Switch.Set":  # a real device tells its subscribers at once; Home Assistant asks only once a minute
                threading.Timer(0.2, lambda: mock.notify("NotifyStatus", {"ts": time.time(), "switch:0": dict(mock.status["switch:0"])})).start()
            return told
        mock.device.respond = respond
        push = int(mock.start_push().rsplit(":", 1)[1])
        forward(80, lambda first: push if b"upgrade: websocket" in first.lower() else mock.port)
    elif kind == "hue":
        from drivers.hue.mock import MockHueBridge
        mock = MockHueBridge(username="sample-key")
        complete_hue(mock.device.resources)
        forward(443, lambda first: mock.port)
    elif kind == "cast":
        from drivers.cast.mock import MockCast
        mock = MockCast()
        mock.device.cast_id = "aaaaaaaa000040008000000000000001"  # as in home.py: the home knows it already
        threading.Thread(target=cast_information, args=(mock.device.cast_id,), daemon=True).start()
        forward(8009, lambda first: mock.port)


main()
