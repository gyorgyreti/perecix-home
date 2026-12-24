# Google Cast – comparison notes

[Magyar változat](NOTES.hu.md)

## Sources

1. **Maker:** Google gives the sender side of Cast only as an SDK (Android, iOS, Chrome), and does not document the network protocol (CASTV2). Public: the Default Media Receiver (`CC1AD845`) and the messages of the media namespace (`LOAD`, `PLAY`, `PAUSE`, `SEEK`, `MEDIA_STATUS`) in the Web Receiver documentation.
2. **Home Assistant `cast` + `pychromecast`:** the most complete open implementation. A lasting TLS connection to port 8009, `socket_client.py`: length-prefixed protobuf `CastMessage`, `connection`/`heartbeat`/`receiver` namespaces, the media namespace to the running app's `transportId` after a CONNECT. Groups (`Google Cast Group`) are announced by the leading speaker on another port; the `multizone` namespace gives the members. We only read it.
3. **openHAB `chromecast` binding (`api.chromecast` library):** the same in Java; the idea of deciding from the bits of `supportedMediaCommands` what the app now playing allows is from it.
4. **node-castv2 / go-chromecast:** to confirm the frame format and the timing of the heartbeat (PING ~5 s, after about 10–15 s of silence the connection counts as dead).

## Decisions

- **Push, not polling:** the connection stays open, the device sends every change by itself (`RECEIVER_STATUS`, `MEDIA_STATUS`). The driver tells the controller with an `on_update` call, so there is no polling.
- **No pairing, no key:** Cast identifies no sender. Adding it is a short `GET_STATUS`: whether the device answers.
- **An Android TV belongs to its own driver:** if a machine announces `_androidtvremote2._tcp` too, the Cast driver leaves it out (the TV driver uses Cast anyway for the volume and for waking). For later: joining the two.
- **Class** (`models.json`): from the TXT `md` (model) and `ca` (capability bits, bit 1 is video output): `group`, `display` (Nest Hub), `tv` (Chromecast), otherwise `speaker`.
- **"on":** it means that something (an app) runs on it; on a TV and a display also that it is not in standby (`isStandBy: false`, the idle screen is shown). Turning off = stopping the app (if only the idle screen runs, `unsupported`: the TV's own remote puts it into standby); turning on: with paused playback it goes on, on a TV and a display it starts Backdrop (`wake`: it wakes it, and waits only for the receiver's answer, because Backdrop opens no media connection), on a speaker it has no meaning.
- **Position:** the device sends it only at a change; while it plays, the driver moves it on by the time passed since the status.
- **Members of a group** (section C): separate channels with their own volume (`SET_DEVICE_VOLUME`). The group itself divides
  the group's volume among the members in proportion, and signals it in a `multizone` message.
- **Our own sounds** (`chime.py`): a Cast device plays only what it downloads itself, so the controller makes a WAV,
  and serves it over HTTP at the address where the device reaches it (`chime:doorbell|notify|alarm`). If a firewall filters
  incoming connections on the controller's machine, this has to be allowed (the owner decides).

## Quirks

- A group's address travels in the form `ip:port` (the leading speaker's address, with the group's own port).
- A group's `id` comes with hyphens in the TXT; we store it without hyphens, in lower case.
- An app started by another sender (a phone) is seen too; its media needs a CONNECT to the `transportId` in the same way.

## Open questions

- **Made blind (`draft`):** it has not run on a real device yet. To be checked: the `supportedMediaCommands` value of Spotify and YouTube, the change of a group's port after a restart, the Nest Hub's `ca` bits.

## Capability survey (2026-12-09)

Measure: HA's `cast` integration (pychromecast; a media_player per speaker, display, TV and group,
the `cast.show_lovelace_view` service, the options). Our models: speaker, Chromecast (TV), Nest Hub
(display), speaker group. We did not connect a real device; the rows are in the Cast part of `docs/devices-and-features.md`.

| Area (HA) | Models | Ours | Row |
|---|---|---|---|
| zeroconf discovery | all | Yes | CAST-01 |
| play, pause, stop, next, previous, seek | all | Yes | CAST-02 |
| volume, mute; on/off (stopping the app, waking the TV) | all | Yes | CAST-03, 04 |
| what is playing (title, artist, album, picture, position, the app's name) | all | Yes | CAST-05 |
| play_media with a URL | all | Yes | CAST-06 |
| groups, the members' volume (multizone) | group | Yes | CAST-07 |
| a group member shows the group's playback (HA: the member's entity is "playing", with the group's media) | speaker | Yes (2026-12-10, simulated) | CAST-18 |
| app-specific playback (YouTube, Plex, BBC, Supla, Lovelace) | all | No | CAST-11 |
| browsing media, TTS | all | No | CAST-12, 13 |
| `show_lovelace_view` (casting a view) | display, TV | No | CAST-14 |
| options: known addresses, allowed devices | – | No | CAST-15 |
| option: `ignore_cec` (the TV's CEC input signal does not count in the state) | TV | Yes (2026-12-10, simulated) | CAST-17 |
| play_media with metadata (title, picture) | all | Yes (2026-12-10, simulated) | CAST-16 |

Ours beyond HA: our own sounds (doorbell, alarm) from the controller's HTTP (CAST-08), push updates (CAST-10).

### CAST-16…18 (2026-12-10)

Source (only as knowledge): `Chromecast.is_idle` and `ignore_cec` of pychromecast, the `state`, `_media_status`,
`_media_controller` and `multizone_new_media_status` parts of HA's `cast/media_player.py`.

- **CAST-17, HDMI-CEC:** in the receiver's `RECEIVER_STATUS`, `isActiveInput` tells whether the TV now shows the Chromecast's
  input. HA takes a device of the Chromecast (TV) type as off if this is false (the TV is off,
  or on another input), except if its name is on the `ignore_cec` list. The survey's row said that the option
  "does not switch the TV's input"; this was not exact: the option only changes how the state is read. With us
  the TV has a setting ("Ignore the TV's input (HDMI-CEC)"), kept by the controller (`remember`: `ignore_cec`).
  Turning on works as in HA: if the Chromecast is not shown, the controller starts the home screen on it,
  and CEC switches the TV over to it.
- **CAST-18, group member:** HA knows from `MultizoneManager` which groups a speaker is a member of. If the speaker
  itself is not playing, it shows the media of a group of its that is playing, and sends its playback commands to that one's media
  controller. With us the controller's Cast driver can do the same: the group's connection knows the members'
  Cast ids from `MULTIZONE_STATUS` (the address of the speaker's record; the `cast_id` field on a simulated device). The group's news
  reaches its members too (`on_update`), the volume stays the member's own. Condition: the group and the member have to be on the same controller
  (on one network this is usually so). Simulated, the first three simulated speakers are the members of the simulated groups
  (Living room, Kitchen, Bedroom).
- **CAST-16, metadata:** the picture's address goes into the `metadata.images` list of `LOAD`. The new `image` argument of the catalog's `play_media`
  action can be left out ("optional"), so automations saved earlier stay valid.
