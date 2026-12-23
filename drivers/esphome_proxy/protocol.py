"""ESPHome Bluetooth proxy: what is the proxy's own (no network here). The ESPHome native API itself (frames,
Noise, the messages) is drivers/_core/ble_proxy.py, shared with the Bluetooth drivers that go through a proxy."""

import re

from drivers._core.ble_proxy import PORT

SERVICE = "_esphomelib._tcp.local"
HOST = re.compile(r"[A-Za-z0-9][A-Za-z0-9.\-]{0,120}")


def split_address(text):
    """"host" or "host:port" (the API port, 6053 by default) -> (host, port); ValueError for anything else."""
    text = (text or "").strip()
    host, _, port = text.rpartition(":") if text.count(":") == 1 else (text, "", "")
    if not HOST.fullmatch(host or ""):
        raise ValueError("not a host: %r" % (text,))
    if port and not (port.isdigit() and 0 < int(port) < 65536):
        raise ValueError("not a port: %r" % (port,))
    return host, int(port) if port else PORT


def from_mdns(records):
    """The mDNS answers of one machine -> its ESPHome devices [{"name", "friendly_name", "mac", "ip", "port",
    "encrypted"}] (whether one is a Bluetooth proxy only its API tells: checked when it is added)."""
    instances, ports, txts, ip = set(), {}, {}, None
    for host, name, kind, value in records:
        ip = ip or host
        if kind == "PTR" and name == SERVICE:
            instances.add(value)
        elif kind == "SRV" and name.endswith("." + SERVICE):
            ports[name] = value[0]
            instances.add(name)
        elif kind == "TXT" and name.endswith("." + SERVICE) and isinstance(value, dict):
            txts.setdefault(name, {}).update(value)
            instances.add(name)
    found = []
    for instance in sorted(instances):
        txt = txts.get(instance, {})
        mac = re.sub(r"[^0-9a-f]", "", str(txt.get("mac") or "").lower())
        found.append({"name": instance[:-len("." + SERVICE)], "friendly_name": txt.get("friendly_name") or None,
                      "mac": mac if len(mac) == 12 else None, "ip": ip, "port": ports.get(instance, PORT),
                      "encrypted": bool(txt.get("api_encryption"))})
    return found


def readings(state, encrypted):
    """The link's state -> the values models.json's capabilities read ("driver": {"read": name})."""
    info = state.get("info") or {}
    return {"free": state.get("free"), "limit": state.get("limit"), "heard": state.get("heard"),
            "esphome_version": info.get("esphome_version"), "model": info.get("model"), "encrypted": encrypted}
