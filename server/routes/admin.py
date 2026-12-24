"""An admin's pages: users and their access, access requests, mail, remote access, the central role (standby
controllers, handing the role over), the event log and the central's backup."""

import time

from server import event_log
from server.accounts import ApiFailure
from server.routes import first, get, post

MAIL_TEST_TEXTS = {
    "hu": ("Perecix Home – teszt email", "Ez egy teszt email a Perecix Home központból. Ha megkaptad, az email küldés működik.\n\n{url}"),
    "en": ("Perecix Home – test email", "This is a test email from the Perecix Home central. If you got it, email sending works.\n\n{url}"),
}


# ---- users and access ---------------------------------------------------------------------------------------------

@get("/api/admin/users", access="admin")
def users(req, app):
    return req.send(200, {"users": app.accounts.users()})


@get("/api/admin/requests", access="admin")
def requests(req, app):
    return req.send(200, {"requests": app.accounts.all_requests()})


@post("/api/admin/requests/decide", access="admin")
def decide_request(req, app):
    app.accounts.decide(req.user, req.data)
    return req.send(200, {"ok": True})


@post("/api/admin/users/access", access="admin")
def set_access(req, app):
    return req.send(200, {"user": app.accounts.set_access(req.user, req.data)})


@post("/api/admin/users/role", access="admin")
def set_role(req, app):
    return req.send(200, {"user": app.accounts.set_role(req.user, req.data)})


@post("/api/admin/users/2fa-reset", access="admin")
def reset_two_factor(req, app):
    """A user who lost their phone: the admin turns their two-step sign-in off."""
    user_id = req.data.get("user_id")
    if not isinstance(user_id, str) or app.accounts.user(user_id) is None:
        raise ApiFailure(404, "user_not_found", "No such user")
    app.two_factor.disable(user_id)
    return req.send(200, {"ok": True})


@post("/api/admin/users/delete", access="admin")
def delete_user(req, app):
    app.accounts.delete_user(req.user, req.data)
    app.automations.forget_user(req.data["user_id"])
    app.end_sessions(req.data["user_id"])
    app.api_tokens.revoke_all(req.data["user_id"])
    return req.send(200, {"ok": True})


# ---- mail -----------------------------------------------------------------------------------------------------------

@get("/api/admin/mail", access="admin")
def mail(req, app):
    return req.send(200, app.mailer.describe())


@post("/api/admin/mail", access="admin")
def save_mail(req, app):
    return req.send(200, app.mailer.save(req.data))


@post("/api/admin/mail/hold", access="admin")
def hold_mail(req, app):
    app.mailer.hold(req.data.get("minutes"))
    return req.send(200, app.mailer.describe())


@post("/api/admin/mail/test", access="admin")
def test_mail(req, app):
    subject, body = MAIL_TEST_TEXTS.get(app.accounts.language(req.user["id"]), MAIL_TEST_TEXTS["hu"])
    app.mailer.send_test(req.data.get("to"), subject, body.format(url=app.mailer.public_url()))
    return req.send(200, app.mailer.describe())


# ---- Screens --------------------------------------------------------------------------------------------------------

@get("/api/admin/screens", access="admin")
def screen_settings(req, app):
    return req.send(200, {"live_limit": app.screens.live_limit()})


@post("/api/admin/screens", access="admin")
def save_screen_settings(req, app):
    app.screens.set_live_limit(req.data.get("live_limit"))
    return req.send(200, {"live_limit": app.screens.live_limit()})


# ---- remote access --------------------------------------------------------------------------------------------------

@get("/api/admin/remote", access="admin")
def remote(req, app):
    return req.send(200, app.describe_remote())


@post("/api/admin/remote", access="admin")
def set_remote(req, app):
    return req.send(200, app.set_remote(req.data))


@post("/api/admin/remote/rotate", access="admin")
def rotate_remote(req, app):
    return req.send(200, app.rotate_remote())


@get("/api/admin/remote/usage", access="admin")
def remote_usage(req, app):
    return req.send(200, app.remote_usage())


# ---- the central role -----------------------------------------------------------------------------------------------

@post("/api/admin/cluster/standby", access="admin")
def standby(req, app):
    """Whether a controller keeps a copy of the central's data (and so may take the role over)."""
    target, wanted = req.data.get("id"), req.data.get("standby")
    if not app.valid_id(target) or type(wanted) is not bool:
        raise ValueError("Invalid standby setting")
    if target == app.central_edge_id and not wanted:
        raise ApiFailure(409, "already_central", "The current central cannot be taken out of the standbys.")
    with app.lock, app.db:
        updated = app.db.execute("UPDATE cluster_nodes SET standby = ? WHERE id = ?", (int(wanted), target))
    if updated.rowcount == 0:
        return req.send(404, {"error": "The controller was not found.", "code": "unknown_controller"})
    if not wanted:
        app.replica_acks.pop(target, None)
        app.replica_state["sent"].pop(target, None)
    app.changed()
    return req.send(200, {"ok": True})


@post("/api/admin/cluster/handover", access="admin")
def handover(req, app):
    return req.send(200, app.handover(req.data.get("id")))


@get("/api/admin/backup", access="admin")
def backup(req, app):
    """Everything needed to bring the central back elsewhere (`central.py --restore`), secrets included."""
    name = "george-home-backup-%s.json" % time.strftime("%Y%m%d-%H%M%S")
    return req.send(200, app.current_bundle(app.replica_seq),
                    headers={"Content-Disposition": 'attachment; filename="%s"' % name})


# ---- the event log --------------------------------------------------------------------------------------------------

@get("/api/admin/events", access="admin")
def events(req, app):
    one = lambda name: first(req.query, name)  # noqa: E731
    number = lambda name: float(one(name)) if one(name) not in (None, "") else None  # noqa: E731
    try:
        page = app.events.query(kind=one("kind") if one("kind") in event_log.KINDS else None, actor_id=one("actor"),
                                device_id=one("device"), since=number("since"), until=number("until"),
                                failed=one("failed") == "1", before=number("before"))
    except ValueError:
        return req.send(400, {"error": "Invalid filter", "code": "invalid_filter"})
    if one("before") is None:
        page["actors"] = app.events.actors()
    return req.send(200, page)
