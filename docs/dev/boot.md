# Boot drive and Raspberry Pi image: the development environment

[Magyar változat](boot.hu.md)

The Raspberry Pi image installs Perecix Home on an empty machine. The boot drive installs it too, and switches a machine
between Perecix Home and Home Assistant. All of it can be tried here, on virtual disks and in an emulator; none of it was
tried on a real Raspberry Pi yet.

Everything runs in Docker. Nothing here writes to a real disk, card or USB stick: images are files in the Docker volume
`perecix-boot-work`.

## Commands

```
python -m tools.boot_env setup     # once: about 1.2 GB of downloads
python -m tools.boot_env check     # tries every part
```

| Command | What it does |
|---|---|
| `setup` | makes the workshop container, downloads the Raspberry Pi image and Home Assistant (pinned versions, checked) |
| `image` | makes the Perecix Home image (`perecix-home.img` in the volume) from the Raspberry Pi one; needs `npm run build` first |
| `payload` | what an update file holds: the program, the web pages, the Python packages; `image` makes it too ([updates.md](updates.md)) |
| `update` | the home from the image updates itself in Docker, goes back from bad releases, and starts after power cuts |
| `update-stick` | the same from a USB stick without network, in the emulator |
| `offline` | starts the home from its image without any network and makes its first account: no internet may be needed |
| `emulate` | starts the Perecix Home image in the emulator until its web page answers; `--base`: the untouched image |
| `move` | moves an invented Perecix Home into a new Home Assistant with simulated devices; `--keep` leaves it running |
| `take` | brings the home that `move` moved back, out of Home Assistant's own backup, into a home from the image |
| `wifi` | the first connection without a cable: the emulated Raspberry Pi with a virtual router and a virtual phone |
| `disks` | the boot drive's tests on small virtual disks, in about a minute (`tests/test_boot_disks.py`) |
| `drive` | the boot drive's work on a virtual disk: PH, its backup, HA (which really starts from it), PH again, both backups put back |
| `drive-image` | makes the boot drive's own image (`perecix-drive.img` in the volume) with the images of both systems |
| `drive-starts` | starts that image in the emulator, with the virtual disk of `drive` as the machine's |
| `ha` | starts the test Home Assistant on `http://127.0.0.1:18123/`; `--fresh` makes its home again |
| `ha-stop` | stops it; its data stays in the volume `perecix-boot-ha` |
| `check` | the workshop, the image's partitions, Home Assistant and the emulator, one after the other |
| `shell` | a shell in the workshop, with the images in `/work` |

The test Home Assistant's sign-in is made at its first start and kept in `data/boot/ha-login.json` (not in git).

## Folders

| Folder | What it holds |
|---|---|
| `boot/docker/` | the workshop: partition tools, the emulator |
| `boot/sample/` | the invented home: configuration, a scene, a simple and a complex automation, `seed.py` (rooms, users); `home.py` the invented Perecix Home, `devices.py` its simulated devices, `rules.py` its scenes and automations |
| `boot/image/` | the image's build: `customise.sh`, the service and its network name (`perecix.local`); `drive.sh`: the boot drive's (`perecix-boot.local`) |
| `boot/update/` | the update of an installed home and the way back ([updates.md](updates.md)) |
| `boot/wifi/` | the first connection without a cable: `radio.py` (NetworkManager), `setup.py`, its page and the page's server |
| `boot/drive/` | the boot drive: `disk.py` (what is on a disk), `backup.py`, `writing.py` (a system onto the disk), `switch.py` (the switch and its journal), `server.py` and its page |
| `boot/migration/` | `to_ha.py` makes the plan of a move, `rules.py` its scenes and automations, `perecix_import/` carries it out inside Home Assistant |

## Moving into Home Assistant

Home Assistant's own files are not written: their format changes with its versions. `perecix_import` is a one-time
integration put beside a new Home Assistant's configuration. It asks Home Assistant to make the rooms and to set the
devices up, before the first account is made, then removes itself and the devices' keys.

Moved: the home's name, time zone and language, the rooms, and the devices Home Assistant can set up without its user
(`WAYS` and `TOGETHER` in `to_ha.py`), and the scenes and automations that mean the same there (below). The others are named
to the user with the reason. Accounts' passwords are not moved.

## Taking over from Home Assistant

An admin gives a home a Home Assistant's own backup (`POST /api/home-import`, from the home network only).
`server/ha_import.py` reads its registry files while the backup arrives and stores nothing of it. The browser gets the
list of the rooms and devices, never a key. Then it asks for the devices one by one (`/api/home-import/device`), and the
controller tries each before it keeps it (`adopt` in `controller/real_adding.py`, `ADOPTED`: the drivers it knows it for).

A room becomes a tag. After the devices the browser asks for the scenes and automations (`/api/home-import/rules`); asked
again, nothing is made twice. Users are not taken over. An encrypted backup is refused with the way to download it decrypted.

A home that the boot drive put in the place of a Home Assistant needs no file: the drive leaves the registries beside its
data (`ha-home.json`, readable by the home only), and `/api/home-import/waiting` offers them until they are taken over.

## Scenes and automations

One moves whole or it stays, and its user is told why. A condition left out or a second trigger forgotten would make it do
something else than before, so nothing is moved in part. A small difference that remains is told too (`notes`).

| | Perecix Home to Home Assistant | Home Assistant to Perecix Home |
|---|---|---|
| Code | `boot/migration/rules.py`, then `perecix_import/rules.py` in Home Assistant | `server/ha_rules.py` |
| Read from | the home's database | `automations.yaml`, `scenes.yaml`, `scripts.yaml` and the registries |
| Written by | Home Assistant's own files for its editor, checked by its own validation | the same checks as what a user saves (`server/automations.py`) |

- **What means the same** is in one place for both ways: `server/ha_features.py`. The driver tells what its device calls a
  part (`native` of a capability), and Home Assistant's entity is found by that in its unique id, not by its name.
- **Moves:** time, sun, state, limit and button triggers, days and whole hours, switching, brightness, colour, climate, volume,
  playing an address, waiting, a scene, a message to the admins. A tag becomes a label with the same name, and the other way.
- **Stays, for example:** a template, a blueprint, a script, more than one trigger, a condition that is not about time, a slow
  transition, a whole room, a device that does not move. The reasons' texts are in `central/src/ruleMoves.ts` and in
  `perecix_import/__init__.py`.
- **There and back:** each keeps the id it had in the other system (`origins`), so it returns as the same one. If it was
  changed on this side in the meantime, that version stays, and the user is told.
- A Home Assistant's files are somebody's files: nothing in them is run, and a hostile or broken one makes no rule.

`tests/test_rules_move.py` checks both ways without a Home Assistant; `boot_env move` and `take` with a real one.

## The first connection by Wi-Fi

`perecix-wifi.service` runs before the home. While the home has no account, no cable is in and no Wi-Fi was given, it opens
an open Wi-Fi of its own for 15 minutes at most. Only one page is there, and only the home Wi-Fi can be set on it.

The page seals the password to the machine's one-time key (X25519, ChaCha20-Poly1305), so who listens nearby cannot read
it. What it does not stop: somebody nearby may open a false `Perecix-XXXX` Wi-Fi and ask for the password, or give a new,
empty machine their own Wi-Fi first. The second is seen at once (the home does not come up on the home's network) and there
is nothing on the machine yet.

## The boot drive

The drive is a Raspberry Pi OS of its own that starts `boot.drive.server` in the place of a home. Its page is on
`http://perecix-boot.local`. The order of a switch:

1. It reads what is on the machine's disk (`disk.system_on`) and what can go over (`switch.carried`). A system it does not
   know is left alone, and so is a disk without a partition table that has anything on it. It never offers the disk it runs
   from, and the kernel refuses to open one that is in use.
2. If the machine lost its power, its file systems' journals are finished first, as its own next start would do. Then
   the backup: the partition table and what the file systems use, in sealed pieces, then read back from the drive. The
   recovery code is made on the phone, shown once and kept nowhere. It holds 100 bits; scrypt makes the key from it.
3. The other system's image is read through: it has to be whole and to fit. Only then is it written (`writing.py`): first the
   job's mark in the place of the partition table, then the system, which is read back, and its beginning last.
4. What goes over is put beside the new system before its beginning is written; it takes it in at its first start. If that
   does not work, the system is still there, and the page tells it.

So a disk that lost its power on the way has the mark, and nothing starts from it. The mark is the same as in the drive's
`journal.json`, so the drive knows the disk it was working on from another home's. The page tells that the job is unfinished;
it can be done again, or the backup put back. A restore goes the same way, after the whole backup was read through.

The drive has a code of its own (8 characters). The first browser that ever opens the page makes it, and its user writes it
on the drive; after that the page asks for it at every start. The browser that gave it last holds the drive. After a wrong
one nothing is tried for two seconds. Whoever has lost the code makes a folder named `perecix-new-code` on the drive's
`bootfs` partition with a computer: at the next start the drive gets a new one, and the backups stay. So a new drive should
be started for the first time where its owner trusts the network.

The commands are sealed and numbered, so they cannot be read or sent again. The page answers only to an address or a name of the home network, so a web page on the internet cannot reach
it through the browser.

The drive goes from home to home. When the machine is switched off on its page, it forgets the home's Wi-Fi. Of the devices'
keys it holds a copy only while a system is being written; a job that is never finished leaves it there until the next one.

The drive has a disk id of its own. The machine's Perecix Home is made from the same image, and with the same id the
machine could run from the disk that is being written.

## What the emulator shows

QEMU's Raspberry Pi 3 starts the kernel directly. So it shows that the system in the image starts. It does not show the
real boot from an SD card, SSD or USB stick, the Raspberry Pi 4 and 5, a real Wi-Fi radio or Bluetooth: those need a real machine.
The emulated network did not let the page be
opened from outside either: the home's own log on the console shows that it serves it. Every start is on a new layer, so the downloaded image never changes.
