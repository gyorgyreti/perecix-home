# Plugins

[Magyar változat](plugins.hu.md)

A plugin is a larger part that not every home needs: an outside program (the GitHub Copilot runtime), a model, a
set of Python packages, a data file, a mod. It is not in every controller's update. An admin turns it on under
**Admin → Plugins**, and Perecix Home sends it through its own update channel to the controllers that need it. A
plugin never downloads anything from upstream at run time, and it never updates itself: its version is the George
Home release's.

The code: `controller/plugins.py` (the standard, the checker, a controller's store), `server/plugins.py` (where each
plugin goes, turning on and off, the packages), `server/routes/plugins.py` (the admin API),
`devtool/python/build_plugins.py` (the packages), `central/src/components/PluginsPanel.tsx` (the page).

## The definition

`plugins/<id>/` holds:

| File | What it is |
|---|---|
| `plugin.json` | the definition (below) |
| `strings.hu.json` | its Hungarian texts: `name`, `description`, and `settings` (one label per setting) |
| the licence file | the text named by `licence.file` (e.g. `LICENSE.md`) |
| `packages.json` | made by the build: the SHA-256 and size of each machine type's package (do not edit) |
| other files | anything a `{"file": …}` source names |

`plugin.json`:

| Field | Values |
|---|---|
| `id`, `name`, `description`, `version` | the id (lowercase, `-`), the English name and description, an integer |
| `kind` | a list of `program`, `python`, `data`, `mod` |
| `provides` | what it adds: `ai_provider`, `driver`, `voice`, `speech`, `tts`, `test` |
| `criticality` | `essential` (on every controller; a controller missing one does not take the central role while another has them all) or `optional` |
| `runs_on` | `central`, `where_needed` (a controller with a device of a driver in `provides.driver`) or `every_controller` |
| `stage` | `stable`, `experimental`, `deprecated` (cannot be turned on any more) |
| `access` | what it may do: `internet`, `local_network`, `files`, `runs_program`, `own_code` |
| `licence` | `{name, file, accept}`: `accept: true` means an admin accepts it at the first install |
| `requires` | `os` (`{"darwin": ">=14"}`), `machine`, `app` (Perecix Home version), `plugins` (`{"other": "*"}`), `resources` (`memory_gb`, `disk_gb`), `hardware`, `network` (`internet`) |
| `conflicts` | plugins it cannot be on together with |
| `settings` | `{key: {type, default, label, …}}`; types: `string`, `boolean`, `integer`, `number` (`min`, `max`), `enum` (`values`) |
| `sources` | per machine type (`macos-arm64`, `macos-x64`, `linux-arm64`, `linux-x64`, `windows-x64`) or `any`: `{"file": …}` from the folder, or `{"url", "sha256", "extract": "tar"/"zip", "strip", "into"}` |
| `python` | pinned packages (`name==version`), installed as wheels for each machine type into `site-packages/` |
| `size` | `download_mb`, `installed_mb` (shown on the page) |

A `python` plugin needs the controllers' Python (`controller/plugins.py` `PYTHON`); a controller with another one
gets the reason instead. The checker (`controller/plugins.check`, run by `tests/test_plugins.py` on every plugin)
tells what is wrong in a definition.

A program's licence may forbid changing it: then its archive goes into the package as published (Copilot's runtime
does so), and the code that uses it unpacks it on the machine.

## Building the packages

```
.venv/bin/python devtool/python/build_plugins.py copilot                      every machine type it has sources for
.venv/bin/python devtool/python/build_plugins.py copilot --platform macos-arm64
```

The build downloads each source from its pinned address and refuses one with another SHA-256 (downloads need the
owner's yes first), installs the pinned Python packages for the target, and writes
`dist/<platform>/plugins/<id>-<sha16>.tar.gz` and `plugins/<id>/packages.json`. The same inputs give the same bytes.
The packages of a release go to the project's release host (GitHub Releases, tag `plugins`); a central that lacks
one fetches it from there and checks its hash against `packages.json`.

## How a plugin reaches a controller

1. An admin turns it on (with the plugins it needs and their licences). The central keeps it in `plugin_state`.
2. With each heartbeat a controller tells its facts (operating system, machine, Python, memory) and its installed
   plugins (`system.plugins`). Only a controller that tells this gets plugin messages: an older one would close the
   link on an unknown message.
3. The central plans for each controller: install, keep, remove, not here, or not possible (with the reasons). It
   offers a package (`plugin_offer`), the controller asks for it in 512 KB pieces (`plugin_chunk_request`,
   `plugin_chunk`), checks its SHA-256 (and, once [releases are signed](releases.md), that its own release names it), unpacks it into `<data>/plugins/<node>/<id>/<sha16>/` and switches to it at
   once. A plugin turned off is removed (`plugin_remove`).
4. The code that uses a plugin finds its folder with `controller.plugins.Store(folder).path(id)`, and makes its Python
   packages importable with `activate_python(path)`.

A turned-on plugin that should run on the central but is not there (yet) is told in a bar on every page.

## Definition of done

- [ ] `plugin.json` passes the checker; `strings.hu.json` has the name, the description and every setting's label.
- [ ] Its licence is in the folder; `accept: true` where the licence asks for consent; the notices (`NOTICE.md`) name it.
- [ ] Every source and Python package pinned; `packages.json` built for the machine types it supports.
- [ ] The code that uses it tells when it is off or on its way (in both languages) and does not fail without it.
- [ ] Its tests skip, not fail, where it is not installed.
- [ ] Tried on a real controller: turned on, installed, used, turned off and removed.
