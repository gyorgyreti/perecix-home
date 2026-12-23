"""The admins' plugins page (server/plugins.py): every plugin of the release, turned on or off, its licence (accepted
at the first install), its settings, and per controller where it is and why not."""

from server.plugins import PluginRefused
from server.routes import first, get, post

MESSAGES = {"unknown_plugin": "No such plugin", "deprecated": "This plugin is being retired: it cannot be turned on",
            "conflict": "It cannot be on together with another plugin", "needs_plugins": "It needs other plugins on",
            "licence_not_accepted": "Its licence has to be accepted first", "needed_by": "Other plugins need it",
            "unknown_setting": "No such setting", "invalid_setting": "Invalid value"}


def _refused(req, refused):
    return req.send(409, {"error": MESSAGES.get(refused.code, refused.code), "code": refused.code, **refused.details})


def _view(req, app):
    state = app.controllers_state()
    return {"plugins": app.plugins.overview(state["edges"], app.edge_systems, app.central_edge_id)}


@get("/api/admin/plugins", access="admin")
def plugins(req, app):
    return req.send(200, _view(req, app))


@get("/api/admin/plugins/licence", access="admin")
def licence(req, app):
    text = app.plugins.licence_text(first(req.query, "id"))
    if text is None:
        return req.send(404, {"error": "No licence text", "code": "no_licence"})
    return req.send(200, {"text": text})


@post("/api/admin/plugins/enable", access="admin")
def enable(req, app):
    """{id, accept (its licence, at the first install), with_requirements (turn on the plugins it needs too)}."""
    try:
        turned = app.plugins.enable(req.user["id"], req.data.get("id"), req.data.get("accept") is True,
                                    req.data.get("with_requirements") is True)
    except PluginRefused as refused:
        return _refused(req, refused)
    app.events.record("admin", "plugin_enabled", actor=req.user, ip=req.client_ip(), details={"plugins": turned})
    app.changed()
    return req.send(200, _view(req, app))


@post("/api/admin/plugins/disable", access="admin")
def disable(req, app):
    try:
        app.plugins.disable(req.user["id"], req.data.get("id"))
    except PluginRefused as refused:
        return _refused(req, refused)
    app.events.record("admin", "plugin_disabled", actor=req.user, ip=req.client_ip(), details={"plugin": req.data.get("id")})
    app.changed()
    return req.send(200, _view(req, app))


@post("/api/admin/plugins/settings", access="admin")
def settings(req, app):
    try:
        app.plugins.set_settings(req.user["id"], req.data.get("id"), req.data.get("values"))
    except PluginRefused as refused:
        return _refused(req, refused)
    app.changed()
    return req.send(200, _view(req, app))
