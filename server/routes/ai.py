"""The web UI's AI routes: the admins' AI levels per device and function, the user's approvals of what their AI
asked, the emergency stop, and an AI app's sign-in from the internet (the consent page, ai_oauth.py). Never reachable with a token (an AI cannot change its own rules or approve itself):
the central takes tokens on /api/v1 only."""

import io
import json
import re
import zipfile
from pathlib import Path

from server.ai_oauth import MCP_PATH
from server.ai_policy import PLUGGED
from server.routes import get, post


@get("/api/ai/policy", access="admin")
def policy(req, app):
    """Every device's functions with their AI levels (where each comes from), for the admins' page."""
    return req.send(200, {"devices": app.ai_policy.overview(app.snapshot(req.user)), "plugged": list(PLUGGED),
                          "options": app.ai_policy.options()})


@post("/api/ai/options", access="admin")
def set_options(req, app):
    """{"propose": true|false}: whether an AI may propose scenes and automations (each still approved by its user)."""
    for key, value in (req.data or {}).items():
        app.ai_policy.set_option(key, value, req.user["id"])
    app.events.record("admin", "ai_options", actor=req.user, ip=req.client_ip(), details=dict(req.data or {}))
    return req.send(200, {"options": app.ai_policy.options()})


@post("/api/ai/policy", access="admin")
def set_policy(req, app):
    """{"target", "device_id", "channel", "capability" ("<type>#<instance>"; null: the whole output), "write",
    "read" (allow | confirm | deny | default), "plugged" (what is plugged into a general output), "allow_safety"}."""
    data = req.data
    device = app.user_device(req.user, data.get("target"), data.get("device_id")) \
        if isinstance(data.get("target"), str) and isinstance(data.get("device_id"), str) else None
    if device is None:
        return req.send(404, {"error": "No such device", "code": "unknown_device"})
    channel = data.get("channel")
    if type(channel) is not int:
        raise ValueError("channel is a number")
    capability = data.get("capability")
    if capability is not None and not isinstance(capability, str):
        raise ValueError("capability is <type>#<instance>")
    try:
        app.ai_policy.set(data["target"], device, channel, capability, write=data.get("write"), read=data.get("read"),
                          plugged=data.get("plugged"), user_id=req.user["id"], allow_safety=data.get("allow_safety") is True)
    except LookupError:
        return req.send(404, {"error": "No such function", "code": "unknown_function"})
    except PermissionError as refused:
        reason = str(refused)
        return req.send(409, {"error": "A protected device's function cannot be allowed for an AI" if reason == "protected"
                              else "A safety function needs the admin's confirmation to be allowed", "code": "ai_" + reason})
    app.ai_log(req.user, "policy", True, data["target"], data["device_id"],
               {key: data.get(key) for key in ("channel", "capability", "write", "read", "plugged") if data.get(key) is not None},
               ip=req.client_ip())
    app.changed()
    return req.send(200, {"ok": True})


@get("/api/ai/approvals")
def approvals(req, app):
    """What the user's AI asked: waiting ones and the last decisions, and whether their AI is stopped."""
    return req.send(200, {"pending": app.ai_guard.pending(req.user["id"]), "recent": app.ai_guard.recent(req.user["id"]),
                          "stopped": app.ai_guard.stopped(req.user["id"])})


@post("/api/ai/approvals/decide")
def decide(req, app):
    """The user approves (it is done now, with the user's own rights) or rejects what their AI asked."""
    approve, override = req.data.get("approve"), req.data.get("data")
    if type(approve) is not bool or not isinstance(req.data.get("id"), str) or (override is not None and not isinstance(override, dict)):
        raise ValueError("The body is {id, approve, data (a proposed scene or automation as edited)}")
    try:
        record = app.carry_out_approval(req.user, req.data["id"], approve, req.client_ip(), override)
    except LookupError:
        return req.send(404, {"error": "It no longer waits (decided or expired)", "code": "not_pending"})
    return req.send(200, {"approval": record})


@post("/api/ai/stop")
def stop(req, app):
    """The emergency stop: {"on": true|false}; "everyone": true (admins) stops every user's AI at once."""
    on, everyone = req.data.get("on"), req.data.get("everyone") is True
    if type(on) is not bool:
        raise ValueError("The body is {on, everyone}")
    if everyone:
        app.accounts.require_admin(req.user)
    app.ai_guard.set_stop(req.user["id"], on, everyone, by=req.user["id"])
    app.ai_log(req.user, "stop" if on else "resume", True, details={"everyone": everyone}, ip=req.client_ip())
    app.changed()
    return req.send(200, {"stopped": app.ai_guard.stopped(req.user["id"])})


BRIDGE = Path(__file__).resolve().parent.parent / "ai_bridge"


def bridge_bundle(address, version):
    """The Claude Desktop extension (.mcpb, a zip): the bridge and its manifest with this central's address and the
    software's version filled in (the AI token is typed into Claude Desktop, which keeps it in the system's keychain)."""
    manifest = json.loads((BRIDGE / "manifest.json").read_text(encoding="utf-8"))
    manifest["version"] = version
    manifest["user_config"]["central_url"]["default"] = address
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as bundle:
        bundle.writestr("manifest.json", json.dumps(manifest, ensure_ascii=False, indent=2))
        bundle.writestr("server/index.js", (BRIDGE / "index.js").read_text(encoding="utf-8"))
    return buffer.getvalue()


@get("/api/ai/bridge.mcpb")
def bridge(req, app):
    """The local bridge for Claude Desktop, for this central's address as the browser reaches it."""
    host = req.headers.get("Host", "")
    if not re.fullmatch(r"[A-Za-z0-9.\-:\[\]]{1,255}", host):
        return req.send(400, {"error": "Invalid host", "code": "invalid_host"})
    version = (Path(__file__).resolve().parent.parent.parent / "VERSION").read_text(encoding="utf-8").strip()
    scheme = "https" if req.remote_address is not None else "http"  # through the relay: its HTTPS name
    return req.send(200, bridge_bundle("%s://%s" % (scheme, host), version), "application/zip",
                    {"Content-Disposition": 'attachment; filename="george-home.mcpb"'})


@get("/api/ai/remote")
def remote_status(req, app):
    """Whether the phone's way works now: remote access on and connected; the MCP's address on the internet."""
    described = app.describe_remote()
    enabled = bool(described.get("enabled"))
    return req.send(200, {"available": bool(described.get("available")), "enabled": enabled,
                          "connected": enabled and any(relay.get("connected") for relay in described.get("relays") or []),
                          "mcp_url": described["url"] + MCP_PATH if enabled and described.get("url") else None,
                          "admin": req.user.get("role") == "admin"})


@post("/api/ai/oauth/prepare")
def oauth_prepare(req, app):
    """The wizard's choices (rights, name), offered on the consent page when the app signs in (half an hour)."""
    app.ai_oauth.prepare(req.user["id"], req.data.get("read_only"), req.data.get("camera"), req.data.get("name"))
    return req.send(200, {"ok": True})


@get("/api/ai/oauth/request")
def oauth_request(req, app):
    """An AI app's sign-in request, for the consent page: the app, where it returns, the rights proposed."""
    try:
        return req.send(200, app.ai_oauth.describe((req.query.get("id") or [""])[0], req.user["id"]))
    except LookupError:
        return req.send(404, {"error": "This sign-in request expired or was answered", "code": "oauth_request_gone"})


@post("/api/ai/oauth/decide")
def oauth_decide(req, app):
    """{id, allow, read_only, camera, name}: the user lets the app in (a one-time code) or not -> where to go back."""
    data = req.data
    try:
        back, request = app.ai_oauth.decide(data.get("id"), req.user["id"], data.get("allow"), data.get("read_only", False),
                                            data.get("camera", False), data.get("name"))
    except LookupError:
        return req.send(404, {"error": "This sign-in request expired or was answered", "code": "oauth_request_gone"})
    app.ai_log(req.user, "sign_in_allowed" if data.get("allow") else "sign_in_refused", data.get("allow") is True,
               details={"app": request["client"]["name"]}, ip=req.client_ip())
    return req.send(200, {"redirect": back})


# --- the user's own AI in the assistant's chat (ai_chat.py) ---------------------------------------------------------

CHAT_FAILURES = {"ai_not_configured": 409, "ai_disconnected": 409, "ai_stopped": 403, "ai_key_invalid": 502,
                 "ai_model_unknown": 502, "ai_busy": 503, "ai_provider_down": 503, "ai_unreachable": 503,
                 "ai_refused_request": 502, "ai_declined": 502, "ai_too_long": 502,
                 "ai_key_workspace": 502, "ai_key_classic": 400, "ai_preparing": 503, "ai_plugin_off": 409, "ai_unsupported_machine": 409,
                 "ai_no_subscription": 502, "ai_runtime_failed": 503}


def _chat_failure(req, failure):
    return req.send(CHAT_FAILURES.get(failure.code, 502), {"error": failure.detail or failure.code, "code": failure.code})


@get("/api/ai/chat")
def chat_settings(req, app):
    """The user's AI in the chat: provider, model, mode, the key's last characters (never the key), the providers."""
    return req.send(200, app.ai_chat.settings(req.user["id"]))


@post("/api/ai/chat/settings")
def chat_save(req, app):
    """{provider, model, api_key (empty: keep the one stored), base_url (a local model), mode, read_only, camera, name}."""
    from server.ai_chat import ChatError
    try:
        settings = app.ai_chat.save(req.user["id"], req.data)
    except ChatError as failure:
        return _chat_failure(req, failure)
    app.ai_log(req.user, "chat_settings", True, details={"provider": settings["provider"], "model": settings["model"],
                                                         "mode": settings["mode"]}, ip=req.client_ip())
    app.changed()
    return req.send(200, settings)


@post("/api/ai/chat/check")
def chat_check(req, app):
    """Whether the key (or the local model's address) works: the provider's list of models, nothing asked of a model."""
    from server.ai_chat import ChatError
    try:
        return req.send(200, app.ai_chat.check(req.user["id"], req.data))
    except ChatError as failure:
        return _chat_failure(req, failure)


@post("/api/ai/chat/copilot/prepare")
def chat_copilot_prepare(req, app):
    """The Copilot runtime downloaded on this central (once, in the background): its state and progress."""
    return req.send(200, app.ai_chat.prepare_copilot())


@post("/api/ai/chat/mode")
def chat_mode(req, app):
    """{mode: off | fallback | all}: when the chat's messages go to the user's AI."""
    try:
        return req.send(200, app.ai_chat.set_mode(req.user["id"], req.data.get("mode")))
    except LookupError:
        return req.send(409, {"error": "The AI is not set up yet", "code": "ai_not_configured"})


@post("/api/ai/chat/remove")
def chat_remove(req, app):
    """The settings and the key deleted, the chat's AI connection disconnected."""
    app.ai_chat.remove(req.user["id"])
    app.ai_log(req.user, "chat_settings", True, details={"removed": True}, ip=req.client_ip())
    app.changed()
    return req.send(200, {"ok": True})


@post("/api/ai/chat/ask")
def chat_ask(req, app):
    """{text, language, conversation_id}: the user's AI answers, using the home's tools under the AI rules."""
    from server.ai_chat import ChatError
    try:
        return req.send(200, app.ai_chat_ask(req.user, req.data, req.client_ip()))
    except ChatError as failure:
        return _chat_failure(req, failure)


@get("/api/ai/activity")
def activity(req, app):
    """What the user's AI connections did (sent, waiting, approved, refused) since a moment: shown in the chat."""
    try:
        since = float((req.query.get("since") or ["0"])[0])
    except ValueError:
        return req.send(400, {"error": "since is a time (seconds)", "code": "invalid_value"})
    page = app.events.query(kind="ai", actor_id=req.user["id"], since=since)
    shown = ("sent", "pending", "approved", "rejected", "denied")
    return req.send(200, {"events": [{key: item[key] for key in ("id", "at", "action", "ok", "device_name", "target",
                                                                 "device_id", "details")}
                                     for item in reversed(page["events"]) if item["action"] in shown
                                     and item["details"].get("token")]})
