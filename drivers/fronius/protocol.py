"""Fronius inverters: the messages only, no network.

Two protocols, one link (connection.py):

- the **Solar API** (read only): HTTP GET of a path, a JSON answer `{"Head": {"Status": {"Code": 0}}, "Body":
  {"Data": ...}}`. A request is `{"http": "/solar_api/v1/..."}`, the answer the body's bytes.
- **Modbus TCP** with the SunSpec models (the limits are written there): a request is `{"modbus": <unit id>,
  "pdu": <bytes>}`, the answer the reply's PDU (the link adds and takes off the MBAP header).

readings_*() turn the answers into flat readings (names as models.json's "driver" specs say), in our units
(W, V, A, Hz, kWh, %, °C).
"""

import json
import struct

API_VERSION = "/solar_api/GetAPIVersion.cgi"
BASE = "/solar_api/v1/"
POWER_FLOW = BASE + "GetPowerFlowRealtimeData.fcgi"
INVERTER_INFO = BASE + "GetInverterInfo.cgi"
LOGGER_INFO = BASE + "GetLoggerInfo.cgi"
METERS = BASE + "GetMeterRealtimeData.cgi?Scope=System"
STORAGES = BASE + "GetStorageRealtimeData.cgi?Scope=System"
OHMPILOTS = BASE + "GetOhmPilotRealtimeData.cgi?Scope=System"


def inverter_path(device_id) -> str:
    return BASE + "GetInverterRealtimeData.cgi?Scope=Device&DeviceId=%s&DataCollection=CommonInverterData" % device_id


def http(path: str) -> dict:
    return {"http": path}


# ---- Solar API answers ------------------------------------------------------------------------------------------

class ApiError(ValueError):
    """The Solar API answered with a status other than 0 (code: Fronius's, e.g. 12 = the device is not there)."""

    def __init__(self, code: int, reason: str = ""):
        super().__init__("Solar API status %s %s" % (code, reason))
        self.code = code


def answer(raw: bytes) -> dict:
    """A Solar API answer -> its Body's Data (the logger's Body: {"LoggerInfo"}). ValueError: not JSON or not an answer;
    ApiError: a status other than 0."""
    try:
        data = json.loads(raw.decode("utf-8"))
    except (UnicodeDecodeError, ValueError):
        raise ValueError("not a Solar API answer") from None
    if not isinstance(data, dict) or not isinstance(data.get("Body"), dict):
        raise ValueError("not a Solar API answer")
    status = ((data.get("Head") or {}).get("Status") or {})
    if status.get("Code", 0) not in (0, None):
        raise ApiError(status.get("Code"), status.get("Reason") or "")
    return data["Body"]["Data"] if "Data" in data["Body"] else data["Body"]


def encode(body: dict, code: int = 0, reason: str = "") -> bytes:
    """A Solar API answer as the device sends it (the mock's)."""
    head = {"RequestArguments": {}, "Status": {"Code": code, "Reason": reason, "UserMessage": ""},
            "Timestamp": "2026-12-07T12:00:00+01:00"}
    return json.dumps({"Body": body, "Head": head}).encode("utf-8")


def api_version(raw: bytes) -> int:
    """GetAPIVersion.cgi (no Head/Body) -> the API version (1; a very old Datamanager without it: ValueError)."""
    try:
        data = json.loads(raw.decode("utf-8"))
    except (UnicodeDecodeError, ValueError):
        raise ValueError("not a Fronius Solar API") from None
    if not isinstance(data, dict) or data.get("APIVersion") != 1:
        raise ValueError("Solar API version %r is not supported" % (data.get("APIVersion") if isinstance(data, dict) else None))
    return 1


def _value(item):
    """An inverter value {"Value": x, "Unit": "W"} or a plain number -> the number (None when missing)."""
    if isinstance(item, dict):
        item = item.get("Value")
    return item if isinstance(item, (int, float)) and not isinstance(item, bool) else None


def _kwh(wh):
    return None if wh is None else round(wh / 1000, 3)


def _positive(value):
    return None if value is None else max(value, 0)


def _negative(value):
    return None if value is None else max(-value, 0)


INVERTER_STATES = {**{code: "startup" for code in range(7)}, 7: "running", 8: "standby", 9: "bootloading",
                   10: "error", 11: "idle", 12: "ready", 13: "sleeping", 255: "unknown"}
GEN24_STATES = {"Startup": "startup", "Running": "running", "Standby": "standby", "Bootloading": "bootloading",
                "Error": "error", "Idle": "idle", "Ready": "ready", "Sleeping": "sleeping"}
METER_LOCATIONS = {0: "feed_in", 1: "consumption_path", 3: "external_generator", 4: "external_battery"}
OHMPILOT_STATES = {0: "up_and_running", 1: "keep_minimum_temperature", 2: "legionella_protection",
                   3: "critical_fault", 4: "fault", 5: "boost_mode"}
METER_MODES = ("produce-only", "meter", "vague-meter", "bidirectional", "ac-coupled")
BATTERY_MODES = {"disabled": "disabled", "normal": "normal", "service": "service", "charge boost": "charge_boost",
                 "nearly depleted": "nearly_depleted", "suspended": "suspended", "calibrate": "calibrate",
                 "grid support": "grid_support", "deplete recovery": "deplete_recovery",
                 "non operable (voltage)": "non_operable_voltage", "non operable (temperature)": "non_operable_temperature",
                 "preheating": "preheating", "startup": "startup", "stopped (temperature)": "stopped_temperature",
                 "battery full": "battery_full"}


def meter_location(code):
    if not isinstance(code, int):
        return None
    return "subload" if 256 <= code <= 511 else METER_LOCATIONS.get(code)


def readings_power_flow(data: dict) -> dict:
    """GetPowerFlowRealtimeData -> the system's readings."""
    site = data.get("Site") or {}
    grid, load, battery = _value(site.get("P_Grid")), _value(site.get("P_Load")), _value(site.get("P_Akku"))
    first = next(iter((data.get("Inverters") or {}).values()), {}) or {}
    mode = site.get("Mode")
    battery_mode = first.get("Battery_Mode")
    found = {
        "pv_power": _value(site.get("P_PV")) or (0 if "P_PV" in site else None),
        "grid_power": grid, "grid_import": _positive(grid), "grid_export": _negative(grid),
        "load_power": load, "load_consumed": _negative(load), "load_generated": _positive(load),
        "battery_power": battery, "battery_discharge": _positive(battery), "battery_charge": _negative(battery),
        "autonomy": _value(site.get("rel_Autonomy")), "self_consumption": _value(site.get("rel_SelfConsumption")),
        "site_energy_day": _kwh(_value(site.get("E_Day"))), "site_energy_year": _kwh(_value(site.get("E_Year"))),
        "site_energy_total": _kwh(_value(site.get("E_Total")) or None),
        "meter_mode": mode if mode in METER_MODES else None,
        "backup_mode": site.get("BackupMode") if isinstance(site.get("BackupMode"), bool) else None,
        "battery_standby": site.get("BatteryStandby") if isinstance(site.get("BatteryStandby"), bool) else None,
        "soc": _value(first.get("SOC")),
        "battery_mode": BATTERY_MODES.get(str(battery_mode).lower()) if battery_mode is not None else None,
    }
    return {key: value for key, value in found.items() if value is not None}


def readings_inverter(data: dict) -> dict:
    """GetInverterRealtimeData (CommonInverterData) -> one inverter's readings. The total energy is left out when
    it is 0 (a Gen24 says so while it updates its firmware)."""
    status = data.get("DeviceStatus") or {}
    code = status.get("StatusCode")
    state = GEN24_STATES.get(status.get("InverterState")) or INVERTER_STATES.get(code)
    error = status.get("ErrorCode")
    found = {
        "power_ac": _value(data.get("PAC")) or (0 if "PAC" in data or state == "sleeping" else None),
        "current_ac": _value(data.get("IAC")), "voltage_ac": _value(data.get("UAC")),
        "frequency_ac": _value(data.get("FAC")),
        "energy_day": _kwh(_value(data.get("DAY_ENERGY"))), "energy_year": _kwh(_value(data.get("YEAR_ENERGY"))),
        "energy_total": _kwh(_value(data.get("TOTAL_ENERGY")) or None),
        "status": state, "status_code": code if isinstance(code, int) else None,
        "error_code": error if isinstance(error, int) else None,
        "error": ERROR_CODES.get(error, "unknown_error") if isinstance(error, int) else None,
        "led_state": status.get("LEDState") if isinstance(status.get("LEDState"), int) else None,
        "led_color": status.get("LEDColor") if isinstance(status.get("LEDColor"), int) else None,
    }
    for n, suffix in enumerate(("", "_2", "_3", "_4"), 1):
        found["current_dc_%d" % n] = _value(data.get("IDC" + suffix))
        found["voltage_dc_%d" % n] = _value(data.get("UDC" + suffix))
    return {key: value for key, value in found.items() if value is not None}


METER_FIELDS = {
    "power_real": "PowerReal_P_Sum", "power_apparent": "PowerApparent_S_Sum", "power_reactive": "PowerReactive_Q_Sum",
    "power_factor": "PowerFactor_Sum", "frequency": "Frequency_Phase_Average",
    **{"current_%d" % n: "Current_AC_Phase_%d" % n for n in (1, 2, 3)},
    **{"voltage_%d" % n: "Voltage_AC_Phase_%d" % n for n in (1, 2, 3)},
    **{"power_real_%d" % n: "PowerReal_P_Phase_%d" % n for n in (1, 2, 3)},
    **{"power_apparent_%d" % n: "PowerApparent_S_Phase_%d" % n for n in (1, 2, 3)},
    **{"power_reactive_%d" % n: "PowerReactive_Q_Phase_%d" % n for n in (1, 2, 3)},
    **{"power_factor_%d" % n: "PowerFactor_Phase_%d" % n for n in (1, 2, 3)},
    "voltage_12": "Voltage_AC_PhaseToPhase_12", "voltage_23": "Voltage_AC_PhaseToPhase_23",
    "voltage_31": "Voltage_AC_PhaseToPhase_31",
}
METER_ENERGIES = {"energy_consumed": "EnergyReal_WAC_Sum_Consumed", "energy_produced": "EnergyReal_WAC_Sum_Produced",
                  "energy_plus": "EnergyReal_WAC_Plus_Absolute", "energy_minus": "EnergyReal_WAC_Minus_Absolute",
                  "reactive_consumed": "EnergyReactive_VArAC_Sum_Consumed",
                  "reactive_produced": "EnergyReactive_VArAC_Sum_Produced"}


def readings_meter(data: dict) -> dict:
    """GetMeterRealtimeData (system) -> the first meter's readings (the one at the grid connection if there are
    several)."""
    meters = [item for item in (data or {}).values() if isinstance(item, dict)]
    if not meters:
        return {}
    meter = next((item for item in meters if item.get("Meter_Location_Current") == 0), meters[0])
    found = {key: _value(meter.get(field)) for key, field in METER_FIELDS.items()}
    for key, field in METER_ENERGIES.items():  # Wh / varh -> kWh / kvarh; a 0 is a bad reading
        found[key] = _kwh(_value(meter.get(field)) or None)
    location = meter.get("Meter_Location_Current")
    found["meter_location"] = meter_location(location)
    found["meter_location_code"] = location if isinstance(location, int) else None
    details = meter.get("Details") or {}
    found["meter_model"] = details.get("Model") if isinstance(details.get("Model"), str) else None
    return {key: value for key, value in found.items() if value is not None}


def readings_storage(data: dict) -> dict:
    """GetStorageRealtimeData (system) -> the first battery's readings."""
    storage = next((item.get("Controller") for item in (data or {}).values()
                    if isinstance(item, dict) and isinstance(item.get("Controller"), dict)), None)
    if not storage:
        return {}
    found = {
        "capacity_maximum": _kwh(_value(storage.get("Capacity_Maximum"))),
        "capacity_designed": _kwh(_value(storage.get("DesignedCapacity"))),
        "current_dc": _value(storage.get("Current_DC")), "voltage_dc": _value(storage.get("Voltage_DC")),
        "voltage_cell_max": _value(storage.get("Voltage_DC_Maximum_Cell")),
        "voltage_cell_min": _value(storage.get("Voltage_DC_Minimum_Cell")),
        "soc": _value(storage.get("StateOfCharge_Relative")), "temperature": _value(storage.get("Temperature_Cell")),
        "storage_model": (storage.get("Details") or {}).get("Model"),
    }
    return {key: value for key, value in found.items() if value is not None}


def readings_ohmpilot(data: dict) -> dict:
    """GetOhmPilotRealtimeData (system) -> the first Ohmpilot's readings."""
    pilot = next((item for item in (data or {}).values() if isinstance(item, dict)), None)
    if not pilot:
        return {}
    state = pilot.get("CodeOfState")
    found = {
        "power": _value(pilot.get("PowerReal_PAC_Sum")), "energy": _kwh(_value(pilot.get("EnergyReal_WAC_Sum_Consumed")) or None),
        "temperature": _value(pilot.get("Temperature_Channel_1")),
        "state": OHMPILOT_STATES.get(state) if isinstance(state, int) else None,
        "error_code": pilot.get("CodeOfError") if isinstance(pilot.get("CodeOfError"), int) else None,
    }
    return {key: value for key, value in found.items() if value is not None}


def readings_logger(body: dict) -> dict:
    """GetLoggerInfo (a Datamanager's) -> its readings and identity."""
    info = body.get("LoggerInfo") or {}
    found = {
        "co2_factor": _value(info.get("CO2Factor")), "co2_unit": info.get("CO2Unit"),
        "cash_factor": _value(info.get("CashFactor")), "currency": info.get("CashCurrency"),
        "delivery_factor": _value(info.get("DeliveryFactor")),
        "logger_product": info.get("ProductID"), "logger_firmware": info.get("SWVersion"),
        "logger_id": info.get("UniqueID"),
    }
    return {key: value for key, value in found.items() if value is not None}


def inverters(data: dict) -> list[dict]:
    """GetInverterInfo -> [{"id", "name", "unique_id", "type"}] in the order of their numbers."""
    found = []
    for key, item in sorted((data or {}).items(), key=lambda pair: int(pair[0]) if str(pair[0]).isdigit() else 0):
        if isinstance(item, dict) and str(key).isdigit():
            name = item.get("CustomName")
            found.append({"id": int(key), "name": name.strip() if isinstance(name, str) and name.strip() else None,
                          "unique_id": item.get("UniqueID"), "type": item.get("DT")})
    return found


# ---- Modbus TCP ---------------------------------------------------------------------------------------------------

SUNSPEC_START = 40000
SUNSPEC_MARK = (0x5375, 0x6E53)  # "SunS"
END = 0xFFFF
NOT_IMPLEMENTED = {"u16": 0xFFFF, "s16": 0x8000, "sf": 0x8000, "acc32": 0, "u32": 0xFFFFFFFF}


class ModbusError(ValueError):
    """A Modbus exception reply (code 1: illegal function, 2: illegal address, 3: illegal value, 4: device failure)."""

    def __init__(self, code: int):
        super().__init__("Modbus exception %s" % code)
        self.code = code


def read_pdu(address: int, count: int) -> bytes:
    return struct.pack(">BHH", 3, address, count)


def write_pdu(address: int, values: list[int]) -> bytes:
    return struct.pack(">BHHB", 16, address, len(values), 2 * len(values)) + b"".join(
        struct.pack(">H", value & 0xFFFF) for value in values)


def registers(pdu: bytes) -> list[int]:
    """A read reply (function 3) -> its registers. ModbusError for an exception reply."""
    if len(pdu) >= 2 and pdu[0] & 0x80:
        raise ModbusError(pdu[1])
    if len(pdu) < 2 or pdu[0] != 3 or len(pdu) != 2 + pdu[1] or pdu[1] % 2:
        raise ValueError("not a Modbus read reply")
    return list(struct.unpack(">%dH" % (pdu[1] // 2), pdu[2:]))


def written(pdu: bytes) -> None:
    """A write reply (function 16): ModbusError for an exception reply."""
    if len(pdu) >= 2 and pdu[0] & 0x80:
        raise ModbusError(pdu[1])
    if len(pdu) != 5 or pdu[0] != 16:
        raise ValueError("not a Modbus write reply")


def frame(transaction: int, unit: int, pdu: bytes) -> bytes:
    """MBAP header + PDU (Modbus TCP)."""
    return struct.pack(">HHHB", transaction & 0xFFFF, 0, len(pdu) + 1, unit) + pdu


def unframe(data: bytes) -> tuple[int, int, bytes]:
    """A Modbus TCP frame -> (transaction, unit, PDU)."""
    if len(data) < 8:
        raise ValueError("a Modbus TCP frame is too short")
    transaction, protocol_id, length, unit = struct.unpack(">HHHB", data[:7])
    if protocol_id != 0 or len(data) != 6 + length:
        raise ValueError("not a Modbus TCP frame")
    return transaction, unit, data[7:]


def answer_pdu(pdu: bytes, table: dict[int, int], writable=lambda address: True) -> bytes:
    """A device's answer to a request PDU from its register table (the mock's): reads and writes; an address it
    does not have is exception 2."""
    function = pdu[0] if pdu else 0
    if function == 3 and len(pdu) == 5:
        _, address, count = struct.unpack(">BHH", pdu)
        if not 0 < count <= 125 or any(address + n not in table for n in range(count)):
            return bytes([0x83, 2])
        return bytes([3, 2 * count]) + b"".join(struct.pack(">H", table[address + n]) for n in range(count))
    if function == 16 and len(pdu) >= 6:
        _, address, count, size = struct.unpack(">BHHB", pdu[:6])
        if size != 2 * count or len(pdu) != 6 + size:
            return bytes([0x90, 3])
        if any(address + n not in table or not writable(address + n) for n in range(count)):
            return bytes([0x90, 2])
        for n in range(count):
            table[address + n] = struct.unpack(">H", pdu[6 + 2 * n:8 + 2 * n])[0]
        return struct.pack(">BHH", 16, address, count)
    return bytes([(function | 0x80) & 0xFF, 1])


# The SunSpec models we read (field, type); "str<n>" is n registers of text, "pad" one unused register.
MODELS = {
    1: [("Mn", "str16"), ("Md", "str16"), ("Opt", "str8"), ("Vr", "str8"), ("SN", "str16"), ("DA", "u16")],
    121: [("WMax", "u16"), ("VRef", "u16"), ("VRefOfs", "s16"), ("VMax", "u16"), ("VMin", "u16"), ("VAMax", "u16"),
          ("VArMaxQ1", "s16"), ("VArMaxQ2", "s16"), ("VArMaxQ3", "s16"), ("VArMaxQ4", "s16"), ("WGra", "u16"),
          ("PFMinQ1", "s16"), ("PFMinQ2", "s16"), ("PFMinQ3", "s16"), ("PFMinQ4", "s16"), ("VArAct", "u16"),
          ("ClcTotVA", "u16"), ("MaxRmpRte", "u16"), ("ECPNomHz", "u16"), ("ConnPh", "u16"), ("WMax_SF", "sf"),
          ("VRef_SF", "sf"), ("VRefOfs_SF", "sf"), ("VMinMax_SF", "sf"), ("VAMax_SF", "sf"), ("VArMax_SF", "sf"),
          ("WGra_SF", "sf"), ("PFMin_SF", "sf"), ("MaxRmpRte_SF", "sf"), ("ECPNomHz_SF", "sf")],
    123: [("Conn_WinTms", "u16"), ("Conn_RvrtTms", "u16"), ("Conn", "u16"), ("WMaxLimPct", "u16"),
          ("WMaxLimPct_WinTms", "u16"), ("WMaxLimPct_RvrtTms", "u16"), ("WMaxLimPct_RmpTms", "u16"),
          ("WMaxLim_Ena", "u16"), ("OutPFSet", "s16"), ("OutPFSet_WinTms", "u16"), ("OutPFSet_RvrtTms", "u16"),
          ("OutPFSet_RmpTms", "u16"), ("OutPFSet_Ena", "u16"), ("VArWMaxPct", "s16"), ("VArMaxPct", "s16"),
          ("VArAvalPct", "s16"), ("VArPct_WinTms", "u16"), ("VArPct_RvrtTms", "u16"), ("VArPct_RmpTms", "u16"),
          ("VArPct_Mod", "u16"), ("VArPct_Ena", "u16"), ("WMaxLimPct_SF", "sf"), ("OutPFSet_SF", "sf"),
          ("VArPct_SF", "sf")],
    124: [("WChaMax", "u16"), ("WChaGra", "u16"), ("WDisChaGra", "u16"), ("StorCtl_Mod", "u16"), ("VAChaMax", "u16"),
          ("MinRsvPct", "u16"), ("ChaState", "u16"), ("StorAval", "u16"), ("InBatV", "u16"), ("ChaSt", "u16"),
          ("OutWRte", "s16"), ("InWRte", "s16"), ("InOutWRte_WinTms", "u16"), ("InOutWRte_RvrtTms", "u16"),
          ("InOutWRte_RmpTms", "u16"), ("ChaGriSet", "u16"), ("WChaMax_SF", "sf"), ("WChaDisChaGra_SF", "sf"),
          ("VAChaMax_SF", "sf"), ("MinRsvPct_SF", "sf"), ("ChaState_SF", "sf"), ("StorAval_SF", "sf"),
          ("InBatV_SF", "sf"), ("InOutWRte_SF", "sf")],
    160: [("DCA_SF", "sf"), ("DCV_SF", "sf"), ("DCW_SF", "sf"), ("DCWH_SF", "sf"), ("Evt", "u32"), ("N", "u16"),
          ("TmsPer", "u16")],
}
MODULE = [("ID", "u16"), ("IDStr", "str8"), ("DCA", "u16"), ("DCV", "u16"), ("DCW", "u16"), ("DCWH", "acc32"),
          ("Tms", "u32"), ("Tmp", "s16"), ("DCSt", "u16"), ("DCEvt", "u32")]
STORAGE_CHARGE_LIMIT, STORAGE_DISCHARGE_LIMIT = 1, 2  # StorCtl_Mod bits
REVERT_SECONDS = 3600     # the limits fall back after an hour without Perecix Home (when asked to)
HEARTBEAT_SECONDS = 900   # the active limits are written again every 15 minutes then


def _size(kind: str) -> int:
    return int(kind[3:]) if kind.startswith("str") else 2 if kind in ("acc32", "u32") else 1


def layout(model_id: int, fields=None) -> dict[str, tuple[int, str]]:
    """{field: (offset in the model's body, type)}."""
    offset, found = 0, {}
    for name, kind in fields or MODELS[model_id]:
        found[name] = (offset, kind)
        offset += _size(kind)
    return found


def length(model_id: int, modules: int = 0) -> int:
    body = sum(_size(kind) for _, kind in MODELS[model_id])
    return body + (modules * sum(_size(kind) for _, kind in MODULE) if model_id == 160 else 0)


def _decode(regs: list[int], fields) -> dict:
    values = {}
    for name, (offset, kind) in layout(0, fields).items():
        raw = regs[offset:offset + _size(kind)]
        if len(raw) < _size(kind):
            continue
        if kind.startswith("str"):
            values[name] = b"".join(struct.pack(">H", r) for r in raw).rstrip(b"\0 ").decode("ascii", "replace")
        elif kind in ("acc32", "u32"):
            value = raw[0] << 16 | raw[1]
            values[name] = None if value == NOT_IMPLEMENTED[kind] and kind == "u32" else value
        elif kind in ("s16", "sf"):
            values[name] = None if raw[0] == 0x8000 else raw[0] - 0x10000 if raw[0] & 0x8000 else raw[0]
        else:
            values[name] = None if raw[0] == 0xFFFF else raw[0]
    return values


def decode_model(model_id: int, regs: list[int]) -> dict:
    """A model's body (without its id and length) -> {field: raw value} (None: not implemented); model 160 also
    "modules": [{field: value}]."""
    values = _decode(regs, MODELS[model_id])
    if model_id == 160:
        size, start = sum(_size(kind) for _, kind in MODULE), length(160)
        values["modules"] = [_decode(regs[start + n * size:start + (n + 1) * size], MODULE)
                             for n in range(values.get("N") or 0) if start + (n + 1) * size <= len(regs)]
    return values


def encode_model(model_id: int, values: dict, modules: list[dict] = ()) -> list[int]:
    """{field: raw value} -> the model's body registers (the mock's); a missing field is "not implemented"."""
    def regs(fields, source):
        out = []
        for name, kind in fields:
            value = source.get(name)
            if kind.startswith("str"):
                data = str(value or "").encode("ascii")[:2 * _size(kind)].ljust(2 * _size(kind), b"\0")
                out += list(struct.unpack(">%dH" % _size(kind), data))
            elif kind in ("acc32", "u32"):
                value = NOT_IMPLEMENTED[kind] if value is None else int(value)
                out += [value >> 16 & 0xFFFF, value & 0xFFFF]
            else:
                value = NOT_IMPLEMENTED[kind] if value is None else int(value)
                out.append(value & 0xFFFF)
        return out
    body = regs(MODELS[model_id], dict(values, N=len(modules)) if model_id == 160 else values)
    for module in modules:
        body += regs(MODULE, module)
    return body


def scaled(value, factor):
    """A raw value with its scale factor -> the real one (None stays None)."""
    if value is None:
        return None
    return round(value * 10 ** (factor or 0), 6)


def unscaled(value: float, factor) -> int:
    return int(round(value / 10 ** (factor or 0)))


def readings_modbus(models: dict[int, dict]) -> dict:
    """The models read from one inverter ({model id: decode_model(...)}) -> its readings: the limits, the
    references, the MPPT modules (and a Gen24 Plus's battery "modules")."""
    found = {}
    settings, controls, storage, mppt = (models.get(n) for n in (121, 123, 124, 160))
    if settings:
        found["wmax"] = scaled(settings.get("WMax"), settings.get("WMax_SF"))
    if controls:
        found["ac_limit"] = scaled(controls.get("WMaxLimPct"), controls.get("WMaxLimPct_SF"))
        found["ac_limit_enabled"] = controls.get("WMaxLim_Ena") == 1 if controls.get("WMaxLim_Ena") is not None else None
        found["auto_revert"] = bool(controls.get("WMaxLimPct_RvrtTms"))
    if storage:
        factor = storage.get("InOutWRte_SF")
        mode = storage.get("StorCtl_Mod") or 0
        found.update({
            "wchamax": scaled(storage.get("WChaMax"), storage.get("WChaMax_SF")),
            "charge_limit": scaled(storage.get("InWRte"), factor),
            "discharge_limit": scaled(storage.get("OutWRte"), factor),
            "charge_limit_enabled": bool(mode & STORAGE_CHARGE_LIMIT),
            "discharge_limit_enabled": bool(mode & STORAGE_DISCHARGE_LIMIT),
            "min_reserve": scaled(storage.get("MinRsvPct"), storage.get("MinRsvPct_SF")),
            "grid_charging": storage.get("ChaGriSet") == 1 if storage.get("ChaGriSet") is not None else None,
        })
    if mppt:
        pv = 0
        for number, module in enumerate(mppt.get("modules") or [], 1):
            energy = scaled(module.get("DCWH"), mppt.get("DCWH_SF"))
            energy = None if not energy else round(energy / 1000, 3)
            name = (module.get("IDStr") or "").lower()
            if name.startswith("stcha"):
                found["storage_charged_total"] = energy
                continue
            if name.startswith("stdischa"):
                found["storage_discharged_total"] = energy
                continue
            found.update({"mppt_%d_current" % number: scaled(module.get("DCA"), mppt.get("DCA_SF")),
                          "mppt_%d_voltage" % number: scaled(module.get("DCV"), mppt.get("DCV_SF")),
                          "mppt_%d_power" % number: scaled(module.get("DCW"), mppt.get("DCW_SF")),
                          "mppt_%d_energy" % number: energy})
            pv += energy or 0
        found["pv_energy_total"] = round(pv, 3) if pv else None
    return {key: value for key, value in found.items() if value is not None}


# ---- error codes (the inverter's ErrorCode; Fronius's descriptions) ------------------------------------------------

_ERRORS = {
    "No error": [0], "AC voltage too high": [102], "AC voltage too low": [103], "AC frequency too high": [105],
    "AC frequency too low": [106], "AC grid outside the permissible limits": [107],
    "Stand-alone operation detected": [108], "RCMU error": [112, 607], "Arc detection triggered": [240, 241, 242, 243],
    "AC overcurrent": [301], "DC overcurrent": [302], "DC module over temperature": [303],
    "AC module over temperature": [304], "No power fed in despite closed relay": [305],
    "PV output too low for feeding energy into the grid": [306], "PV voltage too low": [307],
    "Intermediate circuit voltage too high": [308], "DC input voltage MPPT 1 too high": [309],
    "Polarity of DC strings reversed": [311], "DC input voltage MPPT 2 too high": [313],
    "Current sensor calibration timeout": [314], "AC current sensor error": [315], "Interrupt check failed": [316],
    "Overtemperature in the connection area": [325], "Fan 1 error": [326], "Fan 2 error": [327],
    "No communication with the power stage set": [401, 425],
    "AC module temperature sensor faulty (L1)": [406], "AC module temperature sensor faulty (L2)": [407],
    "AC module temperature sensor faulty (L3)": [603], "DC module temperature sensor faulty": [604],
    "DC component measured in the grid too high": [408], "Fixed voltage mode out of range": [412],
    "Safety cut-out triggered": [415], "No communication between the power stage and the control system": [416],
    "Hardware ID problem": [417], "Unique ID conflict": [419], "No communication with the Hybrid Manager": [420],
    "HID range error": [421], "Possible hardware fault": [426, 427, 428], "Software problem": [431],
    "Functional incompatibility between PC boards": [436, 438, 558, 559, 564, 608], "Power stage set problem": [437],
    "Intermediate circuit voltage too low or asymmetric": [443],
    "Invalid power stage configuration": [445], "Insulation fault": [447], "Neutral conductor not connected": [448],
    "Guard cannot be found": [450], "Memory error detected": [451], "Communication error": [452],
    "Insulation error on the solar panels": [502], "No energy fed into the grid in the past 24 hours": [509],
    "No communication with the filter": [515], "No communication with the storage unit": [516, 519],
    "Power derating due to high temperature": [517], "Internal DSP malfunction": [518],
    "No energy fed in by MPPT 1 in the past 24 hours": [520], "DC low, string 1": [522], "DC low, string 2": [523],
    "Derating caused by over-frequency": [560], "Arc detector switched off": [566],
    "Grid voltage dependent power reduction active": [567], "CAN bus full": [601],
    "Internal processor status": [*range(701, 717), *range(722, 731), 754, 755, *range(761, 766), 767,
                                  *range(781, 795)],
    "EEPROM re-initialised": [721], "USB flash drive not supported": [731], "USB flash drive overcurrent": [732],
    "No USB flash drive connected": [733], "Update file not recognised or missing": [734],
    "Update file does not match the device": [735], "Write or read error": [736], "File could not be opened": [737],
    "Log file cannot be saved": [738], "File system error on the USB flash drive": [740],
    "Error while logging data": [741], "Error during the update": [743, 746], "Update file corrupt": [745],
    "Time lost": [751], "Real-time clock communication error": [752],
    "Real-time clock in emergency mode": [753, 758], "Real-time clock hardware error": [757],
    "Internal hardware error": [760], "Emergency power derating activated": [766],
    "Different power limitation in the hardware modules": [768], "Storage unit not available": [772],
    "Software update: invalid country setup": [773], "Power stage set not available": [775],
    "Invalid device type": [776], "Insulation measurement triggered": [1001],
    "Inverter settings changed, restart required": [1024], "Wired shut down triggered": [1030],
    "Grid frequency exceeded the limit, reconnecting": [1036], "Mains voltage dependent power reduction": [1112],
    "Too little DC power for feeding in": [1175], "Inverter setup values not received": [1196],
    "DC connection between the inverter and the battery interrupted": [65000],
}


def _error_id(text: str) -> str:
    """"AC voltage too high" -> "ac_voltage_too_high" (the error's enum value; its title is the English text)."""
    return "_".join("".join(char if char.isalnum() else " " for char in text.lower()).split())


ERROR_TITLES = {**{_error_id(text): text for text in _ERRORS}, "unknown_error": "Unknown error"}  # value -> title
ERROR_CODES = {code: _error_id(text) for text, codes in _ERRORS.items() for code in codes}  # ErrorCode -> value
