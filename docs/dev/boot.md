# Boot drive and Raspberry Pi image: the development environment

[Magyar változat](boot.hu.md)

The Raspberry Pi image installs Perecix Home on an empty machine. The boot drive installs it too, and switches a machine
between Perecix Home and Home Assistant. The image and the move of a home into Home Assistant can be tried now, in the environment described here; the boot drive
itself is not written yet.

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
| `offline` | starts the home from its image without any network and makes its first account: no internet may be needed |
| `emulate` | starts the Perecix Home image in the emulator until its web page answers; `--base`: the untouched image |
| `move` | moves an invented Perecix Home into a new Home Assistant with simulated devices; `--keep` leaves it running |
| `take` | brings the home that `move` moved back, out of Home Assistant's own backup, into a home from the image |
| `ha` | starts the test Home Assistant on `http://127.0.0.1:18123/`; `--fresh` makes its home again |
| `ha-stop` | stops it; its data stays in the volume `perecix-boot-ha` |
| `check` | the workshop, the image's partitions, Home Assistant and the emulator, one after the other |
| `shell` | a shell in the workshop, with the images in `/work` |

The test Home Assistant's sign-in is made at its first start and kept in `data/boot/ha-login.json` (not in git).

## Folders

| Folder | What it holds |
|---|---|
| `boot/docker/` | the workshop: partition tools, the emulator |
| `boot/sample/` | the invented home: configuration, a scene, a simple and a complex automation, `seed.py` (rooms, users); `home.py` the invented Perecix Home, `devices.py` its simulated devices |
| `boot/image/` | the image's build: `customise.sh`, the service and its network name (`perecix.local`) |
| `boot/drive/` | empty: the boot drive |
| `boot/migration/` | `to_ha.py` makes the plan of a move, `perecix_import/` carries it out inside Home Assistant |

## Moving into Home Assistant

Home Assistant's own files are not written: their format changes with its versions. `perecix_import` is a one-time
integration put beside a new Home Assistant's configuration. It asks Home Assistant to make the rooms and to set the
devices up, before the first account is made, then removes itself and the devices' keys.

Moved: the home's name, time zone and language, the rooms, and the devices Home Assistant can set up without its user
(`WAYS` and `TOGETHER` in `to_ha.py`). The others are named to the user with the reason. Accounts' passwords, scenes and
automations are not moved.

## Taking over from Home Assistant

An admin gives a home a Home Assistant's own backup (`POST /api/home-import`, from the home network only).
`server/ha_import.py` reads its registry files while the backup arrives and stores nothing of it. The browser gets the
list of the rooms and devices, never a key. Then it asks for the devices one by one (`/api/home-import/device`), and the
controller tries each before it keeps it (`adopt` in `controller/real_adding.py`, `ADOPTED`: the drivers it knows it for).

A room becomes a tag. Users, scenes and automations are not taken over. An encrypted backup is refused with the way to
download it decrypted.

## What the emulator shows

QEMU's Raspberry Pi 3 starts the kernel directly. So it shows that the system in the image starts. It does not show the
real boot from an SD card, SSD or USB stick, the Raspberry Pi 4 and 5, Wi-Fi or Bluetooth: those need a real machine.
The emulated network did not let the page be
opened from outside either: the home's own log on the console shows that it serves it. Every start is on a new layer, so the downloaded image never changes.
