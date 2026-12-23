"""What helps to debug one Cast device (it has no secret: the Cast protocol needs none)."""


def collect(driver_id, device, link):
    state = getattr(link, "state", None) or {}
    receiver, media = state.get("receiver") or {}, state.get("media") or {}
    return {
        "driver": driver_id,
        "ip": device.get("ip"),
        "model": device.get("model") or device.get("product"),
        "class": device.get("class"),
        "available": bool(link and link.available),
        "error": getattr(link, "error", None),
        "app_id": receiver.get("app_id"),
        "standby": receiver.get("standby"),
        "playback": media.get("playback"),
        "supported": media.get("supported"),
        "members": len(state.get("members") or []),
    }
