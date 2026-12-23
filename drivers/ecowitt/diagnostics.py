"""What helps to debug one Ecowitt gateway (it has no secret: the local API needs none)."""


def collect(driver_id, device, link, raw_live, units):
    live = raw_live or {}
    return {
        "driver": driver_id,
        "ip": device.get("ip"),
        "firmware": device.get("firmware"),
        "available": bool(link and link.available),
        "units": units,
        "lists": sorted(key for key, value in live.items() if isinstance(value, list)),
        "common_ids": sorted(str(item.get("id")) for item in live.get("common_list") or [] if isinstance(item, dict)),
        "rain_ids": sorted(str(item.get("id")) for item in live.get("rain") or [] if isinstance(item, dict)),
    }
