"""What helps to debug one Huawei inverter: its link, its last readings and settings, the parts it lacks, the
failure streak and whether it wants a login. The account is never added, nor the serial
numbers (the inverter's, its packs', its optimizers') or the optimizers' names."""

PRIVATE = {"serial_number", "pn"}


def collect(driver_id: str, device: dict, link: object, system) -> dict:
    found = {
        "driver": driver_id,
        "address": device.get("address"),
        "model": device.get("product") or device.get("model"),
        "connected": bool(link and getattr(link, "available", False)),
        "account_given": bool(device.get("key")),
    }
    if system is not None:
        found.update({
            "readings": {key: value for key, value in system.readings.items()
                         if key not in PRIVATE and not key.endswith("_serial")},
            "optimizers": {address: {key: value for key, value in item.items() if key not in ("serial", "alias")}
                           for address, item in system.optimizers.items()},
            "optimizer_login_refused": system.optimizer_login is not None,
            "settings": dict(system.settings),
            "missing_parts": sorted(system.absent),
            "failures_in_a_row": system.failures,
            "problem": system.problem,
            "login": "not needed" if system.login == "none" else "refused" if system.login == "refused"
            else "unknown" if system.login is None else "logged in",
        })
    return found
