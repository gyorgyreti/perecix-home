# The update of an installed home

[Magyar változat](updates.hu.md)

A Perecix Home that was installed from the Raspberry Pi image updates itself from one signed file, from the internet or
from a USB stick. If the new release does not work on the machine, the release before it comes back by itself, with the
data from before the update.

**State:** written and tried in Docker and in the emulator, not on a real Raspberry Pi. It is not turned on:
`controller/release_keys.json` lists no key yet, and without a key nothing is installed. A home can only be updated if its
image had a key in it, so the keys come before the first published image ([releases.md](releases.md#turning-it-on)).

This is about the central's own machine. How a central updates its other controllers is in [releases.md](releases.md).

## Who does what

- **The home** (`server/home_update.py`, user `perecix`) looks for a new version, downloads it and asks for it. It cannot
  write its own program.
- **The updater** (`boot/update/`, root) checks the signature itself, whatever the home says, and does the change. It has no
  network. It always runs from the last release that proved itself, never from the one it is trying.
- **The admin** starts every update on Admin → Update. The home looks for a new version once a day and only tells it;
  the look can be turned off.

They speak through two folders: the home writes `/var/lib/perecix-home/update/` (`request.json`, `download.update`), the
updater writes `/var/lib/perecix-update/` (`state.json` says where it is and how the last one ended).

## On the disk

| Path in `/opt/perecix-home` | What it is |
|---|---|
| `releases/<version>/` | a whole release: `app/`, its Python packages in `venv/`, and `.ready` when it is complete |
| `current` | link to the release that runs |
| `confirmed` | link to the last release that proved itself; the updater runs from it |
| `app`, `venv` | links into `current`, for everything that knows the old places |

The services in `/etc/systemd/system` are links into the releases, so they change and go back with them. The release
before the running one is kept.

## The steps of an update

1. `checking`: the signature, the version (only a newer one), the machine type, the Python version, the free space.
2. `installing`: the release is unpacked beside the running one, its packages are installed from the file, and it has to
   start in a dry run. The home works meanwhile.
3. `stopping`: the home stops and its data is copied.
4. `trying`: the new release starts. It has to answer `/api/alive` with its own version and with its controller for 60
   seconds without a restart.
5. It stays (`confirmed` moves to it), or goes back: after 10 minutes without that, 5 restarts, or 3 starts of the machine.

Going back puts the copied data in its place, because the new release may have changed its form. What the home recorded
while the new one ran is lost; that is a few minutes. The plugins' packages are neither copied nor put back. The page tells the reason, and
that this version did not work here if it is offered again.

Every step is written to the disk before it is done. After a power cut `perecix-recover.service` runs before the home: until
`trying` nothing changed and the update has to be started again; in `trying` the new release gets another try; a way
back is finished.

## The file

`perecix-home-<version>-linux-arm64.update`: a head line, the length of the signed statement, the statement and a
`tar.gz` with `app/` and `wheels/`. The statement has the version, the machine type, the Python version, and the size
and SHA-256 of the contents. It is signed with the release keys, but as another kind of statement, so a controller's release and a
home's update cannot be taken for each other. The clock is not used: a Raspberry Pi does not keep it without power.

Beside it `perecix-home-linux-arm64.json` is the statement alone: the home reads it to see if there is something new.

| Code | Why it is refused |
|---|---|
| `unsigned`, `unknown_key`, `bad_signature` | not signed, not by a key this release trusts, or altered |
| `not_newer` | the same or an older version |
| `not_an_update`, `wrong_release` | not an update file, or for another kind of machine |
| `not_as_signed` | the contents are not the signed ones, or the file is cut short |
| `wrong_system` | made for another Python: the machine needs a newer system |
| `invalid_keys` | the new release has no key list, so nothing could ever follow it |
| `no_room`, `install_failed` | not enough space, or its packages could not be installed |

## Without internet

The admin downloads the file on a computer, copies it to the top folder of a FAT32 or exFAT stick, and asks for a look
on the page. The updater reads only USB disks nothing is mounted from, mounts them read-only, and copies the newest good file. After
that the stick can be pulled out.

## Making a release's file

On an arm64 machine with Docker, after `npm run build`:

```bash
python -m tools.boot_env payload
python -m tools.release_signing sign-home
```

The two files are in `dist/home/`. Both go to the GitHub release with the tag `v<version>`; it has to be the latest
one, because the home reads the small file from there. Publishing is the owner's step.

## Trying it

- `tests/test_home_update.py`: the whole change in a temporary folder, with the power cut at every step.
- `python -m tools.boot_env update`: the image with its real services in Docker. A good update, one that crashes and one
  that never answers, and a start from the disk of 20 power cuts, in about 5 minutes.
- `python -m tools.boot_env update-stick`: the image in the emulator, with the update on a USB stick and no network.

These trials check admission and retention with a disposable signing key. The tiny TEST-ONLY archives contain no desktop runtime.

`PERECIX_BOOT_TAG=:name` gives these an image and a volume of their own, beside another trial.

## What it does not cover

- **The operating system.** Raspberry Pi OS updates its own packages; those do not go back. A release that needs a newer
  system or another Python is refused: the boot drive installs it.
- **Other controllers.** The image has no runtimes and no `RELEASE.json`, so a home from it cannot yet install or update
  other controllers. Once it can, the update has to cope with one more thing: with three machines another one takes the
  central's role while the home is stopped, and the new release would then wait for its own central in vain.
- **The boot drive** does not update itself. It has to be made again.
- **The last seconds before a power cut.** What the home saved in them can be lost, with or without an update.
