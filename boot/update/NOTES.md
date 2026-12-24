# The self-update of an installed home: where the work stands

Paused on 2026-12-24, unfinished. Not merged, `VERSION` and `CHANGELOG.md` not raised yet. This file goes when the
work is done: what stays true moves to `docs/dev/updates.md` and its Hungarian twin.

## Design

- Two releases side by side: `/opt/perecix-home/releases/<version>/{app,venv,.ready}`. The links `current` and
  `confirmed` (the last release that proved itself) point to them; `app` and `venv` stay as links to `current`.
- The home (user `perecix`) only downloads and asks, through `/var/lib/perecix-home/update/`. The updater
  (`boot/update`, root) checks the signature itself and always runs from `confirmed`. Its state is in
  `/var/lib/perecix-update/`.
- Steps: checking, installing, stopping (the home stops, its data is copied), trying, then confirmed or back. The new
  release must answer `/api/alive` with its own version and with its controller for 60 s. It goes back after 600 s
  without that, 5 restarts or 3 starts of the machine: the old release and the old data return, `plugins/` is kept,
  and the version is remembered as failed.
- One signed file (`boot/update/package.py`) for the internet and for a USB stick. It does not depend on the clock and
  only a newer version is accepted. Without release keys nothing is installed. The real keys do not exist yet; the
  tests and the trial make throwaway ones.
- The home looks for a new version once a day (can be turned off) and installs only when an admin asks. The source is
  the repository's GitHub releases. This is a proposal, not decided by the owner.

## Seen working

- Unit tests (`tests/test_home_update.py`), with a power cut at every step that changes the disk. Ruff, tsc and the
  web build pass.
- The image builds with this layout (`PERECIX_BOOT_TAG=:update python -m tools.boot_env image`).
- With the image's real systemd services in Docker (`boot/sample/update.sh`): a good update installs and is confirmed;
  one that crashes goes back within half a minute, with the account kept.
- Power cuts on the live disk (`boot/sample/update_cuts.sh`): cut during `installing`, the home starts with
  its old release and its data (7 of 7). Cuts during `trying` were only taken with the crashing release: the start
  rightly tries it again, but `look` does not run the updater afterwards, so it calls these BAD. Still to be seen: cuts
  during `stopping`, `trying` with a good release, and `back`.

## Findings

- What the home saved in its last seconds can be lost in a power cut (seen: an account made a few seconds earlier).
  The home's database does this without the updater too. The updater writes its own copy to the disk before it goes on.
- Packages of the operating system are not rolled back. An update that needs new ones, or another Python, is refused.
- Other controllers attached to an installed home get no installer and no updates: the image has no `dist/` runtimes
  and no `RELEASE.json`.
- The boot drive's own image does not update itself.

## Left to do

1. The trial with a release that starts but never answers (`silent`).
2. `payload` and `update` commands in `tools/boot_env.py` (its docstring already names them).
3. `offline`, the drive image, `boot/sample/wifi.sh` and `tests/test_boot_disks.py` with the linked layout.
4. The USB stick in the emulator; the Admin page in a browser, in both languages.
5. `docs/dev/updates.md` and `.hu.md`, the boot and release documents, `VERSION`, `CHANGELOG.md`.
6. Merge the newest main (the English cleanup of the code first), then the quick test and the checks above again.
7. On a real Pi: an update from the internet and from a stick, going back, a power cut, the time it takes on a card.
