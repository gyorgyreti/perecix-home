"""The driver host: the controller's one way to its drivers. It holds one instance of each driver and routes
commands and live values to the right one by the device's driver id.

What the host does NOT do: decide whether a command may run at all (protected device, offline, expired). That is
checked once, the same way for every device, before the host is called.
"""

from drivers._core.address import Address
from drivers._core.errors import DriverError


class DriverHost:
    def __init__(self):
        self.drivers = {}

    def add(self, driver):
        self.drivers[driver.id] = driver
        return driver

    def driver(self, driver_id):
        driver = self.drivers.get(driver_id)
        if driver is None:
            raise DriverError("unsupported", "no driver %r on this controller" % driver_id)
        return driver

    def forget(self, device_id):
        for driver in self.drivers.values():
            driver.forget(device_id)

    def handles(self, driver_id):
        return driver_id in self.drivers

    def execute(self, record, address, command):
        """A checked capability command ({"set": {...}} or {"action", "args"}) on a device record -> new state."""
        if not isinstance(address, Address) or address.device != record["id"]:
            raise DriverError("invalid_value", "the address is not this device's")
        return self.driver(record["driver"]).execute(record, address, command)

    def prepare(self, record):
        return self.driver(record["driver"]).prepare(record)

    def live(self, record, address, values):
        if not isinstance(address, Address) or address.device != record["id"]:
            raise DriverError("invalid_value", "the address is not this device's")
        return self.driver(record["driver"]).live_write(record, address, values)
