"""What helps to debug one swing. A mamaRoo 4 has no secret (no key, no pairing), so nothing is hidden."""


def collect(driver_id, device, link, raw_report, known):
    return {
        "driver": driver_id,
        "address": device.get("address"),
        "available": bool(link and link.available),
        "last_report": dict(raw_report) if raw_report else None,
        "unknown_message": getattr(link, "unknown", None),  # the newest 0x44 message (not known yet)
        "known": dict(known or {}),
    }
