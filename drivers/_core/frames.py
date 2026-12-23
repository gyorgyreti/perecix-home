"""A camera's picture cut from its video, for cameras that give no picture address (the Tapo cameras): the first
whole picture of its RTSP stream, decoded and made a JPEG with PyAV (FFmpeg's libraries in a wheel; it comes with
the controller's installer and update, `requirements-controller.txt`). Nothing else here needs it, and where it is
missing (the browser's Python) `available()` says so and the camera offers no picture.
"""

import fractions
import urllib.parse

from drivers._core.errors import DriverError

TIMEOUT = 8          # seconds for the whole picture (connecting, the first keyframe, decoding)
MAX_WIDTH = 4000


def available():
    """Whether pictures can be cut here (PyAV importable)."""
    try:
        import av  # noqa: F401
    except ImportError:
        return False
    return True


def with_account(url, username, password):
    """rtsp://host/path + the account -> rtsp://user:password@host/path (escaped)."""
    if not username:
        return url
    parts = urllib.parse.urlsplit(url)
    host = parts.hostname + (":%d" % parts.port if parts.port else "")
    login = "%s:%s@" % (urllib.parse.quote(username, safe=""), urllib.parse.quote(password or "", safe=""))
    return urllib.parse.urlunsplit((parts.scheme, login + host, parts.path, parts.query, parts.fragment))


def grab_jpeg(url, username="", password="", width=None, timeout=TIMEOUT):
    """The camera's picture now (JPEG bytes), from its RTSP stream (over TCP); `width`: made at most this wide.
    DriverError: unsupported (no PyAV here), auth_failed, unreachable, protocol_error."""
    try:
        import av
    except ImportError:
        raise DriverError("unsupported", "no picture decoder here (PyAV)")
    # TCP; a short look at the stream before decoding (the SDP already tells the codec and its parameter sets).
    options = {"rtsp_transport": "tcp", "timeout": str(int(timeout * 1000000)), "analyzeduration": "0",
               "probesize": "32"}
    try:
        container = av.open(with_account(url, username, password), options=options, timeout=timeout)
    except (av.error.FFmpegError, OSError) as error:
        text = str(error)
        if "401" in text or "Unauthorized" in text or type(error).__name__ == "HTTPUnauthorizedError":
            raise DriverError("auth_failed", "the camera did not take its account")
        raise DriverError("unreachable", text[:200])
    try:
        stream = next((item for item in container.streams if item.type == "video"), None)
        if stream is None:
            raise DriverError("protocol_error", "the stream has no video")
        frame = None
        for packet in container.demux(stream):
            for decoded in packet.decode():
                frame = decoded
                break
            if frame is not None:
                break
        if frame is None:
            raise DriverError("protocol_error", "no picture came")
        return jpeg_of(frame, width)
    except av.error.FFmpegError as error:
        raise DriverError("protocol_error", str(error)[:200])
    finally:
        container.close()


def jpeg_from_nals(codec, nals, width=None):
    """A keyframe's NAL units (its parameter sets first; codec "H264" or "H265") -> JPEG bytes."""
    try:
        import av
    except ImportError:
        raise DriverError("unsupported", "no picture decoder here (PyAV)")
    decoder = av.CodecContext.create("hevc" if codec == "H265" else "h264", "r")
    data = b"".join(b"\x00\x00\x00\x01" + nal for nal in nals)
    try:
        frames = list(decoder.decode(av.Packet(data)))
        if not frames:
            frames = list(decoder.decode(None))
    except av.error.FFmpegError as error:
        raise DriverError("protocol_error", str(error)[:200])
    if not frames:
        raise DriverError("protocol_error", "the picture could not be decoded")
    return jpeg_of(frames[0], width)


def jpeg_of(frame, width=None):
    """One decoded video frame -> JPEG bytes (FFmpeg's own JPEG encoder: no image library needed)."""
    import av
    target_width = frame.width
    if width and 0 < width < frame.width:
        target_width = max(16, int(width) // 2 * 2)
    target_height = max(16, int(round(frame.height * target_width / frame.width / 2)) * 2)
    picture = frame.reformat(width=target_width, height=target_height, format="yuvj420p")
    codec = av.CodecContext.create("mjpeg", "w")
    codec.width, codec.height, codec.pix_fmt = target_width, target_height, "yuvj420p"
    codec.time_base = fractions.Fraction(1, 25)
    codec.options = {"qscale": "4"}
    codec.qmin, codec.qmax = 2, 6
    packets = codec.encode(picture) + codec.encode(None)
    data = b"".join(bytes(packet) for packet in packets)
    if not data.startswith(b"\xff\xd8"):
        raise DriverError("protocol_error", "the picture could not be made")
    return data
