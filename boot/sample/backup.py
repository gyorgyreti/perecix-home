"""Uses the new test Home Assistant as its user would (tools/boot_env.py take), inside its container: runs what came over
from the Perecix Home, makes automations of its own in the way of its editor, and makes its backups, an open and a
protected one."""

import asyncio
import glob
import json
import secrets
import shutil

import aiohttp

URL = "http://127.0.0.1:8123"
LAMP, SWITCH = "3f1c2b1e-1111-4a6b-9a0e-000000000001", "-switch:0"  # unique ids of the simulated devices' parts


def entity(domain, unique):
    with open("/config/.storage/core.entity_registry", encoding="utf-8") as file:
        return next(item for item in json.load(file)["data"]["entities"] if item["entity_id"].startswith(domain + ".") and item["unique_id"].endswith(unique))


def own(lamp, switch):
    """Automations as its editor writes them: what can go over to a Perecix Home, and what cannot (take.py)."""
    trigger = {"trigger": "device", "device_id": lamp["device_id"], "domain": "light", "type": "turned_on", "entity_id": lamp["id"]}
    off = {"action": "switch.turn_off", "metadata": {}, "target": {"entity_id": switch["entity_id"]}, "data": {}}
    return {"1700000000001": {"alias": "Lamp puts it off", "description": "", "triggers": [trigger], "mode": "single", "actions": [off],
                              "conditions": [{"condition": "time", "after": "18:00:00", "before": "23:00:00", "weekday": ["sat", "sun"]}]},
            "1700000000002": {"alias": "Only when dark", "description": "", "triggers": [trigger], "mode": "single", "actions": [off],
                              "conditions": [{"condition": "sun", "after": "sunset"}]},
            "1700000000003": {"alias": "Slow light", "description": "", "triggers": [{"trigger": "time", "at": "07:00:00"}], "conditions": [], "mode": "single",
                              "actions": [{"action": "light.turn_on", "target": {"entity_id": lamp["entity_id"]}, "data": {"transition": 30}}]}}


async def main():
    async with aiohttp.ClientSession() as session:
        async def post(path, data, **more):
            async with session.post(URL + path, **more, **data) as answer:
                if answer.status >= 400:
                    raise SystemExit("%s: %s %s" % (path, answer.status, await answer.text()))
                return await answer.json()
        code = (await post("/api/onboarding/users", {"json": {
            "client_id": URL + "/", "name": "Sample", "username": "sample", "password": secrets.token_urlsafe(12), "language": "hu"}}))["auth_code"]
        token = (await post("/auth/token", {"data": {"grant_type": "authorization_code", "code": code, "client_id": URL + "/"}}))["access_token"]
        signed = {"headers": {"Authorization": "Bearer " + token}}
        lamp, switch = entity("light", LAMP), entity("switch", SWITCH)

        async def state(item):
            async with session.get(URL + "/api/states/" + item["entity_id"], **signed) as answer:
                return await answer.json()
        # What came over works: the scene sets the devices, the automation of a tag switches what has it.
        await post("/api/services/switch/turn_on", {"json": {"entity_id": switch["entity_id"]}}, **signed)
        await post("/api/services/scene/turn_on", {"json": {"entity_id": "scene.evening_light"}}, **signed)
        await asyncio.sleep(3)
        lit, scene_off = await state(lamp), await state(switch)
        await post("/api/services/switch/turn_on", {"json": {"entity_id": switch["entity_id"]}}, **signed)
        await asyncio.sleep(2)
        before = await state(switch)
        await post("/api/services/automation/trigger", {"json": {"entity_id": "automation.kitchen_off"}}, **signed)
        await asyncio.sleep(3)
        told = (lit["state"], lit["attributes"].get("brightness"), scene_off["state"], before["state"], (await state(switch))["state"])
        if told != ("on", 102, "off", "on", "off"):
            raise SystemExit("what came over does not work: %s" % (told,))
        for key, config in own(lamp, switch).items():
            await post("/api/config/automation/config/" + key, {"json": config}, **signed)
        for _ in range(200):  # it writes its registry later, up to three minutes after a start; a real home has run for longer
            with open("/config/.storage/core.entity_registry", encoding="utf-8") as file:
                if '"1700000000003"' in file.read():
                    break
            await asyncio.sleep(1)
        else:
            raise SystemExit("its registry was not written")
        async with session.ws_connect(URL + "/api/websocket") as socket:
            await socket.receive_json()
            await socket.send_json({"type": "auth", "access_token": token})
            await socket.receive_json()
            number = 0
            for name, password in (("open", None), ("protected", "sample-key")):
                before = set(glob.glob("/config/backups/*.tar"))
                number += 1
                await socket.send_json({"id": number, "type": "backup/generate", "agent_ids": ["backup.local"], "name": name,
                                        "include_homeassistant": True, "include_database": True, "password": password})
                answer = await socket.receive_json()
                if not answer.get("success"):
                    raise SystemExit(json.dumps(answer))
                for _ in range(120):
                    await asyncio.sleep(0.5)
                    number += 1
                    made = set(glob.glob("/config/backups/*.tar")) - before
                    await socket.send_json({"id": number, "type": "backup/info"})
                    state = (await socket.receive_json()).get("result", {}).get("state")
                    if made and state == "idle":
                        shutil.copy(made.pop(), "/config/%s.tar" % name)
                        break
                else:
                    raise SystemExit("no backup was made")


asyncio.run(main())
