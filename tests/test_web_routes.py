"""The web UI's routes (server/routes): every app.<name> they use exists in central.py (a typo would show only when
that request comes), every req.<name> is something the request has, and the route table is sound."""

import ast
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from server import routes  # noqa: E402

# What a handler may use on the request (central.CentralHandler and http.server's BaseHTTPRequestHandler).
REQUEST = {"send", "user", "data", "query", "headers", "client_ip", "remote_address", "route_path", "event_user",
           "event_reason", "send_response", "send_header", "end_headers", "wfile", "close_connection"}


def central_names():
    """The names central.py defines at its top level (assignments, functions, classes, imports)."""
    tree = ast.parse((ROOT / "central.py").read_text(encoding="utf-8"))
    names = set()
    for node in tree.body:
        if isinstance(node, (ast.FunctionDef, ast.ClassDef)):
            names.add(node.name)
        elif isinstance(node, ast.Assign):
            for target in node.targets:
                names |= {item.id for item in ast.walk(target) if isinstance(item, ast.Name)}
        elif isinstance(node, ast.AnnAssign) and isinstance(node.target, ast.Name):
            names.add(node.target.id)
        elif isinstance(node, (ast.Import, ast.ImportFrom)):
            names |= {(alias.asname or alias.name).split(".")[0] for alias in node.names}
    return names


def used(module_path, variable):
    """{attribute: first line} of `variable.<attribute>` in a module."""
    tree = ast.parse(module_path.read_text(encoding="utf-8"))
    found = {}
    for node in ast.walk(tree):
        if isinstance(node, ast.Attribute) and isinstance(node.value, ast.Name) and node.value.id == variable:
            found.setdefault(node.attr, node.lineno)
    return found


class WebRoutesTest(unittest.TestCase):
    def test_every_app_name_is_in_central(self):
        known = central_names()
        for path in sorted((ROOT / "server" / "routes").glob("*.py")):
            for name, line in used(path, "app").items():
                with self.subTest(module=path.name, name=name):
                    self.assertIn(name, known, "%s:%d uses app.%s, which central.py does not define" % (path.name, line, name))

    def test_every_request_name_is_known(self):
        for path in sorted((ROOT / "server" / "routes").glob("*.py")):
            for name, line in used(path, "req").items():
                with self.subTest(module=path.name, name=name):
                    self.assertIn(name, REQUEST, "%s:%d uses req.%s" % (path.name, line, name))

    def test_routes_are_sound(self):
        seen = set()
        for route in routes.WEB.routes:
            self.assertIn(route.method, ("GET", "POST"))
            self.assertTrue(route.path.startswith("/api/") and not route.path.startswith("/api/v1"), route.path)
            self.assertNotIn((route.method, route.path), seen)
            seen.add((route.method, route.path))
        public = {route.path for route in routes.WEB.routes if route.access == "public"}
        self.assertEqual(public, {"/api/login", "/api/pair", "/api/password/forgot", "/api/password/reset", "/api/register",
                                  "/api/setup", "/api/alive",
                                  "/api/camera/hls/{token}/{name}"})
        # Changing controllers and devices for everyone, and the admin pages, are for admins.
        for route in routes.WEB.routes:
            if route.path.startswith(("/api/admin/", "/api/controllers/", "/api/device-settings", "/api/device-action")):
                self.assertEqual(route.access, "admin", route.path)

    def test_matching(self):
        route, parameters = routes.WEB.match("GET", "/api/screens/image/abc123")
        self.assertEqual((route.handler.__name__, parameters), ("screen_image", {"image": "abc123"}))
        self.assertEqual(routes.WEB.match("POST", "/api/scenes")[0].path, "/api/scenes")
        with self.assertRaises(routes.NoRoute) as caught:
            routes.WEB.match("GET", "/api/nothing")
        self.assertEqual(caught.exception.status, 404)
        with self.assertRaises(routes.NoRoute) as caught:
            routes.WEB.match("POST", "/api/state")
        self.assertEqual(caught.exception.status, 405)


if __name__ == "__main__":
    unittest.main()
