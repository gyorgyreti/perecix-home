"""What helps to debug one Bluetooth proxy, without its API key."""


def collect(driver_id, device, link):
    state = link.state() if link is not None and hasattr(link, "state") else {}
    return {
        "driver": driver_id,
        "address": device.get("address"),
        "ip": device.get("ip"),
        "encrypted": bool(device.get("key")),
        "connected": state.get("connected"),
        "error": state.get("error"),
        "proxy": state.get("info"),
        "free": state.get("free"),
        "limit": state.get("limit"),
        "heard": [{"address": item["address"], "name": item.get("local_name"), "rssi": item.get("rssi")}
                  for item in (link.heard() if link is not None and hasattr(link, "heard") else [])][:50],
    }
