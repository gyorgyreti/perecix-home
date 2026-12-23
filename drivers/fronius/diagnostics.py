"""What helps to debug one Fronius system: the parts found, their last readings, the Modbus models per inverter and
when each source was read. A Fronius system has no secret (the Solar API and Modbus TCP have no password)."""


def collect(driver_id: str, device: dict, link: object, system) -> dict:
    found = {
        "driver": driver_id,
        "address": device.get("address"),
        "model": device.get("product") or device.get("model"),
        "available": bool(link and getattr(link, "available", False)),
        "https": bool(getattr(link, "secure", False)),
    }
    if system is not None:
        found.update({
            "parts": {name: readings for name, readings in system.parts.items()},
            "inverters": {str(number): readings for number, readings in system.inverters.items()},
            "inverter_info": [{key: value for key, value in info.items() if key != "unique_id"} for info in system.infos],
            "missing": sorted(system.absent),
            "sunspec_models": {str(unit): sorted(places) for unit, places in system.places.items()},
        })
    return found
