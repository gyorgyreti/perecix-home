# Contributing to Perecix Home

[Magyar változat](CONTRIBUTING.hu.md)

Thank you for helping. This page covers the setup, the rules, and how a change gets in. The most common
contribution is a new device driver, and [docs/dev/new-device.md](docs/dev/new-device.md) walks through it step by
step.

| Document | For |
|---|---|
| [docs/dev/new-device.md](docs/dev/new-device.md) | adding a device: the whole job, from survey to done |
| [docs/dev/driver-reference.md](docs/dev/driver-reference.md) | the driver formats: manifest, models, capabilities, strings, the Python interface |
| [docs/dev/testing.md](docs/dev/testing.md) | the quick and the full test, the e2e tests |
| [docs/dev/architecture.md](docs/dev/architecture.md) | the parts, the path of a command, where the code is |
| [docs/dev/plugins.md](docs/dev/plugins.md) | plugins: the definition, the packages, how they reach the controllers |
| [docs/dev/boot.md](docs/dev/boot.md) | the Raspberry Pi image and the boot drive: the development environment |
| [docs/dev/updates.md](docs/dev/updates.md) | the update of an installed home: the file, the steps, the way back |
| [docs/dev/releases.md](docs/dev/releases.md) | signed releases: the keys, signing, replacing a key |
| [CLAUDE.md](CLAUDE.md) | the working rules agreed with the owner (written for AI assistants; they bind everyone) |

Every document is in English, each with a Hungarian twin (`*.hu.md`): the ones above, the ones in `docs/` (among them
the feature list, `docs/devices-and-features.md`, and the driver standard, `docs/driver-standard.md`) and the drivers'
notes (`drivers/<id>/NOTES.md`). Change both together; the status table (`docs/driver-status.md`) is generated, in English only.

CI runs on branch and tag pushes, pull requests and manual dispatch. Only pushes to branches matching
`deploy-home-source/**` are excluded. Reserve these branches for individual checks dispatched via `source.yml`.

## Setup

You need **Python 3.11** or newer (the controllers run 3.11) and **Node.js 22** with npm. Windows, macOS and Linux
all work. In the project folder:

```bash
python -m venv .venv                       # then activate it: .venv\Scripts\activate (Windows) or . .venv/bin/activate
python -m pip install -r requirements-dev.txt
python -m playwright install chromium      # only for the e2e tests
npm install
python -m tools.dev
```

On its first run `tools.dev` makes what is missing:

- `config.json` from `config.example.json` (your own copy, not in git);
- the dev sign-in: it asks for a password, and keeps a salted hash of it in `data/dev-secrets.json` with the
  controllers' tokens (a sensitive file; `data/` is not in git);
- the web UI's build (`central/dist`).

Then it starts the two relays and the four controllers in one terminal (one of them carries the central role). It
writes their output to `data/logs/<name>.log` and prints the UI's address, **http://127.0.0.1:8795/**. Sign in as
`dev@george-home.local` with your password. While it runs: `r` restarts everything, `r edge-dev` restarts one
process, `s` shows the status, and `q` or `Ctrl+C` stops it all. `python -m tools.dev edge-dev relay-a` starts only
some processes, and `--verbose` also prints their output.

The controllers run with simulated devices. The one listed in `real_edge_ids` (by default `edge-dev`) also looks for
real devices on your network. To open the UI from your phone, add `"dev_lan_address": "<your LAN address>"` to
`config.json`. This is unencrypted HTTP, and you have to allow port 8795 in your firewall yourself. For Bluetooth devices (LED strips, key finders) add `"dev_bluetooth": true`: the central controller then uses your
machine's Bluetooth (on macOS start the stack from a terminal or VS Code, which have the Bluetooth permission).

## Rules

These come from [CLAUDE.md](CLAUDE.md) and hold for everyone:

- **English and Hungarian.** Every user-facing text exists in both: the UI's texts in the `hu` and `en` message
  sets, and a driver's texts in English in its files with the Hungarian in its `strings.hu.json`. Developer-facing
  things (code, API description, logs) stay in English.
- **Local first.** Devices are controlled over the home network. The maker's cloud is only for one-time setup
  (e.g. a key).
- **Own code only.** Other projects (Home Assistant, openHAB, Zigbee2MQTT, Z-Wave JS, ESPHome) are sources of ideas
  and protocol knowledge. Never copy their code, and never depend on them.
- **No secrets in the repository.** Never commit keys, certificates, e-mail addresses or real device ids (IP, MAC,
  serial numbers). The repository is MIT licensed and will be public.
- **Downloads need the owner's yes:** new packages, cloned repositories, runtime builds.
- **Never change system or security settings** (firewall, OS settings). Write down the steps for the owner instead.
- **Real devices are not a test bench.** Develop and test on the mocks. Before trying a real device, read its
  state. If it is in use, ask. Restore it afterwards. Never switch a device marked protected.
- **No manual steps on a controller machine.** Treat every controller as a random user's computer: anything it
  needs comes with the installer or the automatic update.
- **Capabilities come only from the catalogue** (`drivers/_core/catalog.json`), which may only grow.
- The dev stack is started by you (or the owner), not by scripts or assistants unasked.

## Versions and the changelog

`VERSION` holds the version (semantic versioning). Installed controllers update to the central's version at once,
so **every commit that changes code raises `VERSION`** and adds an entry at the top of `CHANGELOG.md`:

- **MAJOR:** the central–controller protocol changes so that older controllers cannot follow (while in 0.x, raise
  MINOR and say so). The update messages (`update_offer`, `update_chunk_request`, `update_chunk`) never change
  incompatibly.
- **MINOR:** a new feature (a device driver, a screen, an API).
- **PATCH:** fixes only.

A new file that the controller needs goes into `pairing.APP_FILES` (`server/pairing.py`). A test checks the
imports. Driver folders are shipped by themselves.

## Tests

Run the quick test after every change (at most 30 s):

```bash
python tests/quick.py --models "<the simulated models you work on>"
```

It runs the fast unit tests, the linter (ruff) and the e2e quick smoke. The full test is longer and runs only when
the owner asks for it. See [docs/dev/testing.md](docs/dev/testing.md).

## Commits and pull requests

- Work on your own branch (e.g. `driver/acme`), never directly on `main`. Commit and push only when the owner asks
  for it.
- Use one commit message line per change in the style of the log: `0.90.0: Acme Wi-Fi plugs (P1, P2), simulated
  and in the e2e`.
- Before opening a pull request, go through the checklist in `.github/pull_request_template.md`. For a driver, the
  definition of done in [docs/dev/new-device.md](docs/dev/new-device.md#definition-of-done) is the checklist.
- Say honestly what is missing and whether it ran on a real device. "Done" means done by that list; anything less
  is listed as missing.
