"""Google Cast devices (Chromecast, Nest speakers and displays, Cast speakers, speaker groups) over the local Cast
protocol (TLS, protobuf, JSON namespaces), no cloud and no pairing.

Folder layout per docs/driver-standard.md. Quality: draft (written from the reverse-engineered protocol others
implement; not tried on a real device yet).
"""

DRIVER = "cast"
