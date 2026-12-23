"""A camera's clips mirrored to another controller (CAM-H5): if the camera's controller is lost (stolen, broken,
burnt), its event clips and manual recordings are still there on another machine of the home.

The central does it: every few seconds it compares, for each camera that records, the recordings on the camera's
controller with the copies on the mirror controller, and copies what is missing (the controller's own MP4,
unchanged) and the "keep" marks. Continuous recordings are not copied (too large to move all the time). A copy
outlives its original (the camera's controller drops its old clips by its limits; the mirror by its own); a
recording deleted by a person is deleted everywhere (see central.py).

Which controller: a camera's setting ("auto", "off" or a controller id). Auto is the central's own controller when
the camera is on another one, else the first other online controller; with one controller there is no mirror.
"""
import base64
import threading
import time

from server.errors import ApiFailure

INTERVAL = 5                       # seconds between two comparisons
MAX_BYTES = 40 * 1024 * 1024       # a larger recording is not copied
PIECE = 3 * 1024 * 1024            # bytes a message (the controller's link carries 8 MB at most, base64 a third more)
WHOLE_MAX = 5 * 1024 * 1024        # to a controller of an older version (no pieces): a recording in one message
COPIED = ("event", "manual")       # the kinds copied (continuous ones are not)


class CameraMirror:
    def __init__(self, db, lock, directory, edges, log=print):
        """`edges()`: the controllers as controllers_state() gives them ({"id", "name", "online", "central",
        "devices"}); `directory`: DeviceDirectory (asks the controllers)."""
        self.db, self.lock, self.directory, self.edges, self.log = db, lock, directory, edges, log
        self.watched = set()       # (target, device id) of cameras seen recording since the central started
        self.failed = {}           # (device id, recording id) -> when copying it failed last (not retried at once)
        self.thread = None

    def initialize(self):
        with self.lock, self.db:
            self.db.execute("""CREATE TABLE IF NOT EXISTS camera_mirrors (device_id TEXT PRIMARY KEY,
                setting TEXT NOT NULL)""")

    def start(self):
        if self.thread is None:
            self.thread = threading.Thread(target=self._run, daemon=True, name="camera-mirror")
            self.thread.start()

    # ---- the setting ------------------------------------------------------------------------------------------

    def setting(self, device_id):
        device_id = device_id.split("~")[0]  # a camera's lenses go to one place: its first lens's setting
        with self.lock:
            row = self.db.execute("SELECT setting FROM camera_mirrors WHERE device_id = ?", (device_id,)).fetchone()
        return row["setting"] if row else "auto"

    def set_setting(self, device_id, value, edges=None):
        known = {edge["id"] for edge in (edges if edges is not None else self.edges())}
        if value not in ("auto", "off") and value not in known:
            raise ValueError("unknown controller")
        device_id = device_id.split("~")[0]
        with self.lock, self.db:
            if value == "auto":
                self.db.execute("DELETE FROM camera_mirrors WHERE device_id = ?", (device_id,))
            else:
                self.db.execute("""INSERT INTO camera_mirrors (device_id, setting) VALUES (?, ?)
                    ON CONFLICT(device_id) DO UPDATE SET setting = excluded.setting""", (device_id, value))

    def target(self, owner, device_id, edges=None):
        """The controller a camera's clips go to now, or None (off, nobody else, or it is offline)."""
        edges = edges if edges is not None else self.edges()
        setting = self.setting(device_id)
        others = [edge for edge in edges if edge["id"] != owner and edge.get("online")]
        if setting == "off":
            return None
        if setting != "auto":
            return setting if any(edge["id"] == setting for edge in others) else None
        central = [edge["id"] for edge in others if edge.get("central")]
        return (central or sorted(edge["id"] for edge in others) or [None])[0]

    def describe(self, owner, device_id):
        """For the camera's full view: the setting, the choices and where its clips go now."""
        edges = self.edges()
        return {"setting": self.setting(device_id), "active": self.target(owner, device_id, edges),
                "choices": [{"id": edge["id"], "name": edge.get("name") or edge["id"], "online": bool(edge.get("online"))}
                            for edge in edges if edge["id"] != owner]}

    # ---- the copies -------------------------------------------------------------------------------------------

    def copies(self, owner, device_id):
        """[(controller id, controller name, [recordings])] of the copies of a camera's clips on other controllers."""
        found = []
        for edge in self.edges():
            if edge["id"] == owner or not edge.get("online"):
                continue
            try:
                items = self.directory.camera(edge["id"], device_id, "mirror_list").get("recordings") or []
            except Exception:  # an older controller (no copies there) or one that does not answer now
                continue
            if items:
                found.append((edge["id"], edge.get("name") or edge["id"], items))
        return found

    def delete_copies(self, owner, device_id, identifier):
        for edge in self.edges():
            if edge["id"] != owner and edge.get("online"):
                try:
                    self.directory.camera(edge["id"], device_id, "mirror_delete", identifier)
                except Exception:
                    pass

    def _run(self):
        while True:
            time.sleep(INTERVAL)
            try:
                self.tick()
            except Exception as error:  # never let the loop die
                self.log("camera mirror: %s" % error)

    def tick(self):
        edges = self.edges()
        for edge in edges:
            if not edge.get("online"):
                continue
            for device in edge.get("devices") or []:
                # Each lens of a camera with more is a camera of its own ("<device id>~<channel>" from the second on).
                for camera_id, camera in _cameras(device):
                    key = (edge["id"], camera_id)
                    if camera.get("recording") in ("events", "continuous"):
                        self.watched.add(key)
                    if key in self.watched:
                        mirror = self.target(edge["id"], camera_id, edges)
                        if mirror is not None:
                            self.sync(edge["id"], mirror, camera_id)

    def sync(self, owner, mirror, device_id):
        """Copies the camera's missing clips and keep marks from its controller to the mirror. -> how many copied."""
        originals = [item for item in self.directory.camera(owner, device_id, "recordings").get("recordings") or []
                     if item.get("kind") in COPIED]
        try:
            copies = {item["id"]: item for item in
                      self.directory.camera(mirror, device_id, "mirror_list").get("recordings") or []}
        except Exception:
            return 0  # an older controller that keeps no copies
        copied = 0
        for item in originals:
            copy = copies.get(item["id"])
            if copy is not None:
                if bool(copy.get("keep")) != bool(item.get("keep")):
                    self.directory.camera(mirror, device_id, "mirror_keep", item["id"], keep=bool(item.get("keep")))
                continue
            if time.time() - self.failed.get((device_id, item["id"]), 0) < 300:
                continue
            try:
                self._copy(owner, mirror, device_id, item)
                copied += 1
            except Exception as error:
                self.failed[(device_id, item["id"])] = time.time()
                self.log("camera %s: recording %s not copied to %s (%s)" % (device_id, item["id"], mirror, error))
        return copied


    def _copy(self, owner, mirror, device_id, item):
        """One recording from its controller to the mirror, piece by piece (each message at most PIECE bytes): the
        mirror puts it together. A controller of an older version gives (or takes) it whole: only a small one then."""
        entry = {key: item.get(key) for key in ("id", "seconds", "kind", "event", "keep")}
        answer = self.directory.camera(owner, device_id, "recording", item["id"], offset=0, length=PIECE)
        piece, size = base64.b64decode(answer.get("data") or ""), answer.get("size")
        if type(size) is not int:  # an older controller: all of it came
            size = len(piece)
        if size > MAX_BYTES:
            raise ValueError("too large to copy")
        offset = 0
        while True:
            try:
                self.directory.camera(mirror, device_id, "mirror_part", item["id"], data=base64.b64encode(piece).decode("ascii"),
                                      offset=offset, size=size, entry=entry)
            except ApiFailure as failure:
                if offset or failure.code != "invalid_request" or size > WHOLE_MAX:
                    raise  # an older mirror takes no pieces: a small recording whole only
                while 0 < len(piece) < size:
                    more = base64.b64decode(self.directory.camera(owner, device_id, "recording", item["id"], offset=len(piece),
                                                                  length=PIECE).get("data") or "")
                    if not more:
                        break
                    piece += more
                self.directory.camera(mirror, device_id, "mirror_store", item["id"], data=base64.b64encode(piece).decode("ascii"),
                                      entry=entry)
                return
            offset += len(piece)
            if offset >= size or not piece:
                return
            piece = base64.b64decode(self.directory.camera(owner, device_id, "recording", item["id"], offset=offset,
                                                           length=PIECE).get("data") or "")


def _cameras(device):
    """A device's cameras: [(camera id, its state)]: channel 1's by the device's id, another's by "<id>~<channel>"
    (as its controller and the full view call them)."""
    found = []
    for position, channel in enumerate(device.get("channels") or [], 1):
        index = channel.get("index", position)
        for item in channel.get("capabilities") or []:
            if item.get("type") == "camera":
                camera_id = device["id"] if index == 1 else "%s~%s" % (device["id"], index)
                found.append((camera_id, item.get("state") or {}))
                break
    return found


def merge(originals, copies):
    """The recordings list of a camera's full view: its controller's, each marked where it is copied to, and the
    copies whose original is gone (from `copies`: [(controller id, name, [recordings])]), newest first."""
    listed = {item["id"]: dict(item) for item in originals}
    for target, name, items in copies:
        for item in items:
            if item["id"] in listed:
                listed[item["id"]].setdefault("mirrored", name)
            else:
                listed[item["id"]] = dict(item, copy=name, copy_target=target)
    return sorted(listed.values(), key=lambda item: int(item["id"]), reverse=True)
