# Signed releases

[Magyar változat](releases.hu.md)

An installed controller updates itself from its central. With signing turned on it installs only what the maker's
release key signed: a central that was broken into, or a changed file on it, cannot put code on the other machines.

**State:** the check is in the code and tested, but not turned on. `controller/release_keys.json` lists no key yet, so
updates are taken as before. The first release that brings a key turns it on ([Turning it on](#turning-it-on)).

## How it works

- **The keys** are Ed25519 pairs. The private half is only with the owner (Perecix Safe), never in the project, in a
  CI secret or on a central. The public halves are in `controller/release_keys.json`, part of every release.
- **The statement** is `RELEASE.json` in the project folder. It names the version and a hash of the contents of the app
  package and of each machine type's runtime package, and carries one or more signatures. The hash is of the files
  (names and bytes), not of the compressed package, so any central can pack them.
- **The central's own machine**, when it was installed from the Raspberry Pi image, has an update file of its own, signed
  with the same keys ([updates.md](updates.md)).
- **The central** sends the statement with its offer (`update_offer`, field `release`). It only passes it on. An older
  controller ignores the field.
- **The controller** (`controller/release_signature.py`, `controller/updater.py`) checks the signature and the version
  before it downloads anything, and the contents before it writes anything. One good signature of a key it trusts is
  enough. Otherwise it stays on its version, and its page in the UI says why.
- **Plugins:** the hashes of the plugin packages (`plugins/<id>/packages.json`) are in the app package, so they are
  signed with it. A controller that takes only signed releases takes only the plugin packages its own release names.

| Code | Why it is refused |
|---|---|
| `unsigned` | the offer has no signed statement |
| `unknown_key` | no signature is from a key this controller trusts |
| `bad_signature` | the statement was altered, or the signature is not for a release |
| `wrong_release` | the statement is about another version |
| `not_as_signed` | the downloaded files are not the signed ones |
| `runtime_not_signed` | the statement has no runtime for this machine type, and the controller needs one |
| `invalid_keys` | the list of trusted keys is missing, damaged or empty (here or in the new release) |

## Turning it on

The owner does this once. Two keys are needed from the first day: one that signs, and a spare for when the first is
lost or stolen.

1. Make the two keys, each into a file outside the project:

   ```bash
   python -m tools.release_signing new-key --out ~/perecix-home-key-1.txt
   python -m tools.release_signing new-key --out ~/perecix-home-key-spare.txt
   ```

   Each command prints the key's public half. The private half is the one line in the file.
2. Put both lines into Perecix Safe ("Kulcsok" item). Keep a copy of the spare outside Safe too (a pendrive in a
   drawer), so that losing Safe does not lose both. Open them once in Safe to see that they are there, then delete
   the two files.
3. Add the public halves to the list:

   ```bash
   python -m tools.release_signing trust --name "release 1" --public <public half>
   python -m tools.release_signing trust --name "spare 1" --public <public half of the spare>
   ```

4. Raise `VERSION`, commit, then sign it as below. The controllers take this release under the old rule, and from
   then on only signed ones. That this release is signed too proves that signing works before it is needed.

## Signing a release

After the commit that raises `VERSION`, on the machine that has the runtimes in `dist/`:

```bash
python -m tools.release_signing sign
python -m tools.release_signing check
```

`sign` asks for the key: paste the line from Safe (it is not shown and not stored). Then commit `RELEASE.json`; this
commit does not raise the version. `sign` refuses uncommitted files, an empty key list, and a key that is not in the
list. It warns when a machine type that was signed last time is missing.

A version that is not signed is not lost: controllers refuse it and stay on theirs, and take it once it is signed or a
later signed version comes. So in development not every version has to be signed, only the ones installed controllers
should get. A controller run from the source is not concerned: it runs what is in its folder.

The central must send the runtime that was signed: when it runs on another machine, copy `dist/` there, do not build it
again (the packages may have newer versions by then).

## Replacing a key

1. Make a new key, `trust` it, and `untrust` the old one.
2. Raise `VERSION`, commit, and sign with a key the controllers already know: the old key in a planned change, the
   spare when the old one is lost or stolen. If the spare was used, replace it later in the same way.
3. From the next release on the new key signs.

A controller that was off meanwhile knows only the old list, and refuses a release signed with the new key alone. Sign
the current release with the spare too: run `sign` again with it, the earlier signature stays.

If a key is stolen, whoever has it still needs a way to a central or to the controllers' link. Do the change at once:
a controller trusts the stolen key until it takes the release that removes it.

If every key is lost, the controllers keep running but take no more updates. Each has to be installed again with a
pairing code.

## What it does not cover

- **The first installation.** The installer comes from the central, over the local network, before there is a key to
  check with. Whoever controls the central then controls the new controller's first release.
- **The central itself**, and controllers run from the source: they run the files in their folder.
- **Holding back.** A central can keep a newer release from its controllers; it cannot make them go back to an older one.
- **What a central may do anyway:** command the devices of its controllers.

## Offline controller packages

Copy the original `RELEASE.json`, `app.tar.gz` and the three original `runtime.tar.gz` files
(named `macos-arm64-runtime.tar.gz`, `macos-x64-runtime.tar.gz`, `windows-x64-runtime.tar.gz`)
from USB or approved GitHub release assets into an empty private folder. Keep it unchanged during verification.
From the trusted Home checkout run `python -m server.controller_companion FOLDER VERSION TRUSTED_KEYS`.
Supply the expected version and trusted public key file independently of the transfer. No network or installation.
The signature covers contents. Compare the printed sizes and SHA-256 hashes with the original build and signing
receipts to confirm byte identity. Reject any error or mismatch.
