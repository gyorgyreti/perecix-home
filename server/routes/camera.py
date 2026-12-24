"""Cameras: a picture now and the kept event pictures, the live video, the recordings (the controller's own and the
copies on other controllers), talking through the camera's speaker, and casting its video to a media player. Every
picture and video comes from the camera's controller; the central stores none of it."""

import base64
import json
import queue
import re
import secrets
import threading
import time
import uuid

from websockets.exceptions import ConnectionClosed

from server.accounts import ApiFailure
from server.camera_mirror import merge as merge_recordings
from server.routes import first, get, post
from server.routes.devices import device_command

CAST_SECONDS = 3600
casts = {}  # token -> (target, device id, until): a media player may read the camera's HLS without signing in
casts_lock = threading.Lock()
GONE = (BrokenPipeError, ConnectionAbortedError, ConnectionResetError)  # the browser no longer wants the answer


def _source(req):
    return "remote" if req.remote_address is not None else "ui"


def device_of(camera):
    """The device of a camera's key: another lens of a device is "<device id>~<channel>" (camera.camera_key)."""
    device_id, mark, channel = camera.rpartition("~")
    return device_id if mark and device_id and channel.isdigit() else camera


def camera_target(app, user, source):
    """(target, camera key) of a camera request the user may see (the device of the key); ApiFailure otherwise."""
    target, device_id = source.get("target"), source.get("device_id")
    if not app.valid_id(target) or not app.valid_id(device_id):
        raise ApiFailure(400, "invalid_request", "Invalid camera request")
    if not app.device_visible(user, target, device_of(device_id)):
        raise ApiFailure(404, "unknown_device", "The device was not found.")
    return target, device_id


def picture(req, app, user, path, query):
    """A camera's picture now (/api/camera/snapshot), its kept event pictures (/api/camera/events) or one of them
    (/api/camera/event?id=), for whoever may see the device. Also the public API's snapshot (api_v1)."""
    target, device_id = first(query, "target"), first(query, "device_id")
    if not app.valid_id(target) or not app.valid_id(device_id):
        return req.send(400, {"error": "Invalid camera request", "code": "invalid_request"})
    if not app.device_visible(user, target, device_of(device_id)):
        return req.send(404, {"error": "The device was not found.", "code": "unknown_device"})
    if path.endswith("/events"):
        return req.send(200, {"pictures": app.directory.camera(target, device_id, "events").get("pictures") or []})
    event = first(query, "id") if path.endswith("/event") else None
    if path.endswith("/event") and not app.valid_id(event):
        return req.send(400, {"error": "Invalid picture", "code": "invalid_request"})
    width = first(query, "width", "")
    answer = app.directory.camera(target, device_id, "event_picture" if event else "snapshot", event,
                                  **({"width": int(width)} if width.isdigit() and 0 < int(width) <= 4000 else {}))
    if answer.get("type") not in ("image/jpeg", "image/png") or not isinstance(answer.get("data"), str):
        return req.send(502, {"error": "The camera gave no picture.", "code": "protocol_error"})
    if event is None:
        app.note_camera_view(user, target, device_id, req.client_ip(), _source(req))
    try:
        return req.send(200, base64.b64decode(answer["data"]), answer["type"], headers={"Cache-Control": "no-store"})
    except GONE:
        return None  # the next picture, a closed view


@get("/api/camera/snapshot")
@get("/api/camera/events")
@get("/api/camera/event")
def pictures(req, app):
    return picture(req, app, req.user, req.route_path, req.query)


@get("/api/camera/live")
def live(req, app):
    """A camera's live video as fragmented MP4, as long as the browser reads it (Media Source Extensions); from its
    controller, frame by frame, never stored here."""
    target, device_id = camera_target(app, req.user, {key: values[0] for key, values in req.query.items()})
    start = first(req.query, "from")  # the camera's own recording (SD card, NVR) from then
    try:
        start = float(start) if start is not None else None
    except ValueError:
        return req.send(400, {"error": "Invalid moment", "code": "invalid_request"})
    if start is not None and not 0 < start < time.time() + 60:
        return req.send(400, {"error": "Invalid moment", "code": "invalid_request"})
    session = uuid.uuid4().hex
    stream = {"queue": queue.Queue(maxsize=400), "edge": target, "dropped": False}
    with app.lock:
        ws = app.edge_sockets.get(target)
        app.camera_streams[session] = stream
    try:
        if ws is None:
            return req.send(503, {"error": "The controller is offline.", "code": "controller_offline"})
        ws.send(json.dumps({"type": "camera_live", "op": "start", "session": session, "device_id": device_id,
                            **({"from": start} if start is not None else {})}))
        try:
            item = stream["queue"].get(timeout=15)
        except queue.Empty:
            return req.send(504, {"error": "The camera gave no picture in time.", "code": "timeout"})
        if item[0] == "end":
            return req.send(409, {"error": "The camera's live picture is not available.", "code": item[1] or "unavailable"})
        app.note_camera_view(req.user, target, device_id, req.client_ip(), _source(req))
        req.send_response(200)
        req.send_header("Content-Type", "video/mp4")
        req.send_header("Cache-Control", "no-store")
        req.send_header("X-Accel-Buffering", "no")
        req.end_headers()
        while item[0] == "data" and not stream["dropped"]:
            req.wfile.write(base64.b64decode(item[1] or ""))
            req.wfile.flush()
            item = stream["queue"].get(timeout=20)
    except (*GONE, OSError, queue.Empty, ConnectionClosed):
        pass  # the browser went away, or the camera stopped
    finally:
        with app.lock:
            app.camera_streams.pop(session, None)
            ws = app.edge_sockets.get(target)
        if ws is not None:
            try:
                ws.send(json.dumps({"type": "camera_live", "op": "stop", "session": session}))
            except (ConnectionClosed, OSError):
                pass
        req.close_connection = True


@get("/api/camera/recordings")
def recordings(req, app):
    """Its controller's recordings, and the copies of its clips on other controllers (CAM-H5): a copy whose
    original is gone (or whose controller is offline) is listed too."""
    target, device_id = camera_target(app, req.user, {key: values[0] for key, values in req.query.items()})
    failure = None
    try:
        originals = app.directory.camera(target, device_id, "recordings").get("recordings") or []
    except ApiFailure as error:
        originals, failure = [], error
    copies = app.camera_mirror.copies(target, device_id)
    if failure is not None and not copies:
        raise failure
    return req.send(200, {"recordings": merge_recordings(originals, copies)})


@get("/api/camera/mirror")
def mirror(req, app):
    """Where the camera's clips are copied to."""
    target, device_id = camera_target(app, req.user, {key: values[0] for key, values in req.query.items()})
    return req.send(200, app.camera_mirror.describe(target, device_id))


@get("/api/camera/storage")
def storage(req, app):
    """What the camera holds of its own recordings (SD card, NVR)."""
    target, device_id = camera_target(app, req.user, {key: values[0] for key, values in req.query.items()})
    return req.send(200, {"storage": app.directory.camera(target, device_id, "storage").get("storage")})


@get("/api/camera/recording")
def recording(req, app):
    """One recording as MP4: the controller's own, or (copy=<controller>) a copy on another controller."""
    target, device_id = camera_target(app, req.user, {key: values[0] for key, values in req.query.items()})
    identifier = first(req.query, "id", "")
    if not identifier.isdigit():
        return req.send(400, {"error": "Invalid recording", "code": "invalid_request"})
    copy = first(req.query, "copy")
    if copy is not None:
        if not app.valid_id(copy) or copy == target:
            return req.send(400, {"error": "Invalid controller", "code": "invalid_request"})
        return _recording_pieces(req, app, copy, device_id, identifier, "mirror_get")
    return _recording_pieces(req, app, target, device_id, identifier)


PIECE = 3 * 1024 * 1024  # bytes of a recording per message from its controller (the link carries 8 MB at most)
RANGE = re.compile(r"bytes=(\d*)-(\d*)$")


def _recording_pieces(req, app, target, device_id, identifier, what="recording"):
    """A recording of the controller's own (or "mirror_get": a copy kept there), read from it piece by piece: all
    of it, or the range the browser asked for (a video seeks and starts playing at once). A controller of an older
    version gives it whole."""
    wanted = RANGE.match((req.headers.get("Range") or "").strip())
    start = int(wanted.group(1)) if wanted and wanted.group(1) else 0
    if wanted and not wanted.group(1) and wanted.group(2):  # the last n bytes: the size is needed first
        start = None
    first_answer = app.directory.camera(target, device_id, what, identifier, offset=start or 0, length=PIECE)
    size = first_answer.get("size")
    data = base64.b64decode(first_answer["data"])
    headers = {"Accept-Ranges": "bytes",
               "Content-Disposition": 'inline; filename="camera-%s.mp4"' % identifier}
    if type(size) is not int:  # an older controller: the whole recording in one
        try:
            return req.send(200, data, "video/mp4", headers=headers)
        except GONE:
            return None
    if start is None:
        start = max(0, size - int(wanted.group(2)))
        data = base64.b64decode(app.directory.camera(target, device_id, what, identifier, offset=start,
                                                     length=PIECE)["data"])
    if wanted:
        if start >= size:
            return req.send(416, b"", "video/mp4", headers={"Content-Range": "bytes */%d" % size})
        # One piece per answer: the browser asks for the rest when it needs it.
        end = min(size - 1, int(wanted.group(2)) if wanted.group(1) and wanted.group(2) else size - 1, start + len(data) - 1)
        data = data[:end - start + 1]
        try:
            return req.send(206, data, "video/mp4", headers=dict(headers, **{"Content-Range": "bytes %d-%d/%d" % (start, end, size)}))
        except GONE:
            return None
    try:
        req.send_response(200)
        for name, value in dict(headers, **{"Content-Type": "video/mp4", "Content-Length": str(size), "Cache-Control": "no-store"}).items():
            req.send_header(name, value)
        req.end_headers()
        offset = len(data)
        req.wfile.write(data)
        while offset < size:
            piece = base64.b64decode(app.directory.camera(target, device_id, what, identifier, offset=offset,
                                                          length=PIECE)["data"])
            if not piece:
                break
            req.wfile.write(piece)
            offset += len(piece)
    except (*GONE, ApiFailure):
        req.close_connection = True
    return None


@get("/api/camera/recording/thumb")
def recording_thumb(req, app):
    """A recording's small picture (its first frame), for the event list."""
    target, device_id = camera_target(app, req.user, {key: values[0] for key, values in req.query.items()})
    identifier = first(req.query, "id", "")
    if not identifier.isdigit():
        return req.send(400, {"error": "Invalid recording", "code": "invalid_request"})
    answer = app.directory.camera(target, device_id, "recording_thumb", identifier)
    try:
        return req.send(200, base64.b64decode(answer["data"]), "image/jpeg")
    except GONE:
        return None


@get("/api/camera/hls/{token}/{name}", access="public")
def hls(req, app, token, name):
    """A camera's HLS (index.m3u8, init.mp4, segment<n>.m4s) for a media player, by its token alone (a Cast device
    cannot sign in)."""
    with casts_lock:
        found = casts.get(token)
    if found is None or found[2] < time.time():
        return req.send(404, {"error": "Not found"})
    try:
        answer = app.directory.camera(found[0], found[1], "hls", name)
    except ApiFailure as failure:
        return req.send(failure.status, failure.body())
    try:
        return req.send(200, base64.b64decode(answer["data"]), answer["type"],
                        headers={"Cache-Control": "no-store", "Access-Control-Allow-Origin": "*"})
    except GONE:
        return None


@post("/api/camera/talk")
def talk(req, app):
    """Sound for the camera's speaker."""
    target, device_id = camera_target(app, req.user, req.data)
    app.accounts.require(req.user, target, device_of(device_id), "control")
    answer = app.directory.camera(target, device_id, "talk", session=req.data.get("session"),
                                  data=req.data.get("data") or "", end=req.data.get("end") is True)
    return req.send(200, {"sent": answer.get("sent", 0)})


@post("/api/camera/mirror")
def set_mirror(req, app):
    """Where the camera's clips are copied to: auto, off, a controller."""
    target, device_id = camera_target(app, req.user, req.data)
    app.accounts.require(req.user, target, device_of(device_id), "control")
    try:
        app.camera_mirror.set_setting(device_id, req.data.get("setting"))
    except ValueError:
        return req.send(400, {"error": "Invalid controller", "code": "invalid_request"})
    return req.send(200, app.camera_mirror.describe(target, device_id))


@post("/api/camera/recording/delete")
@post("/api/camera/recording/keep")
def change_recording(req, app):
    """Deleted by a person (its copies too), or marked to keep (the limits never delete it; its copies follow). A
    copy whose original is gone is named by its controller (copy)."""
    target, device_id = camera_target(app, req.user, req.data)
    app.accounts.require(req.user, target, device_of(device_id), "control")
    identifier, copy = req.data.get("id"), req.data.get("copy")
    if not isinstance(identifier, str) or not identifier.isdigit() \
            or copy is not None and (not app.valid_id(copy) or copy == target):
        return req.send(400, {"error": "Invalid recording", "code": "invalid_request"})
    keep = req.data.get("keep") is not False
    marking = req.route_path.endswith("/keep")
    if copy is not None:
        if marking:
            app.directory.camera(copy, device_id, "mirror_keep", identifier, keep=keep)
        else:
            app.directory.camera(copy, device_id, "mirror_delete", identifier)
    elif marking:
        app.directory.camera(target, device_id, "keep_recording", identifier, keep=keep)
    else:
        app.directory.camera(target, device_id, "delete_recording", identifier)
        app.camera_mirror.delete_copies(target, device_id, identifier)
    return req.send(200, {"ok": True})


@post("/api/camera/cast")
def cast(req, app):
    """The camera's live video on a media player: a token for its HLS, and the player told to play it (as any media
    command, checked there)."""
    target, device_id = camera_target(app, req.user, req.data)
    data = req.data
    player_target, player_device, channel = data.get("player_target"), data.get("player_device_id"), data.get("player_channel", 1)
    if not app.valid_id(player_target) or not app.valid_id(player_device) or type(channel) is not int:
        return req.send(400, {"error": "Invalid player", "code": "invalid_request"})
    token = secrets.token_urlsafe(18)
    with casts_lock:
        for key in [key for key, value in casts.items() if value[2] < time.time()]:
            del casts[key]
        casts[token] = (target, device_id, time.time() + CAST_SECONDS)
    scheme = "https" if req.headers.get("X-George-Tunnel") else "http"
    url = "%s://%s/api/camera/hls/%s/index.m3u8" % (scheme, req.headers.get("Host", "127.0.0.1"), token)
    name = next((device.get("name") for edge in app.controllers_state()["edges"] if edge["id"] == target
                 for device in edge["devices"] if device.get("id") == device_of(device_id)), None) or "Kamera"
    return device_command(req, app, req.user, {
        "target": player_target, "device_id": player_device, "action": "capability",
        "params": {"channel": channel, "capability": "media", "instance": 1, "action": "play_media",
                   "args": {"url": url, "title": name}}}, extra={"url": url})
