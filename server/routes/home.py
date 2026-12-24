"""The user's own home: Screens, scenes and automations (everyone, within their own access, checked by the
automations module), the UI preferences and the tiles' sizes."""

import json

from server import screens as screens_module
from server.routes import get, post

# ---- Screens --------------------------------------------------------------------------------------------------------

@get("/api/screens")
def screens(req, app):
    return req.send(200, {"screens": app.screens.list(req.user), "types": screens_module.TYPES})


@get("/api/screens/image/{image}")
def screen_image(req, app, image):
    mime, data = app.screens.image(req.user, image)
    # Private to its owner: never kept by a shared cache.
    return req.send(200, data, mime, headers={"Cache-Control": "private, max-age=86400"})


@post("/api/screens")
def create_screen(req, app):
    return req.send(200, {"id": app.screens.create(req.user, req.data)})


@post("/api/screens/update")
def update_screen(req, app):
    app.screens.update(req.user, req.data)
    return req.send(200, {"ok": True})


@post("/api/screens/delete")
def delete_screen(req, app):
    app.screens.delete(req.user, req.data.get("id"))
    return req.send(200, {"ok": True})


@post("/api/screens/tiles")
def screen_tiles(req, app):
    app.screens.save_tiles(req.user, req.data.get("id"), req.data.get("tiles"))
    return req.send(200, {"ok": True})


# ---- scenes and automations -----------------------------------------------------------------------------------------

@get("/api/automations")
def automations(req, app):
    return req.send(200, app.automations.describe(req.user))


@post("/api/scenes/run")
def run_scene(req, app):
    return req.send(200, app.automations.run_scene(req.user, req.data.get("id")))


# A change answers with what it returns and the user's whole list again.
CHANGES = {
    "/api/scenes": lambda app, user, data: {"id": app.automations.save_scene(user, data)},
    "/api/scenes/delete": lambda app, user, data: app.automations.delete_scene(user, data.get("id")),
    "/api/automations": lambda app, user, data: {"id": app.automations.save_automation(user, data)},
    "/api/automations/delete": lambda app, user, data: app.automations.delete_automation(user, data.get("id")),
    "/api/automations/run": lambda app, user, data: app.automations.run_automation(data.get("id"), user),
    "/api/automations/location": lambda app, user, data: app.automations.set_location(user, data),
}


def _change(req, app):
    result = CHANGES[req.route_path](app, req.user, req.data)
    return req.send(200, {**(result or {}), "data": app.automations.describe(req.user)})


for _path in CHANGES:
    post(_path)(_change)


# ---- preferences and tiles ------------------------------------------------------------------------------------------

def _id_list(value):
    return isinstance(value, list) and len(value) <= 500 and all(isinstance(item, str) and 0 < len(item) <= 128 for item in value)


@post("/api/preferences")
def preferences(req, app):
    """The user's own UI preferences; partial update, a null value removes one (back to the default)."""
    updates = {}
    for key, value in req.data.items():
        if key == "language" and value in ("hu", "en", None):
            updates[key] = value
        elif key == "overview_view" and value in ("cards", "map", None):
            updates[key] = value
        elif key == "location_order" and (value is None or _id_list(value)):
            updates[key] = value
        elif key == "device_order" and (value is None or (
                isinstance(value, dict) and len(value) <= 200
                and all(isinstance(k, str) and 0 < len(k) <= 128 and _id_list(v) for k, v in value.items()))):
            updates[key] = value
        else:
            raise ValueError("Invalid preference: %s" % key)
    user_id = req.user["id"]
    with app.lock, app.db:
        for key, value in updates.items():
            if value is None:
                app.db.execute("DELETE FROM user_preferences WHERE user_id = ? AND key = ?", (user_id, key))
                continue
            if key == "device_order":
                # Merged per location, so saving one location keeps the others.
                row = app.db.execute("SELECT value FROM user_preferences WHERE user_id = ? AND key = 'device_order'",
                                     (user_id,)).fetchone()
                value = {**(json.loads(row["value"]) if row else {}), **value}
            app.db.execute("INSERT OR REPLACE INTO user_preferences (user_id, key, value) VALUES (?, ?, ?)",
                           (user_id, key, json.dumps(value)))
    app.changed()
    return req.send(200, {"ok": True})


@post("/api/layout")
def layout(req, app):
    """The user's own tile size for a device they can see; a channel shown as a tile of its own ("<device id>#<channel>")
    has its own size."""
    target, device_id, size = req.data.get("target"), req.data.get("device_id"), req.data.get("size")
    if not isinstance(target, str) or not isinstance(device_id, str) \
            or not 0 < len(target) <= 128 or not 0 < len(device_id) <= 128 \
            or size not in ("small", "medium", "large", None):
        raise ValueError("Invalid widget layout")
    if target not in app.edge_ids:
        return req.send(404, {"error": "The controller was not found."})
    base, _, channel = device_id.partition("#")
    app.accounts.require(req.user, target, base, "view", int(channel) if channel.isdigit() else None)
    user_id = req.user["id"]
    with app.lock, app.db:
        if size is None:
            app.db.execute("DELETE FROM user_widget_layout WHERE user_id = ? AND target = ? AND device_id = ?",
                           (user_id, target, device_id))
        else:
            app.db.execute("""INSERT INTO user_widget_layout (user_id, target, device_id, size) VALUES (?, ?, ?, ?)
                ON CONFLICT(user_id, target, device_id) DO UPDATE SET size = excluded.size""",
                           (user_id, target, device_id, size))
    app.changed()
    return req.send(200, {"ok": True})
