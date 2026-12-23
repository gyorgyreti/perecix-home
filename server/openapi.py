"""The public API's description (OpenAPI 3.1), made from the code alone: the routes api_v1 registers on its router
(api_router.py: path, summary, body, answer, errors, scope) and the capability catalogue (drivers/_core/catalog.json).
Served at GET /api/v1/openapi.json. An endpoint answers only through its route, so it cannot exist undescribed."""

from drivers._core.catalog import default_catalog
from drivers._core.errors import DriverError

API_TITLE = "Perecix Home API"

TYPES = {"bool": {"type": "boolean"}, "number": {"type": "number"}, "enum": {"type": "string"},
         "color": {"type": "string", "pattern": "^#[0-9a-f]{6}$"}, "text": {"type": "string"}}


def _value_schema(spec):
    """A catalogue property (or action argument) -> its JSON schema."""
    schema = dict(TYPES.get(spec.get("type"), {}))
    for key, name in (("min", "minimum"), ("max", "maximum")):
        if key in spec:
            schema[name] = spec[key]
    if spec.get("values"):
        schema["enum"] = list(spec["values"])
    if spec.get("unit"):
        schema["description"] = spec["unit"]
    if spec.get("values_from"):
        schema["description"] = "one of the capability's `options.%s`" % spec["values_from"]
    if spec.get("nullable"):
        schema = {"oneOf": [schema, {"type": "null"}]}
    return schema


def capability_schemas(catalog=None):
    """Per capability type: what a command may set (its writable properties) and its actions' arguments."""
    catalog = catalog or default_catalog()
    schemas = {}
    for name, capability in catalog.capabilities.items():
        properties = capability.get("properties") or {}
        writable = {key: _value_schema(spec) for key, spec in properties.items() if "write" in spec.get("access", [])}
        actions = {action: {"type": "object", "properties": {arg: _value_schema(spec)
                                                             for arg, spec in (body.get("args") or {}).items()}}
                   for action, body in (capability.get("actions") or {}).items()}
        entry = {"description": "Capability `%s`" % name, "type": "object",
                 "properties": {"set": {"type": "object", "properties": writable, "additionalProperties": False}}}
        if actions:
            entry["properties"]["action"] = {"enum": sorted(actions)}
            entry["properties"]["args"] = {"oneOf": list(actions.values())}
        schemas["Command_" + name] = entry
    return schemas


def document(catalog=None):
    """The OpenAPI 3.1 document."""
    catalog = catalog or default_catalog()
    commands = capability_schemas(catalog)
    paths = {}
    from server import api_v1
    for route in api_v1.ROUTER.routes:
        operation = {"summary": route.summary, "operationId": route.handler.__name__,
                     "responses": {"200": {"description": "OK", "content": {route.content: {"schema": route.response}}}}}
        for code in route.errors:
            operation["responses"][code] = {"$ref": "#/components/responses/Error"}
        if route.parameters:
            operation["parameters"] = [{"name": name, "in": "path", "required": True, "schema": schema}
                                       for name, schema in route.parameters]
        if route.body is not None:
            operation["requestBody"] = {"required": True, "content": {"application/json": {"schema": route.body}}}
        if route.scope == "control":
            operation["description"] = "Needs a token with the `control` scope (a `read` token gets 403)."
        paths.setdefault(route.path, {})[route.method.lower()] = operation
    schemas = {
        "Index": {"type": "object", "properties": {"api_version": {"type": "integer"},
                                                   "endpoints": {"type": "array", "items": {"type": "string"}}}},
        "Capability": {"type": "object", "required": ["type", "state"], "properties": {
            "type": {"type": "string", "description": "a catalogue type (`switch`, `light`, `sensor:temperature` …)",
                     "enum": sorted(catalog.capabilities)},
            "instance": {"type": "integer"}, "device_class": {"type": "string"}, "category": {"type": "string"},
            "assumed": {"type": "boolean"}, "options": {"type": "object"}, "state": {"type": "object"}}},
        "Channel": {"type": "object", "required": ["index", "capabilities"], "properties": {
            "index": {"type": "integer"}, "name": {"type": ["string", "null"]}, "label": {"type": ["string", "null"]},
            "tags": {"type": "array", "items": {"type": "string"}},
            "capabilities": {"type": "array", "items": {"$ref": "#/components/schemas/Capability"}}}},
        "Device": {"type": "object", "required": ["id", "controller", "channels"], "properties": {
            "id": {"type": "string"}, "controller": {"type": "string"}, "name": {"type": "string"},
            "online": {"type": ["boolean", "null"]}, "access": {"enum": ["view", "control"]},
            "protected": {"type": "boolean"}, "driver": {"type": "string"}, "problem": {"type": ["string", "null"]},
            "simulated": {"type": "boolean", "description": "A simulation (a driver's mock, or on a test controller): "
                                                            "nothing real is switched or measured"},
            "tags": {"type": "array", "items": {"type": "string"}},
            "channels": {"type": "array", "items": {"$ref": "#/components/schemas/Channel"}}}},
        "Tag": {"type": "object", "properties": {"tag": {"type": "string"}, "devices": {"type": "array", "items": {
            "type": "object", "properties": {"id": {"type": "string"}, "name": {"type": "string"},
                                             "channels": {"type": "array", "items": {"type": "integer"}}}}}}},
        "CapabilityCommand": {"description": "{\"set\": {...}} or {\"action\": name, \"args\": {...}}, by the capability "
                                             "in the path (see the Command_<type> schemas)",
                              "oneOf": [{"$ref": "#/components/schemas/" + name} for name in sorted(commands)]},
        "Command": {"type": "object", "description": "The queued command; its result arrives on /api/v1/events"},
        "Error": {"type": "object", "properties": {"error": {"type": "string"}, "code": {"type": "string"}}},
        **commands,
    }
    return {
        "openapi": "3.1.0",
        "info": {"title": API_TITLE, "version": "1", "description":
                 "The home's devices as device -> channel -> capability. Authenticate with a personal token: "
                 "`Authorization: Bearer <token>` (read or control scope)."},
        "paths": paths,
        "components": {"schemas": schemas,
                       "responses": {"Error": {"description": "Refused", "content": {"application/json": {
                           "schema": {"$ref": "#/components/schemas/Error"}}}}},
                       "securitySchemes": {"token": {"type": "http", "scheme": "bearer"}}},
        "security": [{"token": []}],
    }


# ---- one device's own description -------------------------------------------------------------------------------
#
# The same routes, made concrete for one device: its own paths (/api/v1/devices/d-…/1/light), and for each of its
# capabilities exactly what it takes: the writable properties it has, their ranges and values resolved from the
# device's options, its actions with their arguments. Nothing is listed that the command path would refuse (each
# example is run through it), so an app or a code generator can trust every line. The examples set the device's
# current values: trying one out changes nothing.

SAMPLE = {"bool": True, "color": "#ff8800", "text": "Hello"}


def _sample(catalog, item, name, spec, current):
    """A value the device takes for a property: its current one when valid, else one made from the spec (or None)."""
    candidates = [current] if current is not None else []
    if spec["type"] == "number":
        low, high = spec.get("min"), spec.get("max")
        candidates.append(low if low is not None else 0 if high is None or high >= 0 else high)
    elif spec["type"] == "enum":
        candidates += list(spec.get("values") or [])[:1]
    elif spec["type"] in SAMPLE:
        candidates.append(SAMPLE[spec["type"]])
    for value in candidates:
        try:
            return catalog.check_value(item, name, value)
        except DriverError:
            continue
    return None


def _argument_sample(spec):
    if spec.get("values"):
        return spec["values"][0]
    if spec["type"] == "number":
        return spec.get("min", 0)
    return SAMPLE.get(spec["type"])


def _resolved_arguments(item, raw_args):
    resolved = {}
    for name, raw in raw_args.items():
        spec = {key: raw[key] for key in ("type", "values", "min", "max", "unit") if key in raw}
        if "values_from" in raw:
            spec["values"] = list(item.options.get(raw["values_from"]) or ())
        resolved[name] = spec
    return resolved


def _concrete(route, **values):
    from urllib.parse import quote
    path = route.path
    for name, value in values.items():
        path = path.replace("{%s}" % name, quote(str(value), safe=""))
    return path


def device_document(device, v1_id, catalog=None):
    """The OpenAPI 3.1 document of one device (as the user's state holds it), under its API id `v1_id`."""
    from drivers._core import legacy
    from drivers._core.address import Address
    from server import api_v1
    catalog = catalog or default_catalog()
    routes = {route.handler.__name__: route for route in api_v1.ROUTER.routes}
    model = legacy.describe(device)
    paths = {}

    def add(route, path, summary, body=None, examples=None, description=None):
        operation = {"summary": summary, "operationId": "%s_%d" % (route.handler.__name__, len(paths) + 1),
                     "responses": {"200": {"description": "OK", "content": {route.content: {"schema": route.response}}}}}
        for code in route.errors:
            operation["responses"][code] = {"$ref": "#/components/responses/Error"}
        notes = [description] if description else []
        if route.scope == "control":
            notes.append("Needs a token with the `control` scope (a `read` token gets 403).")
        if notes:
            operation["description"] = " ".join(notes)
        if body is not None:
            content = {"schema": body}
            if examples:
                content["examples"] = examples
            operation["requestBody"] = {"required": True, "content": {"application/json": content}}
        paths.setdefault(path, {})[route.method.lower()] = operation

    add(routes["one_device"], _concrete(routes["one_device"], device_id=v1_id), "This device: its channels, capabilities and state")
    for channel in model.channels:
        where = channel.label or channel.name or "Channel %d" % channel.index
        for item in channel.capabilities:
            capability = item.type if item.instance == 1 else "%s#%d" % (item.type, item.instance)
            address = Address(device["id"], channel.index, item.type, item.instance)
            shown = "%s/%d/%s" % (v1_id, channel.index, capability)
            if item.type == "camera":
                add(routes["camera_snapshot"], _concrete(routes["camera_snapshot"], device_id=v1_id, channel=channel.index),
                    "%s: the picture now" % where)
            spec = catalog.spec(item.type)
            settable, live, examples = {}, {}, {}
            for name in spec.get("properties", {}):
                resolved = catalog.property(item, name)
                if "write" not in resolved["access"] or "read" in resolved["access"] and item.state and name not in item.state:
                    continue  # read only, or a property this device does not have
                value = _sample(catalog, item, name, resolved, item.state.get(name))
                if value is None:
                    continue
                try:
                    legacy.to_command(device, address, {name: value})
                except (DriverError, ValueError):
                    continue  # the command path refuses it for this device
                schema = _value_schema(resolved)
                schema["description"] = "`%s.%s`%s" % (shown, name, " · %s" % schema["description"] if "description" in schema else "")
                settable[name] = schema
                examples["set_" + name] = {"summary": "Set %s (to its current value)" % name if name in item.state
                                           else "Set %s" % name, "value": {"set": {name: value}}}
                if resolved.get("live") and api_v1.live_message({name: value}) is not None:
                    live[name] = schema
            actions = {}
            for action, body in (spec.get("actions") or {}).items():
                arguments = _resolved_arguments(item, body.get("args") or {})
                args = {name: _argument_sample(argument) for name, argument in arguments.items()}
                try:
                    legacy.to_command(device, address, action=action, args=args)
                except (DriverError, ValueError):
                    continue
                actions[action] = {"type": "object", "required": sorted(arguments), "additionalProperties": False,
                                   "properties": {name: _value_schema(argument) for name, argument in arguments.items()}}
                examples["action_" + action] = {"summary": "Run %s" % action, "value": {"action": action, "args": args}}
            if not settable and not actions:
                continue
            request = {"type": "object", "additionalProperties": False, "properties": {}}
            if settable:
                request["properties"]["set"] = {"type": "object", "minProperties": 1, "additionalProperties": False,
                                                "properties": settable}
                if not isinstance(device.get("channels"), list):
                    request["properties"]["set"]["maxProperties"] = 1  # this device takes one value at a time
            if actions:
                request["properties"]["action"] = {"enum": sorted(actions)}
                request["properties"]["args"] = {"oneOf": [actions[name] for name in sorted(actions)]}
            route = routes["capability_command"]
            add(route, _concrete(route, device_id=v1_id, channel=channel.index, capability=capability),
                "%s: %s" % (where, item.type), request, examples,
                "`{\"set\": {…}}` sets properties, `{\"action\": …, \"args\": {…}}` runs an action.")
            if live:
                route = routes["capability_live"]
                add(route, _concrete(route, device_id=v1_id, channel=channel.index, capability=capability),
                    "%s: %s, live while dragging" % (where, item.type),
                    {"type": "object", "minProperties": 1, "maxProperties": 1, "additionalProperties": False, "properties": live},
                    {"live_" + name: {"summary": "Live %s" % name, "value": {name: examples["set_" + name]["value"]["set"][name]}}
                     for name in live})
    general = document(catalog)
    schemas = {name: schema for name, schema in general["components"]["schemas"].items()
               if not name.startswith("Command_") and name != "CapabilityCommand"}
    notes = ["One device of the home: `%s` (%s)." % (v1_id, device.get("name") or v1_id),
             "The examples set the device's current values, so trying one changes nothing until you edit it."]
    if device.get("simulated"):
        notes.append("A simulated device: trying it out is safe.")
    elif device.get("real"):
        notes.append("**A real device:** a command really switches it.")
    if device.get("protected"):
        notes.append("**Protected:** commands that would switch it are refused.")
    return {
        "openapi": "3.1.0",
        "info": {"title": "%s – %s" % (device.get("name") or v1_id, API_TITLE), "version": "1", "description": " ".join(notes)},
        "paths": paths,
        "components": dict(general["components"], schemas=schemas),
        "security": general["security"],
    }
