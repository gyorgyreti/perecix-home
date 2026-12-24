"""The invented home's scenes and automations (home.py): of every kind that moves to Home Assistant, and of some that do not."""

import time

HUE_SECOND, HUE_SENSOR, HUE_SWITCH = 2, 2005, 2008  # channels of the simulated bridge: a lamp, a motion sensor, a switch
MOVE = ["Evening light", "Evening", "Washing is done", "Kitchen off", "Hall light", "Morning radio"]
STAY = {"Everything off": "tag_in_scene", "Controller is gone": "controller", "TV evening": "device"}


def channels(driver):
    """What the driver tells of its own simulated device: the same as the trial's devices tell (devices.py)."""
    if driver == "shelly":
        from drivers.shelly.driver import ShellyDriver as Driver
        from drivers.shelly.mock import MockShelly
        mock = MockShelly(kind="PlusPlugS")
    elif driver == "hue":
        from drivers.hue.driver import HueDriver as Driver
        from drivers.hue.mock import MockHueBridge
        mock = MockHueBridge(username="sample-key")
    elif driver == "cast":
        from drivers.cast.driver import CastDriver as Driver
        from drivers.cast.mock import MockCast
        mock = MockCast()
    else:
        return []
    try:
        device = {"id": "d-sample", "address": "sample", "ip": mock.address, "key": "sample-key" if driver == "hue" else "", "app": "PlusPlugS"}
        reader = Driver()
        for _ in range(20):  # a driver that listens tells everything after its first report
            model = reader.read_state(device)
            if model.online and len(model.channels) > (5 if driver == "hue" else 0):
                break
            time.sleep(0.25)
        return [channel.to_dict() for channel in model.channels]
    finally:
        mock.close()


def make(target, ids):
    """(scenes, automations) as the home's database holds them. `ids`: a device's name -> its id."""
    of = lambda name, **more: {"target": target, "device_id": ids[name], **more}
    device = lambda name, **state: of(name, type="device", state=state)
    setting = lambda name, channel, capability, prop, value: of(
        name, type="setting", channel=channel, capability=capability, instance=1, property=prop, value=value)
    every, work = list(range(7)), list(range(5))
    scenes = [
        ("scene-evening", "Evening light", [
            device("Hue bridge", on=True, brightness=40), setting("Hue bridge", HUE_SECOND, "light", "on", True),
            setting("Hue bridge", HUE_SECOND, "light", "color", "#ff8800"), device("Kitchen switch", on=False)]),
        ("scene-off", "Everything off", [{"type": "tag", "tag": "Christmas", "state": {"on": False}}])]
    automations = [
        ("auto-evening", "Evening", True, {"type": "sun", "event": "sunset", "offset_minutes": -30, "days": work},
         [{"type": "scene", "scene_id": "scene-evening"}]),
        ("auto-washing", "Washing is done", True, of(
            "Kitchen switch", type="reading", channel=1, capability="power_meter", instance=1, property="power", operator="lt", value=5,
            for_minutes=3, days=every, schedule={str(day): list(range(8, 20)) for day in every}),
         [{"type": "notify", "recipients": "admins", "message": "It can be taken out"}]),
        ("auto-button", "Kitchen off", True, of("Hue bridge", type="event", channel=HUE_SWITCH, event="short_release", days=every, schedule=None),
         [{"type": "tag", "tag": "Kitchen", "state": {"on": False}}]),
        ("auto-hall", "Hall light", False, of(
            "Hue bridge", type="reading", channel=HUE_SENSOR, capability="sensor:motion", instance=1, property="value", operator="eq",
            value=True, for_minutes=0, days=every, schedule=None),
         [setting("Hue bridge", HUE_SECOND, "light", "on", True), {"type": "wait", "amount": 5, "unit": "min"},
          setting("Hue bridge", HUE_SECOND, "light", "on", False)]),
        ("auto-radio", "Morning radio", True, {"type": "time", "at": "07:30", "days": work},
         [device("Living room speaker", on=True, volume=20, play={"url": "http://radio.example.com/live.mp3", "title": "Radio"})]),
        ("auto-gone", "Controller is gone", True, {"type": "controller", "target": target, "for_minutes": 5, "days": every, "schedule": None},
         [{"type": "notify", "recipients": "admins", "message": "Look at it"}]),
        ("auto-tv", "TV evening", True, {"type": "time", "at": "20:00", "days": every}, [device("TV", on=True)])]
    return scenes, automations
