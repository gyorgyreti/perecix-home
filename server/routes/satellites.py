"""The voice satellites (server/satellites.py): an admin adds, places and removes them; anyone signed in may mute one
(or all of them) and turn it back on. Their list and states are in /api/state (`satellites`)."""

from server.errors import ApiFailure
from server.routes import post


def _record(req, app, action, row, **details):
    app.events.record("system", action, actor=req.user, ip=req.client_ip(),
                      details={**({"satellite": row["name"], "room": row["room"]} if row else {}), **details})


def _user(app, req):
    """The user the satellite acts as: the one given, else who adds it."""
    wanted = req.data.get("user_id", req.user["id"])
    if not isinstance(wanted, str) or app.accounts.user(wanted) is None:
        raise ApiFailure(400, "invalid_user", "No such user", {"user_id": "invalid_user"})
    return wanted


@post("/api/satellites/add", access="admin")
def add(req, app):
    """{"name", "room", "simulated"?, "host", "port"?, "key"?, "user_id"?}: without a key the satellite is a new one and
    gets its own. What fails is told by its code (satellite_unreachable, satellite_auth_failed…)."""
    row = app.satellites.add(req.data, _user(app, req))
    _record(req, app, "satellite_added", row)
    return req.send(201, {"id": row["id"]})


@post("/api/satellites/update", access="admin")
def update(req, app):
    """{"id", "name"?, "room"?, "user_id"?}"""
    values = {name: req.data[name] for name in ("name", "room") if name in req.data}
    if "user_id" in req.data:
        values["user_id"] = _user(app, req)
    row = app.satellites.update(req.data.get("id"), values)
    _record(req, app, "satellite_changed", row)
    return req.send(200, {"ok": True})


@post("/api/satellites/remove", access="admin")
def remove(req, app):
    """{"id"}: its key goes too (a satellite paired from here can be paired again)."""
    _record(req, app, "satellite_removed", app.satellites.remove(req.data.get("id")))
    return req.send(200, {"ok": True})


@post("/api/satellites/mute")
def mute(req, app):
    """{"muted": true|false, "id"?}: one satellite, or all of them; it stops sending its sound."""
    muted = req.data.get("muted")
    if type(muted) is not bool:
        raise ValueError("The body is {muted: true or false, id?}")
    row = app.satellites.mute(req.data.get("id"), muted)
    _record(req, app, "satellite_muted" if muted else "satellite_unmuted", row)
    return req.send(200, {"ok": True})


@post("/api/satellites/say", access="admin")
def say(req, app):
    """{"id", "text", "others"?}: a sentence said beside a simulated satellite (`others`: the others hear it from afar)."""
    app.satellites.say(req.data.get("id"), req.data.get("text"), req.data.get("others") is True)
    return req.send(200, {"ok": True})


@post("/api/satellites/drop", access="admin")
def drop(req, app):
    """{"id"}: a simulated satellite's connection breaks (it comes back by itself)."""
    app.satellites.drop(req.data.get("id"))
    return req.send(200, {"ok": True})
