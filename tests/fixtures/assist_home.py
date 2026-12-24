"""A small simulated home for the assistant's tests: what `snapshot(user)` gives, with places (tags), rights and
every kind of device the sentences name."""


def light(index, name, on=False, brightness=50, color=True, tags=(), access="control"):
    modes = ["rgb", "white"] if color else ["brightness"]
    return {"index": index, "name": name, "tags": list(tags), "access": access, "capabilities": [
        {"type": "light", "options": {"color_modes": modes},
         "state": {"on": on, "color_mode": modes[0], "brightness": brightness, "color": "#ffffff"}}]}


def device(device_id, name, channels, **extra):
    return {"id": device_id, "name": name, "online": True, "access": "control", "driver": "simulated",
            "channels": channels, "tags": sorted({tag for channel in channels for tag in channel.get("tags", [])}), **extra}


def home():
    return {"edges": [
        {"id": "edge-home", "devices": [
            device("d-nappali-lampa", "Nappali lámpa", [light(1, "Nappali lámpa", on=True, tags=["Nappali"])]),
            device("d-allolampa", "Állólámpa", [light(1, "Állólámpa", tags=["Nappali"], color=False)]),
            device("d-konyha-lampa", "Konyhai lámpa", [light(1, "Konyhai lámpa", tags=["Konyha"])]),
            device("d-klima", "Nappali klíma", [{"index": 1, "name": "Nappali klíma", "tags": ["Nappali"], "capabilities": [
                {"type": "climate", "options": {"modes": ["off", "auto", "cool", "dry", "fan_only", "heat"], "min": 16, "max": 30},
                 "state": {"on": False, "mode": "cool", "target_temperature": 24, "current_temperature": 23.5}}]}]),
            device("d-redony", "Nappali redőny", [{"index": 1, "name": "Nappali redőny", "tags": ["Nappali"], "capabilities": [
                {"type": "cover", "state": {"position": 100, "state": "open"}}]}]),
            device("d-mosogep", "Mosógép", [{"index": 1, "name": "Mosógép", "tags": ["Fürdőszoba"], "capabilities": [
                {"type": "switch", "device_class": "outlet", "state": {"on": True}},
                {"type": "power_meter", "state": {"power": 1850.5}}]}]),
            device("d-pc", "PC aljzat", [{"index": 1, "name": "PC aljzat", "tags": ["Dolgozó"], "capabilities": [
                {"type": "switch", "device_class": "outlet", "state": {"on": True}}]}], protected=True),
            device("d-shelly", "Shelly 2PM", [
                {"index": 1, "name": "Kerti lámpa", "tags": ["Kert"], "capabilities": [{"type": "switch", "state": {"on": False}}]},
                {"index": 2, "name": "Szökőkút", "tags": ["Kert"], "capabilities": [{"type": "switch", "state": {"on": False}}]}]),
            device("d-hoszenzor", "Kerti hőmérő", [{"index": 1, "name": "Kerti hőmérő", "tags": ["Kert"], "capabilities": [
                {"type": "sensor:temperature", "state": {"value": 5.9}},
                {"type": "sensor:humidity", "state": {"value": 81}}]}]),
            device("d-hangszoro", "Nappali hangszóró", [{"index": 1, "name": "Nappali hangszóró", "tags": ["Nappali"], "capabilities": [
                {"type": "media", "device_class": "speaker", "options": {"supported": ["pause", "play", "volume"]},
                 "state": {"on": True, "volume": 35, "playback": "playing"}}]}]),
            device("d-ajto", "Bejárati ajtó", [{"index": 1, "name": "Bejárati ajtó", "capabilities": [
                {"type": "binary", "device_class": "door", "state": {"value": True}}]}]),
        ]},
        {"id": "edge-holiday-home", "devices": [
            device("d-nyaralo-lampa", "Lámpa", [light(1, "Lámpa", tags=["Nyaraló"], access="view")]),
            device("d-nyaralo-lampa2", "Lámpa", [light(1, "Lámpa", tags=["Nyaraló terasz"])]),
            device("d-offline", "Garázs lámpa", [light(1, "Garázs lámpa", tags=["Garázs"])], online=False),
        ]},
    ]}


SCENES = [{"id": "s1", "name": "Mozi"}, {"id": "s2", "name": "Esti fények"}]
AUTOMATIONS = [{"id": "a1", "name": "Reggeli ébresztés"}]
