# Architecture

[Magyar változat](architecture.hu.md)

An overview for developers: the parts, the path of a command and of a state, where a driver fits, and where the
code is. The longer Hungarian description is in [docs/architektura.md](../architektura.md) (partly older).

## The parts

Perecix Home is a home automation system that runs on the user's own computers (a PC, a Mac, a Raspberry Pi). It
works locally, without a cloud and without a subscription.

- **Controller** (`edge.py`, code in `controller/`): runs in a home and handles that home's devices through the
  drivers. Every installed machine is a controller, and they are all equal.
- **Central** (`central.py`, code in `server/`): the web UI and its HTTP API, users and access rights, scenes and
  automations, the public API v1. The central is a **role**, not a machine: one controller carries it, and another
  one takes it over when that one fails (`controller/node.py`, `controller/cluster.py`). The data is one SQLite
  file, copied to the standby controllers.
- **Relay** (`relay.py`): remote access from outside the home without opening ports. It forwards encrypted
  connections by their server name (SNI).
- **Web UI** (`central/`, `shared/ui/`, `packages/`): React + MUI + TypeScript, built with Vite into
  `central/dist`, served by the central. It is available in English and Hungarian.
- **Dev Tool** (`devtool/`): a web app for driver contributors. It runs a driver folder in the browser's Python
  (Pyodide) on its mock, has an editor for a new driver, and runs the Check.
- **Drivers** (`drivers/`): one folder per device family, in a standard layout; `drivers/_core/` holds the shared
  base (catalogue, model, mock, discovery, schema checks).

Every connection is made outwards: controllers connect to the central over a WebSocket (with a token; TLS across
machines), and the central connects to the relays. Controllers on other machines are paired with a code and
installed by an installer. They **update themselves** to the central's version (`controller/updater.py`,
`server/updates.py`), which is why every commit that changes code raises `VERSION`. What they install can be tied to the maker's
signature ([releases.md](releases.md)).

## A command and a state

```text
browser ──HTTP──▶ central (server/routes/devices.py) ──queue──▶ WebSocket ──▶ controller (RealDevices)
                                                                              │
                     catalogue check (central, then controller)  ◀────────────┤
                                                                              ▼
                                                     DriverHost ─▶ YourDriver.execute() ─▶ connection ─▶ device

device state:  controller polls YourDriver.read_state() about every 5 s (push drivers return their cached state)
               ─▶ heartbeat (every 2 s, and at once on a change) ─▶ central ─▶ /browser WebSocket ─▶ the UI
```

- A command is `{address, set: {...}}` or `{address, action, args}`. The address is device + channel + capability
  + instance. The central only queues it; it is done when the controller confirms it. It expires after 10 seconds.
- A live value (a slider being dragged) takes a separate path: `live_write()`, latest value wins, no answer.
- The central and the browsers see only the **capability model** (`DeviceModel`): channels with catalogue
  capabilities and their state. Nothing driver-specific crosses the controller's boundary, so the UI, the
  automations and the API v1 work for a new driver without changes.

## Where a driver fits

- **Loading:** `drivers/_core/registry.py`. The built-in drivers are listed in `registry.BUILTIN`. Any other
  `drivers/<id>/` with a valid `manifest.json` and `models.json` is a **contributed driver**: found on disk, loaded,
  and given a device kind from its first model (`kind_of`). A folder that fails to load is skipped and logged; the
  controller goes on.
- **Adding:** a contributed driver's device is found by its manifest's discovery rules, or typed in by its address
  ("Hozzáadás cím alapján", add by address). The first pairing step gets `{"address", "ip"}`. The code is in
  `controller/real_adding.py`.
- **Simulating:** `controller/simulated_devices.py` makes any model of any driver a simulated device on its own
  mock (`registry.mock_parts`). This is how the e2e tests, demos and development work without hardware.
- **Shipping:** the central sends every `drivers/*/` folder with a manifest to the controllers
  (`server/pairing.py`, `driver_files`). Every other file a controller needs is listed in `pairing.APP_FILES`.
- **Dependencies:** a controller gets packages only from the installer or the automatic update
  (`requirements-controller.txt`, and the runtime packages made by `devtool/python/build_runtime.py`, which builds
  any machine type on any machine: macOS, Windows). There is never a manual step on a controller machine. A Mac, a
  Pi or a Linux machine installs with `install.sh`, a Windows PC with `install.ps1` (PowerShell, no administrator
  rights, a logon task running `run.ps1`).
- **UI:** the capability views (`shared/ui/src/capabilities/`) draw any device from its capabilities. Main
  capabilities go on the tile; `config` and `diagnostic` ones go in the full view. A driver's Hungarian texts come
  from its `strings.hu.json` (read when the UI is built).
- **Automations and API:** `server/automation_features.py` derives what a device can do in scenes and automations
  from its capability model. The API v1 (`server/api_v1.py`, OpenAPI in `server/openapi.py`) exposes the same
  capabilities.

## Where the code is

| Path | What |
|---|---|
| `central.py` | the central: static UI, WebSockets (`/edge`, `/browser`), command queue, sessions, replication, backup |
| `server/routes/` | the web UI's HTTP API by topic (`account`, `admin`, `devices`, `camera`, `home`), each route with its access |
| `server/api_v1.py`, `server/openapi.py` | the public API v1 and its OpenAPI description |
| `server/assist/` | the assistant: sentence templates (`sentences/hu.yaml`, `en.yaml`), Hungarian word forms, the engine |
| `server/ai_policy.py`, `server/ai_guard.py` | what an AI may do with each function; the gate's approvals, limits and stop |
| `server/accounts.py` | users, roles, access, notifications |
| `server/automations.py` (+ `automation_*.py`) | scenes, automations, alarms |
| `server/pairing.py`, `server/updates.py` | controller pairing and installer, `APP_FILES`, updates |
| `edge.py` | the controller's program (installed controllers start it from their release folder; it stays at the root) |
| `controller/real_devices.py` (+ `real_*.py`) | the controller's devices: loading, polling, commands, adding, cameras, settings |
| `controller/simulated_devices.py` | simulated devices from the drivers' mocks |
| `controller/node.py`, `cluster.py` | the central role: voting, takeover, replica |
| `drivers/_core/` | catalogue, model, driver and mock base classes, schema checks, discovery, shared protocol helpers |
| `drivers/<id>/` | one driver |
| `shared/ui/`, `central/`, `packages/` | the web UI |
| `devtool/` | the Dev Tool (web) and its Python (`devtool/python/`: skeleton, Check, simulator, status table, schemas) |
| `tools/` | developer commands: `python -m tools.dev` (the dev stack), `tools.new_driver`, `tools.setup_dev` |
| `tests/` | unit tests (`test_*.py`), the e2e tests (`e2e_smoke.py`, `e2e_devtool.py`), the quick test (`quick.py`) |
| `docs/` | documents; `docs/dev/` for developers (English, with Hungarian twins), the rest mostly Hungarian |
| `data/` | the dev stack's data (not in git) |

## The assistant

`POST /api/v1/assist` takes a sentence (Hungarian or English) and answers what it understood and did; it is the
public API's, so a web session and a personal token reach it alike. No language model: the sentences are hassil
templates in `server/assist/sentences/<language>.yaml` (both files have the same intents and answer keys, a test
checks it), and the names come from the user's own state (`vocabulary.py`): channel and device names, tags as
places, scenes, automations. A name's Hungarian forms ("a nappali lámpát", "a konyhában", "konyhai") are made by
`hungarian.py` (rules plus an exception list). The engine (`engine.py`) adds typo tolerance, asking back with
buttons, the previous device, and the rights: it sends each command through the same check as the web UI
(`routes.devices.device_command`), never switches a protected device, and with a read-only token only answers
questions. Each command it sends is in the event log with the source "assistant"; what the user typed is not kept.

`GET /api/v1/assist/suggestions/{language}` gives the sentences to offer while typing and a few examples, made
from the same vocabulary (`examples.py`; a test checks that the assistant understands each). An admin gives a
channel nicknames in its "Tags and channels" dialog (`aliases`, stored beside its tags); they are names like any
other. The web UI's window is `central/src/components/AssistantWidget.tsx` (a round button in the bottom-right
corner, full screen on a phone; the history stays in the browser).

Speech is the browser's (`central/src/speech.ts`, `AssistantVoice.tsx`): a microphone button recognizes one sentence
(the Web Speech API) and sends it as a typed one would be, marked as spoken and where it was recognized; an uncertain
one (confidence under 0.75) goes into the box to check, with the browser's other guesses. Where it runs is asked of
the browser (`SpeechRecognition.available` with `processLocally`): on the device when it can (or after downloading
its recognizer), in the cloud only after the user's yes in that browser (Chrome on a Mac recognizes Hungarian only
in the cloud), and as the cloud where the browser does not tell (Safari). Answers are read out with the browser's
voices when turned on in the window's menu (a voice picker, a cloud voice marked). The server gets text only.

A new sentence: add it to both language files, and a case to `tests/test_assist.py` (the sentence set).

## The user's own AI

An AI token (`server/api_tokens.py`, scope `ai`: it expires; made after a clear warning in the wizard, no extra check) is how a user's own AI
(the Claude app's connection, later an AI chat) reaches `/api/v1`. Every command it sends goes through the central's
gate before the controller (`central.py`: `ai_command`, `ai_steps`): the AI level of the function
(`server/ai_policy.py`: the catalogue's `"ai"`, the driver's option, what is plugged into a general output, an
admin's word; a protected device is never `allow`) decides — refused (403, with the rule and the device's page),
held for the user's approval (202; `server/ai_guard.py`, the approval card on every page; only the user approves,
with their own sign-in), or sent. A scene or automation takes its strictest step's level. The gate also holds the
limits per token, the emergency stop (a user's, or an admin's for everyone) and the event log (kind `ai`). An AI
sees each capability's level and only the catalogue's own properties of a state it may read; never a record field
(address, key, account). The web UI's own endpoints (`/api/ai/*` among them) never take a token, so an AI cannot
change its own rules or approve itself. `tests/test_ai_access.py` is a simulated AI client against a real central.

**MCP and the local bridge.** `POST /api/v1/mcp` (`server/mcp.py`) is the home as an MCP server for an AI token
only: JSON-RPC 2.0 over streamable HTTP, stateless (no server stream), tools for the home, devices (search, place,
paged), one device, controlling a function, scenes, automations and a request's approval state — each a thin call to
what the API already does, so the gate above applies. Claude Desktop reaches it through the local bridge
(`server/ai_bridge/`: a Node.js script with Node's own modules only, and its manifest), downloaded as a `.mcpb`
extension from `/api/ai/bridge.mcpb` with the central's address filled in; the token is typed into Claude Desktop.
An AI connection may be narrowed to asking only, and to seeing camera pictures or not (`options` of the token). The
wizard is in Settings → Your own AI. `tests/test_mcp.py` is an MCP client, directly and through the bridge.

**Proposed scenes and automations.** An AI proposes a new scene or automation, a change or a deletion
(`propose_scene`, `propose_automation`, `propose_deletion`; `central.py` `ai_propose`): the draft (with v1 device ids)
is checked as the editor checks it (`automations.check_scene`, `check_automation`) and against the AI levels, then it
always waits for its user's approval (`ai_guard`, kinds `scene_save`, `automation_save`, `scene_delete`,
`automation_delete`; a day). The user saves it as proposed or edited (an edited one is checked before it is taken)
on the Scenes or Automations page, where the proposal cards are; the saved one keeps the AI connection's name
(`ai_source`). Admins turn proposals off for every AI (`ai_policy.options`, `/api/ai/options`).

**The phone's way (OAuth through remote access).** Claude on the phone and on the web calls connectors from its own
cloud, so it reaches the MCP at the remote access address (`https://<home>.<relay domain>/api/v1/mcp`). The relay
passes the encrypted connection on (it reads only the TLS server name); TLS ends on the central, so device names and
commands cannot be read there. The app signs in with OAuth 2.1 (`server/ai_oauth.py`): an MCP call without a token
gets 401 with `WWW-Authenticate` pointing to `/.well-known/oauth-protected-resource/api/v1/mcp` (RFC 9728), the
central is its own authorization server (`/.well-known/oauth-authorization-server`, `/oauth/authorize`,
`/oauth/token`, `/oauth/register`). Only known AI apps' return addresses are taken (`KNOWN_APPS`: Claude's
callback; a loopback address for a program on the user's computer), by dynamic registration or by a client ID
metadata document on the maker's own site; PKCE S256 only. `/oauth/authorize` keeps the request for ten minutes and
sends the browser to the consent page (`#/ai-engedely/<id>`), where the signed-in user sees the app, where it
returns and the rights (the wizard's choice is offered), and allows it or not. The one-time code (five minutes)
becomes an access token (one hour) and a refresh token (30 days, rotated; an old one used again ends the
connection). The connection itself is an AI token (`options.via = "oauth"`): listed and disconnected like the
others, its expiry moved on at each refresh. Failed attempts are limited per address. `tests/test_ai_oauth.py`.

**The own AI in the chat.** The assistant's window has an "AI" button (`server/ai_chat.py`, `/api/ai/chat/*`): the
user's own API key (the Claude Messages API, or an OpenAI-compatible one: OpenAI, Gemini) or a model on the local
network (Ollama, LM Studio), called by the central with plain HTTP (no SDK); the key is kept encrypted with the mail
key and never given back. Modes: off, only when the assistant does not understand (`understood: false` in the
assistant's answer), every message. The chat has an AI connection of its own (an AI token, `options.via = "chat"`), and
every tool call runs the MCP's tools on that token's context, so the AI levels, approvals, limits and the emergency
stop apply as for the Claude app. A conversation is kept for half an hour, append-only (the model's blocks go back
unchanged). The chat also shows what the user's other AI connections did (`/api/ai/activity`). Tests with simulated
model endpoints: `tests/test_ai_chat.py`.

**GitHub Copilot in the chat (the default provider).** `server/copilot.py`: the Copilot SDK (`microsoft-copilot-sdk`)
drives GitHub's Copilot runtime. Both come in the `copilot` plugin ([plugins.md](plugins.md)), which an admin turns
on and which goes onto the central's own controller: the runtime's archive as GitHub published it (pinned
`RUNTIME_VERSION`, checked against the SHA-256 written in the module), unpacked by the SDK into the central's data
folder (`copilot/`) at the first use; the SDK itself never downloads (`COPILOT_SKIP_CLI_DOWNLOAD`). Without the
plugin the chat tells that it is off or on its way. One client in the SDK's "empty" mode (no
file, shell or web tools) runs on an event loop of its own; each conversation is a session with its user's own
fine-grained token (the "Copilot Requests" permission; `ghp_` tokens are refused) and only the MCP's tools
(`available_tools`), which run through the AI gate on the chat's AI connection. Tests: `tests/test_copilot.py` (no
GitHub needed).

**"Hé, Perec" (`server/voice.py`).** Two plugins on the central's own controller: `wakeword` (our model on
openWakeWord's feature models; `Features` computes the features itself, 80 ms steps, onnxruntime only) and `whisper`
(faster-whisper, small model). The listener (`Listener`, started and stopped by `central.py` `voice_watch` as the
plugins and the wake word plugin's settings say) reads the microphone (macOS AVFoundation through PyAV), scores every
step, checks a wake-up with Whisper ("did it hear Hé, Perec?", with the wake word as a hint), writes the command down and
hands it to `voice_answer` (the answer is said by the `piper` plugin's voice when it is on, `piper_say`, else the
machine's own): the assistant as a typed sentence, the user's own AI by their chat mode, as the admin who
last changed the wake word plugin. The answer is said with `say` and logged. `state["voice"]` shows the listening on
every page. `tests/test_voice.py` runs it with a fake microphone and models.
The model is made and measured by `tools/wakeword.py` from CC0 speech only (what it needs is at its top); changing the
wake word means its phrases there, `PROMPT` and `WORD` in `server/voice.py`, and the texts that name it.

**Voice satellites (`server/satellites.py`).** Microphones in the other rooms, talking ESPHome's native API
(`satellite_link.py`, on the Bluetooth proxies' Noise code). **The central connects to the satellite**, only on a private
address and only with a key; nothing on the central listens for satellites, so an unpaired device can neither send
sound nor hear any. A device without a key is given a random one (the key is kept encrypted, and taken back when the
satellite is removed). The first handshake of such a device does not prove who answers, so pair it on a network you trust.
Each satellite has a `Station` (one thread): wake word (the central's model on its sound, or the satellite's own), then
`voice.Arbiter` (every microphone that heard it within 0.4 s claims it; the one where speech stands out most from its
own noise wins, the others stay quiet for 2 s), Whisper, `satellite_answer`, and the answer as sound over the link
(a plain speaker) or as an address (a media player). Before a command is carried out the station checks that it is
still connected and not muted; else the command is dropped. A muted satellite is unsubscribed (it stops its
microphone), and any sound that still comes is dropped. The assistant gets the satellite's `room`: with no place named
it is that room, and when nothing fits there it says so instead of taking another room's device. It acts with the chosen
user's rights, never through the user's own AI, and never opens a gate or starts a safety or baby function, in a
scene or automation either (`ai_policy.kept_from_voice`): who speaks is not known. `satellite_mock.py` is a
simulated satellite: the real protocol, with text in place of speech (`SimulatedEars`), so it needs no plugin. Tests:
`tests/test_satellites.py`. For "Hé, Perec" on a real device its ESPHome configuration has to stream all the time
(`use_wake_word: true` and `voice_assistant.start_continuous`); one with a wake word of its own works as it is, with that word.

**Announcements on a speaker (CAST-13).** A media player's `play_media` with the address `say:<text>` (the full
view's "Announcement" field, an automation's or scene's play, the AI's `control_device`) is turned into sound on the
central before it is queued (`central.py` `announcement`): the `piper` plugin's voice (`voice.piper_wav`), else the
machine's own (`say_wav`, macOS), else the command is refused (`announce_no_voice`). The WAV goes to the device's
controller in a `media_clip` message (only to a controller of `CLIP_VERSION` or newer: an older one would drop the
connection on an unknown message), which keeps it in memory for ten minutes under a random id
(`drivers/_core/clips.py`); the play command then names it (`clip:<id>`), and the Cast driver serves it to the speaker
from the controller (`drivers/cast/chime.py`), as its own sounds. `tests/test_announce.py`, `tests/test_clips.py`.

## The dev stack

`python -m tools.dev` runs everything on one machine: two relays and four controllers, one of which carries the
central role (`central_edge_id` in `config.json`). The UI is at `http://127.0.0.1:8795/`. Every controller has
simulated devices; the one in `real_edge_ids` (by default `edge-dev`) also looks for real devices on the network.
The [CONTRIBUTING guide](../../CONTRIBUTING.md) has the commands.
