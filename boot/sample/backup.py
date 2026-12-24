"""Makes the new test Home Assistant's own backups, as its user would: one open, one protected. Runs inside its container
(tools/boot_env.py take)."""

import asyncio
import glob
import json
import secrets
import shutil

import aiohttp

URL = "http://127.0.0.1:8123"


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
