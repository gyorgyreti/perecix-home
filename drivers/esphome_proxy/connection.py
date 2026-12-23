"""ESPHome Bluetooth proxy: one lasting API connection (drivers/_core/ble_proxy.ProxyLink) as the driver's link."""

from drivers._core.ble_proxy import ProxyLink
from drivers._core.driver import Connection


class ProxyConnection(ProxyLink, Connection):
    """The proxy's API connection; registered for the Bluetooth drivers while connected (ble_proxy.route)."""

    def __init__(self, host, port, key="", log=None, socket_factory=None):
        Connection.__init__(self)
        ProxyLink.__init__(self, host, port, key, log=log, socket_factory=socket_factory)

    @property
    def available(self):
        return self.connected
