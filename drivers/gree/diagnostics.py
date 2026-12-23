"""What a Gree unit's diagnostics report holds: never its key."""


def collect(driver_id, device, link, raw):
    return {"driver": driver_id, "address": device.get("address"), "ip": device.get("ip"),
            "encryption": "gcm" if device.get("gcm") else "ecb", "paired": bool(device.get("key")),
            "available": bool(link and link.available), "columns": dict(raw or {})}
