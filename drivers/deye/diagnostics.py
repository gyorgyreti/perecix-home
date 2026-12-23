"""What helps to debug one Deye inverter: its link, its last readings and settings, the failure streak, whether the
logger's serial number is known. The serial numbers themselves are not added."""

PRIVATE = {"serial_number"}


def collect(driver_id: str, device: dict, link: object, system) -> dict:
    found = {
        "driver": driver_id,
        "address": (device.get("address") or "").partition("#")[0],
        "model": device.get("product") or device.get("model"),
        "connected": bool(link and getattr(link, "available", False)),
        "logger_serial_known": bool(getattr(link, "serial", None) or str(device.get("key") or "").isdigit()),
    }
    if system is not None:
        found.update({
            "device_type": "0x%04X" % system.device_type if isinstance(system.device_type, int) else None,
            "readings": {key: value for key, value in system.readings.items() if key not in PRIVATE},
            "settings": dict(system.settings),
            "failures_in_a_row": system.failures,
            "problem": system.problem,
        })
    return found
