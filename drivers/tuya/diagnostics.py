"""What helps to debug one Tuya device. The local key is a secret: it never appears here."""

SECRET_FIELDS = ("key", "local_key", "access_secret", "secret")


def collect(driver_id, model_name, device, link, raw_dps):
    return {
        "driver": driver_id,
        "model": model_name,
        "product": device.get("product"),
        "version": device.get("version"),
        "ip": device.get("ip"),
        "key_known": bool(device.get("key")),
        "available": bool(link and link.available),
        "category": device.get("category"),
        # Reached on the home network, or through the kept Tuya cloud account (a sleeping sensor).
        "through_cloud": bool(getattr(link, "through_cloud", False)),
        "dps": dict(raw_dps) if raw_dps is not None else None,
        # A cloud-read sensor: the codes the cloud has for its DPs, and the last entries of its cloud log (its "Record").
        "cloud_codes": _cloud(link, "_codes", device),
        "cloud_log": _cloud(link, "log_seen", device),
    }


def _cloud(link, field, device):
    cloud = getattr(link, "cloud", None)
    found = getattr(cloud, field, None) if cloud is not None else None
    return found.get(getattr(link, "address", None) or device.get("address")) if isinstance(found, dict) else None


def redact(value):
    """A copy with every secret field replaced (for records that go into a report)."""
    if isinstance(value, dict):
        return {key: "***" if key in SECRET_FIELDS else redact(item) for key, item in value.items()}
    if isinstance(value, list):
        return [redact(item) for item in value]
    return value
