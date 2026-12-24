# Perecix Home

[Magyar változat](README.hu.md)

A home automation system that runs on your own computers (a PC, a Mac, a Raspberry Pi), from the browser. It
controls devices locally, without a cloud or a subscription. Every machine you install it on is a controller for
the devices near it; one of them also carries the central (the web UI, users, scenes and automations), and another
takes that role over if it fails. Remote access goes through a relay, with no open ports at home.

The UI is in English and Hungarian. The project is in development (0.x).

**Devices today:** Gree / Cooper&Hunter air conditioners, Shelly relays and sensors, Tuya (local) plugs, lights and
sensors, Triones Bluetooth LED strips, Android TV, Google Cast, Philips Hue, Ecowitt weather stations, the 4moms
mamaRoo baby swing, iTag key finders, TP-Link Tapo / Kasa, and ONVIF cameras and doorbells. The status of each
driver and model is in [docs/driver-status.md](docs/driver-status.md) (generated).

## Quick start

You need Python 3.11+ and Node.js 22.

```bash
python -m venv .venv                       # then activate it: .venv\Scripts\activate (Windows) or . .venv/bin/activate
python -m pip install -r requirements-dev.txt
npm install
python -m tools.dev                        # asks for a dev password once, then starts everything
```

Open http://127.0.0.1:8795/ and sign in as `dev@george-home.local`. The controllers run with simulated devices, so
nothing needs real hardware.

## For developers

- [CONTRIBUTING.md](CONTRIBUTING.md): setup, rules, versions, tests, pull requests
- [docs/dev/new-device.md](docs/dev/new-device.md): adding a new device, step by step
- [docs/dev/driver-reference.md](docs/dev/driver-reference.md): the driver formats and interfaces
- [docs/dev/testing.md](docs/dev/testing.md): the quick and the full test
- [docs/dev/architecture.md](docs/dev/architecture.md): how the parts fit together
- [docs/dev/updates.md](docs/dev/updates.md): how an installed home updates itself, and goes back when that fails
- [docs/dev/releases.md](docs/dev/releases.md): signed releases, the keys and their replacement

More detail: the [user guide](docs/user-guide.md), how it works ([docs/how-it-works.md](docs/how-it-works.md)), the driver standard ([docs/driver-standard.md](docs/driver-standard.md)),
devices and features ([docs/devices-and-features.md](docs/devices-and-features.md)).

## Contact

[info@perecix.hu](mailto:info@perecix.hu). Please report a security problem here, not in a public issue.

## License

MIT, see [LICENSE](LICENSE).
