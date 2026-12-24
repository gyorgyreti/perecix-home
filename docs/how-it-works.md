# Perecix Home – how it works in detail

[Magyar változat](how-it-works.hu.md)

The former long README (until 0.88.0): how the UI, the controllers and the central work, in detail. The short
overview: [README.md](../README.md); for developers: [CONTRIBUTING.md](../CONTRIBUTING.md).

A home controller used from the browser: a central and controllers on your own machines (Raspberry Pi, Mac, Linux), local
device control without a cloud, remote access through a relay. The state of each device:
[docs/driver-status.md](driver-status.md).

## Frontend workspace

The frontend is an NPM workspaces monorepo. The Python central, the SQLite database, the edge authentication and the WebSocket service stay where they are; the React application uses them over the present REST/WebSocket interfaces.

Needed: Node.js and npm. From the project's root:

```text
npm install
npm run dev
```

This starts the React + MUI + TypeScript central UI at `http://127.0.0.1:5173`. The Python central and edge processes are still needed behind it; the Vite development proxy connects to ports `8765` and `8767` on localhost. After a build the Python central serves the static frontend in `central/dist` at the present `http://127.0.0.1:8765/` address.

- `npm run storybook` – Storybook at `http://127.0.0.1:6006`.
- `npm run dev:edge` – a separate preview of the edge UI, limited to localhost, at `http://127.0.0.1:5174`.
- `npm run build` – type checking and building the shared UI, the device packages and both frontends.
- `npm run test` – says that there are no frontend tests yet; the Python tests can be run separately, if you ask for them.

The edge preview uses the same `ControllerSurface` component and device packages (LED strip, smart plug, Shelly, Android TV) as the central, but it is only a preview for now: there is no local edge API, separate sign-in or LAN connection behind it. The edges still connect only to the central, on localhost. Control over the LAN needs a plan of its own with proper authentication and encryption; until then it is not allowed.

On the central's UI a device's state changes optimistically when the command starts, and an "In progress" mark shows the ON/OFF or brightness that was asked for. A lamp's brightness can be set between 1 and 100; 0 means off, and the value set stays until the next time it is switched on. The brightness slider can be used only when the lamp is on. The switch and the brightness slider can be used during their own command too: the device gets only one command at a time, and after the confirmation the latest requested states follow. Values in between may be left out; on an error the waiting values are lost and the UI goes back to the confirmed state. The other devices can be used independently of this; if a command is pending from another session, that device's controls are locked. Merely queueing an edge command does not count as success; the WebSocket confirms the result. When the connection is lost the state stays uncertain, and no new command starts until the live connection has confirmed the result again. There is no constant polling; state updates come over the WebSocket.

**Simulated devices (since 0.36.0):** the simulated controllers' devices are the drivers' own mocks (`simulated_devices.py`): the real driver code runs on the controller, only there is no device at the other end. They get them once, at the first start (`seed_for`): every simulated controller a **lamp** (Triones LED strip) and a **switch** (Tuya plug), the Home controller also a **faulty lamp**, a **living room TV** (Android TV) and a **weather station** (Ecowitt gateway), Home 2 six lamps and three switches. These are ordinary devices: they can be renamed, deleted (a deleted one does not come back) and handed over, and an admin can add more simulated devices to any controller in the "Connect a device" dialog. Their state is in memory: it is reset when the controller restarts. The former mock cloud and the infrared TV are gone. A starting device added to the list later (e.g. the weather station, 0.38.0) reaches a controller already in use at its next start; the deleted ones do not.

The devices show their own online/offline state too, independently of whether the controller can be reached. An offline device can't be controlled, and the UI shows its last known state; on an offline controller every device looks offline. The connection of the Home controller's **faulty lamp** lives for 20 seconds, then can't be reached for 10 seconds, and repeats this (it goes through the driver's real error path). A change of reachability does not change the lamp's ON/OFF state or brightness.

The Storybook has separate examples without a backend: the central application's sign-in and dashboard view, the edge preview, the shared controller/device components, the device packages (LED strip, switch, Shelly, Android TV) and the drivers' gallery. The samples use local fixture data only.

The workspaces: `central/` (the React central and Storybook), `shared/ui/` (shared components and data types, Screens), `edge/frontend/` (a separate edge app), `devtool/` (the driver editor for contributors), `packages/mock-switch/` (smart plug), `packages/led-strip/`, `packages/lights/` (several lamps on one device, e.g. Hue), `packages/climate/` (air conditioner, e.g. Gree), `packages/media-player/` (Cast), `packages/shelly/`, `packages/android-tv/` and `packages/weather-station/`.

### Device analytics

The devices' history is always stored by the **local controller**: every edge in its own SQLite file (`mock-state/analytics-*.sqlite3`). The central stores no analytics, it only asks for them on request (`GET /api/analytics?target=…&device_id=…&range=24h|7d|30d`):

- **Asking:** from the edges over the existing WebSocket (request–response).
- **Offline controller:** if the controller is offline the answer is 503, because the data is on it.
- **What the controller stores:** changes of state (ON/OFF, brightness, online/offline) and weather samples every minute, for 35 days. The aggregation is done on the controller too: buckets of an hour, 6 hours or a day in local time, weighted by exact time. Only the summary goes to the central.
- **Only real history:** a device's history gathers from when it was added (since 0.36.0 there is no generated, simulated history).
- **Showing it:** at the bottom of the full view, with a period selector, summary tiles and charts. The charts have tooltips with mouse, touch and keyboard, each has a table view, and they work in both the light and the dark theme. What is shown comes from the device package's `analytics` description: tiles and charts, with units. The reachability chart appears only if there was an outage.

### Device settings

The devices' settings are stored and applied by the **local controller** too (`real_devices.py`). The central stores none of them, it only passes them on:

- **API:** `GET /api/device-settings?target=…&device_id=…`, `POST /api/device-settings` (`values`), `POST /api/device-action` (`action`, `params`). They go to the edges over the existing WebSocket (`settings_request` / `settings_response`). 503 for an offline controller, 400 for a wrong value, with an error code per field (`errors`).
- **Who says what can be set:** the controller sends the description of the fields together with the values; the UI draws the form from it. The device package gives the labels and the hardware description (`hardware`).
- **Connection and actions:** the kind of connection (e.g. Tuya local protocol, Bluetooth LE, "Simulated"), address, last seen, firmware; actions: protecting the device and lifting that, downloading diagnostics.
- **UI:** the tabs of the full view: Control | Analytics | Settings (`#/device/<controller>/<device>/settings`). The widget's menu has a "Settings" item too.

### Users, permissions, notifications

The users are in the central's database (`accounts.py`). Registering needs an email address and a password of at least 8 characters; the name is optional.

- **First admin:** created at the first start with the password in `dev-secrets.json` and the email address `dev@george-home.local` (it can be changed with the `admin_email` key of `config.json`). The email address can be changed in the account settings. The language, order and widget sizes of the former single account go to the admin.
- **Roles:** the admin has access to everything, manages the controllers, the device settings and the users, and can give or take admin rights. They can't change their own role, and at least one admin must always remain.
- **Levels of access:** *view* (state, analytics) and *control* (commands too).
- **Two-step sign-in** (Account settings, `two_factor.py`): after the password, a 6-digit code from an authenticator app (TOTP, RFC 6238) or a recovery code usable once (10 of them, shown only once). Turned on and off with the present password; a code can't be used twice. The secret is in the database, encrypted with the mail key. If the phone is lost, the admin turns it off (on the user's page). The reasons of sign-ins (code needed, wrong code, recovery code) are in the event log.
- **Forgotten password:** the "Forgot your password?" link of the sign-in page sends an email with a link usable once and valid for 30 minutes (`#/new-password/<token>`; only its hash is in the database). The answer is the same if there is no such account; at most 5 requests in 15 minutes per address and per IP. After the new password every session of the account is signed out. If email sending is off, the mail goes only to the mock mailbox: then the admin helps.
- **Event log** (Admin → Event log, `event_log.py`, `GET /api/admin/events`): who switched or changed what and when – control and device settings, scenes and automations (those that run by themselves too), accounts, sign-ins (failed ones too, with the IP address) and the admin's actions. It can be filtered by kind, person, period and "failed only". Only an allowed list of fields goes in from a request, so never a password, key or token. It is in the central's database (it goes to the standbys too), for 180 days, at most 100,000 events. One's own layout, Screens, reading notifications and the live value during a drag are not logged.
  - A right given on a controller holds for all its devices, those added later too; a single device can get a higher level than that.
  - The central sends the user only what they have a right to, and checks every command and analytics request.
  - Device settings, renaming and deleting are admin actions.
  - The order, the widget size and the language are stored per user.
- **Asking for access:** after registering, a user sees nothing. They can ask for access to a whole controller or to some of its devices, to view or to control, with a message.
- **Admin UI** (`#/admin`):
  - approving (with a lower level too) or refusing open requests;
  - a tree of rights per user (None / View / Control, with a Save bar);
  - giving or taking admin rights, deleting a user.
- **Notifications:** the admins get one about a new registration or request, the user about the decision and a change of rights. There are three channels:
  - **In the app:** a bell with the number of unread notifications.
  - **Email:** the user can turn it off in the account settings. An admin sets the sending account on the admin UI's "Email sending" tab (`mailer.py`):
    - **Choices:** off (the default; mail goes only to the mock mailbox seen in the account settings), a known provider (Gmail, iCloud Mail, Outlook.com, Yahoo, GMX – email address + app password) or another SMTP server (server, port, STARTTLS / SSL-TLS / no encryption, user name, sender). Without encryption it shows a warning.
    - **On saving** the central signs in to the server (it sends no mail), and saves only after a successful check. The password goes into the database encrypted, the key is in the `mail-secret.key` file (don't commit it, `.gitignore` leaves it out).
    - **Sending** is from a queue kept in the database: after a temporary error it tries again in 1, 5 and 30 minutes and 2 hours, then marks it failed. The state and sending a test email are on the admin UI.
    - The links in the mails point to the "address of the UI" that was set (by default `central_url`).
  - **Web Push:** turned on per browser (VAPID key in the database, `central/public/sw.js`). It works only over a secure connection (localhost or HTTPS), not in the plain HTTP LAN mode. Only the browsers' push services (FCM, Mozilla, Microsoft, Apple) are accepted as an endpoint.

### Scenes, automations, alerts

All of them run on the central (`automations.py`), without internet. Everybody reaches them with the **Automations** button of the top bar (`#/scenes`, `#/automations`).

- **Who can do what:** everything has a maker and runs with the maker's rights. A plain user can switch only the devices they control, watch only the devices/controllers they see as a condition, send a notification only to themselves, and see/edit only their own. The admin sees everything (with the maker's name), can notify anybody and can share scenes with everybody; only an admin can set the location (sunrise/sunset). The central checks the rights again at the run: after a right is withdrawn the automation does not switch that device ("no access" in the log); a deleted user's scenes and automations are deleted too.

- **Scene:** the wanted state of several devices (lamp on/off and brightness, switch, TV on/off). At a run the central sends only the commands needed (it leaves alone what is already in the right state; it presses the TV's power button only when the state differs) and waits for the controller's confirmation. Scenes are run on the Scenes tab: one's own scenes are seen by their maker, shared (admin) scenes by everybody who can control all their devices.
- **Automation:** a condition + actions. Conditions: a time, sunrise/sunset (with an offset; computed from the location's coordinates, Budapest by default), a device's value (on/off, reachability, brightness, measured power – with "for at least N minutes"), a controller dropping out, a controller's state (admins only: CPU temperature or free disk space above/below a limit; it does not fire for an offline controller or a value that can't be measured); each can be limited to days. Actions: setting a device, running a scene, a notification (to myself; for an admin also to the admins or chosen users – in the app, by push and email as the recipient has set them).
- **Alert:** an automation whose action is a notification. A condition fires once while it stays true; if it goes back, it can fire again. When the central restarts, a condition that was already true does not fire again.
- Every run is logged (the last 200): who or what started it, and what failed on which device (offline, timeout etc.).

### Testing from another device on the local network (DEV)

By default every service can be reached only at `127.0.0.1`. For testing from a phone, a switch opens the central on the machine's LAN address too:

```text
python edge.py --id edge-home-2 --lan-address 192.168.0.10
```

- **What opens:** only the browser UI (HTTP on `central_port` and WebSocket on `websocket_port`), on the private network address given, not on every network card.
- **Who can reach it:** the central takes requests only from private network and local addresses, and accepts only a `Host` header for the address given. The edges can still connect only locally.
- **Encryption:** the connection is unencrypted HTTP, the password and the session cookie travel in the open on the network. Use it only for testing, on a trusted home network.
- **Firewall:** on Windows the two ports have to be allowed separately in the firewall, preferably only for the local subnet and on the private profile, for example: `New-NetFirewallRule -DisplayName "Perecix Home DEV (LAN)" -Direction Inbound -Protocol TCP -LocalPort 8765,8767 -Action Allow -Profile Private -RemoteAddress LocalSubnet`.

### Network map and the controllers' full view

- **Cards / Map:** chosen in the header of the overview; the central saves the choice per user (`overview_view` setting, cards by default). The map (`central/src/components/NetworkMap.tsx`) uses Cytoscape.js: in the middle the central's controller with its own devices, around it the other controllers with theirs. The nodes are real buttons above the canvas (the same icons as on the widgets, reachable with the keyboard too) and open the same full view as the cards. The map loads in a separate bundle, only when it is opened.
- **Floor plan behind the groups:** decoration only (`central/src/map/floorPlan.ts`, our own code): a random floor plan generated from a seed made of the controller's id, with more rooms the more devices the controller has.
- **A controller's full view** (`#/controller/<id>`): opened with the ⤢ icon on the controller's card or from the menu. It shows the connection (when it last reported) and the controller's devices; for an admin the controller's own data too (software version, uptime, processor temperature, free disk space). The edge sends these in the heartbeat, the central checks them and keeps them only in memory. The temperature appears only where the machine measures it (Raspberry Pi / Linux).
- **Any machine can be a controller:** a Pi, PC, Mac or another Linux machine, with the same software; there is no limit by kind of machine (any of them can take the central's role too, if it is a standby). The controller itself says what machine it runs on (`machine.py`): kind and model, operating system, memory, when the machine started, local IP address, and its ways of connecting (wired network, Wi-Fi, Bluetooth, Zigbee dongle, GPIO, HDMI-CEC: yes / no / not known). A simulated controller is marked "Simulated controller" (a flask icon), a real one gets its machine's icon.
- **Run log:** the controller keeps it itself (`controller_log.py`, `mock-state/controller-*.sqlite3`, for 90 days): when it started, how long it ran, whether it was stopped or ended unexpectedly (a power cut, a crash: then the time of the last sign of life is shown), and whether the machine restarted meanwhile. The "Run log" card of the full view asks the controller for it (`GET /api/controller-log`, admin).
- **Location:** the admin can write where the controller physically is ("Study, under the desk"); only admins see it (`POST /api/controllers/location`).

### Real devices: adding, protection, handover

Beside the simulated devices the controllers handle **real** ones too; for now Tuya Wi-Fi smart plugs, over Tuya's local protocol, without a cloud (`drivers/tuya.py`, with the `tinytuya` package). A real device is always handled by exactly one controller.

- **Discovery:** the controller only listens: Tuya devices announce themselves on the network over UDP (6666/6667) every few seconds, encrypted with a public key. The controller never sends anything to an unknown device. It remembers what it heard and when (the `sightings` table), so battery devices that rarely wake are seen too ("Seen before"). If the router gives a device a new address, the controller recognises it from its announcement and follows it.
- **Adding** (the controller's full view → **Connect a device**, admin): the groups of the list: seen now, seen before, key known (not seen yet), already added. If the device's local key is known (an uploaded `devices.json`), it is one click; if not, a step-by-step guide says how to get it once from the Tuya cloud (an iot.tuya.com project, linking the Smart Life account, `python -m tinytuya wizard`), then `devices.json` is uploaded or the key typed in. The controller tries the device before adding it (wrong key, no answer: a clear error message).
- **Where the key is:** only the controller handling the device stores it (`mock-state/devices-*.sqlite3`); the central keeps an encrypted copy (the `real_devices` table, encrypted with the mail password's key), so that the device can be handed over even if the old controller is offline. The UI and the central's API never give the key back.
- **Live state:** the controller asks the plug every 5 seconds (on/off, power W, voltage V, current mA); after two missed answers it is offline. Switching runs in the background, the controller's loop does not wait for it.
- **Protected device:** a device nobody may switch (e.g. the one a controller or the router gets its power from) can be protected when it is added or later in its settings. Both the controller and the central refuse to switch it, for automations too; a padlock shows it on the UI. No device is built in: protection is a device setting.
- **Handover to another controller** (the device's menu, admin): the window shows which controllers see the device (only these can be chosen) and what stays (scenes, automations, rights), gives a general warning if a scene or an automation uses it (the new controller does not necessarily handle it the same way), offers to let users with a right on the whole old controller go on seeing the device, and tells about the rules on the old controller (those do not move). How the handover goes (`device_directory.py`): the new controller tries the device, and only if that succeeded does the central rewrite every reference to the device **in one transaction** (name, layout, rights, requests, scenes, automations, waiting commands). The device's id does not change. During the few seconds of the handover the commands wait, then go to the new controller. At its next report the old controller sends the device's history to the new one and lets the device go; until then the central ignores it in the old one's report.
- **DEV:** a controller in the `real_edge_ids` list of `config.json` (`edge-dev`, shown as **Dev machine**, in Hungarian **Fejlesztői gép**) handles only real devices; the simulated controllers can add real devices too, because they run on the same machine (so a handover can be tried on one machine). API: `GET /api/devices/discover`, `POST /api/devices/keys`, `POST /api/devices/add`, `GET`/`POST /api/devices/handover`, `POST /api/devices/delete`.
- **Test:** `tests/test_real_devices.py` checks adding, a wrong key, protection, a change of address, handover (with an offline old controller too), a failed handover and removal with a fake plug (without a network or a real device).

**Android TV / Google TV** (`drivers/androidtv.py`, without an outside package, only `cryptography`): the controller talks to the TV as the Google TV remote on a phone does.

- **Discovery:** the TV does not announce itself, so every 30 seconds (and on Refresh) the controller asks one mDNS question (`_androidtvremote2._tcp`, `_googlecast._tcp`) on every IPv4 address of the machine, because on a PC the virtual network cards (Hyper-V, WSL) have an address too. The device's id is the TV's Cast id, so it stays the same after a change of address or name.
- **Pairing** (Connect a device → **Pair**): TLS on port 6467, with the controller's own RSA certificate per device. The TV shows a 6-character code, which has to be typed in. The controller itself catches a typing mistake (the code's first byte is a checksum), and then the code can be typed again; a wrong code needs a new one. API: `POST /api/devices/pair-start`, `POST /api/devices/pair-finish`.
- **Control:** a lasting TLS connection on port 6466. The TV itself reports whether it is on, its volume and the app in front. Buttons (`action: key`), app shortcuts (`action: launch`: YouTube, Netflix, Plex, Spotify) and the volume (`action: volume`, over Cast) can be sent. Turning on and off (`on: true/false`, scenes and automations too) goes by the state, so a toggle button never switches the wrong way. From deep standby, when the remote connection is no longer alive, the controller wakes the TV over its Cast service (8009).
- **Key:** the certificate is in the device's `key` field (JSON), and like a Tuya key it travels through the central encrypted: a handover needs no new pairing. If the TV forgets the pairing (e.g. a factory reset), the UI shows "Has to be paired again".
- **UI:** `packages/android-tv` (registry key: `tv:androidtv`, `resolveDefinition` looks at the `kind:driver` key first): a small and a medium widget, in the full view the "screen" (in the app's colour), a volume slider, app tiles and a remote.
- **Test:** `tests/test_androidtv.py` (protobuf, mDNS, pairing with a fake TV, a typing mistake, on/off by the state, waking over Cast, protection, handover).

### A controller on another machine: pairing, installing, automatic update

- **Adding one** (Add a controller → real machine, admin): the central gives a pairing code usable once (valid for 15 minutes) and a command to run on the new machine: `curl -fsSL http://<central>/install.sh | sh -s XXXX-XXXX`. The installer (`pairing.py`, `INSTALL_SH`) installs into the user's own folder (macOS: `~/Library/Application Support/GeorgeHome`, Linux: `~/.local/share/george-home`), with its own Python (`dist/<platform>/`: python-build-standalone and wheels), without a system-level change, and starts it as a service (launchd or a systemd user unit). With the code `controller_pair.py` gets the controller's id, its token and the central's certificate.
- **Windows (0.90.0):** on the "Windows" tab of the add window there is a PowerShell command: `irm "http://<central>/install.ps1?code=XXXX-XXXX" | iex` (the code is in the address because `irm | iex` takes no argument, and it runs no file, so the execution policy does not have to be touched). The installer (`pairing.py`, `INSTALL_PS1`) installs without administrator rights into `%LOCALAPPDATA%\GeorgeHome`, with the same structure and its own Python (`dist/windows-x64/`), and registers a hidden scheduled task that starts at sign-in (`GeorgeHomeController`). This starts `run.ps1` (`updater.RUN_PS1`, the twin of `run.sh`: the same 3 tries and going back, and since Windows has no launchd/systemd, it restarts the controller itself when it exits, for example after an update). The controller runs as the signed-in user while they are signed in. Removing it: `uninstall.ps1` (`-KeepData`: only the task and the processes, for reinstalling). Bluetooth on Windows goes through bleak's WinRT backend.
- **Runtime packages:** `devtool/python/build_runtime.py --platform <macos-arm64|macos-x64|windows-x64>` builds for any kind of machine on any machine: `uv` resolves `requirements-controller.txt` for the target platform (with the packages' own conditions), and pip downloads exactly those wheels. On Apple silicon macOS 14 is the oldest (because of `av`'s arm64 wheels). The finished package is in the central's `dist/<platform>/` folder; without it the central can't offer an update to that kind of machine.
- **Encrypted connection:** the controller connects to the central over TLS on port `websocket_port + 1`, and pins the central's certificate it got at pairing. The certificate is in the central's database, so a central taking over uses the same one.
- **Releases, version:** the `VERSION` file (semantic versioning, the rules are in `CLAUDE.md`, the changes in `CHANGELOG.md`). A release is two packages per kind of machine (`updates.py`): the **app** (the controller's files, a few hundred kB) and the **runtime** (Python and the dependencies, tens of MB). Both are byte for byte the same if the files are the same, so the SHA-256 is a stable id.
- **Installed folder:** `releases/<version>/app`, `runtimes/<id>/venv`, `current` / `previous` / `pending`, and `run.sh`, which the service starts (`updater.RUN_SH`).
- **Signed releases** (`release_signature.py`, [dev/releases.md](dev/releases.md)): the controller installs only a release signed with the maker's key, as soon as its own release holds a trusted key (`release_keys.json`; still empty now, so it is not turned on). The reason of a refusal is shown in the controller's full view.
- **Automatic update** (`updater.py`): if an installed controller reports an older version, the central offers the new one at once (`update_offer`). The controller asks for the packages in pieces (`update_chunk_request` / `update_chunk`, 512 kB) over the same encrypted connection, checks the SHA-256, unpacks it beside the running release, rewrites `current` and restarts. The runtime comes again only if it changed. The new release confirms itself when it reaches the central. If it does not reach it within 90 seconds (or does not even start), after 3 tries `run.sh` puts the previous one back, and never takes that version again. The central offers a failed download again after 2 minutes. The controller's full view shows the version and the state of the update.
- **Going back:** `run.sh` goes back to the previous release by itself only if the new one does not start or does not reach the central. The updater installs only a higher version; if a release that already works has a fault, the fixed code has to be released with a higher version number (for example 0.9.16), not by putting the central's version back.
- **Triones connection:** the controller keeps the LED's Bluetooth connection open for 10 seconds after the last control command, then closes it; reading the state in the background does not make this longer. It reconnects at a new command. While the connection is open, the HappyLighting phone app can't connect to the same device.
- **The central gives out what it runs itself:** it fixes its version and its app package at start (`updates.capture`), so files rewritten on the disk later do not become an update until the central itself runs them (in DEV: restarts). A central of an older version never sends anything backwards.
- **Updating the system on the UI:** when a newer version appears in the central's folder (`VERSION`), a 10-second countdown starts, and every signed-in user sees a red bar at the top of the page. Then the bar is blue (updating): the central saves that it is updating, asks the controllers not to take the role over for 90 seconds (`hold_failover` in the `ack`), then exits with code 75. On this the node restarts itself with the new code too, and takes the role again. The new central offers the version to the controllers. When every reachable controller reports the new version (at most 5 minutes), the bar turns green (updated), but only in a tab that saw the update. If a controller was not updated, the bar is orange and names it.
- **DEV, controllers running from source:** they have nothing to install. If the central runs a newer version and the controller's folder has this version too, the controller restarts and loads the code (on Windows `tee_run.py` restarts it at exit code 75, elsewhere `os.execv`). If the folder has another version, it only logs it. A machine that was installed before the updater existed has to be reinstalled by hand once more (a new pairing code in the controller's full view).
- **Test:** `tests/test_pairing.py` (code, package, installer syntax, encrypted connection), `tests/test_updates.py` (versions, packages, an update all the way between two temporary folders, a damaged download, confirmation, going back with `run.sh`).

### The central's role: standby, takeover, handover, backup

The "central" is not an appointed machine but a role. The very first Pi installed gets it, every Pi installed later is a controller, but any controller can take the role over at any time. So the central needs no special care: if it drops out, another controller carries on. Every controller (`node.py`) handles its own devices. The one that holds the central's role at the moment also starts the central beside it as a child process (`central.py --serve`). When the role is lost this child process stops, and the controller goes on running. The controllers that may hold the role and their ports are given by the `cluster.nodes` list of `config.json`. In DEV these are `edge-home-2` (8765/8767), `edge-home` (8775/8777), `edge-holiday-home` (8785/8787) and `edge-dev` (8795/8797), and their "voting ports" among themselves, 8790–8793. **In DEV the dev machine (`edge-dev`, formerly `edge-pc`) is the central** (`config.json` `central_edge_id`), so the UI is at **http://127.0.0.1:8795/** (on the LAN on port 8795); the Vite proxy and the e2e test use this too.

- **Data copy:** the central sends its whole database (users, rights, sessions, scenes, rules, mail settings and secrets) over the existing WebSocket to the controllers chosen as **standbys**. This happens after every change, at most once a second, and every 30 seconds without a change. The copy goes into the controller's `cluster-data/<id>/` folder. By default every controller that may hold the role is a standby; an admin can turn that off in the controller's full view, on the **Central role** card. When it is turned off, the controller deletes its copy.
- **Automatic takeover (failover):** if the controllers do not reach the central for `failover_seconds` (6 s in DEV), the standby with the freshest copy asks for a vote. It can take the role only with the votes of the majority of **all** controllers, so this works with at least 3 controllers. An isolated controller therefore never starts a second central. Every change of role raises the cluster's **epoch** number. The controllers always follow the central with the highest epoch, and an older central steps back by itself. As measured in DEV, about 8 s pass from killing the central until the new one can be reached (`tests/failover_smoke.py`). The last changes, about one second at most, may be lost.
- **The browser finds the new central:** if the live connection breaks, a "Connection to the central lost" bar appears at the top of the page. The page then asks every controller that may hold the role whether it has the central (`/api/ping`), and moves to the new address. The sign-in is kept, because the sessions are in the database too (as token hashes), so restarting the central signs nobody out either.
- **Alert:** a big red alert at the top of the home page shows when a controller can't be reached, with its name, the time of its last report and an "Open" button. After an automatic takeover the admin also sees on the home page which controller took the role, when and instead of which (there is no such message about a manual handover, which they started themselves). After a takeover the admin gets a notification too (in the app, by push and by mail), with the controllers that can't be reached. The "controller offline" automations run on the new central too, if the controller does not report after the 12 s of grace.
- **Planned handover:** the **Make this the central** button in the controller's full view (admin, only for a reachable standby) hands the role over. The old central stops the changes, sends the last state, waits until the new central confirms it, then steps back. No data is lost, and the page moves over by itself.
- **The old central's return:** if the first Pi installed (`python edge.py --id edge-home-2`) starts when another controller is the central already or has fresher data, it starts as a plain controller. There is no "original" central to return to: if you want that all the same, it can get the role again with the **Make this the central** button in the controller's view.
- **Backup and restore:** in the central's full view **Download backup** saves the central's data into a single file (`/api/admin/backup`, admin only). **The file holds secrets**, so keep it in a safe place. Restoring, with the controller stopped: `python central.py --restore <file>`. The previous database stays under the name `.before-restore-…`.
- **LAN:** a controller taking over can be reached from a phone only if it was started with the `--lan-address` switch (`python edge.py --id edge-home --lan-address 192.168.0.10`). For this its own ports (e.g. 8775, 8777) have to be allowed in the firewall too.

### Remote access (relay)

The home can be reached from outside without any router setting: `https://<the home's name>.<domain>`. Every connection from outside gets to the Pi through a forwarding server, a relay.

- **How it works:** only the present central keeps waiting connections (8 per relay), outwards to both relays (`remote.py`), so it works behind CGNAT too. From the browser's TLS connection the relay (`relay.py`) reads only the server name (SNI), and forwards the encrypted bytes on one of the home's waiting connections. The TLS ends on the Pi, with the Pi's own certificate, so the relay can't see into the traffic. By its path the Pi passes the request to the central's HTTP or WebSocket port, with two headers: a per-process secret and the browser's IP address. Headers of these names coming from the browser are removed first.
- **Security:**
  - The home identifies itself to the relay with a challenge and response, the token never goes over the network.
  - The registration runs over TLS, and only a device on the factory list can register: the Pi proves itself with its serial number and the code on its label (in DEV `python -m tools.dev_factory` makes these, the relays know the code's hash).
  - The relay gives the address: 16 random characters, which can't be chosen or changed, because certificates go into public logs, and a chosen name would open the way to abuse. The **New address** button asks for a new address; the old one ends for good and is never given out again.
  - The central accepts a request from the tunnel only under the public name and with an HTTPS origin; the cookie is `Secure` then.
  - For failed sign-ins it gives a 429 error after 5 tries in 15 minutes, per address and per email address (this holds locally too).
- **Traffic:** the remote traffic is measured by the relays, not by the Pi, so it can't be forged from the home.
  - Every relay counts the bytes it forwarded itself, by direction (download: home → browser, upload: browser → home), tied to the device's serial number, so **New address** does not reset it. It keeps them by the hour, for 40 days (`relay-data/<relay>/usage.json`).
  - The billing data may lose at most 1% of the monthly traffic:
    - The relay saves every 10 seconds and at stopping, forced to the disk (`fsync`). It keeps the previous save as `usage.json.bak`, and loads from that if the file is damaged, with a log entry. So a crash or a power cut costs at most 10 seconds of traffic.
    - The copy outside the relay is made by `usage_backup.py`, run every hour (`--every 3600` or a timer). It does not copy a damaged file, and keeps the last 24 copies per relay. So losing the data folder or the machine costs at most 1 hour of traffic. Restoring, with the relay stopped: `python usage_backup.py --target <folder> --restore relay-a`. This never lowers a counter: by device and hour the higher value stays. In production another machine pulls the copies to itself (scp), so whoever breaks the relay can't delete the copies too.
    - Against a crash loop systemd limits the restarts (`StartLimitBurst=5`, `StartLimitIntervalSec=600`). After that the relay stays stopped, the traffic goes on the other relay, and an outside monitor reports the outage.
  - With its token the central asks both relays (`usage` operation) and adds them up by local days: `GET /api/admin/remote/usage`. The **Admin → Remote access** page shows the month's and today's traffic, a 30-day chart (as a table too), and the split by relay. If a relay does not answer, the UI says that its traffic is missing from the total.
  - The relay sees only bytes: it does not know what was in them (camera, state, page load).
- **Outage:**
  - If one relay drops out, the other goes on carrying the traffic.
  - If the central drops out, the controller taking over connects from the copied data (name, token, certificate) with the same name but a higher epoch. The relay accepts the higher epoch and drops the old central's connections.
  - Measured: about 7.5 s from killing the central it is back on the same address.
- **DEV:**
  - The two relays run on `127.0.0.1` and `127.0.0.2` (8443 for the browsers, 8444 for the homes, 8445 for the registration). Their domain is `georgehome.test`, their certificates come from a local test issuer (`relay-data/`).
  - Starting them in two windows: `python relay.py --name relay-a` and `python relay.py --name relay-b`.
  - Turning it on: **Admin → Remote access** → **Turn on**. The address appears with a QR code.
  - Trying it from a browser without changing the hosts file: `chrome --user-data-dir=%TEMP%\gh-remote --host-resolver-rules="MAP *.georgehome.test 127.0.0.2"`. The browser warns because of the test certificate, but you can go on.
- **In production (not ready yet):**
  - two relays in two zones or at two providers, on port 443;
  - DNS: `*.<domain>` → the relays;
  - the certificate is issued by Let's Encrypt (DNS-01, the registration API puts in the TXT record);
  - the factory device list in the relays' shared database (in DEV the `relay-data/devices.json` file);
  - the domain goes on the Public Suffix List.
- **Test:** `python tests/remote_smoke.py --browser`, isolated in the same way as the failover try.

### Public API (v1) and tags

- **Authentication:** a personal token from the account settings (`Authorization: Bearer <token>`, with read or control rights).
- **Description:** `GET /api/v1/openapi.json` – OpenAPI 3.1, generated entirely from the code (`openapi.py`): the endpoints register themselves in the router (`api_router.py`, `api_v1.ROUTER`), the command schemas come from the capability catalog. **Per device too:** `GET /api/v1/devices/<id>/openapi.json` – the device's own paths, with exactly the properties, value sets and actions the device accepts, with examples that can be tried (the examples send the device's present values).
- **Trying it on the UI:** `#/api` ("API (for developers)" in the device's menu, and beside the API tokens in the settings): Scalar shows the description, and "Test Request" sends a real request with the signed-in account. Scalar loads from the central (`central/public/vendor/scalar`, without a CDN), without telemetry or cloud features.
- **Devices:** `GET /api/v1/devices`, `/devices/<id>` (device → channel → capability, with the tags), `GET /api/v1/capabilities`, `GET /api/v1/events` (Server-Sent Events); command: `POST /api/v1/devices/<id>/<channel>/<capability>` (`{"set": …}` or `{"action", "args"}`), live value: `…/live`.
- **Tags:** free words on the devices (a room, an occasion, a situation: "Living room", "Christmas", "Empty house"), per channel on a device with several channels; the admin gives them (the device's menu → "Tags and channels…"). `GET /api/v1/tags`, `POST /api/v1/tags/<tag>` `{"on": true|false}`. A scene and an automation can switch by tag too, and a right can be given on a tag.

### Device packages and widgets

The overview shows the devices in a grid by location (by controller). Every device type comes from a package that exports a `DeviceDefinition` (`shared/ui/src/widgets/definition.ts`, made with `defineDevice`):

- **Widgets in three fixed sizes:** small (1×1 cell), medium (2×1), large (2×2). The package decides which it makes, but at least the default size (`defaultSize`) is required.
- **Full view (`FullView`), required:** every function of the device. It opens with the ⤢ button in the widget's header or from the menu, its address is `#/device/<controller>/<device>`. Clicking on the widget itself does nothing; a device action starts only from its own controls.
- **The platform's tasks:** the frame (icon, name, offline and in-progress marks, menu), queueing and confirming the commands, and handling offline. The package sends a command with `send(command)`, draws from the `device`, `online` and `pending` values, and can use the shared elements of `shared-ui` (`PowerSwitch`, `BrightnessSlider`, `InfoList`, `usePowerStatus`). It brings its texts in both Hungarian and English (`defineMessages`, `useMessages`); TypeScript reports a key missing in one of the languages.
- **Choosing the size:** the widget's "⋯" menu offers only the sizes the package made. The central stores the choice (`widget_layout` table, `POST /api/layout`), and it holds in every open browser. Choosing the default size deletes the stored value.
- **Commands:** devices with a channel model get a capability command (`{set: …}` or `{action, args}`, addressed to a channel and a capability); the old `{on}` / `{brightness}` command goes to the first channel. The central and the controller check the values with the same catalog.
- **Unknown device type:** gets a general fallback widget and a full view with the raw state.
- **Renaming and deleting:** in the menu of every location and device; deleting asks for confirmation. The central does not let controllers fixed in the configuration be renamed or deleted (403); their devices can be renamed and deleted.
- **Ordering:** the "Layout" button turns on an editing mode. The widgets can be dragged within their location, the locations by their handle, with mouse, touch or keyboard (Space, arrows, Space; `@dnd-kit`). The central stores the order (`ui_preferences` table, `POST /api/preferences`).
- **Language:** Hungarian and English, chosen in the account menu. The central stores it with the account; before sign-in the browser's language counts. The central's own error messages still come in Hungarian; refusals (403, 501) are shown in the chosen language.
- **Account settings:** from the account menu (`#/settings`): profile, password, notifications, access requests, API tokens; regional settings, sessions and integrations are only placeholders so far.

| Package | Small | Medium | Large | Default |
|---|---|---|---|---|
| LED strip (`led-strip`) | state, switch | switch, brightness, colour buttons | colour wheel, brightness, colour buttons | medium |
| Smart plug (`mock-switch`) | state, switch | – | – | small |
| Shelly (`shelly`) | name, power, switch per relay | relays side by side | every reading per relay | small |
| Android TV (`android-tv`) | state, switch | switch, volume | app buttons too | medium |
| Weather station (`weather-station`) | outdoor temperature, humidity | temperature, humidity, wind, rain | outdoor readings, indoors in one row | medium |
| Media player (`media-player`, Cast) | title, play/pause | cover, title, playback, volume | the same larger, progress, group members | medium |
| Lights (`lights`, e.g. Hue) | how many are on, all off/on | two lamps with switch and brightness | four lamps, "All on / All off" | medium |
| Air conditioner (`climate`, e.g. Gree) | room temperature, mode, on/off | + target temperature − / + | + modes, fan | medium |

In the "Devices" part of the Storybook every widget size and the full view of every package can be seen (`DeviceGallery`). `tests/e2e_smoke.py` checks the widgets, the change of size and the full views on the running system, in a real Chrome. While it runs it holds the real email sending (`POST /api/admin/mail/hold`, for at most 20 minutes, turned back at the end); until then new mail goes only to the mock mailbox, which the admin UI's Email sending tab shows as a warning.

The development environment is a **simulation**: the simulated controllers' devices are the drivers' mocks (see above), the real controllers handle real devices.

## Website

The public site is https://perecix.hu/home/ (from the `perecix` repository): an introduction, the device list, installation, and under `dev/` the developers' site with the editor (the build of `devtool/`).

## Development environment

Installing, starting (`python -m tools.dev`) and the tests are described in [CONTRIBUTING.md](../CONTRIBUTING.md).

## Old installations and renaming

**Moving an earlier installation over:** first stop **every** Perecix Home process, all the edges included, then run this once in the project's folder:

```text
python -m tools.migrate_controllers
```

On Linux `python3 -m tools.migrate_controllers`. The program moves the first built-in ids to `edge-home` and `edge-holiday-home`, keeps the tokens, states and commands, and does not overwrite data on a conflict. The `data/migration-backup-*` folder it makes is a backup: **it holds secrets too**, so don't share it, and see that access to it is protected, especially on Windows. If it is interrupted, don't restart the services until the data has been restored from the backup. On a new installation run the migration once after the first setup too, if the configuration still holds the former ids.

**Renaming a controller:** `python -m tools.rename_controller --old <old> --new <new>` replaces a configured controller's id everywhere: in the configuration, the secrets, the database and all its copies, the controller's own files and the `cluster-data` folder. Before that it makes a backup named `data/migration-backup-*`. It runs only with the system stopped. The simulated controllers had Hungarian ids until December 2026 (`edge-otthon`, `edge-otthon-2`, `edge-nyaralo`): `python -m tools.rename_controller --old-names` moves these over to `edge-home`, `edge-home-2` and `edge-holiday-home`, and `python -m tools.dev` does it by itself before it starts anything.

**Recovering from an interrupted migration:** keep every process stopped. In the latest backup's `manifest.json`, `databases` lists the backup file names belonging to the original database paths. First move the `new` files in `state_files`, if they were already made, into the backup folder, then copy every backup in `databases` back to the original path given there. Last, copy the backup's `config.json` and `secrets.json` to the `config` and `secrets` paths in `manifest.json`. The backup and every copy is sensitive; see to how they are kept and who can read them. After this the migration can be started again.

## How it runs on the dev machine

**Every Pi is a controller:** the same software runs on all of them; the one that holds the central's role at the moment also starts the central beside it as a child process (`central.py --serve`). The `central_edge_id` key of the configuration names the first Pi installed: started with this id, `edge.py` takes the role if nobody has it yet (in DEV `edge-home-2`, shown as **Home 2**, 6 lamps and 3 switches). If the central drops out, another controller takes its role (see "The central's role"). On the UI the present central is marked "Central", and it is in the middle of the map. If a user got no right on this controller, a "Central" node without devices is in the middle of the map.

**Controllers and devices:** the devices are shown under their **Controllers** once their controller has reported them. `edge-home` is shown as **Home (mock)**, `edge-holiday-home` as **Holiday home (mock)**. The controllers in the configuration are fixed (they can't be renamed or deleted); their devices can be renamed, offline too, and deleted. Controllers added on the UI can be renamed and deleted.

**Trying a new simulated controller:** after signing in give its name on the **New simulated controller** form, then click the button that adds it. The entry is offline at first. Copy the `python edge.py --id sim-...` command that appears into a **new, separate terminal**, in the project's folder (with `python3` on Linux). If you use your own `--config`, add the same `--config` switch to this command too. An edge that really started and connected goes online, and its two simulated devices appear (an LED strip and a plug from the drivers' mocks). `Ctrl+C` in the terminal stops this edge; the entry and the last reported state stay. The sign-in stays too after the central restarts or its role is taken over.

Adding it creates only a local simulated entry, it **does not connect a real Raspberry Pi**. The former rooms and assignments stay in the database unchanged, but the new UI does not use or show them.

**Stopping:** `q` or `Ctrl+C` in the `tools.dev` terminal; further edges started by hand with `Ctrl+C` in their own terminals.

`config.json` holds the ports, among them the local `websocket_port` (8767 by default), URLs, edge ids, the user name, the names of the secrets file and the database, and the `mock_state_dir` state folder (the controllers' local data). Add the `websocket_port` field to an older configuration of your own. File names are relative to the configuration file. After a change restart the processes concerned; the central's port and URL have to match. Another file can be given to the setup and every process with the `--config` switch. Changing the edge ids by hand needs a new secrets file: stop the processes, remove the old one safely, then run the setup again.

## Further tries

Trying a takeover of the central: it runs independently of the running DEV processes, on separate ports (+1000) and with a copy of the database. In the copy email sending is off and the push subscriptions are deleted. The test kills the central, measures the takeover, brings the old central back, then gives the role back to it. With the `--browser` switch it checks the UI in Chrome too.

```text
GEORGE_HOME_USER=<admin email> GEORGE_HOME_PASSWORD=<password> python tests/failover_smoke.py --browser
```

## How it works and its limits

- The edge connects to the central over a lasting WebSocket authenticated with its own token; on this it sends state and heartbeats, takes commands and sends results. It reconnects by itself after an outage. The browser connects to the separate local WebSocket port with a signed-in session and a checked origin, and gets live state updates; it tries again after losing the connection. Signing in and commands from the browser still go over REST; it asks for the state over REST only at start or after a connection error. The heartbeat sent on the connections is not a repeated HTTP request.
- The browser's live state is sparing, because with remote access it uses mobile data and relay traffic:
  - the first message is the whole state, after that only the change goes out (`{"$patch": {…}, "$edges": [...], "$removed": [...]}`): the top-level parts that changed and the controllers that changed, by id;
  - messages to the browser are compressed (permessage-deflate); there is no compression on the controllers' connection, because the replica is compressed already;
  - a controller's `last_seen` value is there only for one that can't be reached, and the standby copy's time (`replica_at`) in steps of 30 seconds, so these cause no message every few seconds;
  - a tab in the background for more than 30 seconds closes the live connection, and reconnects when it comes to the front. The timed requests of the admin pages pause in the background.
  - Measured on an open tab: the traffic went down from about 570 KB/minute to 1.2 KB/minute.
- An edge command gets its own id, a target and an expiry of 10 seconds; the central shows it as queued, delivered, completed, failed or expired. It does not repeat a delivery: if the answer is lost the command expires, and whether it was carried out is not certain. When the central restarts, pending commands become failed and are not repeated. A cloud command is a synchronous mock request; after a timeout its execution can't be proved.
- The central's SQLite database keeps the state of the edges, the last reported devices and the commands. The offline state is the last known value, not a fresh reading. The edges keep their own devices (the simulated ones too) in a separate SQLite file in the `mock-state` folder; the simulated devices' state is only in memory and is reset at a restart. The default state folder is left out of Git; if another place is set, this has to be seen to separately. When the central restarts the sessions end, and you have to sign in again.
- **Storage on a slow disk too:** every SQLite database is opened in WAL mode with `synchronous=NORMAL` (`storage.py`): a save writes to the end of a log file and does not wait for the disk. Measured on a hard disk, a save went down from about 230 ms to 0.01 ms, and carrying out a command from 1.3–3.4 s to 0.0–0.2 s; the difference is the same on an SD card, with less wear. In a power cut the changes of the last moment may be lost, but the database stays whole. The central keeps the controllers' heartbeats in memory and writes them out only on a change, on a disconnect and every 30 seconds. The data copy sent to the standby controllers gets an ordinary (not WAL) header, and the receiving side deletes the old log files (`tests/test_storage.py`).
- There is no event log, two-step sign-in, GPIO or Zigbee. On a real controller the Tuya smart plug (3.3), the Triones LED strip (Bluetooth), Android TV, Google Cast and Philips Hue can be added; Shelly (found over mDNS), Ecowitt and the Gree / Cooper&Hunter air conditioner (by address); Cast, Hue, Shelly, Ecowitt and Gree are experimental (they have not run on a real device yet).
