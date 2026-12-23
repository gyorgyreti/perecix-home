# Boot drive and Raspberry Pi image: the development environment

[Magyar változat](boot.hu.md)

The Raspberry Pi image installs Perecix Home on an empty machine. The boot drive installs it too, and switches a machine
between Perecix Home and Home Assistant. **Neither is written yet:** this is the environment they are developed in.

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
| `emulate` | starts the Raspberry Pi image in the emulator and waits for its login prompt |
| `ha` | starts the test Home Assistant on `http://127.0.0.1:18123/`; `--fresh` makes its home again |
| `ha-stop` | stops it; its data stays in the volume `perecix-boot-ha` |
| `check` | the workshop, the image's partitions, Home Assistant and the emulator, one after the other |
| `shell` | a shell in the workshop, with the images in `/work` |

The test Home Assistant's sign-in is made at its first start and kept in `data/boot/ha-login.json` (not in git).

## Folders

| Folder | What it holds |
|---|---|
| `boot/docker/` | the workshop: partition tools, the emulator |
| `boot/ha-sample/` | the invented home: configuration, a scene, a simple and a complex automation, `seed.py` (rooms, users) |
| `boot/image/` | empty: the Raspberry Pi image's build |
| `boot/drive/` | empty: the boot drive |
| `boot/migration/` | empty: what is carried between the two systems |

## What the emulator shows

QEMU's Raspberry Pi 3 starts the kernel directly. So it shows that the system in the image starts. It does not show the
real boot from an SD card, SSD or USB stick, the Raspberry Pi 4 and 5, Wi-Fi or Bluetooth: those need a real machine.
Every start is on a new layer, so the downloaded image never changes.
