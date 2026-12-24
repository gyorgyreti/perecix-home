# Android TV – comparison notes

[Magyar változat](NOTES.hu.md)

## Sources

1. **Maker (Google):** the remote control protocol (v2) is not officially documented. The structure of the Cast protocol is known, Google TVs announce both in their mDNS advertisement.
2. **Home Assistant `androidtv_remote`** (HA builds on the external `androidtvremote2` library). Only an idea, the code was not taken over.
   - The same three steps: discovery with mDNS, pairing with a code on port 6467, then a lasting remote connection on 6466.
   - They start apps with a link too (deep link / `market://launch`).
3. **Our own earlier measurements** on the KIVI TV: power is a toggle button, the volume can be set exactly over Cast, and the standby state is told by Cast.

## Quirks

- **Power is a toggle button.** So the driver sends it only if the state asked for differs from the present one. If the remote connection is not alive, the TV can be woken over Cast: starting an app wakes it.
- **Virtual network adapters swallow mDNS** (192.168.144.1 and 192.168.130.1 on the PC). So the search asks separately on every LAN address.
- **After a typing mistake in the pairing code the connection stays open**, so the code can be typed again.
- **If the TV forgets the certificate** (factory reset), the error is `not_paired`, and it has to be paired again.

## Open questions

- The messages in `fixtures/remote.json` were made in the real format, but their values are made up. They have to be replaced with messages recorded from the KIVI TV.
- Changing the input (HDMI 1–3) and the channel is not out as a capability yet. They are already available as buttons.

## Further parts of the remote control protocol (2026-11-29, by HA's `androidtv_remote` and androidtvremote2)

Protocol knowledge, without copying code. RemoteMessage fields: 1 configure, 2 set_active, 3 error, 8 ping_request,
9 ping_response, 10 key_inject, 20 ime_key_inject, 21 ime_batch_edit, 22 ime_show_request, 30–32 voice, 40 start,
50 set_volume_level, 51 adjust_volume_level, 90 app_link_launch_request.

- **Button, long press:** key_inject {1 key_code, 2 direction}; direction: 1 START_LONG (press), 2 END_LONG
  (release), 3 SHORT. A long press = START_LONG, wait, END_LONG.
- **Text input:** ime_batch_edit {1 ime_counter, 2 field_counter, 3 edit_info [{1 insert = 1, 2 {1 start, 2 end,
  3 value}}]}, start = end = the length of the text. The counters come from the TV's messages: ime_key_inject {1 app_info {1 counter,
  12 app_package}, 2 text_field_status {1 counter_field, 2 value…}} gives the ime_counter and the field_counter;
  ime_show_request {2 text_field_status {1 counter_field}} the field_counter; the ime_batch_edit from the TV as a reserve.
  The current app comes from ime_key_inject's app_package too (the IME feature bit is needed: 4).
- **App / link:** app_link_launch_request {1 app_link}: unchanged with a URL scheme (https://, plex://…), with only a
  package name `market://launch?id=<package>`.
- **Channel:** the digits one by one (KEYCODE_0–9), with a pause of 0.1 s; without Enter.
- **Key codes:** the full Android KEYCODE list (0–304), e.g. ASSIST 219, SETTINGS 176, SEARCH 84, INFO 165,
  GUIDE 172, CAPTIONS 175, TV_INPUT 178, PROG_RED…BLUE 183–186, MEDIA_PLAY_PAUSE 85, NEXT 87, PREVIOUS 88,
  MEDIA_AUDIO_TRACK 222, LAST_CHANNEL 229, ALL_APPS 284, F1–F12 131–142, 0–9 = 7–16.
- **Feature bits:** PING 1, KEY 2, IME 4, VOICE 8, POWER 32, VOLUME 64, APP_LINK 512.
- **HA's list of apps:** package name → name and icon (in the options), as a list that can be browsed on the UI.

## Capability survey (2026-12-09)

Measure: HA's `androidtv_remote` integration (media_player, remote, the pairing, the list of apps option) and beside it
the older `androidtv` integration with ADB (another protocol). There is one model (Android TV / Google TV). We did not
connect a real device; the ids of the rows are in the Android TV part of `docs/devices-and-features.md`.

| Area (HA) | Ours | Row |
|---|---|---|
| zeroconf discovery, pairing with a code | Yes | ATV-01, 02 |
| media_player: on/off, volume (level, step), mute, the current app | Yes | ATV-03–05 |
| play_media: app, URL, channel | Yes | ATV-06–08 |
| remote.send_command: buttons, `hold_secs` (long press) | Yes | ATV-09, 10, 13 |
| remote.send_command: `num_repeats`, `delay_secs` (repeating) | Yes (`media.repeat`: key, times 1–50, delay 0–10 s; the first press at once, the others on a thread of their own, for at most 60 s; HA waits the delay after every command, we between the presses) | ATV-18 |
| text input (IME) | Yes | ATV-11 |
| list of apps with name and icon (options, media browser) | Yes | ATV-12 |
| device data from the TV (maker, model, software version; from the configure answer) | Yes (RemoteDeviceInfo: 1 model, 2 vendor, 6 app_version, as androidtvremote2 reads it; HA uses only the maker and the model; with us three diagnostics texts, the "version" is the remote service's, not the TV system's) | ATV-17 |
| reauth: the TV forgot the controller → pairing again on the same device | Yes (the `tv_pair_start` / `tv_pair` operation of the settings; HA updates the existing entry, with us a new certificate is made, the old Remote stops, the new one starts) | ATV-19 |
| playback control | Yes | ATV-16 |
| integration with ADB: screenshot, ADB commands, more exact state (playing / paused / idle), list of sources | **No** (another protocol; developer mode is needed on the TV) | ATV-20 |
| diagnostics | Yes (`diagnostics.py`) | – |

Our own ideas beyond HA: waking over Cast (ATV-15, done); changing the input (HDMI 1–3) as a capability, today available as a
button (see "Open questions").
