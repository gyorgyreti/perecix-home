"""Running scenes and automations: their actions (a device's command, a setting, a tag's devices, a message, a
wait), the run log, and the notifications.

A part of Automations (server/automations.py): its methods use the state that class sets up."""

import json
import time
import uuid

from server.automation_features import snapshot_channel
from server.automation_rules import (
    CLIMATE_CHOICES,
    CLIMATE_SWITCHES,
    COMMAND_WAIT,
    CONTROLLABLE,
    RUNS_KEPT,
    WAIT_UNITS,
    is_admin,
    wait_until_moment,
)
from server.errors import ApiFailure


class Runs:
    def run_scene(self, user, scene_id):
        """A user runs a scene they can see; every device in it needs control access."""
        scene = next((item for item in self._scenes() if item["id"] == scene_id), None)
        if scene is None or not (is_admin(user) or scene["shared"] or scene["owner_id"] == user["id"]):
            raise ApiFailure(404, "not_found", "Unknown scene")
        for action in scene["actions"]:
            if action.get("type") != "tag":  # a tag's devices are checked one by one when it runs
                self.accounts.require(user, action["target"], action["device_id"], "control", action.get("channel", 1))
        return self._record("scene", scene, user, self._apply_all(user, scene["actions"]))

    def run_automation(self, automation_id, started_by):
        """Runs an automation's actions with its owner's access. `started_by` is a user, or None for the trigger."""
        automation = next((item for item in self._automations() if item["id"] == automation_id), None)
        if automation is None:
            raise ApiFailure(404, "not_found", "Unknown automation")
        if started_by is not None and not is_admin(started_by) and automation["owner_id"] != started_by["id"]:
            raise ApiFailure(403, "forbidden", "Only its owner or an admin can run it")
        owner = self._user(automation["owner_id"])
        if owner is None:
            raise ApiFailure(409, "owner_missing", "The automation's owner no longer exists")
        with self.lock:
            if automation_id in self.running:
                raise ApiFailure(409, "already_running", "The automation is running now")
            self.running.add(automation_id)
        try:
            results = []
            scenes = {scene["id"]: scene for scene in self._scenes()}
            for action in automation["actions"]:
                if action["type"] in ("wait", "wait_until"):
                    seconds = (action["amount"] * WAIT_UNITS[action["unit"]] if action["type"] == "wait"
                               else max(0.0, wait_until_moment(action["at"]) - time.time()))
                    if not self._wait(automation_id, seconds, manual=started_by is not None):
                        results.append({"type": "wait", "ok": False, "error": "stopped"})
                        break  # turned off or deleted while waiting: the rest is not done
                    results.append({"type": "wait", "ok": True})
                elif action["type"] in ("device", "tag"):
                    results.extend(self._apply_all(owner, [action]))
                elif action["type"] == "setting":
                    results.append(self._apply_setting(owner, action))
                elif action["type"] == "scene":
                    scene = scenes.get(action["scene_id"])
                    results.extend(self._apply_all(owner, scene["actions"]) if scene else
                                   [{"type": "scene", "ok": False, "error": "scene_missing"}])
                else:
                    results.append(self._notify(owner, automation, action))
            return self._record("automation", automation, started_by, results)
        finally:
            with self.lock:
                self.running.discard(automation_id)

    def _wait(self, automation_id, seconds, manual=False):
        """Waits between actions; False if the automation was turned off or deleted meanwhile (then it stops).
        A run started by hand goes on while the automation is off; only deleting it stops that one."""
        end = time.time() + seconds
        while True:
            left = end - time.time()
            if left <= 0:
                return True
            self.sleep(min(1.0, left))
            with self.lock:
                row = self.db.execute("SELECT enabled FROM automations WHERE id = ?", (automation_id,)).fetchone()
            if row is None or (not manual and not row["enabled"]):
                return False

    def _record(self, source, item, started_by, results):
        ok = all(result["ok"] for result in results)
        now = time.time()
        with self.lock, self.db:
            self.db.execute("""INSERT INTO automation_runs
                (id, source, source_id, name, started_at, started_by, ok, results, owner_id, started_by_id)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                            (uuid.uuid4().hex, source, item["id"], item["name"], now,
                             started_by["name"] if started_by else "trigger", int(ok), json.dumps(results),
                             item["owner_id"], started_by["id"] if started_by else None))
            self.db.execute("""DELETE FROM automation_runs WHERE id NOT IN (
                SELECT id FROM automation_runs ORDER BY started_at DESC LIMIT ?)""", (RUNS_KEPT,))
            if source == "automation":
                self.db.execute("UPDATE automations SET last_run_at = ?, last_ok = ? WHERE id = ?", (now, int(ok), item["id"]))
        self.changed()
        if self.on_run is not None:
            try:
                self.on_run(source, item, started_by, ok)
            except Exception as error:  # the log must never stop an automation
                print("automation log: %s" % error, flush=True)
        return {"ok": ok, "results": results}

    def _notify(self, owner, automation, action):
        recipients = action["recipients"]
        if recipients == "self":
            ids = [owner["id"]]
        elif not is_admin(owner):
            ids = []  # only admins may notify others (the owner may have lost the admin role since)
        elif recipients == "admins":
            ids = self.accounts._admin_ids()
        else:
            existing = {user["id"] for user in self.accounts.users()}
            ids = [user_id for user_id in recipients if user_id in existing]
        data = {"automation_id": automation["id"], "name": automation["name"], "text": action["message"]}
        if ids and action.get("camera"):
            picture = self._camera_picture(owner, action["camera"])
            data.update(camera_target=action["camera"]["target"], camera_device_id=action["camera"]["device_id"],
                        **({"camera_picture": picture} if picture else {}))
        if ids:
            self.accounts.notify(ids, "automation", data)
        return {"type": "notify", "ok": bool(ids), **({} if ids else {"error": "no_recipients"})}

    def _camera_picture(self, owner, camera):
        """Takes a picture with the camera (its "snapshot" action: the controller keeps it with its event pictures)
        and gives its id, or None (the camera is off, offline, in privacy mode, or the owner lost access to it)."""
        device = self._devices().get((camera["target"], camera["device_id"]))
        channel = snapshot_channel(device) if device else None
        if channel is None or self.accounts.level(owner, camera["target"], camera["device_id"], channel) is None \
                or not device.get("online", True) or self.camera_pictures is None:
            return None
        started = time.time() - 1
        error = self._command(camera["target"], camera["device_id"], {"action": "capability", "params": {
            "channel": channel, "capability": "camera", "instance": 1, "action": "snapshot", "args": {}}})
        if error:
            return None
        try:
            pictures = self.camera_pictures(camera["target"], camera["device_id"]) or []
        except Exception:  # the controller did not answer: the notification goes without its picture
            return None
        taken = [item for item in pictures if item.get("event") == "snapshot" and (item.get("at") or 0) >= started]
        return max(taken, key=lambda item: item["at"])["id"] if taken else None

    def _apply_all(self, user, actions):
        results = []
        for action in actions:
            results.extend(self._apply_tag(user, action) if action.get("type") == "tag"
                           else [self._apply_setting(user, action)] if action.get("type") == "setting" else [self._apply(user, action)])
        return results

    def _apply_tag(self, user, action):
        """Every device (on a multi-channel one, every channel) carrying the tag, as the user may control it."""
        tag, on = action["tag"].casefold(), action["state"]["on"]
        has = lambda tags: any(item.casefold() == tag for item in tags or [])
        results = []
        for (target, device_id), device in self._devices().items():
            if isinstance(device.get("channels"), list):
                for channel in device["channels"]:
                    item = next((capability for capability in channel.get("capabilities", [])
                                 if capability.get("type") in ("switch", "light", "media")), None)
                    if not has(channel.get("tags")) or item is None:
                        continue
                    result = {"type": "tag", "tag": action["tag"], "target": target, "device_id": device_id,
                              "channel": channel.get("index"), "name": channel.get("name") or device.get("name")}
                    if self.accounts.level(user, target, device_id, channel.get("index")) != "control":
                        results.append(dict(result, ok=False, error="forbidden"))
                    elif not device.get("controller_online", True) or not device.get("online", True):
                        results.append(dict(result, ok=False, error="offline"))
                    elif (item.get("state") or {}).get("on") == on:
                        results.append(dict(result, ok=True, changed=False))
                    else:
                        error = self._command(target, device_id, {"action": "capability", "params": {
                            "channel": channel.get("index"), "capability": item["type"], "instance": item.get("instance", 1),
                            "set": {"on": on}}})
                        results.append(dict(result, ok=not error, changed=not error, **({"error": error} if error else {})))
            elif has(device.get("tags")) and device.get("kind") in CONTROLLABLE:
                results.append(dict(self._apply(user, {"type": "device", "target": target, "device_id": device_id,
                                                       "state": {"on": on}}), type="tag", tag=action["tag"]))
        return results

    def _apply(self, user, action):
        """Brings one device to the desired state with as few commands as needed."""
        result = {"type": "device", "target": action["target"], "device_id": action["device_id"]}
        device = self._devices().get((action["target"], action["device_id"]))
        if device is None:
            return dict(result, ok=False, error="device_missing")
        result["name"] = device.get("name")
        if self.accounts.level(user, action["target"], action["device_id"], 1) != "control":
            return dict(result, ok=False, error="forbidden")
        wanted = action["state"]
        # A real TV in deep standby looks offline but can still be woken.
        waking = device.get("kind") == "tv" and device.get("real") and wanted["on"]
        if not device.get("controller_online", True) or not (device.get("online", True) or waking):
            return dict(result, ok=False, error="offline")
        operations = []
        if device.get("kind") == "media_player":
            capability = lambda body: {"action": "capability", "params": {"channel": 1, "capability": "media",
                                                                          "instance": 1, **body}}
            if wanted.get("volume") is not None:
                operations.append(capability({"set": {"volume": wanted["volume"]}}))
            if wanted["on"]:
                operations.append(capability({"action": "play_media", "args": dict(wanted["play"])}))
            elif device.get("on") is not False:
                operations.append(capability({"set": {"on": False}}))
        elif device.get("kind") == "climate":
            values = {key: wanted[key] for key in ("mode", "target_temperature", *CLIMATE_CHOICES, *CLIMATE_SWITCHES)
                      if wanted.get(key) is not None}
            values = {"mode": "off"} if not wanted["on"] else {"on": True, **values}
            operations.append({"action": "capability", "params": {"channel": 1, "capability": "climate", "instance": 1,
                                                                  "set": values}})
        elif device.get("kind") == "baby_swing":
            # Safety (MAMAROO-B1): never switched on, never started. Off: switched off. On: only while it runs.
            if not wanted["on"]:
                values = {"on": False} if device.get("on") is not False else {}
            elif device.get("on") is not True:
                return dict(result, ok=False, error="swing_not_running")
            else:
                values = {key: wanted[key] for key in ("pattern", "speed", "sound", "track", "volume")
                          if wanted.get(key) is not None}
                if wanted.get("moving") is False:
                    values["moving"] = False
            if values:
                operations.append({"action": "capability", "params": {"channel": 1, "capability": "swing", "instance": 1,
                                                                      "set": values}})
        elif device.get("kind") == "key_finder":  # its beep (channel 2), sent each time: it stops by itself
            operations.append({"action": "capability", "params": {"channel": 2, "capability": "binary", "instance": 1,
                                                                  "set": {"value": wanted["on"]}}})
        elif device.get("kind") == "tv" and device.get("real"):
            if device.get("on") != wanted["on"] or device.get("on") is None:
                operations.append({"on": wanted["on"]})  # the controller decides by the TV's state
        elif device.get("kind") == "tv":
            if device.get("on") is None:
                return dict(result, ok=False, error="state_unknown")
            if device["on"] != wanted["on"]:
                operations.append({"action": "key", "params": {"key": "power"}})
        else:
            if wanted.get("brightness") is not None and device.get("brightness") != wanted["brightness"]:
                operations.append({"brightness": wanted["brightness"]})
            if device.get("on") != wanted["on"]:
                operations.append({"on": wanted["on"]})
        for operation in operations:
            error = self._command(action["target"], action["device_id"], operation)
            if error:
                return dict(result, ok=False, error=error)
        return dict(result, ok=True, changed=bool(operations))

    def _command(self, target, device_id, operation):
        """Sends one command and waits until the controller confirms it; returns an error code or None."""
        deadline = time.time() + COMMAND_WAIT
        while True:
            status, body = self.send_command(target, device_id, operation)
            if status == 409 and "pending" in str(body.get("error", "")) and time.time() < deadline:
                time.sleep(0.3)  # an earlier command to the same device is still on its way
                continue
            break
        if status == 200:
            return None
        if status != 202:
            return "offline" if status == 409 else "command_failed"
        while time.time() < deadline:
            with self.lock:
                row = self.db.execute("SELECT status FROM commands WHERE id = ?", (body["id"],)).fetchone()
            if row and row["status"] == "completed":
                return None
            if row is None or row["status"] in ("failed", "expired"):
                return "command_failed"
            time.sleep(0.2)
        return "timeout"

    # --- triggers ------------------------------------------------------------------------------------
