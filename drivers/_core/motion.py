"""Whether a camera's picture moves, seen by the controller itself: its keyframes (each one whole, a few seconds
apart), decoded, made tiny and grey, are compared one after the other. Cheap (one picture decoded a keyframe, no
other frame), used while an event clip is being made: the clip goes on while the picture moves (a camera that tells
its events only now and then, a Xiaomi through its cloud every few minutes, would cut a long movement into short
clips). A light switched on or off (a night-vision switch) changes the whole picture at once: not a movement.
Needs PyAV (`frames.available()`); without it nothing moves here.
"""

from drivers._core import frames

SMALL = (64, 36)  # the picture compared (width, height)
PIXEL = 20        # a pixel changed: its brightness by more than this (0-255)
SHARE = 0.008     # moved: more than this share of the picture changed (a person far off is a few per cent)
LIGHT = 0.6       # more than this share changed, the whole picture's brightness with it: the light changed
STALE = 15.0      # seconds: an older picture is not compared (the next one is the new start)


def tiny(codec, nals):
    """A keyframe's NAL units (its parameter sets first; codec "H264" or "H265") -> its picture as SMALL grey
    bytes (row after row), or None (no decoder here, or it could not be decoded)."""
    try:
        import av
    except ImportError:
        return None
    decoder = av.CodecContext.create("hevc" if codec == "H265" else "h264", "r")
    data = b"".join(b"\x00\x00\x00\x01" + nal for nal in nals)
    try:
        decoded = list(decoder.decode(av.Packet(data))) or list(decoder.decode(None))
    except av.error.FFmpegError:
        return None
    if not decoded:
        return None
    width, height = SMALL
    plane = decoded[0].reformat(width=width, height=height, format="gray").planes[0]
    raw, stride = bytes(plane), plane.line_size
    return b"".join(raw[row * stride:row * stride + width] for row in range(height))


def changed(before, after):
    """Whether two pictures of the same size (tiny) show a movement: enough pixels changed, and not all of them
    with the light."""
    count = len(before)
    if not count or len(after) != count:
        return False
    moved = sum(1 for one, other in zip(before, after) if abs(one - other) > PIXEL)
    share = moved / count
    if share > LIGHT and abs(sum(before) - sum(after)) / count > PIXEL:
        return False
    return share > SHARE


class Watch:
    """One camera's last keyframe picture: `moved(codec, nals, now)` -> True / False, None when there is nothing
    to compare with yet."""

    def __init__(self):
        self.last, self.at = None, 0.0

    def moved(self, codec, nals, now):
        picture = tiny(codec, nals)
        if picture is None:
            return None
        last, at = self.last, self.at
        self.last, self.at = picture, now
        if last is None or now - at > STALE:
            return None
        return changed(last, picture)


def available():
    return frames.available()
