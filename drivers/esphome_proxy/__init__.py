"""ESPHome Bluetooth proxies: an ESP32 near Bluetooth devices the controller cannot reach itself. The ESPHome
native API and the Bluetooth through it are in drivers/_core/ble_proxy.py (the other Bluetooth drivers use them
too); this folder is the proxy as a device of its own. See NOTES.md."""

DRIVER = "esphome_proxy"
