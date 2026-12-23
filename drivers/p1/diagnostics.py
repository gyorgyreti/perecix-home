"""What helps to debug one P1 meter, without a secret (the decryption key is never added)."""

from drivers.p1 import protocol


def collect(driver_id: str, device: dict, link: object, found: dict, when: float | None) -> dict:
    return {
        "driver": driver_id,
        "address": device.get("address"),
        "model": device.get("product") or device.get("model"),
        "available": bool(link and getattr(link, "available", False)),
        "serial_speed": getattr(link, "line", None),
        "variant": found.get("version"),
        "identification": found.get("header"),
        "meter": protocol.identity(found),
        "last_telegram_at": when,
        "readings": {key: value for key, value in sorted(found.items()) if key not in ("header", "version")},
    }
