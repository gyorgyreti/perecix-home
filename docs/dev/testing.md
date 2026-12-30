# Testing

[Magyar változat](testing.hu.md)

There are two kinds of test runs. The **quick test** runs after every change; the **full test** runs only when the
owner asks for it. Nothing here touches a real device or the running dev stack: the e2e tests start their own
throwaway Perecix Home with simulated controllers.

## Setup (once)

```bash
python -m pip install -r requirements-dev.txt
python -m playwright install chromium     # the browser for the e2e tests
npm install                               # the web UI and the Dev Tool
```

Use the project's virtual environment if you made one (see [CONTRIBUTING](../../CONTRIBUTING.md)). On Windows,
set `PYTHONIOENCODING=utf-8` if a script fails on printing a Hungarian letter.

## The quick test (every change, at most 30 s)

```bash
python tests/quick.py --models "<the simulated models you work on>"
```

In parallel it runs:

- the fast unit test modules (every `tests/test_*.py` except those in `SLOW`, see below);
- the linter, `ruff` (rules in `pyproject.toml`; the code stays free of its findings);
- the e2e quick smoke: sign-in, the overview, one switched simulated plug, and each model named in `--models`
  (names exactly as in models.json and `MOCK_DEVICES`).

`--no-e2e` runs only the unit tests and ruff. `--also test_x` adds a slow module when your change is in its area.
The CI (`.github/workflows/ci.yml`) runs ruff, every unit test, the TypeScript check and build, and the e2e quick
smoke and the Windows controller tests.

CI runs on branch and tag pushes, pull requests and manual dispatch. Only pushes to branches matching
`deploy-home-source/**` are excluded. Reserve these branches for individual checks dispatched via `source.yml`.

A UI change also gets the TypeScript check, a build and a look at a screenshot:
`npx tsc --noEmit -p central`, `npm run build`.
The e2e serves the built UI, which also bundles the drivers' `models.json`, `manifest.json` and `strings.hu.json`:
when the build is older than any of these or of the TypeScript, the e2e's first check fails and says which file is
newer (`tests/ui_build.py`). A new Hungarian text, a new field or a fix in the UI is tried only after `npm run build`.

## The full test (only when the owner says so)

```bash
python tests/full.py                          # every unit test (a few minutes)
python tests/e2e_smoke.py --headless          # every device and feature in the UI (several minutes)
python tests/e2e_devtool.py --headless        # every driver and model in the Dev Tool (several minutes)
```

Propose it before a release or before committing a bigger feature, and say why.

## Running one module or one model

```bash
python -m unittest discover -s tests -p "test_acme_driver.py"
python tests/e2e_smoke.py --quick --headless --models "Acme P1 smart plug"
python tests/e2e_devtool.py --headless --drivers acme --only live
python -m tools.new_driver check acme
```

`python -m unittest test_x` from the root does not find the modules: use `discover -s tests -p ...`, or set
`PYTHONPATH=tests`.

## What runs on a driver by itself

| Test | Checks |
|---|---|
| `test_driver_rules.py` | the catalogue only grows; every driver: strings (`name`, `errors.unreachable`), the same error codes in both languages, no Hungarian text in the English files and code, a `difficulty`; it reads its state from its own mock, starts no thread there, and imports no third-party package at module level; the mock link has the real link's methods; diagnostics hold no secret |
| `test_devtool.py` | the Dev Tool's Check passes on every repository driver; the editor's JSON schemas are current |
| `test_contributed_drivers.py` | a folder outside the built-in list is found, loaded, added by address, commanded and simulated |
| `test_simulated_devices.py` | every driver is offered as a simulated device with its models |
| `test_pairing.py` | the driver folder is shipped to the controllers |
| `test_e2e_coverage.py` | every model of every models.json has an entry in `tests/e2e_smoke.py` `MOCK_DEVICES` |
| `test_status_table.py` | `docs/driver-status.md` is what `status_table.py` makes, and every driver has a feature-list section |

Your own `tests/test_<id>_driver.py` covers the protocol, the real connection (against a local server around the
mock) and the driver on every model.

## The e2e tests

- `tests/e2e_smoke.py` starts its own Perecix Home (`tests/e2e_stack.py`: its own folder and ports, a test admin,
  simulated controllers only) and stops it afterwards. `--url http://127.0.0.1:8795/` runs it against your running
  dev stack instead. That needs `GEORGE_HOME_USER` and `GEORGE_HOME_PASSWORD`.
- Each `MOCK_DEVICES` entry is added **from the UI** as a simulated device, and its check function tries each main
  feature once. The UI runs in English, so look for controls by their English labels.
- `--keep` keeps the stack's folder (its logs) for a look; `--slow 400` without `--headless` lets you watch it.
- **The simulated network** (`--models "Simulated network"` in the quick smoke): each `SIMNET_DEVICES` entry is put
  on the simulated network from the add-device dialog, shows in "Most látható" with its "Szimulált" mark and its
  difficulty, and is added through its driver's own pairing, by the entry's last field: `key` (the local key it
  shows), `key35` (the same over the real local link, protocol 3.5), `cloud` (the key from the simulated Tuya cloud),
  `password` (refused first, then the device password), `button` (refused until the bridge's button is pressed),
  `code` (the code on the TV's "screen"), `account` (refused first, then the account the manifest names, or a key
  alone). Each is removed at the end. A driver with a new kind of pairing adds an entry, and a branch when none fits.
- **The assistant and the own AI** (`--models "Assistant and AI"` in the quick smoke; always in the full run): on
  the simulated plug the assistant's window (a nickname given in the UI, typed commands, a suggestion, "did you
  mean", the device link, a phone), the admins' AI access tab, and on the throwaway stack only (it turns on two-step
  sign-in) an AI token's approval card and the own-AI wizard with a simulated MCP request.
- **The own AI on the phone** (`--models "Own AI on the phone"` in the quick smoke; always in the full run): the
  wizard's phone ways (remote access off: why it is needed; on, answered for the page: the address and the steps),
  and an app signing in (OAuth) with a loopback return address: the consent page, the code, the tokens, an MCP
  request, the connection listed as the phone's.
- **Voice satellites** (`--models "Voice satellite"` in the quick smoke; always in the full run): two simulated ones are
  added on the page, a sentence is said to one of them, and only that one answers, about its own room; muting, a broken
  connection, removal.
- **The assistant's voice** (`--models "Assistant's voice"` in the quick smoke; always in the full run): with the
  browser's speech simulated, the cloud recognition's consent, a spoken command carried out and marked, an uncertain
  one put in the box with tips, an answer read out, the voice picker.
- **The own AI in the chat** (`--models "AI in the chat"` in the quick smoke; always in the full run): the assistant's
  "AI" button set up with a simulated local model (an OpenAI-compatible server in the test), the connection checked,
  both modes and their marks, the AI's action under the AI rules, a Claude app's step shown in the chat.
- `tests/e2e_devtool.py` starts the Dev Tool's dev server (`npm run dev:devtool`, port 5180) when it is not running.
  The first load of the browser's Python takes up to a few minutes.

## Slow modules

`SLOW` in `tests/quick.py` lists the unit modules left out of the quick test (they start servers or wait for
timeouts). If your module makes the quick test slower than 30 s, add it there and run it with `--also` when you
work in its area.

## Rules for tests

- Never use a real device in an automatic test. Use the mock, or a local server around the mock on 127.0.0.1.
- No real keys, IP or MAC addresses, serial numbers or e-mail addresses in fixtures or tests. Use made-up values
  (`192.0.2.x`, `AA:BB:CC:00:00:01`, `@example.com`).
- A test must clean up after itself: temporary folders, threads, servers.
