"""Huawei EMMA energy manager and SCharger EV charger: their register maps (same Modbus TCP and the same register
rows as the SUN2000's: (reading id, register, kind, scale, English label)).

The EMMA (EMMA-A01/A02) answers on unit 0 of its own address; the inverters and chargers it found answer behind it on
their own unit ids, which its device list (Modbus "read device identification", objects from 0x88) tells. An
SCharger (FusionCharge AC) answers on its unit id (behind an EMMA, or on its own address: unit 1); its charging
connector (Huawei's "SmartAcGun") on the next unit id.

Protocol knowledge from Huawei's "EMMA Modbus Interface Definitions" and "SCharger Modbus Interface Definitions" as
the huawei-solar library reads them (read, not copied).
"""

import struct

EMMA_UNIT = 0
CHARGER_UNIT = 1         # a charger on its own address; behind an EMMA its unit id is in the address
EMMA_PREFIX, CHARGER_PREFIX = "EMMA", "FusionCharge"

# ---- the EMMA -------------------------------------------------------------------------------------------------------

EMMA_INFO = (
    ("model_name", 30000, "str15", 1, "Model"),
    ("software_version", 30035, "str15", 1, "Software version"),
    ("emma_model", 30222, "str20", 1, "Product model"),
)
EMMA_VALUES = (
    ("inverter_absorbed_total", 30302, "u64", 100, "Inverters' absorbed energy in total"),
    ("battery_day_charge", 30306, "u32", 100, "Battery charged today"),
    ("battery_total_charge", 30308, "u64", 100, "Battery charged in total"),
    ("battery_day_discharge", 30312, "u32", 100, "Battery discharged today"),
    ("battery_total_discharge", 30314, "u64", 100, "Battery discharged in total"),
    ("ess_chargeable_energy", 30318, "u32", 1000, "Battery energy to full"),
    ("ess_dischargeable_energy", 30320, "u32", 1000, "Battery energy available"),
    ("rated_ess_capacity", 30322, "u32", 1000, "Battery rated capacity"),
    ("consumption_today", 30324, "u32", 100, "Consumption today"),
    ("consumption_total", 30326, "u64", 100, "Consumption in total"),
    ("feed_in_today", 30330, "u32", 100, "Fed to the grid today"),
    ("feed_in_total", 30332, "u64", 100, "Fed to the grid in total"),
    ("supply_today", 30336, "u32", 100, "Taken from the grid today"),
    ("supply_total", 30338, "u64", 100, "Taken from the grid in total"),
    ("inverter_yield_today", 30342, "u32", 100, "Inverters' yield today"),
    ("inverter_yield_total", 30344, "u32", 100, "Inverters' yield in total"),
    ("pv_yield_today", 30346, "u32", 100, "PV yield today"),
    ("pv_yield_total", 30348, "u64", 100, "PV yield in total"),
    ("pv_power", 30354, "u32", 1, "PV power"),
    ("load_power", 30356, "u32", 1, "House consumption"),
    ("feed_in_power", 30358, "i32", 1, "Grid power (+ export, − import)"),
    ("battery_power", 30360, "i32", 1, "Battery power (+ charge, − discharge)"),
    ("inverter_rated_power", 30362, "u32", 1, "Inverters' rated power"),
    ("inverter_power", 30364, "i32", 1, "Inverters' active power"),
    ("battery_soc", 30368, "u16", 100, "Battery state of charge"),
    ("ess_chargeable_capacity", 30369, "u32", 1000, "Battery capacity to full"),
    ("ess_dischargeable_capacity", 30371, "u32", 1000, "Battery capacity available"),
    ("backup_soc", 30373, "u16", 100, "Back-up state of charge"),
    ("pv_yield_month", 30380, "u32", 100, "PV yield this month"),
    ("consumption_month", 30382, "u32", 100, "Consumption this month"),
    ("feed_in_month", 30384, "u32", 100, "Fed to the grid this month"),
    ("pv_yield_year", 30386, "u32", 100, "PV yield this year"),
    ("consumption_year", 30388, "u32", 100, "Consumption this year"),
    ("feed_in_year", 30390, "u32", 100, "Fed to the grid this year"),
    ("supply_month", 30394, "u32", 100, "Taken from the grid this month"),
    ("supply_year", 30396, "u32", 100, "Taken from the grid this year"),
    ("backup_time_threshold", 30406, "u16", 1, "Back-up time warning threshold"),
    ("battery_month_charge", 30407, "u32", 100, "Battery charged this month"),
    ("battery_month_discharge", 30409, "u32", 100, "Battery discharged this month"),
)
EMMA_PLANT = (   # read with the settings (they change seldom)
    ("peak_soc_min", 30700, "u16", 100, "Lowest peak-shaving reserve"),
    ("peak_soc_max", 30701, "u16", 100, "Highest peak-shaving reserve"),
    ("battery_product", 30706, "u16", 1, "Battery product"),
    ("inverters_found", 30801, "u16", 1, "Inverters found"),
    ("chargers_found", 30804, "u16", 1, "Chargers found"),
    ("emma_time", 31003, "ts", 1, "EMMA time"),
)


def meter_table(prefix: str, start: int, volts: int, amps: int) -> tuple:
    """The built-in (31639, V/100, A/10) or the external (31895, V/10, A/100) energy meter."""
    rows = [("%s_voltage_%s" % (prefix, phase), start + 2 * n, "u32", volts, "Voltage L%d" % (n + 1))
            for n, phase in enumerate("abc")]
    rows += [("%s_line_voltage_%s" % (prefix, pair), start + 6 + 2 * n, "u32", volts, "Line voltage %s" % pair.upper())
             for n, pair in enumerate(("ab", "bc", "ca"))]
    rows += [("%s_current_%s" % (prefix, phase), start + 12 + 2 * n, "i32", amps, "Current L%d" % (n + 1))
             for n, phase in enumerate("abc")]
    rows += [("%s_power" % prefix, start + 18, "i32", 1, "Active power (+ export)"),
             ("%s_power_factor" % prefix, start + 22, "i32", 1000, "Power factor"),
             ("%s_apparent_power" % prefix, start + 24, "i32", 1, "Apparent power")]
    rows += [("%s_power_%s" % (prefix, phase), start + 26 + 2 * n, "i32", 1, "Active power L%d" % (n + 1))
             for n, phase in enumerate("abc")]
    rows += [("%s_energy" % prefix, start + 32, "i64", 100, "Active energy (net)"),
             ("%s_exported" % prefix, start + 40, "i64", 100, "Exported energy"),
             ("%s_imported" % prefix, start + 48, "i64", 100, "Imported energy")]
    return tuple(rows)


EMMA_METER = meter_table("meter", 31639, 100, 10)
EMMA_EXTERNAL = meter_table("external", 31895, 10, 100)

EMMA_SETTINGS = (
    ("ess_control_mode", 40000, "i16", 1, "Battery working mode"),
    ("excess_pv_use", 40001, "u16", 1, "Excess PV energy in time-of-use"),
    ("tou_grid_charge_power", 40002, "u32", 1, "Grid charging power in time-of-use"),
    ("active_power_control_mode", 40100, "u16", 1, "Export control"),
    ("limitation_mode", 40101, "u16", 1, "Export limit measured"),
    ("max_feed_grid_power", 40107, "i32", 1, "Export limit (W)"),
    ("max_feed_grid_power_percent", 40109, "u16", 10, "Export limit (%)"),
    ("phase_balance", 40110, "u16", 1, "Three-phase imbalance control"),
)
EMMA_CAPACITY = (
    ("capacity_control_mode", 40200, "u16", 1, "Peak shaving"),
    ("peak_shaving_soc", 40201, "u16", 10, "Peak-shaving reserve"),
)
EMMA_TOU_START = 40004       # the LUNA2000 time-of-use form (protocol.parse_tou / tou_words), 43 registers
EMMA_PEAK_START = 40202      # the capacity-control (peak) periods' form (protocol.parse_peak / peak_words), 64

EMMA_ENUMS = {
    "ess_control_mode": {2: "max_self_consumption", 4: "fully_fed_to_grid", 5: "time_of_use", 6: "third_party"},
    "excess_pv_use": {0: "fed_to_grid", 1: "charge"},
    "active_power_control_mode": {0: "unlimited", 1: "di_scheduling", 5: "zero_export", 6: "limited_w",
                                  7: "limited_percent"},
    "limitation_mode": {0: "total", 1: "per_phase"},
    "capacity_control_mode": {0: "disabled", 1: "active_power", 2: "apparent_power"},
    "battery_product": {0: "none", 1: "lg_resu", 2: "luna2000"},
}

# ---- the SCharger -------------------------------------------------------------------------------------------------

CHARGER_INFO = (
    ("model_name", 30000, "str15", 1, "Model"),
    ("software_version", 30031, "str16", 1, "Software version"),
    ("hardware_version", 30058, "str16", 1, "Hardware version"),
    ("rated_power", 30076, "u32", 10, "Rated power"),
    ("charger_model", 30078, "str14", 1, "Product model"),
    ("connectors", 30092, "u32", 1, "Connectors"),
)
CHARGER_VALUES = (
    ("voltage_a", 30500, "u32", 10, "Voltage L1"),
    ("voltage_b", 30502, "u32", 10, "Voltage L2"),
    ("voltage_c", 30504, "u32", 10, "Voltage L3"),
    ("energy_total", 30506, "u32", 1000, "Charged in total"),
    ("temperature", 30508, "i32", 10, "Temperature"),
    ("min_charging_power", 30510, "u32", 10, "Lowest charging power"),
    ("max_charging_power", 30512, "u32", 10, "Highest charging power"),
    ("wifi_signal", 30514, "i32", 1, "Wi-Fi signal"),
    ("wait_reason", 30516, "u32", 1, "Waiting for"),
    ("meter_connected", 30518, "u32", 1, "Meter"),
)
CHARGER_SETTINGS = (
    ("dynamic_power_threshold", 40000, "u32", 10, "Dynamic power limit"),
    ("orderly_charging_power", 40002, "u32", 10, "Orderly charging power"),
    ("indicator", 40038, "u32", 1, "Indicator light"),
    ("max_fixed_power", 40054, "u32", 10, "Highest fixed power"),
    ("random_delay", 40200, "u32", 1, "Random delay before charging"),
)
CONNECTOR_VALUES = (
    ("gun_rated_power", 31004, "u32", 10, "Rated power"),
    ("gun_status", 31006, "u32", 1, "Status"),
    ("gun_relay", 31008, "u32", 1, "Output relay"),
    ("gun_temperature", 31010, "i32", 10, "Temperature"),
    ("gun_voltage_a", 31012, "u32", 10, "Voltage L1"),
    ("gun_voltage_b", 31014, "u32", 10, "Voltage L2"),
    ("gun_voltage_c", 31016, "u32", 10, "Voltage L3"),
    ("gun_current_a", 31018, "u32", 10, "Current L1"),
    ("gun_current_b", 31020, "u32", 10, "Current L2"),
    ("gun_current_c", 31022, "u32", 10, "Current L3"),
    ("gun_power", 31024, "u32", 10, "Charging power"),
    ("gun_energy", 31026, "u32", 1000, "Charged in total"),
    ("gun_lock", 31030, "u32", 1, "Cable lock"),
    ("cable_max_current", 31032, "u32", 1, "Cable's highest current"),
    ("gun_mode_reported", 31034, "u32", 1, "Charging mode now"),
    ("departure", 31036, "ts", 1, "Planned departure"),
    ("target_energy", 31038, "u32", 10, "Energy to charge"),
    ("charging_method", 31040, "u32", 1, "Charging method"),
)
CONNECTOR_SETTINGS = (
    ("gun_work_mode", 41000, "u32", 1, "Charging mode"),
    ("gun_max_current", 41002, "u32", 10, "Highest charging current"),
    ("three_phase", 41004, "u32", 1, "Three-phase charging"),
    ("lock_mode", 41006, "u32", 1, "Cable lock mode"),
    ("max_grid_power", 41008, "u32", 10, "Highest power from the grid"),
    ("surplus_start", 41010, "u32", 10, "Surplus PV to start charging"),
    ("dynamic_power_control", 41020, "u32", 1, "Dynamic power control"),
)

CHARGER_ENUMS = {
    "wait_reason": {0: "nothing", 1: "ev", 2: "household_power", 3: "green_power", 4: "phase_switching"},
    "meter_connected": {0: "disconnected", 1: "connected"},
    "indicator": {0: "standby", 1: "authentication", 2: "scheduled", 3: "charging", 4: "completed",
                  5: "green_charging", 6: "fault", 7: "upgrading"},
    "gun_status": {0: "standby", 1: "plugged_in", 2: "scheduled", 3: "charging", 4: "ended", 5: "fault",
                   6: "orderly_waiting", 7: "upgrading", 8: "starting", 9: "alarm", 10: "green_waiting",
                   11: "green_charging"},
    "gun_relay": {0: "open", 1: "closed"},
    "gun_lock": {0: "locked", 1: "unlocked"},
    "gun_mode_reported": {0: "fast", 1: "green", 2: "next_trip"},
    "charging_method": {0: "immediate", 1: "scheduled", 2: "next_trip"},
    "gun_work_mode": {0: "fast", 1: "green"},
    "lock_mode": {0: "always", 1: "while_charging", 2: "while_plugged"},
}
CHARGER_SWITCHES = ("random_delay", "three_phase", "dynamic_power_control")

# ---- the device list ----------------------------------------------------------------------------------------------
# Function 0x2B / MEI 0x0E, read code 3 ("specific object"), from object 0x87: the number of devices, then one object
# per device: "1=<model>;2=<software>;3=<protocol>;4=<serial>;5=<unit id>;6=…;8=<product type>;9=<parent unit>".

DEVICE_LIST_START = 0x87


def device_list_pdu(start: int = DEVICE_LIST_START) -> bytes:
    return bytes([0x2B, 0x0E, 0x03, start])


def device_list_answer(pdu: bytes) -> tuple[dict[int, bytes], int | None]:
    """An answer -> ({object id: value}, the next object id when more follow else None)."""
    from drivers.huawei.protocol import ModbusError
    if len(pdu) >= 2 and pdu[0] & 0x80:
        raise ModbusError(pdu[1])
    if len(pdu) < 7 or pdu[:2] != b"\x2b\x0e":
        raise ValueError("not a device identification answer")
    more, following, count = pdu[4], pdu[5], pdu[6]
    objects, offset = {}, 7
    for _ in range(count):
        if offset + 2 > len(pdu) or offset + 2 + pdu[offset + 1] > len(pdu):
            raise ValueError("a broken device identification answer")
        objects[pdu[offset]] = bytes(pdu[offset + 2:offset + 2 + pdu[offset + 1]])
        offset += 2 + pdu[offset + 1]
    return objects, (following if more == 0xFF else None)


def device_list_reply(objects: dict[int, bytes]) -> bytes:
    """The answer to a request for all objects (the mock's): one frame."""
    body = b"".join(bytes([key, len(value)]) + value for key, value in sorted(objects.items()))
    return bytes([0x2B, 0x0E, 0x03, 0x01, 0x00, 0x00, len(objects)]) + body


def parse_devices(objects: dict[int, bytes]) -> list[dict]:
    """The device list's objects -> [{"unit", "model", "parent"}] (the EMMA itself left out; no serial numbers)."""
    found = []
    for key, value in sorted(objects.items()):
        if key == DEVICE_LIST_START:
            continue
        fields = {}
        for entry in value.decode("ascii", "replace").split(";"):
            name, _, text = entry.partition("=")
            if name.isdigit():
                fields[int(name)] = text
        if (fields.get(5) or "").isdigit() and int(fields[5]) != EMMA_UNIT:
            found.append({"unit": int(fields[5]), "model": fields.get(1) or "",
                          "parent": int(fields[9]) if (fields.get(9) or "").isdigit() else None})
    return found


def device_text(devices: list[dict]) -> str:
    return "; ".join("%d: %s" % (item["unit"], item["model"]) for item in sorted(devices, key=lambda item: item["unit"]))


def device_object(unit: int, model: str, serial: str, parent: int | None = None) -> bytes:
    """One device's object (the mock's)."""
    text = "1=%s;2=V100R024C00;3=0;4=%s;5=%d;8=0" % (model, serial, unit)
    return (text + (";9=%d" % parent if parent is not None else "")).encode("ascii")


def number_of_devices(count: int) -> bytes:
    return struct.pack(">B", count)
