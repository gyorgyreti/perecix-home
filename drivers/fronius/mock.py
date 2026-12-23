"""A simulated Fronius system: a Gen24 (with or without its battery) or a Datamanager with two inverters, a Smart
Meter and an Ohmpilot. It answers the Solar API (HTTP paths, JSON) and Modbus TCP (SunSpec registers) as the real
ones do, from a small energy flow at noon (fixtures/state.json): the sun, the house's load, the battery, the grid.
The limits written over Modbus act on it (an AC limit caps the inverters, a charge limit the battery).

MockFroniusServer serves the same device on 127.0.0.1 (HTTP and Modbus TCP), for the real link's tests."""

import copy
import json
import urllib.parse
from pathlib import Path

from drivers._core.errors import DriverError
from drivers._core.mock import MockDevice
from drivers.fronius import protocol

FOLDER = Path(__file__).parent
FIXTURE = json.loads((FOLDER / "fixtures" / "state.json").read_text(encoding="utf-8"))

GEN24 = "Fronius Gen24 / Tauro inverter"
GEN24_PLUS = "Fronius Gen24 Plus with battery"
DATAMANAGER = "Fronius Symo / Primo / Galvo / Eco (Datamanager)"
SYSTEMS = {  # model -> (Datamanager?, battery?, inverters, Ohmpilot?)
    GEN24: (False, False, 1, False),
    GEN24_PLUS: (False, True, 1, False),
    DATAMANAGER: (True, False, 2, True),
}
STEP_SECONDS = 5  # what one read stands for in the energy counters


class MockFronius(MockDevice):
    def __init__(self, model: str | None = None):
        super().__init__()
        self.model = model if model in SYSTEMS else GEN24
        self.logger, self.battery, self.count, self.ohmpilot = SYSTEMS[self.model]
        state = copy.deepcopy(FIXTURE)
        self.sun, self.load, self.wmax = state["sun"], state["load"], state["wmax"]
        self.meter, self.store, self.pilot, self.info = state["meter"], state["battery"], state["ohmpilot"], state["logger"]
        self.energy = {"day": state["energy_day"], "year": state["energy_year"], "total": state["energy_total"],
                       "pv": state["pv_energy_total"]}
        self.soc = float(self.store["soc"])
        self.error, self.backup, self.boost, self.updating = 0, False, False, False
        self.night = False
        # What the limits are now (Modbus models 123 and 124 of the first inverter; SunSpec raw values).
        self.controls = {"WMaxLimPct": 10000, "WMaxLim_Ena": 0, "WMaxLimPct_RvrtTms": 0, "WMaxLimPct_SF": -2,
                         "Conn": 1, "OutPFSet_SF": -3, "VArPct_SF": 0}
        self.storage = {"WChaMax": self.store["wchamax"], "WChaMax_SF": 0, "StorCtl_Mod": 0, "MinRsvPct": 500,
                        "MinRsvPct_SF": -2, "OutWRte": 10000, "InWRte": 10000, "InOutWRte_SF": -2,
                        "InOutWRte_RvrtTms": 0, "ChaGriSet": 0, "ChaState": int(self.soc * 100), "ChaState_SF": -2,
                        "WChaDisChaGra_SF": 0, "VAChaMax_SF": 0, "StorAval_SF": 0, "InBatV_SF": 0}
        self.flow = {}
        self._step()

    @classmethod
    def for_record(cls, record: dict) -> "MockFronius":
        # The model: a controller's simulated record names it as its product, the Dev Tool as its model.
        return cls(record.get("product") or record.get("model"))

    # ---- the energy flow ------------------------------------------------------------------------------------

    def _step(self):
        """The flow now: the inverters give what the sun and the AC limit allow; the battery takes the surplus
        (within its charge limit) or covers the shortfall (down to its reserve); the grid the rest."""
        pv = 0 if self.night else self.sun
        if self.controls["WMaxLim_Ena"] == 1:
            pv = min(pv, self.wmax * self.controls["WMaxLimPct"] / 10000)
        load = self.load + (3000 if self.boost else 0)
        charge = discharge = 0
        if self.battery:
            room = self.store["wchamax"]
            mode = self.storage["StorCtl_Mod"]
            charge_cap = room * self.storage["InWRte"] / 10000 if mode & protocol.STORAGE_CHARGE_LIMIT else room
            discharge_cap = room * self.storage["OutWRte"] / 10000 if mode & protocol.STORAGE_DISCHARGE_LIMIT else room
            if pv > load and self.soc < 100:
                charge = max(0, min(pv - load, charge_cap))
            elif pv < load and self.soc > self.storage["MinRsvPct"] / 100:
                discharge = max(0, min(load - pv, discharge_cap))
            self.soc = min(100.0, max(0.0, self.soc + (charge - discharge) * STEP_SECONDS / 3600 / self.store["capacity"] * 100))
            self.storage["ChaState"] = int(self.soc * 100)
        grid = 0 if self.backup else load - pv - discharge + charge
        if self.backup:  # off the grid: the house only gets what the sun and the battery give
            load = min(load, pv + discharge)
        self.flow = {"pv": round(pv, 1), "load": round(load, 1), "grid": round(grid, 1),
                     "battery": round(discharge - charge, 1)}
        produced = pv * STEP_SECONDS / 3600
        for key in ("day", "year", "total", "pv"):
            self.energy[key] += produced
        self.meter["energy_consumed"] += max(grid, 0) * STEP_SECONDS / 3600
        self.meter["energy_produced"] += max(-grid, 0) * STEP_SECONDS / 3600
        if self.battery:
            self.store["charged_total"] += charge * STEP_SECONDS / 3600
            self.store["discharged_total"] += discharge * STEP_SECONDS / 3600

    # ---- the Solar API ---------------------------------------------------------------------------------------

    def respond(self, request):
        if "modbus" in request:
            return self._modbus(request["modbus"], request["pdu"])
        url = urllib.parse.urlsplit(request["http"])
        query = dict(urllib.parse.parse_qsl(url.query))
        path = url.path
        if path == protocol.API_VERSION:
            return json.dumps({"APIVersion": 1, "BaseURL": protocol.BASE, "CompatibilityRange": "1.6-3"}).encode()
        if path == protocol.POWER_FLOW:
            self._step()
            return protocol.encode({"Data": self._power_flow()})
        if path == protocol.INVERTER_INFO:
            return protocol.encode({"Data": {str(n): {"DT": 1 if self.logger else 105, "PVPower": 5600,
                                                      "CustomName": "&#46;" if n > 9 else "Inverter %d" % n,
                                                      "Show": 1, "UniqueID": "10000%d" % n, "ErrorCode": 0,
                                                      "StatusCode": 7} for n in range(1, self.count + 1)}})
        if path == protocol.BASE + "GetInverterRealtimeData.cgi":
            number = int(query.get("DeviceId", "1"))
            if not 1 <= number <= self.count:
                return protocol.encode({"Data": {}}, 12, "device not available")
            if self.night and self.logger:  # behind a Datamanager the sleeping inverter does not answer
                return protocol.encode({"Data": {}}, 12, "device not available")
            return protocol.encode({"Data": self._inverter(number)})
        if path == protocol.LOGGER_INFO.split("?")[0]:
            if not self.logger:
                raise DriverError("unsupported", "HTTP 404")  # a Gen24 has no logger
            return protocol.encode({"LoggerInfo": dict(self.info, TimezoneLocation="Budapest", TimezoneName="CET",
                                                       UTCOffset=3600)})
        if path == protocol.BASE + "GetMeterRealtimeData.cgi":
            return protocol.encode({"Data": {"0": self._meter()}})
        if path == protocol.BASE + "GetStorageRealtimeData.cgi":
            return protocol.encode({"Data": {"0": {"Controller": self._storage()}} if self.battery else {}})
        if path == protocol.BASE + "GetOhmPilotRealtimeData.cgi":
            return protocol.encode({"Data": {"0": self._ohmpilot()} if self.ohmpilot else {}})
        raise DriverError("unsupported", "HTTP 404 %s" % path)

    def _share(self, value):
        return round(value / self.count, 1)

    def _power_flow(self):
        flow = self.flow
        site = {"Mode": "bidirectional" if self.battery else "meter", "P_PV": flow["pv"] or None, "P_Grid": flow["grid"],
                "P_Load": -flow["load"], "P_Akku": flow["battery"] if self.battery else None,
                "rel_Autonomy": round(100 * min(1, (flow["pv"] + max(flow["battery"], 0)) / flow["load"]), 1) if flow["load"] else 100,
                "rel_SelfConsumption": round(100 * min(1, flow["load"] / flow["pv"]), 1) if flow["pv"] else None,
                "E_Day": round(self.energy["day"]), "E_Year": round(self.energy["year"]),
                "E_Total": 0 if self.updating else round(self.energy["total"]), "Meter_Location": "grid"}
        if self.battery:
            site.update(BackupMode=self.backup, BatteryStandby=self.soc <= self.storage["MinRsvPct"] / 100)
        inverters = {}
        for n in range(1, self.count + 1):
            item = {"DT": 1 if self.logger else 105, "P": self._share(flow["pv"]), "E_Day": round(self.energy["day"] / self.count),
                    "E_Total": round(self.energy["total"] / self.count), "E_Year": round(self.energy["year"] / self.count)}
            if self.battery:
                item.update(SOC=round(self.soc, 1), Battery_Mode="battery full" if self.soc >= 100 else "normal")
            inverters[str(n)] = item
        return {"Site": site, "Inverters": inverters, "Version": "12"}

    def _inverter(self, number):
        pv = self._share(self.flow["pv"])
        state = "Sleeping" if self.night else "Error" if self.error and number == 1 else "Running"
        code = {"Sleeping": 13, "Error": 10, "Running": 7}[state]
        values = {"PAC": pv, "IAC": round(pv / 230 / 3, 2), "UAC": 230.6, "FAC": 50.01,
                  "IDC": round(pv / 2 / 610, 2), "UDC": 610.2, "IDC_2": round(pv / 2 / 590, 2), "UDC_2": 590.8,
                  "DAY_ENERGY": round(self.energy["day"] / self.count), "YEAR_ENERGY": round(self.energy["year"] / self.count),
                  "TOTAL_ENERGY": 0 if self.updating else round(self.energy["total"] / self.count)}
        data = {key: {"Value": value, "Unit": unit} for (key, value), unit in zip(values.items(), (
            "W", "A", "V", "Hz", "A", "V", "A", "V", "Wh", "Wh", "Wh"))}
        if self.night:
            data = {key: value for key, value in data.items() if key in ("DAY_ENERGY", "YEAR_ENERGY", "TOTAL_ENERGY")}
        status = {"StatusCode": code, "ErrorCode": self.error if number == 1 else 0, "LEDState": 2 if state == "Error" else 0,
                  "LEDColor": 1 if state == "Error" else 2, "MgmtTimerRemainingTime": -1}
        if not self.logger:
            status["InverterState"] = state
        data["DeviceStatus"] = status
        return data

    def _meter(self):
        grid, voltages = self.flow["grid"], self.meter["voltage"]
        phase = [round(grid * share, 1) for share in (0.5, 0.3, 0.2)]
        data = {"PowerReal_P_Sum": grid, "PowerApparent_S_Sum": round(abs(grid) * 1.02, 1),
                "PowerReactive_Q_Sum": round(grid * 0.1, 1), "PowerFactor_Sum": 0.98 if grid >= 0 else -0.98,
                "Frequency_Phase_Average": self.meter["frequency"],
                "EnergyReal_WAC_Sum_Consumed": round(self.meter["energy_consumed"]),
                "EnergyReal_WAC_Sum_Produced": round(self.meter["energy_produced"]),
                "EnergyReal_WAC_Plus_Absolute": round(self.meter["energy_consumed"]),
                "EnergyReal_WAC_Minus_Absolute": round(self.meter["energy_produced"]),
                "EnergyReactive_VArAC_Sum_Consumed": self.meter["reactive_consumed"],
                "EnergyReactive_VArAC_Sum_Produced": self.meter["reactive_produced"],
                "Meter_Location_Current": 0, "Enable": 1, "Visible": 1,
                "Voltage_AC_PhaseToPhase_12": 400.1, "Voltage_AC_PhaseToPhase_23": 399.2, "Voltage_AC_PhaseToPhase_31": 401.0,
                "Details": {"Manufacturer": "Fronius", "Model": self.meter["model"], "Serial": self.meter["serial"]}}
        for n in (1, 2, 3):
            power = phase[n - 1]
            data.update({"Voltage_AC_Phase_%d" % n: voltages[n - 1], "PowerReal_P_Phase_%d" % n: power,
                         "Current_AC_Phase_%d" % n: round(abs(power) / voltages[n - 1], 2),
                         "PowerApparent_S_Phase_%d" % n: round(abs(power) * 1.02, 1),
                         "PowerReactive_Q_Phase_%d" % n: round(power * 0.1, 1),
                         "PowerFactor_Phase_%d" % n: 0.98 if power >= 0 else -0.98})
        return data

    def _storage(self):
        power = self.flow["battery"]
        voltage = self.store["voltage"]
        return {"Capacity_Maximum": self.store["capacity"], "DesignedCapacity": self.store["capacity"],
                "Current_DC": round(power / voltage, 2), "Voltage_DC": voltage, "StateOfCharge_Relative": round(self.soc, 1),
                "Temperature_Cell": self.store["temperature"], "Voltage_DC_Maximum_Cell": 3.32,
                "Voltage_DC_Minimum_Cell": 3.29, "Enable": 1,
                "Details": {"Manufacturer": "BYD", "Model": self.store["model"], "Serial": self.store["serial"]}}

    def _ohmpilot(self):
        return {"CodeOfError": 0, "CodeOfState": 5 if self.boost else 0, "EnergyReal_WAC_Sum_Consumed": round(self.pilot["energy"]),
                "PowerReal_PAC_Sum": 3000 if self.boost else 0, "Temperature_Channel_1": self.pilot["temperature"],
                "Details": {"Hardware": "3", "Manufacturer": "Fronius", "Model": "Ohmpilot", "Serial": self.pilot["serial"],
                            "Software": "1.0.25-2"}}

    # ---- Modbus TCP (SunSpec) --------------------------------------------------------------------------------

    def _models(self, unit):
        """[(model id, body registers)] of an inverter: common, an inverter model we do not read (skipped by the
        driver), settings, controls, the battery, the MPPT modules."""
        share = self._share(self.flow["pv"])
        modules = [{"ID": n, "IDStr": "MPPT%d" % n, "DCA": int(share / 2 / 600 * 100), "DCV": 6000 + 100 * n,
                    "DCW": int(share / 2), "DCWH": int(self.energy["pv"] / self.count / 2), "DCSt": 4}
                   for n in (1, 2)]
        if self.battery and unit == 1:
            power = self.flow["battery"]
            modules += [{"ID": 3, "IDStr": "StCha 3", "DCW": int(max(-power, 0)), "DCWH": int(self.store["charged_total"]),
                         "DCA": 0, "DCV": 4096, "DCSt": 4},
                        {"ID": 4, "IDStr": "StDisCha 4", "DCW": int(max(power, 0)),
                         "DCWH": int(self.store["discharged_total"]), "DCA": 0, "DCV": 4096, "DCSt": 4}]
        found = [(1, protocol.encode_model(1, {"Mn": "Fronius", "Md": self.model, "Vr": "1.30.7-1", "SN": "2900000%d" % unit,
                                               "DA": unit})),
                 (103, [0] * 50),
                 (121, protocol.encode_model(121, {"WMax": self.wmax // self.count, "WMax_SF": 0})),
                 (123, protocol.encode_model(123, self.controls))]
        if self.battery and unit == 1:
            found.append((124, protocol.encode_model(124, self.storage)))
        found.append((160, protocol.encode_model(160, {"DCA_SF": -2, "DCV_SF": -1, "DCW_SF": 0, "DCWH_SF": 0}, modules)))
        return found

    def _table(self, unit):
        table = {protocol.SUNSPEC_START: protocol.SUNSPEC_MARK[0], protocol.SUNSPEC_START + 1: protocol.SUNSPEC_MARK[1]}
        address, places = protocol.SUNSPEC_START + 2, {}
        for model_id, body in self._models(unit):
            table[address], table[address + 1] = model_id, len(body)
            places[model_id] = address + 2
            for n, value in enumerate(body):
                table[address + 2 + n] = value
            address += 2 + len(body)
        table[address], table[address + 1] = protocol.END, 0
        return table, places

    def _modbus(self, unit, pdu):
        if unit < 1 or unit > self.count or not self.modbus_on:
            return bytes([(pdu[0] | 0x80) & 0xFF, 11 if self.modbus_on else 4])  # no such unit / Modbus off
        table, places = self._table(unit)
        writable = set()
        for model_id in (123, 124) if unit == 1 else ():
            if model_id in places:
                fields = protocol.layout(model_id)
                for name in ("WMaxLimPct", "WMaxLimPct_RvrtTms", "WMaxLim_Ena", "StorCtl_Mod", "MinRsvPct", "OutWRte",
                             "InWRte", "InOutWRte_RvrtTms", "ChaGriSet"):
                    if name in fields:
                        writable.add(places[model_id] + fields[name][0])
        reply = protocol.answer_pdu(pdu, table, writable.__contains__)
        if pdu[:1] == b"\x10" and not reply[0] & 0x80:
            for model_id, target in ((123, self.controls), (124, self.storage)):
                if model_id in places:
                    size = protocol.length(model_id)
                    values = protocol.decode_model(model_id, [table[places[model_id] + n] for n in range(size)])
                    for name in target:
                        if values.get(name) is not None:
                            target[name] = values[name]
            self._step()
        return reply

    modbus_on = True

    # ---- what a person (or the weather) does --------------------------------------------------------------------

    def simulations(self):
        found = [{"id": "night", "label": {"hu": "Leszáll az éj (az inverter elalszik)", "en": "Night falls (the inverter goes to sleep)"}},
                 {"id": "day", "label": {"hu": "Felkel a nap", "en": "The sun rises"}},
                 {"id": "clouds", "label": {"hu": "Beborul (30% napfény)", "en": "Clouds come (30% sunshine)"}},
                 {"id": "fault", "label": {"hu": "Hálózati hiba: túl magas feszültség (102)", "en": "Grid fault: AC voltage too high (102)"}},
                 {"id": "fault_cleared", "label": {"hu": "A hiba elmúlik", "en": "The fault clears"}},
                 {"id": "update", "label": {"hu": "Firmware-frissítés (0 Wh összes energia)", "en": "Firmware update (total energy reads 0 Wh)"}},
                 {"id": "modbus_off", "label": {"hu": "A telepítő kikapcsolja a Modbust", "en": "The installer turns Modbus off"}},
                 {"id": "modbus_on", "label": {"hu": "A telepítő bekapcsolja a Modbust", "en": "The installer turns Modbus on"}}]
        if self.battery:
            found += [{"id": "outage", "label": {"hu": "Áramszünet (szigetüzem az akkuról)", "en": "Power cut (backup from the battery)"}},
                      {"id": "grid_back", "label": {"hu": "Visszajön a hálózat", "en": "The grid is back"}},
                      {"id": "battery_full", "label": {"hu": "Feltöltődik az akku", "en": "The battery fills up"}}]
        if self.ohmpilot:
            found.append({"id": "boost", "label": {"hu": "Ohmpilot: rásegítés (3 kW a bojlerbe)", "en": "Ohmpilot: boost (3 kW into the boiler)"}})
        return found

    def simulate(self, action):
        if action == "night":
            self.night = True
        elif action == "day":
            self.night, self.sun = False, FIXTURE["sun"]
        elif action == "clouds":
            self.night, self.sun = False, FIXTURE["sun"] * 0.3
        elif action == "fault":
            self.error = 102
        elif action == "fault_cleared":
            self.error = 0
        elif action == "update":
            self.updating = not self.updating
        elif action in ("modbus_off", "modbus_on"):
            self.modbus_on = action == "modbus_on"
        elif action == "outage" and self.battery:
            self.backup = True
        elif action == "grid_back" and self.battery:
            self.backup = False
        elif action == "battery_full" and self.battery:
            self.soc = 100.0
        elif action == "boost" and self.ohmpilot:
            self.boost = not self.boost
        else:
            raise DriverError("unsupported", "no simulation %r" % action)
        self._step()


class MockFroniusServer:
    """A MockFronius on 127.0.0.1: its Solar API over HTTP and its Modbus TCP, each on a port of its own (for the
    real link's tests). close() stops both."""

    def __init__(self, device: MockFronius | None = None):
        import socket  # here: the mock itself also runs in the browser, without sockets and threads
        import threading
        from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
        self.device = device or MockFronius()
        self.lock = threading.Lock()
        owner = self

        class Handler(BaseHTTPRequestHandler):
            def do_GET(self):
                try:
                    with owner.lock:
                        body = owner.device.respond({"http": self.path})
                    status = 200
                except DriverError:
                    body, status = b"Not Found", 404
                self.send_response(status)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

            def log_message(self, *args):
                pass

        self.http = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.http_port = self.http.server_address[1]
        self.modbus = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        self.modbus.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        self.modbus.bind(("127.0.0.1", 0))
        self.modbus.listen(4)
        self.modbus_port = self.modbus.getsockname()[1]
        self.closed = False
        self.threading = threading
        threading.Thread(target=self.http.serve_forever, daemon=True).start()
        threading.Thread(target=self._accept, daemon=True).start()

    def _accept(self):
        while not self.closed:
            try:
                client, _ = self.modbus.accept()
            except OSError:
                return
            self.threading.Thread(target=self._serve, args=(client,), daemon=True).start()

    def _serve(self, client):
        with client:
            buffer = b""
            while not self.closed:
                try:
                    data = client.recv(1024)
                except OSError:
                    return
                if not data:
                    return
                buffer += data
                while len(buffer) >= 6 and len(buffer) >= 6 + int.from_bytes(buffer[4:6], "big"):
                    size = 6 + int.from_bytes(buffer[4:6], "big")
                    transaction, unit, pdu = protocol.unframe(buffer[:size])
                    buffer = buffer[size:]
                    with self.lock:
                        reply = self.device.respond({"modbus": unit, "pdu": pdu})
                    client.sendall(protocol.frame(transaction, unit, reply))

    def close(self):
        self.closed = True
        self.http.shutdown()
        self.http.server_close()
        self.modbus.close()
