"""A small route table for the HTTP API: each endpoint registers itself once, with what the API's description needs
(a summary, its body and answer, its errors, the token scope it needs), and the same entry both answers the request
and makes the OpenAPI document (openapi.py). So an endpoint cannot exist without being described.

No framework: the central stays on http.server. A route's path holds parameters in braces:
    /api/v1/devices/{device_id}/{channel}/{capability}
`{channel}` is a number (1-6 digits, given to the handler as an int); every other parameter is one path segment
(1-160 characters, URL-decoded). A handler is called as handler(ctx, **parameters); see api_v1.py for the ctx.
"""

import re
from dataclasses import dataclass, field
from urllib.parse import unquote

# Parameters that are not plain text: (regex, conversion, OpenAPI schema).
PARAMETER_TYPES = {
    "channel": (r"\d{1,6}", int, {"type": "integer", "minimum": 1}),  # a hub's children too: 1001, 2867 …
}
TEXT_PARAMETER = (r"[^/]{1,160}", unquote, {"type": "string"})
SCOPES = ("read", "control")


@dataclass(frozen=True)
class Route:
    method: str
    path: str
    summary: str
    handler: object
    #: The request body's JSON schema (None: no body).
    body: dict = None
    #: The answer's schema (under 200).
    response: dict = field(default_factory=lambda: {"type": "object"})
    #: The answer's content type.
    content: str = "application/json"
    #: The error statuses it may answer with (each refers to the shared Error response).
    errors: tuple = ()
    #: The token scope it needs: "read" (any token) or "control".
    scope: str = "read"
    pattern: object = None

    @property
    def parameters(self):
        """The path's parameters in order: [(name, OpenAPI schema)]."""
        return [(name, PARAMETER_TYPES.get(name, TEXT_PARAMETER)[2]) for name in re.findall(r"\{(\w+)\}", self.path)]


class NoRoute(Exception):
    """No route for a request: `status` is 404 (no such path) or 405 (the path exists, not with this method)."""

    def __init__(self, status):
        super().__init__(status)
        self.status = status


def compile_path(path):
    """The path's regex, its parameters as named groups."""
    parts = re.split(r"(\{\w+\})", path)
    regex = ""
    for part in parts:
        name = part[1:-1] if part.startswith("{") else None
        regex += "(?P<%s>%s)" % (name, PARAMETER_TYPES.get(name, TEXT_PARAMETER)[0]) if name else re.escape(part)
    return re.compile(regex + r"\Z")


def path_parameters(matched):
    """A matched path's parameters, converted ({channel}: an int, the others URL-decoded text)."""
    return {name: PARAMETER_TYPES.get(name, TEXT_PARAMETER)[1](text) for name, text in matched.groupdict().items()}


class Router:
    def __init__(self):
        self.routes = []

    def route(self, method, path, summary, *, body=None, response=None, content="application/json", errors=(),
              scope=None):
        """Registers the decorated function as `method path`. POST routes need the "control" scope unless told."""
        method = method.upper()
        scope = scope or ("control" if method == "POST" else "read")
        if scope not in SCOPES:
            raise ValueError("unknown scope %r" % scope)
        if any(other.method == method and other.path == path for other in self.routes):
            raise ValueError("%s %s is registered twice" % (method, path))

        def register(handler):
            self.routes.append(Route(method, path, summary, handler, body, response or {"type": "object"}, content,
                                     tuple(str(code) for code in errors), scope, compile_path(path)))
            return handler
        return register

    def match(self, method, path):
        """(route, parameters) for a request, or raises NoRoute (404, or 405 when only the method is wrong)."""
        found_path = False
        for route in self.routes:
            matched = route.pattern.match(path)
            if not matched:
                continue
            found_path = True
            if route.method != method.upper():
                continue
            return route, path_parameters(matched)
        raise NoRoute(405 if found_path else 404)
