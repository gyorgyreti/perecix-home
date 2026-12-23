"""What helps to debug one Shelly (it has no secret we keep: no password support yet)."""


def collect(driver_id, device, link, raw_status):
    status = raw_status or {}
    return {
        "driver": driver_id,
        "app": device.get("app"),
        "ip": device.get("ip"),
        "available": bool(link and link.available),
        "wifi": status.get("wifi"),
        "sys": {key: (status.get("sys") or {}).get(key) for key in ("uptime", "available_updates")},
        "components": sorted(key for key in status if ":" in key),
    }
