# Fronius inverter – comparison notes

[Magyar változat](NOTES.hu.md)

Fronius inverters on the local network: the Gen24 / Gen24 Plus / Tauro (with a built-in web server) and the older Symo, Primo,
Galvo, Eco with a Datamanager card (one Datamanager sees several inverters, a Smart Meter and an Ohmpilot too).
Reading over the **Solar API** (HTTP/JSON, read only), writing (power limit, battery limits) over **Modbus TCP**
(SunSpec models).

## Sources

1. **Fronius Solar API V1** (the maker's description, 42,0410,2012): `/solar_api/GetAPIVersion.cgi`, then under `/solar_api/v1/`:
   `GetPowerFlowRealtimeData.fcgi`, `GetInverterInfo.cgi`,
   `GetInverterRealtimeData.cgi?Scope=Device&DeviceId=<n>&DataCollection=CommonInverterData`,
   `GetMeterRealtimeData.cgi?Scope=System`, `GetStorageRealtimeData.cgi?Scope=System`,
   `GetOhmPilotRealtimeData.cgi?Scope=System`, `GetLoggerInfo.cgi` (only on a Datamanager). Answer:
   `{"Head": {"Status": {"Code": 0}}, "Body": {"Data": …}}`; the inverter's values are `{"Value", "Unit"}` pairs.
2. **Fronius Modbus TCP & RTU** (Gen24, Tauro, Datamanager) and the **SunSpec** information models: the map begins at register
   40000 (`SunS`), the models follow each other in a chain (id, length). Unit id: the
   inverter is 1 (behind a Datamanager the inverter's number). Models used: 121 (WMax), 123 (immediate control:
   `WMaxLimPct`, `WMaxLimPct_RvrtTms`, `WMaxLim_Ena`), 124 (battery: `WChaMax`, `StorCtl_Mod`, `MinRsvPct`, `OutWRte`,
   `InWRte`, `InOutWRte_RvrtTms`, `ChaGriSet`), 160 (MPPT modules; "modules" 3–4 of the Gen24 Plus are the battery's charging /
   discharging).
3. **Home Assistant `fronius`** (documentation and code, 2026-12, read on the web): entities by source (power flow,
   inverter, meter, battery, Ohmpilot, logger), Modbus writes (AC limit and its enable, battery charge/discharge limit and
   their enables, minimum reserve, charging from the grid, "go back if HA stops"), DHCP discovery (`00:03:AC*`),
   reconfiguring (host, Modbus port). Updates: power flow 10 s, the rest 1 minute; at a fault 3 / 10 minutes.
4. **Known bugs (HA issues, forums):** since Gen24 1.14.1 the Solar API has to be turned on in the web UI; some
   Gen24 firmware redirects to HTTPS with a self-signed certificate; during an update the Gen24 reports 0 Wh of total
   energy; at night the inverter sleeps (the Datamanager answers, the inverter does not); the Symo Datamanager does not
   answer for a minute after switching on.

## Comparison and decisions

| Subject | Home Assistant | We |
|---|---|---|
| Model | one "SolarNet" device, below it inverters, meter, battery, Ohmpilot, MPPT modules as separate devices | **one device, with channels**: 1. system (power flow, logger), 2. meter, 3. battery, 4. Ohmpilot, 5. inverter (further inverters: 6, 7 …, like 5); the MPPT modules on the inverter's channel |
| Version | by the host, logger or inverter | pairing recognises it: whether there is a logger (Datamanager), whether there is a battery (Gen24 Plus); the model comes from this |
| Discovery | DHCP, `00:03:AC*` | **`dhcp` source** from the controller's neighbour table (a new framework source, it sends nothing); by address too |
| Modbus port | a setting (502) | in the address: `host` or `host:1502` |
| Writes | Modbus, writing the enable again, conflict check (charge + discharge < 0) | the same; `invalid_value` at a conflict |
| Going back | option: the limits go back after 3600 s if they are not renewed; it renews them every 15 minutes | the setting lives in the inverter (`RvrtTms` ≠ 0): it does not have to be stored; the driver writes the active limits again every 15 minutes |
| Night | rarer polling at a fault | the sleeping inverter is in the "Sleeping" state, not offline; the daily/total energy stays |
| Fault codes | ~150 codes with text | the same, English text and Hungarian translation (`protocol.ERROR_CODES`) |
| HTTPS redirect | `verify_ssl=False` | we follow it, and don't check the certificate (self-signed, local) |

## Quirks

- Energies come in Wh; with us kWh.
- The signs of the power flow: `P_Grid` > 0 taken, < 0 fed in; `P_Akku` > 0 discharging, < 0 charging; `P_Load` < 0
  consumption.
- During an update the Gen24 gives 0 for the total energy: we leave this out (the last one stays).
- A negative value of `InWRte` / `OutWRte` in model 124 turns the direction round (forced charge / discharge).
- A limit's new value takes effect only by writing the enable again, if the enable is already on.

## Open questions

- **Not tried on a real inverter** (draft).
- For the Modbus writes the installer has to turn on "Modbus TCP" and the option for controlling the inverter over
  Modbus in the Gen24's web UI; the setup text says this.

## Capability survey (2026-12-09)

Measure: HA's `fronius` integration (`../reference/ha-core`, dev branch: sensor 92 keys, binary_sensor 2, number 4,
switch 4, the SunSpec part of `modbus.py` and the renewal in `heartbeat.py`). HA's keys are pyfronius's normalised names, our
driver uses the raw fields of the Solar API and the SunSpec models, so we assigned them to the rows key by key:

| HA entities | Ours | Row |
|---|---|---|
| power flow (`power_photovoltaics`, `power_grid*`, `power_load*`, `power_battery*`, `relative_autonomy`, `relative_self_consumption`, `energy_*`) | Yes | FRO-04 |
| inverter (`power_real_ac`, `current_ac*`, `voltage_ac*`, `frequency_*`, `energy_total*`, `inverter_state`, `state_code`, `state_message`, `error_message`, `status_message`) | Yes | FRO-05, 06 |
| meter (active, apparent, reactive power per phase, power factor, line voltages, `energy_real/reactive_*`, `meter_location_description`) | Yes | FRO-07 |
| storage (`state_of_charge`, `temperature_cell`, `voltage_dc_maximum/minimum_cell`, `storage_energy_*`) | Yes | FRO-08 |
| Ohmpilot (`temperature_channel_1` and the others) | Yes | FRO-09 |
| `modbus_mppt_*`, `mppt`, `energy_total_pv` | Yes | FRO-11 |
| number + switch: `ac_power_limit(_enabled)`, `battery_charge/discharge_power_limit(_enabled)`, `battery_minimum_reserve`, `battery_grid_charging`; `*_reference` | Yes | FRO-12–14 |
| heartbeat (renewing the limits) | Yes | FRO-15 |
| binary_sensor: `backup_mode` (island mode), `battery_standby` | Yes | FRO-04, 08 |

There is no new gap; all 21 FRO rows are "Yes". It has not run on a real inverter yet.
