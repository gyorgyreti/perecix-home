"""Looks for a mamaRoo baby swing (4moms mamaRoo 4, UPPAbaby mamaRoo5) over Bluetooth LE and, when one is in range,
connects to it and shows what it tells about itself and its state. Read-only by default: it never sends a command
that moves the swing or changes a setting (no 0x43 writes); with --ask-id it sends the one harmless query (0xB0:
"your Bluetooth id?"). With --try it sends every command once, one after the other with a few seconds between them
(--pause; only with no baby in the swing), checks each against the swing's report, then restores the starting state.
Ctrl+C stops at any time: the motion is stopped and the starting state restored.

Seen on a 4moms mamaRoo 4 (name "Blimp1.0", firmware 1.1, hardware 4.3.0, 2026-11-29): no pairing or bonding
needed, the connection held for a minute, a 13-byte state report every second, volume 1-5, and a 16-byte 0x44
message every few seconds while it moves (not known yet).

    .venv/bin/python devtool/python/mamaroo_probe.py              keeps looking; connects to the first swing it sees
    .venv/bin/python devtool/python/mamaroo_probe.py --seconds 120   how long to listen once connected (default 60)
    .venv/bin/python devtool/python/mamaroo_probe.py --ask-id        also asks its Bluetooth id (0xB0)
    .venv/bin/python devtool/python/mamaroo_probe.py --once          one scan only, no waiting for a swing

Protocol knowledge (community sources, see the notes in docs; nothing copied): service 622d0100-..., one
characteristic 622d0101-... for commands and notifications. The swing reports its state about once a second (0x53),
ends every connection after ~30 s unless the connecting device is bonded, and changes its Bluetooth address now and
then (so it is found by its service, not its address). On macOS the first run asks for Bluetooth permission for the
Terminal (System Settings → Privacy & Security → Bluetooth).
"""

import argparse
import asyncio
import sys
import time

from bleak import BleakClient, BleakScanner

SERVICE = "622d0100-2416-0fa7-e132-2f1495cc2ce0"
CONTROL = "622d0101-2416-0fa7-e132-2f1495cc2ce0"
NAMES = ("mamaroo", "blimp")  # names seen in the community sources (lower case, a prefix)
DEVICE_INFO = {  # the standard Device Information characteristics
    "00002a29-0000-1000-8000-00805f9b34fb": "manufacturer",
    "00002a24-0000-1000-8000-00805f9b34fb": "model",
    "00002a25-0000-1000-8000-00805f9b34fb": "serial",
    "00002a26-0000-1000-8000-00805f9b34fb": "firmware",
    "00002a27-0000-1000-8000-00805f9b34fb": "hardware",
    "00002a28-0000-1000-8000-00805f9b34fb": "software",
}
ASK_ID = bytes([0xB0])


def now():
    return time.strftime("%H:%M:%S")


def say(text):
    print("[%s] %s" % (now(), text), flush=True)


def is_swing(device, advertisement):
    uuids = [uuid.lower() for uuid in (advertisement.service_uuids or [])]
    name = (advertisement.local_name or device.name or "").lower()
    return SERVICE in uuids or name.startswith(NAMES)


def decode(data):
    """A notification as the community sources read it (0x53 a state report, 0x41 an answer in the same layout)."""
    if not data:
        return "empty"
    kind = data[0]
    if kind in (0x53, 0x41) and len(data) >= 13:
        timer = int.from_bytes(data[10:12], "big")  # the built-in 4-hour auto-off, counting down while it moves
        parts = ["%s:" % ("state" if kind == 0x53 else "answer"),
                 "power=%s" % data[5], "motion_on=%s" % data[6], "sound_on=%s" % data[7],
                 "motion=%s" % data[1], "speed=%s" % data[2], "sound=%s" % data[3], "volume=%s" % data[4],
                 "auto_off_in=%dm%02ds%s" % (timer // 60, timer % 60, " (stopping)" if data[12] == 1 else "")]
        if len(data) >= 15:
            parts.append("preset=%s" % data[14])
        if len(data) >= 16:
            parts.append("panel_lock=%s" % data[15])
        return " ".join(parts)
    if kind == 0xB0 and len(data) >= 18:
        return "bluetooth id: %s" % data[2:18].hex()
    if kind == 0xB2:
        return "the swing asks for a pairing id (handshake): %s" % data.hex()
    if kind == 0xB3:
        return "pairing result: %s" % data.hex()
    return "unknown (0x%02x)" % kind


async def find(seconds):
    """One scan -> [(device, advertisement)] of the swings heard."""
    found = await BleakScanner.discover(timeout=seconds, return_adv=True)
    return [(device, advertisement) for device, advertisement in found.values() if is_swing(device, advertisement)]


async def listen(device, advertisement, seconds, ask_id):
    """Connects (again after every drop) and prints what the swing sends, for `seconds` in all."""
    until = time.monotonic() + seconds
    first = True
    reports = 0
    while time.monotonic() < until:
        gone = asyncio.Event()
        try:
            async with BleakClient(device, timeout=15, disconnected_callback=lambda _: gone.set()) as client:  # noqa: B023 (called at once, in this round)
                say("connected to %s" % (advertisement.local_name or device.name or device.address))
                if first:
                    first = False
                    for service in client.services:
                        say("  service %s" % service.uuid)
                        for characteristic in service.characteristics:
                            say("    characteristic %s (%s)" % (characteristic.uuid, ", ".join(characteristic.properties)))
                    for uuid, label in DEVICE_INFO.items():
                        try:
                            value = await client.read_gatt_char(uuid)
                            say("  %s: %s" % (label, value.decode("utf-8", "replace").strip("\x00 ") or "(empty)"))
                        except Exception:
                            pass
                if not any(item.uuid.lower() == CONTROL for service in client.services for item in service.characteristics):
                    say("this device has no mamaRoo control characteristic: not a swing we know")
                    return

                def heard(_, data):
                    nonlocal reports
                    reports += 1
                    say("  <- %s  %s" % (bytes(data).hex(" "), decode(bytes(data))))

                await client.start_notify(CONTROL, heard)
                if ask_id:
                    say("  -> b0 (asks its Bluetooth id; changes nothing)")
                    await client.write_gatt_char(CONTROL, ASK_ID, response=True)
                left = until - time.monotonic()
                try:
                    await asyncio.wait_for(gone.wait(), timeout=max(0.0, left))
                    say("the swing ended the connection (it does so after ~30 s unless bonded); connecting again")
                except asyncio.TimeoutError:
                    pass
        except Exception as error:
            say("could not connect / lost it: %s: %s" % (type(error).__name__, error))
            await asyncio.sleep(3)
    say("done: %d messages heard" % reports)


def command(field, value):
    """A setting written: 0x43, the field, the value (community protocol knowledge)."""
    return bytes([0x43, field, value])


POWER, MOTION_ON, SOUND_ON, MOTION, SOUND, SPEED, VOLUME = 0x01, 0x02, 0x03, 0x04, 0x05, 0x06, 0x07
# State report offsets (0x53): what each field reads back as.
OFFSET = {POWER: 5, MOTION_ON: 6, SOUND_ON: 7, MOTION: 1, SOUND: 3, SPEED: 2, VOLUME: 4}
NAMES_OF = {POWER: "power", MOTION_ON: "motion on", SOUND_ON: "sound on", MOTION: "motion pattern", SOUND: "sound track",
            SPEED: "speed", VOLUME: "volume"}


async def trial(device, advertisement, pause, listen=8.0, run=12.0, part="all"):
    """Every command once, `pause` seconds apart, checked against the swing's own report; then the starting state
    back. Ctrl+C or an error: the motion is stopped at once and the starting state restored."""
    latest = {}
    seen = asyncio.Event()

    def heard(_, data):
        data = bytes(data)
        if data[:1] == b"\x53" and len(data) >= 13:
            latest["state"] = data
            seen.set()

    async def state(wait=1.5):
        seen.clear()
        try:
            await asyncio.wait_for(seen.wait(), timeout=4)
        except asyncio.TimeoutError:
            pass
        await asyncio.sleep(wait)
        return latest.get("state")

    async def wait_for_next(text, seconds):
        say("next in %g s: %s  (Ctrl+C stops)" % (seconds, text))
        await asyncio.sleep(seconds)

    async with BleakClient(device, timeout=15) as client:
        say("connected to %s" % (advertisement.local_name or device.name or device.address))
        await client.start_notify(CONTROL, heard)
        start = await state(0.5)
        if start is None:
            say("no state report from the swing: stopping")
            return 1
        say("starting state: %s" % decode(start))
        moved = False

        async def send(field, value, expect=None):
            nonlocal moved
            say("  -> %s" % command(field, value).hex(" "))
            await client.write_gatt_char(CONTROL, command(field, value), response=True)
            if field == MOTION_ON and value == 1:
                moved = True
            wanted = value if expect is None else expect
            now_state = await state()
            # Stopping takes ~3 s (the swing slows down: byte 12 is 1, the speed 0, motion still on): wait for it.
            for _ in range(8):
                if now_state is None or now_state[OFFSET[field]] == wanted:
                    break
                now_state = await state(0.5)
            ok = now_state is not None and now_state[OFFSET[field]] == wanted
            say("  %s  %s: %s" % ("OK  " if ok else "NOT TAKEN", NAMES_OF[field], decode(now_state) if now_state else "no report"))
            return ok

        # (what, field, value, seconds before it): every sound track (1-7: the known 4-5 and whatever else the swing
        # takes; each plays `listen` seconds), every volume, every motion pattern (each runs `run` seconds), every speed.
        steps = [("switch it on (from standby)", POWER, 1, pause)]
        if part in ("all", "sounds"):
            steps += [("sound on", SOUND_ON, 1, pause), ("volume 2", VOLUME, 2, pause)]
            steps += [("sound track %d" % track, SOUND, track, pause if track == 1 else listen) for track in range(1, 8)]
            steps += [("sound track 1 again", SOUND, 1, listen)]
            steps += [("volume %d" % volume, VOLUME, volume, pause if volume == 1 else listen / 2) for volume in range(1, 6)]
            steps += [("volume 2", VOLUME, 2, listen / 2), ("sound off", SOUND_ON, 0, pause)]
        if part in ("all", "motion"):
            steps += [("motion pattern 1", MOTION, 1, pause), ("speed 1", SPEED, 1, pause),
                      ("MOTION ON: the swing starts moving, slowly", MOTION_ON, 1, pause)]
            steps += [("motion pattern %d (while moving)" % pattern, MOTION, pattern, run) for pattern in range(2, 6)]
            steps += [("speed %d (pattern 5)" % speed, SPEED, speed, run if speed == 2 else run / 2) for speed in range(2, 6)]
            steps += [("speed 1", SPEED, 1, run / 2), ("MOTION OFF: the swing stops", MOTION_ON, 0, run)]
        if part == "timer":
            steps += [("speed 1", SPEED, 1, pause), ("MOTION ON: the swing starts moving, slowly", MOTION_ON, 1, pause)]
        results = []
        stopped_early = False
        try:
            for text, field, value, before in steps:
                await wait_for_next(text, before)
                taken = await send(field, value)
                results.append((text, ("OK" if taken else "NOT TAKEN") + ("  (reads back %s)" % latest["state"][OFFSET[field]]
                                                                         if not taken and latest.get("state") else "")))
            if part == "timer":
                # The stop timer (43 0A <minutes>): set to 1 minute, the swing should stop by itself within ~70 s.
                await wait_for_next("TIMER 1 minute: the swing should stop by itself in a minute", pause)
                say("  -> %s" % command(0x0A, 1).hex(" "))
                await client.write_gatt_char(CONTROL, command(0x0A, 1), response=True)
                after = await state()
                say("  after the timer: %s" % (decode(after) if after else "no report"))
                stopped_by_itself = False
                until = time.monotonic() + 100  # wall clock: the reports come faster than once a second
                while time.monotonic() < until:
                    now_state = await state(0.0)
                    if now_state is not None and (now_state[OFFSET[MOTION_ON]] == 0 or now_state[12] == 1):
                        stopped_by_itself = True
                        say("  stopping by itself: %s" % decode(now_state))
                        break
                say("  %s" % ("OK: it stopped by itself: %s" % decode(now_state) if stopped_by_itself
                              else "it did NOT stop by itself within ~90 s"))
                results.append(("timer 1 minute (stops by itself)", "OK" if stopped_by_itself else "NOT TAKEN"))
        except (asyncio.CancelledError, KeyboardInterrupt):
            stopped_early = True
            say("stopped (Ctrl+C)")
        finally:
            if moved:
                say("stopping the motion (safety)")
                await client.write_gatt_char(CONTROL, command(MOTION_ON, 0), response=True)
                await state(0.5)
            say("restoring the starting state")
            # (A stop timer lasts one run: nothing to restore; the next start begins with the factory 4 hours.)
            for field in (MOTION, VOLUME):
                if start[OFFSET[field]]:
                    await client.write_gatt_char(CONTROL, command(field, start[OFFSET[field]]), response=True)
            if start[OFFSET[SOUND]] and start[OFFSET[SOUND_ON]]:
                await client.write_gatt_char(CONTROL, command(SOUND, start[OFFSET[SOUND]]), response=True)
            await client.write_gatt_char(CONTROL, command(SOUND_ON, start[OFFSET[SOUND_ON]]), response=True)
            await client.write_gatt_char(CONTROL, command(POWER, start[OFFSET[POWER]]), response=True)
            end = await state()
            say("now: %s" % (decode(end) if end else "no report"))
            say("summary%s:" % (" (stopped early)" if stopped_early else ""))
            for text, result in results:
                say("  %-70s %s" % (text, result))
    return 0


async def set_auto_off(device, advertisement, minutes, moving=False):
    """Sets the swing's stop timer (43 0A <minutes>; 0 clears it: the factory 4 h again, per the community's notes).
    A swing in standby is switched on for it and off again afterwards (its motion is never started)."""
    async with BleakClient(device, timeout=15) as client:
        say("connected to %s" % (advertisement.local_name or device.name or device.address))
        reports = []
        await client.start_notify(CONTROL, lambda _, data: reports.append(bytes(data)))
        last = lambda: next((item for item in reversed(reports) if item[:1] == b"\x53"), None)
        await asyncio.sleep(2)
        before = last()
        say("before: %s" % (decode(before) if before else "no report"))
        standby = before is not None and before[5] == 0
        if standby:
            say("  -> %s (switched on for the setting; the motion is not started)" % command(POWER, 1).hex(" "))
            await client.write_gatt_char(CONTROL, command(POWER, 1), response=True)
            await asyncio.sleep(2)
        if moving:
            say("  -> %s (MOTION ON, briefly: no baby in the swing)" % command(MOTION_ON, 1).hex(" "))
            await client.write_gatt_char(CONTROL, command(MOTION_ON, 1), response=True)
            await asyncio.sleep(3)
            say("moving: %s" % (decode(last()) if last() else "no report"))
        try:
            say("  -> %s" % command(0x0A, minutes).hex(" "))
            await client.write_gatt_char(CONTROL, command(0x0A, minutes), response=True)
            await asyncio.sleep(2.5)
            say("after the setting: %s" % (decode(last()) if last() else "no report"))
        finally:
            if moving:
                say("  -> %s (motion off)" % command(MOTION_ON, 0).hex(" "))
                await client.write_gatt_char(CONTROL, command(MOTION_ON, 0), response=True)
                await asyncio.sleep(6)
                say("stopped: %s" % (decode(last()) if last() else "no report"))
        if standby:
            say("  -> %s (back to standby)" % command(POWER, 0).hex(" "))
            await client.write_gatt_char(CONTROL, command(POWER, 0), response=True)
            await asyncio.sleep(2.5)
        say("now: %s" % (decode(last()) if last() else "no report"))
    return 0


async def main(args):
    say("looking for a mamaRoo swing (Bluetooth LE)… Ctrl+C stops")
    if args.auto_off is not None:
        while True:
            swings = await find(args.scan)
            if swings:
                device, advertisement = max(swings, key=lambda item: item[1].rssi)
                return await set_auto_off(device, advertisement, args.auto_off, args.while_moving)
            say("none in range yet; looking again")
    if args.trial:
        while True:
            swings = await find(args.scan)
            if swings:
                device, advertisement = max(swings, key=lambda item: item[1].rssi)
                say("found: %s (%s dBm)" % (advertisement.local_name or device.name or "?", advertisement.rssi))
                say("TRIAL: commands will be sent. Only with no baby in the swing.")
                return await trial(device, advertisement, args.pause, args.listen, args.run, args.part)
            say("none in range yet; looking again")
    while True:
        swings = await find(args.scan)
        if swings:
            for device, advertisement in swings:
                say("found: %s  address %s  signal %s dBm  services %s" % (
                    advertisement.local_name or device.name or "?", device.address, advertisement.rssi,
                    ", ".join(advertisement.service_uuids or []) or "-"))
            device, advertisement = max(swings, key=lambda item: item[1].rssi)
            await listen(device, advertisement, args.seconds, args.ask_id)
            return 0
        if args.once:
            say("no swing in range")
            return 1
        say("none in range yet; looking again")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Finds a mamaRoo swing over Bluetooth and listens to it (read-only).")
    parser.add_argument("--seconds", type=int, default=60, help="how long to listen once connected (default 60)")
    parser.add_argument("--scan", type=float, default=8.0, help="seconds of one scan (default 8)")
    parser.add_argument("--ask-id", action="store_true", help="also ask its Bluetooth id (0xB0, changes nothing)")
    parser.add_argument("--once", action="store_true", help="one scan only")
    parser.add_argument("--try", dest="trial", action="store_true",
                        help="send every command once, a few seconds apart; only with no baby in the swing")
    parser.add_argument("--pause", type=float, default=4.0, help="seconds between the --try steps (default 4)")
    parser.add_argument("--listen", type=float, default=8.0, help="--try: seconds each sound track plays (default 8)")
    parser.add_argument("--run", type=float, default=12.0, help="--try: seconds each motion pattern runs (default 12)")
    parser.add_argument("--auto-off", type=int, choices=range(0, 241), metavar="MINUTES",
                        help="send a stop timer (43 0A <minutes>, 0-240) and exit; it acts only while the swing moves (--while-moving)")
    parser.add_argument("--while-moving", action="store_true",
                        help="--auto-off: set it while the swing moves (started briefly, then stopped; no baby in it)")
    parser.add_argument("--part", choices=("all", "sounds", "motion", "timer"), default="all", help="--try: which part (default all)")
    try:
        sys.exit(asyncio.run(main(parser.parse_args())))
    except KeyboardInterrupt:
        say("stopped")
