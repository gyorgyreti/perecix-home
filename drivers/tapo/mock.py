"""TP-Link Tapo and Kasa simulated: one device in memory that answers the smart JSON (Tapo) or the iot JSON (legacy
Kasa) as the real models do, with the account it is bound to (a wrong one is refused as the real one refuses it).

- TapoMock: the device (its model from the models.json name a simulated record has; without one a Tapo P110).
- MockTapoConnection: stands for TapoConnection (smart / multi / iot), answered by the TapoMock.
- MockTapoServer: the same device on local ports for the real link's tests: KLAP v2 or v1 or the AES passthrough over
  HTTP, the cam family, KLAP ("klaps") or a vacuum's older login ("ssl") over HTTPS (a certificate made for the
  test), or the XOR protocol over TCP.
"""

import base64
import json
import threading
import time

from drivers._core.errors import DriverError
from drivers._core.mock import MockConnection, MockDevice
from drivers.tapo import protocol

ACCOUNT = ("sim@tapo.example", "tapo-sim-1234")
CAMERA_ACCOUNT = ("tapocam", "camera-sim-5678")  # a simulated camera's own account (Tapo app: Camera account)
HUB = "Tapo H100 hub with its sensors (T110, T100, T300, T310/T315, S200B, KE100)"
HUB_CAM = "Tapo H200 hub with its sensors (T110, T100, T300, T310/T315, S200B, KE100)"  # the same hub on the cam family (HTTPS)
# A hub's simulated sensors: (category, model, name, its own fields, its components).
HUB_SENSORS = (
    ("subg.trigger.contact-sensor", "T110", "Front door", {"open": False}, ["device", "battery_detect"]),
    ("subg.trigger.motion-sensor", "T100", "Hallway motion", {"detected": False}, ["device", "battery_detect"]),
    ("subg.trigger.water-leak-sensor", "T300", "Bathroom leak", {"water_leak_status": "normal", "in_alarm": False,
                                                                 "trigger_timestamp": int(time.time()) - 2 * 86400},
     ["device", "battery_detect", "sensor_alarm"]),
    ("subg.trigger.temp-hmdt-sensor", "T315", "Living room climate",
     {"current_temp": 22.4, "current_humidity": 48, "temp_unit": "celsius", "current_temp_exception": 0,
      "current_humidity_exception": 0}, ["device", "battery_detect", "temp_humidity_record", "comfort_temperature"]),
    ("subg.trigger.button", "S200B", "Smart button", {}, ["device", "battery_detect", "trigger_log"]),
    ("subg.trv", "KE100", "Living room radiator",
     {"current_temp": 19.5, "target_temp": 21.0, "min_control_temp": 5, "max_control_temp": 30, "temp_unit": "celsius",
      "frost_protection_on": False, "trv_states": ["heating"], "temp_offset": 0, "child_protection": False,
      "battery_percentage": 86}, ["device", "battery_detect", "temperature_control", "frost_protection", "child_protection"]),
)
# A sensor put into pairing mode near a simulated hub ("new_sensor"), found and taken when the hub looks (TAPO-58).
NEW_SENSOR = ("subg.trigger.contact-sensor", "T110", "Back door", {"open": False}, ["device", "battery_detect"])
PAIR_CATEGORIES = ("subg.trigger", "subg.trv", "subg.plugswitch")
ALARM_SOUNDS = ["Alarm 1", "Alarm 2", "Doorbell Ring 1", "Doorbell Ring 2", "Phone Ring", "Siren"]  # the simulated devices' TP-Link ID (nothing real behind it)

_SMART_BASE = ["device", "firmware", "quick_setup", "time", "wireless", "schedule", "countdown", "default_states",
               "led", "cloud_connect", "iot_cloud", "device_local_time", "inherit"]
# The simulated models: what each one reports (its components or sysinfo). Keyed by the models.json names.
MODELS = {
    "Tapo P100/P105 smart plug": {"family": "smart", "model": "P100", "type": "SMART.TAPOPLUG", "watts": None,
                                  "components": _SMART_BASE + ["auto_off", "child_protection"]},
    "Tapo P110/P115 smart plug (energy monitoring)": {"family": "smart", "model": "P110", "type": "SMART.TAPOPLUG", "watts": 45.2,
                                                       "components": _SMART_BASE + ["auto_off", "energy_monitoring", "child_protection"]},
    "Tapo P110M/KP125M smart plug (overload protection)": {"family": "smart", "model": "P110M", "type": "SMART.TAPOPLUG", "watts": 812.5,
                                                           "components": _SMART_BASE + ["auto_off", ("energy_monitoring", 2),
                                                                                        "power_protection", "matter"]},
    "Tapo P410M outdoor plug (energy monitoring)": {"family": "smart", "model": "P410M", "type": "SMART.TAPOPLUG",
                                                           "watts": 120.5,
                                                           "components": _SMART_BASE + ["auto_off", ("energy_monitoring", 2), "matter"]},
    "Tapo P400M outdoor plug, two sockets (energy monitoring)": {"family": "smart", "model": "P400M", "type": "SMART.TAPOPLUG", "sockets": 2,
                                                                 "watts": 64.0, "components": _SMART_BASE + ["control_child", "child_device", "matter"],
                                                                 "child_components": ["device", "auto_off", ("energy_monitoring", 2)]},
    HUB: {"family": "smart", "model": "H100", "type": "SMART.TAPOHUB", "watts": None, "hub": True,
          "components": _SMART_BASE + ["control_child", "child_device", "alarm", "alarm_logs", "child_protection"]},
    HUB_CAM: {"family": "cam", "model": "H200", "type": "SMART.TAPOHUB", "watts": None, "hub": True, "components": []},
    "Tapo C210 pan/tilt camera": {"family": "cam", "model": "C210", "type": "SMART.IPCAMERA", "watts": None, "camera": True,
                                   "components": ["video", "ptz", "lensMask", "detection", "personDetection", "petDetection",
                                                  "babyCryDetection", "tamperDetection", "led", "sdCard"]},
    "Tapo C425 battery camera (siren)": {"family": "cam", "model": "C425", "type": "SMART.IPCAMERA", "watts": None, "camera": True,
                                          "components": ["video", "lensMask", "detection", "personDetection", "petDetection",
                                                         "vehicleDetection", "led", "siren", "battery"]},
    "Tapo RV30 Max robot vacuum (mop)": {"family": "smart", "model": "RV30 Max", "type": "SMART.TAPOROBOVAC", "watts": None, "vacuum": True,
                                          "transport": "klaps", "components": ["device", "iot_cloud", "time", "firmware", "quick_setup", ("clean", 3), "battery", ("consumables", 2),
                    "direction_control", "button_and_led", ("speaker", 3), "schedule", "wireless", "map", "mop",
                    "do_not_disturb", "inherit", "device_local_time", "clean_percent", "carpet_area"]},
    "Tapo RV20 Max Plus robot vacuum (self-emptying, mop)": {"family": "smart", "model": "RV20 Max Plus", "type": "SMART.TAPOROBOVAC",
                                                              "watts": None, "vacuum": True, "transport": "ssl",
                                                              "components": ["device", "iot_cloud", "time", "firmware", "quick_setup", ("clean", 3), "battery", ("consumables", 2),
                    "direction_control", "button_and_led", ("speaker", 3), "schedule", "wireless", "map", "mop",
                    "do_not_disturb", "inherit", "device_local_time", "clean_percent", "carpet_area"] + ["dust_bucket"]},
    "Tapo P300 power strip": {"family": "smart", "model": "P300", "type": "SMART.TAPOPLUG", "sockets": 3, "watts": None,
                              "components": _SMART_BASE + ["control_child", "child_device"],
                              "child_components": ["device", "on_off_gradually", "auto_off", "countdown"]},
    "Tapo P304M power strip (energy monitoring)": {"family": "smart", "model": "P304M", "type": "SMART.TAPOPLUG", "sockets": 4,
                                                   "watts": 23.4, "components": _SMART_BASE + ["control_child", "child_device"],
                                                   "child_components": ["device", "auto_off", ("energy_monitoring", 2), "power_protection"]},
    "Tapo S500/S505 light switch": {"family": "smart", "model": "S505", "type": "SMART.TAPOSWITCH", "watts": None,
                                    "components": _SMART_BASE + ["auto_off"]},
    "Tapo S500D/S505D dimmer switch": {"family": "smart", "model": "S500D", "type": "SMART.TAPOSWITCH", "watts": None,
                                       "components": _SMART_BASE + ["brightness", "on_off_gradually", "preset", "auto_off"]},
    "Tapo L510/L520 dimmable bulb": {"family": "smart", "model": "L510", "type": "SMART.TAPOBULB", "watts": None,
                                     "components": _SMART_BASE + ["brightness", "preset", "on_off_gradually", "auto_update"]},
    "Tapo L530/L535 colour bulb": {"family": "smart", "model": "L530", "type": "SMART.TAPOBULB", "watts": None,
                                   "components": _SMART_BASE + ["brightness", "color", "color_temperature", "preset",
                                                                "on_off_gradually"]},
    "Tapo L920/L930 light strip": {"family": "smart", "model": "L920", "type": "SMART.TAPOBULB", "watts": None,
                                   "components": _SMART_BASE + ["brightness", "color", "light_strip", "light_strip_lighting_effect",
                                                                "preset"]},
    "Kasa HS100/HS103/HS105/KP105 smart plug": {"family": "iot", "model": "HS103", "kind": "plug"},
    "Kasa HS110/KP115 smart plug (energy monitoring)": {"family": "iot", "model": "KP115", "kind": "plug", "watts": 61.3},
    "Kasa HS300 power strip (energy monitoring)": {"family": "iot", "model": "HS300", "kind": "strip", "sockets": 6, "watts": 12.8},
    "Kasa HS200/HS210 light switch": {"family": "iot", "model": "HS200", "kind": "switch"},
    "Kasa HS220 dimmer switch": {"family": "iot", "model": "HS220", "kind": "dimmer"},
    "Kasa KL125/KL130 colour bulb": {"family": "iot", "model": "KL130", "kind": "bulb", "watts": 8.4},
    "TP-Link Tapo / Kasa device (other)": {"family": "smart", "model": "P125", "type": "SMART.TAPOPLUG", "watts": None,
                                           "components": _SMART_BASE},
}
DEFAULT = "Tapo P110/P115 smart plug (energy monitoring)"
FIRMWARE = {"smart": "1.3.1 Build 240621 Rel.162048", "iot": "1.0.12 Build 210208 Rel.093904"}
PRESETS = [{"brightness": 50, "color_temp": 2700, "hue": 0, "saturation": 0},
           {"brightness": 100, "color_temp": 4000, "hue": 0, "saturation": 0},
           {"brightness": 80, "color_temp": 0, "hue": 240, "saturation": 100}]
WHITE_PRESETS = [{"brightness": 30}, {"brightness": 70}, {"brightness": 100}]


def _b64(text):
    return base64.b64encode(text.encode("utf-8")).decode()


def _components(items):
    return [{"id": item[0], "ver_code": item[1]} if isinstance(item, tuple) else {"id": item, "ver_code": 1} for item in items]


class TapoMock(MockDevice):
    def __init__(self, product=None):
        super().__init__()
        self.product = product if product in MODELS else DEFAULT
        self.spec = MODELS[self.product]
        self.family = self.spec["family"]
        self.account = ACCOUNT if self.family in ("smart", "cam") else None
        self.mac = "5C-62-8B-00-%02X-%02X" % (len(self.product) % 256, sum(map(ord, self.product)) % 256)
        self.cloud, self.overheated, self.auto_update, self.child_lock = True, False, True, False
        self.led = True
        self.started = time.time() - 3600
        self.found = {item[0] if isinstance(item, tuple) else item: item[1] if isinstance(item, tuple) else 1
                      for item in self.spec.get("components", [])}
        sockets = self.spec.get("sockets") or 1
        self.outlets = [{"on": index != 2, "since": time.time() - 600 * index, "auto_off": False, "delay": 120,
                         "auto_off_at": None, "overloaded": False, "protection": True, "limit": 2500,
                         "name": "Socket %d" % index} for index in range(1, sockets + 1)]
        self.light = {"on": True, "brightness": 80, "hue": 30, "saturation": 90, "color_temp": 2700 if "color_temperature" in self.found
                      or self.spec.get("kind") == "bulb" else 0, "effect": None, "gradual_on": 2, "gradual_off": 1,
                      "fade_on": 1000, "fade_off": 2000, "app_effect": None}
        if self.spec.get("vacuum"):
            self.outlets = []
            self.vacuum = {"status": 6, "errors": [], "battery": 100, "suction": 2, "passes": 1, "cistern": 1, "mop": True,
                           "carpet": "boost", "volume": 60, "child_lock": False, "area": 0, "time": 0, "percent": 0,
                           "dust_auto": True, "dust_mode": 0, "emptying": False, "located": 0,
                           "parts": {"roll_brush_time": 2719, "edge_brush_time": 2743, "filter_time": 287, "sensor_time": 935,
                                     "charge_contact_time": 660},
                           "records": {"total_area": 2304, "total_number": 85, "total_time": 2510,
                                       "last": [int(time.time()) - 86400, 56, 59, 1]}}
        self.server = None  # a camera's RTSP server (made when its video is first asked for)
        if self.spec.get("camera"):
            self.outlets, self.sensors = [], []
            self.camera_account = CAMERA_ACCOUNT
            self.alarm = {"on": False, "type": "Siren", "volume": "high", "duration": 30, "source": None}
            self.cam = {"privacy": False, "motion": True, "battery": 87, "alarm_at": int(time.time()) - 3600,
                        "alarm_type": "motion", "pan": 0.0, "tilt": 0.0, "restarts": 0,
                        "detections": {"PersonDetection": True, "PetDetection": False, "BCD": False, "TamperDetection": False,
                                       "VehicleDetection": True},
                        "presets": [("1", "Gate"), ("2", "Garden")] if "ptz" in self.found else [],
                        "spots": {"1": (-0.5, 0.0), "2": (0.5, -0.2)}}
        if self.spec.get("hub"):
            self.outlets = []
            self.alarm = {"on": False, "type": "Alarm 1", "volume": "normal", "duration": 30, "source": None}
            self.sensors = [dict(own, category=category, model=model, name=name, components=components,
                                 device_id="802D%s%02d" % (self.mac.replace("-", ""), index), at_low_battery=False,
                                 rssi=-58 - 3 * index, report_interval=16, status="online", logs=[])
                            for index, (category, model, name, own, components) in enumerate(HUB_SENSORS, 1)]
            self.pairable, self.scanning = [], False  # sensors in pairing mode near it; whether it looks for them
        if self.spec.get("kind") == "bulb" or "color" in self.found:
            self.presets = [dict(item) for item in PRESETS]
        else:
            self.presets = [dict(item) for item in WHITE_PRESETS]

    @classmethod
    def for_record(cls, record):
        # The model: a controller's simulated record names it as its product, the Dev Tool as its model.
        device = cls(record.get("product") if record.get("product") in MODELS else record.get("model"))
        own = protocol.account_from(record.get("key"))
        if own and device.account:
            device.account = own  # the account it is bound to (one of its own on the simulated network)
        return device

    def record_fields(self):
        # The account it was added with (a password changed later, "password_changed", no longer fits it then).
        return {"key": protocol.account_key(*ACCOUNT)} if self.account else {}

    def pairing_hints(self):
        hints = {"account_email": self.account[0], "account_password": self.account[1]} if self.account else {}
        if self.spec.get("camera"):
            hints.update(camera_username=self.camera_account[0], camera_password=self.camera_account[1])
        return hints

    def simulations(self):
        found = []
        if self.spec.get("camera"):
            label = lambda hu, en: {"hu": hu, "en": en}  # noqa: E731
            return [{"id": "cam_motion", "label": label("Mozgást észlel", "It detects motion")},
                    {"id": "cam_person", "label": label("Személyt észlel", "It detects a person")},
                    {"id": "cam_privacy", "label": label("Az appban adatvédelmi módba teszik / kiveszik",
                                                         "Privacy mode switched in its app")},
                    {"id": "camera_password_changed", "label": label("A kamerafiók jelszavát megváltoztatják",
                                                                     "The camera account's password is changed")},
                    {"id": "password_changed", "label": label("A TP-Link-fiók jelszavát megváltoztatták",
                                                              "The TP-Link ID's password is changed")}]
        if self.spec.get("vacuum"):
            label = lambda hu, en: {"hu": hu, "en": en}  # noqa: E731
            return [{"id": "vac_button", "label": label("Indítás / megállítás a porszívó gombjával", "Started / stopped with its button")},
                    {"id": "vac_done", "label": label("Végez és visszaér a dokkolóra", "It finishes and is back on its dock")},
                    {"id": "vac_stuck", "label": label("Beakad az oldalkefe / kiszabadul", "The side brush gets stuck / freed")},
                    {"id": "vac_mop", "label": label("A mopot leveszik / visszateszik", "The mop is taken off / put back")},
                    {"id": "password_changed", "label": label("A TP-Link-fiók jelszavát megváltoztatták",
                                                              "The TP-Link ID's password is changed")}]
        if self.spec.get("hub"):
            label = lambda hu, en: {"hu": hu, "en": en}  # noqa: E731
            return [{"id": "door", "label": label("Kinyitják / becsukják az ajtót (T110)", "The door is opened / closed (T110)")},
                    {"id": "motion", "label": label("Mozgás az érzékelő előtt / elmúlik (T100)", "Motion in front of it / gone (T100)")},
                    {"id": "leak", "label": label("Víz az érzékelő alatt / felszárad (T300)", "Water under it / dried (T300)")},
                    {"id": "warmer", "label": label("Melegebb lesz (+1 °C, T315)", "It gets warmer (+1 °C, T315)")},
                    {"id": "press:single", "label": label("A gomb egy nyomása (S200B)", "The button pressed once (S200B)")},
                    {"id": "press:double", "label": label("A gomb dupla nyomása (S200B)", "The button pressed twice (S200B)")},
                    {"id": "press:rotate", "label": label("A gomb elforgatása jobbra (S200B)", "The button turned right (S200B)")},
                    {"id": "room_warms", "label": label("Felmelegszik a szoba a radiátornál (+1 °C, KE100)",
                                                        "The room at the radiator warms up (+1 °C, KE100)")},
                    {"id": "calibrate", "label": label("A szelep kalibrál / kész (KE100)", "The valve calibrates / done (KE100)")},
                    {"id": "low_battery", "label": label("Lemerül a nyitásérzékelő eleme", "The contact sensor's battery runs low")},
                    {"id": "new_sensor", "label": label("Új érzékelőt (T110) párosító módba tesznek a hub mellett",
                                                        "A new sensor (T110) is put into pairing mode near the hub")}] + (
                [{"id": "cloud", "label": label("Felhőkapcsolat megszakad / helyreáll", "Cloud connection lost / back")}]
                if self.family == "smart" else []) + (
                [{"id": "password_changed", "label": label("A TP-Link-fiók jelszavát megváltoztatták",
                                                           "The TP-Link ID's password is changed")}] if self.account else [])
        if self.is_light():
            found.append({"id": "button", "label": {"hu": "Kapcsolás az eszközön (be/ki)", "en": "Switched at the device (on/off)"}})
        elif len(self.outlets) > 1:
            found += [{"id": "button:%d" % index, "label": {"hu": "A %d. aljzat gombja (be/ki)" % index,
                                                             "en": "Socket %d's button (on/off)" % index}}
                      for index in range(1, len(self.outlets) + 1)]
        else:
            found.append({"id": "button", "label": {"hu": "Gombnyomás az eszközön (be/ki)", "en": "Its button pressed (on/off)"}})
        if self.metered() and self.protected():
            found.append({"id": "overload", "label": {"hu": "Túlterhelés (a védelem lekapcsolja)",
                                                      "en": "Overload (the protection switches it off)"}})
        if "light_strip_lighting_effect" in self.found:
            found.append({"id": "app_effect", "label": {"hu": "Effekt indítása a gyártó appjából (Aurora)",
                                                        "en": "An effect started in the maker's app (Aurora)"}})
        if self.family == "smart":
            found.append({"id": "overheat", "label": {"hu": "Túlmelegedés / lehűlt", "en": "Overheats / cooled down"}})
        found.append({"id": "cloud", "label": {"hu": "Felhőkapcsolat megszakad / helyreáll", "en": "Cloud connection lost / back"}})
        if self.account:
            found.append({"id": "password_changed", "label": {"hu": "A TP-Link-fiók jelszavát megváltoztatták",
                                                              "en": "The TP-Link ID's password is changed"}})
        return found

    def _sensor(self, kind):
        found = next((item for item in self.sensors if item["category"].endswith(kind)), None)
        if found is None:  # taken off the hub ("Remove from the hub")
            raise DriverError("unsupported", "no %s on the hub now" % kind)
        return found

    def _vacuum_simulate(self, action):
        vacuum = self.vacuum
        if action == "vac_button":
            vacuum["status"] = 6 if vacuum["status"] in (1, 7) else 1
        elif action == "vac_done":
            vacuum.update(status=6, percent=100, area=42, time=38)
            vacuum["records"]["total_number"] += 1
            vacuum["records"]["last"] = [int(time.time()), 38, 42, 1]
        elif action == "vac_stuck":
            vacuum["errors"] = [] if vacuum["errors"] else [2]
        elif action == "vac_mop":
            vacuum["mop"] = not vacuum["mop"]
        else:
            return False
        return True

    def simulate(self, action):
        if self.spec.get("vacuum") and self._vacuum_simulate(action):
            return
        if self.spec.get("camera") and action in ("cam_motion", "cam_person", "cam_privacy", "camera_password_changed"):
            if action == "cam_privacy":
                self.cam["privacy"] = not self.cam["privacy"]
            elif action == "camera_password_changed":
                self.camera_account = (self.camera_account[0], self.camera_account[1] + "-new")
                if self.server is not None:
                    self.server.account = self.camera_account
            else:
                self.cam.update(alarm_at=max(int(time.time()), self.cam["alarm_at"] + 1), alarm_type="motion")
            return self.report({"changed": action})
        if self.spec.get("hub") and action == "new_sensor":
            index = len(self.sensors) + len(self.pairable) + 1
            category, model, name, own, components = NEW_SENSOR
            self.pairable.append(dict(own, category=category, model=model, name=name, components=components,
                                      device_id="802D%s%02d" % (self.mac.replace("-", ""), 50 + index), at_low_battery=False,
                                      rssi=-61, report_interval=16, status="online", logs=[]))
            return self.report({"changed": action})
        if self.spec.get("hub") and action in ("door", "motion", "leak", "warmer", "low_battery", "room_warms", "calibrate") \
                or action.startswith("press:") and self.spec.get("hub"):
            if action == "door":
                door = self._sensor("contact-sensor")
                door["open"] = not door["open"]
            elif action == "motion":
                motion = self._sensor("motion-sensor")
                motion["detected"] = not motion["detected"]
            elif action == "leak":
                leak = self._sensor("water-leak-sensor")
                wet = leak["water_leak_status"] != "water_leak"
                leak.update(water_leak_status="water_leak" if wet else "normal", in_alarm=wet)
                if wet:
                    leak["trigger_timestamp"] = int(time.time())
                self.alarm.update(on=wet, source="Bathroom leak" if wet else None)  # the hub sounds for a leak
            elif action == "warmer":
                self._sensor("temp-hmdt-sensor")["current_temp"] = round(self._sensor("temp-hmdt-sensor")["current_temp"] + 1, 1)
            elif action == "room_warms":
                valve = self._sensor("trv")
                valve["current_temp"] = round(valve["current_temp"] + 1, 1)
                self._valve(valve)
            elif action == "calibrate":
                valve = self._sensor("trv")
                calibrating = "progress_calibration" not in valve["trv_states"]
                valve["trv_states"] = ["progress_calibration"] if calibrating else []
                if not calibrating:
                    self._valve(valve)
            elif action == "low_battery":
                door = self._sensor("contact-sensor")
                door["at_low_battery"] = not door["at_low_battery"]
            else:
                button, kind = self._sensor("button"), action[6:]
                if kind not in ("single", "double", "rotate"):
                    raise DriverError("unsupported", "no such simulated event: %r" % (action,))
                log = {"id": (button["logs"][0]["id"] + 1) if button["logs"] else 1, "timestamp": int(time.time()),
                       "event": {"single": "singleClick", "double": "doubleClick", "rotate": "rotation"}[kind],
                       **({"params": {"rotate_deg": 45}} if kind == "rotate" else {})}
                button["logs"] = [log] + button["logs"][:9]
            return self.report({"changed": action})
        if action == "button" and self.is_light():
            self.light["on"] = not self.light["on"]
        elif action == "button" or action.startswith("button:") and action[7:].isdigit() and 1 <= int(action[7:]) <= len(self.outlets):
            outlet = self.outlets[int(action[7:]) - 1 if ":" in action else 0]
            self._switch(outlet, not outlet["on"])
        elif action == "overload" and self.metered() and self.protected():
            outlet = self.outlets[0]
            outlet["overloaded"] = not outlet["overloaded"]
            if outlet["overloaded"]:
                outlet["on"] = False
        elif action == "app_effect" and "light_strip_lighting_effect" in self.found:
            self.light.update(effect=None, app_effect="Aurora", on=True)
        elif action == "overheat" and self.family == "smart":
            self.overheated = not self.overheated
        elif action == "cloud":
            self.cloud = not self.cloud
        elif action == "password_changed" and self.account:
            self.account = (self.account[0], self.account[1] + "-new")
        else:
            raise DriverError("unsupported", "no such simulated event: %r" % (action,))
        self.report({"changed": action})

    # ---- what it is ------------------------------------------------------------------------------------------

    def is_light(self):
        return self.spec.get("kind") in ("bulb", "dimmer") or "brightness" in self.found

    def metered(self):
        return bool(self.spec.get("watts"))

    def protected(self):
        return "power_protection" in self.found or "power_protection" in self.spec.get("child_components", ())

    def _switch(self, outlet, on):
        outlet["on"] = on
        outlet["since"] = time.time()
        outlet["auto_off_at"] = time.time() + 60 * outlet["delay"] if on and outlet["auto_off"] else None

    def _power(self, outlet, share=1.0):
        return (self.spec.get("watts") or 0) * share if outlet["on"] else 0.0

    # ---- answers ---------------------------------------------------------------------------------------------

    def respond(self, request):
        kind = request[0]
        if kind == "smart" and self.family == "smart":
            _, method, params, child = request
            return self._smart(method, params or {}, child)
        if kind == "iot" and self.family == "iot":
            return self._iot(request[1])
        if kind == "cam" and self.family == "cam":
            return self._cam(request[1])
        return {"error_code": -1003} if kind == "smart" else {}

    def _ok(self, result=None):
        return {"error_code": 0, "result": result if result is not None else {}}

    def _smart(self, method, params, child=None):
        if self.spec.get("hub") and (child is not None or method == "control_child"):
            sensor_id = child if child is not None else params.get("device_id")
            sensor = next((item for item in self.sensors if item["device_id"] == sensor_id), None)
            if sensor is None:
                return {"error_code": -1008}
            if child is not None:
                return self._hub_sensor(sensor, method, params)
            inner = params.get("requestData") or {}
            return self._ok({"responseData": self._hub_sensor(sensor, inner.get("method"), inner.get("params") or {})})
        if child is not None:
            index = next((number for number, _ in enumerate(self.outlets) if self._child_id(number) == child), None)
            if index is None:
                return {"error_code": -1008}
            return self._socket(index, method, params)
        if method == "multipleRequest":
            responses = []
            for item in (params.get("requests") or []):
                answer = self._smart(item.get("method"), item.get("params") or {})
                responses.append(dict(answer, method=item.get("method")))
            return self._ok({"responses": responses})
        if method == "control_child":
            inner = params.get("requestData") or {}
            index = next((number for number, _ in enumerate(self.outlets) if self._child_id(number) == params.get("device_id")), None)
            if index is None:
                return {"error_code": -1008}
            return self._ok({"responseData": self._socket(index, inner.get("method"), inner.get("params") or {})})
        handler = getattr(self, "_smart_" + str(method), None)
        if handler is None:
            return {"error_code": -1002}
        return handler(params)

    def _child_id(self, number):
        return "8022%s%02d" % (self.mac.replace("-", ""), number)

    def _info(self):
        info = {"device_id": "8022" + self.mac.replace("-", "") + "0000", "fw_ver": FIRMWARE["smart"], "hw_ver": "1.0",
                "type": self.spec["type"], "model": self.spec["model"] + "(EU)", "mac": self.mac, "nickname": _b64("Tapo " + self.spec["model"]),
                "ip": "198.51.100.20", "ssid": _b64("Otthon"), "signal_level": 3, "rssi": -48, "region": "Europe/Budapest",
                "overheated": self.overheated, "lang": "hu_HU", "specs": "", "time_diff": 60}
        if self.is_light():
            light = self.light
            info.update(device_on=light["on"], brightness=light["brightness"], on_time=int(time.time() - self.started) if light["on"] else 0)
            if "color" in self.found:
                info.update(hue=light["hue"], saturation=light["saturation"])
            if "color_temperature" in self.found:
                info.update(color_temp=light["color_temp"], color_temp_range=[2500, 6500])
            if "light_strip_lighting_effect" in self.found:
                effect, app = light["effect"], light["app_effect"]
                info["lighting_effect"] = {"id": protocol.EFFECTS[effect]["id"] if effect else "TapoStrip_%s" % app.lower() if app else "",
                                           "name": effect or app or "", "enable": 1 if effect or app else 0, "custom": 0 if app else 1}
        elif self.spec.get("hub"):
            info.update(in_alarm=self.alarm["on"], in_alarm_source=self.alarm["source"] or "")
        elif self.spec.get("vacuum"):
            info.update(model=self.spec["model"], fw_ver="1.2.0 Build 241219 Rel.163928")
        elif "control_child" not in self.found:
            info.update(self._outlet_info(0))
        if "power_protection" in self.found and "control_child" not in self.found:
            info["power_protection_status"] = "overloaded" if self.outlets[0]["overloaded"] else "normal"
        return info

    def _outlet_info(self, index):
        outlet = self.outlets[index]
        info = {"device_on": outlet["on"], "on_time": int(time.time() - outlet["since"]) if outlet["on"] else 0}
        if outlet["auto_off_at"] and outlet["on"]:
            info.update(auto_off_status="on", auto_off_remain_time=max(0, int(outlet["auto_off_at"] - time.time())))
        else:
            info.update(auto_off_status="off", auto_off_remain_time=0)
        return info

    def _smart_component_nego(self, params):
        return self._ok({"component_list": _components(self.spec["components"])})

    def _smart_get_device_info(self, params):
        return self._ok(self._info())

    def _smart_get_device_time(self, params):
        return self._ok({"timestamp": int(time.time()), "time_diff": 60, "region": "Europe/Budapest"})

    def _energy(self, outlet, share=1.0):
        power = self._power(outlet, share)
        return {"current_power": int(power * 1000), "today_energy": int(320 * share), "month_energy": int(8450 * share),
                "today_runtime": 300, "month_runtime": 9000, "local_time": time.strftime("%Y-%m-%d %H:%M:%S")}

    def _smart_get_energy_usage(self, params):
        return self._ok(self._energy(self.outlets[0])) if "energy_monitoring" in self.found else {"error_code": -1002}

    def _meter(self, outlet, share=1.0):
        power = self._power(outlet, share)
        return {"power_mw": int(power * 1000), "voltage_mv": 230400, "current_ma": int(power / 230.4 * 1000),
                "energy_wh": int(152340 * share)}

    def _smart_get_emeter_data(self, params):
        return self._ok(self._meter(self.outlets[0])) if self.found.get("energy_monitoring", 0) >= 2 else {"error_code": -1002}

    def _smart_get_auto_off_config(self, params):
        outlet = self.outlets[0]
        return self._ok({"enable": outlet["auto_off"], "delay_min": outlet["delay"]})

    def _smart_set_auto_off_config(self, params):
        return self._set_auto_off(self.outlets[0], params)

    def _set_auto_off(self, outlet, params):
        if not isinstance(params.get("enable"), bool) or type(params.get("delay_min")) is not int or not 1 <= params["delay_min"] <= 1440:
            return {"error_code": -1008}
        outlet["auto_off"], outlet["delay"] = params["enable"], params["delay_min"]
        outlet["auto_off_at"] = time.time() + 60 * outlet["delay"] if outlet["auto_off"] and outlet["on"] else None
        return self._ok()

    def _smart_get_led_info(self, params):
        return self._ok({"led_rule": "always" if self.led else "never", "led_status": self.led,
                         "night_mode": {"night_mode_type": "unknown"}})

    def _smart_set_led_info(self, params):
        if params.get("led_rule") not in ("always", "never", "auto"):
            return {"error_code": -1008}
        self.led = params["led_rule"] != "never"
        return self._ok()

    def _smart_get_auto_update_info(self, params):
        return self._ok({"enable": self.auto_update, "time": 180, "random_range": 120})

    def _smart_set_auto_update_info(self, params):
        if not isinstance(params.get("enable"), bool):
            return {"error_code": -1008}
        self.auto_update = params["enable"]
        return self._ok()

    def _smart_get_connect_cloud_state(self, params):
        return self._ok({"status": 0 if self.cloud else -1})

    def _smart_get_child_protection(self, params):
        return self._ok({"child_protection": self.child_lock}) if "child_protection" in self.found else {"error_code": -1002}

    def _smart_set_child_protection(self, params):
        if "child_protection" not in self.found or not isinstance(params.get("enable"), bool):
            return {"error_code": -1008}
        self.child_lock = params["enable"]
        return self._ok()

    def _smart_get_on_off_gradually_info(self, params):
        light = self.light
        return self._ok({"on_state": {"enable": light["gradual_on"] > 0, "duration": light["gradual_on"] or 1},
                         "off_state": {"enable": light["gradual_off"] > 0, "duration": light["gradual_off"] or 1}})

    def _smart_set_on_off_gradually_info(self, params):
        for key, field in (("on_state", "gradual_on"), ("off_state", "gradual_off")):
            if key in params:
                part = params[key]
                if not isinstance(part, dict) or not isinstance(part.get("enable"), bool) or type(part.get("duration")) is not int:
                    return {"error_code": -1008}
                self.light[field] = part["duration"] if part["enable"] else 0
        return self._ok()

    def _smart_get_protection_power(self, params):
        outlet = self.outlets[0]
        return self._ok({"enabled": outlet["protection"], "protection_power": outlet["limit"]})

    def _smart_set_protection_power(self, params):
        return self._set_protection(self.outlets[0], params)

    def _set_protection(self, outlet, params):
        if not isinstance(params.get("enabled"), bool) or type(params.get("protection_power")) is not int:
            return {"error_code": -1008}
        outlet["protection"], outlet["limit"] = params["enabled"], params["protection_power"]
        return self._ok()

    def _smart_get_preset_rules(self, params):
        return self._ok({"states": [dict(item) for item in self.presets]})

    @staticmethod
    def _valve(valve):
        """A radiator valve opens while the room is below its target (and it is not in frost protection)."""
        if "progress_calibration" in valve["trv_states"]:
            return
        heating = not valve["frost_protection_on"] and valve["current_temp"] < valve["target_temp"]
        valve["trv_states"] = ["heating"] if heating else []

    def _sensor_entry(self, sensor):
        entry = {key: value for key, value in sensor.items() if key not in ("name", "components", "logs")}
        if sensor["category"].endswith("temp-hmdt-sensor") and sensor["temp_unit"] == "fahrenheit":
            entry["current_temp"] = round(sensor["current_temp"] * 9 / 5 + 32, 1)
        return dict(entry, nickname=_b64(sensor["name"]), type="SMART.TAPOSENSOR", fw_ver="1.12.0 Build 230512",
                    parent_device_id="8022" + self.mac.replace("-", "") + "0000", jamming_rssi=-115, signal_level=3)

    def _hub_sensor(self, sensor, method, params):
        """A hub's sensor answering through control_child."""
        if method == "get_device_info":
            return self._ok(self._sensor_entry(sensor))
        if method == "get_trigger_logs" and "trigger_log" in sensor["components"]:
            return self._ok({"logs": [dict(item) for item in sensor["logs"][:params.get("page_size", 5)]],
                             "start_id": sensor["logs"][0]["id"] if sensor["logs"] else 0, "sum": len(sensor["logs"])})
        if method == "set_device_info" and sensor["category"] == "subg.trv":
            allowed = {"target_temp": (int, float), "frost_protection_on": (bool,), "temp_offset": (int,),
                       "child_protection": (bool,)}
            if not params or any(key not in allowed or type(value) not in allowed[key] for key, value in params.items()):
                return {"error_code": -1008}
            if "target_temp" in params and not sensor["min_control_temp"] <= params["target_temp"] <= sensor["max_control_temp"]:
                return {"error_code": -1008}
            if "temp_offset" in params and abs(params["temp_offset"]) > protocol.TEMP_OFFSET:
                return {"error_code": -1008}
            sensor.update(params)
            self._valve(sensor)
            return self._ok()
        if method == "set_device_info" and "temp_unit" in params and sensor["category"].endswith("temp-hmdt-sensor"):
            if params["temp_unit"] not in ("celsius", "fahrenheit"):
                return {"error_code": -1008}
            sensor["temp_unit"] = params["temp_unit"]
            return self._ok()
        return {"error_code": -1002}

    # ---- the cam family (the H200) ------------------------------------------------------------------------

    # ---- a camera (the cam family) ------------------------------------------------------------------------

    def _camera_one(self, method, params):
        cam = self.cam
        getters = {"get%sConfig" % getter: (component, module, section, getter)
                   for component, getter, module, section, _, _ in protocol.DETECTIONS}
        setters = {"set%sConfig" % value[3]: value for value in getters.values()}
        if method == "getDeviceInfo":
            basic = {"device_type": self.spec["type"], "device_model": self.spec["model"], "device_alias": "Tapo " + self.spec["model"],
                     "sw_version": "1.4.2 Build 240603 Rel.39960n", "hw_version": "2.0", "mac": self.mac,
                     "dev_id": "8021" + self.mac.replace("-", "")}
            if "battery" in self.found:
                basic.update(battery_percent=cam["battery"], low_battery=cam["battery"] < 20, power="BATTERY")
            return self._ok({"device_info": {"basic_info": basic}})
        if method == "getAppComponentList":
            return self._ok({"app_component": {"app_component_list": [{"name": name, "version": version}
                                                                      for name, version in self.found.items()]}})
        if method == "getLensMaskConfig" and "lensMask" in self.found:
            return self._ok({"lens_mask": {"lens_mask_info": {"enabled": "on" if cam["privacy"] else "off"}}})
        if method == "setLensMaskConfig" and "lensMask" in self.found:
            enabled = ((params.get("lens_mask") or {}).get("lens_mask_info") or {}).get("enabled")
            if enabled not in ("on", "off"):
                return {"error_code": -40209}
            cam["privacy"] = enabled == "on"
            return self._ok()
        if method == "getDetectionConfig":
            return self._ok({"motion_detection": {"motion_det": {"enabled": "on" if cam["motion"] else "off",
                                                                 "digital_sensitivity": "50"}}})
        if method == "setDetectionConfig":
            enabled = ((params.get("motion_detection") or {}).get("motion_det") or {}).get("enabled")
            if enabled not in ("on", "off"):
                return {"error_code": -40209}
            cam["motion"] = enabled == "on"
            return self._ok()
        if method in getters and getters[method][0] in self.found:
            _, module, section, getter = getters[method]
            return self._ok({module: {section: {"enabled": "on" if cam["detections"].get(getter) else "off"}}})
        if method in setters and setters[method][0] in self.found:
            _, module, section, getter = setters[method]
            enabled = ((params.get(module) or {}).get(section) or {}).get("enabled")
            if enabled not in ("on", "off"):
                return {"error_code": -40209}
            cam["detections"][getter] = enabled == "on"
            return self._ok()
        if method == "getLastAlarmInfo":
            return self._ok({"system": {"last_alarm_info": {"last_alarm_time": str(cam["alarm_at"]),
                                                            "last_alarm_type": cam["alarm_type"]}}})
        if method == "getPresetConfig" and "ptz" in self.found:
            return self._ok({"preset": {"preset": {"id": [ident for ident, _ in cam["presets"]],
                                                   "name": [name for _, name in cam["presets"]],
                                                   "read_only": ["0"] * len(cam["presets"])}}})
        if method == "motorMoveToPreset" and "ptz" in self.found:
            ident = ((params.get("preset") or {}).get("goto_preset") or {}).get("id")
            spot = next((item for item in cam["presets"] if item[0] == ident), None)
            if spot is None:
                return {"error_code": -40209}
            cam["pan"], cam["tilt"] = cam["spots"].get(ident, (0, 0))
            return self._ok()
        if method == "addMotorPostion" and "ptz" in self.found:
            name = ((params.get("preset") or {}).get("set_preset") or {}).get("name")
            if not isinstance(name, str) or not name or len(cam["presets"]) >= 8:
                return {"error_code": -40209}
            ident = str(max([int(item[0]) for item in cam["presets"]] or [0]) + 1)
            cam["presets"].append((ident, name))
            cam["spots"][ident] = (cam["pan"], cam["tilt"])
            return self._ok({"id": ident})
        if method == "deletePreset" and "ptz" in self.found:
            ids = ((params.get("preset") or {}).get("remove_preset") or {}).get("id")
            if not isinstance(ids, list) or not ids:
                return {"error_code": -40209}
            cam["presets"] = [item for item in cam["presets"] if item[0] not in ids]
            return self._ok()
        if method == "rebootDevice":
            cam["restarts"] += 1
            return self._ok()
        if method in ("getSirenConfig", "getSirenStatus", "getSirenTypeList", "setSirenStatus", "setSirenConfig") \
                and "siren" not in self.found:
            return {"error_code": -40106}
        if method in ("getLedStatus", "setLedStatus") and "led" not in self.found:
            return {"error_code": -40106}
        if method in ("getChildDeviceList", "getChildDeviceComponentList", "controlChild"):
            return {"error_code": -40106}
        return None

    def _camera_do(self, payload):
        move = (payload.get("motor") or {}).get("move") if isinstance(payload.get("motor"), dict) else None
        if "ptz" not in self.found or not isinstance(move, dict):
            return {"error_code": -40106}
        try:
            x, y = int(move.get("x_coord")), int(move.get("y_coord"))
        except (TypeError, ValueError):
            return {"error_code": -40209}
        cam = self.cam
        cam["pan"] = max(-1.0, min(1.0, cam["pan"] + x / protocol.CAMERA_STEP))
        cam["tilt"] = max(-1.0, min(1.0, cam["tilt"] + y / protocol.CAMERA_STEP))
        return {"error_code": 0}

    def video_frame(self, when=None):
        """One picture of its video (H.264 I_PCM, 320 x 180): the scene where its motor points."""
        from drivers._core import camera, video
        canvas = camera.scene_canvas(320, 180, pan=self.cam["pan"], tilt=self.cam["tilt"], name=self.spec["model"],
                                     visitor=0.5 if time.time() - self.cam["alarm_at"] < 20 else None)
        luma, cb, cr = video.planes_from_palette(320, 180, camera.PALETTE, canvas.pixels)
        return [video.encode_idr(320, 180, luma, cb, cr)]

    def rtsp_server(self):
        """Its video over RTSP (a local port) with its camera account, made the first time (never in the browser)."""
        if self.server is None:
            from drivers._core import rtsp
            self.server = rtsp.RtspServer(self.video_frame, self.camera_account, fps=4, backchannel=False)
        return self.server

    def _cam(self, payload):
        if payload.get("method") == "do" and self.spec.get("camera"):
            return self._camera_do(payload)
        if payload.get("method") != "multipleRequest":
            return self._cam_one(payload.get("method"), payload.get("params") or {})
        responses = []
        for item in ((payload.get("params") or {}).get("requests") or []):
            answer = self._cam_one(item.get("method"), item.get("params") or {})
            responses.append(dict(answer, method=item.get("method")))
        return self._ok({"responses": responses})

    def _cam_one(self, method, params):
        if self.spec.get("camera"):
            answer = self._camera_one(method, params)
            if answer is not None:
                return answer
        alarm = self.alarm
        if method == "getDeviceInfo":
            return self._ok({"device_info": {"basic_info": {
                "device_type": "SMART.TAPOHUB", "device_model": self.spec["model"], "device_alias": "Tapo " + self.spec["model"],
                "sw_version": "1.3.6 Build 20240829 rel.71119", "hw_version": "1.0", "mac": self.mac, "dev_id": "8022" + self.mac.replace("-", ""),
                "product_name": "Tapo Smart Hub", "child_num": len(self.sensors), "status": "configured"}}})
        if method == "getSirenConfig":
            return self._ok({"siren": {"siren_type": alarm["type"], "volume": protocol.CAM_VOLUMES.get(alarm["volume"], "6"),
                                       "duration": alarm["duration"]}})
        if method == "getSirenStatus":
            return self._ok({"status": "on" if alarm["on"] else "off", "time_left": alarm["duration"] if alarm["on"] else 0})
        if method == "getSirenTypeList":
            return self._ok({"siren_type_list": list(ALARM_SOUNDS)})
        if method == "getLedStatus":
            return self._ok({"led": {"config": {"enabled": "on" if self.led else "off"}}})
        cam_pairing = {"getSupportChildDeviceCategory": "categories", "startScanChildDevice": "begin",
                       "getScanChildDeviceList": "list", "addScanChildDeviceList": "add", "removeChildDeviceList": "remove"}
        if method in cam_pairing:
            return self._pair(cam_pairing[method], params)
        if method == "getChildDeviceList":
            return self._smart_get_child_device_list({})
        if method == "getChildDeviceComponentList":
            return self._smart_get_child_device_component_list({})
        if method == "controlChild":
            control = params.get("childControl") or {}
            sensor = next((item for item in self.sensors if item["device_id"] == control.get("device_id")), None)
            if sensor is None:
                return {"error_code": -40209}
            inner = control.get("request_data") or {}
            return self._ok({"response_data": self._hub_sensor(sensor, inner.get("method"), inner.get("params") or {})})
        if method == "setSirenStatus":
            status = (params.get("siren") or {}).get("status")
            if status not in ("on", "off"):
                return {"error_code": -40209}
            alarm.update(on=status == "on", source="local" if status == "on" else None)
            return self._ok()
        if method == "setSirenConfig":
            siren = params.get("siren") or {}
            volume = protocol.cam_volume(siren.get("volume")) if isinstance(siren.get("volume"), str) else None
            if siren.get("siren_type") not in ALARM_SOUNDS or volume is None or type(siren.get("duration")) is not int:
                return {"error_code": -40209}
            alarm.update(type=siren["siren_type"], volume=volume, duration=siren["duration"])
            return self._ok()
        if method == "setLedStatus":
            enabled = ((params.get("led") or {}).get("config") or {}).get("enabled")
            if enabled not in ("on", "off"):
                return {"error_code": -40209}
            self.led = enabled == "on"
            return self._ok()
        return {"error_code": -40106}

    # ---- a robot vacuum -----------------------------------------------------------------------------------

    def _vac(self):
        return getattr(self, "vacuum", None) if self.spec.get("vacuum") else None

    def _smart_getVacStatus(self, params):
        vacuum = self._vac()
        if vacuum is None:
            return {"error_code": -1002}
        return self._ok({"err_status": list(vacuum["errors"]) or [0], "errorCode_id": [0], "prompt": [], "promptCode_id": [],
                         "status": 100 if vacuum["errors"] else vacuum["status"]})

    def _smart_getCleanInfo(self, params):
        vacuum = self._vac()
        return self._ok({"clean_area": vacuum["area"], "clean_percent": vacuum["percent"], "clean_time": vacuum["time"]}) \
            if vacuum else {"error_code": -1002}

    def _smart_getCleanAttr(self, params):
        vacuum = self._vac()
        return self._ok({"cistern": vacuum["cistern"], "clean_number": vacuum["passes"], "suction": vacuum["suction"]}) \
            if vacuum else {"error_code": -1002}

    def _smart_setCleanAttr(self, params):
        vacuum = self._vac()
        limits = {"suction": (1, 5, "suction"), "cistern": (0, 3, "cistern"), "clean_number": (1, 3, "passes")}
        given = {key: value for key, value in params.items() if key != "type"}
        if vacuum is None or params.get("type") != "global" or not given or any(
                key not in limits or type(value) is not int or not limits[key][0] <= value <= limits[key][1]
                for key, value in given.items()):
            return {"error_code": -1008}
        for key, value in given.items():
            vacuum[limits[key][2]] = value
        return self._ok()

    def _smart_getCarpetClean(self, params):
        vacuum = self._vac()
        return self._ok({"carpet_clean_prefer": vacuum["carpet"]}) if vacuum else {"error_code": -1002}

    def _smart_setCarpetClean(self, params):
        vacuum = self._vac()
        if vacuum is None or params.get("carpet_clean_prefer") not in ("boost", "normal"):
            return {"error_code": -1008}
        vacuum["carpet"] = params["carpet_clean_prefer"]
        return self._ok()

    def _smart_getAreaUnit(self, params):
        return self._ok({"area_unit": 0}) if self._vac() else {"error_code": -1002}

    def _smart_getBatteryInfo(self, params):
        vacuum = self._vac()
        return self._ok({"battery_percentage": vacuum["battery"]}) if vacuum else {"error_code": -1002}

    def _smart_getConsumablesInfo(self, params):
        vacuum = self._vac()
        return self._ok(dict(vacuum["parts"], main_brush_lid_time=2462, rag_time=0)) if vacuum else {"error_code": -1002}

    def _smart_resetConsumablesTime(self, params):
        vacuum = self._vac()
        names = params.get("reset_list")
        if vacuum is None or not isinstance(names, list) or not names \
                or any(not isinstance(name, str) or name + "_time" not in vacuum["parts"] for name in names):
            return {"error_code": -1008}
        for name in names:
            vacuum["parts"][name + "_time"] = 0
        return self._ok()

    def _smart_getMopState(self, params):
        vacuum = self._vac()
        return self._ok({"mop_state": vacuum["mop"]}) if vacuum else {"error_code": -1002}

    def _smart_getVolume(self, params):
        vacuum = self._vac()
        return self._ok({"volume": vacuum["volume"]}) if vacuum else {"error_code": -1002}

    def _smart_setVolume(self, params):
        vacuum = self._vac()
        if vacuum is None or type(params.get("volume")) is not int or not 0 <= params["volume"] <= 100:
            return {"error_code": -1008}
        vacuum["volume"] = params["volume"]
        return self._ok()

    def _smart_playSelectAudio(self, params):
        vacuum = self._vac()
        if vacuum is None or params.get("audio_type") != "seek_me":
            return {"error_code": -1008}
        vacuum["located"] += 1
        return self._ok()

    def _smart_getCleanRecords(self, params):
        vacuum = self._vac()
        if vacuum is None:
            return {"error_code": -1002}
        records = vacuum["records"]
        return self._ok({"lastest_day_record": list(records["last"]), "record_list": [], "record_list_num": 0,
                         "total_area": records["total_area"], "total_number": records["total_number"],
                         "total_time": records["total_time"]})

    def _smart_getDustCollectionInfo(self, params):
        vacuum = self._vac()
        if vacuum is None or "dust_bucket" not in self.found:
            return {"error_code": -1002}
        return self._ok({"auto_dust_collection": vacuum["dust_auto"], "dust_collection_mode": vacuum["dust_mode"]})

    def _smart_setDustCollectionInfo(self, params):
        vacuum = self._vac()
        if vacuum is None or "dust_bucket" not in self.found or type(params.get("auto_dust_collection")) is not bool \
                or params.get("dust_collection_mode") not in (0, 1, 2, 3):
            return {"error_code": -1008}
        vacuum.update(dust_auto=params["auto_dust_collection"], dust_mode=params["dust_collection_mode"])
        return self._ok()

    def _smart_setSwitchDustCollection(self, params):
        vacuum = self._vac()
        if vacuum is None or "dust_bucket" not in self.found or params.get("switch_dust_collection") is not True:
            return {"error_code": -1008}
        vacuum["emptying"] = True
        return self._ok()

    def _smart_getChildLockInfo(self, params):
        vacuum = self._vac()
        return self._ok({"child_lock_status": vacuum["child_lock"]}) if vacuum else {"error_code": -1002}

    def _smart_setChildLockInfo(self, params):
        vacuum = self._vac()
        if vacuum is None or type(params.get("child_lock_status")) is not bool:
            return {"error_code": -1008}
        vacuum["child_lock"] = params["child_lock_status"]
        return self._ok()

    def _smart_setSwitchClean(self, params):
        vacuum = self._vac()
        if vacuum is None or params.get("clean_on") is not True:
            return {"error_code": -1008}
        vacuum.update(status=1, percent=0, area=0, time=0)
        return self._ok()

    def _smart_setRobotPause(self, params):
        vacuum = self._vac()
        if vacuum is None or type(params.get("pause")) is not bool:
            return {"error_code": -1008}
        if params["pause"] and vacuum["status"] == 1:
            vacuum["status"] = 7
        elif not params["pause"] and vacuum["status"] == 7:
            vacuum["status"] = 1
        return self._ok()

    def _smart_setSwitchCharge(self, params):
        vacuum = self._vac()
        if vacuum is None or type(params.get("switch_charge")) is not bool:
            return {"error_code": -1008}
        vacuum["status"] = 4 if params["switch_charge"] else 0
        return self._ok()

    def _smart_get_alarm_configure(self, params):
        if not self.spec.get("hub"):
            return {"error_code": -1002}
        return self._ok({"type": self.alarm["type"], "volume": self.alarm["volume"], "duration": self.alarm["duration"]})

    def _smart_get_support_alarm_type_list(self, params):
        return self._ok({"alarm_type_list": list(ALARM_SOUNDS)}) if self.spec.get("hub") else {"error_code": -1002}

    def _smart_set_alarm_configure(self, params):
        if not self.spec.get("hub") or params.get("type") not in ALARM_SOUNDS \
                or params.get("volume") not in protocol.ALARM_VOLUMES or type(params.get("duration")) is not int:
            return {"error_code": -1008}
        self.alarm.update(type=params["type"], volume=params["volume"], duration=params["duration"])
        return self._ok()

    def _smart_play_alarm(self, params):
        if not self.spec.get("hub"):
            return {"error_code": -1002}
        self.alarm.update(on=True, source="local")
        return self._ok()

    def _smart_stop_alarm(self, params):
        if not self.spec.get("hub"):
            return {"error_code": -1002}
        self.alarm.update(on=False, source=None)
        return self._ok()

    # ---- a hub's pairing (TAPO-58): the same steps on both families -------------------------------------------

    def _pair(self, step, params):
        """One pairing step of a simulated hub: the categories, start looking, what it found, take, remove."""
        if not self.spec.get("hub"):
            return {"error_code": -1002 if self.family == "smart" else -40106}
        own = (params or {}).get("childControl") if self.family == "cam" else params or {}
        own = own if isinstance(own, dict) else {}
        if step == "categories":
            return self._ok({"device_category_list": [{"category": name} for name in PAIR_CATEGORIES]})
        if step == "begin":
            self.scanning = True
            return self._ok()
        if step == "list":
            found = [{"device_id": item["device_id"], "category": item["category"], "device_model": item["model"],
                      "name": _b64(item["name"])} for item in self.pairable] if self.scanning else []
            return self._ok({"child_device_list": found, "scan_status": "scanning" if self.scanning else "idle"})
        listed = own.get("child_device_list")
        if not isinstance(listed, list) or not all(isinstance(item, dict) and item.get("device_id") for item in listed):
            return {"error_code": -1008 if self.family == "smart" else -40209}
        wanted = {item["device_id"] for item in listed}
        if step == "add":
            taken = [item for item in self.pairable if item["device_id"] in wanted]
            self.sensors += taken
            self.pairable = [item for item in self.pairable if item["device_id"] not in wanted]
            self.scanning = False
            return self._ok()
        if not any(item["device_id"] in wanted for item in self.sensors):
            return {"error_code": -1008 if self.family == "smart" else -40209}
        self.sensors = [item for item in self.sensors if item["device_id"] not in wanted]
        return self._ok()

    def _smart_get_support_child_device_category(self, params):
        return self._pair("categories", params)

    def _smart_begin_scanning_child_device(self, params):
        return self._pair("begin", params)

    def _smart_get_scan_child_device_list(self, params):
        return self._pair("list", params)

    def _smart_add_child_device_list(self, params):
        return self._pair("add", params)

    def _smart_remove_child_device_list(self, params):
        return self._pair("remove", params)

    def _smart_get_child_device_list(self, params):
        if self.spec.get("hub"):
            children = [self._sensor_entry(sensor) for sensor in self.sensors]
            return self._ok({"child_device_list": children, "start_index": 0, "sum": len(children)})
        children = []
        for index, outlet in enumerate(self.outlets):
            children.append(dict(self._outlet_info(index), device_id=self._child_id(index), position=index + 1,
                                 nickname=_b64(outlet["name"]), model=self.spec["model"], type="SMART.TAPOPLUG",
                                 original_device_id="8022" + self.mac.replace("-", "") + "0000",
                                 overheat_status="normal", **({"power_protection_status": "overloaded" if outlet["overloaded"] else "normal"}
                                                              if self.protected() else {})))
        return self._ok({"child_device_list": children, "start_index": 0, "sum": len(children)})

    def _smart_get_child_device_component_list(self, params):
        if self.spec.get("hub"):
            return self._ok({"child_component_list": [{"device_id": sensor["device_id"], "component_list": _components(
                sensor["components"])} for sensor in self.sensors], "start_index": 0, "sum": len(self.sensors)})
        return self._ok({"child_component_list": [{"device_id": self._child_id(index), "component_list": _components(
            self.spec.get("child_components") or ["device"])} for index in range(len(self.outlets))], "start_index": 0,
            "sum": len(self.outlets)})

    def _socket(self, index, method, params):
        """A strip's socket answering through control_child."""
        outlet, share = self.outlets[index], 1 / len(self.outlets)
        found = {item[0] if isinstance(item, tuple) else item: item[1] if isinstance(item, tuple) else 1
                 for item in self.spec.get("child_components") or []}
        if method == "get_device_info":
            return self._ok(dict(self._outlet_info(index), device_id=self._child_id(index), position=index + 1,
                                 nickname=_b64(outlet["name"])))
        if method == "set_device_info":
            if "device_on" in params:
                if not isinstance(params["device_on"], bool):
                    return {"error_code": -1008}
                self._switch(outlet, params["device_on"])
            return self._ok()
        if method == "get_energy_usage" and "energy_monitoring" in found:
            return self._ok(self._energy(outlet, share))
        if method == "get_emeter_data" and found.get("energy_monitoring", 0) >= 2:
            return self._ok(self._meter(outlet, share))
        if method == "get_auto_off_config" and "auto_off" in found:
            return self._ok({"enable": outlet["auto_off"], "delay_min": outlet["delay"]})
        if method == "set_auto_off_config" and "auto_off" in found:
            return self._set_auto_off(outlet, params)
        if method == "get_protection_power" and "power_protection" in found:
            return self._ok({"enabled": outlet["protection"], "protection_power": outlet["limit"]})
        if method == "set_protection_power" and "power_protection" in found:
            return self._set_protection(outlet, params)
        return {"error_code": -1002}

    def _smart_set_device_info(self, params):
        if self.is_light():
            light = self.light
            for key in ("brightness", "hue", "saturation", "color_temp"):
                if key in params:
                    if type(params[key]) is not int:
                        return {"error_code": -1008}
                    light[key] = params[key]
            if "hue" in params or "color_temp" in params:
                light.update(effect=None, app_effect=None)  # a colour of its own ends an effect
            if "device_on" in params:
                light["on"] = bool(params["device_on"])
            return self._ok()
        if "device_on" in params:
            if not isinstance(params["device_on"], bool):
                return {"error_code": -1008}
            if params["device_on"] and self.outlets[0]["overloaded"]:
                self.outlets[0]["overloaded"] = False  # switched on again by hand: the overload is cleared
            self._switch(self.outlets[0], params["device_on"])
        return self._ok()

    def _smart_set_lighting_effect(self, params):
        if "light_strip_lighting_effect" not in self.found:
            return {"error_code": -1002}
        if params.get("enable"):
            name = next((name for name, item in protocol.EFFECTS.items() if item["id"] == params.get("id")), None)
            if name is None:
                return {"error_code": -1008}
            self.light.update(effect=name, on=True, app_effect=None)
            if type(params.get("brightness")) is int:
                self.light["brightness"] = params["brightness"]
        else:
            self.light.update(effect=None, app_effect=None)
        return self._ok()

    def _smart_device_reboot(self, params):
        self.started = time.time()
        return self._ok()

    # ---- the legacy (iot) answers ----------------------------------------------------------------------------

    def _sysinfo(self):
        kind = self.spec["kind"]
        info = {"sw_ver": FIRMWARE["iot"], "hw_ver": "1.0", "model": self.spec["model"] + "(EU)", "deviceId": "8006" + "ab" * 18,
                "oemId": "AB" * 16, "hwId": "CD" * 16, "rssi": -55, "alias": "Kasa " + self.spec["model"], "mac": self.mac.replace("-", ":"),
                "led_off": 0 if self.led else 1, "updating": 0, "latitude_i": 0, "longitude_i": 0}
        if kind == "bulb":
            light = self.light
            state = {"on_off": 1 if light["on"] else 0, "mode": "normal", "hue": light["hue"], "saturation": light["saturation"],
                     "color_temp": light["color_temp"], "brightness": light["brightness"]}
            info.update(mic_type="IOT.SMARTBULB", is_dimmable=1, is_color=1, is_variable_color_temp=1, light_state=state,
                        preferred_state=[dict(item, index=number) for number, item in enumerate(self.presets)])
            info.pop("led_off")
            return info
        info.update(type="IOT.SMARTPLUGSWITCH", feature="TIM:ENE" if self.metered() else "TIM")
        if kind == "strip":
            info["children"] = [{"id": "%02d" % index, "state": 1 if outlet["on"] else 0, "alias": outlet["name"],
                                 "on_time": int(time.time() - outlet["since"]) if outlet["on"] else 0, "next_action": {"type": -1}}
                                for index, outlet in enumerate(self.outlets)]
            info["child_num"] = len(self.outlets)
            return info
        if kind == "dimmer":
            info.update(relay_state=1 if self.light["on"] else 0, brightness=self.light["brightness"],
                        on_time=int(time.time() - self.started) if self.light["on"] else 0)
            return info
        outlet = self.outlets[0]
        info.update(relay_state=1 if outlet["on"] else 0, on_time=int(time.time() - outlet["since"]) if outlet["on"] else 0)
        return info

    def _iot(self, payload):
        if not isinstance(payload, dict):
            return {}
        context = payload.get("context") or {}
        children = context.get("child_ids") if isinstance(context.get("child_ids"), list) else None
        answer = {}
        for module, calls in payload.items():
            if module == "context" or not isinstance(calls, dict):
                continue
            answer[module] = {method: self._iot_call(module, method, params if isinstance(params, dict) else {}, children)
                              for method, params in calls.items()}
        return answer

    def _targets(self, children):
        if not children:
            return [self.outlets[0]] if self.spec["kind"] != "strip" else list(self.outlets)
        base = self._sysinfo().get("deviceId", "")
        return [outlet for index, outlet in enumerate(self.outlets) if base + "%02d" % index in children or "%02d" % index in children]

    def _iot_call(self, module, method, params, children):
        ok = {"err_code": 0}
        kind = self.spec["kind"]
        short = module.rsplit(".", 1)[-1]
        if (module, method) in (("system", "get_sysinfo"),):
            return dict(self._sysinfo(), err_code=0)
        if short == "system" and method == "reboot":
            self.started = time.time()
            return ok
        if module == "system" and method == "set_relay_state" and kind != "bulb":
            if kind == "dimmer":
                self.light["on"] = bool(params.get("state"))
            else:
                for outlet in self._targets(children):
                    self._switch(outlet, bool(params.get("state")))
            return ok
        if module == "system" and method == "set_led_off":
            self.led = not params.get("off")
            return ok
        if short == "emeter" and self.metered():
            outlets = self._targets(children)
            share = 1 / len(self.outlets)
            if method == "get_realtime":
                power = sum(self._power(outlet, share if kind == "strip" else 1.0) for outlet in outlets)
                if kind == "bulb":
                    power = (self.spec["watts"] * self.light["brightness"] / 100) if self.light["on"] else 0.0
                return {"power_mw": int(power * 1000), "voltage_mv": 229800, "current_ma": int(power / 229.8 * 1000),
                        "total_wh": int(98765 * (share if kind == "strip" else 1)), "err_code": 0}
            now = time.localtime()
            if method == "get_daystat":
                return {"day_list": [{"year": now.tm_year, "month": now.tm_mon, "day": now.tm_mday, "energy_wh": 410}], "err_code": 0}
            if method == "get_monthstat":
                return {"month_list": [{"year": now.tm_year, "month": now.tm_mon, "energy_wh": 12030}], "err_code": 0}
        if short == "emeter":
            return {"err_code": -1, "err_msg": "module not support"}
        if module in ("cnCloud", "smartlife.iot.common.cloud") and method == "get_info":
            return {"username": "", "server": "n-devs.tplinkcloud.com", "binded": 1, "cld_connection": 1 if self.cloud else 0,
                    "err_code": 0}
        if module in ("time", "smartlife.iot.common.timesetting") and method == "get_time":
            now = time.localtime()
            return {"year": now.tm_year, "month": now.tm_mon, "mday": now.tm_mday, "hour": now.tm_hour, "min": now.tm_min,
                    "sec": now.tm_sec, "err_code": 0}
        if module == protocol.DIMMER_SERVICE and kind == "dimmer":
            if method == "set_brightness" and type(params.get("brightness")) is int and 0 <= params["brightness"] <= 100:
                self.light["brightness"] = max(1, params["brightness"])
                return ok
            if method == "get_dimmer_parameters":
                return {"minThreshold": 11, "fadeOnTime": self.light["fade_on"], "fadeOffTime": self.light["fade_off"],
                        "gentleOnTime": 3000, "gentleOffTime": 10000, "rampRate": 30, "bulb_type": 1, "err_code": 0}
            if method in ("set_fade_on_time", "set_fade_off_time") and type(params.get("fadeTime")) is int:
                self.light["fade_on" if method == "set_fade_on_time" else "fade_off"] = params["fadeTime"]
                return ok
        if module == protocol.BULB_SERVICE and kind == "bulb" and method == "transition_light_state":
            light = self.light
            for key in ("brightness", "hue", "saturation", "color_temp"):
                if key in params:
                    light[key] = params[key]
            if "on_off" in params:
                light["on"] = bool(params["on_off"])
            return dict({key: light[key] for key in ("brightness", "hue", "saturation", "color_temp")},
                        on_off=1 if light["on"] else 0, mode="normal", err_code=0)
        return {"err_code": -2, "err_msg": "member not support"}


class MockTapoConnection(MockConnection):
    """Drop-in for TapoConnection: the same calls, answered by a TapoMock (a wrong account refused as the real one)."""

    def __init__(self, target, device=None, **behaviour):
        super().__init__(device or TapoMock(), **behaviour)
        self.ip = target.get("ip") if isinstance(target, dict) else target
        self.account = protocol.account_from(target.get("key")) if isinstance(target, dict) else None
        self.family = self.device.family
        self.transport = {"smart": "klap", "cam": "cam"}.get(self.family, "xor")
        self.used_account = None

    def connect(self):
        super().connect()
        if self.device.account:
            accounts = ([self.account] if self.account else []) + list(protocol.DEFAULT_ACCOUNTS)
            if tuple(self.device.account) not in [tuple(item) for item in accounts]:
                raise DriverError("auth_failed", "the device is bound to another account")
            self.used_account = tuple(self.device.account)

    def smart(self, method, params=None, child=None):
        self.connect()
        if self.family == "cam":
            from drivers.tapo.connection import cam_smart
            return cam_smart(self, method, params, child)
        if child:
            method, params = protocol.child_request(child, method, params)
            return protocol.child_result(protocol.smart_result(self.request(("smart", method, params, None)), method))
        return protocol.smart_result(self.request(("smart", method, params, None)), method)

    def multi(self, requests):
        self.connect()
        return protocol.multi_results(self.request(("smart", "multipleRequest", protocol.smart_multi(requests)["params"], None)))

    def iot(self, payload):
        self.connect()
        return self.request(("iot", payload))

    def cam_multi(self, requests):
        self.connect()
        return protocol.multi_results(self.request(("cam", protocol.cam_multi(requests))))

    def cam_do(self, payload):
        self.connect()
        return protocol.smart_result(self.request(("cam", payload)), "do")

    def stream_url(self, sub=False):
        """A simulated camera's video: its own RTSP server on this machine (made now)."""
        return self.device.rtsp_server().url


_certificate = None


def _test_certificate():
    """(certificate file, key file) of a self-made certificate for the HTTPS mock server, made once per run."""
    global _certificate
    if _certificate is None:
        import datetime
        import os
        import tempfile

        from cryptography import x509
        from cryptography.hazmat.primitives import hashes, serialization
        from cryptography.hazmat.primitives.asymmetric import ec
        from cryptography.x509.oid import NameOID
        key = ec.generate_private_key(ec.SECP256R1())
        name = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "tapo-mock")])
        now = datetime.datetime.now(datetime.timezone.utc)
        certificate = (x509.CertificateBuilder().subject_name(name).issuer_name(name).public_key(key.public_key())
                       .serial_number(x509.random_serial_number()).not_valid_before(now - datetime.timedelta(days=1))
                       .not_valid_after(now + datetime.timedelta(days=7)).sign(key, hashes.SHA256()))
        folder = tempfile.mkdtemp(prefix="tapo-mock-")
        paths = os.path.join(folder, "cert.pem"), os.path.join(folder, "key.pem")
        with open(paths[0], "wb") as file:
            file.write(certificate.public_bytes(serialization.Encoding.PEM))
        with open(paths[1], "wb") as file:
            file.write(key.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8,
                                         serialization.NoEncryption()))
        _certificate = paths
    return _certificate


class MockTapoServer:
    """A TapoMock on local ports, for the real link's tests: `transport` is "klap" (v2), "klap1" (v1), "aes" (the
    passthrough) or "xor" (TCP). `address` is what the link takes as the "ip"; `kasa_port` its XOR port."""

    def __init__(self, device=None, transport="klap", account=ACCOUNT):
        import http.server
        import socketserver
        self.device = device or TapoMock()
        self.blocked = False  # the cam family: "too many tries" (a test sets it)
        self.transport, self.account = transport, account
        self.sessions = {}   # cookie -> (cipher, ...)
        self.handshakes = 0  # how many handshakes (a test sees the session opened again)
        server = self

        class Http(http.server.BaseHTTPRequestHandler):
            def log_message(self, *args):
                pass

            def do_POST(self):
                body = self.rfile.read(int(self.headers.get("Content-Length") or 0))
                if server.transport == "cam":
                    status, answer, cookie = server._cam_http(self.path, body, self.headers)
                else:
                    status, answer, cookie = server._http(self.path, body, self.headers.get("Cookie"))
                self.send_response(status)
                if cookie:
                    self.send_header("Set-Cookie", "%s;TIMEOUT=86400" % cookie)
                self.send_header("Content-Length", str(len(answer)))
                self.end_headers()
                self.wfile.write(answer)

        class Tcp(socketserver.BaseRequestHandler):
            def handle(self):
                head = self.request.recv(4)
                if len(head) < 4:
                    return
                length = int.from_bytes(head, "big")
                data = b""
                while len(data) < length:
                    chunk = self.request.recv(length - len(data))
                    if not chunk:
                        return
                    data += chunk
                answer = server.device.respond(("iot", json.loads(protocol.xor_decrypt(data))))
                self.request.sendall(protocol.iot_frame(answer))

        self.http = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Http)
        if transport in ("cam", "klaps", "ssl"):  # HTTPS with a certificate made now (as the device's own, self-made one)
            import ssl
            context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
            context.load_cert_chain(*_test_certificate())
            self.http.socket = context.wrap_socket(self.http.socket, server_side=True)
        threading.Thread(target=self.http.serve_forever, daemon=True).start()
        self.tcp = socketserver.ThreadingTCPServer(("127.0.0.1", 0), Tcp)
        self.tcp.daemon_threads = True
        threading.Thread(target=self.tcp.serve_forever, daemon=True).start()
        self.address = "127.0.0.1:%d" % self.http.server_address[1]
        self.kasa_port = self.tcp.server_address[1]

    def close(self):
        for item in (self.http, self.tcp):
            item.shutdown()
            item.server_close()

    def expire(self):
        """Forgets every session (as a restarted device): the next request is refused, the link logs in again."""
        self.sessions.clear()

    def _family_answer(self, payload):
        if self.device.family == "smart":
            if payload.get("method") == "multipleRequest":
                return self.device.respond(("smart", "multipleRequest", payload.get("params") or {}, None))
            if "method" in payload:
                return self.device.respond(("smart", payload["method"], payload.get("params") or {}, None))
            return {"error_code": -1003}
        return self.device.respond(("iot", payload)) if "method" not in payload else {"error_code": -1003}

    def _cam_http(self, path, body, headers):
        """The cam family's device side: the two-step login, then securePassthrough with Seq and Tapo_tag."""
        import os
        try:
            request = json.loads(body)
        except ValueError:
            return 400, b"", None

        def answer(payload):
            return 200, json.dumps(payload).encode("utf-8"), None

        if self.blocked:
            return answer({"error_code": -40401, "result": {"data": {"code": -40404, "sec_left": 1800}}})
        params = request.get("params") or {}
        if request.get("method") == "login" and path == "/":
            if params.get("username") != protocol.CAM_USER:
                return answer({"error_code": -40411})
            pwd_hash = protocol.cam_password_hashes(self.account[1])[0]
            if "digest_passwd" not in params:
                nonce = os.urandom(8).hex().upper()
                self.sessions[params.get("cnonce")] = {"nonce": nonce}
                self.handshakes += 1
                return answer({"error_code": protocol.CAM_INVALID_NONCE, "result": {"data": {
                    "code": protocol.CAM_INVALID_NONCE, "encrypt_type": ["3"], "key": "", "nonce": nonce,
                    "device_confirm": protocol.cam_device_proof(params.get("cnonce"), nonce, pwd_hash)}}})
            session = self.sessions.get(params.get("cnonce"))
            if session is None or params != protocol.cam_login_second(params["cnonce"], session["nonce"], pwd_hash)["params"]:
                return answer({"error_code": -40413})
            stok = os.urandom(8).hex()
            self.sessions[stok] = {"cnonce": params["cnonce"], "hash": pwd_hash, "seq": 100,
                                   "key": protocol.cam_key("lsk", params["cnonce"], session["nonce"], pwd_hash),
                                   "iv": protocol.cam_key("ivb", params["cnonce"], session["nonce"], pwd_hash)}
            return answer({"error_code": 0, "result": {"stok": stok, "start_seq": 100, "user_group": "root"}})
        stok = path[len("/stok="):-len("/ds")] if path.startswith("/stok=") and path.endswith("/ds") else None
        session = self.sessions.get(stok)
        if session is None or "key" not in session:
            return 401, b"", None
        seq = int(headers.get("Seq") or -1)
        if seq != session["seq"] or headers.get("Tapo_tag") != protocol.cam_tag(body.decode("utf-8"), session["cnonce"],
                                                                                 session["hash"], seq):
            return answer({"error_code": -40401})
        session["seq"] += 1
        sealed = params.get("request") or ""
        try:
            inner = protocol._json(protocol.aes_cbc_decrypt(session["key"], session["iv"], base64.b64decode(sealed)).decode("utf-8"))
        except (DriverError, ValueError):
            return answer({"error_code": -40210})
        reply = json.dumps(self.device.respond(("cam", inner))).encode("utf-8")
        return answer({"error_code": 0, "seq": seq, "result": {
            "response": base64.b64encode(protocol.aes_cbc_encrypt(session["key"], session["iv"], reply)).decode()}})

    def _http(self, path, body, cookie):
        import os
        cookie = (cookie or "").split(";")[0].strip() or None
        if self.transport == "xor":
            return 404, b"", None
        if self.transport.startswith("klap"):
            version = 1 if self.transport == "klap1" else 2
            auth = protocol.klap_hash(self.account[0], self.account[1], version)
            if path == "/app/handshake1":
                remote = os.urandom(16)
                new = "TP_SESSIONID=%s" % os.urandom(8).hex()
                self.sessions[new] = {"local": body, "remote": remote, "cipher": None}
                self.handshakes += 1
                return 200, remote + protocol.klap_device_proof(body, remote, auth, version), new
            session = self.sessions.get(cookie)
            if path == "/app/handshake2":
                if session is None or body != protocol.klap_our_proof(session["local"], session["remote"], auth, version):
                    return 403, b"", None
                session["cipher"] = protocol.KlapCipher(session["local"], session["remote"], auth)
                return 200, b"", None
            if path.startswith("/app/request?seq="):
                if session is None or session["cipher"] is None:
                    return 403, b"", None
                seq = int(path.split("=", 1)[1])
                try:
                    payload = json.loads(session["cipher"].open_request(seq, body))
                except (DriverError, ValueError):
                    return 400, b"", None
                answer = json.dumps(self._family_answer(payload)).encode("utf-8")
                return 200, session["cipher"].seal_answer(seq, answer), None
            return 404, b"", None
        try:
            request = json.loads(body)
        except ValueError:
            return 400, b"", None
        if self.transport == "ssl" and not path.startswith("/app"):
            return 404, b"", None
        if self.transport == "ssl":  # a vacuum's older login: the e-mail and the password's md5, then ?token=
            if path == "/app" and request.get("method") == "login":
                if request.get("params") != protocol.vacuum_login(*self.account):
                    return 200, json.dumps({"error_code": -1501}).encode(), None
                token = os.urandom(8).hex()
                self.sessions[token] = True
                self.handshakes += 1
                return 200, json.dumps({"error_code": 0, "result": {"token": token}}).encode(), None
            if not path.startswith("/app?token=") or path.split("=", 1)[1] not in self.sessions:
                return 200, json.dumps({"error_code": 9999}).encode(), None
            return 200, json.dumps(self._family_answer(request)).encode(), None
        # The AES passthrough.
        if request.get("method") == "handshake":
            from cryptography.hazmat.primitives import serialization
            from cryptography.hazmat.primitives.asymmetric import padding
            public = serialization.load_pem_public_key(((request.get("params") or {}).get("key") or "").encode())
            secret = os.urandom(32)
            new = "TP_SESSIONID=%s" % os.urandom(8).hex()
            self.sessions[new] = {"key": secret[:16], "iv": secret[16:], "token": None}
            self.handshakes += 1
            sealed = base64.b64encode(public.encrypt(secret, padding.PKCS1v15())).decode()
            return 200, json.dumps({"error_code": 0, "result": {"key": sealed}}).encode(), new
        session = self.sessions.get(cookie)
        if request.get("method") != "securePassthrough" or session is None:
            return 200, json.dumps({"error_code": 9999}).encode(), None
        inner = protocol.passthrough_open(session["key"], session["iv"], (request.get("params") or {}).get("request") or "")
        if inner.get("method") == "login_device":
            if inner.get("params") != protocol.passthrough_login(*self.account):
                answer = {"error_code": -1501}
            else:
                session["token"] = os.urandom(8).hex()
                answer = {"error_code": 0, "result": {"token": session["token"]}}
        elif "token=" not in path or path.split("token=", 1)[1] != session["token"]:
            return 200, json.dumps({"error_code": 9999}).encode(), None
        else:
            answer = self._family_answer(inner)
        sealed = protocol.passthrough_seal(session["key"], session["iv"], answer)
        return 200, json.dumps({"error_code": 0, "result": {"response": sealed}}).encode(), None
