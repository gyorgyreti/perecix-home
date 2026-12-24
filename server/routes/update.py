"""An installed home's own update (server/home_update.py), for its admins; and what its updater asks the new release."""

from server.home_update import NotNow
from server.routes import get, post


@get("/api/alive", access="public")
def alive(req, app):
    """For the machine's own updater only: which version answers, and whether its controller is there."""
    if req.remote_address is not None or req.client_ip() != "127.0.0.1":
        return req.send(404, {"error": "Not found"})
    return req.send(200, {"version": app.APP_VERSION, "controller": app.own_controller_online()})


def _view(req, app):
    return req.send(200, {"installed": True, **app.home_update.view()} if app.home_update else {"installed": False})


def _do(req, app, action):
    if app.home_update is None:
        return req.send(404, {"error": "Not an installed home", "code": "not_installed"})
    try:
        action(app.home_update)
    except NotNow as error:
        return req.send(409, {"error": "Not now", "code": str(error)})
    return _view(req, app)


@get("/api/admin/update", access="admin")
def state(req, app):
    return _view(req, app)


@post("/api/admin/update/look", access="admin")
def look(req, app):
    return _do(req, app, lambda update: update.look())


@post("/api/admin/update/install", access="admin")
def install(req, app):
    return _do(req, app, lambda update: update.install())


@post("/api/admin/update/stick", access="admin")
def stick(req, app):
    return _do(req, app, lambda update: update.look_on_stick())


@post("/api/admin/update/stick/install", access="admin")
def install_stick(req, app):
    return _do(req, app, lambda update: update.install_from_stick())


@post("/api/admin/update/seen", access="admin")
def seen(req, app):
    return _do(req, app, lambda update: update.forget())


@post("/api/admin/update/daily", access="admin")
def daily(req, app):
    return _do(req, app, lambda update: update.set_daily(req.data.get("on") is True))
