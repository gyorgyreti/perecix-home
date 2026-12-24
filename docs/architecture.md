# Perecix Home – architecture

[Magyar változat](architecture.hu.md)

Nov 23, 2026

## Overview

Perecix Home is a smart home system that runs locally: one **central** and several **controllers** (edge), without internet or a monthly fee. The central gives the web UI, the user management, the permissions, the scenes and the automations. The controllers handle their own devices in the homes.

Design principles:

- **Local operation:** every decision is made on the central, and it works without the cloud. The exception is the group of devices reached through a maker's cloud.
- **The central is a role:** every Pi is a controller with its own devices, and any of them can take over the central's role. The first Pi installed starts with it (now: "Home 2", 6 lamps and 3 switches); if it drops out, a standby controller takes over in a few seconds.
- **Every connection is made outwards:** the controllers connect outwards to the central (WebSocket), and for remote access the central builds a tunnel outwards to two relay servers. No open port or router setting is needed anywhere.
- **Few dependencies:** the server is the Python standard library + cryptography + `websockets`, the data is in SQLite; the UI is React 18 + MUI 6 built with Vite, served by the central.
- **Access at every level:** the central checks the permission at every request and at every automation run.

## System overview

![system overview · central, controllers, cloud, outside services](images/system-overview.png)

Every Pi runs the same node software (`node.py`): its own controller, and the central too if it holds the role. The browser reaches the central at home on the local address, from outside on `https://<home>.<domain>`; traffic from outside gets to the Pi through the relay, encrypted. The standbys get a copy of the central's database about every second. The central itself connects outwards only to the maker's cloud, the push servers, the user's mail server and the relays.

## Inside the central

The central is one Python process (`central.py --serve`), started by the node holding the role (`node.py`) as a child process, and stopped when the role is lost. In it run a multi-threaded HTTP server, a WebSocket server, background threads and one shared SQLite database guarded by a lock. Every change of state steps a `revision` counter; the browsers refresh on it, and it starts the data copy too.

| Module | Task |
| --- | --- |
| `central.py` | Putting the central together: the static UI (`central/dist`), WebSocket (`/edge`, `/browser`), command line, controller state, sessions, the data copy for the standbys, planned handover, backup and restore (`--restore`); it hands an HTTP request to its route in `server/routes` |
| `server/routes/` | The UI's HTTP API (`/api/...`) by topic (`account`, `admin`, `devices`, `camera`, `home`), each route with its access (public, signed in, admin) |
| `server/api_v1.py`, `server/openapi.py` | The public API (`/api/v1`) and its OpenAPI description made from the code |
| `node.py` | The node: its own controller, the voting service towards the other nodes, storing the data copy, starting and stopping the central |
| `cluster.py` | The configuration of the nodes that may hold the role, where each node's data is, the package of the central's data (copy and backup) |
| `remote.py` | Remote access on the central's side: registration at the relays, a tunnel to both, ending the TLS on the Pi |
| `relay.py` | The relay server (runs on a separate machine): forwards by SNI, identifies the homes, gives a test certificate in DEV |
| `accounts.py` | Users, roles, access and requests, notifications, Web Push, filtering the state by user |
| `automations.py` | Scenes, automations, alerts; a background thread checking every 2 seconds. Its parts: `automation_features` (what a device can do), `automation_rules` (constants, validators), `automation_checks` (the check before saving), `automation_runs` (running) |
| `mailer.py` | Sending email with the user's own account (Gmail, iCloud, Outlook, Yahoo, GMX or SMTP), with an encrypted password and an outgoing queue |
| `shared.py` | The shared HTTP handler, configuration, address checks, the controllers' system data (`system_info`, `clean_system_info`) |
| `errors.py` | One kind of API error (`ApiFailure`: HTTP status, error code, field errors) |

Ports in development, by node (HTTP / WebSocket / voting): Home 2 `8765` / `8767` / `8790`, Home `8775` / `8777` / `8791`, Holiday home `8785` / `8787` / `8792`; mock cloud `8766`; relays on `127.0.0.1` and `127.0.0.2`, `8443` (browsers), `8444` (homes), `8445` (registration). The browsers get a snapshot filtered by their own permissions on the `/browser` WebSocket; there is no polling.

Background threads:

- **Cloud watcher** (`watch_cloud`): reads the maker cloud's event stream (`/events`, SSE).
- **Automations** (`Automations._loop`): schedules, conditions, alerts.
- **Email queue** (`Mailer`): sends the outgoing mail, with retries. Beside it `Accounts` has its own delivery thread, which sends the notifications by email and push.
- **Data copy** (`replication_loop`): on a change, at most every second, and every 30 seconds without a change, it sends the database's snapshot to the standby controllers (about 530 KB, 190 KB compressed, about 10 ms).
- **Remote tunnel** (`remote.Tunnel`): keeps 8 waiting connections per relay while remote access is on.
- **Parent watcher** (`watch_parent`): if the node stops (even if it was killed), the central exits too.

## The controller (edge)

The controller (`edge.py`) handles one home's devices and keeps a single outgoing WebSocket connection to the central (`/edge?id=…`, with a Bearer token). It looks for the central among all the nodes that may hold the role, first where it was last, and follows only the central with the highest epoch: it refuses an older one, for example one that returns after a network split.

- **Heartbeat:** every two seconds, and at once on every change, it sends its devices' state, the results of commands and its own system data. The central confirms the results with an `ack` message. If no message comes for 7 seconds, the central treats the controller as offline.
- **Commands:** the central sends the queued commands in a `command` message. The controller carries them out and reports the result in the next heartbeat.
- **Request–response:** on the same connection the central asks for device history (`analytics_request`) and device settings (`settings_request`). The sound of an announcement (`media_clip`) goes to the controller this way too, before the play command.
- **Real devices** (`controller/real_devices.py`, the `RealDevices` class): beside the core (loading, polling, commands, state) there are separate parts by topic: `real_live` (live brightness, TV), `real_adding` (discovery, keys, adding, simulation, pairing), `real_handover` (removal, protection, handover), `real_cameras`, `real_settings`; the shared constants are in `real_common`.
- **Its own data locally:** the device history (35 days) and the device settings (pairing, auto-off, calibration) are in the controller's own SQLite files (`analytics.py`, `device_settings.py`). The central only asks for summaries.
- **System data:** version, platform, start time, CPU temperature (on Linux from `/sys/class/thermal`, otherwise `null`) and free disk space in %. The central checks it, keeps it only in memory and shows it to admins.

**Node:** the controllers that may hold the central's role (`config.json` → `cluster.nodes`) run as `node.py`: beside the controller they start a voting service, store the central's data copy (on a background thread, so that writing to the disk does not hold up the controller), and start the central when needed. `python edge.py --id edge-home-2` starts the first Pi installed (`central_edge_id`, now `edge-home-2`), which takes the role at start if nobody has it yet.

The devices are simulated for now (`mock_state.py`, `mock_weather.py`, and the mock packages under `packages/`: lamp, switch, weather station, Samsung TV). Real hardware (Zigbee, Shelly, Matter) is not connected yet.

## The central's role and taking it over

The central is not an appointed machine but a role, always held by one node. The standbys have the central's data too, so when it fails a standby takes the role over in moments; all of this is built on copying one SQLite file, without a separate database server.

1. **Data copy:** the central sends the whole database (users, sessions, rights, rules, secrets) to the controllers chosen as standbys; they confirm its sequence number. By default every node is a standby; an admin can turn that off, and then the copy is deleted.
2. **Noticing the failure:** the controllers lose the connection, and after `failover_seconds` (6 s in DEV) the standby with the freshest copy asks for a vote.
3. **Voting:** a node votes for it only if it has lost the central too, and the candidate's data is not older than its own; one vote per epoch. The role needs the majority of all nodes, so the automatic takeover works with at least 3 nodes, and an isolated controller never starts a second central.
4. **Takeover:** the winner raises the epoch and starts the central from the copy. The controllers and the browsers find it, and the sessions are kept.
5. **The old central:** if it returns and there is another central already, it starts as a controller. If it somehow still ran as the central, it steps back by itself on seeing the higher epoch.

After a takeover the new central waits 12 seconds for the controllers to reconnect, then notifies the admins of the controllers that did not return. **Planned handover** (the "Make this the central" button): the central stops the changes, sends the last state, waits until the target confirms it, then steps back; no data is lost.

| Event | Measured time (DEV, on one machine) |
| --- | --- |
| From killing the central to the new central | about 8 s (6 s of waiting + voting + starting) |
| Planned handover | about 6 s |
| Data that may be lost in an unexpected failure | the changes of the last 1 s or so |

## Remote access

From outside, `https://<home>.<domain>` reaches the home without any router setting. The central keeps connections outwards to the relays; the relay reads only the server name (SNI) and forwards the encrypted bytes, and the TLS ends on the Pi, with the Pi's own certificate.

- **Two relays:** the central keeps 8 waiting connections to each; if one drops out, the other carries the traffic. In production they run in two zones or at two providers, and DNS (or an anycast entry point) points to both.
- **Changing the central:** the name, the token and the certificate are in the database (`remote_access`), so the central taking over connects with the same address and a higher epoch; the relay accepts the higher epoch. Measured: back on the same address in about 7.5 s.
- **Inside the Pi:** by its path the request goes to the central's HTTP or WebSocket port, with a per-process secret and the browser's address added; headers of the same name coming from the browser are dropped first.
- **Registration:** the Pi proves itself with its serial number and the code on its label (only a device on the factory list can register), generates a key pair, and the relay gives it a random address of 16 characters. The address can't be chosen or changed; after "New address" the old one is never given out again. In DEV the relay signs with a test issuer of its own; in production Let's Encrypt gives the certificate (DNS-01).
- **Relays down:** at home everything goes on working on the local address; only access from outside stops.

## Data flows

![the path of a device command · browser, central, controller](images/command-path.png)

The central only queues the command; it succeeds only once the controller has confirmed it. If no result comes within 10 seconds, the command becomes `expired`, and the UI goes back to the confirmed state. One command per device can be in progress at a time.

The other main flows are built on the same thing:

- **State update:** every heartbeat that brings a change steps the `revision` counter; every browser gets the snapshot filtered by its own permissions.
- **Cloud device:** the central sends the command to the maker's cloud over HTTP, and its answer is the confirmation (200); it reads the state from an event stream.
- **Alert:** the automations' thread decides from the same state, then records a notification; the delivery thread sends it by push and email.
- **Data copy:** a change also wakes the copying thread; the snapshot (`replica`) goes over the controllers' existing WebSocket, and the standby confirms it with `replica_ack`.
- **Lost connection in the browser:** on a local address the page asks every node that may hold the role (`/api/ping`) whether it has the central, and moves to the one with the highest epoch; on a remote address it reconnects to the same address, because that moves with the role.

## Data model

The central keeps everything in one SQLite file: `george-home.sqlite3` on the first installation's node, `cluster-data/<id>/george-home.sqlite3` on the others. The same file is the standby's copy, and the central starts from it when the node gets the role. A device is identified by the `(target, device_id)` pair, where `target` is the controller's id or `cloud`. The tables are created and extended at start; there is no separate migration tool.

| Area | Tables | What it stores |
| --- | --- | --- |
| Controllers and devices | `edges`, `controller_names`, `simulated_controllers`, `device_settings`, `rooms` | Live connection (`seen`) and last report (`last_seen`), device list (JSON), shown names, the tokens of controllers made on the UI, device name and room |
| Commands | `commands` | Queued and sent commands: state (`queued`, `delivered`, `completed`, `failed`, `expired`), expiry after 10 s, error |
| Users | `users`, `user_preferences`, `user_widget_layout`, `sessions` | Email, name, salted password hash, role (`admin`/`user`), notification channels, view and widget settings; sessions as token hashes, expiring after 12 hours |
| Access | `grants`, `access_requests` | Level (`view`/`control`) for a whole controller (`device_id = ''`) or one device; requests and decisions |
| Notifications | `notifications`, `push_subscriptions`, `server_keys`, `mail_outbox`, `mail_settings` | In-app notifications, browser push subscriptions, the push signing key, outgoing mail, the mail account's encrypted password |
| Automation | `scenes`, `automations`, `automation_runs`, `central_settings` | Scenes, condition + actions (JSON), the last 200 runs, the location's coordinates |
| Central role | `cluster_state`, `cluster_nodes` | The present central, the epoch, since when and why (start, takeover, handover), the previous central; which controllers are standbys |
| Remote access | `remote_access` | On/off, the home's name and address, the relay token, the certificate and its key |
| UI | `ui_preferences`, `widget_layout` | Older, account-level settings (from before the per-user tables) |

Only in memory: the controllers' system data, the automations' watching of conditions and the counter of failed sign-ins. The controllers' own files (`mock-state/analytics-*.sqlite3`, `settings-*.sqlite3`) hold the history and the device settings. The nodes' state (seen epoch, vote) is in `cluster-data/<id>/node.json`, the copy's version in `replica.json`. Secrets outside the database: `dev-secrets.json`, `mail-secret.key`; the standbys get these too with the copy. The relays' shared register (home → token) in DEV is `relay-data/homes.json`.

## Permissions and security

There are two roles: the **admin** sees and controls everything, the **user** only what they got access to. The level of access is `view` or `control`, for a whole controller or one device; the higher of the two counts.

| What it protects | How |
| --- | --- |
| What the user sees | The central filters the state by user (`filter_state`) and writes the level beside every device. Only an admin gets the controllers' system data and the details of the central's role. |
| What the user may do | A level check at every command and change (`require`). An automation runs with its owner's present rights, so withdrawn access takes effect at once. |
| Sign-in | PBKDF2-SHA256 password hash with salt. The session cookie is `HttpOnly`, `SameSite=Strict`, 12 hours; `Secure` too with remote access. Sessions are in the database as token hashes, so they survive a restart and a takeover. After 5 failed tries in 15 minutes, by address and by email address, 429. |
| Identifying the controllers | A Bearer token per controller, compared in constant time. One connection at a time with one id. |
| Nodes among themselves | Voting and asking for the state use a shared key (`cluster_key`, without it derived from the controller tokens). Only a controller chosen as a standby gets the central's data copy (with the secrets). |
| Browser WebSocket | A valid session and matching `Origin` and `Host` headers are needed. The permission is checked again at every round. |
| Remote access | TLS end to end, the relay can't see into it. The home identifies itself at the relay with a challenge and response, the token is not sent. The central accepts a request from the tunnel only under the public name and with an HTTPS origin; the tunnel drops internal headers sent by the browser. |
| Network | Locally it takes requests only from local and private network addresses. In development the controllers can connect only from localhost; the UI can optionally be reached on a LAN address too (`--lan-address`). |
| Secrets | Controller tokens in `dev-secrets.json`; the mail account's password in the database with Fernet encryption, its key in `mail-secret.key`. Web Push goes only to the browser makers' known servers (VAPID/ES256 signature). The downloaded backup holds secrets, only an admin can ask for it. |

**Still missing for real use:** there is no TLS locally (the password and the cookie travel in the open on the LAN), no token rotation or two-step sign-in, the mock cloud's API is not authenticated, the relay registration is not yet authenticated by the code on the Pi's label, and the controllers can't run on separate machines yet.

## Web UI

The UI is a React 18 + MUI 6 + TypeScript single-page application in an npm workspace monorepo. After the build the central serves it as static files; it gets its data from REST calls and from the snapshots of the `/browser` WebSocket.

| Workspace | Content |
| --- | --- |
| `central/` | The central application: sign-in, overview, settings, admin page, automations, network map, Storybook |
| `shared/ui/` | Shared components and types: controller card and full view, device widgets and full view, history, device settings, theme, translations (hu/en) |
| `packages/*` | Device packages: every device type gives a definition (icon, widget, state text, actions) |
| `edge/frontend/` | A preview of the controller's own UI; there is no local API behind it yet |

Main elements:

- **Views:** the overview has cards or a map; the central keeps the choice among the user's settings (`overview_view`). The routes are hash based: `#/device/…`, `#/controller/…`, `#/settings`, `#/admin/remote-access`.
- **Device definitions:** the widget and the full view are built from the package's definition, so a new device type can be added without touching the rest of the UI.
- **Optimistic control:** the switch changes at once, marked "In progress"; the final state comes from the controller's confirmation.
- **Network map:** Cytoscape.js draws the lines and the groups, in a separately loaded bundle. The nodes are React elements above the canvas. Behind every controller there is a floor plan generated deterministically by our own code, behind the cloud a sky.
- **Showing a failure:** a bar at the top of the page when the live connection is lost, then an automatic move to the new central; for a missing controller a big red alert on the home page (name, last report, open). After an automatic takeover the admin sees the change of the central too; there is no message about a manual handover.
- **Central role card** (admin, in the controller's full view): standby on/off, "Make this the central", how fresh the copy is, and on the central downloading a backup.
- **Remote access** (admin page): a switch, the home's name, the address it got and the state of both relays. Over HTTPS the UI reaches the `wss://` WebSocket on the same address.
- **Push:** a service worker (`/sw.js`) and the browser's Push API.

## Automations, scenes, alerts

Every rule runs on the central, without internet. An automation = one condition + 1–20 actions; an alert is an automation whose action is a notification.

| Condition | When it holds |
| --- | --- |
| `time` | At a given time, on chosen days (5 minutes of tolerance, e.g. because of a restart) |
| `sun` | Sunrise/sunset ±180 minutes, computed from the location's coordinates (default: Budapest) |
| `device` | A device value: on/off, reachability, brightness, weather readings; "for at least N minutes" |
| `controller` | A controller goes offline, for at least N minutes |
| `system` | Admins only: a controller's CPU temperature or free disk space above/below a limit; it does not fire for an offline controller or a value that can't be measured |

Actions: setting a device, running a scene, a notification. A user can notify only themselves, an admin the admins or chosen users too.

How it works:

- **Checking:** a background thread goes through the enabled rules every 2 seconds (`tick`) and runs those that hold on a separate thread.
- **It fires once:** a condition fires once while it stays true; when it has changed back, it can fire again. A condition already true when the central starts does not fire; the exception is a takeover: there the alert of a controller still offline after the 12 seconds of waiting is sent, because it was still reachable under the previous central.
- **Fewer commands:** a scene sends only what differs from the wanted state, and waits for the confirmation (at most 12 seconds).
- **Log:** the result of every run is kept by device (the last 200).

Notification channels: the in-app list, Web Push and email with the user's own mail account (e.g. a Gmail app password), as the recipient has set them.

## Development, running, tests

In development everything runs on one machine: four nodes (Home 2, Home, Holiday home, PC; `central_edge_id` holds the central's role at start) and two relays. The configuration is `config.json` (with the `cluster` and `remote` parts); all the data (database, secrets, keys, logs, the nodes' copies, the relays' register) is in the `data/` folder (`data_dir`), and `tools/setup_dev.py` creates the secrets at the first start. The developer's own `run.py` restarts the windows.

| Task | Command |
| --- | --- |
| Starting the processes | `python edge.py --id edge-home-2`, `python edge.py --id edge-home`, `python edge.py --id edge-holiday-home`, `python relay.py --name relay-a`, `python relay.py --name relay-b` |
| The UI with a development server | `npm run dev` (Vite, port `5173`, a proxy to the central) |
| Build (with type checking) | `npm run build` → `central/dist`, which the central serves |
| Component samples | `npm run storybook` (port `6006`) |
| Python tests | `python -m unittest` in the `tests/` folder (58 tests): accounts, automations, controller data, mailer, migration, integration, the central's role (voting, copy, handover), remote access (SNI, identification, epoch, headers) |
| End-to-end test | `python tests/e2e_smoke.py`: Playwright + Chrome, clicks through the whole UI, and at the end restores the devices and the settings |
| Trying a takeover | `python tests/failover_smoke.py --browser`: on separate ports, with a copy of the database, it kills the central, measures the takeover, then gives the role back |
| Trying remote access | `python tests/remote_smoke.py --browser`: two relays, it kills one of them, then the central, and checks that the same address works |

The frontend has no unit tests of its own yet; the e2e test and the Storybook samples cover the UI.

## Limits and next steps

The system is now a development prototype: it runs on one machine, with simulated devices. A real installation needs these, roughly in this order:

1. **More machines:** the nodes on separate Raspberry Pis; the nodes' addresses instead of the present localhost ones, and the controller should not read its token from the shared database.
2. **Remote access in production:** a domain, two relays in two zones or at two providers, DNS, Let's Encrypt DNS-01, authenticating the registration with the code on the Pi's label, the Public Suffix List.
3. **Encryption and sign-in:** TLS locally too, token rotation, two-step sign-in.
4. **Real devices:** adapters for a Zigbee/Thread dongle and Wi-Fi relays (e.g. Shelly), on the pattern of the present device definitions.
5. **First start:** the Pi's own Wi-Fi, a setup wizard, a prepared Pi image (as in the user guide).
6. **Operation:** an update channel for the controllers, automatic backup (manual backup and restore exist already).
7. **Extensibility:** an open API and plugins.

Decided: the central stays SQLite based; the change of role comes from copying the whole database and epoch-based voting. Open questions: the relay's domain, provider and pricing; and how the browser gets from the remote address to the local one at home during an internet outage (an HTTPS page can't call a local `http` address).
