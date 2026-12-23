"""What helps to debug one TV. The controller's certificate and key are secrets: they never appear here."""


def collect(driver_id, device, link, told):
    return {
        "driver": driver_id,
        "ip": device.get("ip"),
        "paired": bool(device.get("key")),
        "available": bool(link and link.available),
        "link_error": getattr(link, "error", None),
        "told": dict(told) if told else None,
    }
