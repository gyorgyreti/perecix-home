"""Deye inverters: every register the driver reads or writes, per family, as one table of fields.

A field says where a value is (one register, or (low word, high word) of a 32-bit one, or several for a text), how it
is read (its kind and scale), what it is called, on which channel it shows, and whether it can be set (and whether it
is an installer's setting: a grid protection limit, a battery's charging voltages). models.json is made from these
tables (`python -m drivers.deye models`), so a new field only needs its line here and its Hungarian label.

Kinds: u16, i16, u32, i32 (low word first), t10 / t100 (a temperature: (raw − 1000) / 10 or / 100), text (ASCII, two
characters a word), text_swapped (each word's bytes the other way round), version (each word as its four hex digits,
"1.2.3.4", words joined by "-"), clock (three words: year-month, day-hour, minute-second), flag (non-zero: on), bit
(one bit of the word), enum (a code: a name), bits (one of some bits set: a name, none set: "none"), mppts / phases
(the high / low nibble of the word that tells both).

scale: the raw value divided by it (10: one decimal). hv: the scale on a high-voltage three-phase hybrid (SG01HP3),
where some values are 10× coarser. every: how often it is read: values (30 s), settings (5 min), info (an hour),
packs (a battery pack's, 5 min).

Channels: 1 the inverter, 2 the grid, 3 the battery, 4 the generator port (a generator, a SmartLoad or a
microinverter on the GEN input), 11–30 the battery packs of a three-phase hybrid.

Protocol knowledge from the Deye Modbus protocol (V104/V105/V118) as the ha-solarman definitions describe it, read,
not copied.
"""

from typing import NamedTuple

INVERTER, GRID, BATTERY, GENERATOR = 1, 2, 3, 4
PACK_CHANNEL = 10            # pack n is channel 10 + n
PACKS, PACK_COUNT, PACK_START, PACK_STRIDE = 20, 0x2712, 0x2730, 0x26
CHANNEL_LABELS = {INVERTER: "Inverter", GRID: "Grid", BATTERY: "Battery", GENERATOR: "Generator port"}


class Field(NamedTuple):
    id: str
    words: object                  # a register, or a tuple of them
    kind: str
    scale: float
    label: str
    unit: str | None = None
    channel: int = INVERTER
    category: str = "diagnostic"   # main, diagnostic, config
    write: bool = False
    low: float | None = None
    high: float | None = None
    step: float | None = None
    enum: dict | None = None       # code (or bit): (value, English title)
    bit: int | None = None
    on: int = 1                    # a flag written on / off
    off: int = 0
    installer: bool = False
    every: str = "values"
    hv: float | None = None


def R(id, words, kind, scale, label, unit=None, channel=INVERTER, category="diagnostic", **more):  # noqa: A002, N802
    """A reading."""
    return Field(id, words, kind, scale, label, unit, channel, category, **more)


def S(id, words, kind, scale, label, unit=None, channel=INVERTER, low=None, high=None, step=None, **more):  # noqa: A002, N802
    """A setting the user may change (config), read every 5 minutes."""
    return Field(id, words, kind, scale, label, unit, channel, "config", True, low, high, step,
                 **{"every": "settings", **more})


def I(id, words, kind, scale, label, unit=None, channel=INVERTER, low=None, high=None, step=None, **more):  # noqa: A002, E743, N802
    """An installer's setting: shown to everyone, changed by an admin only, after a question."""
    return S(id, words, kind, scale, label, unit, channel, low, high, step, installer=True, **more)


def word_list(field: Field) -> tuple[int, ...]:
    return field.words if isinstance(field.words, tuple) else (field.words,)


# ---- enumerations -------------------------------------------------------------------------------------------------

DEVICE_STATES = {0: ("standby", "Standby"), 1: ("self_test", "Self-test"), 2: ("normal", "Normal"),
                 3: ("alarm", "Alarm"), 4: ("fault", "Fault")}
WORK_MODES = {0: ("selling_first", "Selling first"), 1: ("zero_export_to_load", "Zero export to load"),
              2: ("zero_export_to_ct", "Zero export to CT")}
ENERGY_PATTERNS = {0: ("battery_first", "Battery first"), 1: ("load_first", "Load first")}
BATTERY_MODES = {0: ("voltage", "By voltage"), 1: ("capacity", "By capacity (%)"), 2: ("no_battery", "No battery")}
BATTERY_TYPES = {0: ("lead_acid", "Lead-acid (four-stage charging)"), 1: ("lithium", "Lithium")}
IO_MODES = {0: ("generator", "Generator"), 1: ("smartload", "SmartLoad"), 2: ("microinverter", "Microinverter")}
CHARGING_SIGNALS = {0: ("normal", "Normal"), 1: ("grid", "Grid"), 2: ("generator", "Generator"), 3: ("both", "Both")}
GRID_FREQUENCIES = {0: ("50", "50 Hz"), 1: ("60", "60 Hz")}
GRID_VOLTAGES = {0: ("220_380", "220 V / 380 V"), 1: ("230_398", "230 V / 398 V"), 2: ("240_415", "240 V / 415 V"),
                 3: ("120_208", "120 V / 208 V"), 4: ("133_220", "133 V / 220 V"), 5: ("100_173", "100 V / 173 V")}
BMS_TYPES = {0: ("pylon", "PYLON"), 1: ("tianbangda", "Tianbangda"), 2: ("kok", "KOK"), 3: ("keith", "Keith"),
             4: ("toppai", "Toppai"), 5: ("peneng_485", "Peneng 485"), 6: ("jeris_485", "Jeris 485"),
             7: ("sunwoda_485", "Sunwoda 485"), 8: ("xinrui_485", "Xinrui 485"), 9: ("tianbangda_485", "Tianbangda 485"),
             10: ("shenggao_can", "Shenggao Electric CAN")}
SELF_CHECK = {0: ("disabled", "Disabled"), 1: ("enabled", "Enabled")}
# The relays closed now (three-phase hybrids): the inverter's, the grid's and the generator's, as one name.
RELAYS = {0: ("off", "Off"), 1: ("inverter", "Inverter"), 3: ("inverter", "Inverter"), 4: ("grid", "Grid"),
          6: ("grid", "Grid"), 5: ("inverter_grid", "Inverter and grid"), 7: ("inverter_grid", "Inverter and grid"),
          8: ("generator", "Generator"), 9: ("inverter_generator", "Inverter and generator"),
          11: ("inverter_generator", "Inverter and generator"), 12: ("grid_generator", "Grid and generator"),
          14: ("grid_generator", "Grid and generator"), 13: ("all", "Inverter, grid and generator"),
          15: ("all", "Inverter, grid and generator")}
BATTERY_STATES = {"charging": "Charging", "idle": "Idle", "discharging": "Discharging"}
# AC coupling: which side a microinverter on the GEN port feeds (bits of the word; none: off).
AC_COUPLING_1 = {6: ("grid", "Grid side"), 7: ("load", "Load side")}
AC_COUPLING_3 = {0: ("grid", "Grid side"), 1: ("load", "Load side")}
AC_COUPLING_TITLES = {"none": "Off"}


def _pv(count, voltage, power, hv_power=None, first=1):
    """PV strings first..first+count-1: voltage and current from `voltage` on (two words each), power from `power`."""
    found = []
    for n in range(first, first + count):
        found += [R("pv%d_voltage" % n, voltage + 2 * (n - first), "u16", 10, "PV%d voltage" % n, "V"),
                  R("pv%d_current" % n, voltage + 2 * (n - first) + 1, "u16", 10, "PV%d current" % n, "A")]
        if power is not None:
            found.append(R("pv%d_power" % n, power + n - first, "u16", 1, "PV%d power" % n, "W", hv=hv_power))
    return found


def _state_alarms(state, alarm, fault):
    return [R("device_state", state, "enum", 1, "Inverter state", category="main", enum=DEVICE_STATES),
            R("alarm_1", alarm, "u16", 1, "Alarm word 1"), R("alarm_2", alarm + 1, "u16", 1, "Alarm word 2"),
            *(R("fault_%d" % (n + 1), fault + n, "u16", 1, "Fault word %d" % (n + 1)) for n in range(4))]


def _info(control, communication, mppts, more=()):
    return [R("device_type", 0x0000, "u16", 1, "Device type", every="info"),
            R("modbus_address", 0x0001, "u16", 1, "Modbus address", every="info"),
            R("protocol_version", 0x0002, "version", 1, "Protocol version", every="info"),
            R("serial_number", (0x0003, 0x0004, 0x0005, 0x0006, 0x0007), "text", 1, "Serial number", every="info"),
            R("control_firmware", control, "version", 1, "Control board firmware", every="info"),
            R("communication_firmware", communication, "version", 1, "Communication board firmware", every="info"),
            R("mppts", mppts, "mppts", 1, "MPPT inputs", every="info"),
            R("phases", mppts, "phases", 1, "Phases", every="info"), *more]


# ---- single-phase hybrid (SUN-…K-SG0xLP1) -------------------------------------------------------------------------

HYBRID1 = [
    *_info((0x000D, 0x000C, 0x000B), (0x000E, 0x000A), 0x0012, (
        R("rated_phase", 0x0008, "u16", 1, "Rated phase", every="info"),
        R("chip_type", 0x0009, "u16", 1, "Chip type", every="info"))),
    R("rated_power", (0x0010, 0x0011), "u32", 10, "Rated power", "W", every="info"),
    I("self_check_time", 0x0015, "u16", 1, "Self-check time", "s", low=0, high=1000, step=1),
    S("clock", (0x0016, 0x0017, 0x0018), "clock", 1, "Inverter clock (YYYY-MM-DD HH:MM:SS)"),
    S("inverter_on", 0x002B, "flag", 1, "Inverter running", on=1, off=2),
    S("max_solar_power", 0x0035, "u16", 1, "Maximum solar power", "W", low=0, high=13000, step=10),
    *_state_alarms(0x003B, 0x0065, 0x0067),
    R("inverter_day_energy", 0x003C, "u16", 10, "Inverter output today", "kWh"),
    R("inverter_total_energy", (0x003F, 0x0040), "u32", 10, "Inverter output in total", "kWh"),
    R("generator_day_energy", 0x003E, "u16", 10, "Generator energy today", "kWh", GENERATOR),
    R("generator_total_energy", (0x005C, 0x005F), "u32", 10, "Generator energy in total", "kWh", GENERATOR),
    R("battery_day_charge", 0x0046, "u16", 10, "Battery charged today", "kWh", BATTERY, "main"),
    R("battery_day_discharge", 0x0047, "u16", 10, "Battery discharged today", "kWh", BATTERY, "main"),
    R("battery_total_charge", (0x0048, 0x0049), "u32", 10, "Battery charged in total", "kWh", BATTERY),
    R("battery_total_discharge", (0x004A, 0x004B), "u32", 10, "Battery discharged in total", "kWh", BATTERY),
    R("grid_day_import", 0x004C, "u16", 10, "Imported today", "kWh", GRID, "main"),
    R("grid_day_export", 0x004D, "u16", 10, "Exported today", "kWh", GRID, "main"),
    R("grid_total_import", (0x004E, 0x0050), "u32", 10, "Imported in total", "kWh", GRID),
    R("grid_total_export", (0x0051, 0x0052), "u32", 10, "Exported in total", "kWh", GRID),
    R("load_day", 0x0054, "u16", 10, "House consumption today", "kWh"),
    R("load_total", (0x0055, 0x0056), "u32", 10, "House consumption in total", "kWh"),
    R("grid_frequency", 0x004F, "u16", 100, "Grid frequency", "Hz", GRID),
    R("dc_temperature", 0x005A, "t10", 1, "DC-side temperature", "°C"),
    R("ac_temperature", 0x005B, "t10", 1, "AC-side temperature", "°C"),
    R("daily_yield", 0x006C, "u16", 10, "Today's PV yield", "kWh", category="main"),
    R("total_yield", (0x0060, 0x0061), "u32", 10, "Total PV yield", "kWh"),
    *_pv(2, 0x006D, 0x00BA), *_pv(2, 0x0071, 0x00BC, first=3),
    R("grid_voltage_l1", 0x0096, "u16", 10, "Grid L1 voltage", "V", GRID),
    R("grid_voltage_l2", 0x0097, "u16", 10, "Grid L2 voltage", "V", GRID),
    R("grid_voltage", 0x0098, "u16", 10, "Grid voltage", "V", GRID),
    R("output_voltage_l1", 0x009A, "u16", 10, "Output L1 voltage", "V"),
    R("output_voltage_l2", 0x009B, "u16", 10, "Output L2 voltage", "V"),
    R("output_voltage", 0x009C, "u16", 10, "Output voltage", "V"),
    R("load_voltage_l1", 0x009D, "u16", 10, "Load L1 voltage", "V"),
    R("load_voltage_l2", 0x009E, "u16", 10, "Load L2 voltage", "V"),
    R("grid_current", 0x00A0, "i16", 100, "Grid current", "A", GRID),
    R("grid_current_l2", 0x00A1, "i16", 100, "Grid L2 current", "A", GRID),
    R("external_ct1_current", 0x00A2, "i16", 100, "External CT1 current", "A", GRID),
    R("external_ct2_current", 0x00A3, "i16", 100, "External CT2 current", "A", GRID),
    R("output_current_l1", 0x00A4, "i16", 100, "Output L1 current", "A"),
    R("output_current_l2", 0x00A5, "i16", 100, "Output L2 current", "A"),
    R("generator_power", 0x00A6, "i16", 1, "Generator power", "W", GENERATOR, "main"),
    R("grid_power_l1", 0x00A7, "i16", 1, "Grid L1 power", "W", GRID),
    R("grid_power_l2", 0x00A8, "i16", 1, "Grid L2 power", "W", GRID),
    R("grid_power", 0x00A9, "i16", 1, "Grid power (+ import, − export)", "W", GRID, "main"),
    R("external_ct1_power", 0x00AA, "i16", 1, "External CT1 power", "W", GRID),
    R("external_ct2_power", 0x00AB, "i16", 1, "External CT2 power", "W", GRID),
    R("external_power", 0x00AC, "i16", 1, "External CT power", "W", GRID),
    R("output_power_l1", 0x00AD, "i16", 1, "Output L1 power", "W"),
    R("output_power_l2", 0x00AE, "i16", 1, "Output L2 power", "W"),
    R("inverter_power", 0x00AF, "i16", 1, "Inverter output power", "W"),
    R("load_power_l1", 0x00B0, "i16", 1, "House consumption L1", "W"),
    R("load_power_l2", 0x00B1, "i16", 1, "House consumption L2", "W"),
    R("load_power", 0x00B2, "i16", 1, "House consumption", "W", category="main"),
    R("load_current_l1", 0x00B3, "i16", 100, "Load L1 current", "A"),
    R("load_current_l2", 0x00B4, "i16", 100, "Load L2 current", "A"),
    R("generator_voltage", 0x00B5, "u16", 10, "Generator voltage", "V", GENERATOR),
    R("battery_temperature", 0x00B6, "t10", 1, "Battery temperature", "°C", BATTERY),
    R("battery_voltage", 0x00B7, "u16", 100, "Battery voltage", "V", BATTERY),
    R("battery_soc", 0x00B8, "u16", 1, "Battery", "%", BATTERY, "main"),
    R("battery_power", 0x00BE, "i16", 1, "Battery power (+ discharge, − charge)", "W", BATTERY, "main"),
    R("battery_current", 0x00BF, "i16", 100, "Battery current", "A", BATTERY),
    R("load_frequency", 0x00C0, "u16", 100, "Load frequency", "Hz"),
    R("output_frequency", 0x00C1, "u16", 100, "Output frequency", "Hz"),
    R("grid_connected", 0x00C2, "flag", 1, "Grid connected", channel=GRID, category="main"),
    R("generator_running", 0x00C3, "bit", 1, "Generator running", channel=GENERATOR, category="main", bit=8),
    R("generator_frequency", 0x00C4, "u16", 100, "Generator frequency", "Hz", GENERATOR),
    # the battery's settings
    I("battery_type", 0x00C8, "enum", 1, "Battery type", channel=BATTERY, enum=BATTERY_TYPES),
    I("battery_equalization_voltage", 0x00C9, "u16", 100, "Equalization voltage", "V", BATTERY, 38, 61, 0.1),
    I("battery_absorption_voltage", 0x00CA, "u16", 100, "Absorption voltage", "V", BATTERY, 38, 61, 0.1),
    I("battery_float_voltage", 0x00CB, "u16", 100, "Float voltage", "V", BATTERY, 38, 61, 0.1),
    S("battery_capacity", 0x00CC, "u16", 1, "Battery capacity", "Ah", BATTERY, 0, 2000, 1),
    I("battery_empty_voltage", 0x00CD, "u16", 100, "Empty voltage", "V", BATTERY, 38, 61, 0.1),
    S("zero_export_power", 0x00CE, "i16", 1, "Zero export power", "W", GRID, -200, 500, 1),
    I("battery_equalization_cycle", 0x00CF, "u16", 1, "Equalization every", "d", BATTERY, 0, 90, 1),
    I("battery_equalization_time", 0x00D0, "u16", 2, "Equalization time", "h", BATTERY, 0, 10, 0.5),
    I("battery_temperature_compensation", 0x00D1, "i16", 1, "Temperature compensation", "mV/°C", BATTERY, 0, 50, 1),
    S("max_charge_current", 0x00D2, "u16", 1, "Maximum charge current", "A", BATTERY, 0, 240, 1),
    S("max_discharge_current", 0x00D3, "u16", 1, "Maximum discharge current", "A", BATTERY, 0, 240, 1),
    S("battery_mode", 0x00D5, "enum", 1, "Battery management", channel=BATTERY, enum=BATTERY_MODES),
    S("battery_wake_up", 0x00D6, "flag", 1, "Battery wake-up", channel=BATTERY),
    I("battery_resistance", 0x00D7, "u16", 1, "Battery resistance", "mΩ", BATTERY, 0, 6000, 1),
    I("battery_efficiency", 0x00D8, "u16", 10, "Charging efficiency", "%", BATTERY, 0, 100, 0.1),
    S("battery_shutdown_soc", 0x00D9, "u16", 1, "Battery shutdown level", "%", BATTERY, 0, 100, 1),
    S("battery_restart_soc", 0x00DA, "u16", 1, "Battery restart level", "%", BATTERY, 0, 100, 1),
    S("battery_low_soc", 0x00DB, "u16", 1, "Battery low level", "%", BATTERY, 0, 100, 1),
    S("battery_shutdown_voltage", 0x00DC, "u16", 100, "Battery shutdown voltage", "V", BATTERY, 38, 61, 0.1),
    S("battery_restart_voltage", 0x00DD, "u16", 100, "Battery restart voltage", "V", BATTERY, 38, 61, 0.1),
    S("battery_low_voltage", 0x00DE, "u16", 100, "Battery low voltage", "V", BATTERY, 38, 61, 0.1),
    S("generator_run_time", 0x00DF, "u16", 10, "Generator running time", "h", GENERATOR, 0, 24, 0.1),
    S("generator_cooling_time", 0x00E0, "u16", 10, "Generator cooling time", "h", GENERATOR, 0, 24, 0.1),
    S("generator_charge_start_voltage", 0x00E1, "u16", 100, "Generator charging starts below (voltage)", "V", BATTERY,
      0, 63, 0.1),
    S("generator_charge_start_soc", 0x00E2, "u16", 1, "Generator charging starts below", "%", BATTERY, 0, 100, 1),
    S("generator_charge_current", 0x00E3, "u16", 1, "Generator charging current", "A", BATTERY, 0, 240, 1),
    S("grid_charge_start_voltage", 0x00E4, "u16", 100, "Grid charging starts below (voltage)", "V", BATTERY, 0, 63, 0.1),
    S("grid_charge_start_soc", 0x00E5, "u16", 1, "Grid charging starts below", "%", BATTERY, 0, 100, 1),
    S("grid_charge_current", 0x00E6, "u16", 1, "Grid charging current", "A", BATTERY, 0, 240, 1),
    S("generator_charge", 0x00E7, "flag", 1, "Charge from the generator", channel=BATTERY),
    S("grid_charge", 0x00E8, "flag", 1, "Charge from the grid", channel=BATTERY),
    I("io_mode", 0x00EB, "enum", 1, "GEN port use", channel=GENERATOR, enum=IO_MODES),
    S("smartload_off_voltage", 0x00EC, "u16", 100, "SmartLoad off below (voltage)", "V", GENERATOR, 38, 63, 0.1),
    S("smartload_off_soc", 0x00ED, "u16", 1, "SmartLoad off below", "%", GENERATOR, 0, 100, 1),
    S("smartload_on_voltage", 0x00EE, "u16", 100, "SmartLoad on above (voltage)", "V", GENERATOR, 38, 63, 0.1),
    S("smartload_on_soc", 0x00EF, "u16", 1, "SmartLoad on above", "%", GENERATOR, 0, 100, 1),
    S("generator_min_pv_power", 0x00F1, "u16", 1, "SmartLoad on with solar power above", "W", GENERATOR, 0, 8000, 10),
    S("charging_signal", 0x00F2, "enum", 1, "Generator start signal", channel=GENERATOR, enum=CHARGING_SIGNALS),
    S("energy_pattern", 0x00F3, "enum", 1, "Energy pattern", channel=BATTERY, enum=ENERGY_PATTERNS),
    S("work_mode", 0x00F4, "enum", 1, "Work mode", channel=GRID, enum=WORK_MODES),
    S("max_sell_power", 0x00F5, "u16", 1, "Maximum sell power", "W", GRID, 0, 12000, 10),
    S("solar_sell", 0x00F7, "flag", 1, "Solar sell", channel=GRID),
    S("microinverter_export_cutoff", 0x0118, "bit", 1, "Microinverter export cut-off", channel=GENERATOR, bit=0),
    S("generator_peak_shaving", 0x0118, "bit", 1, "Generator peak shaving", channel=GENERATOR, bit=4),
    S("grid_peak_shaving", 0x0118, "bit", 1, "Grid peak shaving", channel=GRID, bit=8),
    S("generator_on_grid", 0x0118, "bit", 1, "Generator on grid", channel=GENERATOR, bit=12),
    I("off_grid", 0x0119, "flag", 1, "Off-grid mode", channel=GRID),
    I("grid_reconnect_time", 0x011A, "u16", 1, "Grid reconnection time", "s", GRID, 1, 300, 1),
    I("grid_frequency_setting", 0x011D, "enum", 1, "Grid frequency (setting)", channel=GRID, enum=GRID_FREQUENCIES),
    I("grid_voltage_high", 0x011F, "u16", 10, "Grid voltage protection: high", "V", GRID, 100, 290, 0.1),
    I("grid_voltage_low", 0x0120, "u16", 10, "Grid voltage protection: low", "V", GRID, 100, 290, 0.1),
    I("grid_frequency_high", 0x0121, "u16", 100, "Grid frequency protection: high", "Hz", GRID, 45, 65, 0.01),
    I("grid_frequency_low", 0x0122, "u16", 100, "Grid frequency protection: low", "Hz", GRID, 45, 65, 0.01),
    I("generator_grid_side", 0x0123, "flag", 1, "Generator on the grid input", channel=GENERATOR),
    S("generator_peak_power", 0x0124, "u16", 1, "Generator peak shaving power", "W", GENERATOR, 0, 22000, 10),
    S("grid_peak_power", 0x0125, "u16", 1, "Grid peak shaving power", "W", GRID, 0, 12000, 10),
    # the BMS's own values (a lithium battery that talks to the inverter)
    R("bms_charge_voltage", 0x0138, "u16", 100, "BMS charging voltage", "V", BATTERY),
    R("bms_discharge_voltage", 0x0139, "u16", 100, "BMS discharging voltage", "V", BATTERY),
    R("bms_charge_current", 0x013A, "u16", 1, "BMS charging current limit", "A", BATTERY),
    R("bms_discharge_current", 0x013B, "u16", 1, "BMS discharging current limit", "A", BATTERY),
    R("bms_soc", 0x013C, "u16", 1, "BMS state of charge", "%", BATTERY),
    R("bms_voltage", 0x013D, "u16", 100, "BMS voltage", "V", BATTERY),
    R("bms_current", 0x013E, "i16", 1, "BMS current", "A", BATTERY),
    R("bms_max_charge_current", 0x0140, "u16", 1, "BMS maximum charging current", "A", BATTERY),
    R("bms_max_discharge_current", 0x0141, "u16", 1, "BMS maximum discharging current", "A", BATTERY),
    R("battery_alarm", 0x0142, "flag", 1, "Battery alarm", channel=BATTERY),
    R("battery_fault", 0x0143, "flag", 1, "Battery fault", channel=BATTERY),
    R("bms_flags", 0x0144, "u16", 1, "BMS other flags", channel=BATTERY),
    I("bms_type", 0x0145, "enum", 1, "BMS protocol", channel=BATTERY, enum=BMS_TYPES),
    I("meter", 0x0146, "bit", 1, "Energy meter", channel=GRID, bit=0),
    I("ac_coupling", 0x0146, "bits", 1, "AC coupling", channel=GENERATOR, enum=AC_COUPLING_1),
    I("generator_input", 0x0146, "bit", 1, "Generator input", channel=GENERATOR, bit=13),
]
HYBRID1_PROGRAMS = {"time": 0x00FA, "power": 0x0100, "voltage": 0x0106, "soc": 0x010C, "charge": 0x0112}
HYBRID1_TOU = 0x00F8


# ---- three-phase hybrid (SG0xLP3 low-voltage, SG01HP3 high-voltage) ------------------------------------------------

HYBRID3 = [
    *_info((0x000E, 0x000F, 0x000B), (0x0011, 0x0012, 0x0010), 0x0016, (
        R("mcu_board_version", 0x000A, "version", 1, "MCU board version", every="info"),
        R("afci_version", 0x000C, "version", 1, "AFCI version", every="info"),
        R("mcu_version", 0x000D, "version", 1, "MCU version", every="info"),
        R("self_check", 0x0024, "enum", 1, "Self-check", enum=SELF_CHECK, every="info"))),
    R("rated_power", (0x0014, 0x0015), "u32", 10, "Rated power", "W", every="info"),
    I("self_check_time", 0x003D, "u16", 1, "Self-check time", "s", low=0, high=1000, step=1),
    S("clock", (0x003E, 0x003F, 0x0040), "clock", 1, "Inverter clock (YYYY-MM-DD HH:MM:SS)"),
    S("inverter_on", 0x0050, "flag", 1, "Inverter running", on=1, off=2),
    I("battery_type", 0x0062, "enum", 1, "Battery type", channel=BATTERY, enum=BATTERY_TYPES),
    I("battery_equalization_voltage", 0x0063, "u16", 100, "Equalization voltage", "V", BATTERY, 38, 800, 0.1, hv=10),
    I("battery_absorption_voltage", 0x0064, "u16", 100, "Absorption voltage", "V", BATTERY, 38, 800, 0.1, hv=10),
    I("battery_float_voltage", 0x0065, "u16", 100, "Float voltage", "V", BATTERY, 38, 800, 0.1, hv=10),
    S("battery_capacity", 0x0066, "u16", 1, "Battery capacity", "Ah", BATTERY, 0, 2000, 1),
    I("battery_empty_voltage", 0x0067, "u16", 100, "Empty voltage", "V", BATTERY, 38, 800, 0.1, hv=10),
    S("zero_export_power", 0x0068, "i16", 1, "Zero export power", "W", GRID, -200, 500, 1, hv=0.1),
    I("battery_equalization_cycle", 0x0069, "u16", 1, "Equalization every", "d", BATTERY, 0, 90, 1),
    I("battery_equalization_time", 0x006A, "u16", 2, "Equalization time", "h", BATTERY, 0, 10, 0.5),
    I("battery_temperature_compensation", 0x006B, "i16", 1, "Temperature compensation", "mV/°C", BATTERY, 0, 50, 1),
    S("max_charge_current", 0x006C, "u16", 1, "Maximum charge current", "A", BATTERY, 0, 350, 1),
    S("max_discharge_current", 0x006D, "u16", 1, "Maximum discharge current", "A", BATTERY, 0, 350, 1),
    S("battery_mode", 0x006F, "enum", 1, "Battery management", channel=BATTERY, enum=BATTERY_MODES),
    I("battery_resistance", 0x0071, "u16", 1, "Battery resistance", "mΩ", BATTERY, 0, 6000, 1),
    I("battery_efficiency", 0x0072, "u16", 10, "Charging efficiency", "%", BATTERY, 0, 100, 0.1),
    S("battery_shutdown_soc", 0x0073, "u16", 1, "Battery shutdown level", "%", BATTERY, 0, 100, 1),
    S("battery_restart_soc", 0x0074, "u16", 1, "Battery restart level", "%", BATTERY, 0, 100, 1),
    S("battery_low_soc", 0x0075, "u16", 1, "Battery low level", "%", BATTERY, 0, 100, 1),
    S("battery_shutdown_voltage", 0x0076, "u16", 100, "Battery shutdown voltage", "V", BATTERY, 38, 800, 0.1, hv=10),
    S("battery_restart_voltage", 0x0077, "u16", 100, "Battery restart voltage", "V", BATTERY, 38, 800, 0.1, hv=10),
    S("battery_low_voltage", 0x0078, "u16", 100, "Battery low voltage", "V", BATTERY, 38, 800, 0.1, hv=10),
    S("generator_run_time", 0x0079, "u16", 10, "Generator running time", "h", GENERATOR, 0, 24, 0.1),
    S("generator_cooling_time", 0x007A, "u16", 10, "Generator cooling time", "h", GENERATOR, 0, 24, 0.1),
    S("generator_charge_start_voltage", 0x007B, "u16", 100, "Generator charging starts below (voltage)", "V", BATTERY,
      0, 800, 0.1, hv=10),
    S("generator_charge_start_soc", 0x007C, "u16", 1, "Generator charging starts below", "%", BATTERY, 0, 100, 1),
    S("generator_charge_current", 0x007D, "u16", 1, "Generator charging current", "A", BATTERY, 0, 240, 1),
    S("grid_charge_start_voltage", 0x007E, "u16", 100, "Grid charging starts below (voltage)", "V", BATTERY, 0, 800, 0.1,
      hv=10),
    S("grid_charge_start_soc", 0x007F, "u16", 1, "Grid charging starts below", "%", BATTERY, 0, 100, 1),
    S("grid_charge_current", 0x0080, "u16", 1, "Grid charging current", "A", BATTERY, 0, 350, 1),
    S("generator_charge", 0x0081, "bit", 1, "Charge from the generator", channel=BATTERY, bit=0),
    S("battery_wake_up", 0x0081, "bit", 1, "Battery wake-up", channel=BATTERY, bit=8),
    S("grid_charge", 0x0082, "flag", 1, "Charge from the grid", channel=BATTERY),
    I("generator_input", 0x0084, "flag", 1, "Generator input", channel=GENERATOR),
    I("io_mode", 0x0085, "enum", 1, "GEN port use", channel=GENERATOR, enum=IO_MODES),
    S("smartload_off_voltage", 0x0086, "u16", 100, "SmartLoad off below (voltage)", "V", GENERATOR, 38, 800, 0.1, hv=10),
    S("smartload_off_soc", 0x0087, "u16", 1, "SmartLoad off below", "%", GENERATOR, 0, 100, 1),
    S("smartload_on_voltage", 0x0088, "u16", 100, "SmartLoad on above (voltage)", "V", GENERATOR, 38, 800, 0.1, hv=10),
    S("smartload_on_soc", 0x0089, "u16", 1, "SmartLoad on above", "%", GENERATOR, 0, 100, 1),
    I("grid_voltage_setting", 0x008A, "enum", 1, "Grid voltage (setting)", channel=GRID, enum=GRID_VOLTAGES),
    S("generator_min_pv_power", 0x008B, "u16", 1, "SmartLoad on with solar power above", "W", GENERATOR, 0, 8000, 10),
    S("charging_signal", 0x008C, "enum", 1, "Generator start signal", channel=GENERATOR, enum=CHARGING_SIGNALS),
    S("energy_pattern", 0x008D, "enum", 1, "Energy pattern", channel=BATTERY, enum=ENERGY_PATTERNS),
    S("work_mode", 0x008E, "enum", 1, "Work mode", channel=GRID, enum=WORK_MODES),
    S("max_sell_power", 0x008F, "u16", 1, "Maximum sell power", "W", GRID, 0, 80000, 10, hv=0.1),
    S("solar_sell", 0x0091, "flag", 1, "Solar sell", channel=GRID),
    S("microinverter_export_cutoff", 0x00B2, "bit", 1, "Microinverter export cut-off", channel=GENERATOR, bit=0),
    S("generator_peak_shaving", 0x00B2, "bit", 1, "Generator peak shaving", channel=GENERATOR, bit=2),
    S("grid_peak_shaving", 0x00B2, "bit", 1, "Grid peak shaving", channel=GRID, bit=4),
    S("generator_on_grid", 0x00B2, "bit", 1, "Generator on grid", channel=GENERATOR, bit=6),
    I("off_grid", 0x00B3, "flag", 1, "Off-grid mode", channel=GRID),
    I("grid_reconnect_time", 0x00B4, "u16", 1, "Grid reconnection time", "s", GRID, 1, 300, 1),
    I("grid_frequency_setting", 0x00B7, "enum", 1, "Grid frequency (setting)", channel=GRID, enum=GRID_FREQUENCIES),
    I("grid_voltage_high", 0x00B9, "u16", 10, "Grid voltage protection: high", "V", GRID, 100, 290, 0.1),
    I("grid_voltage_low", 0x00BA, "u16", 10, "Grid voltage protection: low", "V", GRID, 100, 290, 0.1),
    I("grid_frequency_high", 0x00BB, "u16", 100, "Grid frequency protection: high", "Hz", GRID, 45, 65, 0.01),
    I("grid_frequency_low", 0x00BC, "u16", 100, "Grid frequency protection: low", "Hz", GRID, 45, 65, 0.01),
    I("generator_grid_side", 0x00BD, "flag", 1, "Generator on the grid input", channel=GENERATOR),
    S("generator_peak_power", 0x00BE, "u16", 1, "Generator peak shaving power", "W", GENERATOR, 0, 22000, 10, hv=0.1),
    S("grid_peak_power", 0x00BF, "u16", 1, "Grid peak shaving power", "W", GRID, 0, 80000, 10, hv=0.1),
    R("bms_charge_voltage", 0x00D2, "u16", 100, "BMS charging voltage", "V", BATTERY, hv=10),
    R("bms_discharge_voltage", 0x00D3, "u16", 100, "BMS discharging voltage", "V", BATTERY, hv=10),
    R("bms_charge_current", 0x00D4, "u16", 1, "BMS charging current limit", "A", BATTERY),
    R("bms_discharge_current", 0x00D5, "u16", 1, "BMS discharging current limit", "A", BATTERY),
    R("bms_soc", 0x00D6, "u16", 1, "BMS state of charge", "%", BATTERY),
    R("bms_voltage", 0x00D7, "u16", 100, "BMS voltage", "V", BATTERY, hv=10),
    R("bms_current", 0x00D8, "i16", 1, "BMS current", "A", BATTERY, hv=10),
    R("bms_max_charge_current", 0x00DA, "u16", 1, "BMS maximum charging current", "A", BATTERY),
    R("bms_max_discharge_current", 0x00DB, "u16", 1, "BMS maximum discharging current", "A", BATTERY),
    R("battery_alarm", 0x00DC, "flag", 1, "Battery alarm", channel=BATTERY),
    R("battery_fault", 0x00DD, "flag", 1, "Battery fault", channel=BATTERY),
    R("bms_flags", 0x00DE, "u16", 1, "BMS other flags", channel=BATTERY),
    I("bms_type", 0x00DF, "enum", 1, "BMS protocol", channel=BATTERY, enum=BMS_TYPES),
    S("grid_max_export_power", 0x00E7, "u16", 0.1, "Grid maximum export power", "W", GRID, 0, 80000, 10),
    S("grid_max_import_power", 0x00E9, "u16", 0.1, "Grid maximum import power", "W", GRID, 0, 80000, 10),
    I("ac_coupling", 0x00EA, "bits", 1, "AC coupling", channel=GENERATOR, enum=AC_COUPLING_3),
    I("export_asymmetry", 0x00ED, "flag", 1, "Export asymmetric per phase", channel=GRID),
    S("max_solar_power", 0x0154, "u16", 1, "Maximum solar power", "W", low=0, high=128000, step=10, hv=0.1),
    I("mppt_scanning", 0x0155, "bit", 1, "MPPT multi-point scanning", bit=2),
    *_state_alarms(0x01F4, 0x0229, 0x022B),
    R("battery_day_charge", 0x0202, "u16", 10, "Battery charged today", "kWh", BATTERY, "main"),
    R("battery_day_discharge", 0x0203, "u16", 10, "Battery discharged today", "kWh", BATTERY, "main"),
    R("battery_total_charge", (0x0204, 0x0205), "u32", 10, "Battery charged in total", "kWh", BATTERY),
    R("battery_total_discharge", (0x0206, 0x0207), "u32", 10, "Battery discharged in total", "kWh", BATTERY),
    R("grid_day_import", 0x0208, "u16", 10, "Imported today", "kWh", GRID, "main"),
    R("grid_day_export", 0x0209, "u16", 10, "Exported today", "kWh", GRID, "main"),
    R("grid_total_import", (0x020A, 0x020B), "u32", 10, "Imported in total", "kWh", GRID),
    R("grid_total_export", (0x020C, 0x020D), "u32", 10, "Exported in total", "kWh", GRID),
    R("load_day", 0x020E, "u16", 10, "House consumption today", "kWh"),
    R("load_total", (0x020F, 0x0210), "u32", 10, "House consumption in total", "kWh"),
    R("daily_yield", 0x0211, "u16", 10, "Today's PV yield", "kWh", category="main"),
    R("total_yield", (0x0216, 0x0217), "u32", 10, "Total PV yield", "kWh"),
    R("generator_day_energy", 0x0218, "u16", 10, "Generator energy today", "kWh", GENERATOR, hv=1),
    R("generator_total_energy", (0x0219, 0x021A), "u32", 10, "Generator energy in total", "kWh", GENERATOR, hv=1),
    R("dc_temperature", 0x021C, "t10", 1, "DC-side temperature", "°C"),
    R("ac_temperature", 0x021D, "t10", 1, "AC-side temperature", "°C"),
    R("power_on", 0x0227, "flag", 1, "Inverter powered on"),
    R("relays", 0x0228, "enum", 1, "Relays closed", enum=RELAYS),
    R("grid_connected", 0x0228, "bit", 1, "Grid connected", channel=GRID, category="main", bit=2),
    R("generator_running", 0x0228, "bit", 1, "Generator running", channel=GENERATOR, category="main", bit=3),
    R("battery_temperature", 0x024A, "t10", 1, "Battery temperature", "°C", BATTERY),
    R("battery_voltage", 0x024B, "u16", 100, "Battery voltage", "V", BATTERY, hv=10),
    R("battery_soc", 0x024C, "u16", 1, "Battery", "%", BATTERY, "main"),
    R("battery_power", 0x024E, "i16", 1, "Battery power (+ discharge, − charge)", "W", BATTERY, "main", hv=0.1),
    R("battery_current", 0x024F, "i16", 100, "Battery current", "A", BATTERY),
    R("battery_corrected_capacity", 0x0250, "u16", 1, "Battery corrected capacity", "Ah", BATTERY),
    R("grid_voltage_a", 0x0256, "u16", 10, "Grid L1 voltage", "V", GRID),
    R("grid_voltage_b", 0x0257, "u16", 10, "Grid L2 voltage", "V", GRID),
    R("grid_voltage_c", 0x0258, "u16", 10, "Grid L3 voltage", "V", GRID),
    R("internal_ct1_power", (0x025C, 0x02BC), "i32", 1, "Internal CT L1 power", "W", GRID),
    R("internal_ct2_power", (0x025D, 0x02BD), "i32", 1, "Internal CT L2 power", "W", GRID),
    R("internal_ct3_power", (0x025E, 0x02BE), "i32", 1, "Internal CT L3 power", "W", GRID),
    R("internal_power", (0x025F, 0x02BF), "i32", 1, "Internal CT power", "W", GRID),
    R("grid_frequency", 0x0261, "u16", 100, "Grid frequency", "Hz", GRID),
    R("internal_ct1_current", 0x0262, "i16", 100, "Internal CT L1 current", "A", GRID),
    R("internal_ct2_current", 0x0263, "i16", 100, "Internal CT L2 current", "A", GRID),
    R("internal_ct3_current", 0x0264, "i16", 100, "Internal CT L3 current", "A", GRID),
    R("external_ct1_current", 0x0265, "i16", 100, "External CT L1 current", "A", GRID),
    R("external_ct2_current", 0x0266, "i16", 100, "External CT L2 current", "A", GRID),
    R("external_ct3_current", 0x0267, "i16", 100, "External CT L3 current", "A", GRID),
    R("external_ct1_power", (0x0268, 0x02C1), "i32", 1, "External CT L1 power", "W", GRID),
    R("external_ct2_power", (0x0269, 0x02C2), "i32", 1, "External CT L2 power", "W", GRID),
    R("external_ct3_power", (0x026A, 0x02C3), "i32", 1, "External CT L3 power", "W", GRID),
    R("external_power", (0x026B, 0x02C4), "i32", 1, "External CT power", "W", GRID),
    R("grid_power_factor", 0x026D, "i16", 10, "Grid power factor", "%", GRID),
    R("grid_power_a", (0x026E, 0x02AF), "i32", 1, "Grid L1 power", "W", GRID),
    R("grid_power_b", (0x026F, 0x02B0), "i32", 1, "Grid L2 power", "W", GRID),
    R("grid_power_c", (0x0270, 0x02B1), "i32", 1, "Grid L3 power", "W", GRID),
    R("grid_power", (0x0271, 0x02B2), "i32", 1, "Grid power (+ import, − export)", "W", GRID, "main"),
    R("output_voltage_l1", 0x0273, "u16", 10, "Output L1 voltage", "V"),
    R("output_voltage_l2", 0x0274, "u16", 10, "Output L2 voltage", "V"),
    R("output_voltage_l3", 0x0275, "u16", 10, "Output L3 voltage", "V"),
    R("output_current_l1", 0x0276, "i16", 100, "Output L1 current", "A"),
    R("output_current_l2", 0x0277, "i16", 100, "Output L2 current", "A"),
    R("output_current_l3", 0x0278, "i16", 100, "Output L3 current", "A"),
    R("output_power_l1", (0x0279, 0x02B3), "i32", 1, "Output L1 power", "W"),
    R("output_power_l2", (0x027A, 0x02B4), "i32", 1, "Output L2 power", "W"),
    R("output_power_l3", (0x027B, 0x02B5), "i32", 1, "Output L3 power", "W"),
    R("inverter_power", (0x027C, 0x02B6), "i32", 1, "Inverter output power", "W"),
    R("output_frequency", 0x027E, "u16", 100, "Output frequency", "Hz"),
    R("ups_power_l1", (0x0280, 0x02B8), "i32", 1, "Backup output L1 power", "W"),
    R("ups_power_l2", (0x0281, 0x02B9), "i32", 1, "Backup output L2 power", "W"),
    R("ups_power_l3", (0x0282, 0x02BA), "i32", 1, "Backup output L3 power", "W"),
    R("ups_power", (0x0283, 0x02BB), "i32", 1, "Backup output power", "W"),
    R("load_voltage_l1", 0x0284, "u16", 10, "Load L1 voltage", "V"),
    R("load_voltage_l2", 0x0285, "u16", 10, "Load L2 voltage", "V"),
    R("load_voltage_l3", 0x0286, "u16", 10, "Load L3 voltage", "V"),
    R("load_power_a", (0x028A, 0x0290), "i32", 1, "House consumption L1", "W"),
    R("load_power_b", (0x028B, 0x0291), "i32", 1, "House consumption L2", "W"),
    R("load_power_c", (0x028C, 0x0292), "i32", 1, "House consumption L3", "W"),
    R("load_power", (0x028D, 0x0293), "i32", 1, "House consumption", "W", category="main"),
    R("load_frequency", 0x028F, "u16", 100, "Load frequency", "Hz"),
    R("generator_voltage_l1", 0x0295, "u16", 10, "Generator L1 voltage", "V", GENERATOR),
    R("generator_voltage_l2", 0x0296, "u16", 10, "Generator L2 voltage", "V", GENERATOR),
    R("generator_voltage_l3", 0x0297, "u16", 10, "Generator L3 voltage", "V", GENERATOR),
    R("generator_power_l1", (0x0298, 0x029C), "i32", 1, "Generator L1 power", "W", GENERATOR),
    R("generator_power_l2", (0x0299, 0x029D), "i32", 1, "Generator L2 power", "W", GENERATOR),
    R("generator_power_l3", (0x029A, 0x029E), "i32", 1, "Generator L3 power", "W", GENERATOR),
    R("generator_power", (0x029B, 0x029F), "i32", 1, "Generator power", "W", GENERATOR, "main"),
    *_pv(4, 0x02A4, 0x02A0, hv_power=0.1),
    *_pv(4, 0x02CF, None, first=5),
    *(R("pv%d_power" % n, 0x02D7 + n - 5, "u16", 1, "PV%d power" % n, "W", hv=0.1) for n in range(5, 9)),
]
HYBRID3_PROGRAMS = {"time": 0x0094, "power": 0x009A, "voltage": 0x00A0, "soc": 0x00A6, "charge": 0x00AC}
HYBRID3_TOU = 0x0092


def _fix_pv_high(fields):
    """PV5–8 of a three-phase hybrid: their voltages and currents are in two rows (0x02CF.. and 0x02D3..), not paired."""
    found = []
    for field in fields:
        if field.id in ("pv%d_voltage" % n for n in range(5, 9)):
            n = int(field.id[2])
            field = field._replace(words=0x02CF + n - 5)
        elif field.id in ("pv%d_current" % n for n in range(5, 9)):
            n = int(field.id[2])
            field = field._replace(words=0x02D3 + n - 5)
        found.append(field)
    return found


HYBRID3 = _fix_pv_high(HYBRID3)


def pack_fields(n: int) -> list[Field]:
    """Battery pack n (1–20) of a three-phase hybrid: its BMS's values, on channel 10 + n."""
    base, channel = PACK_START + PACK_STRIDE * (n - 1), PACK_CHANNEL + n
    ids = lambda name: "pack%d_%s" % (n, name)  # noqa: E731
    return [
        R(ids("serial"), tuple(range(base, base + 8)), "text_swapped", 1, "Serial number", channel=channel, every="packs"),
        R(ids("voltage"), base + 8, "u16", 10, "Voltage", "V", channel, "main", every="packs"),
        R(ids("current"), base + 9, "i16", 10, "Current", "A", channel, "main", every="packs"),
        R(ids("temperature"), base + 10, "u16", 10, "Temperature", "°C", channel, every="packs"),
        R(ids("max_cell_temperature"), base + 11, "u16", 10, "Highest cell temperature", "°C", channel, every="packs"),
        R(ids("min_cell_temperature"), base + 12, "u16", 10, "Lowest cell temperature", "°C", channel, every="packs"),
        R(ids("mos_temperature"), base + 13, "u16", 10, "MOSFET temperature", "°C", channel, every="packs"),
        R(ids("soc"), base + 15, "u16", 10, "State of charge", "%", channel, "main", every="packs"),
        R(ids("soh"), base + 16, "u16", 10, "State of health", "%", channel, "main", every="packs"),
        R(ids("capacity"), base + 18, "u16", 10, "Capacity", "Ah", channel, every="packs"),
        R(ids("max_cell_voltage"), base + 22, "u16", 1000, "Highest cell voltage", "V", channel, every="packs"),
        R(ids("min_cell_voltage"), base + 23, "u16", 1000, "Lowest cell voltage", "V", channel, every="packs"),
        R(ids("cycles"), base + 24, "u16", 1, "Charge cycles", channel=channel, every="packs"),
        R(ids("mos"), base + 25, "u16", 1, "MOSFET state", channel=channel, every="packs"),
        R(ids("alarm"), (base + 26, base + 27), "flag", 1, "Alarm", channel=channel, every="packs"),
        R(ids("fault"), (base + 28, base + 29), "flag", 1, "Fault", channel=channel, every="packs"),
        R(ids("software_version"), base + 30, "version", 1, "Software version", channel=channel, every="packs"),
        R(ids("hardware_version"), base + 31, "version", 1, "Hardware version", channel=channel, every="packs"),
    ]


# ---- string inverter (SUN-…K-G0x) ---------------------------------------------------------------------------------

STRING = [
    *_info((0x000D, 0x000C, 0x000B), (0x000E, 0x000A), 0x0012, (
        R("rated_phase", 0x0008, "u16", 1, "Rated phase", every="info"),
        R("chip_type", 0x0009, "u16", 1, "Chip type", every="info"))),
    R("rated_power", (0x0010, 0x0011), "u32", 10, "Rated power", "W", every="info"),
    I("self_check_time", 0x0015, "u16", 1, "Self-check time", "s", low=0, high=1000, step=1),
    S("clock", (0x0016, 0x0017, 0x0018), "clock", 1, "Inverter clock (YYYY-MM-DD HH:MM:SS)"),
    S("inverter_on", 0x002B, "flag", 1, "Inverter running", on=1, off=2),
    *_state_alarms(0x003B, 0x0065, 0x0067),
    R("daily_yield", 0x003C, "u16", 10, "Today's yield", "kWh", category="main"),
    R("total_yield", (0x003F, 0x0040), "u32", 10, "Total yield", "kWh"),
    R("grid_voltage_ab", 0x0046, "u16", 10, "Grid L1–L2 voltage", "V"),
    R("grid_voltage_bc", 0x0047, "u16", 10, "Grid L2–L3 voltage", "V"),
    R("grid_voltage_ca", 0x0048, "u16", 10, "Grid L3–L1 voltage", "V"),
    R("grid_voltage_a", 0x0049, "u16", 10, "Grid L1 voltage", "V"),
    R("grid_voltage_b", 0x004A, "u16", 10, "Grid L2 voltage", "V"),
    R("grid_voltage_c", 0x004B, "u16", 10, "Grid L3 voltage", "V"),
    R("grid_current_a", 0x004C, "i16", 10, "Grid L1 current", "A"),
    R("grid_current_b", 0x004D, "i16", 10, "Grid L2 current", "A"),
    R("grid_current_c", 0x004E, "i16", 10, "Grid L3 current", "A"),
    R("grid_frequency", 0x004F, "u16", 100, "Grid frequency", "Hz"),
    R("output_ac_power", (0x0050, 0x0051), "u32", 10, "Output AC power", "W"),
    R("input_power", (0x0052, 0x0053), "u32", 10, "Input power", "W"),
    R("apparent_power", (0x0054, 0x0055), "u32", 10, "Output apparent power", "VA"),
    R("active_power", (0x0056, 0x0057), "u32", 10, "Output power", "W", category="main"),
    R("reactive_power", (0x0058, 0x0059), "u32", 10, "Output reactive power", "var"),
    R("dc_temperature", 0x005A, "t10", 1, "DC-side temperature", "°C"),
    R("ac_temperature", 0x005B, "t10", 1, "AC-side temperature", "°C"),
    *_pv(4, 0x006D, None),
    R("meter_load_power", (0x00C6, 0x00C7), "i32", 1, "House consumption (meter)", "W"),
    R("meter_load_day", 0x00C8, "u16", 100, "House consumption today (meter)", "kWh"),
    R("meter_load_total", (0x00C9, 0x00CA), "u32", 10, "House consumption in total (meter)", "kWh"),
    R("meter_grid_power", (0x00CB, 0x00CC), "i32", 1, "Grid power (meter)", "W"),
    R("meter_day_export", 0x00CD, "u16", 100, "Exported today (meter)", "kWh"),
    R("meter_total_export", (0x00CE, 0x00CF), "u32", 10, "Exported in total (meter)", "kWh"),
    R("meter_day_import", 0x00D0, "u16", 100, "Imported today (meter)", "kWh"),
    R("meter_total_import", (0x00D1, 0x00D2), "u32", 10, "Imported in total (meter)", "kWh"),
]


# ---- microinverter (SUN-M…G3/G4, SUN600/800G3) --------------------------------------------------------------------

EEPROM_ACTIONS = {"init_control_eeprom": (1, "Initialize the control board's EEPROM"),
                  "init_communication_eeprom": (2, "Initialize the communication board's EEPROM")}
EEPROM = 0x0036

MICRO = [
    *_info((0x000D, 0x000C, 0x000B), (0x000E, 0x000A), 0x0012, (
        R("device_flags", 0x0008, "u16", 1, "Device flags", every="info"),
        R("chip_type", 0x0009, "u16", 1, "Chip type", every="info"))),
    R("rated_power", (0x0010, 0x0011), "u32", 10, "Rated power", "W", every="info"),
    I("self_check_time", 0x0015, "u16", 1, "Self-check time", "s", low=0, high=1000, step=1),
    S("clock", (0x0016, 0x0017, 0x0018), "clock", 1, "Inverter clock (YYYY-MM-DD HH:MM:SS)"),
    I("grid_voltage_high", 0x001B, "u16", 10, "Grid voltage protection: high", "V", low=160, high=550, step=0.1),
    I("grid_voltage_low", 0x001C, "u16", 10, "Grid voltage protection: low", "V", low=160, high=550, step=0.1),
    I("grid_frequency_high", 0x001D, "u16", 100, "Grid frequency protection: high", "Hz", low=45, high=65, step=0.01),
    I("grid_frequency_low", 0x001E, "u16", 100, "Grid frequency protection: low", "Hz", low=45, high=65, step=0.01),
    I("over_frequency_start", 0x0022, "u16", 100, "Over-frequency power reduction from", "Hz", low=45, high=65, step=0.01),
    I("over_frequency_reduction", 0x0023, "u16", 1, "Over-frequency power reduction", "%", low=0, high=100, step=1),
    I("power_factor", 0x0027, "i16", 1000, "Power factor", low=-1, high=1, step=0.001),
    S("active_power_limit", 0x0028, "u16", 10, "Output power limit", "%", low=0, high=120, step=0.1),
    S("inverter_on", 0x002B, "flag", 1, "Inverter running", on=1, off=2),
    I("island_protection", 0x002E, "flag", 1, "Anti-islanding protection"),
    I("soft_start", 0x002F, "flag", 1, "Soft start"),
    I("gfdi", 0x0030, "flag", 1, "Ground fault detection (GFDI)"),
    I("over_frequency_derating", 0x0031, "flag", 1, "Over-frequency power reduction on"),
    I("riso", 0x0032, "flag", 1, "Insulation resistance check (RISO)"),
    *_state_alarms(0x003B, 0x0065, 0x0067),
    R("daily_yield", 0x003C, "u16", 10, "Today's yield", "kWh", category="main"),
    R("total_yield", (0x003F, 0x0040), "u32", 10, "Total yield", "kWh"),
    *(R("pv%d_day_yield" % (n + 1), 0x0041 + n, "u16", 10, "PV%d yield today" % (n + 1), "kWh") for n in range(4)),
    *(R("pv%d_total_yield" % (n + 1), word, "u16", 10, "PV%d yield in total" % (n + 1), "kWh")
      for n, word in enumerate((0x0045, 0x0047, 0x004A, 0x004D))),
    R("grid_voltage", 0x0049, "u16", 10, "Grid voltage", "V"),
    R("grid_current", 0x004C, "i16", 10, "Grid current", "A"),
    R("grid_frequency", 0x004F, "u16", 100, "Grid frequency", "Hz"),
    R("active_power", (0x0056, 0x0057), "u32", 10, "Output power", "W", category="main"),
    R("temperature", 0x005A, "t100", 1, "Temperature", "°C"),
    *_pv(4, 0x006D, None),
]

FIELDS = {"hybrid1": HYBRID1, "hybrid3": HYBRID3, "string": STRING, "micro": MICRO}
PROGRAMS = {"hybrid1": HYBRID1_PROGRAMS, "hybrid3": HYBRID3_PROGRAMS}
TOU = {"hybrid1": HYBRID1_TOU, "hybrid3": HYBRID3_TOU}
