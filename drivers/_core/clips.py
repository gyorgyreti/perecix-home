"""Short sound clips the central made for this controller (a spoken announcement, CAST-13): kept in memory for a few
minutes so a media driver can serve them to its device ("clip:<id>"), then forgotten.

The central sends a clip with a "media_clip" message just before the play command that names it (edge.py). The id
is the central's random token (not derived from the content), so a clip cannot be guessed by others on the network.
"""

import re
import threading
import time

CLIP_ID = re.compile(r"[0-9a-f]{32}")
KEEP_SECONDS = 600
MAX_CLIPS = 16
MAX_BYTES = 4 * 1024 * 1024
TYPES = ("audio/wav",)

_lock = threading.Lock()
_clips = {}  # id -> (when it came, content type, bytes)


def put(clip_id, data, content_type="audio/wav", now=None):
    """Keeps a clip; raises ValueError for a wrong id, type or size."""
    if not isinstance(clip_id, str) or not CLIP_ID.fullmatch(clip_id) or content_type not in TYPES \
            or not isinstance(data, bytes) or not 0 < len(data) <= MAX_BYTES:
        raise ValueError("invalid clip")
    now = time.time() if now is None else now
    with _lock:
        for old in [key for key, (at, _type, _data) in _clips.items() if now - at > KEEP_SECONDS]:
            del _clips[old]
        while len(_clips) >= MAX_CLIPS:
            del _clips[min(_clips, key=lambda key: _clips[key][0])]
        _clips[clip_id] = (now, content_type, data)


def get(clip_id, now=None):
    """(content type, bytes), or None (unknown or too old)."""
    now = time.time() if now is None else now
    with _lock:
        found = _clips.get(clip_id) if isinstance(clip_id, str) else None
        if found is None or now - found[0] > KEEP_SECONDS:
            return None
        return found[1], found[2]


def clear():
    with _lock:
        _clips.clear()
