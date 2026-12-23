"""What a Midea unit's diagnostics report holds: never its token or key."""


def collect(driver_id, device, link, state, caps):
    from drivers.midea import protocol
    parsed = protocol.read_key(device.get("key"))
    return {"driver": driver_id, "address": device.get("address"), "ip": device.get("ip"),
            "protocol": parsed[0] if parsed else None, "kind": parsed[1] if parsed else None,
            "paired": bool(parsed), "available": bool(link and getattr(link, "available", False)),
            "capabilities": dict(caps or {}), "state": dict(state or {})}
