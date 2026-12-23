"""What helps to debug one Hue Bridge: its lights' kinds and states, how many of each resource it has; never the
application key, never a MAC address."""


def collect(driver_id, device, link):
    lights = list((getattr(link, "lights", None) or {}).values())
    return {
        "driver": driver_id,
        "ip": device.get("ip"),
        "available": bool(link and link.available),
        "error": getattr(link, "error", None),
        "lights": [{"id_v1": light.get("id_v1"), "archetype": (light.get("metadata") or {}).get("archetype"),
                    "parts": sorted(part for part in ("dimming", "color", "color_temperature") if light.get(part)),
                    "on": (light.get("on") or {}).get("on")} for light in lights],
        "resources": dict(sorted(_count(getattr(link, "resources", None) or {}).items())),
        "devices": sorted({(item.get("product_data") or {}).get("model_id") or "?" for item in
                           (getattr(link, "devices", None) or {}).values()}),
    }


def _count(resources):
    counts = {}
    for item in resources.values():
        counts[item.get("type") or "?"] = counts.get(item.get("type") or "?", 0) + 1
    return counts
