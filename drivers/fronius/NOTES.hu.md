# Fronius inverter – összevető jegyzet

[English version](NOTES.md)

Fronius inverterek a helyi hálózaton: a Gen24 / Gen24 Plus / Tauro (beépített webszerver) és a régebbi Symo, Primo,
Galvo, Eco egy Datamanager-kártyával (egy Datamanager több invertert, egy Smart Metert és egy Ohmpilotot is lát).
Olvasás a **Solar API**-n (HTTP/JSON, csak olvasható), írás (teljesítménykorlát, akkukorlátok) **Modbus TCP**-n
(SunSpec-modellek).

## Források

1. **Fronius Solar API V1** (gyártói leírás, 42,0410,2012): `/solar_api/GetAPIVersion.cgi`, majd a `/solar_api/v1/`
   alatt: `GetPowerFlowRealtimeData.fcgi`, `GetInverterInfo.cgi`,
   `GetInverterRealtimeData.cgi?Scope=Device&DeviceId=<n>&DataCollection=CommonInverterData`,
   `GetMeterRealtimeData.cgi?Scope=System`, `GetStorageRealtimeData.cgi?Scope=System`,
   `GetOhmPilotRealtimeData.cgi?Scope=System`, `GetLoggerInfo.cgi` (csak Datamanageren). Válasz:
   `{"Head": {"Status": {"Code": 0}}, "Body": {"Data": …}}`; az inverter értékei `{"Value", "Unit"}` párok.
2. **Fronius Modbus TCP & RTU** (Gen24, Tauro, Datamanager) és a **SunSpec** információs modellek: a térkép a 40000-es
   regiszternél kezdődik (`SunS`), a modellek láncban követik egymást (azonosító, hossz). Egység-azonosító: az
   inverter 1 (Datamanager mögött az inverter száma). Használt modellek: 121 (WMax), 123 (azonnali vezérlés:
   `WMaxLimPct`, `WMaxLimPct_RvrtTms`, `WMaxLim_Ena`), 124 (akku: `WChaMax`, `StorCtl_Mod`, `MinRsvPct`, `OutWRte`,
   `InWRte`, `InOutWRte_RvrtTms`, `ChaGriSet`), 160 (MPPT-modulok; a Gen24 Plus 3–4. „modulja” az akku töltése /
   kisütése).
3. **Home Assistant `fronius`** (dokumentáció és kód, 2026-12, a weben olvasva): entitások forrásonként (power flow,
   inverter, mérő, akku, Ohmpilot, logger), Modbus-írások (AC-korlát és engedélye, akku töltési/kisütési korlát és
   engedélyük, minimális tartalék, hálózati töltés, „visszaállás, ha a HA leáll”), DHCP-felderítés (`00:03:AC*`),
   átkonfigurálás (host, Modbus-port). Frissítés: power flow 10 s, a többi 1 perc; hibánál 3 / 10 perc.
4. **Ismert hibák (HA issue-k, fórumok):** a Gen24 1.14.1 óta a Solar API-t a webes felületen be kell kapcsolni; egyes
   Gen24 firmware-ek HTTPS-re irányítanak át önaláírt tanúsítvánnyal; frissítés közben a Gen24 0 Wh összes energiát
   jelent; éjjel az inverter alszik (a Datamanager válaszol, az inverter nem); a Symo Datamanager bekapcsolás után
   egy percig nem válaszol.

## Összevetés és döntések

| Téma | Home Assistant | Mi |
|---|---|---|
| Modell | egy „SolarNet” eszköz, alatta inverterek, mérő, akku, Ohmpilot, MPPT-modulok külön eszközként | **egy eszköz, csatornákkal**: 1. rendszer (power flow, logger), 2. mérő, 3. akku, 4. Ohmpilot, 5. inverter (további inverterek: 6., 7. …, az 5. mintájára); az MPPT-modulok az inverter csatornáján |
| Változat | a host alapján, logger vagy inverter | a párosítás felismeri: van-e logger (Datamanager), van-e akku (Gen24 Plus); a modell ebből |
| Felderítés | DHCP, `00:03:AC*` | **`dhcp` forrás** a vezérlő szomszédtáblájából (új keretrendszer-forrás, semmit nem küld); cím alapján is |
| Modbus-port | beállítás (502) | a címben: `host` vagy `host:1502` |
| Írások | Modbus, engedélyezés újraírása, ütközésvizsgálat (töltés + kisütés < 0) | ugyanígy; ütközésnél `invalid_value` |
| Visszaállás | opció: a korlátok 3600 s után visszaállnak, ha nincs megújítás; 15 percenként megújít | a beállítás az inverterben él (`RvrtTms` ≠ 0): nem kell tárolni; a meghajtó 15 percenként újraírja az aktív korlátokat |
| Éjszaka | hibánál ritkább lekérdezés | az alvó inverter „Alszik” állapot, nem offline; a napi/összes energia megmarad |
| Hibakódok | ~150 kód szöveggel | ugyanígy, angol szöveg és magyar fordítás (`protocol.ERROR_CODES`) |
| HTTPS-átirányítás | `verify_ssl=False` | követjük, a tanúsítványt nem ellenőrizzük (önaláírt, helyi) |

## Furcsaságok

- Energiák Wh-ban jönnek; nálunk kWh.
- A power flow előjelei: `P_Grid` > 0 vételezés, < 0 betáplálás; `P_Akku` > 0 kisütés, < 0 töltés; `P_Load` < 0
  fogyasztás.
- A Gen24 frissítés közben 0-t ad az összes energiára: ezt kihagyjuk (a legutóbbi marad).
- A 124-es modell `InWRte` / `OutWRte` negatív értéke megfordítja az irányt (kényszerített töltés / kisütés).
- Egy korlát új értéke csak az engedély újraírásával lép életbe, ha az engedély már be van kapcsolva.

## Nyitott kérdések

- **Valódi inverteren nincs kipróbálva** (draft).
- A Modbus-írásokhoz a telepítőnek a Gen24 webes felületén be kell kapcsolnia a „Modbus TCP”-t és az „Inverter
  vezérlése Modbuson” opciót; ezt a beállítási szöveg mondja el.

## Képességfelmérés (2026-12-09)

Mérce: a HA `fronius` integrációja (`../reference/ha-core`, dev ág: sensor 92 kulcs, binary_sensor 2, number 4,
switch 4, a `modbus.py` SunSpec-része és a `heartbeat.py` megújítása). A HA kulcsai a pyfronius normalizált nevei, a
mi meghajtónk a Solar API nyers mezőit és a SunSpec-modelleket használja, ezért kulcsonként a sorokhoz rendeltük:

| HA-entitások | Nálunk | Sor |
|---|---|---|
| power flow (`power_photovoltaics`, `power_grid*`, `power_load*`, `power_battery*`, `relative_autonomy`, `relative_self_consumption`, `energy_*`) | Igen | FRO-04 |
| inverter (`power_real_ac`, `current_ac*`, `voltage_ac*`, `frequency_*`, `energy_total*`, `inverter_state`, `state_code`, `state_message`, `error_message`, `status_message`) | Igen | FRO-05, 06 |
| meter (fázisonkénti hatásos, látszólagos, meddő teljesítmény, teljesítménytényező, vonali feszültségek, `energy_real/reactive_*`, `meter_location_description`) | Igen | FRO-07 |
| storage (`state_of_charge`, `temperature_cell`, `voltage_dc_maximum/minimum_cell`, `storage_energy_*`) | Igen | FRO-08 |
| Ohmpilot (`temperature_channel_1` és a többi) | Igen | FRO-09 |
| `modbus_mppt_*`, `mppt`, `energy_total_pv` | Igen | FRO-11 |
| number + switch: `ac_power_limit(_enabled)`, `battery_charge/discharge_power_limit(_enabled)`, `battery_minimum_reserve`, `battery_grid_charging`; `*_reference` | Igen | FRO-12–14 |
| heartbeat (a korlátok megújítása) | Igen | FRO-15 |
| binary_sensor: `backup_mode` (szigetüzem), `battery_standby` | Igen | FRO-04, 08 |

Új hiány nincs; a 21 FRO-sor mind „Igen”. Valódi inverteren még nem futott.
