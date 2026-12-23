"""What helps to debug one GoodWe inverter: its link, its last readings and settings, the blocks it lacks, the
failure streak. A GoodWe inverter has no secret on the local network (no password)."""


def collect(driver_id: str, device: dict, link: object, inverter) -> dict:
    found = {
        "driver": driver_id,
        "address": device.get("address"),
        "model": device.get("product") or device.get("model"),
        "transport": "Modbus TCP" if getattr(link, "tcp", False) else "UDP 8899",
        "available": bool(link and getattr(link, "available", False)),
    }
    if inverter is not None:
        found.update({
            "readings": dict(inverter.readings),
            "settings": dict(inverter.settings),
            "missing_blocks": sorted(inverter.absent),
            "failures_in_a_row": inverter.failures,
            "problem": inverter.problem,
            "eco_mode_v2": inverter.eco_v2,
        })
    return found
