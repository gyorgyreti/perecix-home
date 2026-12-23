## What and why

<!-- One or two sentences. For a device: which device, which models, what it can do. -->

## Checklist

- [ ] `VERSION` raised (MINOR for a feature or a driver, PATCH for fixes) and an entry at the top of `CHANGELOG.md`
- [ ] Quick test green: `python tests/quick.py --models "..."` (unit tests, ruff, e2e quick smoke)
- [ ] Every user-facing text in English and Hungarian
- [ ] No keys, certificates, e-mail addresses or real device ids (IP, MAC, serial) in the change
- [ ] No code copied from other projects; no new dependency without the owner's yes
- [ ] A new file the controller needs is in `pairing.APP_FILES`

### For a new device (docs/dev/new-device.md)

- [ ] Home Assistant's feature set reviewed; the comparison is in the driver's `NOTES.md`
- [ ] Feature rows in `docs/eszkozok-es-funkciok.md`, each `Igen` / `Nem` / `–` as it really is
- [ ] `python -m tools.new_driver check <id>`: all ok
- [ ] Unit test `tests/test_<id>_driver.py`; every model in `MOCK_DEVICES` (`tests/e2e_smoke.py`)
- [ ] `python tests/e2e_devtool.py --headless --drivers <id> --only live` passes
- [ ] `python devtool/python/status_table.py --write` run
- [ ] Every point of the definition of done holds, or the missing ones are listed here

## Tried on a real device?

<!-- No / yes: which model, firmware, controller (PC, Mac, Pi), what was tried. -->

## What is missing

<!-- Anything not done yet. "Done" means done by the definition of done; anything less is listed here. -->
