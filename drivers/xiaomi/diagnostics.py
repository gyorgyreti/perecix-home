"""What helps to debug one Xiaomi camera, without any secret: no account, token, key or the camera's id."""


def collect(driver_id, device, info, values, sessions, firmware=None):
    info = info or {}
    return {
        "driver": driver_id,
        "address": device.get("address"),
        "model": info.get("model"),
        "firmware": firmware,
        "region": info.get("region"),
        "found_in_account": bool(info),
        "properties_read": len((values or {}).get("values") or {}),
        "properties_local": (values or {}).get("local"),
        "video_sessions": {str(lens): transport for lens, transport in (sessions or {}).items()},
    }
