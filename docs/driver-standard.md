# Perecix Home – Driver standard and device model

[Magyar változat](driver-standard.hu.md)

2026-11-26

Step by step, for outside developers too: [dev/new-device.md](dev/new-device.md) (in Hungarian: [dev/new-device.hu.md](dev/new-device.hu.md)).

## Goal and principles

Every device gets into the system through a uniform driver of our own. The same folder structure, the same data model (device → channel → capability), the same meaning of commands and state, the same UI. So the central, the automations, the public API and the bridges know a single model, not thirty kinds of driver.

- **Our own code.** We don't use the competitors' code, we only take ideas and protocol knowledge from it.
- **The order of sources for every new integration:**
  1. the maker's description;
  2. how the competitors solve it (Home Assistant, openHAB, Zigbee2MQTT, Z-Wave JS, ESPHome);
  3. their issues.

  A short comparison is written first.
- **The model is data, the protocol is code.** A new model is a new row in the model table if possible, not new code.
- **A central catalog.** A driver does not invent a capability type of its own, it only chooses from the catalog.
- **No manual step on the controller machine.** Every dependency comes with the installer or the automatic update.
- **What we take over:**
  - the declarative device description (openHAB);
  - typed capabilities and the general fallback types (Zigbee2MQTT);
  - the structured address and the description of firmware faults (Z-Wave JS);
  - colour modes and the "assumed state" (ESPHome);
  - stable ids (Home Assistant).
- **What we don't:**
  - giant files;
  - addresses glued into names;
  - types invented per binding;
  - linking by hand;
  - XML.

  The descriptions are in JSON.

## Data model: device → channel → capability

There are three levels, and every capability instance has a stable, structured address. The UI stays centred on devices. On a device with one channel the channel level is invisible.

| Level | What it is | What is on it | Example |
| --- | --- | --- | --- |
| Device | One physical thing: one IP, one BLE address, one firmware | maker, model, firmware, connection, reachability, controller | `d-123` Shelly 2PM |
| Channel | A part used on its own | name, room, permission, icon, number (from 1) | channel 2: "Cooker hood", Kitchen |
| Capability | A standard function from the catalog | properties, state, history | `switch`, `power_meter` |

**The address is a structure, not a text:**

```json
{ "device": "d-123", "channel": 2, "capability": "switch", "property": "on" }
```

The text form is only for showing and for URLs: `d-123/2/switch` (with a property: `d-123/2/switch/on`). If a channel has more than one of the same capability, for example two thermometers, then `sensor:temperature#2`.

**Rules:**

- **A channel's number is stable.** The maker's name (`left`, `l1`, `switch:0`) is only a label and the driver's inner mapping, it is never in the address.
- **The device's id is ours** (`d-…`). The maker's id (MAC, Tuya id, HA `unique_id`) is only the driver's data. So a device's backend can be changed (HA bridge → native driver) without a change of address.
- **One channel = one tile, if the user wants it.** By default the device is on one tile. A channel can be lifted out into another room or onto another tile.
- **The present devices** (Tuya plug, Triones, Android TV, the fake devices) get one channel. The present `{on}`, `{brightness}`, `{action}` commands become the commands of channel 1, and a temporary translation layer keeps them working.

## Capability catalog

The catalog is central, one JSON file (`capabilities/catalog.json`). A driver can only choose from it. A capability consists of properties, and every property has a fixed type, unit, range and access.

**First round** (what the present and the next devices need):

| Capability | Properties | Actions | First user |
| --- | --- | --- | --- |
| `switch` | `on` (bool) | – | Tuya plug, Shelly |
| `light` | `on`, `brightness` (1–100 %), `color_mode`, `color` (#rrggbb), `color_temp` (K), `effect`, `effect_speed` (1–100), `background_color` (the animation's background, if the `background` option says so) | – | Triones |
| `media` | `on`, `volume` (0–100), `muted`, `source`/`app` | `key`, `launch` | Android TV |
| `power_meter` | `power` (W), `energy` (kWh), `voltage` (V), `current` (A) | – | Tuya plug |
| `climate` | `mode`, `target_temperature`, `current_temperature`, `fan_mode` | – | air conditioner, thermostat |
| `cover` | `position` (0–100), `state` | `open`, `close`, `stop` | cover |
| `sensor:<class>` | `value` + unit from the class | – | thermometer, humidity |
| `appliance` | `state`, `program`, `remaining` (minutes) | `start`, `pause` | washing machine, dryer |

**General fallbacks** for rare, maker-specific things, so that every setting can be reached without a new capability, even blind: `binary`, `number` (min/max/step/unit), `enum` (list of values), `text`, `button`.

**On every property:**

- **Access:** `read` (appears in the state), `write` (can be commanded), `poll` (can be asked for on request).
- **Category:**
  - `main`: on the widget;
  - `config`: a setting, in the full view;
  - `diagnostic`: signal strength, firmware, read only.
- **Device class** on the capability: `switch` → `outlet` / `light` / `fan`, `sensor` → `temperature` / `humidity` / `motion`… The icon and the mapping of voice assistants and bridges come from this.
- **Assumed state** (`assumed: true`): the device can't report back (infrared, some BLE devices). The UI then shows two buttons (On / Off), not a switch, and shows the state faintly.

**Colour modes from the start:** `onoff`, `brightness`, `rgb`, `color_temp`, `rgbw`, `rgbww`. A lamp gives a `supported_color_modes` list, the present mode is the `color_mode` property. The shared ColorWheel component decides from this what to show.

**Capabilities found at run time:** when connecting, the driver reports what really exists. The model table only gives the expected set, the firmware can narrow or widen it.

**Catalog version:** the catalog can only grow (a new capability, a new optional property). Renaming or deleting is possible only by marking it deprecated and keeping it for one MAJOR version.

## How a driver is built

Every driver is a folder, always with the same files. It has two layers:

- the **connection layer** is free: protocol, connecting, polling or push, retries;
- the **capability layer** is fixed: it speaks the catalog's meaning towards the central.

```
drivers/
  _core/                    shared: base classes, catalog, address, error codes, schema checks
  triones/
    manifest.json           what it is, how it is found, how it is paired, what it needs
    models.json             model table: fingerprint → channels and capabilities, known faults
    protocol.py             the protocol only: bytes, messages, encoding (can be tested purely)
    connection.py           connection layer: connecting, life cycle, retries, live writer
    driver.py               capability layer: Driver class (discovery, pairing, state, command)
    diagnostics.py          diagnostics package, without secrets
    mock.py                 an imitation of the device at protocol level (MockDevice + mock connection, see below)
    __main__.py             a tool for trying it: python -m drivers.<id> …
    strings.hu.json         every user-facing text in Hungarian (pairing steps, errors, values, the manifest's name and
                            description: title/description, the model names: models, the code's labels: labels, setup)
    fixtures/               real device answers for the tests
    NOTES.md                comparison: maker, competitors, quirks (its Hungarian twin, if there is one: NOTES.hu.md)
packages/<driver>/          the UI, if the shared widgets are not enough (e.g. a TV remote)
tests/drivers/test_triones.py
```

**Two languages (EN + HU, required):** the driver's own files (manifest.json, models.json) and the names and labels
given by its code are in English; the Hungarian is in `strings.hu.json`: `title` and `description` (the manifest's),
`models` (English model name → Hungarian), `labels` (the code's labels and channel names, with an `{n}` placeholder too:
"Input {n}" → "Bemenet {n}"), `values` (the values of choices), `setup` (by model name). The UI shows them by language;
it does not translate names given by the user or the device. `test_driver_rules` checks that no Hungarian user-facing
text is left in the driver's files and code.

**manifest.json** (example):

```json
{
  "id": "triones",
  "name": "Triones / HappyLighting LED",
  "version": 1,
  "transport": "ble",
  "iot_class": "local_polling",
  "platforms": ["darwin", "linux", "win32"],
  "requirements": ["bleak==3.1.0"],
  "discovery": [{ "ble": { "local_name": "Triones*" } }],
  "pairing": ["confirm_device"],
  "quality": "silver"
}
```

**models.json** (example):

```json
{
  "templates": {
    "rgb_strip": [{ "channel": 1, "capabilities": [
      { "type": "light", "color_modes": ["rgb"], "effects": "triones_effects" }
    ]}]
  },
  "models": [
    {
      "match": { "local_name": "Triones-*" },
      "name": "Triones RGB LED strip",
      "uses": "rgb_strip",
      "quirks": [{ "firmware": "<1.4", "id": "no_status_reply", "assumed": true }]
    }
  ]
}
```

`templates` correspond to the `$import` templates of Z-Wave JS. So a new Tuya or Zigbee model is mostly a new row. `quirks` describes the known faults with a firmware range, the driver's code refers only to their id.

The driver's own mapping can be put beside a capability too, under the `driver` key. For Tuya, for example, the number and the scale of the data points: `{"type": "power_meter", "driver": {"dp": {"power": ["19", 10]}}}`. Only the driver reads this, the central does not see it. So a product with different data points is also just a new row.

**Shared error codes** (the same in every driver, the text comes from `strings`): `unreachable`, `auth_failed`, `not_paired`, `busy`, `unsupported`, `invalid_value`, `timeout`, `protocol_error`.

## Discovery and pairing

Discovery is a shared service on the controller, not a loop of each driver's own. The drivers say in `manifest.json` what it should watch for. Pairing consists of declarative steps, drawn by a single shared pairing UI.

**Discovery sources** (one service watches them and hands a find to the right driver):

| Source | Matching in the manifest | Who needs it today |
| --- | --- | --- |
| mDNS | `{"mdns": "_androidtvremote2._tcp"}` | Android TV |
| BLE advertisement | `{"ble": {"local_name": "Triones*"}}` | Triones |
| UDP broadcast | `{"udp": {"port": 6667}}` | Tuya |
| A question by broadcast | `{"udp_scan": {"port": 7000, "message": "{\"t\":\"scan\"}"}}` (every 30 s; the answers go to the driver's `discover`) | Gree |
| A binary question by broadcast | `{"udp_scan": {"port": 20002, "query": "driver"}}`: the driver's `scan_query(port)` gives the question (e.g. a header and a checksum) | TP-Link Tapo / Kasa |
| DHCP / ARP | `{"dhcp": {"hostname": "shelly*", "mac": "A4CF12*"}}` | Shelly (later) |
| SSDP | `{"ssdp": {"st": "urn:…"}}` | later |
| Zigbee / Thread | the coordinator's report | later |

The mDNS fix made earlier moves into the shared service: it watches on every LAN address separately, and leaves out virtual adapters.

**Pairing steps** (the manifest's `pairing` list, the text from `strings.hu.json`):

| Step | What the UI does | Example |
| --- | --- | --- |
| `confirm_device` | Shows the device found, the user points at it | Triones |
| `code` | Asks for a code the device shows (its format is in the manifest) | Android TV: 6 hex digits |
| `credentials` | Asks for a key or password that stays on the controller, the browser never gets it back | Tuya local key |
| `press_button` | An instruction + a countdown, the driver waits | Hue bridge (later) |
| `choose_channels` | For a device with several channels: names, rooms per channel | Shelly 2PM |

For pairing the driver gives a single function: `pair_step(step, input) → next | done | error(code)`. The present `pair_start` / `pair_finish` of the TV will be the first example of it.

**Maker's account (`"account"`, 0.79.0):** if the device lets us in only with the maker's account (e.g. `"account": "TP-Link ID"`,
in Hungarian `account` in strings.hu.json), the `confirm_device` step answers `auth_failed` while there is no account; the
UI then asks for the account's email address and password, and the driver gets it as the record's key (JSON: `username`,
`password`). It stays only on the controller and is never shown. If the account's password changes, the device reports an
`auth_failed` problem, and the new one can be given in its settings (changing the account): the controller tries it with the
driver's pairing, and replaces it only then.

**Secrets:** the keys and certificates stay on the controller, outside the repository (`~/george-home-<driver>/`). They never appear in the diagnostics, the log or the API.

### Level of difficulty (`difficulty`)

Every driver's manifest says how hard it is for a user to connect the device. A model can override it in models.json.
The goal: the user should see **beforehand** which of their devices they can connect themselves and where to expect
difficulties, and not find out on the way.

```json
"difficulty": {"level": "medium", "note": "Needs the device's local key: a free Tuya developer account ... gives it."}
```

| Level | Meaning | Example |
|---|---|---|
| `easy` – Easy (a gauge, the needle on green) | found by itself, one click, a button press or a code shown on the screen | Triones, mamaRoo, Shelly, Hue, Android TV |
| `medium` – Medium (the needle on orange) | something is needed from the user (a key, an IP address) | Tuya (local key), Ecowitt (IP address) |
| `hard` – Hard (the needle on red) | technical knowledge, a developer account, pairing traps | AENO RC2S |

The `note` is in English, its Hungarian is in `labels` in strings.hu.json (a rule test watches it). In the list of devices to
add the UI shows an icon (a gauge with a green, an orange and a red section, the needle at the level; pointing at it shows the level's name and the reason), and at the start of connecting a "medium" or "hard" one a warning bar.

### How often it reports (`report_interval`)

A model in models.json can say how often it usually reports, in seconds (10 – 604,800). The card of devices that only
measure (sensors, push buttons) tells from this whether the reading is fresh: a dot in the header and the time since the last
report ("2 m"), in orange if that is three times older than expected (flat battery, range). If it is not given:
**600** (10 minutes). For a sleeping, battery device it is the time between its wakings (e.g. Shelly Plus H&T: 7200).

The controller notes the time at every successful read (`reported_at`, rounded to minutes); the driver of a sleeping device
gives its last waking in `DeviceModel.reported_at`.

## C3: components

```mermaid
flowchart TB
  client["Browser, mobile app, outside controller"]
  subgraph central["Central (central.py) – on one machine, now the PC"]
    api["HTTP API<br/>/api and /api/v1, WebSocket<br/>session, personal token"]
    validate["Validation<br/>by the catalog: type,<br/>range, protected, offline"]
    registry["Device registry<br/>device → channel → capability<br/>address, name, room, right, history"]
    automation["Automations, scenes<br/>refer to addresses"]
    catalog["Capability catalog<br/>catalog.json, can only grow"]
    release["Release and update<br/>updates.py: update_offer / update_chunk"]
    api --> validate --> registry
    catalog --> validate
  end
  subgraph edge["Controller (edge.py) – on every machine with devices"]
    link["Connection to the central<br/>command, live value, state,<br/>heartbeat, update"]
    host["Driver host<br/>loads the manifests,<br/>routes by address"]
    discovery["Discovery<br/>mDNS, BLE, UDP, DHCP"]
    live["Live writer<br/>one per device, the newest wins"]
    drivers["Drivers<br/>tuya, triones, androidtv<br/>each with its own mock; later ha_bridge"]
    updater["Updater<br/>updater.py: 3 tries, then going back"]
    link --> host
    discovery --> host
    host --> drivers
    link --> live --> drivers
  end
  client -- "HTTPS: UI and API v1" --> central
  central -- "pinned TLS: command, live value, state, update" --> edge
  drivers -- "our own protocol code" --> tuya["Tuya plugs (Wi-Fi)"]
  drivers --> triones["Triones LED strip (BLE)"]
  drivers --> tv["Android TV (LAN, TLS)"]
  drivers --> ha["Home Assistant (WebSocket, later)"]
```

The central works with addresses, the controller's driver host translates them to the drivers' protocol. The automations and the API go through the same validation, and both sides know the catalog in the same way.

## C4: the driver interface at code level

```mermaid
classDiagram
  class DriverHost {
    load_manifests()
    route(address)
    LiveWriter per device
  }
  class Catalog {
    validate(address, value) ok | DriverError
  }
  class Driver {
    <<abstract>>
    discover(match) Candidate
    pair_step(step, input) Step
    setup(device) Connection
    read_state(device) States
    execute(address, command) State
    live_write(address, value)
    diagnostics(device) dict
  }
  class Connection {
    <<abstract>>
    connect()
    close()
    on_change(callback)
    available: bool
  }
  class Address {
    device
    channel
    capability
    property
  }
  class Device {
    id, driver, model, firmware
    online
    channels[]
  }
  class Channel {
    index, name, room
    capabilities[]
  }
  class CapabilityInstance {
    type, instance, device_class
    assumed, properties
  }
  class TrionesDriver
  class TrionesConnection
  class protocol_py["triones/protocol.py"]
  DriverHost --> Driver
  Catalog --> Driver
  Driver --> Connection
  Driver --> Address
  Driver --> Device
  Device --> Channel
  Channel --> CapabilityInstance
  Driver <|-- TrionesDriver
  Connection <|-- TrionesConnection
  TrionesDriver --> TrionesConnection
  TrionesConnection --> protocol_py
```

A new driver writes two classes: a subclass of `Driver` and one of `Connection`, plus the pure `protocol.py`. The rest is data: manifest, model table, texts. `DriverHost` calls the driver by address, and `Catalog` checks the value before that, so there is no hand-written value check in the driver.

## Commands, live control, state stream

There are three ways, all with the same address.

- **A command** is confirmed: there is an answer, there is an error code.
- **A live value** is fired ahead: no answer, the newest wins.
- **The state stream** carries the changes coming from the driver.

| Way | Form | When | Today |
| --- | --- | --- | --- |
| Command | `{address, set: {brightness: 40}}` or `{address, action: "launch", args: {app: "youtube"}}` | a button, a switch, letting a slider go | `{on}`, `{brightness}`, `{action}` |
| Live value | `{address, live: {color: "#ff8800"}}` | during a drag (every 80 ms), up to 2 s after a click | `POST /api/devices/live` |
| State | `{address, state: {…}, ts}` | the driver reports it (push or polling) | heartbeat + `device` message |

**Rules:**

1. **A command is checked by the catalog** (type, range, `write` access). This happens in one place in the central, and once more on the controller. The present checks written by hand per capability (colour, effect, speed) merge into this.
2. **The live way works only for `live: true` properties** (`brightness`, `color`, `color_temp`, `effect`, `effect_speed`, `volume`, `position`).
   - On the controller one writer runs per device, with the newest value only.
   - The driver's `live_write(address, value)` function does not wait for an answer.
3. **The UI uses the shared `useLiveControl` / `useHeld` pair** for every continuous control (it works this way already).
4. **Protected and offline devices:** the same central check runs on every way, whatever the capability. This is the lesson of the earlier if/elif fault of the TV.
5. **The value of the state is the capability's properties,** nothing else. The driver's inner data (DP numbers, raw bytes) goes into the diagnostics, not into the state.

## User interface

Every capability has a React component, but in three layers. So a driver written blind has a UI too, and the same capability looks the same everywhere. The components know nothing about the driver, only the capability.

| Layer | What it is | Example |
| --- | --- | --- |
| 1. Property controls | Written once per property type, only from the catalog's metadata (min/max/step/unit, `live`, access). They can show any property; this is the net for rare settings. | bool → switch (two buttons for an assumed state), number → slider, enum → segmented button or dropdown, color → ColorWheel |
| 2. Capability components | One for every type in the catalog, from the elements of layer 1. Sizes: small, medium, large tile + full view. | `LightControl` (decides from the colour modes), `SwitchControl`, `MediaControl`, `ClimateControl`, `CoverControl`, `SensorValue`, `PowerMeter`, `ApplianceStatus` |
| 3. Device view | Put together automatically by channel. The `main` category goes on the tile, `config` and `diagnostic` into the full view. | A tile with several channels: a row per channel, or a separate tile per channel |

**Rules:**

- **A pure component:** state in, `send` / `sendLive` out, without a network call. `useLiveControl` / `useHeld` are built in.
- **The icon and the text** come from the device class and the catalog's texts. `switch`/`outlet` and `switch`/`light` get different icons.
- **A registry by capability type** (`light`, `media`…) instead of the present `lamp:triones` / `tv:androidtv` keys. The present `packages/led-strip` becomes `LightControl`.
- **A driver-specific UI is only an extra.**
  - In the manifest: `"ui": {"extras": ["android-tv-remote"]}`.
  - It goes in a marked place below the capability component, not instead of it.
  - The TV's on/off switch and volume are the same `MediaControl`, below it the remote and the app tiles.

**Storybook** (a development tool only, not in the installer):

- `.storybook/` beside `shared/ui`. The capability stories are beside the components (`LightControl.stories.tsx`), those of the extras in the `packages/<driver>` folder.
- **Driver stories, automatically.**
  - A Storybook indexer generates them from `manifest.json` and `models.json`, nobody writes one by hand.
  - Structure: `Drivers / <driver> / <model>`.
  - For every model: the tiles in every size, the full view, the extras, the pairing steps, the error states (offline, `auth_failed`, assumed state).
- **Data from one place:** the starting states come from the driver's `fixtures` folder. The clicks are applied by a shared state handler in the browser, by the catalog's meaning, not written per driver.
- **Add-ons:**
  - a control panel;
  - interaction tests (e.g. dragging the colour wheel: live values, then a confirmation on letting go);
  - light/dark theme, phone width;
  - accessibility check;
  - local screenshot comparison for every model of every driver.

**A plan, not part of the first round: live mode with a mock server.**

- A "Mock backend" switch in Storybook's toolbar.
- It connects to a local Python mock server (a demo home) that runs the real driver code with `mock.py`, on the real API v1 and event stream.
- So the UI can be tried through the protocol code, with delays, lost connections and faulty firmware too.
- Later the same can be the backend of the e2e and the demo mode.

## Public API v1 (sketch)

The API can be reached on the central's web UI. It uses the same model and the same permissions as our own UI, so an outside mobile app or controller sees and does exactly as much as its user.

| Operation | Endpoint | Body / answer |
| --- | --- | --- |
| Devices, channels, capabilities, state | `GET /api/v1/devices` | a list, with the address fields |
| One device | `GET /api/v1/devices/d-123` | channels + capabilities + state |
| Catalog | `GET /api/v1/capabilities` | `catalog.json` |
| Command | `POST /api/v1/devices/d-123/2/switch` | `{"on": true}` → `200 {state}` or an error code |
| Action | `POST /api/v1/devices/d-9/1/media/launch` | `{"app": "youtube"}` |
| Live value | `POST /api/v1/devices/d-7/1/light/live` | `{"color": "#ff8800"}` → `202` |
| Event stream | `GET /api/v1/events` (WebSocket) | `{type: "state", address, state, ts}`, `online`, `added`, `removed` |
| Rooms, scenes | `GET /api/v1/rooms`, `POST /api/v1/scenes/s-4/run` | later |

**Access:**

- **A personal token** (0.25.0, `Authorization: Bearer gh_…`), which the user creates and withdraws in the settings. We store it only as a hash; its rights are the user's or narrower (read only, only some rooms).
- **OAuth later**, for outside applications.
- **A protected device** (e.g. the PC's plug) can't be switched through the API either.

**Description and versions:**

- **OpenAPI description:** `GET /api/v1/openapi.json`, from which an outside developer can generate a client.
- **v1 can only grow** (a new field, a new endpoint). What would break goes into v2, and v1 lives on for one MAJOR version. As in ESPHome, old fields stay, marked deprecated.

**What happens to the present `/api/devices` endpoints:** our own UI moves over to v1 gradually. The old ones stay until nobody calls them.

## Bridges to other systems

A bridge is a driver among the others. It talks to another system's public API and does not use its code. The first is the **Home Assistant bridge**: in a house that already has HA, the devices registered there can be used with us at once.

**HA → Perecix Home (import):**

1. **Connecting** to HA's WebSocket API with a long-lived token. The user creates the token on HA's UI, and it stays on the controller.
2. **Asking for:** the device registry, the entity registry, the states. Then subscribing to the `state_changed` events.
3. **Mapping:**
   - HA device → our device;
   - HA domain → capability (`light` with colour modes, `switch`, `climate`, `cover`, `media_player`, `sensor` + `device_class`);
   - `number` / `select` / `text` / `binary_sensor` → the fallback types.
4. **Building the channels back**, in this order:
   1. exactly, from HA's sub-devices (e.g. Shelly);
   2. the endings of names (`_0`/`_1`, `l1`/`l2`) as a suggestion;
   3. the user can correct it by dragging on the import UI.
5. **Command:** `call_service` (`light.turn_on` etc.). The live way goes the same way, the newest value wins.
6. **Identification:** we bind to the inner id of HA's entity registry, not to `entity_id`, because that changes on renaming.

**Moving over gradually:**

- The address is ours (`d-123/2/switch`), so a device's backend can be switched from the HA bridge to a native driver.
- The name, the room, the automations, the permissions and the history stay.
- Matching the capabilities, the driver offers the move ("We have our own driver for this device").

**Limits:** HA has to run as long as the bridge is used. It adds one more hop, which has to be measured on the live way.

**Perecix Home → another system (later):** MQTT discovery (understood by HA, openHAB and many other systems), HomeKit and Matter bridges. All of them map from the capability catalog, so no bridge has to be written device by device.

## Diagnostics, quality level, testing

Every driver has a diagnostics package, a quality level and a mock. The quality level is visible on the UI too, so a driver written blind does not look as certain as one tried on a real device.

**Diagnostics** (`diagnostics.py`, can be downloaded from the controller's full view):

- model, firmware, connection, the last errors with the shared codes;
- raw state (DPs, bytes), the active `quirks`;
- without secrets: a shared masking function replaces keys, tokens and certificates.

This becomes the attachment of a bug report, and possibly a new `fixtures` sample too.

The end of the controller's log (without secrets) can be reached remotely too, from the controller's full view. After 0.14.0 this was missing when we looked for a fault with the Mac's LED strip.

**Quality level** (our own, from the idea of HA's quality scale, simplified):

| Level | Condition |
| --- | --- |
| `draft` | The protocol is from a description, the mock tests are green, it has not run on a real device yet. Marked "experimental" on the UI. |
| `bronze` | The basic capability works on a real device, there is a `NOTES.md` and real `fixtures`. |
| `silver` | It recovers by itself after a lost connection, every error code is covered, there are diagnostics, there is no manual step on the controller. |
| `gold` | Discovery, a full pairing flow, live control where it makes sense, and every known model in the table. |

**Testing without a device**:

- every driver's own `mock.py` (built on the shared mock base, TCP, UDP, BLE, mDNS), which plays back the answers in `fixtures`;
- a general test runs on every driver:
  - the manifest and the model table are valid by the schema;
  - every capability is from the catalog;
  - every text is there in `strings`;
  - the diagnostics leak no secret;
  - the central ships the folder's `.py` and `.json` files to the controllers by itself (`pairing.driver_files`, not a hand-kept list since 0.51.0);
  - the controller loads the folders not wired in by hand by itself (`drivers/_core/registry.py`, 0.56.0): the kind of device comes from the model table, the device can be added at "add by address" (the first pairing step gets `{"address", "ip"}`), and simulated it runs with its own `mock.py`. A driver that fails to load is left out by the controller and logged;
- real answers recorded in the competitors' tests as samples (data, not code).

**Decision: every driver gets a mock** (`mock.py`), there is no separate `simulated` driver.

- **How it works:**
  - a `MockConnection` takes the place of `Connection`;
  - behind it an in-memory device model, which encodes and decodes with the driver's own `protocol.py` and answers with the answers in `fixtures`;
  - the driver's code stays the same.
- **One shape for every driver** (`drivers/_core/mock.py`, `parts()`): the editor, the Check, the controller's simulated devices and the general test all run it the same way.
  - Exactly one `MockDevice` subclass: the device in memory. Without arguments a believable device; `for_record(record)` gives the model of the stored simulated device (e.g. a Shelly's app, a Cast's class), `record_fields()` what the pairing would have stored (e.g. Hue's application key).
  - At most one mock connection, `Mock<the real connection's name>` (e.g. `MockShellyConnection` instead of `ShellyConnection`), with `(target, device)` parameters: `target` is what the driver's `connection_factory` gets (a record, an address or an ip). It has every method of the real connection with the same parameters; the general test checks this. If the driver only calls `request()`, it needs none of its own: the plain `MockConnection` serves it.
  - The mock connection starts no thread, and does not call `notify()` from `connect()` (the driver holds its lock there). In the browser (Pyodide) there are neither threads nor sockets.
  - For the tests of the real network code (`connection.py`), `mock.py` can have a server too (HTTP, HTTPS, TLS) around the same `MockDevice`, as a shell; it loads its network modules only when it is created.
  - For a cloud driver `MockDevice` imitates the cloud's API (with the real endpoints' answers), together with the faults typical of a cloud: an expired or withdrawn token, quota and rate limits, an outage of the cloud, a state arriving late. For one-way transmission (IR) the mock records what the driver sent, but reports no state back.
- **What it is good for:**
  - development and e2e without a device;
  - replacing the present simulated lamps and plugs (they become instances of the Tuya and Triones mocks);
  - a demo mode ("demo home").
- **Faults that can be set:** delay, lost connection, faulty firmware by the `quirks`, assumed state.
- **Rule:** no driver without a mock, not even at `draft` level. The general driver test starts every driver on its own mock (`tests/test_driver_rules.py`), and the mock step of the editor's Check is green on every driver of the repository.

## DONE list: when a device is done (2026-12-03)

A device (driver) is **DONE** when every one of the points below holds. What is left out has to be marked as missing in the
feature list (`docs/devices-and-features.md`); there is no "almost done".

**Trying it on a real device is not a condition but a status.** Many devices are not at hand, so DONE does not wait for it. It is
shown separately (see "Statuses" below), so it can always be seen what is proven live and what only simulated.

### 1. Survey

- [ ] Home Assistant's feature set for the device looked through (documentation and code, only as protocol knowledge).
- [ ] Comparison with the others (the maker's description → the competitors' code → the issues) in the driver's `NOTES.md`,
  with the decisions and the known faults (quirks).
- [ ] The rows of the feature list with ids in `docs/devices-and-features.md`; every feature of HA is in it
  (more where it makes sense), our own ideas separately.

### 2. Driver

- [ ] The standard folder: `protocol.py`, `connection.py`, `driver.py`, `mock.py`, `diagnostics.py`, `__main__.py`,
  `manifest.json`, `models.json`, `strings.hu.json`, `fixtures/`, `NOTES.md`.
- [ ] Every capability from the catalog (`drivers/_core/catalog.json`); what is missing goes into the catalog (which can only
  grow), and values are not checked by hand.
- [ ] The shared wording: the same thing by the same name as in the other drivers (e.g. the button events
  `single_push`, `double_push`, `triple_push`, `long_push`), so that the labels of the UI and the automations fit.
- [ ] Errors with the shared error codes; it recovers by itself after a lost connection.
- [ ] Diagnostics without secrets.
- [ ] The manifest: discovery, pairing steps, `difficulty`, platforms, `requirements` (every dependency comes with the
  installer or the automatic update, there is no manual step on the controller), an honest `quality` level.
- [ ] Its own unit test (`tests/test_<id>_driver.py`) and the general driver test are green.
- [ ] For a camera the speaker gets sound in the format of the camera's own sound (codec, sampling, packet length), the
  talker logs the chosen format and the camera's confirmation, and a unit test checks its packets
  (`docs/dev/driver-reference.md`, "A camera's speaker"). The real try is successful only if somebody at the camera
  heard it.

### 3. User interface (in English and Hungarian)

- [ ] Every feature can be seen and set on the UI: the main ones on the card, all of them in the full view
  (settings, diagnostics too). It is not enough if it is only in the driver or the test.
- [ ] It can be added from the add window (discovery or address), with its own kind of device and icon.
- [ ] Its states can be told apart: unreachable, off, working (for a sensor the fresh report).
- [ ] Every user-facing text is there in English (manifest, models.json) and in Hungarian (`strings.hu.json`): names,
  labels, values to choose from, events, errors, pairing texts.

### 4. Automations and API

- [ ] Every readable state can be an automation condition (what is a trigger or a condition in HA).
- [ ] Every event (button) can start an automation, with a label on the UI.
- [ ] Every settable feature can be an automation action (what is a service call in HA), except what a safety rule
  forbids (e.g. MAMAROO-B1); this has to be explained in the feature list.
- [ ] It can be read and set on API v1 (`/api/v1/devices`), by the catalog.
- [ ] Every feature has an AI level (2026-12-11): the catalog's default fits it, or the `"ai"` option in models.json
  overrides it with a reason (e.g. it moves a baby: forbidden; turning off a safety device: forbidden; opening an
  entry point or a sensitive reading, e.g. presence, a door: ask first). See `docs/dev/driver-reference.md`.

### 5. Simulation and e2e

- [ ] Every model and mode a feature needs can be added as a simulated model ("add a simulated device"), and every
  feature works on it in the UI.
- [ ] What happens from outside in reality (a button press, a key taken away, a new IP address) can be triggered from the
  "Simulation" part of the simulated device.
- [ ] **Every model** in `models.json` has an e2e smoke test (`tests/e2e_smoke.py`): added from the UI as a simulated
  device (not loaded beforehand), with one check per feature.

### 6. Dev Tool (the developers' web UI)

- [ ] The driver appears in the Dev Tool's live preview (`#/local`), loads in the browser's Python (Pyodide), and every
  feature can be tried on its mock in the playground.
- [ ] The steps of the editor's "Check" are green for it (`devtool/python/check.py`; `tests/test_devtool.py` runs it on the
  repository's drivers too).
- [ ] The libraries of the real connection (e.g. `bleak`) are loaded only when used, so it does not get stuck in the browser.
- [ ] **Per model** at least one Dev Tool e2e test in the full (long) e2e: the driver's folder opens on the
  Dev Tool's web UI (`#/local/<id>`), loads in the browser's Python, and on every model in `models.json`
  at least one feature works on the mock in the playground.

### 7. Shipping and documentation

- [ ] The controller gets it (the driver folder goes by itself; every other file is in `pairing.APP_FILES`), its dependencies are
  in the runtime package (`devtool/python/build_runtime.py`).
- [ ] `VERSION` and `CHANGELOG.md` at the commit; the feature list and `NOTES.md` are up to date.

### Statuses (not conditions)

| Status | Where | What it means |
| --- | --- | --- |
| Tried on a real device | feature list, per row: "on a real device: yes (date, model, firmware) / not yet" | the feature worked from the UI on a real controller, with a real device |
| Quality level | `manifest.json` `quality` | `draft` → `gold` (above); from `bronze` on it needs a real device, so a DONE device can be `draft` too |
| Real fixture | `fixtures/` | whether the sample answers are from a real device (`NOTES.md` says so) |

## The steps of moving over, and versions

The move is made in six steps, each of which can be released separately, 10–11 hours of running time in all. After every step:

- the full test suite and the e2e run;
- a MINOR version rise follows (by the 0.x rule, because the central–controller protocol grows);
- the devices at home work all the way.

The `update_offer` / `update_chunk_request` / `update_chunk` messages are not touched.

1. **Starting point:** 0.12.2 committed (63b0013).
2. **Base layer** (about 2 hours), 0.13.0.
   - `drivers/_core`: catalog, address, channel, error codes, JSON schemas, general driver test, shared mock base.
   - A translation layer over the present devices, so the behaviour is unchanged.
3. **Rewriting Triones as the reference** (about 1.5 hours), 0.14.0.
   - This decides whether the standard is good. If not, it is fixed here.
4. **Tuya, with a model table** (about 2 hours), 0.15.0.
5. **Android TV** (about 1.5 hours), 0.16.0.
   - Here the shared discovery service replaces its own mDNS loop.
6. **UI from the capability model + read-only API v1** (about 3 hours), 0.17.0.
   - The three UI layers, the registry by capability type, Storybook with the static driver stories.
   - `GET /api/v1/devices`, `/capabilities`, `/events`.

**What step 3 (Triones, 0.14.0) taught:**

- The standard proved good: protocol, connection, capability layer, mock and data files are separate, and the mock tests run the real driver code.
- `__main__.py` (a tool for trying it) was added to the folder structure.
- **Introducing the driver host (DriverHost) was left out of the plan.** Until it is there, the controller works through the old functions passed on by the package, and the driver itself calls the catalog check. A separate step comes after step 5 (Android TV): the host, and the controller moves over to all three drivers at once.

**What step 4 (Tuya, 0.15.0) taught:**

- The model table chooses by the product key, the last row (`*`) catches every other product. For a plug without a meter the driver leaves out `power_meter` at run time.
- **Open: Tuya 3.1 and getting the key from the cloud still go through the outside `tinytuya` package.** 3.2–3.5 are spoken by our own code (0.60.0; 3.4/3.5 have not run on a real device yet, and on an unreadable answer it switches to tinytuya).
- Beside the shared error codes the driver's own reason stays in the `reason` field (e.g. `bad_key` → `auth_failed`).

**What step 5 (Android TV, 0.16.0) taught:**

- The TV is one `media` capability. Turning on is a toggle button: the driver sends it only if the requested state differs, and if the remote connection is not alive it wakes the TV over Cast. The volume can be set live. Pairing is two declarative steps: `confirm_device` and `code`.
- The TV remote's UI is in the manifest as an extra (`android-tv-remote`).
- **The shared discovery service moves into the driver host's step**, because that connects the discovery with the drivers' `discover`. In 0.16.0 the TV still uses its own mDNS loop.

**The state of step 6 (UI and API v1, 0.17.0):**

- **Done:**
  - the read-only API v1 (`/api/v1`, `/api/v1/devices`, `/api/v1/devices/<id>`, `/api/v1/capabilities`);
  - the three UI layers in the `shared/ui/src/capabilities` folder (the browser reads the catalog from `catalog.json` too);
  - two Storybook stories: "Drivers / Gallery" and "Capabilities / Catalogue".
- **The simulated devices'** id in v1 is `<controller>--<id>`, because it repeats by controller. The real `d-…` ids are unchanged.
- **Different from the plan:** the driver stories are in a single automatic gallery (every driver, model, size and state, with a driver selector), not separate stories generated by an indexer of our own. The starting state is a sample generated from the catalog, not `fixtures`.
- **Not live yet:** the application's present widgets stayed. The move to the capability components comes together with the driver host and the writing API. The `/api/v1/events` event stream too.

**The state of the driver host, the writing API and our own Tuya protocol (0.18.0–0.23.0):**

| | LED (Triones) | TV (Android TV) | Plug (Tuya) |
| --- | --- | --- | --- |
| Commands through the host | 0.18.0 | 0.19.0 | 0.20.0 |
| Discovery (shared service) | 0.23.0, BLE | 0.23.0, mDNS | 0.23.0, UDP |
| Reading the state back through the driver | 0.23.0 | the remote connection reports it | 0.23.0 |
| Pairing, adding | 0.24.0 (`pair_step`) | 0.24.0 (`pair_step`) | 0.24.0 (`pair_step`) |
| UI: capability components | 0.24.0 | still its own package (the remote moves to the place for extras) | 0.24.0 |

- **Writing API (0.22.0):** `POST /api/v1/devices/<id>/<channel>/<capability>` (`set` or `action`) and `…/live`. The capability command is translated to today's command form, and goes through the same checks as the web UI's own commands. `/api/v1/events` is a Server-Sent Events stream.
- **Our own Tuya protocol (0.21.0):** 3.2/3.3 devices speak over our own `LocalLink`, checked on a real test plug. 3.1/3.4/3.5 and getting the key from the cloud still go through tinytuya.
- **Left:** moving the TV over to the capability components (the remote and the app tiles as extras), moving the simulated devices over (together with the e2e), the 3.1/3.4/3.5 Tuya protocol and getting the key from the cloud with our own code.

**Not part of this round:** the writing API (token, OAuth), Storybook's live mode with the mock server, the HA bridge, profiles, the UI of devices with several channels. These build on the base, by a separate decision.

## Conformity check (0.29.0, 2026-11-26)

Most of the plan has been carried out and works live: the shared core, the four standard drivers, the driver host, the shared discovery, validation by the catalog, the uniform UI and API v1 with tokens. The biggest difference is that the controller's device handling (`real_devices.py`) still uses a single-channel device form: so the two-channel Shelly can't be connected yet, and there is no name, room or right per channel.

✔ there · ◐ partly · ✘ not yet

| Chapter | Requirement | State | Note |
| --- | --- | --- | --- |
| Principles | Our own drivers, comparison with competitors (`NOTES.md`) | ✔ | For all four drivers. Tuya 3.1/3.4/3.5 and getting the key from the cloud still go through tinytuya. |
| Principles | The model is data, the protocol is code | ✔ | `models.json` gives every capability and mapping. 0.44.0: `quirks` with a firmware range work in the code too (`drivers/_core/quirks.py`, `driver.quirk(...)`), the diagnostics list the active ones. |
| Data model | Device → channel → capability, structured address | ◐ | There in the core, the API and the UI. The controller's device handling is still single-channel. |
| Data model | Name, room, permission on the channel; a channel on its own tile | ✔ | 0.39–0.41: channel name, tags (free words instead of a room) and rights on channels and tags; scene, automation, API by tag. 0.46.0: channels on their own tiles. |
| Data model | Our own, stable device id | ✔ | The simulated devices have the form `<controller>--<id>` in v1. |
| Catalog | Types, fallbacks, access, category, device class, colour modes, assumed state | ✔ | |
| Catalog | Can only grow | ✔ | 0.44.0: a test compares it with the `tests/fixtures/catalog_baseline.json` snapshot (nothing may disappear, a type or a unit may not change). |
| Driver | Uniform folder structure, shared error codes | ✔ | Triones, Tuya, Android TV, Shelly. The tests are named `tests/test_<id>_driver.py`, not under `tests/drivers/`. |
| Discovery | A shared service by the manifest | ✔ | mDNS, BLE, UDP. No DHCP, SSDP, Zigbee yet (they were not needed). |
| Pairing | Declarative steps (`pair_step`) | ◐ | There in the drivers. The UI still uses its own pairing dialogs, not a shared flow drawn from the manifest (`choose_channels` is not on the UI either). |
| Secrets | Keys on the controller, diagnostics and log masked | ✔ | |
| C3/C4 | DriverHost, Catalog, Driver/Connection | ◐ | There. The live writer is still in `real_devices.py`, not in the host. |
| Commands | In one place, by the catalog | ✔ | Since 0.29.0 the central and the controller use the same. |
| UI | Three layers, extras, uniform view | ✔ | The simulated weather station and infrared TV still have views of their own. |
| UI | Registry by capability type, icon from the device class | ✔ | 0.42.0: the view comes from the main capabilities (`capabilityKey`: lamp, TV, relays, switch, sensors), the label from the driver's own name, the switch's icon from the device class (plug or switch). |
| UI | Storybook: gallery; interaction, accessibility and screenshot tests | ◐ | The gallery is there, the test add-ons are not turned on. |
| API v1 | Reading, command, live value, event stream, personal token | ✔ | The event stream is Server-Sent Events, not WebSocket. |
| API v1 | Rooms, scenes, a token by room, OAuth, OpenAPI description | ✘ | |
| Bridges | Home Assistant bridge, MQTT | ✘ | It was not part of this round. |
| Diagnostics | Diagnostics per driver; downloadable from the UI | ✔ | 0.31.0: can be downloaded on the Settings tab, without the key. |
| Quality level | `quality` in the manifest; "experimental" mark on the UI | ✔ | 0.30.0: an "Experimental" mark in the full view of a device with a `draft` driver. |
| Testing | A mock for every driver, a general driver test | ✔ | 0.44.0: on every driver the general test checks the name, the error texts (known codes only, `unreachable` is required) and that the diagnostics give out no secret. |
| Testing | The mocks replace the simulated devices | ✔ | 0.34.0: the admin can add any driver's mock. 0.36.0: the old simulation (mock lamps and switches, mock cloud, simulated weather station and infrared TV, generated history) is gone; the simulated controllers start with the drivers' mocks, and the e2e runs on these too. The weather station comes back with a driver of its own. |

**Suggested order for what is missing:**

1. Devices with several channels in the controller (connecting the Shelly, name and room per channel).
2. A shared pairing UI from the manifest's steps.
3. ~~Quality level and diagnostics on the UI~~ (done: 0.30.0, 0.31.0).
