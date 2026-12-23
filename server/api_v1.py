"""The public API, version 1: devices as device -> channel -> capability, and the catalogue.

Built from the same per-user state the web UI gets (`snapshot(user)`), so an outside app sees exactly what its
user may see. Only grows: a new field or endpoint is fine, anything that would break goes to v2 (see
docs/driver-standard.md).

Device ids: a real device keeps its own id (`d-…`, unique everywhere). A simulated one's id repeats across
controllers ("lamp"), so it is `<controller>--<id>` here.
"""

from drivers._core import legacy
from drivers._core.address import Address
from drivers._core.catalog import default_catalog
from drivers._core.errors import DriverError
from server.api_router import NoRoute, Router

API_VERSION = 1


def device_id(target, device):
    return device["id"] if device["id"].startswith("d-") else "%s--%s" % (target, device["id"])


def device_v1(target, device, ai_levels=None, simulated_controller=False):
    """The device in v1 form. `ai_levels` (an AI token's request): {(channel, "<type>#<instance>"): levels}; each
    capability then says what the AI may do with it ("ai"), and a capability the AI may not read has no state."""
    model = legacy.describe(device).to_dict()
    value = {"id": device_id(target, device), "controller": target, "name": device.get("name"),
             "online": device.get("online"), "channels": model["channels"], "tags": device.get("tags") or []}
    # Each channel's tags (a single-channel device's are the device's).
    own = {channel.get("index"): channel.get("tags") or [] for channel in device.get("channels") or []}
    for channel in value["channels"]:
        channel["tags"] = own.get(channel["index"], []) if own else value["tags"]
    for key in ("access", "protected", "real", "driver", "problem"):
        if device.get(key) is not None:
            value[key] = device[key]
    # Simulated: the device itself (a driver's mock) or the controller it is on (a DEV controller of mocks). Nothing
    # real is switched or read then; an AI is told so (and says so).
    value["simulated"] = bool(device.get("simulated") or simulated_controller)
    if ai_levels is not None:
        value.pop("real", None)  # the central's own bookkeeping (handled by the real-device code), not "a real device"
        catalog = default_catalog()
        for channel in value["channels"]:
            for item in channel.get("capabilities") or []:
                levels = ai_levels.get((channel["index"], "%s#%d" % (item["type"], item.get("instance", 1))),
                                       {"read": "deny", "write": "deny"})
                item["ai"] = levels
                if levels.get("read") != "allow":
                    item["state"] = {}  # not for an AI (a camera, a door, presence): asked in Perecix Home
                    continue
                kind = item["type"].split(":", 1)[0] if item["type"].startswith("sensor:") else item["type"]
                known = set((catalog.capabilities.get(kind) or {}).get("properties") or {}) | {"value"}
                # Only the catalogue's own properties: whatever else a driver put there stays with the central.
                item["state"] = {key: state for key, state in (item.get("state") or {}).items() if key in known}
    return value


def devices(state, ai_levels=None):
    """Every device the user may see, in v1 form. `ai_levels(target, device)`: an AI token's levels (see device_v1)."""
    result = []
    for edge in state.get("edges", []):
        simulated = bool((edge.get("system") or {}).get("simulated"))
        result += [device_v1(edge["id"], device, ai_levels(edge["id"], device) if ai_levels else None, simulated)
                   for device in edge.get("devices", [])]
    return result


def _levels(ctx):
    """The context's AI levels function (an AI token's request), or None."""
    return getattr(ctx, "ai_levels", None) if isinstance(getattr(ctx, "ai_token", None), dict) else None


def tags(state):
    """Every tag the user sees, each once whatever its case, with its devices (and channels)."""
    found = {}
    for device in devices(state):
        for channel in device["channels"]:
            for tag in channel.get("tags") or []:
                entry = found.setdefault(tag.casefold(), {"tag": tag, "devices": []})
                place = next((item for item in entry["devices"] if item["id"] == device["id"]), None)
                if place is None:
                    entry["devices"].append({"id": device["id"], "name": device["name"], "channels": [channel["index"]]})
                elif channel["index"] not in place["channels"]:
                    place["channels"].append(channel["index"])
    return sorted(found.values(), key=lambda entry: entry["tag"].casefold())


def simulated(state, target, device):
    """Whether a device (as the state holds it) is simulated: itself, or the controller it is on."""
    edge = next((item for item in state.get("edges", []) if item["id"] == target), {})
    return bool((device or {}).get("simulated") or (edge.get("system") or {}).get("simulated"))


def find(state, wanted):
    """(controller, the device as the state holds it) for a v1 device id, or (None, None)."""
    for edge in state.get("edges", []):
        for device in edge.get("devices", []):
            if device_id(edge["id"], device) == wanted:
                return edge["id"], device
    return None, None


# ---- the endpoints ---------------------------------------------------------------------------------------------
#
# Each is registered on ROUTER (api_router.py) with what its description needs; openapi.py makes the document from
# these entries. A handler gets a `ctx` from the central:
#   ctx.state()                      the user's state (already filtered to what the user may see)
#   ctx.body                         the JSON body of a POST
#   ctx.command(request)             sends one of today's device commands (the central answers the request)
#   ctx.live(request)                passes a live value to the controller (the central answers)
#   ctx.apply_tag(request)           every device (channel) with a tag on or off -> the results
#   ctx.camera_snapshot(target, id)  a camera's picture now (the central answers)
#   ctx.events()                     the Server-Sent Events stream (the central answers)
#   ctx.assist(text, language, conversation_id, choice)  the assistant's answer (server/assist), as the user
#   ctx.assist_suggestions(language)  the sentences it offers (this user's home)
#   ctx.scenes(), ctx.automations_list(), ctx.run(kind, id)  scenes and automations (run with the central's checks)
#   ctx.ai_token, ctx.ai_levels(target, device)  an AI token's request: its levels for a device (else None)
#   ctx.home_info(), ctx.aliases(), ctx.approval(id)  for the MCP (server/mcp.py)
# and answers (status, body), or what a ctx call returns when the central answered itself.

ROUTER = Router()
ref = lambda name: {"$ref": "#/components/schemas/" + name}  # noqa: E731
NOT_FOUND = (404, {"error": "Not found", "code": "not_found"})


def versioned(schema_properties):
    return {"type": "object", "properties": {"api_version": {"type": "integer"}, **schema_properties}}


@ROUTER.route("GET", "/api/v1", "The API's version and its endpoints", response=ref("Index"))
def index(ctx):
    return 200, {"api_version": API_VERSION, "endpoints": ["%s %s" % (route.method, route.path) for route in ROUTER.routes]}


@ROUTER.route("GET", "/api/v1/openapi.json", "This description")
def description(ctx):
    from server import openapi
    return 200, openapi.document()


@ROUTER.route("GET", "/api/v1/devices", "Every device the token's user may see, as device -> channel -> capability",
              response=versioned({"devices": {"type": "array", "items": ref("Device")}}))
def list_devices(ctx):
    return 200, {"api_version": API_VERSION, "devices": devices(ctx.state(), _levels(ctx))}


@ROUTER.route("GET", "/api/v1/devices/{device_id}", "One device", response=versioned({"device": ref("Device")}),
              errors=(404,))
def one_device(ctx, device_id):
    for device in devices(ctx.state(), _levels(ctx)):
        if device["id"] == device_id:
            return 200, {"api_version": API_VERSION, "device": device}
    return 404, {"error": "No such device", "code": "unknown_device"}


@ROUTER.route("GET", "/api/v1/devices/{device_id}/openapi.json",
              "One device's own description: its paths, and for each capability exactly what it takes, with examples",
              errors=(404,))
def device_description(ctx, device_id):
    from server import openapi
    _, device = find(ctx.state(), device_id)
    if device is None:
        return 404, {"error": "No such device", "code": "unknown_device"}
    return 200, openapi.device_document(device, device_id)


@ROUTER.route("GET", "/api/v1/capabilities", "The capability catalogue: every capability type, its properties and actions",
              response=versioned({"catalog_version": {"type": "integer"}, "capabilities": {"type": "object"}}))
def capabilities(ctx):
    catalog = default_catalog()
    return 200, {"api_version": API_VERSION, "catalog_version": catalog.version, "capabilities": catalog.capabilities}


@ROUTER.route("GET", "/api/v1/tags", "Every tag with its devices and channels",
              response=versioned({"tags": {"type": "array", "items": ref("Tag")}}))
def list_tags(ctx):
    return 200, {"api_version": API_VERSION, "tags": tags(ctx.state())}


@ROUTER.route("GET", "/api/v1/events", "Server-Sent Events: every device once, then each change and removal",
              content="text/event-stream",
              response={"type": "string", "description": "text/event-stream: `event: device` / `event: removed`, JSON data"})
def stream_events(ctx):
    return ctx.events()


@ROUTER.route("GET", "/api/v1/devices/{device_id}/{channel}/camera/snapshot",
              "A camera's picture now (JPEG or PNG), from its controller; never stored by the central",
              content="image/jpeg", errors=(404, 409, 502),
              response={"type": "string", "contentMediaType": "image/jpeg",
                        "description": "the picture's bytes (image/jpeg or image/png)"})
def camera_snapshot(ctx, device_id, channel):
    target, device = find(ctx.state(), device_id)
    if device is None:
        return NOT_FOUND
    return ctx.camera_snapshot(target, device["id"])


@ROUTER.route("POST", "/api/v1/devices/{device_id}/{channel}/{capability}", "A capability command (needs a control token)",
              body=ref("CapabilityCommand"), response=ref("Command"), errors=(400, 403, 404, 409))
def capability_command(ctx, device_id, channel, capability):
    """{"set": {...}} or {"action": name, "args": {...}} -> one of today's commands; the central then checks access,
    protection and the value exactly as for its own web UI."""
    body = ctx.body
    try:
        found = _address(ctx, device_id, channel, capability)
        if found[0] == "error":
            return found[1]
        target, device, address = found
        if not isinstance(body, dict):
            raise DriverError("invalid_value", "the body must be an object")
        if set(body) - {"set", "action", "args"}:
            raise DriverError("invalid_value", "a command is {set} or {action, args}")
        command = legacy.to_command(device, address, body.get("set"), body.get("action"), body.get("args"))
    except (DriverError, ValueError) as error:
        return _refused(error)
    return ctx.command({"target": target, "device_id": device["id"], **command})


@ROUTER.route("POST", "/api/v1/devices/{device_id}/{channel}/{capability}/live",
              "A live value while it is being dragged (live properties only; no answer awaited)",
              body={"type": "object", "description": "One live property of the capability, e.g. {\"brightness\": 40}"},
              response={"type": "object", "properties": {"ok": {"type": "boolean"}}}, errors=(400, 403, 404))
def capability_live(ctx, device_id, channel, capability):
    body = ctx.body
    try:
        found = _address(ctx, device_id, channel, capability)
        if found[0] == "error":
            return found[1]
        target, device, address = found
        if not isinstance(body, dict):
            raise DriverError("invalid_value", "the body must be an object")
        item = legacy.describe(device).capability(address)
        if item is None:
            raise DriverError("unsupported", "%s has no %s" % (device_id, capability))
        default_catalog().check_set(item, body, live=True)  # live properties only, checked values
        message = live_message(body)
        if message is None:
            raise DriverError("unsupported", "only a colour, brightness or animation can be set live here")
    except (DriverError, ValueError) as error:
        return _refused(error)
    return ctx.live({"target": target, "device_id": device["id"], **message})


@ROUTER.route("POST", "/api/v1/tags/{tag}", "Every device (channel) with the tag on or off, as the user may control each",
              body={"type": "object", "required": ["on"], "properties": {"on": {"type": "boolean"}},
                    "additionalProperties": False},
              response=versioned({"ok": {"type": "boolean"}, "results": {"type": "array", "items": {"type": "object"}}}),
              errors=(400, 403, 404))
def switch_tag(ctx, tag):
    if not 0 < len(tag.strip()) <= 40 or "/" in tag:
        return NOT_FOUND
    body = ctx.body
    if not isinstance(body, dict) or set(body) != {"on"} or type(body["on"]) is not bool:
        return 400, {"error": "The body is {\"on\": true|false}", "code": "invalid_value"}
    results = ctx.apply_tag({"tag": tag, "state": {"on": body["on"]}})
    return 200, {"api_version": API_VERSION, "ok": all(item["ok"] for item in results), "results": results}


ASSIST_BODY = {
    "type": "object", "additionalProperties": False,
    "properties": {
        "text": {"type": "string", "maxLength": 300, "description": "What the user said or typed"},
        "language": {"type": "string", "enum": ["hu", "en"], "default": "hu"},
        "conversation_id": {"type": "string", "description": "The previous answer's conversation_id (follow-ups, "
                                                                "\"which one?\" answers); a new one is made when left out"},
        "choice": {"type": "string", "description": "The id of a choice the previous answer offered (instead of text)"},
    },
}
ASSIST_ANSWER = versioned({
    "conversation_id": {"type": "string"},
    "text": {"type": "string", "description": "The answer to show (and read out)"},
    "intent": {"type": ["string", "null"], "description": "What was understood (TurnOn, SetLevel, GetTemperature …)"},
    "understood": {"type": "boolean", "description": "False when the sentence was not recognized at all"},
    "targets": {"type": "array", "items": {"type": "object"}, "description": "The channels it was about"},
    "results": {"type": "array", "items": {"type": "object"}, "description": "Each command sent: ok, or its error"},
    "choices": {"type": "array", "items": {"type": "object"}, "description": "Buttons when it asks back: {id, label}"},
    "links": {"type": "array", "items": {"type": "object"}, "description": "Device pages to offer (e.g. a protected device)"},
})


@ROUTER.route("POST", "/api/v1/assist",
              "The assistant: a sentence in Hungarian or English (or a pressed choice) -> what it understood and did. "
              "Commands go the same way as the API's own, with the same rights; a read-only token may only ask",
              body=ASSIST_BODY, response=ASSIST_ANSWER, errors=(400,), scope="read")
def assist(ctx):
    body = ctx.body
    if not isinstance(body, dict) or set(body) - set(ASSIST_BODY["properties"]):
        return 400, {"error": "The body is {text, language, conversation_id, choice}", "code": "invalid_value"}
    text, choice = body.get("text", ""), body.get("choice")
    language, conversation_id = body.get("language", "hu"), body.get("conversation_id")
    if not isinstance(text, str) or len(text) > 300 or (choice is not None and not (isinstance(choice, str) and len(choice) <= 300)) \
            or language not in ("hu", "en") or (conversation_id is not None and not isinstance(conversation_id, str)) \
            or not (text.strip() or choice):
        return 400, {"error": "Give a text of at most 300 characters (or a choice), and a language: hu or en",
                     "code": "invalid_value"}
    return 200, {"api_version": API_VERSION, **ctx.assist(text, language, conversation_id, choice)}


@ROUTER.route("POST", "/api/v1/mcp",
              "MCP (Model Context Protocol, JSON-RPC 2.0, streamable HTTP without a stream) for the user's own AI: "
              "an AI token, or the access token of an AI app signed in with OAuth (without one: 401 with "
              "WWW-Authenticate pointing to /.well-known/oauth-protected-resource/api/v1/mcp); every tool goes "
              "through the same checks as the API (the AI levels, approvals)",
              body={"type": "object", "description": "One JSON-RPC 2.0 message (initialize, tools/list, tools/call, ping)"},
              response={"type": "object", "description": "The JSON-RPC answer (202 with no body for a notification)"},
              errors=(400, 401, 403), scope="read")
def mcp(ctx):
    if not isinstance(getattr(ctx, "ai_token", None), dict):
        return 403, {"error": "The MCP is for an AI connection: use an AI token", "code": "ai_token_required"}
    import sys

    from server import mcp as mcp_module
    return mcp_module.answer(ctx, sys.modules[__name__], ctx.body)


@ROUTER.route("GET", "/api/v1/scenes", "The scenes the user may run",
              response=versioned({"scenes": {"type": "array", "items": {"type": "object"}}}))
def list_scenes(ctx):
    return 200, {"api_version": API_VERSION, "scenes": ctx.scenes()}


@ROUTER.route("POST", "/api/v1/scenes/{scene_id}/run",
              "Runs a scene (an AI token: by its strictest step's AI level: refused, held for approval, or run)",
              response=versioned({"ok": {"type": "boolean"}, "result": {"type": "object"}}), errors=(403, 404, 409, 429))
def run_scene(ctx, scene_id):
    return ctx.run("scene", scene_id)


@ROUTER.route("GET", "/api/v1/automations", "The user's own automations",
              response=versioned({"automations": {"type": "array", "items": {"type": "object"}}}))
def list_automations(ctx):
    return 200, {"api_version": API_VERSION, "automations": ctx.automations_list()}


@ROUTER.route("POST", "/api/v1/automations/{automation_id}/run",
              "Starts one of the user's automations (an AI token: by its strictest step's AI level)",
              response=versioned({"ok": {"type": "boolean"}, "result": {"type": "object"}}), errors=(403, 404, 409, 429))
def run_automation(ctx, automation_id):
    return ctx.run("automation", automation_id)


@ROUTER.route("GET", "/api/v1/assist/suggestions/{language}",
              "Sentences the assistant understands, made from the user's own home (to offer while typing), and a few "
              "examples; language: hu or en",
              response=versioned({"suggestions": {"type": "array", "items": {"type": "object", "properties": {
                  "text": {"type": "string"}, "kind": {"type": "string", "enum": ["command", "question"]}}}},
                  "examples": {"type": "array", "items": {"type": "string"}}}), errors=(404,))
def assist_suggestions(ctx, language):
    if language not in ("hu", "en"):
        return NOT_FOUND
    return 200, {"api_version": API_VERSION, **ctx.assist_suggestions(language)}


def _address(ctx, device_id, channel, capability):
    """(controller, device, Address) of a command's path, or ("error", (status, body)); a ValueError for an invalid
    address."""
    target, device = find(ctx.state(), device_id)
    if device is None:
        return "error", (404, {"error": "No such device", "code": "unknown_device"})
    name, _, instance = capability.partition("#")
    return target, device, Address(device["id"], channel, name, int(instance) if instance.isdigit() else 1)


def _refused(error):
    if not isinstance(error, DriverError):  # an address the drivers' model refuses
        return 400, {"error": "Invalid address", "code": "invalid_address"}
    status = 400 if error.code == "invalid_value" else 409
    return status, {"error": error.detail or error.code, "code": error.code}


def dispatch(method, path, ctx, scope=None):
    """Answers a request under /api/v1 through ROUTER: the route's handler result, or (status, error) when there is
    no such route (404, 405) or the token's `scope` falls short of the route's (403; None: a signed-in session,
    which may do all its user may)."""
    try:
        route, parameters = ROUTER.match(method, path)
    except NoRoute as missing:
        return (missing.status, {"error": "Not found" if missing.status == 404 else "Method not allowed",
                                 "code": "not_found" if missing.status == 404 else "method_not_allowed"})
    if scope == "read" and route.scope == "control":
        return 403, {"error": "This token may only read", "code": "read_only_token"}
    return route.handler(ctx, **parameters)


def live_message(values):
    """Live capability values -> the central's live message (lights only for now)."""
    if set(values) == {"color"}:
        return {"color": values["color"]}
    if set(values) == {"brightness"}:
        return {"brightness": values["brightness"]}
    if "effect" in values and set(values) <= {"effect", "effect_speed"} and values["effect"]:
        return {"effect": values["effect"], **({"speed": values["effect_speed"]} if "effect_speed" in values else {})}
    return None


def event_changes(previous, state, ai_levels=None):
    """(events, now): what changed since `previous` ({id: device}) as SSE events: device / removed."""
    now = {device["id"]: device for device in devices(state, ai_levels)}
    events = [("device", device) for key, device in now.items() if previous.get(key) != device]
    events += [("removed", {"id": key}) for key in previous if key not in now]
    return events, now
