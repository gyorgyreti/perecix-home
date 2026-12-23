"""What helps to debug one tag. A tag has no secret (no key, no pairing), so nothing is hidden."""


def collect(driver_id, device, link, fields, events):
    return {
        "driver": driver_id,
        "address": device.get("address"),
        "available": bool(link and link.available),
        "last_status": dict(fields) if fields else None,
        "last_error": getattr(link, "last_error", None),
        "services": list(getattr(link, "services", None) or []),  # what the tag offers (FFE0, 1802, 1803, 180F)
        "button": dict(events or {}),
        "button_characteristics": list(getattr(link, "button", None) or []),
    }
