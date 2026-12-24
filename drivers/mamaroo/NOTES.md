# 4moms mamaRoo – notes

[Magyar változat](NOTES.hu.md)

## What this is

Local control of the 4moms mamaRoo 4 baby swing over Bluetooth LE, without a cloud, an account or pairing. Tried on the
owner's swing (2026-11-29, `devtool/python/mamaroo_probe.py`): Bluetooth name `Blimp1.0`, maker 4moms, type mamaRoo,
firmware 1.1, hardware 4.3.0, software 4.0.0.

## How others solve it (a source of ideas, not a dependency)

- **Home Assistant:** there is no official integration.
- **Community HA integration** (`WStameris4/ha-uppababy-mamaroo`, MIT, October 2026, early): for the UPPAbaby mamaRoo5.
  The same service and characteristic, `43 <field> <value>` commands, `53 …` state. The mamaRoo5 asks for pairing
  (a long press of the music button), a handshake (`B0`, `B2 01` + a 16-byte id) and Bluetooth bonding, otherwise it disconnects after
  30 s; its volume is 1–4, and its state has a panel lock and a programme (preset) too.
- **ESPHome configuration for the mamaRoo 4** (it needs an ESP32): it writes without a handshake, and looks for it by its name (`Blimp*`).
- **Python example (2020, bleak):** writing the motion and the speed.

## What we measured on our own swing (different from the sources)

- No pairing or bonding is needed; the connection does not break for minutes.
- It accepts 6 sound tracks (it ignores 7 without an error signal); the volume is 1–5.
- The speed can be set while it stands still too; in the state it is 0 while standing.
- When stopping it slows down for 3–5 s: then byte 12 is 1, the speed is 0, the motion is still "on".
- Bytes 10–11 are the seconds left until the built-in automatic stop after 4 hours (counting down while moving).
- While moving, `44 …` (16-byte) messages come too every 2–3 s: still unknown (motor or motion data?).
- When switched on it reports the sound track used last; without sound the track is 0.

## Our own decisions

- One swing is one channel, with a new `swing` capability (catalog): `on`, `moving`, `pattern`, `speed`, `sound`,
  `track`, `volume`, `timer`, and `stopping` and `auto_off` for reading.
- The ids of the motion programmes and sound tracks follow the swing's numbering (`motion_1`–`motion_5`, `track_1`–`track_6`),
  with numbers on the UI ("Motion 1", "Sound 1"): the owner's decision (2026-11-30), because the order may differ by swing;
  they get no names.
- We check every command from the swing's next report (an ignored value: `invalid_value`).
- Starting from standby: it switches on first, then starts (like the swing's own button); stopping and switching off are always
  available. By hand, from the UI, starting has to be confirmed with a second tap.
- **Safety rule (MAMAROO-B1):** an automation may not switch the swing on and may not start it; when it is running,
  every other setting of it can be automated. The central checks it on saving (`swing_start_not_allowed`) and at the run
  (`swing_not_running`) too; the UI says that this is on purpose.
- A lasting connection on the controller's shared Bluetooth runner; the state comes from the swing's own report every
  second, the driver passes a change on at once (`on_update`), the countdown does not count as a change.
- If the stored address can't be found, and there is exactly one swing nearby, it uses that one (the address may change).

## To check on a real swing

- The timer (`43 0A <minutes>`), 2026-11-29: while moving the swing takes it over (the countdown jumped from 240 minutes to
  58 s at once). **It is for one swinging:** the next start begins with the factory 4 hours again. On a standing swing the
  countdown shows only what was left of the previous run (e.g. 1m00s), this is not a setting; on a standing swing `43 0A` has
  no effect. "No timer" sends 240 minutes (0 had no visible effect). When it runs out the swing stops by itself
  (with a 1-minute timer it began to slow down after exactly 60 s), and the countdown turns to 0xFFFF then.
- The panel lock (`43 0B`): the mamaRoo 4's state does not report it; maybe this type has none.

Command line: `python -m drivers.mamaroo find`, `status <address>`, `set <address> <property> <value>` (only when asked).

## Capability survey (2026-12-09)

There is no official HA integration; the measure is the swing's app, the community mamaRoo5 integration (`WStameris4/ha-uppababy-mamaroo`)
and the ESPHome configuration (see above). One model (mamaRoo 4), tried on a real device (2026-11-29).

| Area | Source | Ours | Row |
|---|---|---|---|
| discovery, connection without pairing | app, ESPHome | Yes | MAMAROO-01, 02 |
| on/off, motion on/off, motion programme 1–5, speed 1–5 | app, all three sources | Yes | MAMAROO-03–06 |
| sound on/off, sound track 1–6, volume 1–5 | app, community | Yes | MAMAROO-07–09 |
| time left of the 4-hour stop, timer | app | Yes | MAMAROO-10, 12 |
| live state (a change made on the panel too) | community | Yes | MAMAROO-11 |
| panel lock | community (in the mamaRoo5's state) | – (the mamaRoo 4 does not report it; to be checked) | MAMAROO-13 |
| mamaRoo5: pairing, handshake, bonding, presets, volume 1–4 | community | No | MAMAROO-14 |

There is no new gap from the survey. As with Triones (LEDBLE-14): the controller's machine has to be within the swing's BLE range.
