"""What helps to debug one Tapo or Kasa device, without its account (the TP-Link ID is never in it)."""


def collect(driver_id, device, link, view, components):
    view = view or {}
    return {
        "driver": driver_id,
        "ip": device.get("ip"),
        "account_given": bool(device.get("key")),
        "available": bool(link and link.available),
        "family": getattr(link, "family", None) or view.get("family"),
        "transport": getattr(link, "transport", None),
        "model": view.get("model"),
        "kind": view.get("kind"),
        "firmware": view.get("firmware"),
        "hardware": view.get("hardware"),
        "rssi": view.get("rssi"),
        "cloud": view.get("cloud"),
        "sockets": len(view.get("outlets") or []),
        "components": sorted((components or (0, {}))[1]),
    }
