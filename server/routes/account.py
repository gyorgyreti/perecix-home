"""Signing in and out, pairing a new controller, a forgotten password, registering; the user's own account (profile,
notifications, two-step sign-in, API tokens, password, access requests, mailbox)."""

from server.accounts import ApiFailure, password_matches
from server.routes import get, post

SIGNED_OUT = {"Set-Cookie": "session=; HttpOnly; SameSite=Strict; Path=/; Max-Age=0"}


# ---- signing in (public) ------------------------------------------------------------------------------------------

@post("/api/login", access="public")
def login(req, app):
    data = req.data
    email, password = data.get("email"), data.get("password")
    if not isinstance(email, str) or not isinstance(password, str) or len(password) > 1024 or len(email) > 254:
        raise ValueError("Invalid credentials")
    key = email.strip().lower()
    if not app.login_allowed(req.client_ip(), key):
        return req.send(429, {"error": "Túl sok sikertelen próbálkozás, próbáld újra 15 perc múlva.",
                              "code": "too_many_attempts"})
    user = app.accounts.authenticate(email, password)
    req.event_user = user
    if user is None:
        app.login_failed(req.client_ip(), key)
        return req.send(401, {"error": "Invalid email or password", "code": "invalid_credentials"})
    if app.two_factor.enabled(user["id"]):
        # The password was right; the authenticator app's code (or a backup code) comes next.
        if not data.get("code"):
            req.event_reason = "code_required"
            return req.send(401, {"error": "The code from the authenticator app is needed", "code": "code_required"})
        method = app.two_factor.verify(user["id"], data.get("code"))
        if method is None:
            app.login_failed(req.client_ip(), key)
            req.event_reason = "invalid_code"
            return req.send(401, {"error": "The code is not right", "code": "invalid_code"})
        req.event_reason = "backup_code" if method == "backup" else None
    return req.send(200, {"ok": True}, headers=app.start_session(user["id"], secure=req.remote_address is not None))


@post("/api/pair", access="public")
def pair(req, app):
    """A new machine pairs with its one-time code (from the home network only, not through the relay)."""
    if req.remote_address or not app.login_allowed(req.client_ip(), "pairing"):
        return req.send(429 if not req.remote_address else 403, {"error": "Túl sok próbálkozás.", "code": "too_many_attempts"})
    edge_id = app.pairing.redeem(req.data.get("code"))
    if edge_id is None or edge_id not in app.edge_ids:
        app.login_failed(req.client_ip(), "pairing")
        return req.send(400, {"error": "A párosító kód érvénytelen vagy lejárt.", "code": "invalid_code"})
    with app.lock:
        token = app.credentials["edge_tokens"][edge_id]
        name_row = app.db.execute("SELECT name FROM controller_names WHERE id = ?", (edge_id,)).fetchone()
    host = req.headers.get("Host", "").rsplit(":", 1)[0]
    print("Controller %s paired from %s" % (edge_id, req.client_ip()), flush=True)
    return req.send(200, {"edge_id": edge_id, "name": name_row["name"] if name_row else edge_id, "token": token,
                          "certificate": app.pairing.certificate(), "nodes": app.paired_nodes(host)})


@post("/api/password/forgot", access="public")
def password_forgot(req, app):
    """The same answer whether the account exists or not; at most 5 links per address and per IP in 15 minutes."""
    email = req.data.get("email") if isinstance(req.data.get("email"), str) else ""
    key = "reset:" + email.strip().lower()[:254]
    if not app.login_allowed(req.client_ip(), key):
        return req.send(429, {"error": "Túl sok kérés, próbáld újra 15 perc múlva.", "code": "too_many_attempts"})
    app.login_failed(req.client_ip(), key)
    req.event_user = app.accounts.request_password_reset(email, req.data.get("language"))
    return req.send(200, {"ok": True})


@post("/api/password/reset", access="public")
def password_reset(req, app):
    if not app.login_allowed(req.client_ip(), "reset-link"):
        return req.send(429, {"error": "Túl sok próbálkozás, próbáld újra 15 perc múlva.", "code": "too_many_attempts"})
    try:
        user = app.accounts.reset_password(req.data.get("token"), req.data.get("password"))
    except ApiFailure as failure:
        req.event_reason = failure.code
        if failure.code == "invalid_reset_link":
            app.login_failed(req.client_ip(), "reset-link")
        raise
    req.event_user = user
    with app.lock, app.db:  # every signed-in browser of the account is signed out
        app.db.execute("DELETE FROM sessions WHERE user_id = ?", (user["id"],))
    return req.send(200, {"ok": True})


@get("/api/setup", access="public")
def setup_state(req, app):
    """Whether this is a new home still waiting for its first account (never said through the relay), and whether it is
    an installed one (the Raspberry Pi image) or a development setup."""
    return req.send(200, {"needed": req.remote_address is None and app.accounts.setup_needed(),
                          "installed": app.installed_home})


@post("/api/setup", access="public")
def setup(req, app):
    """The first account of a new home, its admin: from the home network only, and only while nobody has one."""
    if req.remote_address is not None:
        return req.send(403, {"error": "Only from the home network", "code": "forbidden"})
    user = app.accounts.set_up(req.data)
    req.event_user = user
    app.use_timezone(req.data.get("timezone"))  # the browser's: automations run by the home's clock
    app.use_clock(req.data.get("now"))  # before the session: it would end at once when the clock jumps ahead
    return req.send(201, {"ok": True, "user": app.accounts.public(user)}, headers=app.start_session(user["id"]))


@post("/api/clock", access="admin")
def clock(req, app):
    """An admin's browser tells the time, for an installed home that has no internet to ask (not through the relay)."""
    if req.remote_address is None:
        app.use_clock(req.data.get("now"))
    return req.send(200, {"ok": True})


@post("/api/register", access="public")
def register(req, app):
    user = app.accounts.register(req.data)
    req.event_user = user
    return req.send(201, {"ok": True, "user": app.accounts.public(user)},
                    headers=app.start_session(user["id"], secure=req.remote_address is not None))


@post("/api/logout")
def logout(req, app):
    app.end_session(app.session_token(req.headers))
    return req.send(200, {"ok": True}, headers=SIGNED_OUT)


# ---- the user's own account -----------------------------------------------------------------------------------------

@get("/api/account")
def account(req, app):
    return req.send(200, {**app.accounts.account(req.user), "two_factor": app.two_factor.status(req.user["id"])})


@post("/api/account/profile")
def profile(req, app):
    return req.send(200, app.accounts.update_profile(req.user, req.data))


@post("/api/account/notifications")
def notification_channels(req, app):
    return req.send(200, app.accounts.set_notification_channels(req.user, req.data))


@post("/api/push/subscribe")
def push_subscribe(req, app):
    return req.send(200, app.accounts.subscribe_push(req.user, req.data))


@post("/api/push/unsubscribe")
def push_unsubscribe(req, app):
    return req.send(200, app.accounts.unsubscribe_push(req.user, req.data))


@post("/api/push/test")
def push_test(req, app):
    app.accounts.notify([req.user["id"]], "test", {})
    return req.send(200, {"ok": True})


@post("/api/account/password")
def change_password(req, app):
    app.accounts.change_password(req.user, req.data)
    # Other browsers signed in with the old password are signed out.
    app.end_sessions(req.user["id"], keep=app.session_token(req.headers))
    return req.send(200, {"ok": True})


def _current_password(req):
    """Turning two-step sign-in on or off asks for the current password again."""
    current = req.data.get("current_password")
    if not isinstance(current, str) or not password_matches(current, req.user["password_salt"], req.user["password_hash"]):
        raise ApiFailure(403, "wrong_password", "The current password is wrong", {"current_password": "wrong_password"})


@post("/api/account/2fa/setup")
def two_factor_setup(req, app):
    _current_password(req)
    return req.send(200, app.two_factor.setup(req.user))


@post("/api/account/2fa/disable")
def two_factor_disable(req, app):
    _current_password(req)
    app.two_factor.disable(req.user["id"])
    return req.send(200, {"two_factor": app.two_factor.status(req.user["id"])})


@post("/api/account/2fa/enable")
def two_factor_enable(req, app):
    return req.send(200, app.two_factor.enable(req.user, req.data.get("code")))


@get("/api/account/tokens")
def tokens(req, app):
    return req.send(200, {"tokens": app.api_tokens.list(req.user["id"])})


@post("/api/account/tokens/create")
def create_token(req, app):
    """The token is shown this once; only its hash stays. An AI token ("ai") expires ("days", default 90); no extra
    check beyond the sign-in (the owner's decision, 2026-12-11): the wizard warns what the token means instead."""
    scope = req.data.get("scope")
    try:
        record, token = app.api_tokens.create(req.user["id"], req.data.get("name"), scope,
                                              req.data.get("days") if scope == "ai" else None,
                                              req.data.get("options") if scope == "ai" else None)
    except ValueError as error:
        return req.send(400, {"error": str(error), "code": "invalid_token_request"})
    return req.send(200, {"token": token, "record": record})


@post("/api/account/tokens/renew")
def renew_token(req, app):
    """An AI token's expiry moved on."""
    try:
        if not app.api_tokens.renew(req.user["id"], req.data.get("id"), req.data.get("days", 90)):
            return req.send(404, {"error": "No such AI token", "code": "unknown_token"})
    except ValueError as error:
        return req.send(400, {"error": str(error), "code": "invalid_token_request"})
    return req.send(200, {"ok": True})


@post("/api/account/tokens/revoke")
def revoke_token(req, app):
    if not app.api_tokens.revoke(req.user["id"], req.data.get("id")):
        return req.send(404, {"error": "No such token", "code": "unknown_token"})
    app.ai_oauth.end(req.data.get("id"))  # an app signed in with it: its access and refresh tokens stop too
    return req.send(200, {"ok": True})


@get("/api/mailbox")
def mailbox(req, app):
    return req.send(200, {"messages": app.accounts.mailbox(req.user)})


@post("/api/notifications/read")
def notifications_read(req, app):
    app.accounts.mark_read(req.user, req.data)
    return req.send(200, {"ok": True})


@get("/api/access-requests")
def own_requests(req, app):
    return req.send(200, {"requests": app.accounts.own_requests(req.user)})


@post("/api/access-requests")
def create_requests(req, app):
    return req.send(200, {"requests": app.accounts.create_requests(req.user, req.data)})


@post("/api/access-requests/cancel")
def cancel_request(req, app):
    app.accounts.cancel_request(req.user, req.data)
    return req.send(200, {"ok": True})
