"""Simulated devices on a controller: a driver's own mock, added by an admin to try a device without having it.

A simulated device is stored like a real one (`devices` row with `simulated = 1`), but it is reached through a
second driver host whose drivers get the mock connections of their own mock.py: the driver's real code runs
(capability layer, model table, catalogue checks), only the far end is in memory. The device reports its own
channel model (`channels`), like every standard driver's device.

The simulated device's state lives in memory: after a restart it starts again from the mock's initial state.
"""

import importlib
import json
import re
import secrets
import string
import threading
import time
import uuid

from drivers._core import registry
from drivers._core.driver import PairStep
from drivers._core.errors import DriverError
from drivers._core.host import DriverHost
from drivers._core.mock import MockConnection

# The drivers whose mocks can stand in for a device, and the kind the device gets in today's device list; every
# contributed driver found on the disk too (drivers/_core/registry.py), with its own mock.
CONTRIBUTED = registry.contributed()
KINDS = {"tuya": "switch", "triones": "lamp", "androidtv": "tv", "shelly": "switch", "ecowitt": "weather_station",
         "cast": "media_player", "hue": "lamp", "gree": "climate", "mamaroo": "baby_swing", "itag": "key_finder", **CONTRIBUTED}
# Drivers whose devices are bound to the maker's account (manifest "account"): a placed one gets an account of its own.
ACCOUNT_DRIVERS = {driver_id for driver_id in CONTRIBUTED if registry.manifest(driver_id).get("account")}
# A simulated device's address; one behind a simulated Range Extender is the extender's with the port it is reached at.
ADDRESS = re.compile(r"sim-[0-9a-f]{12}(:[0-9]{1,5})?")
MAX_EXTRA = 2000
# A flaky simulated device (made with "flaky": true): reachable this long, then unreachable this long, repeating.
FLAKY_ONLINE_SECONDS, FLAKY_OFFLINE_SECONDS = 20, 10
MAX_PLACED = 20  # simulated devices waiting on the simulated network at once (per controller)
AUTO_STEPS = {"choose_channels": {"channel_names": {}}}  # pairing steps answered for the user (as for a real device)
# Every simulated device can lose its power and get it back (it is unreachable meanwhile).
# The drivers whose devices are reached by an IP address (not Bluetooth): a simulated one has a simulated address
# (198.51.100.0/24, documentation only) and can get a new one from the "router" (Szimuláció): it is unreachable then
# until the controller hears it at its new address and follows it there (as a real one, by its MAC / id).
IP_DRIVERS = ("tuya", "shelly", "gree", "hue", "androidtv", "cast", "ecowitt")
NEW_IP = {"id": "new_ip", "label": {"hu": "Új IP-címet kap a routertől", "en": "Gets a new IP address from the router"}}
POWER = [{"id": "power_cut", "label": {"hu": "Áramtalanítás (elérhetetlen lesz)", "en": "Cut its power (unreachable)"}},
         {"id": "power_back", "label": {"hu": "Áram vissza", "en": "Power back"}}]

LAMP, PLUG, TV = ("triones", "Triones RGB LED strip"), ("tuya", "Tuya Wi-Fi smart plug (generic)"), \
    ("androidtv", "Android TV / Google TV")
WEATHER = ("ecowitt", "Ecowitt gateway (GW1100/GW1200/GW2000/GW3000)")
SPEAKER = ("cast", "Google Cast speaker")
HUE = ("hue", "Philips Hue Bridge")
GREE = ("gree", "Gree air conditioner")
SWING = ("mamaroo", "4moms mamaRoo")
BUTTONS = ("shelly", "Shelly Plus i4")
BIG_HOME_ID = "edge-otthon-2"


# Raised when a starting device is added later: a controller that already started gets only the newer ones.
SEED_VERSION = 7


def seed_for(edge_id):
    """The devices a simulated controller (DEV) starts with, from the drivers' own mocks:
    [{driver, model, name, since}] (`since`: the SEED_VERSION that added it; 1 when not given)."""
    spec = lambda kind, name, **extra: {"driver": kind[0], "model": kind[1], "name": name, **extra}
    if edge_id == BIG_HOME_ID:
        return [spec(LAMP, name) for name in ("Nappali lámpa", "Konyha lámpa", "Étkező lámpa", "Előszoba lámpa",
                                              "Hálószoba lámpa", "Fürdő lámpa")] + \
               [spec(PLUG, name) for name in ("Kerti világítás", "Garázs kapcsoló", "Ventilátor")]
    devices = [spec(LAMP, "Lámpa"), spec(PLUG, "Kapcsoló")]
    if edge_id == "edge-otthon":
        devices += [spec(TV, "Nappali TV"), spec(WEATHER, "Időjárás-állomás", since=2),
                    spec(SPEAKER, "Nappali hangszóró", since=3), spec(HUE, "Hue Bridge", since=4),
                    spec(GREE, "Nappali klíma", since=5), spec(SWING, "Babahinta", since=6),
                    spec(BUTTONS, "Bejárati gombok", since=7)]
    return devices


class _Flaky:
    """Mixed into a mock connection: unreachable for FLAKY_OFFLINE_SECONDS out of every cycle."""

    @property
    def offline(self):
        return time.time() % (FLAKY_ONLINE_SECONDS + FLAKY_OFFLINE_SECONDS) >= FLAKY_ONLINE_SECONDS

    @offline.setter
    def offline(self, value):
        pass  # the cycle decides


_FLAKY_CLASSES = {}


def _flaky_class(cls):
    """`cls` whose link comes and goes (made once per mock connection class)."""
    if cls not in _FLAKY_CLASSES:
        _FLAKY_CLASSES[cls] = type("Flaky" + cls.__name__, (_Flaky, cls), {})
    return _FLAKY_CLASSES[cls]


def new_address():
    return "sim-" + uuid.uuid4().hex[:12]


def simulated_tuya_id(address):
    """Whether a Tuya id is a simulated device's ("bfsim…"): its key comes from the simulated cloud, it is never
    listed as a real device and never goes to the home's key store."""
    return isinstance(address, str) and address.startswith("bfsim")


def pairing_address(driver_id, address):
    """The id a driver's pairing checks for a device (each driver its own shape), for a simulated one: made from
    its simulated address, so it stays the same while it is paired."""
    tail = address[len("sim-"):]
    return {"tuya": "bfsim" + tail, "androidtv": tail, "cast": tail.rjust(32, "0"), "hue": tail.rjust(16, "0")}.get(
        driver_id, address)


# The simulated Tuya cloud: its Access ID and Secret (nothing real behind them). With these the controller's "keys
# from the Tuya cloud" gives the simulated Tuya devices' ids and keys, as the real cloud gives a real account's.
SIM_CLOUD = ("simulatedtuyacloud", "simulatedtuyacloudsecret")
# The Tuya protocol versions a simulated plug can speak over the real local link (encryption, the 3.4 / 3.5 session
# key); without one it is reached in memory.
PROTOCOLS = ("3.2", "3.3", "3.4", "3.5")


def _secret(length=16):
    return "".join(secrets.choice(string.ascii_letters + string.digits) for _ in range(length))


def _model_extra(driver_id, model):
    """The driver's own fields a stored device needs to be this model (what pairing would have saved)."""
    match = model.get("match") or {}
    if driver_id == "tuya":
        product = match.get("product")
        if match.get("dps") or match.get("category"):
            # Known by what it reports (a power strip, a light) or by its Tuya category (a bulb, a sensor, a cover):
            # the simulated one is made as that model, with the category the cloud would have given.
            return {"model": model["name"], **({"category": match["category"][0]} if match.get("category") else {})}
        # A product key it is known by; a plug of any product: its model (its mock is that model, with its map).
        return {"product": product} if product and "*" not in product else {"model": model["name"]}
    if driver_id == "shelly":
        return {"app": match.get("app"), "channel_names": {}}
    if driver_id == "cast":
        return {"class": match.get("class")}
    return {}


def clean_extra(driver_id, extra):
    """A simulated record's extra fields as they move between controllers: only the driver's own, bounded."""
    if extra is None:
        return {}
    if not isinstance(extra, dict) or len(json.dumps(extra)) > MAX_EXTRA:
        raise ValueError("invalid extra")
    if driver_id == "tuya":
        allowed = {"product", "flaky", "protocol", "model", "category"}
        if extra.get("protocol", "3.3") not in PROTOCOLS:
            raise ValueError("invalid extra")
    elif driver_id == "shelly":
        allowed = {"app", "channel_names", "gen", "sleep_period"}
    elif driver_id == "cast":
        allowed = {"class", "channel_names", "flaky"}
    elif driver_id == "hue":
        allowed = {"channel_names", "flaky"}
    elif driver_id == "gree":
        allowed = {"gcm", "flaky"}
    else:
        allowed = {"flaky"}
    if type(extra.get("flaky", False)) is not bool or type(extra.get("gcm", False)) is not bool \
            or extra.get("gen", 2) not in (1, 2) or type(extra.get("sleep_period", 0)) is not int \
            or not 0 <= extra.get("sleep_period", 0) <= 7 * 86400:
        raise ValueError("invalid extra")
    if set(extra) - allowed or any(not isinstance(extra[key], str) for key in ("product", "app", "class", "model", "category") if key in extra):
        raise ValueError("invalid extra")
    names = extra.get("channel_names", {})
    if not isinstance(names, dict) or not all(isinstance(key, str) and isinstance(value, str) and 0 < len(value) <= 80
                                              for key, value in names.items()):
        raise ValueError("invalid extra")
    return dict(extra)


class Simulator:
    """The mock side of a controller's simulated devices: one driver host whose drivers get the mock links of
    their own mock.py (registry.mock_parts), every driver the same way, the built-in and the contributed ones."""

    def __init__(self, log=print):
        self.log = log
        self.lock = threading.Lock()
        self.mocks = {}    # simulated address -> the driver's simulated device (its MockDevice)
        self.records = {}  # simulated address -> the record its device was made for
        self.flaky = set()  # simulated addresses whose link comes and goes
        self.cut = set()    # simulated addresses whose power was cut ("Áramtalanítás")
        # The simulated network: devices placed there by an admin, waiting to be found and paired (not added yet).
        self.placed = {}    # simulated address -> {"driver", "model", "product", "extra", "placed_at"}
        self.servers = {}   # simulated address -> the local Tuya server of a plug that speaks a protocol version
        self.ips = {}       # simulated address -> its simulated IP address now
        self.next_ip = 1
        self.ip_lock = threading.Lock()
        self.host = DriverHost()
        # The pairing hooks of the drivers that pair through something else than their link: answered by the mock.
        hooks = {"register": lambda ip: self._device("hue", ip).register(),
                 "identify": lambda ip: dict(self._device("gree", ip).identify(), ip=ip),
                 "bind": lambda ip, mac, gcm: self._device("gree", ip).bind(mac, gcm),
                 "status_factory": lambda ip: self._reach("cast", ip),
                 "pairing_factory": lambda ip, credentials: importlib.import_module("drivers.androidtv.mock").MockPairing(
                     self._reach("androidtv", ip))}
        for driver_id in KINDS:
            try:
                self.host.add(registry.load(driver_id, log=log, connection_factory=lambda target, driver_id=driver_id:
                                            self._link(driver_id, target), **hooks))
            except Exception as error:  # a contributed driver's own code: anything may go wrong
                log("simulated driver %s not loaded: %s" % (driver_id, error))

    # ---- what can be simulated --------------------------------------------------------------------------

    def offer(self):
        """The drivers and models an admin can add as simulated devices (for the add-device dialog)."""
        offered = []
        for driver_id in KINDS:
            if not self.host.handles(driver_id):
                continue  # a contributed driver that did not load
            driver = self.host.driver(driver_id)
            item = {"driver": driver_id, "name": driver.manifest["name"], "kind": KINDS[driver_id],
                    "quality": driver.manifest.get("quality"), "models": [model["name"] for model in driver.models["models"]]}
            if driver_id == "tuya":  # its plugs can speak a protocol version over the real local link
                item["protocol_models"] = [model["name"] for model in driver.models["models"]
                                           if not driver.has_channels(_model_extra("tuya", model).get("product"))]
                item["protocols"] = list(PROTOCOLS)
            offered.append(item)
        return offered

    def record(self, driver_id, model_name):
        """The new device's driver fields for a driver's model -> (product name, extra); ValueError if unknown."""
        if driver_id not in KINDS or not self.host.handles(driver_id):
            raise ValueError("unknown_driver")
        driver = self.host.driver(driver_id)
        model = next((item for item in driver.models["models"] if item["name"] == model_name), None)
        if model is None:
            raise ValueError("unknown_model")
        return model["name"], _model_extra(driver_id, model)

    # ---- the mocks --------------------------------------------------------------------------------------

    def _device(self, driver_id, address, record=None):
        """The simulated device at an address, made once (for the record it stands for)."""
        with self.lock:
            device = self.mocks.get(address)
            if device is None:
                device_class = registry.mock_parts(driver_id)[0]
                device = self.mocks[address] = device_class.for_record(self.records.get(address) or record or {"address": address})
            return device

    def _link(self, driver_id, target):
        """What the driver's connection_factory gets (a record, an address or an ip: here always the simulated
        address) -> the mock link of its device; a flaky one comes and goes, one without power is unreachable. A
        Tuya plug with a protocol version: the real link (TuyaConnection) to its local server."""
        address = target.get("address") if isinstance(target, dict) else target
        if isinstance(target, dict) and not ADDRESS.fullmatch(str(address or "")):
            address = target.get("ip")  # a record whose address is a pairing id: its simulated address is its "ip"
        device = self._device(driver_id, address, target if isinstance(target, dict) else None)
        # A stored device whose IP address changed: unreachable at the one its record has (until it is followed).
        moved = isinstance(target, dict) and bool(target.get("seen_ip")) and target["seen_ip"] != self.ip_of(address)
        version = (target.get("protocol") if isinstance(target, dict) else None) or (self.records.get(address) or {}).get("protocol")
        if driver_id == "tuya" and version in PROTOCOLS:
            from drivers.tuya.connection import Plug, TuyaConnection
            key = (target.get("key") if isinstance(target, dict) else None) or device.local_key or ""
            port = 1 if address in self.cut or moved else self._server(address, device, version).port  # nothing listens
            return TuyaConnection.around(Plug(pairing_address("tuya", address), "127.0.0.1", key, version, port=port))
        link_class = registry.mock_parts(driver_id)[1]
        cls = _flaky_class(link_class or MockConnection) if address in self.flaky else link_class or MockConnection
        link = cls(target, device) if link_class is not None else cls(device)
        if (address in self.cut or moved) and isinstance(link, MockConnection) and address not in self.flaky:
            link.offline = True
        return link

    def _server(self, address, device, version):
        """The local Tuya server of a simulated plug (made once): the real frames and encryption of its version."""
        with self.lock:
            server = self.servers.get(address)
            if server is None or server.version != version:
                from drivers.tuya.mock import MockTuyaServer
                if server is not None:
                    server.close()
                server = self.servers[address] = MockTuyaServer(device, version=version)
            return server

    def ip_of(self, address):
        """A simulated device's IP address now (given once, changed by "new_ip")."""
        with self.ip_lock:
            if address not in self.ips:
                self.ips[address] = self._new_ip()
            return self.ips[address]

    def _new_ip(self):
        self.next_ip = self.next_ip % 253 + 1
        return "198.51.100.%d" % (self.next_ip + 1)

    def _drop_server(self, address):
        server = self.servers.pop(address, None)
        if server is not None:
            server.close()

    def _reach(self, driver_id, address):
        """A pairing hook's device: DriverError("unreachable") when it is not on the simulated network (or has no
        power)."""
        with self.lock:
            known = address in self.mocks or address in self.records
        if not ADDRESS.fullmatch(str(address)) or not known or address in self.cut:
            raise DriverError("unreachable", "no simulated device at %s" % address)
        return self._device(driver_id, address)

    # ---- the simulated network (found and paired as a real device) -------------------------------------

    def place(self, driver_id, model_name, password=None, protocol=None):
        """Puts a simulated device of a driver's model on the simulated network: the controller's discovery lists it,
        and adding it runs the driver's own pairing against it (a Tuya plug with its own local key, a Gree unit
        with its own key, a Hue bridge whose button is not pressed yet, a TV that shows a code, a Shelly with the
        password given). -> its simulated address. ValueError: unknown_driver / unknown_model / invalid_password /
        too_many."""
        product, extra = self.record(driver_id, model_name)
        if password is not None and (driver_id != "shelly" or not isinstance(password, str) or not 0 < len(password) <= 100):
            raise ValueError("invalid_password")
        if protocol is not None:  # a Tuya plug that speaks this version over the real local link
            if driver_id != "tuya" or protocol not in PROTOCOLS or self.host.driver("tuya").has_channels(extra.get("product")):
                raise ValueError("invalid_protocol")
            extra = dict(extra, protocol=protocol)
        with self.lock:
            if len(self.placed) >= MAX_PLACED:
                raise ValueError("too_many")
        address = new_address()
        record = {"driver": driver_id, "address": address, "product": product, **extra}
        if driver_id in ("tuya", "gree"):
            record["key"] = _secret()  # its own key: the user types it in (Tuya) or the pairing asks for it (Gree)
        if driver_id in ACCOUNT_DRIVERS:
            # Bound to an account of its own (a TP-Link ID): the add-device dialog asks for it, as for a real one.
            record["key"] = json.dumps({"username": "sim-%s@%s.example" % (address[-4:], driver_id), "password": _secret()},
                                       separators=(",", ":"))
        if password:
            record["key"] = password
        with self.lock:
            self.records[address] = record
        device = self._device(driver_id, address, record)
        if driver_id == "hue":
            device.link_pressed = False  # its button is to be pressed (Szimuláció) before it lets the controller in
        if driver_id == "androidtv":
            device.trusts, device.code = False, secrets.token_hex(3).upper()  # not paired: it shows a code
        with self.lock:
            model = next((item for item in self.host.driver(driver_id).models["models"] if item["name"] == model_name), {})
            self.placed[address] = {"driver": driver_id, "model": model_name, "product": product, "extra": extra,
                                    "placed_at": time.time(), **({"setup": model["setup"]} if model.get("setup") else {})}
        self.log("simulated %s (%s) placed on the simulated network at %s" % (driver_id, model_name, address))
        return address

    def unplace(self, address):
        """Takes a simulated device off the simulated network (one not added)."""
        with self.lock:
            if self.placed.pop(address, None) is None:
                raise ValueError("unknown_device")
            self.mocks.pop(address, None)
            self.records.pop(address, None)
            self._drop_server(address)
        self.cut.discard(address)

    def placed_devices(self):
        """[{"driver", "address", "model", "product", "placed_at", "hints", "simulations", "online"}] on the network."""
        with self.lock:
            placed = dict(self.placed)
        found = []
        for address, entry in sorted(placed.items(), key=lambda item: item[1]["placed_at"]):
            hints = self.mocks[address].pairing_hints() if address in self.mocks else {}
            if entry["driver"] == "tuya":  # what its account (here: the simulated cloud) knows of it
                hints = dict(hints, tuya_id=pairing_address("tuya", address), cloud_access_id=SIM_CLOUD[0],
                             cloud_secret=SIM_CLOUD[1])
            found.append(dict(entry, address=address, hints=hints, simulations=self.simulations(address),
                              online=address not in self.cut))
        return found

    def cloud_entries(self):
        """The simulated Tuya cloud's answer: the id and key of every simulated Tuya device here (on the simulated
        network or added), as the tinytuya wizard's entries."""
        with self.lock:
            drivers = {address: (self.placed.get(address) or {}).get("driver") or (self.records.get(address) or {}).get("driver")
                       for address in self.mocks}
            devices = {address: device for address, device in self.mocks.items() if drivers.get(address) == "tuya"}
        entries = []
        for address, device in sorted(devices.items()):
            if getattr(device, "local_key", None):
                entries.append({"id": pairing_address("tuya", address), "key": device.local_key,
                                "name": "Simulated " + address[-4:], "category": "sd" if device.vacuum else "cz",
                                "product_name": device.product or None})
        return entries

    def pair(self, address, key=None):
        """Runs the driver's own pairing against a placed device -> the last PairStep (done: its data; error: why;
        next "credentials": a key is needed first)."""
        with self.lock:
            entry = self.placed.get(address)
        if entry is None:
            return PairStep("error", code="not_visible")
        driver_id = entry["driver"]
        handler = self.host.driver(driver_id)
        data = {"address": pairing_address(driver_id, address), "ip": address, "model": entry["product"]}
        if driver_id == "triones":
            data["name"] = "Triones-" + address[-4:].upper()  # the name it advertises (what makes it a Triones strip)
        if key:
            data["key"] = key
        first = (handler.manifest.get("pairing") or ["confirm_device"])[0]
        try:
            step = handler.pair_step(first, data)
            while step.kind == "next":
                if step.step == "credentials":
                    if not key:
                        return step
                    step = handler.pair_step("credentials", {**data, **step.data, "key": key})
                elif step.step in AUTO_STEPS:
                    step = handler.pair_step(step.step, {**step.data, **AUTO_STEPS[step.step]})
                else:
                    return step
        except DriverError as error:
            return PairStep("error", code=error.code)
        if step.kind == "done" and driver_id == "tuya":
            # The first read with the key (as a real plug is tried before it is kept): another key does not read it.
            try:
                self._link("tuya", {"address": address, "key": key}).dps()
            except DriverError:
                return PairStep("error", code="wrong_key")
        return step

    def place_found(self, candidate):
        """A device a simulated driver found by itself (behind a simulated Range Extender: "sim-…:port"; heard by a
        simulated ESPHome Bluetooth proxy: "via" names it) goes onto the simulated network, to be added like any
        other found there."""
        address = candidate.get("ip")
        driver_id = candidate.get("driver")
        if not isinstance(address, str) or not ADDRESS.fullmatch(address) or driver_id not in KINDS:
            return False
        with self.lock:
            if address in self.placed or len(self.placed) >= MAX_PLACED:
                return False
            app = candidate.get("product")
            self.placed[address] = {"driver": driver_id, "model": candidate.get("model"),
                                    "product": candidate.get("model") or app, "placed_at": time.time(),
                                    "extra": {"app": app, "channel_names": {}} if driver_id == "shelly" else {},
                                    **({"via": str(candidate["via"])[:80]} if candidate.get("via") else {})}
        self.log("simulated %s found behind a simulated %s at %s" % (
            driver_id, "Bluetooth proxy" if candidate.get("via") else "Range Extender", address))
        return True

    def paired(self, address):
        """A placed device was added: it is a simulated device of the controller from now on."""
        with self.lock:
            self.placed.pop(address, None)

    # ---- what a person does at a simulated device ("Szimuláció") ----------------------------------------

    def simulations(self, address):
        """The "physical" events of a simulated device: its mock's own, and its power."""
        with self.lock:
            device = self.mocks.get(address)
        if device is None:
            return []
        own = list(device.simulations())
        power = (isinstance(device.connection, MockConnection) or address in self.servers) and address not in self.flaky
        with self.lock:
            added = address in self.records and address not in self.placed
            driver = (self.records.get(address) or {}).get("driver")
        moves = added and driver in IP_DRIVERS and address not in self.flaky
        return own + ([POWER[1] if address in self.cut else POWER[0]] if power else []) + ([NEW_IP] if moves else [])

    def act(self, address, action):
        """Does one event of simulations(address); ValueError("unknown_device" / "unknown_action")."""
        with self.lock:
            device = self.mocks.get(address)
        if device is None:
            raise ValueError("unknown_device")
        if action not in {item["id"] for item in self.simulations(address)}:
            raise ValueError("unknown_action")
        if action == "new_ip":
            with self.ip_lock:
                self.ips[address] = self._new_ip()
            if isinstance(device.connection, MockConnection):
                device.connection.offline = True  # the controller's link still goes to the old address
            with self.lock:
                self._drop_server(address)
            return
        if action in ("power_cut", "power_back"):
            (self.cut.add if action == "power_cut" else self.cut.discard)(address)
            if isinstance(device.connection, MockConnection):
                device.connection.offline = action == "power_cut"
            return
        try:
            device.simulate(action)
        except DriverError:
            raise ValueError("unknown_action")

    def driver_record(self, record):
        """What the mock host's driver gets of a simulated device: its record with what pairing would have stored
        (e.g. a Hue application key), and its simulated address as its "ip"."""
        address = record["address"]
        if record.get("flaky"):
            self.flaky.add(address)
        with self.lock:
            self.records[address] = record
        fields = self._device(record["driver"], address, record).record_fields()
        # Its simulated address is its "ip" (how the mock host reaches it); the IP address its record has is kept as
        # "seen_ip" (a link to an old one does not reach it).
        # A field the record leaves empty (a simulated device's key is "") is pairing's.
        return {**fields, **{key: value for key, value in record.items() if value is not None and not (value == "" and key in fields)}, "ip": address,
                "seen_ip": record.get("ip") or None}

    def forget(self, device_id, address):
        self.host.forget(device_id)
        with self.lock:
            self.mocks.pop(address, None)
            self.records.pop(address, None)
            self.placed.pop(address, None)
            self._drop_server(address)
        self.flaky.discard(address)
        self.cut.discard(address)
