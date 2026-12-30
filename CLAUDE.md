# George Home – notes for Claude

CI runs on branch and tag pushes, pull requests and manual dispatch. Only pushes to branches matching
`deploy-home-source/**` are excluded. Reserve these branches for individual checks dispatched via `source.yml`.

A CI ágak és címkék feltöltésekor, pull requestre és kézi indításkor fut. Csak a `deploy-home-source/**`
mintára illeszkedő ágak feltöltése kivétel. Ezeket az ágakat a `source.yml` külön indított próbáihoz tartjuk fenn.

## Versions (semantic versioning)

The software version is the `VERSION` file (e.g. `0.9.0`). Installed controllers update themselves to the central's
version automatically and at once (see `controller/updater.py`, `server/updates.py`), so every commit that changes controller code
must raise it, otherwise the controllers keep running the old code.

At every commit, raise `VERSION` from the changes and add an entry at the top of `CHANGELOG.md`:

- **MAJOR**: the central–controller protocol changes in a way older controllers cannot follow (while in 0.x, raise
  MINOR instead and say so in the changelog). The update messages (`update_offer`, `update_chunk_request`,
  `update_chunk`) must never change incompatibly: any older controller has to be able to update itself.
- **MINOR**: a new feature (device driver, screen, API).
- **PATCH**: fixes only.

A file the controller needs must be listed in `pairing.APP_FILES` (`server/pairing.py`) (a test checks the imports). Driver folders
(`drivers/_core` and every `drivers/*/` with a `manifest.json`) are shipped by being there (`pairing.driver_files`).

Signed releases (`docs/dev/releases.md`): the owner signs, with a key that is never in the project. Never make, ask for
or store the real private key; tests use throwaway keys. After a version is signed (`RELEASE.json`), no shipped file
may change without raising `VERSION`. An installed home's own update (`boot/update/`, `docs/dev/updates.md`) uses the same
keys; the machine's services are links into its releases, so a new unit file goes into `UNITS` in `boot/update/machine.py`.

## Where things are

`central.py`, `edge.py`, `relay.py` at the root (the started programs; `edge.py` must stay there: installed
controllers start it from their release folder). `controller/` the controller, `server/` the central (its web UI's
HTTP routes in `server/routes/`, registered with their access), `drivers/`, `tools/` (`python -m tools.<name>`: `dev`
starts the dev stack), `data/` the dev data (not in git), `config.example.json` → each developer's own `config.json`.

Developer documents: `CONTRIBUTING.md` and `docs/dev/` (architecture, new-device, driver-reference, testing). Every
document (these, `docs/*.md`, the drivers' `NOTES.md`) is in English with a Hungarian twin of the same content (`*.hu.md`;
`tests/test_docs.py` compares their outlines and checks the links). Change both together. Only the generated
`docs/driver-status.md` has no twin.

## Working rules (agreed with the owner)

- Answer in Hungarian. Give time estimates in your own run time, not in human developer days.
- **The product is available in English and Hungarian: every user-facing text exists in both.** UI texts in the
  `hu` and `en` message sets; a driver's texts in English in its own files (manifest, models.json) with the
  Hungarian in `strings.hu.json`; nothing user-facing in one language only. This is for the user interface only:
  developer-facing things (the API description, the Scalar API page's own labels, code) may stay in English.
- **Real devices are never a test bench by default.** Never switch a device the owner marked protected (e.g. the plug
  the PC runs from). Before trying a real device, read its state; if it is in use, ask; restore it afterwards.
- **No manual steps on a controller machine:** treat every controller (the Mac too) as a random user's computer;
  dependencies come with the installer or the automatic update only.
- **Never change system or security settings** (firewall, OS settings): tell the owner the steps.
- Commit only when asked, on the working branch; push only when asked. Never commit keys, certificates, e-mail
  addresses or real device ids (IP, MAC, serial, a device's own name): **the repository is public**, its history and
  its pull requests too. The real data stays out through `.gitignore`.
- **Plans, reports, research notes, business and market material never go into this repository**, not even on a
  branch: they live in the owner's private knowledge base (the `perecix-internal` repository, `home/`). Here only
  what a user or a contributor needs.
- The public contact address is info@perecix.hu: it may stand in the files and as the commits' author address. Never a
  private or a work e-mail address.
- The dev processes (`python -m tools.dev` on any machine) are started by
  the owner unless asked.
- Downloads (packages, repositories) need the owner's yes first.
- **Two kinds of tests.**
  - **Quick test, at every change** (at most 30 s): `.venv/bin/python tests/quick.py
    --models "<the simulated models being worked on>"` – the fast unit tests in parallel, the linter (ruff, rules in
    `pyproject.toml`: the code stays clean of its findings) and the e2e's quick smoke (sign-in, the overview, one
    switched simulated plug, the models given). The CI (`.github/workflows/ci.yml`) runs the same for normal pushes, tags, pull requests and manual runs. The e2e starts its own throwaway George
    Home (`tests/e2e_stack.py`: own folder and ports, a test admin, simulated controllers only, no real device) and
    stops it: no dev stack, no password; `--url http://127.0.0.1:8795/` runs it against the dev stack instead. A UI change also gets tsc + build + a
    screenshot. A unit module that makes it slower than 30 s goes into `SLOW` in `tests/quick.py` (`--also` runs it
    when the change is in its area).
  - **Full test, only when the owner says so** (it may take long): `.venv/bin/python -m unittest discover -s tests`
    and `tests/e2e_smoke.py` (every device and feature). I may only propose it (e.g. before a release or a commit of
    a bigger feature) and say why.
  - **E2E per model, not only per driver:** every model in a driver's `models.json` has its own e2e check, in the
    app (added as a simulated device from the UI) and in the Dev Tool (the full e2e: the driver's folder opens in the
    Dev Tool's web UI (`#/local/<id>`), loads in the browser's Python, and on each model's mock at least one feature
    works in the playground).

## Drivers (see docs/driver-standard.md)

- **A new device, step by step: `docs/dev/new-device.md`** (the skeleton: `python -m tools.new_driver new <id> ...`,
  the Dev Tool's Check: `python -m tools.new_driver check <id>`). Keep the guide true when the process changes.
- **When a device is done: the DONE list in `docs/driver-standard.md`** (HA review, driver, UI in EN+HU,
  automations and API, simulation and e2e, the Dev Tool web UI, shipping). Check every point before calling a device
  done; anything missing is listed as missing.
- **Before any device is introduced, its Home Assistant feature set is reviewed first** (the integration's docs and
  code, as protocol knowledge only). The survey ends in a **capability table per model** (maker's datasheet, protocol spec,
  HA and others, the real device read only): shown to the owner before any code (`docs/dev/new-device.md` step 1). The
  same survey is due for every existing device, after the Xiaomi cameras (owner, 2026-12-09). "Teljes" / "100%" support means: everything Home Assistant offers for that
  device is covered (more where it makes sense), and every feature is visible and settable in the UI (not only in the
  driver, the tests or the simulation). Anything less is not done, even if it works.
- **The drivers' and models' table** (`docs/driver-status.md`) is made by `devtool/python/status_table.py --write`
  from the repository; what only a person knows (tried on a real device, footnotes) is in
  `docs/driver-status.json`. Make it again whenever a model, a test or a feature changes (a test checks it).
  Its "Scene" and "Automation" columns come from each model's channel model on its mock
  (`automations.scene_support` / `automation_support`); what automations miss is listed under the table.
  **Every device is followed there, the planned ones too:** a device enters the "The next devices" list of
  `docs/devices-and-features.md` when it is planned (the table's "Planned devices" part comes from it), and moves
  into the main table with its models when its driver is made.
- **Tried on a real device is a status, not a condition** (many devices are not at hand): the feature list says per
  row whether it was tried from the UI on a real controller with a real device; the manifest's `quality` follows it. The feature lists and what is still missing live in `docs/devices-and-features.md` (every row
  has an id to refer to); keep it up to date.
- **A device feature is only done when it can also be tried simulated:** a simulated device (the driver's mock, added
  with "Add a simulated device" on a controller) that has the feature can be added, and the feature works on it
  in the UI. Every model/mode a feature needs (e.g. a Shelly 2PM in the cover profile, a dimmer, an i4) is offered as
  a simulated model.
- **Every simulated device model has an e2e smoke test** (`tests/e2e_smoke.py`): it is added from the UI as a
  simulated device and each of its main features is tried once there (one check per feature, e.g. an air
  conditioner's mode and louvres, a cover's position, a swing's start and stop).

- Every device gets our **own driver** in the standard layout (`drivers/<id>/`: protocol.py, connection.py, driver.py,
  mock.py, diagnostics.py, __main__.py, manifest.json, models.json, strings.hu.json, fixtures/, NOTES.md + NOTES.hu.md). Other
  projects' code (Home Assistant, openHAB, Zigbee2MQTT, Z-Wave JS, ESPHome; local shallow clones in
  `../reference/`) is a source of ideas and protocol knowledge only: never copy it, never depend on it.
  Libraries and tools are another matter: a package (e.g. tinytuya, av) or a program (e.g. go2rtc) may be used as a
  dependency if its licence fits MIT, pinned to an exact version and shipped with the installer or our own automatic
  update: it never updates itself or from upstream on its own (adding one needs the owner's yes, as any download).
- Before a new integration: compare how the others solve it (manufacturer docs → their code → their issues) and
  write the comparison into the driver's NOTES.md.
- Capabilities come only from `drivers/_core/catalog.json` (it may only grow); values are checked there, not by hand.
- Every driver brings a mock; the general driver test runs on every driver folder.

## Shared Perecix release workflow

The shared maintainer workflow is `../perecix-internal/kozos/ai-kiadasi-folyamat.md`. Read it before maintainer development or release work, together with the product-specific instructions. Use the Perecix Deploy MCP for authorized releases. If the private guide is unavailable, follow the public contribution documentation for ordinary development and do not initiate a Perecix release.

## Finding the shared guide on a fresh checkout

- Private maintainer repository: [perecix-internal](https://github.com/gyorgyreti/perecix-internal.git).
- Canonical [shared guide on main](https://github.com/gyorgyreti/perecix-internal/blob/main/kozos/ai-kiadasi-folyamat.md).
- If the sibling checkout is missing, an authorized maintainer can read the exact guide using authenticated GitHub access. If a local checkout is needed, clone the private repository into the parent workspace as `perecix-internal` (from that parent: `git clone https://github.com/gyorgyreti/perecix-internal.git perecix-internal`), only with the owner's permission and existing authorized access. Never overwrite an existing folder or unknown checkout, disclose credentials, or bypass a missing permission. If the private guide cannot be obtained, stop maintainer release work; public contribution remains possible.
