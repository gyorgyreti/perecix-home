"""The cameras: pictures, recordings and their copies on other controllers, live video.

A part of RealDevices (controller/real_devices.py): its methods use the state that class sets up."""


from controller.real_common import DeviceError
from drivers._core.camera import split_key
from drivers._core.errors import DriverError


class Cameras:
    def camera(self, message):
        """A camera's picture now ("snapshot"), the pictures kept at its events ("events") or one of them
        ("event_picture" with its "picture" id), from its driver; a picture goes as base64 with its content type.
        A camera's other lens is "<device id>~<channel>" (camera.camera_key)."""
        key, what = message.get("device_id"), message.get("what")
        device_id = key
        if what not in ("snapshot", "events", "event_picture", "hls", "recordings", "recording", "recording_thumb", "delete_recording",
                        "keep_recording", "talk", "storage", "mirror_list", "mirror_get", "mirror_store", "mirror_part",
                        "mirror_keep", "mirror_delete"):
            raise DeviceError(400, "invalid_request")
        if what.startswith("mirror_"):  # a copy of another controller's camera clip (not this controller's device)
            return self._camera_mirror(message, device_id, what)
        device_id, channel = split_key(key) if isinstance(key, str) else (key, 1)
        with self.lock:
            row = self.db.execute("SELECT * FROM devices WHERE id = ?", (device_id,)).fetchone()
            online = (self.state.get(device_id) or {}).get("online")
        if row is None:
            raise DeviceError(404, "unknown_device")
        record = dict(row)
        host = self._host(record)
        if not host.handles(record["driver"]):
            raise DeviceError(400, "unsupported")
        driver, target = host.driver(record["driver"]), self._driver_record(record)
        import base64
        picture = str(message.get("picture") or "")[:80]
        try:
            if what == "events":
                return {"pictures": driver.event_pictures(target)}
            if what == "recordings":
                return {"recordings": self.streams.recordings(key)}
            if what == "recording_thumb":  # a recording's small picture (kept here, offline too)
                thumb = self.streams.thumbnail(key, picture)
                if thumb is None:
                    raise DeviceError(404, "unknown_recording")
                return {"type": "image/jpeg", "data": base64.b64encode(thumb).decode("ascii")}
            if what == "recording":  # kept here: played offline too; a piece of it when asked (a message's room)
                offset, length = message.get("offset"), message.get("length")
                parted = type(offset) is int and type(length) is int and offset >= 0 and 0 < length <= 4 * 1024 * 1024
                found = self.streams.recording_part(key, picture, offset, length) if parted else \
                    self.streams.recording_part(key, picture)
                if found is None:
                    raise DeviceError(409, "unsupported")
                return {"type": "video/mp4", "data": base64.b64encode(found[0]).decode("ascii"), "size": found[1]}
            if what == "delete_recording":
                self.streams.delete_recording(key, picture)
                return {}
            if what == "storage":  # what the camera holds of its own recordings (SD card, NVR)
                if online is False or channel != 1 or not hasattr(driver, "storage"):  # the first lens's
                    return {"storage": None}
                return {"storage": driver.storage(target)}
            if what == "keep_recording":
                if not self.streams.keep(key, picture, message.get("keep") is not False):
                    raise DeviceError(404, "unknown_recording")
                return {}
            if what == "talk":
                # Sound for its speaker (mu-law, 8 kHz, base64) in one session's pieces; "end" closes it.
                session = message.get("session")
                if not isinstance(session, str) or not 0 < len(session) <= 64:
                    raise DeviceError(400, "invalid_request")
                try:
                    sound = base64.b64decode(message.get("data") or "")
                except ValueError:
                    raise DeviceError(400, "invalid_request")
                if len(sound) > 64000:
                    raise DeviceError(400, "invalid_request")
                return {"sent": self.streams.talk(key, session, sound, end=message.get("end") is True)}
            if online is False:
                raise DriverError("unreachable", "the device is offline")
            if what == "hls":
                found = self.streams.hls(key, picture)
                if found is None:
                    raise DriverError("busy", "not there (yet)")
                data, kind = found
            elif what == "snapshot":
                width = message.get("width")
                takes = driver.snapshot.__code__.co_varnames
                options = {"width": width} if type(width) is int and 0 < width <= 4000 and "width" in takes else {}
                if channel != 1:
                    if "channel" not in takes:
                        raise DriverError("unsupported", "the camera has one lens")
                    options["channel"] = channel
                data, kind = driver.snapshot(target, **options)
            else:
                data, kind = driver.event_picture(target, picture)
        except DriverError as error:
            raise DeviceError(409, error.code)
        return {"type": kind, "data": base64.b64encode(data).decode("ascii")}

    def _camera_mirror(self, message, device_id, what):
        """The copies of another controller's event clips kept here (CAM-H5), by the camera's device id."""
        import base64
        if not isinstance(device_id, str) or not 0 < len(device_id) <= 80:
            raise DeviceError(400, "invalid_request")
        identifier = str(message.get("picture") or "")[:20]
        if what == "mirror_list":
            return {"recordings": self.mirror.recordings(device_id)}
        if what == "mirror_get":  # a piece of it when asked, as "recording"
            offset, length = message.get("offset"), message.get("length")
            parted = type(offset) is int and type(length) is int and offset >= 0 and 0 < length <= 4 * 1024 * 1024
            found = self.mirror.recording_part(device_id, identifier, offset, length) if parted else \
                self.mirror.recording_part(device_id, identifier)
            if found is None:
                raise DeviceError(404, "unknown_recording")
            return {"type": "video/mp4", "data": base64.b64encode(found[0]).decode("ascii"), "size": found[1]}
        if what == "mirror_keep":
            if not self.mirror.keep(device_id, identifier, message.get("keep") is not False):
                raise DeviceError(404, "unknown_recording")
            return {}
        if what == "mirror_delete":
            self.mirror.delete_recording(device_id, identifier)
            return {}
        try:
            data = base64.b64decode(message.get("data") or "", validate=True)
            if what == "mirror_part":  # a copy in pieces (a recording is more than one message)
                return {"whole": self.mirror.store_part(device_id, message.get("entry"), message.get("offset"),
                                                        message.get("size"), data)}
            self.mirror.store(device_id, message.get("entry"), data)
        except (ValueError, DriverError):
            raise DeviceError(400, "invalid_request")
        return {}

    def camera_live(self, device_id, callback, start=None):
        """A camera's live fMP4 to callback(bytes) -> a handle for camera_live_end; DeviceError when it has none.
        `start` (Unix seconds): its own recording (SD card, NVR) from then instead. `device_id` may name another
        lens ("<device id>~<channel>")."""
        with self.lock:
            known = split_key(device_id)[0] in self.state
        if not known:
            raise DeviceError(404, "unknown_device")
        if start is not None:
            try:
                handle, failed = self.streams.replay(device_id, start, callback)
            except DriverError as failure:
                raise DeviceError(409, failure.code)
            if failed:
                self.streams.unsubscribe(handle)
                raise DeviceError(409, failed)
            return handle
        try:
            self._stream_source(device_id)
        except DriverError as failure:
            raise DeviceError(409, failure.code)
        handle = self.streams.subscribe(device_id, callback)
        failed = self.streams.wait(device_id)
        if failed:
            self.streams.unsubscribe(handle)
            raise DeviceError(409, failed)
        return handle

    def camera_live_end(self, handle):
        self.streams.unsubscribe(handle)
