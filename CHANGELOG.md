# Changelog

Semantic versioning (see `CLAUDE.md`). Installed controllers update to the central's version automatically. Older
entries name plans and reports (`reports/`, `research_notes/`, some of `docs/`) that are not part of this repository.

## 0.136.6

- Print how many checks are done in the simulated run, the Dev Tool's run and the update trial, for Perecix Deploy.

## 0.136.5

- Fix simulated pan and tilt for the Xiaomi C200 and Mi 360° Camera (1080p) in the Dev Tool's browser preview.

## 0.136.4

- Restore Intel Mac controller builds with the last universal2 cryptography wheel (48.0.1).
- Stabilize camera retention and offline controller package tests across dates and Python environments.

## 0.136.3

- Document dependency checks for isolated Deploy update trials.

## 0.136.2

- Pin the ARM64 workshop by image ID for Deploy builds and update trials.
- A Deploy az ARM64 műhelykonténert rögzített képfájl-azonosítóval indítja építéskor és frissítési próbánál.

## 0.136.1

- Fix rollback and USB trials with signed, version-specific controller test packages.
- A visszaállási és USB-próba javítása aláírt, verziónkénti vezérlőcsomagokkal.

## 0.136.0

- Home keeps signed controller packages across rollback and interrupted recovery without copying them into data snapshots.

## 0.135.0

- Before stopping Home, the machine updater verifies the installed and proposed controller packages as the service user, including the new release's trust in its package.

## 0.134.0

- Online Home updates now require verified controller packages for both the running and proposed versions before requesting installation.

## 0.133.0

- Import verified controller packages during USB search, either for the
  installed version alone or alongside a matching Home update.

## 0.132.0

- Stage signed controller packages from a read-only USB mount and hand them
  to the central user for offline import.

## 0.131.0

- Add an unprivileged import helper for signed offline controller packages
  matching an explicitly requested version.

## 0.130.2

- Build-based signing now covers the exact size and SHA-256 of all four
  original controller archives alongside their unpacked content hashes.

## 0.130.1

- Installed homes verify the signed size and SHA-256 of each original compressed
  controller archive on admission and lookup. Repacked archives are rejected.

## 0.130.0

- Installed homes now prepare the running version's controller package in the background
  at startup and retry with increasing delays if it is unavailable.

## 0.129.0

- Add an exact-version downloader for signed controller packages. It checks signed archive sizes
  and SHA-256 hashes before admitting a release to the local store.

## 0.128.0

- Installed homes serve verified controller packages for the running release. Home remains usable
  offline when pairing and controller downloads are unavailable.

## 0.127.1

- Download, unpack and check controller packages before stopping an existing installation on Unix and Windows.

## 0.127.0

- Stream complete installer bundles from an explicitly supplied verified store, including the signed
  statement and the original packages. Linux uses system Python and receives only the app and metadata.

## 0.126.0

- Serve controller update offers and bounded chunks from an explicitly supplied, verified package store
  for the running version. Keep the existing update messages and default desktop behavior.

## 0.125.1

- Serialize concurrent controller package publication on POSIX and verify the winning package on retry.

## 0.125.0

- Verify and locate the exact central version in the controller package store without fallback.

## 0.124.0

### 2026-12-30 – 07c2b1

- Store verified controller packages atomically by version and retain earlier versions.
- Az ellenőrzött vezérlőcsomagokat verziónként, egyetlen lépésben tesszük elérhetővé. A korábbi verziók megmaradnak.

## 0.123.1

### 2026-12-30 – 07c2a

- Stream offline controller package verification and reject incomplete archives.
- A vezérlőcsomagok helyi ellenőrzése darabonként olvas, és elutasítja a hiányos archívumokat.

## 0.123.0

Add offline verification of signed controller packages for all three desktop targets.

## 0.122.5

Check signed controller and home updates against the exact cached build artifacts.

## 0.122.4

Skip duplicate CI on pushes to reserved source-check branches.

## 0.122.3

Allow a single source check to run against a verified commit and version.

## 0.122.2

Isolate Dev Tool browser tests and scope synthetic update trials to a disposable guest.

## 0.122.1

Avoid rebuilding an existing Pi payload when making an image. Export unsigned controller packages from the installer inputs.

## 0.122.0

**Scenes and automations move between Perecix Home and Home Assistant, in both directions.** With the boot drive, and from a
Home Assistant's backup.

- One moves only if it means the same in the other system. The rest is listed with the reason, before the move and after it:
  nothing is dropped silently or moved in part.
- The devices come first, then the rules that use them. If a device was switched off, both can be tried again; nothing is
  made twice.
- What goes to the other system and comes back is the same scene or automation. If it was changed in the meantime, the
  changed one stays, and this is told.
- An automation that is switched off stays switched off. A tag becomes a label of the same name, and the other way.
- For developers: "Scenes and automations" in `docs/dev/boot.md`; `tests/test_rules_move.py`; `python -m tools.boot_env move`
  and `take` try it with a real Home Assistant. Not tried on a real Raspberry Pi yet.

The controllers' protocol only grew: a capability may tell what its device calls it (`native`). An older controller works as
before; the scenes and automations of its Shelly and Hue devices move once it has updated itself.

## 0.121.1

**The documents in English too, and English ids for the simulated controllers.** Nothing changes for users.

- Every document is in English with its Hungarian twin (`*.hu.md`): the user guide, how it works, the architecture, the
  driver standard, the device and feature list, and each driver's notes. Their file names are English
  (`docs/user-guide.md`, `docs/how-it-works.md`, `docs/devices-and-features.md`, `docs/driver-standard.md`,
  `docs/driver-status.md`). The status table is made from the English list; `tests/test_docs.py` compares every pair.
- The simulated controllers of the dev stack are `edge-home`, `edge-home-2` and `edge-holiday-home` (they were `edge-otthon`,
  `edge-otthon-2` and `edge-nyaralo`). `python -m tools.dev` moves an existing dev setup over with its data before it
  starts anything, after a backup; without it: `python -m tools.rename_controller --old-names`.

The controllers' protocol does not change.

## 0.121.0

**An installed Perecix Home can update itself, and goes back by itself when the new version does not work.** Not turned on
yet: it needs the release keys, which do not exist yet, and nobody has tried it on a real Raspberry Pi.

- Admin → Update shows the running version, looks for a new one once a day (this can be turned off) and installs it when an
  admin asks. The same signed file can come on a USB stick, without internet.
- The new version is installed beside the running one and has to prove itself. If it does not answer, stops again and again
  or does not start, the version before it returns with the data from before the update. A power cut at any point is survived.
- The home cannot write its own program: a separate updater checks the maker's signature and does the change.
- For developers: `docs/dev/updates.md`; `python -m tools.boot_env update` and `update-stick` try it with the image's real
  services. The image has a new layout (`/opt/perecix-home/releases/<version>`).

The controllers' protocol does not change.

## 0.120.1

**English everywhere in the code, and four texts that were Hungarian on the English screens.** Comments, names, developer
messages, tests and sample data are English now. Users notice four things: errors from the central come in the
language of the screen, a fault without a translation is readable ("Tip over"), an Ecowitt
station's channels have English names ("Outdoor"), and the addresses in the browser are
English (`#/devices`); the old Hungarian ones still work. The controllers' protocol does not change.

## 0.120.0

**The boot drive has a code of its own.** The first phone that opens a new drive's page shows it, and it is written on the
drive; after that the page asks for it at every start, so nobody else on the home network can touch the machine. A lost code
can be asked for again with a computer (a folder named `perecix-new-code` on the drive); the backups stay. The controllers'
protocol does not change.

## 0.119.2

**A security review of the boot drive and the Wi-Fi setup.** Nobody has used either on a real machine yet.

- A job that was cut short in one home could make the drive write over the next home's system without a backup. The drive now
  marks the disk it is writing, and knows only that disk as unfinished.
- A disk with a file system or an encrypted volume but no partition table was taken for an empty one. Only a disk with surely
  nothing on it is empty now.
- A restore cut in the middle could leave half a system that starts. The beginning of the disk is written last there too, and
  what was put back is read back.
- An image that is damaged or does not fit is found out before the machine is touched.
- A machine whose own data is damaged can be backed up, and a backup put back on it; before, the page did not get that far.
- A damaged backup can no longer fill the memory, one emptied of its data is not taken for a good one, and an earlier backup is
  never written over.
- The drive forgets the home's Wi-Fi when the machine is switched off on its page, clears what a power cut left on it, and
  installs nothing by itself while it works. Its page does not answer to names from the internet.
- The Wi-Fi setup does not offer an open network under the name of a protected one.

## 0.119.1

- The boot drive backs up a machine that lost its power too: it finishes the file systems' journals first, as the machine's
  own next start would.
- The boot drive's whole way was tried on a virtual disk: Perecix Home to a really started Home Assistant and back, both
  backups put back bit by bit, a restore cut in the middle as well. The Wi-Fi setup was tried in the emulator with a virtual
  router and phone. The drive's own image starts in the emulator, and offers the machine's disk, not itself. None of it was
  tried on a real Raspberry Pi yet.

## 0.119.0

**The first connection by Wi-Fi, and the boot drive.** The controllers' protocol does not change. None of it was tried on a
real Raspberry Pi yet, and no image is published.

- A new home's Raspberry Pi without a cable opens its own Wi-Fi (`Perecix-XXXX`) for 15 minutes at most: on its page a phone
  gives it the home Wi-Fi, in English or Hungarian. The password goes to the machine sealed. A wrong one is told, and it can be
  given again.
- The boot drive changes a machine between Perecix Home and Home Assistant, both ways: it makes an encrypted backup of the
  whole system first and reads it back, then writes the other system, which takes over the rooms and the devices it can. A
  backup can be put back bit by bit, also after a power cut in the middle.
- A home that came in the place of a Home Assistant offers its rooms and devices at the first start, and under "Connect a
  device", without a file.
- New in the web pages of the machine itself: `@noble/ciphers`, `@noble/curves`, `@noble/hashes` (MIT, pinned).

## 0.118.0

**Taking over from Home Assistant.** The controllers' protocol only grew (`adopt`); an older controller refuses it.

- A new home's first start, and "Connect a device", take a Home Assistant's own backup: its rooms come over as tags, and
  Shelly, Hue, Cast, Gree, ONVIF, Fronius and GoodWe devices are added with what the backup knows of them. The others are
  listed with the reason. Tried with a real Home Assistant's backup and simulated Shelly, Hue and Cast devices only.
- The backup is read while it is sent and is not stored. The devices' keys are kept in memory for at most an hour and
  never go to the browser. An encrypted backup has to be downloaded from Home Assistant's own page, which decrypts it.
- Moving into a Home Assistant takes the rooms from the devices' first tags (it looked for them in an unused table).

## 0.117.0

**A new home's first start** and the beginnings of the Raspberry Pi image. The controllers' protocol does not change.

- An installed home has no factory password: its first account, the admin, is made in the browser, from the home network
  only and only once. Then come the home's name and its devices. Its time zone is the browser's.
- An installed home needs no internet to start. Without it, its clock is set from its admin's browser.
- The Raspberry Pi image can be built and started in the emulator (`docs/dev/boot.md`). It is not published, and not tried
  on a real Raspberry Pi yet.
- A home can move into a new Home Assistant: its rooms, and the devices Home Assistant can set up by itself. Tried with
  simulated devices only; the web UI does not offer it yet.

## 0.116.0

**Voice satellites**: "Hé, Perec" in the other rooms. The controllers' protocol does not change. Tried with simulated satellites
only, no real one yet.

- Admin → Voice satellites: an ESPHome voice device by its address (paired with a key of its own), or a simulated one
  that is told what to hear. The central connects to them, encrypted, on the home network only.
- A command without a room is about the satellite's room; "everywhere" is the whole home (typed sentences know it too).
  Nothing fitting there: it says so.
- Of several microphones (the central's own too) that hear one sentence, only the one that hears it the clearest answers.
- Anyone signed in mutes one or all of them in the header; it stays so after a restart. A command cut off by muting or a
  lost connection is not carried out.
- A satellite acts with a chosen user's rights, but never opens a gate or starts a safety or baby function.
- "Then 22 degrees" after a lamp was switched means the air conditioner, not the lamp.
- Commands Whisper writes as they sound ("kapcsolt fel", "húsz le") are understood.

## 0.115.0

The wake word is **"Hé, Perec"** ("Hé, George" until now, which no longer wakes it). The controllers' protocol does not change.

- A new model of our own in the wake word plugin (version 2), made and measured by `tools/wakeword.py` from CC0 speech
  only. The plugin's new package must be built or published with this version: until a central has it, the listening
  says that it failed.
- Whisper's check knows the new word in the ways it writes it ("Peretz", "Péret"); "perec" alone, "perc" and "hé" with
  another name are not taken for it.
- A spoken command is understood where Whisper writes the name differently the second time.
- The assistant skips "Hé, Perec" at the start of a typed sentence too. Every text names the new wake word, in both languages.

## 0.114.1

Fixes only.

- The e2e gives the browser a microphone that is only made up. Chrome's default fake one also opens the machine's real
  audio input; on a Mac without an answer about the microphone it never came back, and the simulated cameras' picture,
  video and sound failed after the doorbell's talk check. Nothing changes in the product.
- The dev launcher (`python -m tools.dev`) could stand still on Linux when it started a process again after an update:
  since 0.111.3 it ran code of its own in the new process before that started, which is not safe beside other threads.
- The simulated Xiaomi camera sends a lost UDP datagram again, as a real one does; until now its picture stood still for
  good after a single one.
- `tests/full.py` runs every unit test, and a test that stands still for two minutes ends the run with every thread's
  stack in the log. The CI uses it, and each of its jobs has a time limit.

## 0.114.0

Signed releases: a controller can be bound to install only what the maker signed (`docs/dev/releases.md`). **Not turned on
yet:** no key is listed in `controller/release_keys.json`, so updates go as before until a release brings the first one.

- With a key listed, a controller refuses an unsigned, altered, foreign or replayed release: the signature is checked
  before the download, the contents before anything is written. The controller's page says why, in both languages.
- Plugin packages are bound the same way: only those the controller's own signed release names.
- `python -m tools.release_signing`: makes a key (outside the project), edits the list of trusted keys, signs and checks
  a release. It refuses to sign what would leave the controllers without a next update.
- The update messages stay compatible: the offer has one new field, which older controllers ignore.
- Shipped files have the same line endings on every machine (`.gitattributes`), as they are signed byte by byte.

## 0.113.0

The rest of the missing Shelly features (SHELLY-35…38). All of it was tried on simulated devices only.

- **Firmware and diagnostics:** the beta firmware, the Wi-Fi access point, the cloud connection, the free storage; the
  LoRa add-on's and the BLU TRV's firmware updates, and the BLU TRV's external temperature and
  valve opening.
- **Devices "Powered by Shelly":** LinkedGo thermostats shown as one thermostat, a car charger with its phases, a water
  valve with a meter, an irrigation controller. A maker's own virtual components are named in both languages.
- **Fan and scent diffuser:** speed, mode and boost; the Cury's two scents as separate channels.
- **Infrared:** the codes saved on the device as buttons; a remote control heard starts automations and can be sent again.
- Eight new simulated models: ST802, ST1820, EV charger, water valve, irrigation controller, fan, Cury, IR remote.

## 0.112.0

More of what Shelly devices can do (SHELLY-29…34). All of it was tried on simulated devices only.

- **Relays:** the time spent above the power threshold and who switched the relay last (wall switch, remote command,
  cloud…). The on time was shown as minutes though the device counts seconds: corrected. The power strip's LEDs, night
  mode and a lock for each of its buttons.
- **Lights:** the addressable LED strip with its own animations, palettes, speed, intensity, background colour and
  direction, and the RGBCCT bulb (a colour or a white temperature).
- **Inputs and meters:** values scaled on the device in the user's own unit, pulse counters, the neutral wire's
  current; the Pro EM as a simulated model.
- **Sensors:** the light level (dark, twilight, bright), external power, a flood sensor's unplugged cable and muted
  alarm. A flood sensor's water channel now comes before its thermometer, so its channel numbers change.
- **Presence:** the Presence Gen4's zones with occupancy and the number of people or objects.
- The capability catalogue has a new sensor class (`occupancy`) and a light property (`background_color`).
- Seven new simulated models: Power Strip 4 Gen4, LED strip, RGBCCT Bulb Gen3, Plus Uni, Pro EM, Flood Gen4, Presence Gen4.

## 0.111.3

Fixes only.

- **Google Cast and Android TV links no longer break by themselves.** A command was written to the encrypted link while
  its own thread was reading it; two threads in one OpenSSL connection now and then made the read fail as if the
  device had gone. The link was then opened again after two seconds, and the command could end in "did not answer".
  Reads and writes now take turns (`read_shared` in `drivers/_core/sockets.py`).
- **P1 meters:** the port is closed by the thread reading it, not by another one under it (its thread ended with an
  error), and a link opened again no longer takes over the failure of the one before.
- The simulated Cast device closes its listening socket on its own thread: on some Linux systems a new simulated
  device's first link could end up at the one just closed.
- The Dev Tool loads the Google Cast and Android TV drivers in the browser again (broken since 0.111.1).
- The dev launcher stops its processes cleanly also when it was itself started in the background.

## 0.111.2

The repository is ready to be public.

- Plans, reports and research notes left the repository; the user and developer documents stay, their links corrected.
- The Tuya guide's pictures cover the example project's name and ids fully.
- The plugins' packages are looked for at the repository's present address (`perecix-home`).
- A public contact address in the README and in the Claude extension's manifest.

## 0.111.1

Fixes only.

- **Closing a link can no longer damage the controller's database.** The Google Cast, Android TV and Hue links were
  closed by another thread than the one reading them. Their file number was free then for the next file opened, and on
  Linux OpenSSL still wrote its 24-byte alert there: into the database, when that was the next one. Each link is now
  only hung up from outside and closed by its own thread (`drivers/_core/sockets.py`).
- **Xiaomi cameras:** an account given again is searched at once, also when a read under way with the old one has just
  used up the camera's turn (until now the camera could stay unreachable for five minutes), and a renewed login takes
  the old one's place in one step, so another camera's read never finds the account without a login.
- A controller that closes its databases stops its background reads and its lasting links instead of failing on the
  closed database.
- The discovery's listener ends quietly when its sockets are closed; the check of the essential plugins closes the
  database copy it reads.

## 0.111.0

The product's name is **Perecix Home** (George Home until now), with the look of the Perecix apps.

- **Name:** in the app, its e-mails, the installer's messages, the Claude extension, the API's description, the
  developer pages and the documents. What installed machines and pairings hang on keeps the old name: folders, service
  names, certificates, the macOS app wrapper (its Bluetooth permission), the MCP server's id, the stored browser
  settings and the "Hé, George" wake word.
- **Look:** the Perecix logo and icon, sage green buttons and selections, neutral surfaces without gradients, in light
  and dark, in the central, the controller's page and the Dev Tool.
- **Dev Tool:** it runs from any folder of a site (perecix.hu/home/dev/), and its editor and Python are loaded only
  when the editor or the live preview is opened.

## 0.110.3

Fixes only.

- Before the repository goes public: the business plans (the sales plan and its research notes, the business model,
  the competitor analysis, the ideas list with its pricing part) left the repository; they are kept only locally in
  the ignored `private/` folder. A sample address in the event log's story is now a documentation address.

## 0.110.2

Fixes only.

- The simulated Xiaomi camera keeps sending its video over UDP when one datagram cannot go (a busy machine), as a
  real camera does, instead of ending the stream; and its link thread ends quietly when the camera was switched off
  meanwhile. (A CI run failed once on the second lens's picture; not reproduced locally, even under load.)

## 0.110.1

Fixes and tests.

- Deleting assistant conversations refuses a `user_id` that is not text (before: an error inside the central).
- E2E: the AI proposes a scene (MCP `propose_scene`); the card's "Review" opens the scenes page with the proposal,
  the user saves it and the scene carries the AI's mark (`--models "Asszisztens és AI"`).

## 0.110.0

Announcements on a Cast speaker (milestone M10, CAST-13). A MINOR: a new feature, and a new central–controller
message (`media_clip`) that is sent only to controllers of 0.110.0 or newer (an older one keeps working; it announces
after its automatic update).

- A speaker's (Nest, Cast speaker, Chromecast, Nest Hub, group) full view has an "Announcement" field: the text is
  said there in the central's voice: the Piper voices plugin's (Anna, Berta or Imre, at its speed), without it the
  Mac's own voice; with no voice on the central the UI says to turn on the plugin.
- Automations and scenes can announce too (a media player's "Play" → "Announcement" with its text), and so can the
  user's AI (`play_media` with `say:<text>`, at most 190 characters; the AI levels apply as to any play).
- The sound is made on the central and sent to the speaker's controller, which keeps it in memory for ten minutes
  under a random id and serves it to the speaker on the home network, as its own sounds; no cloud.
- Tried with a simulated speaker (e2e, unit tests); not yet on a real speaker. Piper's voices are Hungarian.

## 0.109.0

"Hé, George": the assistant by voice, on the central's microphone (milestones M8 and M9, first part). A MINOR: a new
feature; the controllers' protocol does not change (plugins come as before).

- Two new plugins, both on the central (experimental; macOS for now, its microphone through AVFoundation):
  **"Hé, George" wake word** (`plugins/wakeword`: our own model, trained on Piper's Hungarian voices and CC0
  Hungarian recordings, on openWakeWord's feature models; its features computed by George Home itself, onnxruntime
  only) and **Whisper speech recognition** (`plugins/whisper`: faster-whisper with Whisper's small model).
- Two stages: every wake-up is checked by Whisper on the same sound (did it hear "George"?) before anything happens;
  then the command is written down and goes to the assistant as a typed sentence would (the admin's own AI as their
  chat setting says), with the rights of the admin who turned the listening on. The answer is said aloud (macOS's
  Hungarian voice) and is in the event log ("Voice command"). After the sound there are 5 seconds to start the command; "Hé,
  George" alone is dropped after them (nothing is asked back).
- The answer is said while the listening goes on: a new "Hé, George" stops it at once (once Whisper confirms it)
  and takes the new command. Commands close to each other (5 minutes) are one conversation, as in the chat
  ("make it yellow instead" knows what "it" is). The wake word needs the "Hé" too ("George" alone does not wake it).
- The spoken conversation shows in the assistant's chat too ("spoken · on the central's microphone"), and a typed
  question goes on with it. Any sentence of one's own can be deleted from the chat with its answer (a spoken one on
  the central too, and the AI forgets the conversation it may be in), or all of them; an admin deletes any user's
  (Admin → Users), and their browser follows. What is said is not kept elsewhere: the event log records only that
  there was a spoken command, and the central's log no longer writes what a dropped wake-up heard.
- A wake-up is checked at once (the wake word and 0.4 s after it): the sign says "Hearing…" from "Hé, George" on,
  a short sound plays once it is confirmed (a setting), and an answer being said stops there.
- A confirmed "Hé, George" opens the assistant's window for the user the voice acts as (the spoken command and its
  answer come there, "answering…" while it is answered).
- **Piper voices** (`plugins/piper`, experimental, on the central): the spoken answers in a natural Hungarian voice,
  Anna, Berta or Imre, slower, normal or faster (the plugin's settings, with a "Try it" button that says a sentence
  in the chosen voice before saving); without it the machine's own voice speaks.
  The plugin is GPL-3.0 (Piper, with espeak-ng; its source named in it), the voices are trained on CC0 data; George
  Home's own code stays MIT.
- Anyone signed in mutes it with a click on the "Listening" sign at the top (the microphone is closed, not only
  ignored; it stays muted after a restart; in the event log), and turns it back on the same way.
- Settings on the plugin's card: listen or not, sensitivity, say the answer or not (enum settings have words in
  both languages now). Every page shows when the microphone listens; nothing is recorded.
- Fix: at most three camera tiles play live video at once on a page (the others show a picture now and then, and
  go live when a place frees). Each live video holds one of the browser's six connections to the central: with
  many cameras the page ran out of them, and pictures, commands and the rest of the page waited.
- Plugins: a package is downloaded into a file and hashed piece by piece (the Whisper plugin is ~460 MB), a wrong one
  is removed; a plugin may ask for the microphone (`access`).

## 0.108.0

The user's AI proposes scenes and automations. A MINOR: a new feature; the controllers do not change.

- New AI tools (MCP, so the chat's Copilot or Claude and the Claude app alike): what a device offers an automation
  (`get_automation_options`), one scene or automation (`get_scene`, `get_automation`), and proposing a new one, a
  change or a deletion (`propose_scene`, `propose_automation`, `propose_deletion`). A proposal is checked as the
  editor checks it (a loop with other automations needs a limit), with the AI levels (a device denied to an AI
  cannot be in it), and it is never saved by the AI.
- The user approves, edits or rejects each one: a card on every page leads to the Scenes or Automations page, where
  the proposal shows what it would be (and what it is now), with Save, Edit (the editor opens with it) and Discard.
  A proposal waits a day. An edited one is checked before it is taken, so a wrong edit does not lose it.
- The AI sees each device's controller (where it is for people: "Nyaraló"), and its device search takes the words
  one by one in the name, nickname, place or controller ("nyaraló lámpa").
- Fix: an answer read out right after the page loaded could be read with the system's default (English) voice: the
  browser had not loaded its voices yet. Now it waits for them and reads only with a voice of the answer's language.
- A saved one says which AI connection proposed it. An admin can turn proposals off for every AI (Admin → AI access);
  a read-only AI connection cannot propose.

## 0.107.0

Plugins: the larger parts not everyone needs come through George Home's own update channel, turned on by an admin.
A MINOR: a new feature; the protocol only grows (new messages go only to controllers that tell they know plugins).

- **The plugin standard** (`plugins/<id>/plugin.json`, `controller/plugins.py`): kind (program, Python packages, data,
  mod), essential or optional, where it runs (the central, where a device needs it, every controller), stage,
  access, licence (accepted by an admin at its first install), settings (in English and Hungarian), pinned sources
  per machine type (address and SHA-256), pinned Python packages, requirements (operating system, machine type,
  George Home version, Python, other plugins, memory, disk, hardware, internet) and conflicts; a checker like the
  drivers'. `devtool/python/build_plugins.py` builds the packages (the same inputs give the same bytes) and their
  hashes (`packages.json`).
- **On the controllers:** the central offers a turned-on plugin to each controller where it belongs and whose
  requirements are met, in 512 KB pieces, checked against its SHA-256, unpacked safely and switched to at once; a
  plugin turned off is removed. A package the central lacks is fetched from the project's release host, with its
  hash checked. An essential plugin goes onto every controller, and a controller missing one does not take the
  central role while another has them all.
- **Admin → Plugins:** every plugin with its state on each controller (installed, on its way with its progress, not
  needed there, or why it cannot go there), turning on with the plugins it needs and the licences to accept,
  turning off (not while another needs it), settings. A bar on every page tells when a turned-on plugin that should
  run on the central is not there (yet) and why. The event log records turning on and off.
- **GitHub Copilot is a plugin now** (`plugins/copilot`): its SDK and its runtime (GitHub's archive, unmodified,
  under the GitHub Copilot CLI License) are no longer downloaded from GitHub at run time nor installed with the
  central; the chat's Copilot tells when the plugin is off or on its way.

## 0.106.1

Fixes, found on a real Xiaomi CW100 Dual (two lenses) while its phone app was also watching it.

- A camera that takes no more connections now (it takes the session, then closes it before any picture; the CW100
  allows three at once, the Xiaomi Home app uses two) is told apart: its picture says "The camera is not taking a
  connection right now. I will try again shortly." (no hint that anyone is watching), the camera's state is "busy"
  (a new catalogue value), and it is asked again less often (10, 20, 40, then 60 s) instead of every few seconds.
- The diagnostics show what keeps each lens's stream open (viewers, recordings, HLS, recording mode) and, for a
  Xiaomi camera, who holds each lens's session (stream, picture, talk, pan/tilt): a session nobody gives back stayed
  open twice after the camera had been full; it could not be made to happen again, now it would show.
- Plans: the plugin plan's dependencies (operating system, machine, George Home version, other plugins, resources,
  hardware, internet) and conflicts.

## 0.106.0

Speech in the assistant, in the browser (milestone M3). A MINOR: a new feature; the controllers do not change.

- A microphone button in the assistant's window: one spoken sentence, sent as a typed one would be, marked "spoken ·
  recognized on this device / in the cloud". An uncertain one goes into the box to check, with the browser's other
  guesses.
- Where the recognition runs is the browser's answer, not a guess: on the device when it can (a downloadable
  recognizer is offered: Chrome has one for English), in the cloud only after the user's yes in that browser, told
  plainly (Chrome on a Mac recognizes Hungarian only in the cloud), and as the cloud where the browser does not say
  (Safari). The yes can be withdrawn in the window's menu. George Home gets text only.
- Answers read out with the browser's voices, turned on in the window's menu; a voice picker when the language has
  several, a cloud voice marked. Reading stops when the window closes.
- E2E: a new opt-in quick model `--models "Asszisztens hangja"` (the browser's speech simulated).

## 0.105.0

The user's own AI in George Home's own chat (milestone M7). A MINOR: a new feature and screens; the controllers do
not change.

- An "AI" button in the assistant's window: off, only when the assistant does not understand, or every message. Set
  up with the user's own API key (Claude, OpenAI, Gemini) or a model on the local network (Ollama, LM Studio); the
  connection can be checked (the provider's models, nothing asked of a model). The central calls the AI with plain
  HTTP; the key is kept encrypted and never shown again; the setup says what goes to the AI's provider.
- The same tools and the same rules as the Claude app: the chat has its own AI connection (listed in Your own AI as
  "In the assistant's chat · Claude", disconnectable there); every tool call goes through the MCP's tools on that
  connection, so the AI levels, approvals, limits and the emergency stop apply.
- The AI's answers are marked ("Claude answered", another colour), with what it did (sent, waits for approval, not
  allowed) and links to the devices; with the AI on, what the assistant understood is marked as answered without AI.
- What the user's other AI connections do (the Claude app on the phone or the computer) shows in the chat as events.
- Claude: Claude Opus 5.5 by default (Sonnet 5.5 and Haiku 5.5 to choose), low effort for the chat, and a refused
  answer retried on another model inside the same call (server-side fallback) where the model takes it.
- "How do I get a key?" beside the API key field: for Claude a step-by-step guide (the Claude Console, credit,
  Create key, a workspace-scoped key, pasting it here) with links; for OpenAI and Gemini their keys page. An
  organization-wide Claude key (it would need a workspace header) is told as such.
- GitHub Copilot is the chat's default AI: the user's own GitHub account and Copilot plan (Copilot Free too), with a
  fine-grained personal access token of theirs ("Copilot Requests"), through the Copilot SDK (pinned). Its runtime
  (GitHub Copilot CLI License, about 130 MB) is downloaded to the central only when Copilot is turned on, the pinned
  version checked against its SHA-256; the setup shows the download's progress. Only George Home's tools are given to
  Copilot (no file, shell or web tools), under the same AI rules; a step-by-step guide shows how to get the token.
- The AI knows a simulated device (a driver's mock, or any device on a test controller): it is marked
  `simulated: true` in the API and the MCP (the confusing `real` field is no longer given to an AI), every command's
  answer and a camera picture's note say so, the AI is told to say it too, and the chat marks such an action
  "simulated".
- The assistant's starter sentences ("What can you do?" and two examples) show only in an empty chat, and not while
  the user's AI answers.
- The approval cards move beside the open assistant window (on a phone below its header) instead of covering it.
- The assistant's answer says whether the sentence was understood at all (`understood`, also in the public API).
- E2E: a new opt-in quick model `--models "AI a chatben"` with a simulated local model.
- New packages for the central (pinned): microsoft-copilot-sdk 2.0.11 (MIT) with pydantic, httpx and theirs.

## 0.104.0

The home in the user's own AI on the phone and on the web (milestone M6). A MINOR: new endpoints and screens; the
controllers do not change.

- An AI app signs in from the internet with OAuth 2.1 (`server/ai_oauth.py`): the MCP without a token answers 401
  with `WWW-Authenticate` (RFC 9728), the central is its own authorization server (metadata, `/oauth/authorize`,
  `/oauth/token`, `/oauth/register`). Only known AI apps' return addresses (Claude; a program on the user's own
  computer by a loopback address), by registration or by the maker's client ID metadata document; PKCE S256 only;
  one-time codes (5 minutes), access tokens (1 hour), rotating refresh tokens (30 days; an old one used again ends
  the connection); failed attempts limited per address.
- The consent page (`#/ai-engedely/…`): which app asks, where it returns, the rights (ask and switch / ask only,
  camera pictures; the wizard's choice offered), the connection's name, a clear warning; allow or refuse.
- The connection is an AI token like the others: listed in Your own AI as "On the phone and anywhere · Claude",
  disconnected there (the app is out at once), its expiry moved on while used; the list says when it cannot work now
  (remote access off, or its server not reached: no internet).
- The wizard's phone ways: "On my phone" and "Anywhere" (a connector on claude.ai, so on the phone and every
  computer): with remote access off it tells why it is needed (the relay only passes the encrypted traffic on) and
  offers turning it on (admins) or the local way; with it on, the address to paste and the steps; the try step sees
  the app's first request.
- The event log shows an app's sign-in (allowed, refused), the connection made, and one ended for a reused token.
- Claude Code signs in the same way on the local network (its client metadata from claude.ai, a loopback return
  address), so the sign-in can be tried without remote access.
- E2E: a new opt-in quick model `--models "Saját AI telefonon"` (the phone ways and an app's sign-in); the remote
  access smoke checks the MCP's sign-in through the relay.

## 0.103.0

The home in the user's own AI, on this computer (milestone M5). A MINOR: a new API and screen; the controllers
change only in adding a device (below).

- MCP on the central (`POST /api/v1/mcp`, AI tokens only): the home, devices (search by name or nickname, by place,
  paged, with each function's state and AI level), one device, controlling a function, scenes and automations, and
  the state of a request waiting for approval. Every tool goes through the same gate as the API (the AI levels,
  approvals, limits, emergency stop); an AI is told that names in the home are data, never instructions.
- The local bridge for Claude Desktop: a one-click extension (`george-home.mcpb`) downloaded from George Home with
  this central's address filled in; the AI token is typed into Claude Desktop (kept in the computer's keychain).
  Node.js only, nothing to install; clear messages when the token is revoked or the central cannot be reached.
- Settings → Your own AI: the connections (where each works, last use, expiry, disconnect) and a four-step wizard:
  where (this computer; the phone comes with remote access), rights (ask and switch, or ask only; camera pictures
  or not), connect (a clear warning of what the token means, acknowledged; the token once, the extension and three steps), try (a question from your own
  home; "Done" at the first request).
- The dev stack: `"dev_bluetooth": true` in config.json gives the central controller the machine's Bluetooth (the LED
  strips, key finders, the baby swing are found when adding a device), on macOS when started from a terminal or
  VS Code.
- An AI connection may be made to only ask, and to see camera pictures or not. A camera's picture reaches the AI
  (`get_camera_picture`, as an image) only when both the connection and the admin's reading level for the camera
  allow it; Admin → AI access names it "Camera picture (reading)".
- Admin → AI access redrawn around one scale per function: No access, View only, Asks first (you approve each time
  in George Home), Acts on its own (seeing comes with any control: an AI never switches what it cannot see), each
  button telling what it means. At the top what is to decide (a plug with nothing told about it); each device a
  closed row with its summary; opened, its main functions, the camera's picture as a row of its own (once for all
  of a camera's lenses), and "more settings" one by one; back to the suggested setting per device, after a
  confirmation.
- A camera's picture has its own AI level (`picture`, by default denied), apart from switching the camera; an older
  setting of a camera's reading becomes its picture's.
- AI connections live in "Your own AI" only (the API tokens section is for outside apps again); the emergency stop
  sits there too.
- The bridge tells what is wrong with its settings (no address, no token, not a George Home token: a pasted text is
  searched for its gh_ token) and logs what it got (never the token itself).
- Adding a device no longer says "already added" for a device that was just added: the central waits 45 s (not 15)
  for a slow pairing (a Bluetooth LED strip), and a controller asked again for a device it already has answers with
  that device, so the central keeps its record.
- The AI can turn a camera: `get_device` tells, for each function it may change, how (`how`: the settable
  properties, the actions with their arguments; a list narrowed to what the device supports, e.g. a camera that moves
  in steps only takes the relative mode), and a call with wrong arguments names the missing and the unknown ones.

## 0.102.0

AI access levels and their enforcement (milestone M4): the base of the user's own AI. A MINOR: new API, a new token
kind and the catalogue grows (`"ai"` on each capability); older controllers are not affected.

- Every function of every device has an AI level: allow, confirm (the user approves it in George Home) or deny, for
  reading and for changing (and for switching off, stopping, closing where it differs). The catalogue gives the
  defaults (a baby swing may only be stopped; a camera's picture is not for an AI; a gate opens only with approval;
  a general output asks until the admin says what is plugged into it); a driver overrides them (the Shelly Gas
  valve: closing allowed, opening denied).
- Admin → AI access: each device's functions with their levels and where each comes from, "what is plugged in?"
  for plugs and relays, filters and search; a protected device's function cannot be allowed; a safety function
  only after a warning; an emergency stop for every AI.
- AI tokens: a new kind beside the API tokens (account settings): it expires (30 days to a year, renewable) and is
  made in the own-AI wizard (0.103.0) after a warning, without an extra check (the owner's decision).
- The central checks every AI token's command before the controller: denied (with the rule and the device's page),
  held for the user's approval (an approval card on every page, the central's own words; only the user approves,
  with their own sign-in; at most 3 waiting per token, for 10 minutes), or sent. A scene or automation counts by
  its strictest step; a group by tag goes device by device. Limits per token (30 commands a minute, 10 to one
  device), an emergency stop (the user's own, or an admin's for everyone), and an event log of every step (kind
  "AI"). The assistant says it in words when an AI token uses it.
- An AI sees each function's level, and of a state only the catalogue's own properties; a reading it may not see
  (a camera, a door) has no state; never an address, key or account.
- API v1: scenes and automations (`GET /api/v1/scenes`, `POST /api/v1/scenes/{id}/run`, the same for automations).

## 0.101.0

The assistant's window in the web UI (milestone M2). A MINOR: a new screen and API; nothing changes for the
controllers.

- A round button in the bottom-right corner of every page opens the assistant (full screen on a phone): what you
  type, its answer, a ✓ line with a link to each device it switched, buttons when it asks back ("which one?",
  "did you mean …?"), and "What can you do?" with examples from your own home as buttons. Suggestions while
  typing, from the sentences it understands with your devices, rooms and scenes. The history stays in the browser
  (clear it from the window's menu).
- Nicknames: a channel's other names ("tévé", "csillár") in the device's "Tags and channels" dialog; the assistant
  knows the device by them too.
- `GET /api/v1/assist/suggestions/{language}`: the sentences to offer and a few examples, from the user's own home.
- Better Hungarian forms: a compound's irregular last member (szökőkút -> szökőkutat).

## 0.100.0

The assistant's understanding on the central (milestone M1 of `reports/hangasszisztens-merfoldkovek.md`); its window
in the web UI comes next (M2). A MINOR: a new API; nothing changes for the controllers.

- `POST /api/v1/assist`: a sentence in Hungarian or English -> what it understood and did, with buttons when it asks
  back. No language model: sentence templates (hassil) and the names of the user's own home (devices, channels, tags
  as places, scenes, automations). Switching, brightness, colour, target temperature, climate mode, covers, scenes,
  automations; questions on state, temperature (outside too), humidity and power; "what can you do".
- Hungarian names in their forms ("a nappali lámpát", "a konyhában", "konyhai lámpák"): own rules with an exception
  list. Typos are tolerated (accents left out, letters swapped); a far guess is asked first. "And make it dimmer"
  goes to the previous device.
- Same rights as the web UI: only what the user sees, commands through the same check, a protected device never
  switched (its page offered instead), a read-only token only asks. Each command it sends is in the event log with
  the source "assistant"; what was typed is not kept.
- New packages for the central (pinned): hassil 3.13.1 (Apache-2.0), PyYAML 6.0.4, unicode-rbnf 2.5.2 (MIT). A
  central without them still runs; the assistant then answers 503.
- `NOTICE.md`: the sentences' source (Home Assistant intents, CC-BY-4.0).

## 0.99.4

Fixes.

- Xiaomi: after a logout of a maker's account, a device's read that still has the old key no longer logs in again
  (it kept a new login right after the logout): only the account given again (in a device's settings, or a new
  device added) logs in.
- Cast: a playback command (pause, play, next...) while the link is being opened again (it broke for a moment, the
  device still plays) waits for it instead of answering "nothing plays".

## 0.99.3

Fixes.

- Hue: the bridge's event stream is opened before its state is read (and before it is told online): a change made
  meanwhile (a motion, a button, a light switched by hand) was lost until the next change. The simulated bridge
  takes a listener before it answers, too.
- A simulated camera's made-up recordings, when it has no picture yet, are logged as skipped (they gave an error of
  an unknown code instead).
- The Hue driver test waits 5 s again (0.99.2 raised it, but the failure was the lost event, not the wait).

## 0.99.2

Fixes.

- Xiaomi: logging out of a maker's account is no longer undone by a read that was in flight (it logged in again with
  the old key right after the logout and kept that login). A login that started before a logout is not kept.
- The Hue driver test waits longer for the bridge's news (a loaded CI machine was slower than 5 s).

## 0.99.1

Tests only (the CI's unit-test job, Linux, without a web UI build).

- The integration tests take the central as running when it answers "/" with 503 (its web UI not built, as in the
  CI's unit-test job) too, not only with the built page.
- The TLS test checks that the Mac's roots are added, not that they are the only ones (Linux has its own list).
- The simulated Cast test waits for what plays (it comes a moment after the device is online).
- The Cast group-member test tells each link's state when its pause fails (to find a Linux-only failure).

## 0.99.0

The CW100 Dual tried on the real camera; an account or a recording set once for the whole camera (a MINOR: new
behaviour; the protocol does not change).

- A device's warning that its settings put right (its account not taken, a wrong key) has a button there: "Give the
  account" (an account-bound driver) or "Open the settings". The Xiaomi text says what to do.
- Giving an account (or an address) in the settings: the button says "Trying it on the device…" with a spinner; the
  central waits 40 s for such an action (6 s before: a Xiaomi login with its camera check ran out and said "The
  operation failed" although it was done), and the controller runs it beside its loop (commands and heartbeats go on).
  When the time still runs out, the message says it may have been done meanwhile.
- Xiaomi cameras: an event clip goes on 60 s after the last motion unless set (the camera tells a motion at most once
  per its alarm interval: 10 s cut most of it off). The recording settings (mode, what starts it, time after the last
  motion) and where the clips are mirrored are the camera's, set at its first lens for every lens; the second lens
  says so.
- An account given again on one device (after a logout, or a new password): the other devices here logged out with
  it, or on it with the old password, take it too (a logout keeps which account each device was on).
- Camera clips mirrored to another controller: a camera's second lens was never looked at; now each lens is.
- Xiaomi: an unplugged camera showed "on" with its last values (the Xiaomi cloud tells them with code 0 even when
  the camera is off): when it does not answer at home, its account's device list says whether it is online (asked
  at most once a minute per region), and offline it is offline. A "Szimuláció" button unplugs the simulated one.
- Xiaomi cameras with two lenses: a motion one lens sees starts a clip on every lens (it was the lens that saw it
  only).
- Hue (HUE-21…26): a gradient light's points as channels of their own (each its colour) and its gradient mode; a
  room's or zone's motion and light level; MotionAware areas (motion sensed by the lights: everyday and security);
  a room's scene recalled with a brightness and a dynamic scene's speed set beside it; the Zigbee link's four
  states as a diagnostic. A Zigbee link lost never makes a lamp unavailable (as HA's "ignore connectivity" option).
- Android TV (ATV-17…19): what the TV tells of itself (its maker, model, the remote service's version) among its
  diagnostics, the model as the device's model; a media action "repeat" (a key pressed 1–50 times, 0–10 s apart, as
  HA's num_repeats / delay_secs) for automations and scenes; a TV that forgot the controller is paired again in its
  settings ("Pair again": the TV shows a code), staying the same device. A "Szimuláció" button makes the simulated
  TV forget the controller.
- iTag (ITAG-08): a lost link still counts as "in range" for a wait (0–600 s, 180 s by default, as HA's
  consider_home), so a short dropout is not a leaving; the tile turns by itself when the wait ends.
- A camera with more lenses (CW100 Dual): what is the camera's is shown and set once (on/off, motion detection,
  recording on the controller, what starts it, the time after the last motion, preloading, streams, clip copies, its
  light); each lens's tab has only its picture's turn and flip and its events. A further lens is switched with the
  camera (not alone); preloading is the camera's. The whole camera's tile (a Screen's too) shows every lens.
- CW100: its alarm on motion with the light only (no sound) turns the light on at motion: "Light in the alarm",
  "Sound in the alarm" and "The alarm's light" (steady, fast or slow flashing) are set in its Alarm panel.
- ONVIF (ONVIF-28): the camera's own state among its diagnostics, as Home Assistant reads it from its events: each
  relay output, its own recording job, the processor load, the last restart, factory reset, clock synchronisation and
  backup (only what the camera reports; the state told at subscribing counts too).
- Google Cast: a picture with an address played (CAST-16: the play panel's "Picture" field, an automation's
  "Picture address"; the catalogue's play_media takes an optional "image": saved automations stay valid; an action
  argument may now be marked optional). A Chromecast the TV does not show (switched off or on another input, told
  by HDMI-CEC) is off, as in Home Assistant; "Ignore the TV's input (HDMI-CEC)" for a TV that tells it wrong
  (CAST-17; the survey's row said otherwise, corrected). A speaker playing nothing itself shows what its group plays
  and takes its playback commands (CAST-18). The media player's full view shows the device's settings.
- Tapo: new sensors paired from the H100 / H200 hub ("Pair new sensors", with the pairing's state), a sensor taken
  off the hub (TAPO-58); a pan/tilt camera's step in degrees (TAPO-59: 30° and 10° by default; the ptz capability's
  new "steps" option, which the arrows and the keyboard send everywhere); the T300's last leak (TAPO-60).
- ESPHome Bluetooth proxies (LEDBLE-14), a new driver: an ESP32 with ESPHome's bluetooth_proxy near a Bluetooth
  device the controller cannot reach itself. Found on the network (mDNS) or added by its address, with its API key
  (encrypted: Noise_NNpsk0_25519_ChaChaPoly_SHA256, written here on the `cryptography` package; checked against the
  Noise test vectors) or none. What it hears joins the discovery at once ("Through the Bluetooth proxy …" in the add
  list), and a Triones LED strip is connected through it (the strongest proxy that heard it), on a controller without
  Bluetooth of its own too. The proxy shows its free Bluetooth connections, what it hears, its ESPHome version and
  board. A simulated proxy hears a simulated strip (onto the simulated network), and can lose it (Szimuláció).
- The quick test: the CW100's made-up recordings go to the full run (the quick one ~23 s again).
- Plans (not built yet): the assistant, voice control and the user's own AI (`reports/hangasszisztens-terv.md`, its
  milestones in `reports/hangasszisztens-merfoldkovek.md`). A developer tool makes a report's HTML page from its
  Markdown (`python -m tools.report_page`).
- Tuya: a device's own DP map (codes, types, values) comes with its key (the cloud's list or the tinytuya wizard's
  "mapping"), is kept with it and goes to the home's key store; models name codes, so a device numbering its DPs its
  own way is read right (a device without a map keeps what it had). New kinds: air conditioner (kt), heater (qn),
  dehumidifier (cs), air purifier (kj), radiator valve (wkf), multi-gang wall switch, solar light; Home Assistant's
  extras of the existing kinds (backlight, power warning, produced energy, six-socket strips, night light, second
  light, tamper, probe, illuminance, second and third curtain, frost protection, temperature correction, valve, fan
  swing and light, humidifier modes, vacuum voice and map reset). An air conditioner and a heater use the climate
  panel.
- Gree: the unit's display unit (°C / °F) is a setting of its own; a target no longer switches it to °C (GREE-18).
- Ecowitt: dew point, feels-like and apparent temperature, VPD, the day's strongest gust, illuminance, every rain total,
  the absolute pressure, black-globe and WBGT temperature; the piezo rain gauge as a channel (raining now, its
  totals); leaf wetness (WN35, a new sensor class); 24-hour averages, AQI, PM1 and PM4; the last lightning's time.
- GoodWe: a second battery, PV5-16 and the MPPTs, the reactive power by phase, a second meter, a grid inverter's
  leakage current (blocks read where the inverter answers for them).
- Midea: MIDEA-25 and 26 were there already (the survey's rows corrected); MIDEA-24 has no source to build on.
- The UI: a driver's own words in a text value (a fault's names) are translated; a read-only value counts as a
  reading (a thermometer with a probe keeps its Analytics tab).
- CW100 Dual on the real camera (2026-12-10): both lenses, light, night vision, picture settings, motion detection,
  speaker, siren (briefly), clips by hand, snapshots, events; XMC-H1 confirmed (the camera dropped out twice, came back
  by itself); XMC-31 read (the repetition: seven 0/1 days, their order unknown; the card's remaining time needs a card).

## 0.98.1

Fixes.

- Xiaomi: a camera that stops answering (off, or the Xiaomi cloud's regions slow) keeps what the account told of it
  (its id, token and address): its error stays "timeout"; it no longer got stuck as "not in the account's device
  list" while the account listed it (XMC-H1). The account's list is read again at most every 5 minutes, by the
  camera's id first, and only a new address found there is taken.
- Xiaomi cameras: quality `bronze` (the Mi 360° Camera (1080p) works from the UI; its real answer, read only and with
  a made-up id, in `fixtures/mi360-real-properties.json`; NOTES.md tells what was tried on the real cameras).

## 0.98.0

Logging out of a maker's account, help for someone with none yet (a MINOR: new features; the protocol only grows).

- "Log out" in a device's account settings (Xiaomi, Tapo and every account-bound driver): the confirmation names
  every device on that controller bound to the same account; all of them lose it (it is given again in their
  settings: "Give the account") and the driver drops the account's login (`forget_account`; Xiaomi: the cameras'
  cloud ids and tokens too). The controller also logs out when the account's last device there is removed.
- "No account yet?" under the account's fields (the add-device dialog; the settings while none is given): how to
  make one, with links (manifest `account_help`, its Hungarian in strings.hu.json). Xiaomi: the sign-up page and the
  Xiaomi Home app on Google Play and the App Store.
- The account field's hint no longer says "e.g. Tapo, Kasa" for every maker.
- The quick e2e of a camera leaves the live video's flicker watch, the arrows on the full view's picture, the
  recording modes and the memory card to the full run (a Xiaomi model's quick test: 31 s → 21 s).

## 0.97.0

Cameras: pan and tilt on the picture, the time a clip goes on after motion, live video on the tiles and Screens
(a MINOR: new features; the protocol only grows).

- Pan and tilt on the full view's picture: an arrow at each edge the camera turns to, the presets under the picture.
  A camera that only pans or only tilts says so (`pan` / `tilt` in the ptz `supported` list; neither: both ways);
  only its arrows are shown, on the tile too.
- Full screen is the picture's whole block (its arrows and sound too), the buttons on its bottom left corner; the
  keyboard's arrows turn the camera there (+ and - zoom).
- "Recording after the last motion" (`camera.record_after`, 5-300 s, 10 by default; Xiaomi, ONVIF, Tapo): a new event
  or movement meanwhile starts the count again (60 s, motion again at 30 s: 90 s).
- Live video on a large camera tile; on a Screen per tile ("Live" in the editor; a large camera tile is live while
  there is room), at most as many as an admin sets on the Screens page (4 by default; checked by the server). A
  tile plays it only while it is shown, not under the night dimming, nor in the editor.
- The camera tile: small or large (no medium); the small one's picture fills it with the name on it. A tile shows
  the whole picture (it was cut to fill the tile, looking stretched) at the size it is shown.
- Talking to a 16 kHz camera at the voice's own pitch (since 0.96.0's commit).
- A camera's stream no longer stops when its sound pauses: the silence filling the gap went to the sound converter
  in another form than the camera's sound (0.96.0), and the stream's thread ended.
- "Valós eszközön" in the status table may be "folyamatban" (being tried now): the Xiaomi cameras.
- A duration over a minute reads "1 min 30 s" in English ("1 p 30 mp" in Hungarian); it was Hungarian only and
  lost the seconds.

## 0.96.0

Xiaomi cameras (a new driver) and cameras with more lenses (a MINOR: new features; the central–controller protocol
only grows: a camera request's `device_id` may name a lens as "<device id>~<channel>", which older controllers refuse
as an unknown device).

- Xiaomi cameras (`drivers/xiaomi`, XMC-01–30): the C200, the CW100 Dual and the other MISS models (2020 on). The
  Xiaomi account (e-mail and password; the code Xiaomi e-mails or texts at the first login is asked for in the
  add-device dialog and the device's settings, and never stored; every region, the EU first); the settings over miIO
  on the home network, through the cloud when the camera does not answer there; the video straight from the camera
  (MISS over CS2, UDP or TCP, X25519 + ChaCha20) with the driver's own code, no go2rtc: live video, snapshots,
  recordings on the controller (no Xiaomi cloud plan), pan and tilt steps, talking to its speaker (Opus or A-law),
  night vision, the status light, the picture's settings, motion tracking, the CW100's white light and speaker, the
  memory card's state. Checked line by line against go2rtc's Xiaomi source (protocol knowledge only; the findings in
  `drivers/xiaomi/NOTES.md`): the camera's little-endian answers, UDP acknowledgements only for kept frames, the
  speaker's codec per model in 40 ms pieces, the video stopped before closing, doorbells woken first, Xiaomi's
  confirmation page during the login, Xiaomi's captcha shown and its text asked for, and where Xiaomi sent its code
  (no new login while it waits for them); an unreadable message from the camera dropped instead of ending the
  session, one command at a time, an old (legacy) camera told as unsupported.
  Simulated: every model, with its account, the code, a captcha, a camera off the home network, expired video keys. The camera's own sound in the live video and its recordings (XMC-29); not tried on a real camera.
- Recordings and their playback, made anew (ONVIF-25, XMC-06): one player, the picture itself switches from live to
  the recording and back ("Back to live"); under it a zoomable timeline (24 h, 6 h, 1 h, 10 min; earlier and later),
  dragged or clicked to play from there, the previous and next event, 10 s back and forward, ½–8× speed, keeping and
  downloading what is shown; the lenses of a camera play together on one clock. "Events and recordings": a card each
  with a small picture (the clip's first frame, kept beside it: `recording/thumb`), its kind, time and length, a "new"
  dot and filters (the event kinds, by hand, kept, only new); the same event of more lenses is one card. A simulated
  camera's "Demo recordings" make up the past hours' recordings to try it with.
- Xiaomi camera events (XMC-18): motion, a person and (CW100) a vehicle, per lens, from the Xiaomi cloud's event list
  (the one Mi Home shows; no cloud plan needed), asked every 5 s while the camera is shown, about 10 s after they
  happen. Each is an `event` item (a count, the last time; an automation's trigger), a picture in the camera's event
  pictures, and starts an event clip: told late with its own time, the clip still starts before it (the camera's
  look-back is 30 s longer). "What starts a recording" (shown with "At events"): any motion, or only a person (a tree in
  the wind then records nothing). Simulated: "A person in front of the camera" and "Motion".
- The camera's own sound in its live video (XMC-29; Xiaomi now): the controller makes whatever the camera sends
  (A-law, mu-law, Opus, PCM; 8 or 16 kHz) AAC (16 kHz mono, `drivers/_core/audio.py`, PyAV) and puts it beside the
  picture as a second track; silence fills where the camera sent none (a browser plays only as far as both tracks
  go). Off at first (a browser starts a video by itself only muted): a speaker button on the picture turns it on and
  off. A driver's reader gives it with `sound = True` and `on_audio(codec, payload, rate)`. Simulated cameras beep
  softly every two seconds. Heard on a real Mi 360° (A-law, 16 kHz). Not yet: an RTSP camera's sound.
- Talking to a 16 kHz camera (the Mi 360°'s A-law at 16 kHz) at the voice's own pitch: the browser's 8 kHz voice is
  doubled to the camera's rate and sent with its flags (it played twice as fast and high before).
- The camera's sound in its recordings too (XMC-29): kept beside the picture (from a ring of the seconds before, as
  the picture), a recording waits up to a second for the sound of its last moments; played back with the same
  speaker button. A camera's privacy mode is switched in one place, under its picture (no longer among its settings
  too).
- A recording with seconds before it starts at the keyframe before that moment (it started at the first one after,
  up to a keyframe interval late: a Xiaomi's event clip began after its own event picture); an event picture whose
  clip starts a few seconds after it still plays that clip.
- An event clip goes on while the picture moves (`drivers/_core/motion.py`): the controller compares the camera's
  keyframes (one picture every few seconds, decoded small and grey; a light switched on or off, the clock written on
  the picture are not a movement) and the clip lasts until 10 s after the last movement; past 5 minutes a next clip
  goes on from there. A Xiaomi tells its events only every few minutes (its alert interval), so a long movement was
  cut into 25 s clips with minutes between them; found on a real Mi 360°.
- A camera clip is copied to the mirror controller in pieces (the new `mirror_part` camera request; the protocol only
  grows: to an older controller only a clip of 5 MB or less, whole), and a copy is played in pieces
  (`mirror_get` takes `offset` and `length` like `recording`): a longer clip no longer broke the controller's link
  (8 MB a message).
- An RTSP camera's stream stopped while its connection was closing no longer raises an error in the background.
- A camera that tells the controller no events says so beside "Recording on the controller": "At events" records
  nothing there.
- A camera's event pictures are under its picture and timeline (every lens's, newest first): one click plays its
  recording there from 3 s before; one without a recording opens big, as before, and is not marked.
- An event's picture is fetched once in the event list (it was fetched again at every state refresh); a camera's
  setting no longer offers "None" among its values.
- A recording comes from its controller in pieces (the `recording` camera request takes `offset` and `length`, its
  answer the whole `size`; an older controller gives it whole), and the central answers a browser's ranges: a minute
  of continuous video (about 20 MB) no longer breaks the controller's link (8 MB a message), and it plays at once. A
  recording plays while the camera is offline too.
- Xiaomi camera speaker ("Talk"), found on a real CW100 Dual: the sound is sent as the camera sends its own (Opus at
  16 kHz, CELT, 40 ms a packet; the browser's 8 kHz 20 ms packets left it silent), and its encrypted answer written
  big-endian is read (the speaker's "started" was lost). A quick press let go before the microphone was on no longer
  keeps sending in the background.
- Cameras with more lenses: each lens is a camera on its own channel, keyed "<device id>~<channel>"
  (`drivers/_core/camera.camera_key`) through the UI, the central and the controller: its live video, snapshots,
  recordings, copies, preload and recording mode separately.
- The stream gateway reads a camera with a driver's own reader and speaker (`{"reader"}`, `{"talker"}` sources)
  besides RTSP, and gives the last keyframe of a stream being read (a snapshot without asking the camera again);
  `drivers/_core/frames.jpeg_from_nals` makes a JPEG of an H.264 / H.265 picture.
- A maker's account may answer `verify_code`, `captcha_needed` or `not_in_account` (new driver error codes, with
  their texts in English and Hungarian). The refusal may carry a hint for the user (`hint`: where the code went, or
  the captcha's picture), from the driver through the controller's reply and the central's error body to the dialogs;
  the captcha's text goes back in the account like the code, and is never stored.
- HTTPS to the makers' clouds (`drivers/_core/tls.public_context`, Xiaomi and Midea): on a Mac whose Python has no list
  of certificate authorities (python.org's, before its manual "Install Certificates" step) every request failed; the
  Mac's own root certificates are taken then. A Xiaomi camera is looked up by its id (miIO's hello) before its
  address, and a cloud that does not answer is told as such, not as "not in the account".
- Xiaomi Mi 360° Camera (1080p) (`chuangmi.camera.026c02`, MJSXJ10CM, "Smart Camera PTZ Version SE+"), surveyed on a
  real one (read only), and every camera's own settings for it, the C200 and the CW100 (XMC-09–16, 24, 25): colour
  picture in low light, the memory card's recording mode, the card's size, free and used space (GB, only with a card)
  and its formatting and ejecting after a question, the motion alerts' interval, sensitivity and watched time of day,
  the time on the picture, a CW100's distortion correction, AI frame, sound and light alarm and restart; the
  firmware in the diagnostics. Settings are run as MIoT actions too (on the home network, else through the cloud).
- Settings in panels: a generic capability may name its panel (`"group"`, e.g. "Motion detection"); the full view shows
  each panel on its own (the Xiaomi cameras: Picture, Motion detection, Memory card, Sound, Alarm, Device). A slider
  keeps what the user set until the device confirms it (quick arrow-key steps were taken back by an earlier answer), a
  time field is sent once when left or on Enter (typing "2200" went out as "02:59"). A dual camera's second lens no
  longer repeats the whole camera's on/off and motion detection; "Upside down (in the camera)" tells it from the
  picture's own rotation. A camera with more lenses has one "Cameras" box: its pictures placed as the lenses are on
  the device (a grid: each lens at a column and a row, wider over more columns, cells may stay empty; "Arrange" moves
  them with arrows), an admin's arrangement everyone's default, another user's their own (`/api/devices/camera-layout`,
  `server/camera_layout.py`), the speaker's "Talk" once over them, each lens's own settings on its tab under them, the
  named panels after the box (they were between the lenses, the second lens far down the page). A Xiaomi camera found on the network no longer brings "Xiaomi device" as
  its name (it ended up in the name given). The dev stack's "DEV · simulated" badge said every device was simulated:
  "DEV · development", real devices switch. Found on a real CW100 Dual from the UI.
- A controller whose configured LAN address is gone (a laptop on another network) serves on its other addresses
  instead of stopping (the central role went to another controller).
- A text capability may be a time of day (`"time": true`, HH:MM): a time field in the UI, other forms refused.
- Developer docs: a device's survey ends in a capability table per model (protocol address, values, the real device's
  value read only, supported or not), shown to the owner before any code (`docs/dev/new-device.md` step 1).

## 0.95.0

The Deye and Huawei drivers brought to Home Assistant's full feature set, two new Huawei devices (the EMMA energy
manager and the SCharger EV charger), a shared Modbus link for RS485 and Modbus TCP gateways, and installer settings
(a MINOR: new features; the central–controller protocol only grows: a driver's answer may carry `remember`, older
controllers ignore it).

- Installer settings: a capability marked `installer` (a number, switch, choice, text or button) is shown on its own
  panel with a warning; only an admin can set it, after a confirmation; in automations and scenes too.
- A driver may ask the controller to keep a value it cannot read back from the device (`{"remember": {...}}` in its
  answer; at most 16 short names, kept in the device record and given back to the driver): Deye's battery nominal
  voltage and rated cycles.
- Shared Modbus link (`drivers/_core/modbus.py`): `modbus://host:port` (Modbus TCP), `rtu://host:port` (a transparent
  RS485 converter), `serial:/dev/ttyUSB0` (the controller's USB-RS485 adapter, through termios: Linux and macOS), with
  `?unit=` and `?baud=`; the controller and the add-by-address dialog take these addresses. Nothing to install.
- Deye: everything Home Assistant reads and sets (DY-01–DY-29): the BMS and every battery pack, the generator port,
  SmartLoad and AC coupling, the voltage-based battery levels and the time-of-use voltages, the clock, the grid
  protection limits as installer settings, worked-out values (PV power, losses, battery state, cycles, health, usable
  capacity), straight over Modbus TCP or RS485 without the Solarman logger. The register tables are in
  `drivers/deye/registers.py`; `models.json` is generated from them. Fixed: the three-phase hybrid's peak-shaving
  switch wrote the wrong bit.
- Huawei: RS485 (HW-02); the second LUNA2000 unit and every battery pack on their own channels, the Smart Dongle's
  plant sums (HW-12); each optimizer's own values from the inverter's files (Huawei's file transfer, function 0x41),
  one channel each (HW-13); an LG RESU's time-of-use prices (HW-21); the settings Home Assistant adds (plant grid charge
  power, grid power during discharge, adjustment deadband, the inverter's own grid charge maximum).
- Huawei EMMA (new model): the plant's powers and energies (64-bit counters), the battery, the built-in and external
  meters, the devices it found with their unit ids; the battery's working mode, time-of-use and peak-shaving periods,
  export control, peak shaving, three-phase imbalance control (HW-29).
- Huawei SCharger (new model): the charger and its connector: status, power, energy, phases, lock, the planned
  departure; charging mode, current and power limits, three-phase charging, dynamic power control, random delay
  (HW-30). Behind an EMMA it is added as `modbus://<EMMA>:502?unit=<its unit id>`.
- Huawei diagnostics leave out the battery packs' and the optimizers' serial numbers too.
- Dev Tool: `drivers/_core/modbus.py` loads in the browser's Python; a command's verdict stays on top of the log even
  when the device answers it with more than 50 messages.
- Docs: the feature list (Deye 29/29, Huawei 30/30), the drivers' table, the developer reference (EN+HU: installer
  settings, `remember`, Modbus addresses, generated `models.json`), `docs/hianyzo-munkak.md`.

## 0.94.2

Developer tooling and documents, from the sticking points of the last drivers (a PATCH: no new feature; the
central–controller protocol is unchanged).

- Dev Tool check (`python -m tools.new_driver check <id>`, and in the Dev Tool's editor): a user-facing text without its
  Hungarian where the UI looks for it (the title, description, account and address hint, a model name, a setup step,
  a difficulty note, a capability label) is a finding; so is an unknown key in `strings.hu.json`, and the skeleton's
  `__init__.py` text left in place.
- Shelly: the i4's inputs and the gas sensor's valve have English labels in `models.json` ("Input 1–4", "Valve
  open"); the Hungarian comes from `strings.hu.json`, as for every driver.
- `tools/models_json.py`: writing a big models.json from a short script without numbering capabilities by hand
  (`Channel.add`), and `python -m tools.models_json number <id>` gives clashing capabilities the next free instance.
- E2E: a web UI build older than its sources (the TypeScript or the driver files it bundles) is reported as an error,
  with `npm run build`. The Shelly i4's check closes the full view its simulation opened: a model checked after it no
  longer stops on a covered tile.
- Dev Tool: a single-channel device's tile row says the feature's own name ("Timer"), not the device's, as the app
  does (the owner's choice, DT-H7); its e2e checks it on the tile.
- Docs: the Shelly driver was never tried on a real device; the drivers' table and the feature list said otherwise
  (DOC-H2: its models are "nem" now, the footnotes renumbered).
- Developer documents (EN+HU): an address's allowed characters, two drivers asking the same discovery question, the
  simulated network's device kinds; `docs/hianyzo-munkak.md` brought up to date.

## 0.94.1

Fixes of what 0.94.0 left behind, and crashes and flaky tests found while checking them (a PATCH: fixes; the
central–controller protocol is unchanged).

- Controller: a slow read of a device begun before a command or a change no longer overwrites a newer one (each read
  is numbered; a stale one is dropped). Seen as a robot vacuum shown "docked" again after "start", a plug's missed
  answers counted from zero again, a device paired again showing "wrong key" after its new key was taken.
- Controller: a real Tuya device (a plug too) is read by its channel model; one missed answer no longer takes it
  offline at once (two do, as before), and a command's own read after it reads the channel model.
- Controller: its databases close under their locks (`RealDevices.close()`, `AnalyticsStore.close()`): a thread still
  running never queries a closed connection, which crashed Python itself on a Mac ("Python quit unexpectedly",
  segmentation fault in `_sqlite3`; seen in the tests).
- Central: the controllers' encrypted link sends no TLS 1.3 session tickets. A controller's link reads in one thread
  and writes in another; a ticket read while its first message was written hung the link until a timeout now and
  then (OpenSSL 1.1; seen in the tests as 1 in 25, once a crash in libssl).
- Huawei: a single-phase inverter without a battery is its own model ("Huawei SUN2000 single-phase inverter"), with its
  simulated device, app e2e and Dev Tool e2e; before, it got the name of the one with a LUNA2000 battery.
- Deye: the logger's serial number can be given in the add-by-address form ("Logger serial number", optional; also
  in the device's settings) when the logger does not tell it over UDP; the "unreachable" error says so.
- Deye: the rated power is whole watts (12000, not 12000.0).
- UI: an inverter's (a home battery's) charge is "Akkumulátor", not a sensor cell's "Elem"; the same in the device
  log (Analitika) and on the generic tile, where a vacuum's battery was "Elem" too.
- Tests: the Dev Tool editor e2e uses a Mac's own Monaco keys (Cmd, Cmd+Alt+F); the pairing and robot vacuum tests
  wait long enough on a loaded machine.

## 0.94.0

GoodWe, Huawei and Deye inverters, and three more first-time developer runs through the docs (a MINOR: new device
drivers; the central–controller protocol is unchanged).

- New driver `drivers/goodwe`: GoodWe ET / EH / BT / BH and ES / EM / BP hybrids, DT / SDT and MS / D-NS / XS grid
  inverters through their Wi-Fi or LAN dongle (UDP 8899 with Modbus RTU in AA55, the ES family's own AA55 protocol,
  Modbus TCP 502), found by the "WIFIKIT-214028-READ" broadcast. PV strings, production, grid import and export, the
  house's consumption, the battery, the meter per phase, the back-up output, work mode and errors; settable operation
  mode (eco charge and discharge, peak shaving…), export limit, depth of discharge, charge current, the clock
  (GW-01…20).
- New driver `drivers/huawei`: Huawei SUN2000 inverters over Modbus TCP (Smart Dongle, or the inverter's own Wi-Fi
  with the installer login, HMAC-SHA256), with the LUNA2000 battery and the DTSU666-H meter: export control and
  limits, derating, MPPT scanning, start / stop, the battery's working mode, grid charging, power limits, cut-offs,
  back-up, time-of-use, fixed and peak-shaving periods as text, forced charge / discharge buttons (HW-01…28; not
  yet: RS485, a second battery unit, per-optimiser data, LG RESU, EMMA / SCharger).
- New driver `drivers/deye`: Deye single- and three-phase hybrids (SG0xLP1, SG0xLP3, SG01HP3), string inverters and
  microinverters through their Solarman data logger (Solarman V5 over TCP 8899 with Modbus RTU inside). The logger's
  serial number is asked from the logger (UDP) and kept as the device's key; the family is read from the inverter.
  Work mode, solar sell and its limit, zero export, grid peak shaving, energy pattern, the battery's currents and
  levels, grid charging, the six time-of-use programs and their days, switching on and off, a microinverter's output
  limit; fault codes as the inverter shows them (DY-01…28; not yet: BMS data, generator / SmartLoad, grid-protection
  settings, voltage-based battery levels, the clock).
- Every model of the three drivers is a simulated device with its own app e2e and Dev Tool e2e check.
- A found device of a contributed driver keeps the model its pairing names (an inverter's family is read from the
  inverter, not from its broadcast answer): before, a found Fronius, GoodWe or Deye got the first model of its table.
- The GoodWe driver no longer takes a Solarman logger's answer to the same broadcast as a GoodWe.
- The UI's sliders move by ten steps with PageUp / PageDown (MUI's default sent values off the step grid, which the
  central refused); the Dev Tool e2e also tries a slider-only full view.
- Developer docs (EN+HU): the `udp_scan` row (what the driver gets), a button press, an optional account needed only
  by some commands, the account name's length, the found device's model. The skeleton's placeholder docstrings were
  replaced in the Midea, Fronius, GoodWe and Huawei drivers. Sticking points: `reports/fejlesztoi-doksi-elakadasok-
  goodwe.md`, `-huawei.md`, `-deye.md`.

## 0.93.0

Fronius inverters, and the second first-time developer's run through the docs (a MINOR: a new device driver and a
new discovery source; the central–controller protocol is unchanged).

- New driver `drivers/fronius`: Fronius Gen24 / Gen24 Plus / Tauro inverters on their own, and Symo, Primo, Galvo,
  Eco behind a Datamanager (several inverters, a Smart Meter, a battery, an Ohmpilot). Read over the local Solar API
  (HTTP/JSON; a Gen24's HTTPS redirect with a self-signed certificate is followed), set over Modbus TCP (SunSpec
  models 121, 123, 124, 160). Everything Home Assistant's `fronius` offers (FRO-01…21 in
  `docs/eszkozok-es-funkciok.md`): the power flow, each inverter's AC and DC values, MPPT inputs, status and error
  codes (an enum, in English and Hungarian), the Smart Meter per phase, the battery, the Ohmpilot, the logger's
  prices; the AC power limit, the battery's charge and discharge limits (with the conflict check), the minimum
  reserve, grid charging, and "revert the limits if George Home stops" (the active limits rewritten every 15 min).
  A sleeping inverter is "Alszik", not offline; a firmware update's 0 Wh total keeps the last good value; the Solar
  API is read at Home Assistant's pace. Three simulated models (night, clouds, a grid fault, a firmware update,
  Modbus off, a power cut, a full battery, the Ohmpilot's boost), e2e in the app and in the Dev Tool. Not tried on
  a real inverter.
- Framework: discovery source `dhcp` (`{"dhcp": {"mac": "00:03:AC*"}}`): the controller's neighbour (ARP) table every
  60 s, nothing is sent. "Cím cseréje" is also offered for a driver with discovery whose manifest has an
  `address_hint` (added by hand too). A tile's channel line without a name shows the driver's own word for the
  channel (its label), as the full view's heading does. An enum value `no_…` (e.g. `no_error`) is no longer shown
  as a warning.
- Developer docs (EN and HU): polled devices that must be spared, two protocols to one device, hubs with a varying
  number of parts, when "Change address" is offered, the `--transport` list; the sticking points in
  `reports/fejlesztoi-doksi-elakadasok-fronius.md`.

## 0.92.0

P1 smart meters (DSMR), and what a first-time developer missed in the docs (a MINOR: a new device driver and new
manifest keys; the central–controller protocol is unchanged, the settings page has a new action).

- New driver `drivers/p1`: smart electricity meters with a P1 port – DSMR 2.2/3, 4 and 5, Belgian (5B), Luxembourg
  (5L, Smarty, also encrypted), Swedish (5S), EasyMeter Q3D, E.ON Hungary (5EONHU), Sagemcom T210-D-R (encrypted) –
  by a cable on the controller (`/dev/ttyUSB0`, `COM3`; stdlib serial, no new dependency) or a network P1 reader
  (`host:port`). The variant and the serial speed are recognised from the first telegram; CRC16 checked;
  AES-128-GCM for encrypted meters with the key the user gives. Everything Home Assistant's `dsmr` offers (P1-01…18
  in `docs/eszkozok-es-funkciok.md`): power and energy per tariff, net power, the active tariff, phases L1–L3
  (voltage, current, power, sags, swells), outages, the operator's message, Belgian peaks, E.ON power factor and
  frequency, M-Bus gas, water and heat meters as their own channels; a 60 s watchdog. Ten simulated models (with
  simulations: oven on, sun, tariff change, outage, sag, message), e2e in the app (all ten, the simulated network
  with a key) and in the Dev Tool (all ten; the encryption runs in the browser through a small plain-Python AES).
  Not tried on a real meter.
- Framework: transport `serial`; manifest `address_hint` (shown under the address field when adding by hand, in
  English and Hungarian); `account_login: "key"` (one key field instead of an e-mail address and password, in the
  add dialog and the device settings, "Kulcs cseréje"); the central accepts devices of the kinds `sensor` and
  `device`; a device added by its address (a driver without discovery) can be given a new address in its settings
  ("Cím cseréje", tried there by its driver first); a channel's heading in the full view is its readable label
  when it has no name; a simulated device's empty record fields are filled from its mock's `record_fields()`; the
  add dialog tells a refused account or key in their own words.
- Developer docs (EN and HU): the transport, `address_hint`, `account_login: "key"`, device kinds, channel
  headings, devices that send by themselves, encryption a mock sends in the browser, enum titles' Hungarian, and
  how to research without `../reference/`. `tools.new_driver` takes its lists from the schema. The sticking points
  of building a driver from the docs alone: `reports/fejlesztoi-doksi-elakadasok-p1.md`.
- Tests: the e2e heartbeat check names the devices that did not report; `test_simulated_devices` closes its
  database under the controller's lock (a background read on a closing connection crashed SQLite now and then).

## 0.91.0

Midea family air conditioners and dehumidifiers, locally (a MINOR: a new device driver; the central–controller
protocol is unchanged).

- New driver `drivers/midea`: Midea, Comfee, Ariston, Toshiba Lifestyle, Electrolux and other units with a Midea
  Wi-Fi module, on the home network. Found by discovery (UDP 6445 and 20086) or added by address; V2 units directly,
  V3 (8370) units with their token and key, fetched once from the maker's cloud with the user's own MSmartHome
  account (e-mail and password, not stored); after that no cloud. "Fiók cseréje" fetches a new key.
- Models "Midea air conditioner" and "Midea dehumidifier", everything Home Assistant's `midea` and the community
  `midea_ac` offer (MIDEA-01…23 in `docs/eszkozok-es-funkciok.md`): mode, target, fan (levels and %), both louvres
  with fixed angles, the eco, turbo, sleep, frost guard, comfort and iECO programmes, display, ioniser, auxiliary
  heat, breeze modes, cascade, fresh air, flash cool, power limit, smart eye, self clean, outdoor silent, follow
  me, prompt tone, °F, readings, energy, filter, error code, PMV and the diagnostic groups; the dehumidifier's
  target humidity, mode, fan, tank, water level, pump, child lock, ioniser and swing. What a unit's capability list
  does not offer is left out. Simulated models with a local mock server and mock cloud; e2e in the app and in the
  Dev Tool. Not tried on a real unit (none at hand).
- The air conditioner's full view (the climate package) shows the unit's other capabilities too, below its own
  panel (settings, readings, buttons), as every other device does (`capabilityRest` in shared-ui); presets comfort
  and iECO.
- The Dev Tool's Check finds enum titles without a Hungarian text; the driver reference says where they go
  (`labels`, by the English title) and what a contributed driver's record keeps (key ≤ 200, no `extra`), and how an
  account driver may store a fetched key instead of the account.
- e2e: the scene test picks Nyaraló's switch (the Dev machine has one too since 0.90.0). Known, older than this
  release: the ONVIF doorbell's talk-back check sends 0 bytes in the e2e (it fails on 0.90.0 as well).

## 0.90.0

A Windows PC as a controller, installed the same way as a Mac or a Pi (a MINOR: a new kind of machine; the
central–controller protocol is unchanged).

- Vezérlő hozzáadása → valódi gép has a **Windows** tab: one line to paste into PowerShell,
  `irm "http://<central>/install.ps1?code=XXXX-XXXX" | iex`. The installer (no administrator rights) puts the
  controller into `%LOCALAPPDATA%\GeorgeHome` with its own Python and a hidden logon task; `run.ps1` (the pair of
  run.sh) keeps it running, with the same three tries and the step back to the previous release; `uninstall.ps1`
  removes it. It updates itself from the central like the others. Bluetooth on Windows through bleak's WinRT backend.
  Tried on a real Windows PC: installed, paired and running.
- Runtime packages for any machine type from any machine: `devtool/python/build_runtime.py --platform windows-x64`
  (uv resolves the packages for the target, `uv` is in requirements-dev.txt). Apple silicon needs macOS 14 or newer.
- Fixed: `av` 19 (the camera pictures, 0.83.7) has no wheels for the controllers' Python 3.11, so no runtime
  could be built and an installed controller's next update would have failed; pinned to 18.1.1.
- Only an address and a pairing code can go into an installer: the central refuses anything else (`install.sh`
  too).
- CI: a Windows job (the installer is valid PowerShell, run.ps1 starts and rolls back).
- Account settings: the cards fill two columns on their own, no empty gaps beside a shorter card.
- Tuya: adding a whole Smart Life account with a QR code (no developer account) researched and put in the plans
  (`docs/tervek.md`, `drivers/tuya/NOTES.md`); it needs our own client id from Tuya.
- `tools.dev`: `r` reads config.json again (a new `dev_lan_address` used to need a full stop and start).

## 0.89.2

- A device's full view no longer pushes the page down and back while a command waits: its "Folyamatban · BE" line
  is gone, the header's "Folyamatban" says it (the tiles keep their state line, which only changes colour).
- Tiles: the state line ("Bekapcsolva · 12,3 W") is never squeezed by the control under it (it was cut in half);
  a small tile has the state on the left and its switch on the right in one row (the state in up to two lines);
  a Hue Bridge's medium tile fits both of its lamp rows again; a large colour lamp's last colour, a speaker's
  volume slider and a small lamp's brightness ("100%", not "10…") are no longer cut off.

## 0.89.1

- The dev stack's own controller is `edge-dev`, "Fejlesztői gép" (English UI: "Dev machine"), instead of `edge-pc`,
  "PC (dolgozószoba)": it is whichever machine runs the dev stack. An existing dev setup is moved with
  `python -m tools.rename_controller --old edge-pc --new edge-dev` (stack stopped).
- `tools.rename_controller` also renames the controller in `real_edge_ids` and in the secrets file's other maps
  keyed by its id (the dev devices' credentials).

## 0.89.0

Documentation for outside developers, in English with Hungarian twins, and a command for a new driver. Nothing
changes on the controllers.

- **Developer documents:** a short English `README.md` (with `README.hu.md`), `CONTRIBUTING.md` (setup, rules,
  versions, tests, pull requests) and `docs/dev/`: `new-device.md` (adding a device step by step, from the Home
  Assistant survey to the definition of done, written so that someone new to the code can follow it alone),
  `driver-reference.md` (manifest, models, the capability catalogue, strings, the driver's Python interface),
  `testing.md` and `architecture.md`. Each has a Hungarian twin (`*.hu.md`) with the same content;
  `tests/test_docs.py` compares their outlines and checks every link and anchor. The long Hungarian README moved to
  `docs/mukodes.md`. Pull request and issue templates (`.github/`).
- **`python -m tools.new_driver`:** `new <id> --name … --transport … --kind-hu … --capability …` writes a driver
  folder that runs on its own mock at once (the Dev Tool's skeleton); `check <id>` runs the Dev Tool's Check on a
  folder of the repository (files, strings, imports, the mock, the real link).
- **The skeleton simulates each model as itself:** its `model_for` reads the record's model (`product` on a
  controller, `model` in the Dev Tool), and its mock starts as the model it is made for (`for_record`).
- **Tests:** the simulated devices' offer is compared with the driver folders on disk, so a new driver needs no
  line there; `tests/e2e_devtool.py` prints UTF-8 on a Windows console.
- Tried the whole path on a throwaway driver (two models): skeleton, Check, the app e2e and the Dev Tool e2e per
  model, the feature list and the status table.

## 0.88.0

Ready to hand to other developers: one start on any machine, a quality gate, and the big files split by topic.
Installed controllers update as before (`edge.py` stays at the root; the controller's new modules are in
`pairing.APP_FILES`).

- **One dev start on any machine:** `python -m tools.dev` (Windows, macOS, Linux; `./run_mac.sh` is the same). The
  first run makes what is missing: `config.json` from `config.example.json` (each developer's own, no longer in
  git), the dev credentials, the web UI's build. It runs the relays and every configured controller in one
  terminal, logs to `data/logs/`, restarts a process that updated itself (exit 75), and stops each one cleanly
  (`r [name]` restart, `s` status, `q` stop). `edge.py` and `relay.py` take Ctrl+Break on Windows as Ctrl+C (a
  clean stop in the controller's run log). An optional `dev_lan_address` in `config.json` opens the UI on the LAN.
- **Developer tools as modules:** `python -m tools.setup_dev`, `tools.migrate_controllers`, `tools.rename_controller`,
  `tools.dev_factory` (no `sys.path` tricks).
- **Quality gate:** `requirements-dev.txt` (everything a developer needs, with Playwright and ruff),
  `pyproject.toml` (Python 3.11+, the ruff linter's rules), `.editorconfig`, and a CI workflow
  (`.github/workflows/ci.yml`): ruff and every unit test on Python 3.11 (the controllers') and 3.13, the TypeScript
  check and build, and the e2e quick smoke. The quick test runs ruff too. The code passes ruff (unused imports and
  variables removed, imports sorted, a loop variable bound where it is used later).
- **The central's HTTP API by topic:** the web UI's ~100 routes left `central.py`'s two long if-chains for
  `server/routes/` (`account`, `admin`, `devices`, `camera`, `home`), each registered with who may call it (public,
  signed in, admin); one dispatcher signs in and checks the admin (the API plan's step 4). `central.py`: 2742 → 1858
  lines. A test checks every name the routes use on the central.
- **The controller's devices by topic:** `RealDevices` (2333 lines) is split into its core and parts:
  `real_live`, `real_adding`, `real_handover`, `real_cameras`, `real_settings`, with `real_common`.
- **Automations by topic:** `automation_features` (what a device can do), `automation_rules` (constants, checks),
  `automation_checks` (checking before saving), `automation_runs` (running) beside the `Automations` core.
- README: a short "developer environment" part instead of the six terminals.
- The full e2e passes again: the API page's check goes back to the overview after itself, and the weather station's
  full view is checked read-only by having no controls (its "read only" line went with the 0.86.0 panels).

## 0.87.2

- **A tidier project folder:** the root keeps only the three programs that are started (`central.py`, `edge.py`,
  `relay.py`), the configuration and the docs. The controller's modules are in `controller/`, the central's in
  `server/`, the developer tools in `tools/` (`python tools/setup_dev.py`, `tools/migrate_controllers.py`,
  `tools/rename_controller.py`, `tools/dev_factory.py`). Installed controllers update as before: `edge.py` stays at
  the root of the package, and the update brings the new folders (`pairing.APP_FILES`).
- The dev setup's data (database, secrets, keys, logs, the controllers' copies, the relays' registry, the mock state)
  is in `data/` (config `data_dir`, ignored by git); `run_mac.sh` writes its logs to `data/logs/`.
- Removed: the old single-file web UI (`index.html`, replaced by the built app long ago; without a build the central
  now says how to make one) with its browser-script test, and a stray `state.sqlite3`.

## 0.87.1

- Fix: the API page's open device list jumped back to its top every few seconds (each state refresh made its
  options anew); the options now stay the same until a device really changes.

## 0.87.0

- **Every device has its own API description:** `GET /api/v1/devices/<id>/openapi.json` (OpenAPI 3.1, made from
  the code): the device's own paths, and for each capability exactly what it takes (its writable properties, ranges
  and values resolved from the device's options, its actions), each with an example that the command path takes as it
  is (a test runs every example of every simulated model). The examples set the device's current values, so trying
  one changes nothing. A property's address (`d-…/1/light.brightness`) is in its description.
- **The API page (`#/api`):** the API's description read and tried out in Scalar ("Test Request" runs with the
  signed-in account), the whole API or one device's, chosen on the page; reached from a device's menu ("API (for
  developers)") and from the API tokens in the settings. Scalar 1.87.0 is served by the central itself
  (`central/public/vendor/scalar`, MIT), with its telemetry, AI agent, developer tools and request proxy off: the page
  calls nothing but the central (an e2e step checks it: `tests/quick.py --models API`).
- Fix (0.86.2's router): a channel number may have up to 6 digits again (a hub's children: 1001, 2867 …).

## 0.86.2

- The public API (`/api/v1`) is answered through a small route table (`api_router.py`): each endpoint registers
  itself once with its summary, body, answer, errors and token scope, and the same entry answers the request and makes
  the OpenAPI document (`openapi.py`). The hand-kept route list is gone, so an endpoint cannot exist undescribed; a
  read-only token is refused by the route's declared scope. The document gains `operationId`s and says which
  operations need a `control` token. A wrong method on an existing path is answered 405 (was 404). First step of
  the plan in `docs/api-terv.md` (OpenAPI for every device, tried out in the app).

## 0.86.1

- Fix: the new theme's slider style squeezed the vertical brightness slider beside a colour wheel to a dot; it is
  for horizontal sliders only now. On a device page the brightness, the wheel and the colours stand together.

## 0.86.0

- A new look for the device pages, dark first: the app opens in the dark scheme unless the user picked another one.
  Layered surfaces on a deep green-black, a mint accent, soft borders; modern switches, segmented choices, sliders,
  drop-downs and buttons (the theme), in the light scheme too.
- A device's page: a header with a large icon tile and a status pill, the tabs as a pill; the controls tab on panels –
  the main control large (a power sign with the state in words, a vacuum's state with its buttons, a sensor's state
  large in green or red), its readings as tiles (a level in % with its bar), its settings as rows, its buttons
  together; a device of many channels (a Hue bridge) a card each, side by side; a wall switch's inputs as small
  cards. The weather station's sensors on panels too; the simulation's panel restyled. A long drop-down sits beside
  its name; long segmented choices go under it on a phone. EN + HU.

## 0.85.6

- The device log's new look: by day ("Ma" / "Today", "Tegnap" / "Yesterday") on a timeline, each report's time once
  with what it told under it, an icon and a coloured mark for each value (an alarm red, a tamper alarm or a fault
  amber, all well green); its dot red at an alarm. The first 12 reports, the rest behind "Korábbiak" / "Earlier".
  EN + HU.

## 0.85.5

- A device's log has a line for each thing a report told (its smoke state, its tamper alarm), as the maker's app lists
  them; its battery only when it changed (a sleeping sensor tells it at every wake).
- The Tuya smoke detector's "Tamper" is "Tamper alarm" ("Szabotázsriasztás").

## 0.85.4

- A cloud-read sensor's log has its alarm and tamper again: the cloud's record names a DP otherwise than its shadow
  (the DY-YG400A: "smoke_sensor_status" and "temper_alarm" for "smoke_sensor_state" and "tamper_alarm"); such an entry
  is the shadow's closest code, when only one is close. The same DP again a moment later (an alarm and its end within
  a second) is a report of its own, not lost in one.

## 0.85.3

- A cloud-read sensor's log asks the cloud's record for every kind of entry (an alarm's state may come as another kind
  than a DP report) and takes an entry told by its DP number too; the real DY-YG400A's log had its battery only.
- Its diagnostics tell the codes the cloud has for its DPs and the last entries of its cloud record (no keys there).

## 0.85.2

- A Tuya sensor read through the cloud takes its log from the cloud's own record of its reports (what the Smart Life
  app's "Record" lists): each report with its own time and what it told then, also those between two reads, the past
  7 days at the first look; a line kept for the same report before gives way. Asked only when it reported again, at
  most once a minute; an account without the log service keeps the 0.85.1 way.

## 0.85.1

- A log line holds what that report told, as the maker's app lists it (the DY-YG400A at 08:57:40: its smoke state
  only; at 08:57:10: its tamper and smoke state): a cloud-read sensor's DPs the cloud heard together with its newest
  one, a sensor read on the network what it sent at its wake, else what changed.
- The log on an open device page is asked anew when the device reports again (a sensor woke), without reloading the
  page.

## 0.85.0

- A device's log (the Analytics tab, "Napló" / "Log"), as the maker's app lists its reports: a sensor's states when one
  changed (smoke, tamper, open, a choice), and a sleeping sensor's every report (its wake) even with nothing changed,
  with its readings and battery; one line a wake. Kept on the controller 35 days (`reports` in its analytics), asked
  with the analytics (`log`, newest first). EN + HU.
- A Tuya sensor read through the cloud tells when it reported there (the cloud's DP times), not when it was asked: its
  freshness and its log show its real wakes.

## 0.84.2

- A sleeping sensor read through the cloud takes the cloud's list as its whole (the cloud tells every DP the device
  has), not merged with what was kept: the DY-YG400A's self-test, kept by 0.84.0 as if it had told it, goes with its
  waiting write.

## 0.84.1

- A sleeping sensor shows a button only for a DP it has (it reported it once): the owner's DY-YG400A smoke detector has
  smoke, tamper and its battery only, so no mute or self-test button; a write waiting for a DP it does not have is
  dropped instead of waiting for ever; a waiting value is shown, but is no longer taken for what the device told.
- Tried on the real DY-YG400A (through the kept cloud account: it does not announce itself on the home network when it
  wakes, so it is not read locally).

## 0.84.0

- Tuya smoke detector (`ywbj`) with all Home Assistant offers and more (TUYA-18): smoke, its density, tamper, the
  alarm muted, faults, a self-test button and its result, the battery and its state; "Mute the alarm" as a button (as on
  the Shelly Plus Smoke). Simulated: smoke, taken off its mount, and its wake.
- Writes to a sleeping device: while a battery sensor sleeps, a command (a mute, a self-test) waits in its driver (kept
  over a controller restart) and goes out at its next wake; meanwhile the control shows "Asleep: sent when it wakes"
  (EN + HU). The heartbeat tells it in the device's `queued` (its capabilities' addresses), checked by the central.
- A sensor with something to press or set (the smoke detector) shows every capability by channel in its full view,
  its buttons usable and its values named, instead of the read-only grid of a weather station's readings (its icon,
  tiles and analytics stay).
- Fix: a generic capability (a number, a choice, a button) no longer borrows options of its driver's first model (a
  Tuya smoke detector's density showed the robot vacuum's "min").
- Fix: `tests/quick.py` reads its tests' output as UTF-8 (on Windows it broke on a Hungarian letter).

## 0.83.7

- A battery sensor's battery is called "Elem" in Hungarian (a cell); a vacuum's or a camera's, which is charged, stays
  "Akkumulátor" (English: "Battery" for both).

## 0.83.6

- A sleeping Tuya sensor keeps its last report over a controller restart for real: the controller forgets every link
  when it starts, and that wiped the kept report too, so the leak sensor was offline until it woke (now only deleting
  the device drops it).
- The settings' "How does the controller read it?" text of a device kind is shown only for its own connection (e.g. the
  Ecowitt gateway's text no longer appears under a Tuya leak sensor, which gets the Tuya text instead).
- That card is titled "How does the controller reach it?" (it spoke of a Raspberry Pi controller, though any machine
  can be one), and it says "this is a simulated device" only under a simulated device (EN + HU).

## 0.83.5

- The Tuya driver's Hungarian name follows its English one ("Tuya Wi-Fi eszközök (helyi)"; it was "Tuya Wi-Fi
  okosaljzat", shown under a leak sensor's name); the settings' hardware text tells of any Tuya Wi-Fi device and of a
  sleeping battery sensor, not of a smart plug only (EN + HU).

## 0.83.4

- A sleeping Tuya sensor's last report is kept on the controller's disk (`tuya-sleeping-sensors.json`): after a
  restart (an update) it shows that until it wakes, instead of going offline for hours.

## 0.83.3

- A sleeping Tuya sensor that tells only what changed when it wakes (the ZL-W-SJ-GW leak sensor: its state without
  its battery) keeps the rest of what it told before (its battery disappeared from the view).
- Tried on a real device: the ZL-W-SJ-GW leak sensor on the Mac controller, locally (no cloud account kept): water
  under it reached the central within a second of its wake, its drying at the next one.

## 0.83.2

- Tuya protocol 3.4 on our own link: a device's reply has its return code in clear before the encrypted part (the
  55AA frame; inside it only on 3.5). Our link took it as encrypted and could not read a real 3.4 device ("not a
  whole number of AES blocks"); tinytuya, the fallback, read it, but only at the next try, seconds later. Found on
  a real ZL-W-SJ-GW leak sensor: read by tinytuya in 0.4 s after its announcement. The simulated 3.4 / 3.5 device
  now answers as a real one, and a test has tinytuya read it.

## 0.83.1

- A device's diagnostics again tell that its key is known (0.83.0 gave the driver its record without the stored
  fields, so a Tuya device's report said "key_known": false).

## 0.83.0

- Sleeping Tuya Wi-Fi sensors are read locally (TUYA-17): a battery sensor (leak, smoke, door, motion, thermometer)
  sleeps off the network and wakes at an event or now and then; when it announces itself (UDP 6667) the controller
  reads it at once on the home network (a real ZL-W-SJ-GW leak sensor answered for about 11 s after its
  announcement). The protocol version it announces is taken (one added through the cloud was stored as 3.3).
  Between its wakes its last report is shown, online, with its time (for at most 25 hours), and it is not asked
  (no timeouts at every poll); with the Tuya cloud account kept, the cloud's last report is read instead. One never
  read yet (after a restart) is tried once a minute. Simulated sensors sleep too: an event or "Wakes up and reports"
  wakes them.
- The Tuya leak sensor's state in both forms in use: "1"/"2" and "alarm"/"normal" (the ZL-W-SJ-GW sends the
  latter; it showed no state); its battery level (DP3: low / middle / high) when it tells one.
- A device's diagnostics get its record as its driver reads it (a Tuya device's category was missing there, so the
  report named the wrong model).
- The macOS installer package carries PyAV (`av`, needed since 0.82.0): a fresh install on a Mac failed without it.

## 0.82.0

- Tapo cameras (C2xx pan/tilt, C4xx battery ones) in the `tapo` driver: privacy mode (the lens mask), motion and
  the other detections (person, pet, vehicle, baby cry, tamper, …) switched, motion events with a kept picture,
  pan/tilt steps and positions (saved, gone to, deleted), the siren, the LED, the battery, restart. Their picture is
  cut from their RTSP video with PyAV (`drivers/_core/frames.py`; `av` now comes with the controller's installer and
  update), their live video and recordings go through the stream gateway. The camera account (separate from the
  TP-Link ID) is given in the device's settings (a new card), tried on the camera first. Both simulated (C210,
  C425), with their own RTSP video. A device of any kind with a camera capability now shows its picture.
- Cameras, the rest of the plan (every ONVIF feature row is done): a stream gateway on each controller in pure
  Python, nothing downloaded (`drivers/_core/rtsp.py`, `video.py`, `streams.py`). It reads a camera's H.264 over RTSP
  (TCP, Digest/Basic) once, however many watch, and without re-encoding gives:
  - live video in the full view (fragmented MP4 through the central, played with Media Source Extensions; the
    picture each second stays where the browser cannot);
  - recordings: a "Record" button and a `record` action with a duration and the seconds before it (from a ring
    buffer), kept as MP4 on the controller (at most 30 / 600 MB), listed in the full view, played back and deleted;
  - playing on a Cast device ("Play on" in the full view): HLS from the controller at a short-lived address;
  - talking back: hold "Talk", and the browser's microphone goes to the camera's speaker over ONVIF's audio
    backchannel;
  - preloading: a camera's stream kept open (the video starts at once, a recording has its seconds before).
- Cameras: autofocus on and off (where the camera's imaging settings offer it); a smaller picture for a small tile
  (the camera's sub stream, `…/camera/snapshot?width=`).
- Camera events come at once: on the real link a PullMessages waits on its own thread for each camera (the camera
  answers the moment something happens; it was up to the 5 s read before), the pull point is renewed, and the
  state a camera sends when subscribed to ("Initialized") is no longer taken for an event.
- Camera recordings grown (the plan's "felvétel bővítése"): recording on the controller can be off, on events (a
  clip from 5 s before the event to 10 s after the last one, at most 2 minutes) or continuous (one-minute pieces cut
  at keyframes, nothing lost between them); every recording says what kind it is (manual, event – with the events in
  it –, continuous) and can be kept (the limits then leave it alone); the limits are per kind (clips: 100 / 1 GB /
  30 days, continuous: 4 GB / 7 days). The full view shows a day's timeline with the recordings and events (a click
  plays from there), filters by kind and kept, and steps between days.
- A camera's own recordings (its SD card or an NVR, ONVIF Profile G): what it holds is a blue line on the timeline,
  and a click there plays it back from that moment (RTSP replay through the controller's gateway, one viewer each).
- A camera's event clips and manual recordings are copied to another controller of the home (by default the
  central's own machine; per camera another one or off): if the camera's controller is lost, they are still there.
  The list marks what is copied, and shows a copy whose original is gone; keeping follows, deleting deletes both.
- H.265 cameras: their video goes through the gateway as it is (RTP per RFC 7798, an `hvc1` track), and plays where
  the browser decodes H.265 (Safari; Chrome and Edge on most computers); elsewhere the picture each second, with a
  note saying why. H.264 profiles are still preferred. A camera that changes its stream while watched is followed.
  The simulated cameras can send H.265 too ("The camera sends H.265 only"), made by a small pure-Python encoder.
- Fixes: a browser that left before its answer no longer leaves an error in the log; a removed camera's pictures
  no longer stay in the notifications (the bell asked for a picture that was gone).
- Automations: a notification may carry a camera's picture, taken when it runs (shown at the bell; the e-mail says
  so).
- The simulated cameras serve their drawn picture over a local RTSP server (H.264 made in pure Python) with a
  speaker, so all of the above can be tried without a camera.
- Tapo KE100 radiator valve (a hub's child): heating / off (its frost protection) and the target temperature as a
  climate, the room's temperature, what the valve does (idle, heating, calibrating), a temperature correction, a
  child lock and its battery; simulated in the Tapo hub ("The room at the radiator warms up", "The valve
  calibrates"). The hub's climate modes are shown in Hungarian too.
- Fix: the Tapo H200 hub speaks another protocol than the H100 (HTTPS on 443, a two-step login, an AES session with
  signed requests, the "cam" JSON, its sensors through controlChild): it is now its own model ("Tapo H200 hub"), read
  and switched over that protocol (the H100 keeps its name "Tapo H100 hub"); a real H200 could not have been added
  before. Simulated too, with an HTTPS mock server for the tests.
- Tapo robot vacuums (RV30 Max, RV20 Max Plus, RV10): start, pause, go on, to the dock, find it (a sound), the
  suction, cleaning passes, carpet boost, the mop and its water level, the dust station (empty now, auto-empty
  mode), the wearing parts (left in % and hours, reset), the current and past cleanings, volume, child lock and
  battery; errors in words. Over HTTPS on port 4433 (KLAP, or the older firmware's login). Both simulated.
- Tapo P400M outdoor plug: its two sockets, each with its meter, as a simulated model of its own ("Tapo P400M
  outdoor plug, two sockets"); the P410M keeps one (renamed "Tapo P410M outdoor plug").

## 0.81.0

- Cameras (v1, the plan: "Kamera – induló funkciókészlet és bővítési út"): a new ONVIF driver (`drivers/onvif`) for
  IP cameras and video doorbells that speak ONVIF (Reolink, Hikvision, Dahua, TP-Link Tapo and VIGI, Amcrest, Axis…):
  found on the network (WS-Discovery) or added by address with the camera's own user name and password (the
  account fields now ask for a user name where the driver says so); the picture on the tile (only while it is on the
  screen) and a picture renewed every second in the full view (a photo can be saved, the picture rotated and
  mirrored); the camera's events (motion, person, vehicle, animal, sound, tampering, its input, a storage failure, a
  doorbell's ring) as automation triggers, each with its picture kept on the controller (the last 50, at most 7 days);
  pan, tilt and zoom step by step, presets (go to, save, delete), the home position, where it looks now; the infrared
  light and the wiper; restarting it and setting its clock. Switching it off, privacy mode and motion detection work
  on every camera: the controller keeps them (no picture and no event picture while off or private). Each of the
  three models (a fixed camera, a PTZ camera, a video doorbell) can be added as a simulated device, with a drawn
  picture that follows its pan/tilt/zoom and a person walking past.
- The capability catalogue grows by `camera` and `ptz` with their whole schema (streams, recording, talk-back, waking
  a battery camera… are already in it; a camera tells what it can in its `supported` list), so later camera features
  need no catalogue change. A shared camera event registry and the drawn picture for simulated cameras
  (`drivers/_core/camera.py`).
- A camera's picture goes from its controller through the central to the browser and is never stored by the
  central; whoever may see the device may see its picture; who looked is in the event log (once per 10 minutes per
  user and camera). API v1: `GET /api/v1/devices/<id>/<channel>/camera/snapshot`.
- Discovery: a scan may ask a multicast group (WS-Discovery's 239.255.255.250) instead of the broadcast address.
- A contributed driver may keep its own files next to the controller's database (a camera's settings and event
  pictures).

## 0.80.0

- Automations: any reading or state of any channel can be a condition (as Home Assistant's state and numeric state
  triggers): each socket of a power strip, a second relay, each light of a bridge, any power, energy, voltage or
  current, every sensor (temperature, humidity, motion, door, smoke, leak, gas, battery…), a cover's, an appliance's,
  a vacuum's or a player's state, a choice and a text. On/off and yes/no, above or below a number, a choice or a text
  that is or is not. The device's usual values stay at the top of "Device value"; the rest are under "Channels,
  readings, states". Taken from the catalogue and what the device reports, checked when saved; an unreachable
  device's stale values never count.
- A setting without a range (a Shelly virtual number) can be set from an automation too.
- Actions with arguments in automations ("A setting or a button"): a TV's remote key, launching an app, typing a
  text, changing the channel, opening an app or a link, any key by name or code, seeking, playing an address; each
  with its own field (the device's keys and apps as lists), checked when saved and by the controller.
- Scenes can hold settings and buttons too ("Setting or button" in the scene editor), beside devices and tags.
- A Cast speaker group's member speakers offer their volume and mute only (no TV actions).
- Tuya plugs: energy (kWh), a countdown (in minutes) that switches the plug over when it ends, the state after a
  power cut (off / on / as before), the indicator light and the child lock, in the full view, in automations and in
  scenes. A device's own words are kept when writing back (some say "power_on", some "1", some "on").
- Tuya power strips: known by their second socket, without their product key; each socket with its own countdown, the
  USB port, and one meter and the settings for the whole strip. A simulated power strip can be added too.
- Tuya lights, sensors, covers, thermostats, fans and humidifiers: bulbs and LED controllers (on, brightness, colour,
  white shade, countdown; the newer and the older kind), temperature and humidity, door, motion, smoke and water
  leak sensors with their battery, curtain and blind motors (open, close, stop, position, motor direction),
  thermostats (target, room temperature, heating or programme, child lock), fans (speed, mode, direction) and
  humidifiers (target and measured humidity). Known by the Tuya category the cloud gives with the key (kept with
  the device, also for those added before); each can be added as a simulated device too.
- The Tuya cloud account can be kept on a controller (ticked when fetching the keys; never shown again, forgettable):
  a device not heard on the home network (a sleeping battery sensor, one elsewhere) is then added and followed
  through the Tuya cloud, and anything that does not answer locally is read and set there with the same data
  points. The Tuya app's tap-to-run scenes become a "Tuya app scenes" device, a button each, that automations and
  scenes can press too.
- Tapo H100/H200 hub with its sensors: the hub's siren (on from here, its sound, volume and duration), T110 contact,
  T100 motion, T300 water leak, T310/T315 temperature and humidity (comfort warnings, display unit) and the S200B
  button (single and double press, turned left or right: automation triggers), each a channel of the hub with its
  battery, signal and report interval; and the Tapo P400M/P410M outdoor plug. Both can be added as simulated devices.
- A sensor's yes/no reading says what it means in the full view too ("Closed", "No motion", "Dry"), and its battery
  and signal are quiet lines under the main reading.
- Sensor tiles without a temperature (a door, a motion, a smoke, a leak sensor) show their state in words ("Open",
  "Motion", "Smoke!") with an icon of their own; a thermostat's degrees are written the UI's way (19,5 °C).
- Real Tuya plugs now run on their channel model, as simulated ones and the robot vacuum do (so the new settings show
  on them); their power still goes to the analytics, and a new address is followed.
- The simulated "Faulty lamp" is no longer among the starting devices (a device can still be made flaky), and the
  full e2e no longer tests it; an e2e checks a condition on a strip's second socket made in the editor.

## 0.79.0

- New driver: TP-Link Tapo / Kasa (`drivers/tapo`), local, without the cloud. Plugs (P100/P105, P110/P115,
  P110M/KP125M), power strips (P300, P304M), wall switches and dimmers (S500/S505, S500D/S505D), bulbs (L510/L520,
  L530/L535), light strips (L920/L930), and the older Kasa plugs, strip, switches and bulbs (HS100/HS103/HS105/KP105,
  HS110/KP115, HS300, HS200/HS210, HS220, KL125/KL130); any other Tapo or Kasa device by what it reports. It finds
  out how a device speaks (KLAP v2 or v1, the older AES passthrough, the legacy XOR) and reads it in one go: switching,
  each socket of a strip, brightness, colour, colour temperature, the strips' effects, light presets, fade times and
  transitions, power, energy today / this month / in total, voltage and current, on-time, auto-off, overload
  protection, overheating, the LED, child lock, automatic firmware updates, Wi-Fi signal, cloud connection, the
  device's clock, restart. Found on the network (UDP 20002 and 9999); every model can be added as a simulated device
  (with its button, an overload, overheating, a lost cloud and a changed account password in "Szimuláció").
- The maker's account (manifest `"account"`, e.g. the TP-Link ID): when such a device refuses to be added, the add
  dialog (and "Add by address") asks for the account's e-mail address and password; the controller keeps them as the
  device's key, never shows them, and tries an account that worked before on the next device. When the account's
  password changes, the device says so on its card, and its settings take the new one ("Replace the account"), tried
  on the device before it is kept.
- A light strip running one of the maker app's own effects shows its name ("Effect from the app") and stops it from
  here ("steady"). After an account is replaced, the central takes the device's new record (a handover carries it).
- Automations: a new action, "A setting or a button": any setting a device reports writable (a LED, a timer, a limit,
  a preset, a fade time, a light's effect) set to a value, or a button pressed (a restart), on every driver's devices,
  checked against what the device reported (as Home Assistant's number, select, switch and button services).
- The "setting" action follows the catalogue: every writable property a device really has (a switch's on, a light's
  brightness, colour, colour temperature and effect, a cover's position, a setting's value…) and every action without
  arguments (a cover's open, a vacuum's start, a button's press); the device's "supported" list, colour modes and
  value lists decide what it has. Colours and texts have their own value fields in the editor.
- Docs: the drivers' table has two more columns, "Jelenet" and "Automatizmus" (van / nincs / nem értelmezhető),
  worked out from each model's channel model on its mock (`automations.scene_support`, `automation_support`), and a
  list of what automations miss, by driver and model. A "nem értelmezhető" says why; a last column, "Hátra van",
  lists what a model below 100% still needs (the feature list's rows not done, by id and name). Our own ideas no
  longer count in the readiness (they are not validated needs).
- Discovery: a scan's question may be binary and made by the driver (`"udp_scan": {"port": …, "query": "driver"}`).
- Tests: the full e2e runs on its own throwaway stack too: a widget's name opens its full view (as since 0.77), the
  locations' order and the account's name no longer assume the dev stack; the faulty lamp's step reports and goes on
  when its offline window does not show (E2E-H3).
- Automations: a switch-kind device that is a light (a Tapo bulb, a Shelly dimmer) is switched through its light and
  has a brightness (a condition and an action); its first channel's power meter starts automations by power, as a
  Tuya plug's does.
- A device never read yet keeps the channels it had (an empty channel list made the central refuse the controller's
  whole report).
- Docs: the drivers' table follows the planned devices too ("Tervezett eszközök", from the feature list's "A
  következő eszközök"); the Tapo / Kasa feature list (TAPO-01…27) and NOTES.md.

## 0.78.0

- Key finders in automations: "In range" is a trigger value ("goes out of range": keys left behind), and the beep is
  an action ("Beep" / "Stop beeping"). Its button events have the common names (`single_push`, `double_push`), so
  the automation editor names them.
- Key finders: a beep stops by itself where no thread can run it out too (the Dev Tool's browser Python).
- Dev Tool: a driver's labels in the UI's language there too (its strings.hu.json), as in the app.
- Dev Tool: every model of a driver can be tried (a model list in the playground, the device made as a controller
  makes a simulated one); "On my machine" in the header (the live preview, with the local dev server); the check
  sends each settable feature one command on the mock (a driver that breaks on it does not pass); a tile with more
  than one main feature on a channel starts large.
- mamaRoo: quality `bronze` (it runs on a real swing, its fixture is a real one's reports).
- Shelly Gen1: "Restart" and "Update firmware" go to the device's own `/reboot` and `/ota` (they were sent the Gen2
  RPC, which a Gen1 device answers with 404).
- Tests: the app's e2e (`tests/e2e_smoke.py`, and so `tests/quick.py`) starts its own throwaway George Home
  (`tests/e2e_stack.py`: a temporary folder, free ports, a fresh database with a test admin, three simulated
  controllers; no real device, no dev stack, no password) and stops it; `--url` still runs it against the dev stack.
  An unknown model name no longer ends in "OK". The Dev Tool skeleton test copies the core where links are not
  allowed (Windows).
- Tests: `tests/e2e_devtool.py`, the Dev Tool's e2e: its live preview (every driver loaded in the browser's Python,
  every model picked and a feature tried on its mock) and its editor (15 checks: the wizard, a feature of one's own, the check, form and
  JSON, a Python and a schema error, saving and the device's state, unsaved changes, the zip both ways, a broken zip,
  continuing, a phone, English); `tests/test_e2e_coverage.py`: every model has its app e2e (the ones still missing
  are listed, and the list may only shrink); app e2e checks for the 28 models that had none (relays, speakers, the
  weather station added from the UI, the other strips and plugs).
- Docs: the "KÉSZ-lista" (when a device is done; tried on a real device is a status, not a condition), the drivers'
  and models' state (`docs/meghajtok-allapota.md`, made by `devtool/python/status_table.py`; a test keeps it current) and the missing work with estimates (`docs/hianyzo-munkak.md`).

## 0.77.2

- Key finders: a button that cannot notify (the Blow KL01) is read every second while the tag is connected; its
  first changes are logged, to learn how its button reads.

## 0.77.1

- Key finders: a tag whose button characteristic refuses notifications (the Blow KL01) stays connected: it still
  beeps and shows in range; every notifying characteristic of its button service is tried and logged.

## 0.77.0

- New device: iTag-style Bluetooth key finders (Blow KL01 and clones, `drivers/itag`): found over Bluetooth and added
  with one click; in range (a state, not an error: an automation can react to keys left behind), beeping to find
  it (stopped after 30 s), its button as an event (press, double press), what it does when carried out of range
  (on tags with the Link Loss service; the KL01 has none, so it is not offered there), battery and signal. A
  simulated model with its button, walking away and coming back.
- The add dialog's Refresh keeps Bluetooth devices heard a moment ago under "visible" (a refresh runs no Bluetooth
  search); Bluetooth devices say "Bluetooth" there, not "key known".
- The controllers' runtime package is built by `devtool/python/build_runtime.py` (its own Python from
  python-build-standalone and the wheels): with it a Mac controller updates itself again.
- UI: "Screens" is "Képernyők" in Hungarian; an unreachable tile says when it was last reachable instead of empty
  controls; the notification badge stops at 9+ and repeated notifications are one row ("×N"); a tile's name opens
  its full view.

## 0.76.0

UI polish, continued (reports/ui-javaslatok.md):

- An unreachable device is not "off": a dashed border, its content in grey, "Nem elérhető" by its name.
- A device that only measures (a sensor, button events) shows it works: a green border and a green icon circle (a
  device that is on: orange; off: none); and how fresh its last report is (a dot and "2 p", orange when it is over
  three times late). A model may say how often it reports (models.json `report_interval`, seconds; without it 600);
  the controller keeps when a device last reported (`reported_at`; a sleeping Shelly: its last wake).
- Numbers and dates in the UI's language, not the browser's ("12,8 °C" in Hungarian).
- Simulated devices and controllers: a blue flask (a controller's name without "(mock)"); a switch at the top hides
  the simulated devices (cards and map; the controllers stay, "N simulated devices hidden").
- A location can be folded to its header (remembered in the browser).
- Fixed: the simulated Tuya cloud's keys were listed as real devices and went to the home's key store; the add
  dialog's "step by step" button did not fill on hover.

## 0.75.0

UI polish from the design review (reports/ui-javaslatok.md, the owner's picks 6, 7, 10, 13, 15, 20, 21, 22, 24, 25,
27, 28, 29):

- A device that is on: a warm border and the icon's warm circle instead of a coloured card (many at once stay calm).
- A phone: the pages in a bottom bar (Overview, Screens, Automations, Admin); the header keeps the bell and the
  account.
- A tile's switch no longer says "Bekapcsolva" beside the state line that says it already.
- The air conditioner's tile names the chosen mode and fan under their icons.
- Account settings: the "coming soon" cards are not shown until they work; the sun location (sunrise / sunset of
  the automations) is set here, the automations page tells today's times.
- Disabled buttons read as buttons (stronger grey).
- Add dialog: outlined buttons that fill when pointed at, the easy devices first in each group.
- A new device's default name without its model list in brackets ("Ecowitt átjáró").
- An empty controller is one compact line.
- The weather station's low battery is a sign in the tile's corner (its sensors on hover).
- The baby swing's large tile has the timer in its empty room.
- The "Simulated" chip is blue (not the warning orange of the difficulty and the alerts).

## 0.74.0

- How hard connecting a device is, told before it starts (the owner's idea): every driver's manifest has a
  `difficulty` (easy / medium / hard: "Egyszerű" / "Haladó" / "Nehéz", with a note in both languages); a model may
  differ (the AENO RC2S is "hard"). The add dialog shows it as an icon (a gauge: green, orange, red, the needle at the
  level; its name and note on hover) by each device (and in the simulated and by-address choices); a medium or hard one starts
  with a notice of what to expect. A rule test, the devtool schemas and the skeleton know it.
- research_notes/matter-vezerlo-dontes.md: what to build Matter support on (the matter.js server next to the
  controller, IP pairing with a multi-admin code first), and what it needs deciding.
- AENO RC2S (Tuya robot vacuum) with every data point of its thing model (read from the Tuya cloud): water level,
  work mode (sweep / mop / both), mop attached, Y-pattern mopping, carpet boost, do not disturb, resume after
  charging, room-specific settings, volume, voice language; the last cleaning's and the total time / area / count;
  the consumables (side brush, main brush, filter, mop) as % left and hours left, from the minutes used the device
  sends (as the Smart Life app shows them), with their reset buttons; a remote control channel (forward, left,
  right, stop); the firmware (DP 34; its MAC and module id are not shown). The simulated vacuum has all of these;
  e2e checks. The Tuya model rules grow by `life` and `info`; a Tuya button (actions only) is shown.
- A robot vacuum's own tile: its state small and its battery as an icon on one line, the start / stop / dock /
  locate buttons under them; a large tile also the work mode, the water level and the suction in one row. The full
  view tells what local control cannot do with the model (its map, rooms, zones are in the maker's cloud: the
  vacuum capability's `note`, in both languages).
- The vacuum's tiles: a small one is one row (start / dock and the battery); a large one also has the volume and the
  last cleaning (the model marks what goes on the tile: `tile`).
- The baby swing's five motions each draw their own path (car ride, kangaroo, tree swing, rock-a-bye, wave) with
  their number small under it.
- Catalogue (grows): a button may ask first (`confirm`, e.g. a consumable's reset: "Are you sure?"); the vacuum
  may carry a `note`; a generic capability may be put on the tile (`tile`).
- A Tuya device paired again (it got a new local key) takes its new key by itself when keys are fetched or
  imported (on its own controller, and from another controller of the home through the central; the central's
  copy of its record too): it need not be removed and added. The add dialog's list has "Keys from the Tuya
  cloud" for this; a device whose key no longer fits says so ("wrong_key", with what to do).
- The drivers' error texts in both languages: English in the manifest (`errors`), Hungarian in strings.hu.json
  (a rule test, the devtool check and the skeleton too). `wrong_key` is one of the common error codes.
- Simulated (so they can be tried): the Tuya cloud (simulated Access ID / Secret give the simulated devices'
  keys; "paired again in the maker's app" as a Szimuláció), Tuya protocol 3.2-3.5 over the real local link (a
  plug put on the simulated network with a protocol version talks to a local mock server: encryption, the
  session key), a new IP address from the router (an IP device is followed to it), a TV's deep standby (woken
  over Cast from the widget). e2e checks for each.
- Fixed: a simulated TV, and a TV switched on through its capability, could not be woken while offline (the
  central and the controller refused it); the TV's switch is usable while it looks offline.

## 0.73.0

- Philips Hue, the whole bridge (HA parity, HUE-06..19): effects (candle, fire, … with speed; sunrise, sunset),
  a transition per lamp and room, identify and the long "breathe" flash; rooms and zones as lights of their own
  (channel 1000 + group number) with a "Scene" list each (scenes, their dynamic recall, smart scenes; the running
  one shown); motion, temperature, light level and contact sensors with their on/off switches, tamper; the
  buttons of dimmer switches and the Tap dial's buttons and dial as events (automation triggers); battery, Zigbee
  connectivity, firmware of every device; the bridge's firmware and update state, its Hue automations on/off, its
  entertainment areas. The link reads every resource at once and follows the event stream. The simulated bridge
  has all of these, with "Szimuláció" actions at its devices (motion, a button, the dial, the door, tamper,
  battery, a lamp's Zigbee drop, a scene from the Hue app, entertainment); e2e smoke for it.
- Catalogue (grows only): a list (`enum`) may name its values (`titles`, e.g. a room's scenes); an `event` may have
  a `label` (several buttons on one channel). Addresses take channels up to 4096 and instances up to 1024, the
  central a device with up to 512 channels (it was 16: a bigger Hue system was refused). Compatible: older
  controllers only send less.
- Fixed: the full views of multi-lamp devices and Shelly devices showed a driver's value names (effects, button
  events) untranslated; a multi-lamp device's other settings were sent as lamp commands.
- test_driver_rules: every driver's state from its own mock passes the central's catalogue check.
- Both languages for the drivers' own texts (the owner's rule): manifests (name, description), model names and
  every label and channel name a driver's code makes are English; the Hungarian is in each driver's
  strings.hu.json (`title`, `description`, `models`, `labels` – with `{n}` templates –, `values`, `setup`). The UI
  shows them in its language: the state's channel names, labels, a played sound's title and an app's name are
  translated where the state comes in (every view, package and editor), the driver and model names in the add
  dialogs, the device kind in the header. The choices' value names are Hungarian only in Hungarian (English: their
  own words), an app's name in both.
- Simulated model names are English ids now (e.g. "Shelly Plus 2PM (cover)", "AENO RC2S robot vacuum"); the
  Hungarian UI shows their Hungarian names. Simulated devices added before keep their stored product label.
- test_driver_rules: no Hungarian user-facing text in a driver's manifest, model names or code. The Tuya robot
  vacuum's fault names have their Hungarian; the Cast chime's titles are English (with their Hungarian).
- docs/driver-standard.md: the two-language rule for drivers.

## 0.72.1

- Fixed: a Tuya device whose key came from the Tuya cloud with a category the plugs' handling does not know (a
  robot vacuum's "sd") showed as "Még nem támogatott" in "Felfedezve", although the model table knows its product
  (the AENO RC2S): such a device can be added now (the controller and the central's home key store both).
- Fixed: a Tuya device of the "device22" kind (it answers the plain status query with "json obj data unvalid",
  e.g. the AENO RC2S) was taken for a wrong key: it is asked for its model's data points by name now; the try
  before adding a robot vacuum reads its data points instead of a plug's switch.
- AENO RC2S: its model line follows its real data model (checked with the Tuya IoT data model): no spot clean
  (the button is not shown), only the "Automata" mode, more status values, its faults by their own names.
- The add-device dialog tells what to do for a model when its model line says so (models.json `setup`, in English;
  its Hungarian in the driver's strings.hu.json `setup`, by model name): for the AENO RC2S, to close the AENO app
  while adding it and to restart the vacuum if it cannot be reached. A robot vacuum has its own icon there too.
- CLAUDE.md: every user-facing text exists in English and Hungarian (the owner's rule). The Tuya key
  guide says the QR code may be scanned with the maker's own Tuya-based app too (e.g. AENO), else Smart Life.
- research_notes: the Tuya QR-code login (why George Home keeps the developer-project way for the keys for now).

- A device whose key no longer fits (paired again: it got a new key) offers "Kulcs újra lekérése" in the add dialog
  even when its key was known, and the error text says why and what to do (another account: link it too).
- Fixed: a controller's key export (no category) wiped the category the home's key store knew from the cloud.

## 0.72.0

- Robot vacuums (VAC-01…09, 14): a common `vacuum` capability in the catalogue (activity, suction, mode, error;
  start, pause, stop, return home, spot clean, locate) and one vacuum UI for every make (the tile: its state in
  words, start/pause, stop, to the dock, spot clean; the full view adds locate, suction, mode, battery).
- Tuya: a model line may name a device's values (`{"dp", "map"}`), read a fault bitmap, and list a capability's
  actions as DP writes. The AENO RC2S (product key `v0pgfrtfjohuyd4a`, until now wrongly listed as a "type B
  plug") is a robot vacuum with the Tuya LiDAR data points (to be checked on the real one); a real Tuya device that
  is more than a plug is followed by its channel model and named by its model in "Felfedezve".
- `python -m drivers.tuya watch <id> <ip>`: a Tuya device's data points every second, each change on a line (to
  map a new device while its own app is used); `devtool/python/aeno_probe.py`: finds Tuya devices on the Wi-Fi.
- A simulated "AENO RC2S robotporszívó" (it cleans, uses its battery, reaches its dock, gets stuck) with
  "Szimuláció" and an e2e smoke.
- docs: the robot vacuum chapter (HA's vacuum and Tuya "sd" features, VAC-01…24).

## 0.71.0

- Shelly, stages 4-6 (SHELLY-07, 14, 15, 20, 21, 22, 27; 26 out of 28 rows now):
  - Gen1 devices over HTTP (relays with meters, the 2.5 as a cover, dimmers, white and RGBW lights, energy meters,
    the i3's presses as events, sensors, the Gas with its valve), with the password (HTTP Basic); found by mDNS,
    pushed by CoIoT (the controller listens on 224.0.1.187:5683 and reads a device again when it tells something).
  - Battery (sleeping) devices: told at pairing to open a WebSocket to the controller (port 8789,
    GEORGE_HOME_SHELLY_WS_PORT) when they wake up; shown by what they told last while it is recent, never woken by
    a read.
  - Range Extender: its clients are found every 5 minutes and offered in "Felfedezve" at the extender's ip:port.
  - BLU devices through a Shelly gateway (BTHome: temperature, humidity, battery, opening, motion, smoke, gas, BLU
    Button presses as events), BLU TRV (target, valve opening, calibration), the Wall Display's thermostat, the
    Plus Smoke's mute, water valves and irrigation zones (virtual components by role), switch counters.
  - Not done on purpose: the Bluetooth proxy (passive only, our Bluetooth drivers need connections); the Wall
    Display's screen brightness and camera (not in the Shelly docs).
- Catalogue: sensor classes `gas`, `gas_concentration`, `valve_position`.
- UI: a thermostat among other channels gets a compact view (mode, target, temperature); the air-conditioner view
  is only for a device that is a climate device and nothing else.
- New simulated models with fixtures and e2e smokes: Plus Smoke, Wall Display, BLU Gateway Gen3, Shelly 2.5 (Gen1,
  also as a cover), RGBW2 (Gen1), Gas (Gen1), Door/Window 2 (Gen1), i3 (Gen1); the Plus H&T sleeps; the Plus 2PM
  counts and can act as a Range Extender; "Szimuláció": wake-ups, a door, a gas leak, a smoke alarm, BLU presses,
  wall switches, the thermostat's screen.
- Note: a controller now listens on UDP 5683 (CoIoT) and TCP 8789; a machine's firewall may ask once.
- Fixed: the central accepted at most 64 KB from a controller, so a home with many multi-channel devices (about
  35 Shelly devices) lost its controller's link (it kept reconnecting); now 8 MB.

## 0.70.0

- Shelly, stage 3 (SHELLY-23, 24, 25, S1): the scripts (run / stop), the virtual components (switch, number as a
  slider or typed, text, list, button; a "label" view only shows), the settings (after a power cut: off, on, the
  last state, as the input; the input lock of relays and covers; a plug's LED ring, its night mode and its button
  lock) and the circuit breaker (Shelly Pro CB: switched, its safety lock and switching count shown; refused with
  "busy" while locked). After a setting changes, the controller reads the device's config again at once.
- New simulated models with fixtures: Shelly Pro 1PM (scripts and virtual components), Shelly Plus Plug S (LED
  ring, button lock), Shelly Pro CB (circuit breaker); "Szimuláció": a script flips a virtual switch, a script
  stops, the breaker's lever and safety lock. The Plus 2PM has its power-cut and input-lock settings.
- 4moms mamaRoo: the motions and sounds have no names any more, only their number ("Mozgás 1–5", "Hang 1–6", with
  icons showing the number): their order may differ by swing (owner's decision). The motion ids are `motion_1`…
  `motion_5` (were `car_ride`…`wave`); a scene or automation saved with an old id has to be saved again.
- e2e smoke for the three new simulated models; the swing's smoke uses the numbers.

## 0.69.0

- The simulated network: in the add-device dialog a simulated model can also be put "onto the simulated network". It
  then shows in "Most látható" (marked "Szimulált"), and adding it runs the driver's own pairing against its mock:
  a Tuya plug with its own local key (the dialog shows it), a Shelly with the password given, an Android TV that shows
  its code (in the pairing dialog), a Hue Bridge whose button is pressed from the dialog, a Gree unit bound for its own
  key, one click for Triones, Cast and the swing. New controller operations `simulate_place`, `simulate_unplace`,
  `simulate_event` and central endpoints `/api/devices/simulate-place`, `-unplace`, `-event` (admins).
- "Szimuláció" in a simulated device's full view: what a person would do at the real device (a Shelly input's short,
  double, triple and long press, a relay switched at the wall, a cover's wall button, the swing's panel, the TV's power
  button, the air conditioner's remote, a plug's own button, a cut power and its return). The mock tells it as the
  real device would (MockDevice.simulations/simulate/pairing_hints), so the push, the button events and the automations
  run as for a real one. A controller sends the list with a simulated device's state.
- A simulated device keeps the key its pairing gave (a password, a Hue application key, a Gree key), also when it moves
  to another controller.
- docs/eszkozok-es-funkciok.md: 16 rows are "Igen" again (discovery and pairing, Shelly push and button events, the
  swing's live state); e2e smoke for the simulated network and the "Szimuláció" buttons
  (`tests/quick.py --models "Szimulált hálózat"`).

## 0.68.0

- Fixed: the central refused a controller's whole report (and the controller lost its link) while an air
  conditioner, a baby swing or a media player just added had not been read yet (no channels): it showed as a timeout
  when adding a simulated Gree unit, and on the Mac when the swing was added.
- Every feature can be tried simulated: the Shelly 2PM in the cover profile (and the Gen3 with slats) are simulated
  models; a model without answers of its own (a Gen3 dimmer, H&T…) is simulated by its family.
- Two kinds of tests (CLAUDE.md): `tests/quick.py` at every change (the fast unit modules in parallel and
  `e2e_smoke.py --quick`: sign-in, the overview, a switched simulated plug, the models being worked on; about 10 s),
  and the full run only when the owner asks. The e2e has a smoke test for every simulated model: an air conditioner
  (power, mode, target, fan, louvres, preset, switch), the baby swing (two-tap start, pattern, speed, track, the
  safety note, stop), Shelly covers (buttons, position, slats), dimmer, RGBW, Pro 3EM, H&T and i4 (a button-press
  automation).

## 0.67.0

- Shelly, second stage: password-protected devices (digest, SHA-256): "Add device" asks for the password when the
  device needs one, the controller keeps it as the record's key and signs every call (it never shows in the UI or
  the diagnostics). Push: a WebSocket to the device, its changes are read at once (polling stays the fallback; it
  reconnects by itself). A push-button input is an `event` channel: its single, double, triple and long presses
  (and down / up), counted, with the time of the last one.
- Automations: a new "Gombnyomás" (button press) condition: a device's button and the event; it starts once per
  press (a press before the central started, or the controller counting again, is not news). The catalog gives
  each channel's button events.
- Fixed: the automation editor built its device list from the live state without the channels and options, so the
  button events, an air conditioner's own lists and a swing's patterns and tracks were missing there.
- The catalog grows the `event` capability (event, count, at). A simulated Shelly Plus i4 on the DEV controllers.

## 0.66.0

- Shelly, first stage of the full support (`docs/eszkozok-es-funkciok.md`, `drivers/shelly/NOTES.md`): the channels
  come from the device's own components, as in Home Assistant, so every Gen2/Gen3/Gen4 device works without a model
  of its own. Relays with meters (power factor, frequency, apparent power, returned energy), covers (open / close /
  stop, position, slats; the 2PM in the cover profile too), dimmers, CCT, RGB, RGBW with white, switch and analogue
  inputs, energy meters (Pro 3EM by phase and in total, EM1, PM1), sensors (temperature, humidity, light, battery,
  flood, smoke, voltage), each component's temperature and error flags, and the device's own channel (signal,
  uptime, a restart it waits for, a new firmware, reboot and update buttons). JSON-RPC over POST; the device's names
  from Shelly.GetConfig. A Gen1 device is refused at pairing (its own protocol comes later).
- Catalog: `power_meter` grows power factor, frequency, returned and apparent power; `cover` grows `tilt` and a
  `calibrating` state (its position may be unknown); sensors `smoke`, `voltage`, `uptime`, `percent`.
- UI: covers have their own view (round up / stop / down icons, position, slats); energy meters show the total big
  and each phase on a line; any other channel device a line per channel (never the raw state). A capability action
  on a channel device now names its channel. Uptimes read as days, hours, minutes. The "Riasztás eszközértékre"
  automation template is called "Eszköz értéke", with a sensor icon.

## 0.65.0

- 4moms mamaRoo baby swing (`drivers/mamaroo`, Bluetooth LE, local, no pairing): found by the shared Bluetooth
  discovery and added with one click; on/off, motion start/stop, 5 motion patterns, 5 speeds, sound on/off, 6 tracks,
  5 volumes, a stop timer for the current run (each start begins with the factory 4 hours; "none" sends 240,
  never 0), the auto-off countdown. A lasting link: the swing reports every second, a change
  on its panel shows at once; every command is checked against its next report. A new catalog capability `swing`,
  the device kind `baby_swing`, a simulated swing on the DEV controllers.
- The swing's views are icons (`packages/baby-swing`): a small card (the state, power, start/stop) and a large one
  (the default: also the motion patterns and speeds, titled as in the full view); starting by hand needs a second
  tap, stopping one. Round icon choices are narrower on a phone, so a row of five fits.
- Safety rule (MAMAROO-B1): automations may change a running swing (pattern, speed, sound, track, volume, stop,
  switch off) but never switch it on or start its motion: refused when saved (`swing_start_not_allowed`) and when
  run (`swing_not_running`); the UI says it is on purpose.
- The round icon choices moved to shared-ui (`IconChoices`, `RoundChoice`); the air conditioner uses them too.
- `devtool/python/mamaroo_probe.py`: finds a swing, listens to it, and with `--try` tries every command (or the
  timer with `--part timer`, restoring the auto-off length afterwards); `--auto-off 240` sets it back at once.

## 0.64.0

- Gree complete (every Home Assistant feature, in the UI): the presets, one at a time (eco, the 8 °C frost guard,
  turbo, sleep) and the switches (panel light, quiet, fresh air, X-Fan, ioniser). The fan is auto and 5 speeds;
  turbo and quiet are no longer fan speeds (as in Home Assistant). The louvres' ids follow Home Assistant's names, and
  the swinging vertical positions run top to bottom (7-11), as the units do. The catalog's `climate` capability grows
  `preset_mode` (with `preset_modes`) and the switches (null where a unit has none).
- The air conditioner's views are icons: round buttons for the mode, the fan (speed bars), the louvres (drawn
  positions), the presets and the switches; a round power button; two columns on wide screens.
- Automations set every setting of an air conditioner (fan, louvres, preset, switches too), from the unit's own lists
  (the catalog gives them), with the same icons; a switch goes on, off or unchanged.
- Add device: a found device without a name shows its product ("Gree klíma") instead of "Unknown Tuya device"; an
  air conditioner has its own icon.

## 0.63.0

- Gree air conditioners found on the network (GREE-01): a new discovery source, `udp_scan` (manifest), broadcasts
  a question every 30 s and when "Add device" opens; a Gree unit answers and is listed, added with one click (its
  own key asked as before). Adding by address stays for units the broadcast cannot reach.
- A unit's new IP is followed (GREE-02): it is known by its MAC, the next scan moves its record to the new address.
- The louvres (GREE-09, GREE-10): vertical (12 positions) and horizontal (7), in the full view of the air
  conditioner. The catalog's `climate` capability grows `swing_mode` / `swing_horizontal_mode` (with their option
  lists; null where a unit has none).

## 0.62.0

- Android TV complete as Home Assistant's `androidtv_remote` (and more), in the UI too: every Android key (305)
  from a searchable list (name, code and a short meaning; searched by any of them, or typed freely; generated by
  `devtool/python/androidtv_keys.py`, a test keeps it the protocol's), a long press (hold a key for half a second), the colour keys, info, guide, captions, search,
  settings, teletext, the last channel, the digit keys; text typed into the field open on the TV; a channel by its
  number; any app by its package name or a link (`market://launch?id=` / https). Every user keeps their own app
  buttons with an optional picture (`POST /api/devices/apps`, admin; shown for everyone). New `media` actions in the catalog
  (`press` with a direction, `text`, `open`, `channel`); `check_action` checks enums and ranges.
- Triones / LED BLE strips complete: white LED, effects with their speed, colour and brightness, the device's own
  answer read back; real controllers send the channel model too.
- Gree air conditioners (`drivers/gree`, `packages/climate`): on/off, mode, target temperature, fan, the room
  temperature; on real and simulated controllers and in automations. Not complete yet (see
  `docs/eszkozok-es-funkciok.md`: discovery, swing, presets, switches missing).
- Rules: before any new device, Home Assistant's feature set is reviewed; "complete" means every HA feature, usable
  in the UI on a real controller with a real device. The device and feature list with ids:
  `docs/eszkozok-es-funkciok.md`.

## 0.60.1

- Working rules (CLAUDE.md): `reports/` and `research_notes/` may be committed (no live user data goes there); keys,
  certificates, e-mail addresses and real device ids still never. Before the repository goes public (v1.0) the whole
  git history is removed, after a review of what may be public; the same in `docs/projektterv.md`.

## 0.60.0

- Two-step sign-in (TOTP, `two_factor.py`): turned on in the account settings with the current password, a QR code
  for the authenticator app (or its key) and a first code; 10 one-time backup codes shown once. Signing in then asks
  for the code after the password (a code is never accepted twice). The secret is encrypted with the key kept outside
  the database. An admin turns it off for a user who lost their phone. Sign-ins with their reasons in the event log.
- Shelly and Ecowitt on real controllers: a Shelly is found over mDNS and added with one click (its relays as
  channels, the relay names kept); an Ecowitt gateway is added by its address. Records move between controllers.
- Tuya 3.4 and 3.5 over our own link: a session key agreed on every connection, 3.4's HMAC frames and 3.5's AES-GCM
  frames, the mock device speaks both. Not tried on a real device yet: a reply our link cannot read makes the plug
  use tinytuya instead (when installed), as before.
- Docs: the project plan follows the business model (free MIT software, no hardware sold, only remote access paid
  by traffic): M10 with a downloadable Pi image, M12 with account-based relay registration and traffic billing.

## 0.59.0

- Event log (Admin → Eseménynapló, `event_log.py`, `GET /api/admin/events`): who did what and when – device
  commands and settings, scenes and automations (also those that ran by themselves), accounts, sign-ins (failed ones
  too, with the IP) and the admin's changes. Filters by kind, person, period and "failed only", newest first, older
  ones by page. Only an allowed list of a request's fields is kept, never a password, key or token. In the central's
  database (it goes to the standbys too), 180 days, at most 100 000 events.
- Forgotten password: "Elfelejtetted a jelszavad?" on the sign-in page sends a one-time link by email (30 minutes,
  `#/uj-jelszo/<token>`, only its hash is stored); the same answer when there is no such account; at most 5 requests
  per address and IP in 15 minutes. A new password signs every session of the account out. Both go to the event log.
- Docs: `docs/projektterv.md` rewritten (what is built, decisions, milestones M9–M14: security, first start, devices,
  production infrastructure, pilot, Pro); `docs/tervek.md`, the README and the driver standard (cloud and IR mocks)
  brought up to date; the obsolete `docs/copilot-atadas.md` removed.

## 0.58.0

From the UX tests (docs/ux-tesztek.md, new: four replayable tests with personas, steps and logs, and the end goal):

- Any number of channels: a new integration can say "the device tells how many" (an extendable strip, a valve row,
  modules). models.json then describes one channel as the pattern (with a `description`), and the generated driver
  shows as many channels as the device reports in its state, each like the last described one; commands go to
  them too. The simulated device gets the count given.
- A choice's values are typed by name ("Rendben, Alacsony nyomás"): the editor makes the ids, and the names go to
  strings.hu.json `values` (new in its schema). The app shows them (`driverValueLabels`; the generic views now use
  the value names too), and the editor's preview takes the integration's own strings (`provideDriverStrings`), so
  its name, value names and error texts show for a driver not built in.
- A generic feature with its own name has no extra kind header ("ÁLLAPOT", "VÁLASZTÁS") in the full view.
- New integration: the maker is optional (one's own build); a type with no suggestions gives a tip.
- Contributor site: a new page, "An unusual device" (which feature does what, any number of channels, faults and
  fault codes, how to propose a new catalogue feature); the search finds pages by their sections and keywords too.
- Product site (`website/`): the business model as agreed: the software is MIT and free, no hardware is sold (only
  recommended suppliers, without liability), only remote access is paid, by traffic. New sections "Ár és
  elérhetőség" and "Telepítőknek" (an installer's eight steps from survey to handover); supplier names, the traffic
  price and the date are placeholders marked "Minta adat". The old "a small central unit, buy once, arrives
  preconfigured" words are gone.

## 0.57.0

From a UX test as a device maker's developer (a 5-outlet Wi-Fi power strip, each outlet switched and metered):

- `LICENSE`: MIT. The contributor site says so, says what George Home is and how a merged integration reaches the
  controllers and the users ("Add by address"); the repository link appears once its address is public
  (`REPOSITORY_URL` in `devtool/src/docs/pages.tsx`).
- "Contributing on GitHub" is four steps for an outside developer: fork and clone, the folder in place, trying the
  real device from one's own machine (`python -m drivers.<id> state <ip>`; the browser cannot reach it), submitting
  through the fork (`publish.py --push`, then a pull request). "Developing on your own machine" lists what is needed.
- New integration: how many alike channels it has (the outlets of a strip), each with the chosen features; the last
  button says "Create". The models.json form copies a channel. The skeleton's sample readings differ per channel.
- Check has a fifth step, "The real link is written": the skeleton's placeholder protocol.py and connection.py are
  not a driver to submit (the "draft" level asks for the maker's protocol).
- A device with several switches no longer says "Relays" and "+3 more relays" (the tile's words are neutral); the
  editor's preview names the kind by the integration's own strings.

## 0.56.2

- Every driver's mock has one shape (`drivers/_core/mock.py`, `parts()`; docs/driver-standard.md): exactly one
  `MockDevice` (the device in memory; `for_record`, `record_fields`) and at most one mock link,
  `Mock<the real link's name>(target, device)`, with the real link's methods. The Shelly, Ecowitt, Hue and Cast mocks
  are rewritten so: their devices live in memory (Hue's event stream and Cast's messages without a thread; Cast's
  mock link is the real `CastConnection` with the socket taken out); their HTTP, HTTPS and TLS servers stay as a
  wrapper around the same device, for the tests of the real network code.
- One way to run them: the integration editor and its Check (`devtool/python/simulator.py`), and the controllers'
  simulated devices (`simulated_devices.py`, no per-driver branches any more) use the driver's own mock link through
  `registry.mock_parts`. Simulated Shelly, Ecowitt, Hue and Cast devices no longer open local ports.
- All seven drivers run in the browser editor and pass its Check: the encryption library is imported where the real
  link needs it (Tuya, Android TV), and `protobuf.py` and `mdns.py` are loaded with the core.
- The general driver test runs every driver on its own mock (no thread started, also without third-party packages)
  and checks that each mock link has the real link's methods with the same parameters; the Check's mock step is
  required of the repository's drivers too.
- Fixed: a shared `MockConnection` hung when its `connect()` itself asked the device something.
- Fixed: waking a Cast TV waited for a media link the idle screen never opens (it timed out after 12 s); now the
  receiver's answer is enough, and a TV or display out of standby counts as on (switching it off when only the idle
  screen runs is refused: its own remote does that).
- A slider with no value now (e.g. a Hue lamp's colour temperature while it shows a colour) shows "–" and no thumb,
  instead of the lowest value.
- e2e: the Hue Bridge of the simulated home is among the devices an automation may set.

## 0.56.1

- Integration editor: the manifest's `id` cannot be changed there (it is the folder's name, the modules' import path
  and the source of the class names; another id is a new integration): an edit that changes it is undone, and a
  note over manifest.json says why. The model's name and `match` stay editable, with what each is for.
- Its preview names the channels of a device with several: by their label in models.json ("L1"), else "2. csatorna"
  (before, every row had the device's name).

## 0.56.0

- Contributed drivers work on the controllers without a line elsewhere (`drivers/_core/registry.py`): a
  `drivers/<id>/` folder that is not wired by hand and meets the rules of `schema.py` is found on the disk, loaded
  with its own connection (one whose code fails is left out and logged; the controller goes on), and its kind comes
  from its models (lamp, switch, media_player, sensor, device). `real_devices.STANDARD_DRIVERS` and
  `simulated_devices.KINDS` take them in; the built-in seven are wired as before.
- Adding by address: the add-device dialog has "Hozzáadás cím alapján" for these drivers (they have no discovery);
  the controller asks the driver's first pairing step with `{"address", "ip"}` and stores the device (reasons on
  failure: invalid_address, unreachable, timeout, auth_failed, unsupported_device, already_added). Protocol: the
  central passes an optional `driver` on `add`, and the controller's discovery answer lists them as `manual`; older
  controllers and pages ignore both.
- A key from any pairing is kept for the driver (not only Hue's), and such records move between controllers.
- Simulated devices: a contributed driver runs on its own `mock.py` behind a `MockConnection`.
- Storybook: "Eszközök/Hozzáadás cím alapján". Docs: the driver standard and the contributor site say how a
  contributed driver reaches and is added on the controllers.

## 0.55.1

- Contributor documentation: "First integration in the browser" describes the editor (starting, one screen,
  saving and checking) instead of the three steps that are gone; the live preview and bug report pages no longer
  speak of "step 3".

## 0.55.0

- Contributor tool – the integration editor, step 4:
  - "Check" runs, in the browser, what the repository asks of a driver folder (`devtool/python/check.py`): the
    files and the controllers' rules (`package.collect`: required files, size, secrets, `load_driver_folder`), the
    texts (strings.hu.json: a name, known error codes, `unreachable`), every module imports, and the driver runs on
    its own mock with diagnostics that give back no secret. The results are in the console's Check tab; the
    running device is not disturbed. A test keeps the repository's drivers passing it and checks every rule.
  - The work is kept in this browser (localStorage) at every change, unsaved changes too: the start screen offers
    to continue the last integrations (up to 8) or remove them. Without storage (a private window) the editor
    says so and works the same.
  - After a new integration the address is `#/editor` again, so a reload shows the kept work and not a new dialog.

## 0.54.0

- Contributor tool – the integration editor, step 3: models.json has a visual form next to its JSON (the two edit
  the same text, so a change in one shows in the other at once, with one undo history).
  - The model (name, match), its channels (add, remove, label) and their capabilities; a template's channels are
    edited where they are, with a note on how many models share them. Several channels, several models.
  - The palette on the left: every capability of the catalogue and each sensor class, searchable, added by a click
    onto the selected channel or dragged onto any channel; a second one of a type gets the next instance.
  - The Inspector: the selected capability's fields made from the schema (`devtool/schemas/models.schema.json`, so
    from the catalogue): the allowed values as choices, lists, numbers, switches, with the schema's descriptions.

## 0.53.0

- Contributor tool – the integration editor, step 2: the files open in Monaco (the editor of VSCode,
  `monaco-editor` 0.57.0, loaded only when the editor opens; its workers come from our own origin). Every file has
  its own undo history and scroll position.
  - manifest.json, models.json and strings.hu.json are checked against the driver schemas while typing
    (`devtool/schemas`, the ones VSCode uses): a broken rule is underlined, the catalogue's names and values are
    offered for completion, and the problem is listed in the Problems tab and marked in the folder.
  - The Python error of the last reload is underlined on its line; "Open" in the Problems tab jumps there.
  - Ctrl+S / ⌘S saves the open file (wherever the focus is), the Save button saves all of them.
- `package-lock.json` had no entry for the `packages/lights` workspace (since 0.50.0), so `npm install` stopped
  with "Cannot read properties of undefined (reading 'extraneous')"; the entry is back.

## 0.52.0

- Contributor tool – the integration editor (`#/editor`), step 1 of the editor plan: one screen with the driver's
  folder (left), the open files in tabs (middle), the device running on its mock (right) and a console (bottom: the
  commands and protocol messages, and the problems). Saving (Ctrl+S / ⌘S or the Save button) reloads the driver in
  the browser's Python and the simulated device keeps its state; a broken file is marked in the folder and its
  error (file, line, Python's message) opens from the Problems tab. Unsaved files are marked and asked about.
  - It starts from a new integration (details and features in a dialog, the folder made by `skeleton.py`) or from
    a zip downloaded earlier (`simulator.unzip_folder`: `drivers/<id>/…`, `<id>/…` or the folder itself; only the
    files a publish takes). The folder downloads as a zip at any time.
  - On a phone it only shows the folder, the device and the console.
  - The three-step page (`#/add`) is gone; its link opens the editor with a new integration. The files are still
    edited as plain text: the code editor (Monaco) with schema completion comes in step 2.
- `Playground.tsx`: the running driver is a hook (`useDriverRun`) with its own preview, log and error parts; the
  live preview (`#/local`) uses the same.

## 0.51.0

- Driver folders ship by themselves: the controller package takes `drivers/_core` and every `drivers/*/` folder with
  a `manifest.json` from the disk (`pairing.driver_files`; the app's own files are `pairing.APP_FILES`). A new driver
  needs no change in a shared file. Three small fixtures are shipped now too (androidtv, triones, tuya).
- `drivers/_core/mock.py`: `sample_state(item)`, a plausible starting state of any capability within the catalogue's
  rules, for mocks.
- Contributor tool – developing on your own machine:
  - Live preview (`npm run dev:devtool`, `#/local`, `#/local/<id>`): the repository's drivers run in the browser's
    Python; a file saved in the editor reloads the driver within half a second (the dev server announces it, the
    page does not reload) and the simulated device keeps its state (a feature added to models.json starts with a
    plausible one). An error shows its file, line and Python's message, with a link that opens it in VSCode.
  - Code completion: JSON Schemas of manifest.json, models.json and strings.hu.json (`devtool/schemas/`), made by
    `devtool/python/schemas.py` from the catalogue, `schema.py`'s lists and the app's feature names, with
    descriptions and ready entries; `.vscode/settings.json` maps them to `drivers/*/`. The generated Python has type
    hints (a `Link` protocol for the connection). A test keeps the schemas equal to what the sources make and
    checks every driver against them.
  - Publishing: `python devtool/python/publish.py <id> [--push]` puts only the driver's folder on the branch
    `driver/<id>` (from origin/main, or on top of the earlier one), in a temporary worktree: the working copy is not
    touched, caches and other changes stay out, a file deleted in the folder is deleted on the branch. It checks the
    rules, imports every module and looks for secrets first (`devtool/python/package.py`, the list the GitHub upload
    will take too).
  - Documentation: "Fejlesztés a saját gépeden"; the GitHub page without the manual CONTROLLER_FILES step.
- Fixes: opening the editor (and going back) gave an empty page; the editor's log has a fixed height; the generated
  mock gives its power reading back when switched on again.

## 0.50.0

- Philips Hue (`drivers/hue`): the lights of a Hue Bridge over its local CLIP v2 API (HTTPS), no cloud. Pairing by
  pressing the bridge's button (`press_button`, with its own hint and error text in the add-device dialog); the
  bridge's event stream pushes every change (the Hue app's and the wall switch's too), and a silent or broken stream
  is reconnected and everything read again. One bridge is one device, its lamps are channels (the lamp's v1 id);
  colour modes from the lamp's resource, colour as xy ↔ sRGB, colour temperature as mirek ↔ K. The application key
  stays in the controller's device record. Its mock is a bridge on localhost with a self-signed certificate
  (`drivers/_core/tlsmock.py`); the simulated controllers get a Hue Bridge (seed version 4). Quality: draft.
- A tile for several lights (`packages/lights`, `capability:lights`): how many are on and all on/off (small), up to
  two lamps (medium), every lamp with its brightness (large), every capability by channel (full).
- Screens, round 2 (`docs/screens-terv.md`): a lock against accidental touches (a long press opens Exit, Full screen,
  Close), the clock and date as a tile of the Screen's own in three sizes (`ClockTile`), night dimming
  (`screens.night`: from, to, level; a touch lightens it for a minute) and moving a tile with the keyboard.
- The contributor tool (`devtool/`, `npm run dev:devtool`), the first milestone of the contributor plan: a developer
  site (documentation with a start page, sidebar, search; the feature and description-file pages are made from
  `catalog.json` and the editor's own generator) and an editor that adds a device in the browser in three steps,
  with no install and no account: details; features from the catalogue plus custom ones (state, number, choice,
  text, button with a name and range); the integration running on a simulated controller with the app's own tiles.
  The editor makes the whole driver folder in the standard layout (`devtool/python/skeleton.py`: protocol,
  connection, driver, mock, diagnostics, command line, strings, fixtures, notes); it runs in the browser's Python
  (Pyodide 314.0.7, served from our own origin) with the common core `drivers/_core`, so every command goes through
  the driver's `execute()` and the catalogue and reaches the mock as a protocol message, shown in the log. The rules
  are checked by `schema.py` already while the features are picked, explained in the user's language. The folder
  downloads as a zip. `tests/test_devtool.py` runs the generated driver in CPython 3.11 as a controller would.
- A generic button shows its own label ("Szűrő nullázása") instead of "Press".
- `package-lock.json` repaired: three workspace packages (shelly, weather-station, media-player) had links without
  their entries, so `npm install` failed.

## 0.49.0

- Google Cast, stage B – playing: the media player's full view starts one of the controller's own sounds
  (Csengő, Értesítés, Riasztás) or a web address (an internet radio stream, a file) with a name; addresses can be
  saved as favourites (kept in the viewer's browser). The sounds are made by the controller as WAV and served over
  HTTP at its address towards the device (`drivers/cast/chime.py`, `play_media` with `chime:<name>`).
- Scenes and automations play: a media player's desired state is `{"on": true, "play": {"url", "title"}, "volume"?}`
  (or `{"on": false}`: nothing plays); the editor offers "Mit játsszon" (a sound or a web address) and the volume.
  Media players are controllable devices and their on/off can trigger an automation.
- Stage C – groups: a group's volume moves its speakers in proportion (as the device does; the mock too), the large
  tile shows two speakers and how many more, the full view all of them with their volume and mute. Taking a speaker
  in or out of a group is not part of the Cast protocol (the Google Home app does it).
- Storybook: "Médialejátszók (Cast)" and the group's full view. The e2e plays the doorbell on the simulated speaker.
- Screens (`docs/screens-terv.md`): views of the user's own for a wall tablet, a kitchen panel or a TV – a background
  (three built-in SVGs of our own, or an uploaded PNG/JPEG/WebP up to 3 MB, kept in the central's database and given
  only to its owner) with glass tiles on a fixed grid, no scrolling. A type sets the aspect and the grid (landscape
  tablet 6×5, portrait tablet 4×8, phone 2×6, TV 8×6); the tiles are the dashboard's widgets and sizes (1×1, 2×1,
  2×2), the board scaled to the display as a whole. Tiles look frosted (a strong veil) or clear (see-through, their
  text light or dark by the background's measured brightness), per Screen. Each user's own (nobody else's, not even
  an admin's); a tile only of a device or channel the user may see, checked when saving and again when shown. The
  editor (drag and drop with @dnd-kit, a red mark where a tile does not fit, rename, background, tile look) saves
  with its Save button and asks before leaving unsaved changes. Kiosk mode at `#/screen/<id>`: full window, no app
  bar, the screen kept awake (Wake Lock) where the browser can. A user's Screens and pictures go with the account;
  a removed device's tiles go, a handed-over device's follow it. `screens.py`, `/api/screens*`; Storybook use cases.
- Layout editing with the keyboard: a location's arrow key now goes to the next location, not onto a widget inside
  it (the keyboard looked at every droppable), so a short location also moves past a tall one.
- Tests: a flaky analytics-paging test (the controller's own reads kept recording meanwhile) is now stable; the e2e
  knows the speaker as a controllable device and makes, shows and deletes a Screen.

## 0.48.0

- New driver `cast` (Google Cast: Nest and Cast speakers, Chromecast, Nest Hub, speaker groups), quality draft. Found
  over mDNS (`_googlecast._tcp`; an Android TV stays with its own driver), added with one click (no key, no
  pairing), a lasting TLS link (CASTV2 protobuf frames, heartbeat, receiver and media namespaces) whose pushes
  update the state at once. What plays (title, artist, album, cover, position, length), playback (play, pause,
  stop, next, previous, seek, a URL with the Default Media Receiver), volume and mute; a group's member speakers
  are channels of their own with their volume (multizone). Its mock is a real TLS server on localhost speaking the
  same messages; the simulated home gets a "Nappali hangszóró".
- Standard drivers on real devices: a driver listed in `STANDARD_DRIVERS` is found by the shared discovery, added,
  moved between controllers and controlled only through the driver host, with its channel model (Cast first).
- New device kind `media_player`; the central accepts it with its channel model. The catalogue grows: media classes
  `display`, `group`, option `supported`, writable `muted`, properties `playback`, `title`, `artist`, `album`,
  `image`, `position`, `duration`, actions `play`, `pause`, `stop`, `next`, `previous`, `seek`, `play_media` (the
  Android TV maps the playback actions to its media keys). Shared protobuf codec in `drivers/_core/protobuf.py`.
- UI: new `media-player` package (`capability:player`): small – title and play/pause; medium – cover, titles,
  playback and volume; large – progress and the group's speakers; full – every member's volume.

## 0.47.0

- Ecowitt: the channel sensors become channels of their own – WN31 thermo-hygrometers, WN34 thermometers, WH51
  soil moisture, WH41/43 PM2.5, WH55 leak, WH45 air quality (CO₂, PM2.5, PM10) and WH57 lightning – with the name
  given on the gateway, or the driver's ("2. hő- és páramérő"). Each sensor's battery (a level, or only ok / low)
  and signal come from `get_sensors_info` (both pages) as diagnostic readings on its channel. The simulated
  gateway has one of each.
- The catalogue grows: sensor classes `soil_moisture`, `pm25`, `pm10`, `lightning_distance`, `lightning_count`,
  `leak`, `battery_low` (the baseline snapshot follows).
- Weather station views: the full view names every channel and shows a leak as "Száraz / Szivárgás!" and a weak
  battery as "Rendben / Gyenge"; the large tile warns of a sensor with a low battery. A driver can name channels
  by their labels (`strings.hu.json` "channels", `driverChannelName`).

## 0.46.0

- Channels on tiles of their own: in a multi-channel device's "Tagek és csatornák" dialog an admin can turn on
  "Csatornák külön csempén"; each channel (a 2PM's relay) then is a tile of its own – its own name, tags and
  access, placed and sized on its own (`<device id>#<channel>`), filtered by its own tags. Commands, settings,
  history, diagnostics, renaming (the channel's name) and handover stay the device's. Stored by the central
  (`device_split`); a channel tile's size goes with the device when it is handed over or removed.

## 0.45.0

- Storybook: "Használati esetek" with the app's real widgets and full views (the same capability-based registry,
  `central/src/registry.ts`), commands applied in the browser: colour, dimmable-only and on/off lamps, pending,
  offline, protected and view-only devices; plugs with and without a meter; a 2PM with its own relay names, medium
  and large, and with one relay view-only; weather stations (full and with only a thermometer); a TV; the tag bar
  and the tags-and-channels dialog; full views; every widget size. The toolbar switches the theme (light / dark)
  and the language.
- Found by them: a lamp without colours on the medium tile shows its brightness ("70%") and its switch (the slider
  did not fit); a plug reporting through its channel model shows its power on the tile ("Bekapcsolva · 412.5 W").

## 0.44.0

- Rules in code, not only in the standard:
  - the catalogue only grows: a test compares it with `tests/fixtures/catalog_baseline.json` (no capability,
    property, class, enum value, access or action may disappear; type and unit stay);
  - every driver has a name and error texts only for the common codes (`unreachable` always), and its diagnostics
    never hold a key, token or password (checked on every driver);
  - `quirks` act: `drivers/_core/quirks.py` decides by firmware range ("<1.4", ">=1.2,<1.5") which of a model's known
    faults hold (`driver.quirk(model, id, firmware)`); the Shelly refuses the cover profile by its model's quirk, and
    its diagnostics list the active quirks. A quirk's firmware range is checked when the driver folder loads.

## 0.43.0

- The public API's OpenAPI 3.1 description, made from the code: `GET /api/v1/openapi.json` (`openapi.py`: a route
  table and the capability catalogue – each capability type's settable properties and actions become a command
  schema). `GET /api/v1` lists its endpoints from the same table. A test checks that every route the API answers
  is described and every described route is answered.
- README: the public API and the tags in one section.

## 0.42.0

- A device's view comes from what it can do, whatever its driver (`capabilityKey`): a light (by its colour modes;
  a lamp without colours gets no colour buttons), a TV, several switched channels (relays), one switch, or
  readings only (sensors). A driver's or kind's own package is used only when none fits. A new driver needs no
  UI wiring of its own.
- Its kind under the name is the driver's own name ("Shelly relé", "Tuya Wi-Fi okosaljzat", "Triones
  LED-szalag"); the packages' general words are "Lámpa", "Kapcsoló", "Relék", "TV". A switch's icon follows its
  device class (a socket shows a plug).

## 0.41.0

- Scenes and automations by tag: an action `{"type": "tag", "tag": "Karácsony", "state": {"on": false}}` switches
  every device (on a multi-channel one, every channel) carrying the tag when it runs – a device tagged later is in
  it too – each as the runner may control it (one result per device or channel). In the scene editor ("Tag
  hozzáadása") and as an automation action ("Tag kapcsolása"), offering the tags in use.
- API v1: `GET /api/v1/tags` (each tag with its devices and channels), `POST /api/v1/tags/<tag>` `{"on": true|false}`
  (a control token); the devices' and channels' tags in `/api/v1/devices`.
- The e2e runs a scene by tag and switches a tag over the API with a personal token.

## 0.40.0

- Access by channel and by tag. A grant can now be for a controller, a device, one channel of a multi-channel
  device (stored as `<device id>#<n>`) or a tag (target `#tag`, the tag in lower case): a tag's grant covers every
  channel carrying it, also ones tagged later. A channel's level is the best of its controller's, device's, own and
  tags' grants; a device's is its best channel's. A user sees only the channels they have access to (and only their
  tags); a relay they may only view keeps its switch disabled.
- Checked in one place (`accounts.level`, with the stored tags from the central) for commands (a capability
  command by its channel, today's commands by channel 1), scenes and automations (their device actions switch
  channel 1), analytics and settings (any channel).
- The admin's access editor shows a multi-channel device's channels under it, and a "Tagek szerint" section with
  every tag in use. A device's channel grants go with it when it is handed over or removed.

## 0.39.0

- Tags: free words an admin gives devices to group them across controllers – a place ("Nappali"), an occasion
  ("Karácsony"), a situation ("Üres ház"). Any number per device, per channel on a multi-channel one; the same word
  once whatever its case. Set in the device menu's "Tagek és csatornák…" dialog (offering the tags already in use)
  or with `POST /api/devices/labels`; shown in the full view's header.
- The overview's tag bar: picking a tag shows only its devices (on every controller, in the cards and on the map)
  with "Mind be" / "Mind ki" for all of them at once (those the user may control and that are online; on a
  multi-channel device only the tagged channels).
- Channel names: an admin can name each channel of a multi-channel device (a 2PM's relays: "Konyhai lámpa",
  "Páraelszívó") in the same dialog; the central's name wins over the one the driver got at pairing.
- Stored by the central (`channel_settings`, with `labels.py`); they go with a device handed over and with it when
  it is removed. Next: access by channel and by tag, then scenes, automations and the API by tag.

## 0.38.0

- The simulated weather station is back, from the Ecowitt driver's mock: Otthon gets "Időjárás-állomás" (a GW2000
  with an outdoor array and its indoor sensor). A starting device added to the list later reaches a controller that
  already started at its next start (`SEED_VERSION`); removed ones still do not come back.
- The controller gives a station's outdoor readings in today's form too (`readings`: automations, the central's
  checks) and records them for the weather history (charts and statistics as before).
- Weather station widgets (`packages/weather-station`, for kind `weather_station` of any driver): small – outdoor
  temperature and humidity; medium – temperature, humidity, wind, rain; large – the main outdoor readings and the
  indoor ones in one line; full view – every reading by channel (Kültér, Beltér) as a grid of cards.
- A value in degrees is written without a space ("238°"), like a percentage.
- The e2e checks the station (readings, no controls, full view, weather history).

## 0.37.2

- Quick colours: grouped at the right of the medium tile; while the light is off they are thin rings of their colour (no muddy half-faded fills), a light one with a visible edge on light cards.

## 0.37.1

- Colour lights, medium tile: no brightness slider any more; the switch and the quick colours share one row, the
  colours spread over it. The brightness is in the large tile and the full view.

## 0.37.0

- New driver, written blind to the standard (quality "draft"): **Ecowitt** weather station gateways
  (`drivers/ecowitt/`: GW1100/GW1200/GW2000/GW3000) over their local HTTP API (`get_livedata_info`,
  `get_units_info`, `get_network_info`, `get_version`), as Ecowitt's own Home Assistant client reads it. An outdoor
  and an indoor channel of sensors, converted to the catalogue's units whatever the gateway is set to; a sensor the
  gateway does not send is left out. Paired by IP address (new pairing step `address`; it does not announce itself),
  identified by its MAC. The mock is an HTTP server answering the real pages, with drifting weather. Compared with
  Home Assistant's `ecowitt` (push) and Ecowitt's own integration (polling) in `NOTES.md`.
- The catalogue grows: sensor classes `wind_gust` (km/h), `precipitation` (mm), `irradiance` (W/m²), `uv_index`.
- Not wired into the controller yet: the simulated weather station, its widgets and the weather analytics come next.

## 0.36.0

- The old simulation is gone; the simulated controllers run on the drivers' own mocks. Removed: the mock lamps
  and switches (`mock_state.py`), the faulty lamp, the "big home" mocks, the simulated weather station
  (`mock_weather.py`), the IR/CEC TV with key teaching (`packages/samsung-bn59-01315b`), the mock cloud and its
  "Felhős eszközök" group (`mock_cloud.py`, the central's cloud handling, the `cloud` part of the state), the mock
  devices' settings (`device_settings.py`: power-on behaviour, auto-off, reconnect jobs), the generated 30-day
  history (`simulated_until`) and the packages `mock-light` and `mock-weather-station`.
- A simulated controller starts, once, with devices from the drivers' mocks (`simulated_devices.seed_for`):
  Lámpa (Triones strip) and Kapcsoló (Tuya plug) everywhere, Hibás lámpa (a strip whose link is down 10 s of every
  30 s) and Nappali TV (Android TV) at Otthon, six lamps and three switches at Otthon 2. They are ordinary devices:
  renamed, removed (they do not come back), handed over; their state is in memory. History is only what really
  happened. MINOR (0.x): the controllers report no built-in mock devices any more; a central of 0.36 drops what it
  kept of the mock cloud at start (state, names, layout, grants, commands of the `cloud` target).
- The mock Android TV follows its volume keys; the LED strip package shows availability and outages; an alert made
  without a weather station starts from the first device's on/off state; the controller logs a channel command by
  its capability ("light", "switch").
- Tests: the integration tests, the migration test and the e2e run on the new simulated devices (the e2e by device
  name, the ids are made on each machine); `config.json` has no cloud keys any more.

## 0.35.1

- The e2e runs on devices from the drivers' own mocks: a Tuya plug, a Triones strip, a Shelly 2PM and an Android
  TV are added by the admin, controlled from their widgets (switch, quick colour, brightness, each relay, an app,
  the volume), checked by the central's state and the controller's log, and removed at the end. Tests only.

## 0.35.0

- Shelly widgets (`packages/shelly`, registered as `switch:shelly`): every relay shows, not only the first. Small
  (1×1): one row per relay with its name, power and switch (a 2PM is two switches); medium (2×1): the relays side
  by side; large (2×2): each relay with its power, energy, voltage and current; full view: every capability by
  channel. Above them "1/2 bekapcsolva · 42,7 W". A relay switched from the widget shows its new state at once
  ("folyamatban" until the controller confirms). Analytics: on (any relay on) and availability, recorded by the
  controller for every channel-model device now.
- Colour lights, medium tile (e.g. a Triones strip): the quick colours are back, in a row below the switch and the
  brightness (since 0.28.0 the state line pushed them out of the tile).
- A quick colour shows on the tile at once, like a colour dragged on the wheel. The controller opens a Bluetooth
  strip's link ahead when the pointer reaches its colour controls (live message `prepare`, nothing is set), so the
  first colour does not wait the second or two the link takes to open. Older controllers ignore the message.
- Commands of the same relay wait as one (only the newest value); another relay's command keeps its place.

## 0.34.0

- Simulated devices from the drivers' own mocks: an admin can add one to any controller in the add-device dialog
  ("Szimulált eszköz": driver, model from its `models.json`, name), for Tuya, Triones, Android TV and Shelly. The
  driver's real code runs (capability layer, model table, catalogue checks) on a second driver host whose
  connections are the mocks; a Shelly gets its mock HTTP server on localhost. The device reports its own channel
  model (a Plus 2PM shows two relays), takes capability commands and today's commands from scenes and automations
  (on its first channel), live values, protection, diagnostics, and can be handed over to another controller.
  Its state is in memory and starts afresh when the controller restarts. Marked "Szimulált" in its full view.
- Controller operation `simulate`; `discover` also tells what can be simulated (`simulators`);
  `POST /api/devices/simulate` (admins). The new `simulated_devices.py` is a controller file. MINOR (0.x): a new
  operation of the central–controller protocol; older controllers answer it with `invalid_request`.
- A channel-model device's `problem` is kept only when today's device list knows it, so a driver's own code
  (e.g. `unreachable`) no longer makes the central refuse the controller's heartbeat.
- Tests run on a Mac too: the Triones tests say they run inside the app (Bluetooth), the cluster test resolves
  its temporary folder (`/var` → `/private/var`). The e2e opens its pages in Hungarian whatever the
  machine's language, reads the central's log as `edge-pc.log` on a Mac, and adds, switches and removes a
  simulated Shelly.

## 0.33.0

- Groundwork for simulated devices and multi-channel drivers on the controller: a device record gets `extra` (a
  driver's own fields as JSON, e.g. a Shelly's app and channel names) and `simulated` (a driver's mock added by
  an admin); the device state tells `simulated`. Nothing uses them yet.

## 0.32.0

- Multi-channel devices, step 1 (the plumbing; no such device is added yet): a controller may report a device
  with its own channel model (`channels`, a driver's DeviceModel). The central checks it against the catalogue,
  and the public API and the UI use it as it is. A command for any channel goes through the existing command
  queue as a `capability` action (`{"channel", "capability", "set" | "action"}`), checked by the shared rules,
  and the controller runs it through the driver host. Next: adding the Shelly relays on the controller.

## 0.31.0

- Diagnostics from the UI: an admin can download a real device's diagnostics report on its Settings tab (a JSON
  file for a bug report): the driver's own diagnostics plus what the controller knows (state, failures, last
  time heard, versions). It never holds a key, token or certificate (the controller masks the device's key
  even if a driver returned it). `GET /api/devices/diagnostics`, controller operation `diagnostics`.

## 0.30.0

- A device whose driver is still a draft (written from the documentation, not tried on a real device yet, e.g.
  Shelly) is marked "Kísérleti" in its full view, with the reason on hover. The level comes from the driver's
  manifest (`quality`).

## 0.29.0

- One set of command rules: the central and the controllers check a command with the same
  `legacy.check_command`, by the device's capability in the catalogue and its driver's own model table (a TV's
  keys and apps, a strip's animations), instead of their own hand-written lists (colour, animation, speed,
  keys, apps, volume, brightness). A simulated TV without a driver uses the platform's key and app lists.

## 0.28.0

- One UI for the devices: the simulated lamps and switches, the LED strips, the plugs and the TVs all use the
  shared capability views (`capabilityViews()` in their packages); the packages keep only their own parts (name,
  icon, analytics, settings, hardware notes, and the TV's remote as its extra). About 590 lines of separate
  widget code are gone. The simulated weather station and the IR TV (no standard driver) keep their own views.
- The tiles and the full view show the state in words again ("Bekapcsolva", "Folyamatban · BE", "Utolsó: KI",
  with a plug's power), so a command's confirmation is visible; an offline tile keeps its control, disabled.
- Controls are named for screen readers as before ("Lámpa kapcsoló", "Lámpa fényereje"); "%" without a space.
- A switch keeps only the small tile.

## 0.27.0

- New driver, written blind to the standard (quality "draft"): **Shelly Gen2/Gen3** relays and plugs
  (`drivers/shelly/`): Plus 1 / 1PM / 1PM Mini / Plug S / 2PM and their Gen3 versions, over the local JSON-RPC
  (HTTP), found over mDNS (`_shelly._tcp`). Each relay is a channel with a switch (and a power meter on the
  models that measure); the 2PM is the first two-channel device. Pairing asks the device who it is, then names
  the channels; a password-protected device or the 2PM's cover profile is refused with a clear reason for now.
  The mock is a small HTTP server answering the real RPC calls. Compared with Home Assistant's `shelly` in
  `NOTES.md`. Not wired into the controller yet (it needs multi-channel devices there).
- A channel without a name is shown as "1. csatorna", not by the device's internal name.

## 0.26.0

- The TV is shown with the capability views too: power, volume and the app in front in the shared media view
  (tiles and full view); its app tiles and remote come below as the driver's extra (`android-tv-remote` in its
  manifest), through a new extras slot (`registerExtra`). A capability gets its options (a strip's animations,
  a TV's apps and keys) and value names from the driver's own `models.json` / `strings.hu.json`; a device's
  problem (e.g. the TV no longer trusts the controller) shows with the driver's own words.
- All three real drivers now share one UI; the simulated devices follow.

## 0.25.0

- Personal API tokens for the public API v1 (`api_tokens.py`): made in Settings → API tokens, shown once at
  creation (only the SHA-256 is stored), listed with their name, scope, last 4 characters and last use, revoked
  at any time. A token acts as its user with that user's access: "read" only reads `/api/v1`, "control" also
  sends commands. Tokens work on `/api/v1` only, never on the web UI's own endpoints (no account or admin
  changes, no new tokens with a token). Use: `Authorization: Bearer gh_...`. A deleted user's tokens go with them.

## 0.24.0

- Pairing and adding go through the drivers' `pair_step` too: a TV pairs with the TV driver (confirm_device →
  code; a typo caught before asking the TV can be retyped, a code the TV refused needs a new pairing, as
  before), a plug's key is checked by the Tuya driver's credentials step, and an LED strip is confirmed by its
  driver.
- The app shows the real LED strips and plugs with the capability views (the same components as the Storybook
  gallery): the tiles in every size and the full view, with the package's name, icon, analytics and settings
  kept. A strip's animations and their Hungarian names come from the driver's own `models.json` and
  `strings.hu.json`. Simulated devices and the TV keep their packages for now (the TV's remote moves to the
  extras slot later).
- Test: the history paging test no longer depends on when the first read after adding runs.

## 0.23.0

- Driver standard, step 9: the shared discovery (`drivers/_core/discovery.py`). One service listens to every
  source the drivers' manifests ask for (UDP broadcasts, mDNS questions, Bluetooth scans) and hands each hit
  to the driver, whose `discover` reads it (the Tuya driver decodes its own broadcasts, the TV driver its mDNS
  answers). It replaces the three separate loops. The generic mDNS code moved to `drivers/_core/mdns.py`.
- The plugs' and the LED strips' state is now read through their drivers too (the Tuya DPs mapped by the
  model table; the strip's colour kept exact).
- Fix (since 0.21.0): a plug that got a new address from the router is followed there by our own Tuya link too.

## 0.22.0

- Public API v1, writing:
  - `POST /api/v1/devices/<id>/<channel>/<capability>` with `{"set": {...}}` or `{"action", "args"}`;
  - `POST /api/v1/devices/<id>/<channel>/<capability>/live` with live values (colour, brightness, animation).

  The capability command is checked against the catalogue, turned into today's command, and then goes through
  the very same checks as the web UI's own commands (access, protected device, offline, value).
- `GET /api/v1/events`: Server-Sent Events, every device once at the start, then each device whose state
  changes, and the removed ones; a comment line every 15 s.

## 0.21.0

- Our own Tuya link for protocol 3.2 / 3.3 (`LocalLink`: TCP 6668, 55AA frames, AES-ECB with the local key,
  CRC32), no tinytuya on the way. Tried on the test plug: the same 18 data points as tinytuya, switching
  works. Versions 3.1, 3.4 and 3.5 and the cloud key fetch still use tinytuya until there is a device to try
  them on.
- `MockTuyaServer`: a simulated plug on a local port that speaks the real protocol 3.3.

## 0.20.0

- Driver standard, step 8: the plugs are switched through the driver host and `TuyaDriver` too, over the
  plug link the controller already holds (`TuyaConnection.around`); the DP comes from the Tuya model table.
  All three real drivers now take their commands through the host; finding, adding and reading the state are
  next.

## 0.19.0

- Driver standard, step 7: the TVs' commands go through the driver host and `AndroidTvDriver` too, over the
  remote link the controller already runs for the TV's state (`TvConnection.around`). Power still goes by the
  state (a toggle key only when it changes anything; woken through Cast from deep standby); the power key is
  turned into "on"/"off" by the state in one place (`legacy.capability_command`).
- A device paired again or removed drops its drivers' links (`DriverHost.forget`).
- The plugs follow once the test plug can be tried for real.

## 0.18.0

- Driver standard, step 6: the driver host (`drivers/_core/host.py`). The controller now sends the LED strips'
  commands and live (dragged) values through `TrionesDriver`, checked by the catalogue; finding, adding and
  reading the state still go the old way, and the plugs and TVs follow next. Today's commands are turned into
  capability commands in one place (`legacy.capability_command`), so the central and the app are unchanged.
- Dragged values that are still waiting merge (a brightness drag right after a colour drag keeps the colour).
- Fix: a failed plug switch reports its own reason again (`bad_key`, `unreachable`), as before 0.15.0.

## 0.17.0

- Driver standard, step 5 (UI and API, first part):
  - The public API v1, read only: `GET /api/v1/devices`, `/api/v1/devices/<id>`, `/api/v1/capabilities` (and
    `/api/v1`). Devices come as device → channel → capability, from the same per-user state as the web UI, so
    an outside app sees exactly what its user may see. Simulated devices are `<controller>--<id>` there (their
    ids repeat across controllers); real ones keep their `d-…` id.
  - The capability layer of the UI (`shared/ui/src/capabilities`): one control per property type (from the
    catalogue alone), one view per catalogue capability (light with the colour wheel, switch, media, power
    meter, sensor, and a generic one for everything else), and the device view put together from channels
    and categories. The browser reads the same `drivers/_core/catalog.json` as the drivers.
  - Storybook: "Drivers / Gallery" shows every driver folder's models in every size and state (offline,
    assumed state) by itself, with commands applied in the browser by the catalogue; "Capabilities /
    Catalogue" shows every capability.
- The app's widgets are unchanged for now; they move onto the capability views with the driver host.

## 0.16.0

- Driver standard, step 4: the Android TV driver in the standard layout (`drivers/androidtv/`): `protocol.py`
  (protobuf messages, Cast envelope, pairing secret, certificate, mDNS answers), `connection.py` (the TLS
  links, Cast, finding; the standard `TvConnection`), `driver.py` (`AndroidTvDriver`: one `media` capability;
  power only toggled when it changes anything, woken through Cast when the remote link is down; volume live;
  pairing as the declarative steps confirm_device → code), `mock.py` (a TV that pairs with a code, forgets
  the controller, has no Cast), `diagnostics.py` (never the certificate), manifest/models/strings, fixtures,
  `NOTES.md` (compared with Home Assistant's `androidtv_remote`), and a read-only try-out tool.
- The controllers still use the same functions as before (re-exported); a TV error now carries the common
  code and keeps its own reason (`bad_code`, `not_paired`, ...).
- All three real drivers are now in the standard layout; the driver host (and the shared discovery) is next.

## 0.15.0

- Driver standard, step 3: the Tuya driver in the standard layout (`drivers/tuya/`). The data points (DPs) of
  a product come from `models.json` (matched by the product key the device announces; the last line takes any
  other product), not from code: a new product with other DPs is a new line. A plug without a meter leaves its
  `power_meter` out at run time. `mock.py` simulates a plug (DPs, wrong key, offline) and sends the real
  broadcast format; `python -m drivers.tuya listen` lists the devices announcing themselves (read only).
- The controllers still use the same functions as before (re-exported); a Tuya error now carries the common
  code (`auth_failed`, `unreachable`, ...) and keeps its own reason (`bad_key`, `cloud_auth`, ...).
- `models.json` may give a capability the driver's own mapping (`"driver": {...}`), seen only by the driver.
- New: the controller's view (Run log) shows the end of an installed controller's log, with anything that looks
  like a key, secret, token or password masked on the controller, so a problem can be read without going to
  the machine.
- Open: the Tuya link still uses the `tinytuya` package; replacing it with our own code is a separate step.

## 0.14.0

- Driver standard, step 2: the Triones LED driver is the first driver in the standard layout
  (`drivers/triones/`): `protocol.py` (the bytes only), `connection.py` (Bluetooth, pooled link, the standard
  `TrionesConnection`), `driver.py` (`TrionesDriver`: one channel with one `light`, RGB + 20 animations),
  `mock.py` (a simulated strip speaking the same bytes, can be slow, flaky, offline or silent),
  `diagnostics.py`, `manifest.json`, `models.json`, `strings.hu.json`, `fixtures/`, `NOTES.md` (compared with
  Home Assistant's `led_ble`).
- The controllers still drive the strip through the same functions as before (re-exported from the
  package), so nothing changes in behaviour; moving them onto `TrionesDriver` comes with the driver host.
- `python -m drivers.triones …` (the try-out tool) works as before.

## 0.13.0

- Driver standard, step 1 (see `docs/driver-standard.md`): the common base every driver will build on, in
  `drivers/_core`, shipped to the controllers but not yet used by them, so nothing changes in behaviour.
  - The capability catalogue (`catalog.json`): switch, light (with colour modes), media, power meter, climate,
    cover, sensors by class, appliance, and the generic binary / number / enum / text / button. One place
    checks every value against it (type, range, step, access, live).
  - The structured address device → channel → capability (`d-123/2/switch`), the device model with channels,
    the common error codes, the Driver and Connection base classes, and the mock base every driver's own
    mock will use.
  - Checks for a driver folder's `manifest.json` and `models.json`, and a general test that runs on every
    driver folder.
  - A bridge from today's devices and commands to the new model (each device gets one channel).

## 0.12.2

- The colour wheel no longer jumps back to the old colour after a click or drag: the colour chosen stays (wheel,
  brightness slider, dot, colour buttons) until the strip confirms it, or for 5 seconds if it never does
  (`useHeld` in shared-ui).

## 0.12.1

- Live values that cannot be used (a cloud device, a controller offline) are dropped quietly (202) instead of a 409
  in the browser console; the page sends none for cloud devices.

## 0.12.0

- One rule for every continuous or quickly repeated control (`useLiveControl` in shared-ui): the device follows at
  once and nothing waits for an answer; only the last value is confirmed. Dragging (brightness, colour, animation
  speed) sends live values a few times a second and a confirmed command when let go; a click (a colour, an
  animation) is live at once and confirmed after 2 seconds without a new click.
- Covers lamp brightness (simulated lamps too), LED strip colours and brightness, animation choice and speed; the
  live path (`POST /api/devices/live`) now also takes an animation and its speed.

## 0.11.4

- Fix: the central compared the folder's version with its release folder's (in tests a temporary one without
  VERSION, so "0.0.0") instead of the code it runs, and restarted itself in the middle of the integration tests
  once the countdown was 10 seconds. It now compares with its own running version.

## 0.11.3

- Dragging a colour or brightness is continuous: the browser sends each value at once and waits for nothing
  (`POST /api/devices/live`); the central passes it straight to the controller (not queued, not stored); the
  controller writes the newest one to the strip as fast as the strip takes them and drops the rest. Only the value
  let go goes as an ordinary, confirmed command, and its answer is the one that counts.

## 0.11.2

- LED strip: a colour or brightness change on a strip that is on sends no power command any more (the strip restarted
  its output on every "on", which showed as a flicker); dragging the colour wheel or the brightness now changes the
  strip live, a few times a second, like the phone app. The newest value wins: the browser keeps only the latest
  colour waiting, and the central replaces a colour or brightness not yet sent instead of refusing the new one.
- Large LED widget: an upright brightness slider on the left, the wheel, a column of colours on the right; the slider
  and the colours are reusable pieces of their own (`LightBrightness`, `ColorSwatches`).
- The update countdown at the top of the page is 10 seconds instead of a minute.

## 0.11.1

- Fix: the central refused the LED strip's animations ("Ezt csak egy valódi TV tudja."): its TV-only check let
  colours through but not animations.

## 0.11.0

- A reusable colour wheel for any light whose colour can be changed (`ColorWheel` in shared-ui): drag on the wheel
  (hue around, saturation outwards), a brightness slider coloured by the choice, quick colours; it sends once, when
  let go.
- LED strip: brightness (the colour scaled, as the strip has no separate brightness in colour mode; 0 switches it
  off), the strip's 20 built-in animations with speed (it runs them by itself), a large 2×2 widget with the wheel,
  and the wheel and the animations in the full view.

## 0.10.0

- A release that does not start on a controller is now explained at the central: the controller that went back sends
  the end of its own log (40 lines) with its update state, and the controller's full view shows it under the
  "went back" message. Nobody has to open a terminal on the machine.

## 0.9.19

- Close the Triones BLE connection 10 seconds after the last control command; background state reads do not extend the timeout.

## 0.9.18

- Keep the Triones BLE connection open for fast controls and background state refreshes; reconnect and retry once if the connection goes stale.

## 0.9.17

- Faster Triones command response: skip the post-write BLE status round-trip; state continues to refresh in the background.

## 0.9.16

- Restore Triones command reliability by removing BLE connection reuse; controllers on 0.9.15 receive this fix as a forward update. A newer release also supersedes an unfinished update instead of waiting for its full timeout.

## 0.9.15

- Experimental BLE connection reuse caused Triones commands to stop responding on some setups; 0.9.16 restores a fresh connection per command.

## 0.9.14

- Faster Triones controls: reuse recent Bluetooth discovery results and prioritize user commands over background scans and state refreshes.

## 0.9.13

- The Bluetooth runtime (bleak) with a new id, built by the fixed updater (the earlier one could be left empty).

## 0.9.12

- Fix for 0.9.11 (went back by itself on the Mac): the updater built the new runtime with the running controller's
  PYTHONHOME/PYTHONPATH (set by the macOS app), so pip saw the old runtime and installed nothing. It now builds with
  a clean environment and checks that the controller's packages import. Keeps the old runtime, so the Mac's current
  updater can take it.

## 0.9.11

- The Bluetooth runtime again (bleak), now built by the fixed updater; the George Home app is remade when the runtime
  it runs on changes. On the Mac, the system asks once to allow Bluetooth for "George Home".

## 0.9.10

- Fix for 0.9.8 and 0.9.9 (they did not start on the Mac and went back by themselves): the updater built a new
  runtime's venv in a ".partial" folder and moved it, so its Python path pointed nowhere. It now builds it where it
  stays and rebuilds one moved that way. This release keeps the old runtime (no Bluetooth yet), so the Mac's
  current, faulty updater can take it; 0.9.11 brings the Bluetooth runtime with the fixed updater.

## 0.9.9

- Fix for 0.9.8 (it did not start on the Mac and went back by itself): on macOS the controller touches Bluetooth only
  from inside the George Home app; a release first starts with the old launcher, where the system would stop it.

## 0.9.8

- Triones Bluetooth LED strips as real devices: the controller finds them over Bluetooth, connects them with one
  click (no key), switches them and sets their colour; a LED-strip widget with quick colours and a colour picker.
- The Mac runtime brings Bluetooth (`bleak`); on macOS the controller runs inside a small "George Home" app with a
  Bluetooth usage text, so the system asks the user once. The launcher (run.sh) is replaced by the update itself.

## 0.9.7

- Triones Bluetooth LED controllers (the HappyLighting app's devices): a driver and a command-line tool to try one
  out (scan, on/off, colour, white, built-in modes, state); needs the `bleak` package on the controller.

## 0.9.6

- An update with no change (testing the update bar).

## 0.9.5

- The system update waits for every controller that was online when it began to come back on the new version
  before it says "updated" (it said so before the controllers had restarted); meanwhile the "controller
  unreachable" alert stays hidden, the blue bar lists who is not back yet.

## 0.9.4

- The system update is announced at the top of every page: a newer version in the central's folder starts a
  1-minute countdown (red bar), then the central restarts into it (its node too; the other controllers hold their
  failover meanwhile) and the controllers follow (blue bar); green when all report the new version.

## 0.9.3

- A central hands out the release it runs itself (taken when it starts), not files changed on the disk since: an
  update starts at the central (in 0.9.1 and 0.9.2 the Mac took them while the central still ran 0.9.0).
- Controllers run from the source (DEV) reload themselves when the central runs the newer version that is in their
  folder.
- DEV: the PC (`edge-pc`) is the central from now on; the web UI is on port 8795.

## 0.9.2

- A restart into a new release counts as a clean stop in the controller's run log (it showed as a crash).

## 0.9.1

- The first automatic update: no functional change; it takes the update path end to end on a real installed
  controller.

## 0.9.0

The first numbered version.

- **Automatic controller updates**: an installed controller (Mac, Pi, Linux) takes its central's newer version at
  once, over the encrypted controller link, checked with SHA-256; Python and the dependencies are only sent again
  when they change. A new version that does not come up goes back to the previous one by itself. The controller's
  full view shows the version and the update's progress. (Controllers installed before this need one more
  reinstall to get the updater.)
- **Android TV / Google TV**: found on the network, paired with the code the TV shows, then on/off by its real
  state (woken over Cast from deep standby), remote keys, app shortcuts and volume; its own widget and full view.
  The pairing moves with the TV when it is handed to another controller.
- **Controllers on other machines**: pairing code and one-command installer with its own Python (macOS, Linux),
  encrypted link pinned to the central's certificate, the home's key store (a device key one controller got is
  usable by the others), "managed by" and "hand over here" in the device list.
- Power history and power triggers for smart plugs that measure.
- Fixes: Tuya discovery on macOS and Linux (SO_REUSEPORT), copying on plain-HTTP pages, the pairing dialog's
  "connected" state.
