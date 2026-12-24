"""Fills the test Home Assistant with an invented home: its first account, rooms, a second user, devices in rooms.
Runs inside its container (tools/boot_env.py), which has aiohttp. A second run changes nothing."""

import asyncio
import json
import os

import aiohttp

URL = "http://127.0.0.1:8123"
CLIENT = URL + "/"
LOGIN = json.loads(os.environ["SAMPLE_LOGIN"])
ROOMS = ["Living room", "Kitchen", "Bedroom"]
# The demo integration's devices: which room each goes to, by a part of its name.
PLACES = {"Ceiling": "Living room", "Kitchen": "Kitchen", "Bed": "Bedroom"}


async def post(session, path, data, token=None, form=False):
    headers = {"Authorization": "Bearer " + token} if token else {}
    async with session.post(URL + path, headers=headers, **{"data" if form else "json": data}) as answer:
        if answer.status >= 400:
            raise SystemExit("%s: %s %s" % (path, answer.status, await answer.text()))
        return await answer.json()


async def main():
    async with aiohttp.ClientSession() as session:
        async with session.get(URL + "/api/onboarding") as answer:
            steps = {step["step"]: step["done"] for step in await answer.json()} if answer.status == 200 else {"user": True}
        if steps["user"]:
            print("The invented home is already there.")
            return
        code = (await post(session, "/api/onboarding/users", {
            "client_id": CLIENT, "name": "Sample Admin", "language": "hu", **LOGIN}))["auth_code"]
        token = (await post(session, "/auth/token", {
            "grant_type": "authorization_code", "code": code, "client_id": CLIENT}, form=True))["access_token"]
        for step in ("core_config", "analytics"):
            await post(session, "/api/onboarding/" + step, {}, token)
        await post(session, "/api/onboarding/integration", {"client_id": CLIENT, "redirect_uri": CLIENT}, token)

        async with session.ws_connect(URL + "/api/websocket") as socket:
            await socket.receive_json()
            await socket.send_json({"type": "auth", "access_token": token})
            await socket.receive_json()
            number = 0

            async def ask(kind, **data):
                nonlocal number
                number += 1
                await socket.send_json({"id": number, "type": kind, **data})
                while True:
                    message = await socket.receive_json()
                    if message.get("id") == number and message["type"] == "result":
                        if not message["success"]:
                            raise SystemExit("%s: %s" % (kind, message["error"]))
                        return message["result"]

            # The web page answers before the integrations are ready.
            for _ in range(60):
                if (await ask("get_config"))["state"] == "RUNNING":
                    break
                await asyncio.sleep(1)
            rooms = {area["name"]: area["area_id"] for area in await ask("config/area_registry/list")}
            for name in ROOMS:
                if name not in rooms:
                    rooms[name] = (await ask("config/area_registry/create", name=name))["area_id"]
            await ask("config/auth/create", name="Sample Guest", group_ids=["system-users"])
            placed = 0
            for device in await ask("config/device_registry/list"):
                room = next((room for part, room in PLACES.items() if part in (device["name"] or "")), None)
                if room:
                    await ask("config/device_registry/update", device_id=device["id"], area_id=rooms[room])
                    placed += 1
            states = await ask("get_states")
            count = {kind: sum(state["entity_id"].startswith(kind + ".") for state in states)
                     for kind in ("light", "scene", "automation")}
            print("The invented home: %d rooms, 2 users, %d devices in rooms, %d lights, %d scene(s), %d automations."
                  % (len(rooms), placed, count["light"], count["scene"], count["automation"]))
            if not (placed and all(count.values())):
                raise SystemExit("Something of the invented home is missing.")


asyncio.run(main())
