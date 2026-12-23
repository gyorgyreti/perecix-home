# Adding a new device (driver)

[Magyar változat](new-device.hu.md)

This guide takes you from "we want to support device X" to a finished driver that passes every test and the
project's definition of done. It is written so that someone who has never seen the code can follow it alone. Read
[CONTRIBUTING.md](../../CONTRIBUTING.md) first, for the setup and the rules. Look things up in the
[driver reference](driver-reference.md) and the [testing guide](testing.md).

**Contents:** [What you build](#what-you-build) ·
[Step 0: choose the device and read the rules](#step-0-choose-the-device-and-read-the-rules) ·
[Step 1: survey](#step-1-survey-before-any-code) · [Step 2: skeleton](#step-2-generate-the-skeleton) ·
[Step 3: models](#step-3-describe-the-device-manifest-and-models) ·
[Step 4: protocol and connection](#step-4-write-the-protocol-and-the-connection) ·
[Step 5: driver](#step-5-the-capability-layer-driverpy) · [Step 6: mock](#step-6-the-mock-the-simulated-device) ·
[Step 7: texts](#step-7-texts-in-english-and-hungarian) · [Step 8: unit tests](#step-8-unit-tests) ·
[Step 9: e2e](#step-9-the-app-e2e-one-entry-per-model) · [Step 10: Dev Tool](#step-10-the-dev-tool-check-and-its-e2e) ·
[Step 11: tracking docs](#step-11-the-tracking-documents) · [Step 12: ship](#step-12-version-changelog-and-the-final-run) ·
[Definition of done](#definition-of-done) · [Pitfalls](#common-pitfalls)

## What you build

A driver is **one folder**, `drivers/<id>/`. Nothing outside it has to change for the device to work. The
controller finds the folder on disk (`drivers/_core/registry.py`) and loads it. The central ships the folder to
every installed controller (`server/pairing.py`, `driver_files`). The UI draws the device from the capabilities it
reports. You can add it as a simulated device through its mock. TP-Link Tapo (`drivers/tapo`) and ONVIF
(`drivers/onvif`) were made this way. They are good examples to read, though large.

```text
drivers/<id>/
  __init__.py        a docstring: what the driver is
  manifest.json      who it is: name, transport, discovery, pairing steps, quality, errors (English)
  models.json        the model table: which model has which channels and capabilities
  protocol.py        the messages only: bytes, JSON, encryption. No network. Tested on its own.
  connection.py      the link to one real device: connect, request, close, reconnect
  driver.py          the capability layer: reads the state, runs commands, pairs, diagnostics
  mock.py            the simulated device: speaks protocol.py from memory (and its mock link)
  diagnostics.py     what helps debugging, never a secret
  __main__.py        python -m drivers.<id> mock | state <address>
  strings.hu.json    the Hungarian of every user-facing text (the English is in the manifest and models.json)
  fixtures/          answers of the device (state.json at least; real recorded answers when you have them)
  NOTES.md           the survey: sources, how others solve it, quirks, open questions
```

Outside the folder you only touch tests and documents. These are the e2e entries, the feature list, the
status table, `VERSION` and `CHANGELOG.md`. Steps 9–12 explain them. Rarely, a capability is still missing from the
catalogue (see [step 3](#step-3-describe-the-device-manifest-and-models)).

**How the parts talk:** the UI and the automations only know **capabilities** from the catalogue
(`drivers/_core/catalog.json`), e.g. `switch` with its `on` property, or `light` with `brightness` and `color`. The
driver turns these into the device's own protocol. A command reaches your `execute()` already checked against the
catalogue (type, range, write access), so you never validate values by hand.

## Step 0: choose the device and read the rules

- The planned devices are listed, in order, in `docs/eszkozok-es-funkciok.md`, section **"A következő eszközök"**
  ("The next devices"). Take the next one unless the owner says otherwise.
- Hard rules (from `CLAUDE.md`; they are repeated in CONTRIBUTING):
  - **Local first.** Control over the home network, not the maker's cloud. The cloud may be used once, for setup
    only (e.g. fetching a local key).
  - **Our own code.** Home Assistant, openHAB, Zigbee2MQTT, Z-Wave JS and ESPHome are sources of protocol knowledge
    and ideas. Never copy their code and never depend on their packages.
  - **No new dependency without the owner's yes.** Downloads need approval first. Prefer the Python standard library
    (plus `cryptography`, which is already shipped).
  - **Real devices are not a test bench.** Develop on the mock. Before you touch a real device, read its state. If
    it is in use, ask. Afterwards, restore it. Never switch a device marked protected.
  - **No secrets in the repository:** no keys, certificates, e-mail addresses or real device ids. Use made-up
    values in fixtures (e.g. `AA:BB:CC:00:00:01`, `192.0.2.10`).
  - **Every user-facing text in English and Hungarian** ([step 7](#step-7-texts-in-english-and-hungarian)).
- "Full support" means **everything Home Assistant offers for this device**, each feature visible and settable in
  the UI, and each one tryable on the simulated device. Anything less is listed as missing; it is not "almost done".

## Step 1: survey (before any code)

1. **Review the Home Assistant feature set** for the device: the integration's documentation page and its code (as
   protocol knowledge only). List every entity, service, option, event and diagnostic it has.
2. **Compare how others solve it:** the maker's documentation, then the other projects' code, then their issue
   trackers (known firmware bugs, timeouts, models that differ). Local shallow clones of the reference projects
   may exist in `../reference/`. If they do not, read their documentation and source on the web (GitHub's pages
   are reading, not downloading); ask the owner before cloning or installing anything.
3. **Write the result into the driver's `NOTES.md`** (the skeleton makes it, see step 2). Use these sections:
   sources, comparison (who does what, what we take as an idea), decisions, quirks (per model or firmware), open
   questions. English or Hungarian are both fine.
4. **Make a capability table per model, and show it to the owner before any code.** One row per feature the device
   has (whether we support it or not): the feature, where it lives in the protocol (e.g. the MIoT `siid.piid`, a
   register, a command), its values or range, the value read from the real device if one is at hand (**read
   only**: nothing is set while surveying), and whether we support it today. Sources: the maker's datasheet, the
   protocol's own description (e.g. the MIoT spec of the exact model), Home Assistant and the other integrations,
   their issue trackers. A model that differs (other values, a missing service) gets its own column or table. The
   table goes into `NOTES.md`; development starts when the owner has seen it.
5. **Add the feature rows to `docs/eszkozok-es-funkciok.md`.** This is a Hungarian document. Add a new section
   **before** "A következő eszközök" and renumber that section. Remove the device from its numbered list if it is
   there. The format:

   ```markdown
   ## 13. Acme Wi-Fi plugs (`drivers/acme`) – 2026-12-06

   HA: the `acme` integration (switch, power sensors, LED, child lock, firmware update). Details: `drivers/acme/NOTES.md`.

   | Azonosító | Funkció | Leírás | Perecix Home |
   |---|---|---|---|
   | ACME-01 | On/off | `switch.turn_on/off`. | Igen (on the tile; in scenes and automations) |
   | ACME-02 | Power metering | W, V, A, kWh sensors. | Nem |
   | ACME-03 | Scenes | Not offered by this device. | – |

   Saját ötletek: ACME-S1 …

   Valódi eszközön: még nem.
   ```

   - The section title **must contain `` (`drivers/<id>`) ``**. That is how the status table finds it.
   - Row ids are `PREFIX-NN` (an upper-case prefix of your choice). The last column starts with **`Igen`**
     (yes: visible and settable in the UI **and** working on the simulated device), **`Nem`** (no: missing or only
     half done) or **`–`** (not applicable; it does not count). Write the rest of the cell freely. Start with
     `Nem` and change rows to `Igen` as you finish them.
   - Your own ideas beyond Home Assistant go under "Saját ötletek" with ids `PREFIX-S1`, …. They do not count in
     the readiness.
   - "Valódi eszközön" (on a real device) is a status, not a condition. Write "még nem" (not yet) if you could not
     try it.
   - Also add a row to the summary table ("Összesítés") at the top of the file.

## Step 2: generate the skeleton

```bash
python -m tools.new_driver new acme --name "Acme Wi-Fi plug" --transport wifi --kind-hu Aljzat \
    --model "Acme P1 smart plug" --capability switch:outlet --capability power_meter
python -m drivers.acme mock          # the driver reads its own mock: prints the device model
python -m tools.new_driver check acme
```

- `--transport`: how it is reached, one of the manifest's transports ([driver reference](driver-reference.md#manifestjson); `python -m tools.new_driver new --help` lists them).
- `--kind-hu`: the device kind in Hungarian, shown in the UI (e.g. `Aljzat` plug, `Lámpa` lamp, `Érzékelő`
  sensor, `Klíma` air conditioner, `Kamera` camera).
- `--capability`: `type` or `type:device_class` from the catalogue, or a JSON object for one with options, e.g.
  `--capability '{"type": "light", "color_modes": ["rgb", "color_temp"], "effects": ["rainbow"]}'`. Repeat it for
  each capability; they all go on channel 1.

The folder runs at once. Its `protocol.py` is a placeholder JSON protocol, which its `mock.py` speaks, so the driver
can be added as a simulated device before you write the real protocol. `check` prints five results: **files**,
**strings**, **imports**, **mock** and **link**. A new skeleton fails only **link**, because protocol.py,
connection.py and the description in `__init__.py` are still the placeholders. When it fails nothing else, you are
done with the folder's mechanics. **strings** asks for the Hungarian of every English text the UI shows, where the
UI looks for it: each capability label, the difficulty notes and an enum's titles in `labels`, a model name with a
describing word ("single-phase inverter"; a bare product name like "Shelly Plus 1" is the same in both) in `models`,
each setup text in `setup`, the manifest's `account` and `address_hint`; a key the UI does not read (e.g. a
`difficulty` section) is reported.

The same skeleton can be made in the Dev Tool's web editor (`npm run dev:devtool`, then `http://127.0.0.1:5180/`),
which also runs the driver in the browser. Both make the same files.

## Step 3: describe the device (manifest and models)

Edit `manifest.json` and `models.json`. The [driver reference](driver-reference.md) has every key. The essentials:

- **manifest.json:** `discovery` (how the controller finds it: mDNS, a UDP broadcast, a UDP scan, BLE…; leave it
  empty when the user types the address), `pairing` (the steps; `confirm_device` = the driver checks that the
  device answers), `account` (if the device only works with the maker's account), `requirements` (pinned, only with
  the owner's yes), `difficulty` (`easy` / `medium` / `hard` plus an English note), `errors` (an English text per
  error code you use), `description` (English), `quality` (`draft` until it ran on a real device).
- **models.json:** one entry per model, each with a `match` (what identifies it), an English `name`, and its
  `channels` (or `uses` with a template). A multi-outlet strip has one channel per outlet. Settings go in with
  `"category": "config"`, and diagnostics (signal, firmware) with `"category": "diagnostic"`. Those show in the full
  view, not on the tile.
- **Capabilities come only from `drivers/_core/catalog.json`.** Pick the closest one. The generic ones
  (`binary`, `number`, `enum`, `text`, `button`, `sensor:<kind>`) cover most settings and readings. Look at how
  existing drivers model similar features first (`grep -r '"type": "enum"' drivers/*/models.json`), and use the
  same names for the same things (e.g. button events `single_push`, `double_push`, `long_push`).
- **If the catalogue lacks something,** ask the owner first. The catalogue may only grow. Add it to `catalog.json`,
  copy the file over `tests/fixtures/catalog_baseline.json`, and run `python devtool/python/schemas.py` (it remakes
  the editor's JSON schemas). Add the UI words for every new capability, property and value in **both** languages
  in `shared/ui/src/capabilities/messages.ts` (`hu` and `en`). A wholly new capability type also needs its view in
  `shared/ui/src/capabilities/`. That is a bigger job: agree on it with the owner.

After each edit run `python -m drivers.<id> mock` and `python -m tools.new_driver check <id>`. They report schema
errors with the file and the problem.

**A big models.json** (an inverter's 60–140 readings and settings): write it from a short Python script with
`tools/models_json.py` (`Channel(1, "Inverter").add("number", label=..., driver=...)` numbers the capabilities of a
type on a channel by itself; `write()` keeps the repository's format), and keep the script out of the driver folder.
A capability's address is its channel, type and **instance**, and a shipped instance never changes (saved automations
point at it). After a hand edit, `python -m tools.models_json number <id>` gives a clashing capability ("has number #1
twice") the next free instance and leaves every other one as it is.

## Step 4: write the protocol and the connection

- **protocol.py:** only encoding and decoding: build a request, parse an answer, encrypt, checksum. No sockets, no
  threads, no time. Keep the skeleton's function names (or rename them in driver.py and mock.py too):
  `read_request()`, `set_request()`, `action_request()`, `state_of(answer)` and `refused(answer)`. Unit-test it
  with recorded answers.
- **connection.py:** one class, `<Name>Connection(Connection)` (`drivers/_core/driver.py`): `connect()`,
  `close()`, `available`, and `request(message)` returning the answer. Raise `DriverError(code, detail)` with the
  common codes: `unreachable`, `timeout`, `auth_failed`, `protocol_error`, `busy`, `unsupported`, `invalid_value`,
  `not_paired`. Reconnect by itself after a drop (connect again on the next request).
- **Push devices** (the device sends changes by itself): keep the latest state in the connection, call
  `self.notify(state)` when it changes, and let the driver cache it (`link.on_change(...)`). The controller calls
  `read_state()` about every 5 seconds. For a push device that call should return the cached state without a
  round trip.
- **Polled devices that must be spared** (a slow web server, a data logger, a cloud with limits): the controller
  still calls `read_state()` every 5 s, so the driver keeps the last readings and asks each source only when its
  own interval is up (e.g. a Fronius: the power flow every 10 s, the rest every minute). With a
  `connection_factory` given (the mock, in tests and simulations) set the intervals to 0, so a simulated change
  shows at once (`drivers/fronius/driver.py`: `self.intervals`).
- **Two protocols to one device** (e.g. reading over HTTP, writing over Modbus TCP): still one connection class;
  `request(message)` tells them apart by the message's keys (`{"http": path}` or `{"modbus": unit, "pdu": bytes}`),
  and the mock's `respond(message)` answers both. A second port goes into the address (`host:port`), described in
  the manifest's `address_hint`.
- **Imports:** a library that only the real link needs (`bleak`, `av`, even `cryptography`) is imported **inside the
  function that uses it**, never at the top of the module. The driver also runs in the browser (Pyodide) on its
  mock, where those packages do not exist. A test checks this. Where the mock itself must send encrypted bytes
  (the encryption is the wire format, e.g. an encrypted meter's frame), the decryption needs a plain-Python way
  when the import fails (`drivers/p1/protocol.py`: `_aes_block` falls back to a small AES, tested against
  `cryptography`).
- **Secrets** (a local key, a password, a token) live in the device record's `key` field on the controller. They
  never go into logs, diagnostics, the state or the repository.

## Step 5: the capability layer (driver.py)

The skeleton's driver already works. Adapt these parts (see `drivers/_core/driver.py` for every method):

- **`model_for(device)`:** pick the models.json entry for a stored device. On a controller `device["product"]`
  holds the model's `name`, for a simulated device and for a real one (it is the `model` your `pair_step`
  returned). The Dev Tool passes it as `device["model"]`. The skeleton's `model_for` already reads both, and the
  skeleton's mock simulates the model it is made for. Keep this when you rewrite them.
- **`read_state(device)` → `DeviceModel`:** the channels with each capability's `state`. A state holds only the
  catalogue's properties, with values in their units (W, °C, %…). On a failure return the model with
  `online=False` and `problem=<error code>`, and do not raise.
- **`execute(device, address, command)`:** `command` is `{"set": {property: value}}` or `{"action": name, "args":
  {...}}`. `address` has `.channel`, `.capability` and `.instance`. Call `self.catalog.check_set()` /
  `check_action()` as the skeleton does, send it, and return the new values.
- **`pair_step(step, data)`:** the first step gets `{"address", "ip"}` (and `"key"` when the user gave an account).
  Return `PairStep("done", data={"model": <models.json name>, "key": <secret or "">})`, or
  `PairStep("error", code=...)`. A found device (`discover`) passes `"model"` too.
- **`discover(match)`:** when the manifest has a `discovery` rule, return a candidate for the add-device list (look
  at `drivers/tapo/driver.py` or `drivers/onvif/driver.py`).
- **`live_write()`:** only for `live` properties (brightness, colour, volume, position) while a slider is dragged.
  It sends at once and does not wait.
- **`diagnostics(device)`:** the model, firmware, connection and raw state, **never** the key, token or password.
  A test passes a secret in the record and checks that it does not come back.

## Step 6: the mock (the simulated device)

`mock.py` makes the device testable without hardware: in unit tests, in the Dev Tool (in the browser), on a
controller as a "simulated device", and in the e2e. Its shape is fixed (`drivers/_core/mock.py`):

- **Exactly one `MockDevice` subclass.** `respond(request)` answers one request in the device's own protocol
  (use protocol.py, so the mock checks your encoding too). `MockX()` with no arguments must be a plausible device.
  `for_record(record)` makes the one a stored simulated device stands for (the model's name in `record["product"]` or `record["model"]`), so
  **every model of models.json is simulated as itself**.
- **At most one mock link**, named `Mock<the real connection's name>` (e.g. `MockAcmeConnection`) and made as
  `MockAcmeConnection(target, device)`. It must have every public method of the real connection with the same
  parameters (a test compares them). If the driver only calls `request()`, you need none: the plain
  `MockConnection` serves it.
- **No threads, no sockets in the mock link**, and no `notify()` from `connect()`. The browser has neither threads
  nor sockets.
- **`simulations()` / `simulate(action)`:** what a person would do at the device itself, e.g. press its button,
  open the door, pull the plug. The simulated device's full view offers these under "Szimuláció", and the e2e uses
  them. Labels are `{"hu": ..., "en": ...}`.
- **`pairing_hints()`:** what the user would read off the real device (a code, a key). The add-device dialog shows
  it for a simulated device.
- Keep the starting state in `fixtures/` (the skeleton reads `fixtures/state.json`). Recorded answers of a real
  device belong in `fixtures/` too, with secrets replaced by made-up values.

Try it on a running stack. Start the dev stack (`python -m tools.dev`, see CONTRIBUTING) and sign in. Then open a
controller, choose "Eszköz csatlakoztatása" → "Szimulált eszköz", pick your driver and each model, and use every
feature.

## Step 7: texts in English and Hungarian

The UI exists in English and Hungarian, and the driver brings both:

- **English** in the driver's own files: manifest (`name`, `description`, `errors`, `difficulty.note`) and
  models.json (`name`, `setup`), and any label the code makes (channel names, choice values).
- **Hungarian** in `strings.hu.json`:

  | Key | What |
  |---|---|
  | `name` | the device kind (from `--kind-hu`) |
  | `title`, `description` | the manifest's name and description |
  | `models` | `{English model name: Hungarian}` |
  | `labels` | `{English label: Hungarian}`: the code's labels, channel names, the difficulty note, an enum's `titles` (by their English text) (`{n}` placeholders work: `"Outlet {n}": "Aljzat {n}"`) |
  | `values` | `{value: Hungarian}`: an enum's values that have no `titles`, events (e.g. `"single_push": "Egy nyomás"`) |
  | `errors` | `{error code: Hungarian}`: exactly the same codes as the manifest's `errors`, and `unreachable` always |
  | `pairing` | `{step: Hungarian instruction}` |
  | `setup` | `{English model name: Hungarian}` of a model's `setup` |
  | `account` | the Hungarian name of the maker's account (or of the key, with `account_login: "key"`) |
  | `address_hint` | the Hungarian of the manifest's `address_hint` (what to type as the address when adding by hand) |
  | `account_help` | the Hungarian of the manifest's `account_help` text (how to make an account); its links' labels go into `labels` |

- No Hungarian letters may remain in the driver's English files or code. Docstrings, `mock.py` and `__main__.py` are
  exempt. `tests/test_driver_rules.py` checks this.
- Names that the user or the device gives are never translated.
- The web UI reads `strings.hu.json` when it is built. Run `npm run build` (or restart `python -m tools.dev`, which
  builds when needed) to see new Hungarian texts.

## Step 8: unit tests

Write `tests/test_<id>_driver.py`. `tests/test_tapo_driver.py` is a good model. Cover these:

- **protocol:** encode and decode, with recorded or documented answers;
- **the real connection against the mock:** if you put a small local server around the `MockDevice` in mock.py
  (HTTP/TCP/UDP on 127.0.0.1), connection.py can be tested for real, including wrong passwords and timeouts;
- **the driver on its mock, for every model:** read_state, each command, pairing (success and each error), and
  diagnostics without secrets.

The general rules run on your folder by themselves (`tests/test_driver_rules.py`: schema, texts, the mock's shape,
no third-party import at the top, diagnostics). So do `test_devtool.py` (the Check, step 10),
`test_contributed_drivers.py`, `test_simulated_devices.py` and `test_pairing.py` (shipping).

```bash
python -m unittest discover -s tests -p "test_acme_driver.py"
```

## Step 9: the app e2e (one entry per model)

**Every model in models.json gets an e2e check** (`tests/test_e2e_coverage.py` fails until it has one). In
`tests/e2e_smoke.py`, add one tuple per model to `MOCK_DEVICES`:

```python
("acme", "Acme P1 smart plug", "E2E Acme P1", None, "mock_plug"),
#  driver  model name (exactly as in models.json)  device name in the test  tile size  check function
```

- The tile size is `None` (small), `"medium"` or `"large"`.
- The check function gets a `MockDevice` helper. Reuse an existing one when it fits: `mock_plug` (switch + meter),
  `mock_relays` (several switches), `tapo_plug`, `tapo_light` (a lamp's brightness and colour). Otherwise write
  `def acme_plug(device):` next to the others, **one check per main feature**: use the control on the tile or in
  the full view, then wait for the state with `device.expect_state(...)` or `device.expect_item(...)`.
- The e2e UI runs **in Hungarian**, so find controls by their Hungarian labels (e.g. the switch of a device named
  "E2E Acme P1" is the checkbox `"E2E Acme P1 kapcsoló"`). Look at the existing functions for the patterns:
  `device.tile`, `device.app.open_full_view(device.widget)`, `device.widget.full`, `simulate(device, "<id>")`.

Run it (it starts its own throwaway Perecix Home with simulated controllers and no real device):

```bash
python tests/e2e_smoke.py --quick --headless --models "Acme P1 smart plug"
```

## Step 10: the Dev Tool check and its e2e

- `python -m tools.new_driver check <id>` must show **ok** for all five results. The `link` result turns green
  once protocol.py, connection.py and the `__init__.py` description are your own.
- The Dev Tool e2e opens your folder in the Dev Tool's web UI (`#/local/<id>`), loads it in the browser's Python,
  and tries one feature of **every model** on its mock. It covers every driver folder by itself, so you only need to
  run it:

  ```bash
  python tests/e2e_devtool.py --headless --drivers acme --only live
  ```

## Step 11: the tracking documents

- **The status table** (`docs/meghajtok-allapota.md`) is generated. After any model, test or feature row change:

  ```bash
  python devtool/python/status_table.py --write
  ```

  `tests/test_status_table.py` fails while it is stale, or when your driver has no section in the feature list.
  What only a person knows goes into `docs/meghajtok-allapota.json`, e.g. `"real": {"acme": "nem"}` ("nem" = not
  tried on a real device; "igen (2026-12-06, P1, fw 1.2)" when it was).
- **The feature list:** set each row of your section to `Igen` / `Nem` as it really is, and fill in the summary row.
- **NOTES.md:** the decisions and quirks you found while writing the code.

## Step 12: version, changelog and the final run

1. Raise `VERSION`. A new driver is a new feature, so raise **MINOR** (e.g. `0.89.0` → `0.90.0`).
2. Add an entry at the top of `CHANGELOG.md`: what the device can do, its models, what is still missing, and
   whether it ran on a real device.
3. Run the quick test (under 30 s): `python tests/quick.py --models "<each of your model names>"`. Run ruff too:
   `python -m ruff check .`.
4. Propose the full test to the owner: `python -m unittest discover -s tests` and `python tests/e2e_smoke.py
   --headless`. It takes long, so it runs only when the owner says so.
5. Commit only when asked, on your branch (see CONTRIBUTING for the pull request checklist).

## Definition of done

A device is **done** when every point below holds. List anything missing in the feature list as missing. The
Hungarian original is the KÉSZ list in `docs/driver-standard.md`.

**Survey**
- [ ] Home Assistant's feature set for the device is reviewed (docs and code, as protocol knowledge).
- [ ] The comparison (maker → others' code → their issues) is in `NOTES.md`, with decisions and quirks.
- [ ] The feature rows with ids are in `docs/eszkozok-es-funkciok.md`. Every HA feature is there; own ideas are
      separate.

**Driver**
- [ ] The standard folder, complete.
- [ ] Every capability is from the catalogue, and no value is checked by hand.
- [ ] Shared names are used for shared things (the same event, property and value names as the other drivers).
- [ ] Errors use the common codes, and the driver recovers by itself after a dropped connection.
- [ ] Diagnostics hold no secrets.
- [ ] The manifest is honest: discovery, pairing, `difficulty`, platforms, `requirements` (dependencies come only
      with the installer or the automatic update), `quality`.
- [ ] Its own unit test and the general driver tests are green.

**UI (English and Hungarian)**
- [ ] Every feature is visible and settable in the UI: the main ones on the tile, all of them in the full view.
- [ ] It can be added from the add-device dialog (found, or by address) with its kind and icon.
- [ ] Its states can be told apart: unreachable, off, working (a sensor: a fresh report).
- [ ] Every user-facing text exists in English and in Hungarian.

**Automations and API**
- [ ] Every readable state can be an automation condition.
- [ ] Every event (a button) can start an automation, with a label in the UI.
- [ ] Every settable feature can be an automation action, except what a safety rule forbids (say why in the
      feature list).
- [ ] It can be read and set through the API v1 (`/api/v1/devices`), as the catalogue says.

**Simulation and e2e**
- [ ] Every model and mode a feature needs can be added as a simulated model, and every feature works on it.
- [ ] What happens at the device in real life (a button pressed, a new IP address) can be triggered under
      "Szimuláció".
- [ ] **Every model** in models.json has its e2e entry in `tests/e2e_smoke.py`, added from the UI.

**Dev Tool**
- [ ] The driver shows in the Dev Tool's live preview, loads in the browser's Python, and every feature works on
      its mock in the playground.
- [ ] The Check (`python -m tools.new_driver check <id>`) is all ok.
- [ ] The real link's libraries are imported only where they are used.
- [ ] The Dev Tool e2e passes for every model.

**Shipping and documents**
- [ ] It reaches the controllers: the driver folder ships by itself; any new dependency is in
      `requirements-controller.txt` (with the owner's yes).
- [ ] `VERSION` and `CHANGELOG.md` are updated, the feature list and NOTES.md are current, and the status table is
      regenerated.

**Statuses (not conditions):** *tried on a real device* (per feature row), `quality` in the manifest (`draft` →
`bronze` needs a real device → `silver` → `gold`), and whether `fixtures/` came from a real device.

## Common pitfalls

- **`import bleak` (or `av`, `cryptography`) at the top of a module** breaks the Dev Tool and a test. Import it
  inside the function.
- **A mock link that starts a thread, or calls `notify()` in `connect()`,** fails the general test and hangs the
  browser.
- **Hungarian text in driver.py** (a label, an error) fails `test_driver_rules`. Put the English in the code and
  the Hungarian in `strings.hu.json`.
- **The manifest's `errors` and `strings.hu.json`'s `errors`** must list the same codes.
- **An e2e model name that differs by one character** from models.json fails `test_e2e_coverage`.
- **Forgetting `status_table.py --write`** fails `test_status_table`.
- **A rewritten `model_for()` or mock that ignores the record's model** makes every simulated model look like the
  first one.
- **A real IP, MAC, serial number, e-mail address or key in a fixture.** Replace it before committing.
- **Windows console:** set `PYTHONIOENCODING=utf-8` if a script fails on printing a Hungarian letter or a symbol.
