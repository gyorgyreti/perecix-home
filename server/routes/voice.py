"""The central's microphone ("Hé, George", server/voice.py): anyone signed in may mute it and turn it back on."""

from server.routes import first, get, post


@post("/api/voice/mute")
def mute(req, app):
    """{"muted": true|false}: the microphone closed (or listening again); in the event log."""
    muted = req.data.get("muted")
    if type(muted) is not bool:
        raise ValueError("The body is {muted: true or false}")
    if app.voice is None:
        return req.send(404, {"error": "No microphone here", "code": "no_voice"})
    app.voice.mute(muted)
    app.events.record("system", "voice_muted" if muted else "voice_unmuted", actor=req.user, ip=req.client_ip())
    app.changed()
    return req.send(200, {"voice": app.voice.status()})


@get("/api/voice/turns")
def turns(req, app):
    """?since=<unix seconds>: what the central's microphone heard from this user's voice and answered (the chat
    shows it); only to the user the voice acts as."""
    try:
        since = float(first(req.query, "since") or 0)
    except ValueError:
        since = 0.0
    turns, cleared_at = app.voice_turns_of(req.user, since)
    return req.send(200, {"turns": turns, "cleared_at": cleared_at})


@post("/api/assistant/forget")
def forget(req, app):
    """{"user_id"?, "one"?, "turn_id"?}: a user's assistant conversations deleted (spoken and typed, and what the AI
    remembers of them): one's own; an admin anyone's. `one`: a single sentence and its answer (`turn_id`: a spoken
    one). What was said there is kept nowhere else (the event log keeps only that there was a spoken command)."""
    user_id = req.data.get("user_id") or req.user["id"]
    one, turn_id = req.data.get("one") is True, req.data.get("turn_id")
    if turn_id is not None and not isinstance(turn_id, str) or not isinstance(user_id, str):
        raise ValueError("user_id and turn_id are text")
    if user_id != req.user["id"]:
        if req.user.get("role") != "admin":
            return req.send(403, {"error": "Only an admin deletes another user's conversations", "code": "forbidden"})
        if app.accounts.user(user_id) is None:
            return req.send(404, {"error": "No such user", "code": "unknown_user"})
    app.forget_assistant(user_id, one, turn_id)
    target = app.accounts.user(user_id)
    app.events.record("account" if user_id == req.user["id"] else "admin",
                      "assistant_sentence_forgotten" if one else "assistant_forgotten", actor=req.user,
                      ip=req.client_ip(), details={"user": (target or {}).get("name")})
    return req.send(200, {"ok": True})


@post("/api/voice/try", access="admin")
def try_voice(req, app):
    """{"voice", "speed"}: a sample sentence in that Piper voice and speed on the central's speaker (before saving)."""
    spec = (app.plugins.definitions().get("piper") or {}).get("settings") or {}
    values = {key: req.data.get(key) for key in ("voice", "speed")}
    if any(values[key] not in (spec.get(key) or {}).get("values", []) for key in values):
        raise ValueError("voice and speed are among the plugin's values")
    if not app.voice_sample(values):
        return req.send(409, {"error": "The Piper plugin is not on the central", "code": "no_piper"})
    return req.send(200, {"ok": True})
