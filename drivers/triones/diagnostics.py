"""What helps to debug one strip. A Triones strip has no secret (no key, no pairing), so nothing is hidden."""


def collect(driver_id, model_name, device, link, raw_status, known):
    return {
        "driver": driver_id,
        "model": model_name,
        "address": device.get("address"),
        "available": bool(link and link.available),
        "last_status": None if raw_status is None else {
            key: list(value) if isinstance(value, tuple) else value for key, value in raw_status.items()},
        "known": dict(known or {}),
    }
