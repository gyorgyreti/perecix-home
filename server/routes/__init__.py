"""The web UI's own HTTP routes (/api/…; the public API, /api/v1, is api_v1.py's). Each route registers itself once
here, with who may call it, so the access rule sits beside the path and not inside the handler:

    @post("/api/devices/add", access="admin")
    def add_device(req, app):
        return req.send(201, app.directory.add(req.data.get("target"), req.data))

access: "public" (no sign-in), "user" (signed in; the default) or "admin". Path parameters in braces, as in
api_router (`/api/screens/image/{image}`), are given to the handler by name.

A handler is called as handler(req, app, **parameters):
- req: the request (central.CentralHandler): req.send(status, body, …), req.user (the signed-in user; None on a
  public route), req.data (a POST's JSON object), req.query (a GET's query, parse_qs), req.headers,
  req.client_ip(), req.remote_address (set when it came through the remote-access relay).
- app: the running central (the central.py module): its services (app.accounts, app.directory, app.automations…),
  its state (app.edge_ids, app.lock, app.db…) and its helpers (app.changed(), app.ask_edge()…). A test checks that
  every app.<name> used here exists in central.py.

The modules: account (sign-in, the user's own account), admin (users, mail, remote access, the central role, the
event log, backups), devices (controllers, devices, commands, settings), camera, home (Screens, scenes,
automations, preferences).
"""

from dataclasses import dataclass

from server.api_router import NoRoute, compile_path, path_parameters

ACCESS = ("public", "user", "admin")


@dataclass(frozen=True)
class WebRoute:
    method: str
    path: str
    handler: object
    access: str
    pattern: object


class WebRouter:
    def __init__(self):
        self.routes = []

    def route(self, method, path, access="user"):
        if access not in ACCESS:
            raise ValueError("unknown access %r" % access)
        if any(other.method == method and other.path == path for other in self.routes):
            raise ValueError("%s %s is registered twice" % (method, path))

        def register(handler):
            self.routes.append(WebRoute(method, path, handler, access, compile_path(path)))
            return handler
        return register

    def match(self, method, path):
        """(route, parameters), or raises NoRoute (404, or 405 when the path exists with another method)."""
        found_path = False
        for route in self.routes:
            matched = route.pattern.match(path)
            if not matched:
                continue
            found_path = True
            if route.method == method:
                return route, path_parameters(matched)
        raise NoRoute(405 if found_path else 404)


WEB = WebRouter()


def get(path, access="user"):
    return WEB.route("GET", path, access)


def post(path, access="user"):
    return WEB.route("POST", path, access)


def first(query, name, default=None):
    """A GET query's first value of `name`."""
    return query.get(name, [default])[0]


# Each module registers its routes on WEB when imported.
from server.routes import account, admin, ai, camera, devices, home, plugins, satellites, update, voice  # noqa: E402,F401
