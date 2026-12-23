# Driver reference

[Magyar változat](driver-reference.hu.md)

The formats and interfaces of a driver folder, for looking things up while you follow
[Adding a new device](new-device.md). The code is the final word. The schema checks are in
`drivers/_core/schema.py`, the catalogue is `drivers/_core/catalog.json`, and the base classes are in
`drivers/_core/driver.py`, `model.py` and `mock.py`. The editor's JSON schemas (`devtool/schemas/`) give completion
in VS Code for manifest.json, models.json and strings.hu.json.

## manifest.json

| Key | Required | Value |
|---|---|---|
| `id` | yes | the folder's name: `[a-z][a-z0-9_]{1,31}` |
| `name` | yes | English name, at most 120 characters (its Hungarian: strings.hu.json `title`) |
| `version` | yes | integer ≥ 1 (the driver's own format version; leave it at 1) |
| `transport` | yes | `lan`, `wifi`, `ble`, `zigbee`, `thread`, `zwave`, `cloud`, `bridge`, `serial` (a cable on the controller's port, or a serial-to-network reader at `host:port`) |
| `iot_class` | yes | `local_push`, `local_polling`, `cloud_push`, `cloud_polling`, `assumed` |
| `platforms` | yes | some of `darwin`, `linux`, `win32` |
| `pairing` | yes | steps, some of `confirm_device`, `code`, `credentials`, `press_button`, `choose_channels`, `address` |
| `quality` | yes | `draft`, `bronze`, `silver`, `gold` (see [Quality](#quality-levels)) |
| `requirements` | no | pinned packages, `name==version` (only with the owner's yes; also in `requirements-controller.txt`) |
| `discovery` | no | a list of rules, each with exactly one source (below); empty: added by its address (and its address can be changed in the device settings: `pair_step("confirm_device")` is run at the new one with the device's key, and only a `done` keeps it) |
| `description` | no | English, what it supports (its Hungarian: strings.hu.json `description`) |
| `errors` | no | `{error code: English text for the user}`; the same codes as strings.hu.json `errors` |
| `difficulty` | in practice yes | `{"level": "easy" \| "medium" \| "hard", "note": "English, why"}` (a test requires it) |
| `account` | no | the short name (at most 40 characters) of the account the device needs, e.g. `"TP-Link ID"`; also a device's own account needed only for some commands (e.g. an inverter's installer account for its settings): the driver then adds the device without it and answers `auth_failed` when a command needs it |
| `account_login` | no | `"email"` (default), `"username"` (a device's own account, e.g. a camera's) or `"key"` (a key alone, e.g. a meter's decryption key: one field; the driver gets `{"username": "", "password": "<key>"}` as the account) |
| `address_hint` | no | English, at most 240 characters: what to type as the address when adding by hand (e.g. `/dev/ttyUSB0`, `COM3` or `host:port`); its Hungarian: strings.hu.json `address_hint`. With it (or without `discovery`) the device settings offer "Change address" (the driver's `pair_step("confirm_device")` tries the new one first) |
| `account_help` | no | Next to `account`: `{"text": English (at most 400), "links": [{"label", "url"}]}` (at most 4 https links, e.g. the sign-up page and the app's store pages). The add-device dialog shows it behind "No account yet?" under the account's fields (the settings too while no account is given). Its Hungarian: strings.hu.json `account_help`, the links' labels in `labels` |
| `ui` | no | `{"extras": ["component-id"]}`: a driver-specific UI addition (rare; ask the owner) |

**Discovery sources** (the controller's common discovery runs them and hands each hit to the driver's
`discover(match)`):

| Source | Example |
|---|---|
| `mdns` | `{"mdns": "_androidtvremote2._tcp"}` |
| `ble` | `{"ble": {"local_name": "Triones*"}}` |
| `udp` | `{"udp": {"port": 6667}}` (listens for the device's broadcasts) |
| `udp_scan` | `{"udp_scan": {"port": 7000, "message": "{\"t\":\"scan\"}"}}`, every 30 s; or `{"port": 20002, "query": "driver"}`, where the driver's `scan_query(port)` makes a binary question; optional `"address"`: a multicast group (else the 255.255.255.255 broadcast). The driver's `discover` gets every answer as `{"udp_scan": {"ip", "port", "data"}}` (`data`: the answer's bytes). Two drivers that ask the same question (GoodWe and the Solarman logger of Deye: "WIFIKIT-214028-READ" on 48899) each send it from their own socket and each get every answer: each `discover` keeps only the answers that are its own (by their form) and returns nothing for the others |
| `dhcp` | `{"dhcp": {"mac": "00:03:AC*"}}`: the machines in the controller's neighbour (ARP) table whose MAC address starts so (the network card's maker, as Home Assistant's DHCP matcher), every 60 s; the driver gets `{"dhcp": {"ip", "mac"}}`. Nothing is sent: a machine the controller has not heard of is not found, so it can still be added by its address |
| `ssdp`, `zigbee` | reserved in the schema; ask before relying on them |

**Pairing steps:** `confirm_device` (the driver checks the device answers; the first step gets
`{"address", "ip"}`), `code` (a code shown on the device), `credentials` (a key or password that stays on the
controller), `press_button` (press a button on the device, the driver waits), `choose_channels` (names per channel).
A driver added by address uses `confirm_device`.

**Account** (`"account"`): when the device only lets in its owner's account, the first step answers
`PairStep("error", code="auth_failed")` until an account is given. The add-device dialog then asks for the
account's e-mail (or user name) and password, and the driver receives them in `data["key"]` and later in the
record's `key` as the JSON text `{"username": ..., "password": ...}`. A changed password is replaced in the
device's settings ("Fiók cseréje"). The record keeps the `key` that the `done` step's data gives: a driver that only
needs the account once (to fetch the device's own key from the maker's cloud, e.g. `midea`) returns that key
instead, and never stores the password. "Fiók cseréje" calls `pair_step("confirm_device", {"address", "ip",
"key": <the account JSON>})` again and stores the key its answer gives (the account itself when it gives none).
Tell the two apart in `setup` (e.g. `midea`'s `read_key`).
A maker's cloud that e-mails a code at the first login (e.g. `xiaomi`): the driver answers
`PairStep("error", code="verify_code")`; the dialog (and the device's settings) then shows a "Verification code"
field and sends the code inside the account JSON (`{"username", "password", "code"}`) once; it is never stored.
"Kijelentkezés" (Log out) in the device's settings takes the account from every device of the driver on that
controller with the same user name (their `key` is emptied; the confirmation lists them) and calls the driver's
`forget_account(username, device_ids)` (the user name in lower case): drop the account's login and whatever it told
of those devices (e.g. `xiaomi`'s cloud ids and tokens). The controller calls it too when the account's last device
there is removed. The base class does nothing. When the account is given again on one of them (or a new password),
the controller checks it there and gives it to the others it logged out with it (and to those on it with the old
password) too.
`captcha_needed` and `not_in_account` tell the other two refusals of such a cloud. A refusal may carry a hint for the
user in its data: `{"hint": {"sent_to": "ca****@example.com"}}` (where the code went, at most 80 characters) or
`{"hint": {"captcha": "data:image/...;base64,..."}}` (the captcha's picture); the dialog shows it, and the captcha's
text comes back the same way as the code (`"captcha"` in the account JSON). The driver keeps what the next try needs
(the maker's cookies) itself; the controller checks the hint (`controller/real_common.py` `clean_hint`).
HTTPS to a maker's cloud uses `drivers/_core/tls.public_context()` (certificates checked; on a Mac whose Python has
no certificate list of its own, the Mac's roots), never Python's bare default.

**A camera with more lenses** (e.g. a dual-lens camera): each lens is a `camera` capability on a channel of its
own. The stream gateway, the recordings, the preload and the recording mode go by the camera's key,
`drivers/_core/camera.camera_key(device_id, channel)`: the device's id for channel 1, `"<device id>~<channel>"`
for another. The driver's `stream_source` and `snapshot` take `channel=` for it (a driver without it has one lens).

**A camera's speaker ("Talk")**: the browser sends mu-law at 8 kHz; the driver's talker sends the camera **what it
sends itself**: the same codec, sample rate and packet length, read from the camera's own sound (its codec id, its
flags, an Opus packet's TOC byte), not the browser's format and not what another project sends. A camera may take
the wrong format without an error and stay silent: a Xiaomi CW100 did with 8 kHz, 20 ms Opus and played 16 kHz CELT
in 40 ms packets, as it sends (`drivers/xiaomi/NOTES.md`). So:

- the talker logs, when it opens, the format it chose and whether the camera confirmed the speaker (a missing
  confirmation is a lead: the Xiaomi one was there, in an unexpected byte order);
- the mock sends sound in the real camera's format, and a unit test checks the packets the talker makes (codec,
  length, for Opus the TOC);
- on a real camera, first check the format and the confirmation with silence (no sound); "Talk works" is only
  stated after someone has heard it at the camera (the live video may not carry the camera's own sound back).

**A camera's recordings** are the controller's stream gateway's (`drivers/_core/streams.py`), not the driver's: a
driver only gives the video. A simulated camera (every lens) gets "Demo recordings" in its "Simulation" list by
itself: made-up recordings of the past hours from its mock's own video, to try the timeline and the event list with
(the e2e uses them for a camera with more lenses).

**A camera's events** start its event clips: the driver tells them with `camera_streams.event(key, "motion,person",
at=<when it happened>)`. Events that come late (from the maker's cloud, seconds after) are told with their own time
`at`, and the camera's look-back is made longer once (`camera_streams.set_lookback(key)`): the clip still starts
before the event. If the camera knows a person (an `event` item listing `person`), its `camera` state gives
`recording_trigger` ("any" or "person"): with "person", the gateway records only an event that has `person` in it.
An event clip lasts while the picture moves (the gateway compares the keyframes itself, `drivers/_core/motion.py`):
a driver only tells when an event starts.

**A camera's sound:** a driver's own reader (`{"reader"}`) that has it says `sound = True`; the gateway then sets
its `on_audio(codec, payload, rate)` (codec "PCMA", "PCMU", "OPUS" or "PCM", rate 8000 or 16000) and makes it AAC
beside the picture in the live video (`drivers/_core/audio.py`).

## models.json

```json
{
  "templates": {"plug": [{"channel": 1, "capabilities": [{"type": "switch", "device_class": "outlet"}]}]},
  "models": [
    {"match": {"model": "P1*"}, "name": "Acme P1 smart plug", "uses": "plug"},
    {"match": {"model": "P2"}, "name": "Acme P2 smart plug (energy monitoring)",
     "channels": [{"channel": 1, "capabilities": [
       {"type": "switch", "device_class": "outlet"},
       {"type": "power_meter"},
       {"type": "binary", "category": "config", "label": "LED indicator", "access": ["read", "write"]},
       {"type": "sensor:signal", "category": "diagnostic"}]}],
     "difficulty": {"level": "easy", "note": "Found on the network; one click."},
     "report_interval": 600,
     "quirks": [{"id": "slow_reply", "firmware": "<1.4", "description": "Answers after 3 s."}]}
  ]
}
```

| Model key | Value |
|---|---|
| `match` | an object, not empty: what identifies the model (your driver's `model_for` reads it; plain string values are copied into a simulated device's record) |
| `name` | English, unique, at most 120 characters. The e2e, the status table and `record["product"]` use it |
| `channels` or `uses` | the model's own channels, or a template's name (exactly one of the two) |
| `setup` | English, at most 600 characters: what to do when adding this model (its Hungarian in strings `setup`) |
| `difficulty` | overrides the manifest's for this model |
| `report_interval` | seconds between reports, 10–604800 (default 600): a sensor's tile shows when it is overdue |
| `quirks` | known faults: `{"id", "firmware": "<1.4" or ">=1.2,<1.5", "assumed", "description"}`; the code asks `self.quirk(model, "id", firmware)` |

**A channel:** `{"channel": n, "capabilities": [...], "label": "English label"}`. The numbers start at 1, are unique
and stay stable. The last listed channel also stands for any further channel the device reports (a strip whose
length the device tells). A hub whose parts vary (a data logger with one or more inverters, a battery or not) lists one channel per kind of part; the driver leaves out the channels of the parts the device lacks, repeats the last one for each further part (numbers after it), and labels those with a template whose Hungarian is in strings `labels` (e.g. `"Input {n}"` → `"Bemenet {n}"`; see `drivers/fronius/driver.py` `_layout`). Its commands find the spec by the same layout. The `label` is the driver's own word for the channel (a machine id such as `switch:0` is fine too). A
channel's heading in the full view is its `name` (the user's, the record's `channel_names`, else the driver's);
else its label when that is one of the driver's own words (in strings `labels` or `channels`, e.g. a meter's
"Gas meter" → "Gázóra"); else "N. csatorna". The tile's rows show the `name` only, so a driver with readable
labels gives them as names too: `name=names.get(str(index)) or (label if index != 1 else None)`. Leave channel 1
without a name of its own: the tile shows the channel 1 name in place of the device's name.

**A capability entry:** `type` (from the catalogue), and optionally `instance` (2, 3… for a second one of the same
type on a channel), `device_class`, `category` (`main` on the tile; `config` for settings, `diagnostic` for
diagnostics, both shown in the full view), `assumed` (the device cannot report this state), and `driver` (your own
mapping, e.g. a data point number; the central never sees it). Every other key is an **option** of the
capability (below), except three a driver may use to make a capability per device from the device's own map
(`tuya`: the DP map the Tuya cloud gives with a key): `needs` (the properties it must have, else it is left out),
`spec_options` (an option made of the device's own values, e.g. `{"modes": "mode"}`: the modes its words mean) and
`spec_range` (a number's range and step from the device's spec).

## The capability catalogue

`drivers/_core/catalog.json` is the only source of capabilities. `*` marks a writable property. Options are given
in the capability entry in models.json.

| Type | Device classes | Properties | Actions | Options |
|---|---|---|---|---|
| `switch` | outlet, light, fan, heater, generic | on* | | |
| `light` | | on*, brightness*, color_mode, white*, color*, color_temp*, effect*, effect_speed*, background_color* | | color_modes, effects, background |
| `media` | tv, speaker, receiver, display, group, generic | on*, volume*, muted*, app, source, playback, title, artist, album, image, position, duration | key, launch, play, pause, stop, next, previous, seek, play_media, press, text, open, channel | apps, keys, supported |
| `power_meter` | | power, energy, voltage, current, power_factor, frequency, returned_energy, apparent_power | | |
| `climate` | | on*, mode*, target_temperature*, current_temperature, fan_mode*, swing_mode*, swing_horizontal_mode*, preset_mode*, display_light*, quiet*, fresh_air*, xfan*, ionizer* | | modes, fan_modes, min, max, step, swing_modes, swing_horizontal_modes, preset_modes |
| `cover` | shutter, blind, curtain, garage, gate | position*, state, tilt* | open, close, stop | |
| `event` | | event, count, at | | events, label |
| `sensor:<class>` | | value | | |
| `appliance` | washer, dryer, dishwasher, oven, generic | state, program, remaining | start, pause | |
| `vacuum` | | activity, fan_speed*, mode*, error | start, pause, stop, return_home, clean_spot, locate | fan_speeds, modes, supported, note |
| `camera` | camera, doorbell, generic | on*, state, privacy*, motion_detection*, recording*, last_event_at, rotation*, mirror*, preload* | snapshot, snapshot_at, record, refresh, wake, sleep, save_clips | supported, streams, mode, events, note |
| `ptz` | | preset, pan, tilt, zoom, patrol*, tracking* | move, stop, home, goto_preset, save_preset, delete_preset, calibrate | supported, presets, preset_titles, steps (one arrow's relative step: `{"pan", "tilt"}`, 0–1) |
| `swing` | | on*, moving*, pattern*, speed*, sound*, track*, volume*, timer*, stopping, auto_off | | patterns, tracks |
| `binary` | | value (bool) | | generic options |
| `number` | | value (number) | | generic options |
| `enum` | | value | | generic options, values, titles |
| `text` | | value (text) | | generic options |
| `button` | | | press | generic options, confirm, installer |

**Sensor classes** (`sensor:<class>`, read only): temperature, humidity, pressure, illuminance, co2, wind_speed,
wind_direction, rainfall, wind_gust, precipitation, irradiance, uv_index, soil_moisture, pm25, pm10,
lightning_distance, lightning_count, leak, battery_low, battery, signal, motion, occupancy, contact, smoke, voltage, uptime,
percent, gas, gas_concentration, valve_position. Each has its own type and unit in the catalogue.

**AI levels.** Each capability in the catalogue has an `"ai"` entry: what an AI (a user's own AI, through an AI
token) may do with it by default — `read`, `write`, where it differs `off` (switching off, stopping, closing), and for a camera `picture` (its picture),
each `allow`, `confirm` (the user approves it in Perecix Home) or `deny`, with a `reason` word; per device class under
`classes`. A driver overrides it for a capability with the option `"ai"` in models.json when its device is special,
e.g. a gas valve: `"ai": {"write": "deny", "off": "allow", "reason": "safety"}` (closing is fine, opening is not). An
admin sets it per device later (`server/ai_policy.py`); the central enforces it.

**Generic options** (`binary`, `number`, `enum`, `text`, `button`): `label` (English, at most 80 characters; its
Hungarian in strings `labels`), `access` (`["read"]` by default; `["read", "write"]` makes it settable), `min`,
`max`, `step`, `unit` (a number), `live` (sent while a slider is dragged), `tile` (true: shown on the tile even in
the config category), `values` and `titles` (an enum's values and their English titles; a title's Hungarian is in strings
`labels`, by its English text, an untitled value's in `values`), `confirm` (a button asks before pressing, e.g. a restart; a press reaches `execute` as `{"action": "press", "args": {}}`,
and the capability's `driver` part, e.g. `{"action": "sync_clock"}`, tells the driver which button it was), `installer` (an installer's setting: a grid protection limit, a battery's
charging voltages, a board reset. Everyone sees it, in its own "Installer's settings" panel at the end of the full view
with a warning; only an admin may change it, after a question with the new value; the server refuses it from anyone
else, by hand, in an automation or a scene), `time` (a `text` that is a time of day, `HH:MM`: a time field in the UI, and
the catalogue refuses any other form), `group` (the panel of the full view the setting or button is shown in, e.g. "Motion
detection": a device with many settings shows them in a few named panels, a reading in a panel is a row of it while
it has a value; its Hungarian in strings `labels`). A `button` may say whether it can be pressed now (state `available`,
e.g. a memory card's format with no card: greyed). These are how most device settings are
modelled: LED on/off, child lock, power-on state, countdown, sound volume.

**Pan and tilt** (`ptz`): its `supported` says what the camera does: `relative`, `continuous`, `absolute` (the
move modes), `pan` (it turns left and right), `tilt` (up and down), `zoom`, `presets`, `home`. A camera that only pans
lists `pan` without `tilt` (only those arrows are shown); one that lists neither turns both ways. Beside a `camera` on
the same channel the arrows are on its full picture and the presets under it.

**Events** (a button on the device): `{"type": "event", "events": ["single_push", "double_push", "long_push"],
"label": "Button"}`. Reuse the common event names (`single_push`, `double_push`, `triple_push`, `long_push`,
`rotate_left`, `rotate_right`…). Automations can start on them.

## strings.hu.json

| Key | Value |
|---|---|
| `name` | required: the device kind in Hungarian (e.g. `"Aljzat"`) |
| `title`, `description` | the manifest's `name` and `description` in Hungarian |
| `models` | `{English model name: Hungarian name}` |
| `labels` | `{English label: Hungarian}`: channel labels, capability labels, the difficulty notes, texts the code makes, enum titles (`"Medium": "Közepes"`); `{n}` is a placeholder (`"Outlet {n}": "Aljzat {n}"`) |
| `values` | `{value: Hungarian}`: enum values without a title (a title wins over it), events, effects |
| `errors` | required, with `unreachable`: `{error code: Hungarian}`, the same codes as the manifest's `errors` |
| `pairing` | `{pairing step: Hungarian instruction}` |
| `setup` | `{English model name: Hungarian setup text}` |
| `account` | the maker's account in Hungarian (e.g. `"TP-Link-fiók"`) |
| `effects`, `apps` | older, still read: like `values` |

## The driver's Python interface

**`Driver`** (`drivers/_core/driver.py`): set `FOLDER = os.path.dirname(os.path.abspath(__file__))`. The base
class loads and checks the manifest and models (`self.manifest`, `self.models`, `self.id`).

| Method | Must | What |
|---|---|---|
| `setup(device)` | yes | the connection for a stored device record (keep one per device id) |
| `read_state(device)` | yes | → `DeviceModel`; the controller calls it about every 5 s; on failure `online=False, problem=<code>` |
| `execute(device, address, command)` | yes | `{"set": {...}}` or `{"action": name, "args": {...}}` → the new values; with `"remember": {name: value}` the controller keeps the driver's own settings of the device (below). An action argument the catalogue marks `"optional"` (one added later, e.g. `media.play_media`'s `image`) may be left out by the caller; the driver still finds it in `args`, empty (`""` for a text) |
| `live_write(device, address, value)` | no | a `live` property's value at once, no answer awaited |
| `prepare(device)` | no | the user is about to control it: open a slow link now |
| `discover(match)` | no | a discovery hit → a candidate for the add-device list, or None |
| `pair_step(step, data)` | yes for adding | → `PairStep("next", step=..., data=...)`, `PairStep("done", data={"model", "key", ...})` or `PairStep("error", code=...)` |
| `forget(device_id)` | no | drop the device's link (default closes `self._links[device_id]`) |
| `diagnostics(device)` | yes | a dict without secrets |
| `snapshot`, `event_pictures`, `event_picture` | cameras | a picture, and the kept event pictures |
| `stream_source(device, channel=1)` | cameras with video | where the stream gateway reads it: `{"url", "username", "password"}` (RTSP), or `{"reader": make(on_frame)}` and `{"talker": make()}` for a driver's own protocol (see `drivers/_core/streams.py`) |
| `quirk(model, id, firmware)` | helper | whether a models.json quirk holds |

The constructor takes `connection_factory` (the tests and the simulator pass the mock link through it). Keep that
parameter: `registry.load(driver_id, connection_factory=..., log=...)` calls it.

**`Connection`**: `connect()`, `close()` (safe twice), `available` (a property), `on_change(callback)`,
`notify(state)`, plus your own methods (usually `request(message)`).

**The device record** (`device` above), as the controller stores it: `id` (`d-` + 12 hex digits), `name`,
`driver`, `address` (what the user typed or what discovery found), `ip`, `key` (the secret, or `""`), `product`
(the models.json model name), `kind`, `protected`, `extra`, and `channel_names` when the user named channels.
For a contributed driver (any `drivers/<id>/` not wired by hand) only `key`, `address`, `ip` and `product` come
from adding: `extra` stays empty, so what the driver must remember (a unit id, a protocol version) goes into `key`,
which may be at most 200 characters. An address is at most 128 characters: a letter or digit, then letters, digits
and `_ . : [ ] -` (`registry.ADDRESS`; no `#`, `/` or space), or a Modbus link's address (`registry.MODBUS_ADDRESS`:
`modbus://host:port`, `rtu://host:port` or `serial:/dev/<port>`, with `?unit=` and `?baud=`; `drivers/_core/modbus.py`
is the shared link for those, Modbus TCP, RTU over TCP and a serial port without any package), so a host with a port fits, but anything more (a
logger's serial number, a unit id) goes into `key`, or is asked as an optional field through the manifest's
`account` with `account_login: "key"`. A device added by its address gets the model the `done` step names; a found
one too when that is a model of its models.json (its pairing reads what the discovery cannot tell, e.g. an
inverter's family), else the `"product"` its `discover()` candidate gives. The record's `kind` is the driver's, from
its first model in models.json (`registry.kind_of`); the UI picks each device's views by its capabilities, so a
driver with different kinds of models (an air conditioner and a dehumidifier) still shows each as it is. A driver
with neither a switch, a light, a climate nor a media capability is of the kind `sensor` (sensors only) or `device`
(a meter, a tracker); both are accepted.

**A driver's own settings of a device** (what the device itself does not know, e.g. a battery's nominal voltage for
its cycle count): `execute` answers `{"value": ..., "remember": {"battery_nominal_voltage": 51.2}}`, and the controller
keeps them in the record (at most 16, each a short lower-case name with a number, a truth value or a text of at most
200 characters) and gives them in every record after, a restart too; they never replace the record's own fields. Such
a setting is a capability whose `driver` part says `"store"` (see `drivers/deye`).

**A models.json made from tables:** a driver with hundreds of registers may keep one table of them in Python and make
models.json from it (`drivers/deye/registers.py` and `models_build.py`, `python -m drivers.deye models`); a shipped
capability keeps its instance (found again by its channel, type and `driver` part), and a test checks the file is up
to date.

**A Bluetooth device far from the controller:** an ESPHome Bluetooth proxy (`drivers/esphome_proxy`) reaches it.
`drivers/_core/ble_proxy.py` keeps every connected proxy: `route(address)` names the one that heard the address
lately (or None), and `ProxyBleClient(link, address)` has the calls of bleak's BleakClient a driver uses (connect,
services, write_gatt_char, start_notify, stop_notify, disconnect). A Bluetooth driver asks `route` first and connects
through the proxy when it gives one (see `drivers/triones/connection.py`); what the proxies hear joins the shared
discovery by itself.

**`DeviceModel`** (`drivers/_core/model.py`): `id`, `driver`, `channels` (list of `Channel`), `model`, `firmware`,
`online`, `problem` (an error code), `reported_at` (a sleeping device's last wake, epoch seconds), and `queued`,
`reported`, `reports` for sleeping or cloud devices. **`Channel`**: `index`, `capabilities`, `name`, `room`,
`label`. **`CapabilityInstance`**: `type`, `instance`, `device_class`, `category`, `assumed`, `options`, `state`
(property → value, nothing else).

**`Address`**: `device`, `channel`, `capability`, `instance`, `property`.

**Errors:** `DriverError(code, detail)` (`drivers/_core/errors.py`). The codes are `unreachable`, `auth_failed`,
`not_paired`, `busy`, `unsupported`, `invalid_value`, `timeout`, `protocol_error`, `wrong_key`, and for a maker's
account `verify_code`, `captcha_needed`, `not_in_account`. The UI shows the driver's text
for the code (manifest `errors` in English, strings `errors` in Hungarian). `detail` is for logs only.

**The mock** (`drivers/_core/mock.py`): exactly one `MockDevice` subclass with `respond(request)`, and optionally
`for_record(record)` (classmethod), `record_fields()`, `simulations()`, `simulate(action)`, `pairing_hints()` and
`report(state)` (push a change). At most one mock link, `Mock<RealConnectionName>(target, device)`. `MockConnection(device,
latency=0, offline=False, fail_every=0)` serves a request-only driver and can be made slow, offline or flaky.
A device that **sends by itself** (a meter's telegram every second, a serial line) still fits this: the real
connection runs a reader thread that keeps the latest message, and its `request()` returns it, so the driver only
asks and the plain `MockConnection` serves the mock (no thread in the browser). A key the user gives an encrypted
device is an `account` with `account_login: "key"`; the mock's `pairing_hints()` gives `{"account_password": key}`
for the simulated add dialog, and its `record_fields()` the record's `key` for a simulated device added directly.
`sample_state(item)` gives a plausible state for a capability.

## Quality levels

| Level | Condition |
|---|---|
| `draft` | protocol from the documentation, mock tests green, not run on a real device (the UI marks it experimental) |
| `bronze` | the basic capability works on a real device; NOTES.md and real fixtures exist |
| `silver` | recovers after a lost connection by itself, every error code covered, diagnostics, no manual step on the controller |
| `gold` | discovery, the full pairing, live control where it makes sense, every known model in the table |

## Difficulty

| Level | Meaning | Example |
|---|---|---|
| `easy` | found by itself; one click, a button press or a code on the screen | Shelly, Hue, Android TV |
| `medium` | needs something from the user (a key, an IP address, the maker's account) | Tuya (local key), Ecowitt (IP address) |
| `hard` | technical knowledge, a developer account, pairing traps | a robot vacuum needing a cloud key |
