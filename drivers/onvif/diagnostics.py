"""What helps to debug one ONVIF camera, without its account (the user name and password never appear here)."""


def collect(driver_id, device, link, description, events, pictures):
    description = description or {}
    return {
        "driver": driver_id,
        "ip": device.get("ip"),
        "available": bool(link and link.available),
        "clock_offset_seconds": round(link.offset.total_seconds(), 1) if link is not None and hasattr(link, "offset") else None,
        "info": {key: value for key, value in (description.get("info") or {}).items() if key != "serial"},
        "services": sorted(description.get("services") or []),
        "profiles": {role: {key: (description.get(role) or {}).get(key) for key in ("token", "encoding", "width", "height", "fps")}
                     for role in ("main", "sub") if description.get(role)},
        "snapshot_known": bool(description.get("snapshot")),
        "ptz": {"auxiliary": (description.get("ptz") or {}).get("aux"), "home": (description.get("ptz") or {}).get("home")}
        if description.get("ptz") else None,
        "events_offered": description.get("events"),
        "events": {key: (events or {}).get(key) for key in ("event", "count", "at")} if events else None,
        "pull_point": bool((events or {}).get("pull")),
        "event_pictures": len(pictures or []),
    }
