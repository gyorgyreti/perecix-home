"""The development environment of the boot drive and the Raspberry Pi image (docs/dev/boot.md), all of it in Docker.

    python -m tools.boot_env setup          the workshop container, the Raspberry Pi image and Home Assistant (downloads)
    python -m tools.boot_env payload        a release of a home: its program, its web pages and its Python packages
    python -m tools.boot_env update --trial-id ID --manifest FILE   synthetic rollback in a disposable guest
    python -m tools.boot_env update-stick   the same from a USB stick without internet, in the emulator (half an hour)
    python -m tools.boot_env image          makes the Perecix Home image (perecix-home.img in the volume)
    python -m tools.boot_env offline        starts the home from its image without any network, first account included
    python -m tools.boot_env emulate        starts the Perecix Home image in the emulator until its web page answers
                             --base         the untouched Raspberry Pi image instead, until its login prompt
    python -m tools.boot_env ha [--fresh]   starts the test Home Assistant with an invented home
    python -m tools.boot_env ha-stop        stops it (its data stays)
    python -m tools.boot_env move           moves an invented Perecix Home into a new Home Assistant (simulated devices)
    python -m tools.boot_env disks          the boot drive's tests on small virtual disks (a minute)
    python -m tools.boot_env take           the same home back, from Home Assistant's own backup
    python -m tools.boot_env check          tries every part and says what works
    python -m tools.boot_env shell          a shell in the workshop

Nothing here writes to a real disk, card or USB stick: images are files in the Docker volume perecix-boot-work, and no
container gets a device of this machine. The downloads are pinned to a version and checked against their SHA-256.
"""

import argparse
import json
import os
import secrets
import subprocess
import sys
import tarfile
import tempfile
import time
import urllib.request
from pathlib import Path

from boot.sample import rules as sample_rules
from tools.workshop import pinned, verified_image

ROOT = Path(__file__).resolve().parent.parent
BOOT = ROOT / "boot"
STATE = ROOT / "data" / "boot"  # not in git
WORKSHOP = "perecix-boot/workshop" + os.environ.get("PERECIX_BOOT_TAG", "")  # another tag: a trial of its own beside this one
WORK = "perecix-boot-work" + os.environ.get("PERECIX_BOOT_TAG", "").replace(":", "-")  # the volume with the images: much faster than a folder of a Mac

PI_NAME = "2026-12-22-raspios-trixie-arm64-lite.img"
PI_URL = "https://downloads.raspberrypi.com/raspios_lite_arm64/images/raspios_lite_arm64-2026-12-22/%s.xz" % PI_NAME
PI_SHA256 = "3b8aa46f9bbac4bbcf38aeda827e2856c610b293deb283e71a9ed07bcaf592dc"

HA_VERSION = "2026.12.3"
HA_SOURCE = "ghcr.io/home-assistant/home-assistant@sha256:fa89e5dd48140095bf5294949a4c8fdf5fd1bcf25bd2ef5b94638a68a140bbae"
HA_IMAGE = "perecix-boot/home-assistant:" + HA_VERSION
HA_CONTAINER = HA_VOLUME = "perecix-boot-ha"
HA_PORT = 18123
EMULATOR = "perecix-boot-emulator"
HOME_IMAGE = "perecix-home.img"
HOME_PORT = 18080
HOME_LISTENS = "DEV server listening on http://0.0.0.0:80"


def docker(*args, check=True, quiet=False, **kwargs):
    out = {"stdout": subprocess.PIPE, "stderr": subprocess.STDOUT, "text": True} if quiet else {}
    return subprocess.run(["docker", *args], check=check, **out, **kwargs)


def has_image(name):
    return docker("image", "inspect", name, check=False, quiet=True).returncode == 0


def deploy_volume():
    return "perecix-boot-work" + os.environ["PERECIX_BOOT_TAG"].replace(":", "-")


def workshop(script, *options, **kwargs):
    """Runs a shell script in the workshop, with the volume of the images at /work."""
    if pinned():
        image = verified_image(["docker"])
        return docker("run", "--rm", "--pull=never", *options, "-v", deploy_volume() + ":/work", image, "sh", "-euc", script, **kwargs)
    return docker("run", "--rm", *options, "-v", WORK + ":/work", WORKSHOP, "sh", "-euc", script, **kwargs)


def workshop_beside(script, *options, check=False):
    """The same, without waiting for it: its output is read with communicate()."""
    return subprocess.Popen(["docker", "run", "--rm", *options, "-v", WORK + ":/work", WORKSHOP, "sh", "-euc", script],
                            stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)


def setup(_args=None):
    print("The workshop container…", flush=True)
    docker("build", "-q", "-t", WORKSHOP, str(BOOT / "docker"))
    base_image()
    if not has_image(HA_IMAGE):
        # Copied by skopeo and loaded from a file: an older Docker cannot unpack this image's layers by itself.
        print("Home Assistant %s (about 2 GB unpacked)…" % HA_VERSION, flush=True)
        arch = docker("version", "--format", "{{.Server.Arch}}", quiet=True).stdout.strip()
        workshop("rm -f ha.tar; skopeo copy -q --override-os linux --override-arch %s docker://%s docker-archive:ha.tar:%s"
                 % (arch, HA_SOURCE, HA_IMAGE))
        reader = subprocess.Popen(["docker", "run", "--rm", "-v", WORK + ":/work", WORKSHOP, "cat", "ha.tar"],
                                  stdout=subprocess.PIPE)
        docker("load", "-q", stdin=reader.stdout)
        if reader.wait() != 0:
            raise SystemExit("Home Assistant's image could not be read back")
        workshop("rm -f ha.tar")
    print("Ready.")


# --- the Perecix Home image ---------------------------------------------------------------------------------------

# What a home runs, from git's own list (so nothing of a developer's folder gets in), and the built web UI.
APP = ("VERSION", "LICENSE", "NOTICE.md", "requirements.txt", "requirements-controller.txt", "central.py", "edge.py", "relay.py",
       "controller", "drivers", "server", "plugins", "tools/__init__.py", "tools/home_machine.py", "boot/image", "boot/update", "boot/wifi/__init__.py", "boot/wifi/radio.py", "boot/wifi/server.py", "boot/wifi/setup.py")
DRIVE_APP = ("boot/drive/__init__.py", "boot/drive/disk.py", "boot/drive/backup.py", "boot/drive/switch.py", "boot/drive/writing.py", "boot/drive/server.py", "boot/migration")


def app_files(more=()):
    listed = subprocess.run(["git", "ls-files", "--", *APP, *more], cwd=ROOT, check=True, stdout=subprocess.PIPE, text=True).stdout
    built = ROOT / "central" / "dist"
    if not (built / "index.html").exists():
        raise SystemExit("The web UI is not built: npm run build")
    page = "boot/wifi/page/dist/index.html"
    if not (ROOT / page).exists():
        raise SystemExit("The Wi-Fi setup page is not built: npm run build")
    return listed.splitlines() + [page] + sorted(path.relative_to(ROOT).as_posix() for path in built.rglob("*") if path.is_file())


PAYLOAD = r"""
    [ "$(uname -m)" = aarch64 ] || { echo "the packages of a Raspberry Pi are collected on an arm64 machine"; exit 1; }
    rm -rf release payload.*; mkdir -p release/app release/wheels
    tar -xf /tmp/app.tar -C release/app --no-same-owner
    pip download -q --no-cache-dir --only-binary :all: -d release/wheels -r release/app/requirements.txt -r release/app/requirements-controller.txt
    cd release/app
    python3 -c '
import json, sys
from pathlib import Path
from boot.update import package
folder = Path("/work/release")
entries = [(path.relative_to(folder).as_posix(), path) for path in folder.rglob("*") if path.is_file() and "__pycache__" not in path.parts]
unpacked = package.pack("/work/payload.tar.gz", entries)
Path("/work/payload.unpacked").write_text(str(unpacked))
Path("/work/payload.json").write_text(package.statement(Path("VERSION").read_text().strip(), "%d.%d" % sys.version_info[:2], "/work/payload.tar.gz", unpacked))
'
    rm -rf /work/release; cat /work/payload.json; echo
"""


def payload(_args=None):
    """What an update file holds, unsigned (tools/release_signing.py sign-home signs it); the image is made from it too."""
    STATE.mkdir(parents=True, exist_ok=True)
    package = STATE / "app.tar"
    with tarfile.open(package, "w") as file:
        for name in app_files():
            file.add(ROOT / name, arcname=name)
    workshop(PAYLOAD, "-v", "%s:/tmp/app.tar:ro" % package)
    workshop("cp payload.tar.gz payload.json /out/", "-v", "%s:/out" % STATE)
    return True


def base_image(reuse=True):
    print("The Raspberry Pi image (about 560 MB)…", flush=True)
    workshop("""
        [ "$REUSE" = yes ] && [ -f base.img ] && exit 0
        [ -f base.img.xz ] || { curl -fsSL --retry 3 -o part "$URL"; mv part base.img.xz; }
        echo "$SHA  base.img.xz" | sha256sum -c - || { rm base.img.xz; exit 1; }
        xz -T0 -dc base.img.xz > part; mv part base.img; rm base.img.xz
    """, "-e", "REUSE=" + ("yes" if reuse else "no"), "-e", "URL=" + PI_URL, "-e", "SHA=" + PI_SHA256)


VERIFY_PAYLOAD = """
    for file in payload.tar.gz payload.json payload.unpacked; do
        test -f "$file" && test ! -L "$file" || exit 1
    done
    cmp payload.tar.gz /verified/payload.tar.gz
    cmp payload.json /verified/payload.json
    printf %s "$UNPACKED" | cmp - payload.unpacked
"""


def image(args=None):
    script = (BOOT / "image" / "customise.sh").read_text(encoding="utf-8").replace("$1", getattr(args, "name", "perecix"))
    if getattr(args, "reuse_payload", False):
        from boot.update import package
        if not os.environ.get("PERECIX_BOOT_TAG"):
            raise ValueError("A dedicated workshop is required")
        found = json.loads((STATE / "payload.json").read_bytes())
        size = found["unpacked"]
        if type(size) is not int or size <= 0 or found != json.loads(package.statement(
                (ROOT / "VERSION").read_text().strip(), found["python"], STATE / "payload.tar.gz", size)):
            raise ValueError("Invalid cached payload")
        options = ("-v", "%s:/verified:ro" % STATE, "-e", "UNPACKED=" + str(size))
        if pinned():
            verified_image(["docker"])
            docker("volume", "inspect", deploy_volume(), quiet=True)
        else:
            docker("volume", "inspect", WORK, quiet=True)
            docker("image", "inspect", WORKSHOP, quiet=True)
        workshop(VERIFY_PAYLOAD, *options)
        base_image(reuse=False)
        workshop(VERIFY_PAYLOAD + script, *options, "--privileged")
        workshop("test -s perecix-home.img && test $(df -B1 --output=avail /out | tail -1) -gt $(stat -c %s perecix-home.img) && cp --sparse=always perecix-home.img /out/", "-v", "%s:/out" % STATE)
    else:
        payload()
        workshop(script, "--privileged")
    return True


HAOS_PI = {"rpi4": "779431180f4dbe4d2c33801e6bfe1d6fbff9ff4434f56a15282d0f23d45bdef8",
           "rpi5": "79004a2fda343f7cb9e6c510bfc56acac25f684d2ad20b7b116ef17c4c4b0136"}
HAOS_PI_VERSION = "18.5"


def drive_image(_args=None):
    """The boot drive itself, as a file; nothing writes it to a real drive."""
    for model, digest in HAOS_PI.items():
        name = "haos_%s-64-%s.img.xz" % (model, HAOS_PI_VERSION)
        workshop('[ -f "$NAME" ] || curl -fsSL --retry 3 -o "$NAME.part" "$URL/$NAME"; [ -f "$NAME" ] || mv "$NAME.part" "$NAME"; '
                 'echo "$SHA  $NAME" | sha256sum -c - || { rm "$NAME"; exit 1; }', "-e", "NAME=" + name, "-e", "SHA=" + digest,
                 "-e", "URL=https://github.com/home-assistant/operating-system/releases/download/" + HAOS_PI_VERSION)
    package = STATE / "drive.tar"
    with tarfile.open(package, "w") as file:
        for name in [*app_files(DRIVE_APP), "boot/drive/page/dist/index.html"]:
            file.add(ROOT / name, arcname=name)
    workshop((BOOT / "image" / "drive.sh").read_text(encoding="utf-8"), "--privileged", "-v", "%s:/tmp/app.tar:ro" % package)
    return True


def offline(_args=None):
    return workshop((BOOT / "image" / "offline.sh").read_text(encoding="utf-8"), "--privileged", "--network", "none", check=False).returncode == 0


# --- the home updates itself ----------------------------------------------------------------------------------------

UPDATE_ASK = """u=/var/lib/perecix-home/update; install -d -o perecix -g perecix $u
install -o perecix -g perecix /root/updates/$NAME.update $u/download.update
echo '{"op": "install_download"}' > $u/new; chown perecix $u/new; mv $u/new $u/request.json"""


def update(args):
    from tools.update_trial import Trial

    trial = Trial(args.trial_id, args.manifest, ROOT)
    return run_trial(trial)


def run_trial(trial):
    """The image as a running machine with its real services: a good update stays; one that crashes and one that never
    answers go back, with the account kept; and the home starts from the disk of every power cut in between."""
    def machine(script, *options, quiet=True):
        return docker(*trial.docker[1:], "exec", "-w", "/", *options, trial.cid, "sh", "-c", script, check=False, quiet=quiet).stdout

    def cuts(what, *more_of_it, more=()):
        return trial.cuts(what, *more_of_it, options=more)

    def ask(name, *moments):
        """Hands an update over as the home does, and cuts the power at these moments of it."""
        taking = cuts("take", *moments, more=("--pid", "container:" + trial.cid)) if moments else None
        if taking and taking.stdout.readline().strip() != "ready":
            raise SystemExit("The power cuts could not be made: " + taking.stdout.read())
        machine(UPDATE_ASK, "-e", "NAME=" + name)
        if taking and taking.wait():
            raise SystemExit("Power cut failed")

    def look(*groups):
        """Side by side, each in a container of its own; before the next update, so the kept disks do not fill Docker's."""
        looks = [cuts("look", first, last, more=("-e", "BROKEN=900.0.1")) for first, last in groups]
        for one, (_, last) in zip(looks, groups):
            print(one.communicate()[0], end="", flush=True)
            if one.returncode:
                raise SystemExit("Snapshot recovery failed")
            print(f"PROGRESS cuts {last} 20", flush=True)  # Perecix Deploy shows the percentage from these lines

    def wait_for(what, script, answer, seconds):
        until = time.monotonic() + seconds
        while time.monotonic() < until:
            said = machine(script)
            if answer in said:
                return
            time.sleep(1)
        raise SystemExit("%s did not come; the last answer: %s\n%s" % (what, said, machine("journalctl -u 'perecix-*' --no-pager | tail -40")))

    def alive(version):
        wait_for("Version " + version, "curl -s -m 3 http://127.0.0.1/api/alive; curl -s -m 3 http://127.0.0.1/api/setup",
                 '{"version": "%s", "controller": true}{"needed": false' % version, 90)

    def result(state, version):
        wait_for("The result", "cat /var/lib/perecix-update/state.json", '"result": {"state": "%s", "version": "%s"' % (state, version), 180)

        if machine("sh /opt/trial_controllers.sh check 900.0.0 %s && echo verified" % version).strip() != "verified":
            raise SystemExit("Missing or invalid trial controller package")

    try:
        trial.start()
        wait_for("The home", "curl -s -m 3 http://127.0.0.1/api/alive", '"controller": true', 180)
        machine("""curl -s -H 'Content-Type: application/json' -H 'Origin: http://127.0.0.1' -d '{"email":"first@example.com",
            "password":"%s","language":"en","timezone":"Europe/Budapest"}' http://127.0.0.1/api/setup; sync""" % secrets.token_urlsafe(12))
        ask("good", 1, 3, 0.7, "installing", 4, 10, 0.05, "stopping", 11, 12, 2, "trying")
        look((1, 4), (5, 8), (9, 12))
        result("updated", "900.0.0")
        alive("900.0.0")
        print("A good update: it stays.", flush=True)
        ask("crashes", 13, 14, 2, "trying", 15, 20, 0.05, "back")
        look((13, 14), (15, 17), (18, 20))
        result("went_back", "900.0.1")
        alive("900.0.0")
        print("One that crashes: back to the version before it.", flush=True)
        ask("silent")
        result("went_back", "900.0.2")
        alive("900.0.0")
        print("One that never answers: back to the version before it.", flush=True)
        return True
    finally:
        trial.clean()


UPDATE_STICK = r"""
    trap 'umount /mnt 2>/dev/null || true; [ -z "${loop:-}" ] || losetup -d "$loop"; rm -rf stick' EXIT
    rm -rf stick; mkdir -p stick kernel
    python3 /src/boot/sample/updates.py --stick
    # Two sticks as computers write them: one with other things only, one with the update in a partition.
    truncate -s 64M stick/other.img; mkfs.vfat stick/other.img >/dev/null; mcopy -i stick/other.img /src/README.md ::
    truncate -s 256M stick/update.img; echo "2048,,c" | sfdisk -q stick/update.img
    mkfs.vfat -F 32 --offset 2048 stick/update.img $((255 * 1024)) >/dev/null
    mcopy -i stick/update.img@@1M stick/updates/good.update ::perecix-home-900.0.0-linux-arm64.update
    mcopy -s -i stick/update.img@@1M stick/updates/perecix-controller-900.0.0 ::
    cp --sparse=always perecix-home.img stick/card.img
    offset=$(( $(sfdisk -J stick/card.img | python3 -c 'import json,sys; print(json.load(sys.stdin)["partitiontable"]["partitions"][0]["start"])') * 512 ))
    mcopy -n -o -i stick/card.img@@$offset ::kernel8.img ::bcm2710-rpi-3-b-plus.dtb ::overlays/disable-bt.dtbo stick/
    fdtoverlay -i stick/bcm2710-rpi-3-b-plus.dtb -o stick/emulated.dtb stick/disable-bt.dtbo
    offset=$(sfdisk -J stick/card.img | python3 -c 'import json,sys; print(json.load(sys.stdin)["partitiontable"]["partitions"][1]["start"]*512)')
    loop=$(losetup -f --show -o $offset stick/card.img); mount "$loop" /mnt
    cp /src/boot/sample/trial_controllers.sh /mnt/opt/
    mkdir /mnt/opt/trial-controllers
    mv stick/updates/release_keys.json stick/updates/perecix-controller-* /mnt/opt/trial-controllers/
    chroot /mnt sh /opt/trial_controllers.sh seed
    rm -rf /mnt/opt/trial-controllers
    cp /src/boot/sample/update_stick.sh /mnt/root/
    printf '[Service]\nExecStart=/bin/sh /root/update_stick.sh\n' > /mnt/etc/systemd/system/trial.service
    ln -s /etc/systemd/system/trial.service /mnt/etc/systemd/system/multi-user.target.wants/trial.service
    umount /mnt; losetup -d "$loop"; loop=
    qemu-img create -q -f qcow2 -F raw -b card.img stick/card.qcow2 8G
    timeout $LIMIT qemu-system-aarch64 -M raspi3b -kernel stick/kernel8.img -dtb stick/emulated.dtb \
      -drive file=stick/card.qcow2,format=qcow2,if=sd \
      -drive file=stick/other.img,format=raw,if=none,id=other -device usb-storage,drive=other,removable=on \
      -drive file=stick/update.img,format=raw,if=none,id=update -device usb-storage,drive=update,removable=on \
      -display none -monitor none -serial stdio -no-reboot \
      -append "console=ttyAMA0,115200 root=/dev/mmcblk0p2 rootfstype=ext4 rootwait dwc_otg.fiq_fsm_enable=0 systemd.watchdog_sec=0" \
      < /dev/null > /tmp/console 2>&1 &
    for i in $(seq $LIMIT); do sleep 1; grep -q "STICK-TEST" /tmp/console && break; done
    kill %1 || true
    grep -a "trial: " /tmp/console || tail -40 /tmp/console
    grep -q "STICK-TEST OK" /tmp/console
"""


def update_stick(args=None):
    """The image in the emulator with an update on a USB stick, and no network: found, checked, installed and kept."""
    return workshop(UPDATE_STICK, "--privileged", "-e", "LIMIT=%d" % (getattr(args, "seconds", None) or 3000), "-v", "%s:/src:ro" % ROOT, check=False).returncode == 0


# --- the emulator -------------------------------------------------------------------------------------------------

EMULATE = r"""
    # The kernel and the device tree come out of the image's first partition: the emulator has no Pi firmware.
    offset=$(( $(sfdisk -J $IMAGE | python3 -c 'import json,sys; print(json.load(sys.stdin)["partitiontable"]["partitions"][0]["start"])') * 512 ))
    mkdir -p kernel
    mcopy -n -o -i $IMAGE@@$offset ::kernel8.img ::bcm2710-rpi-3-b-plus.dtb ::overlays/disable-bt.dtbo kernel/
    # On a Pi 3 the Bluetooth chip has the serial port that is read here: this overlay gives it to the console.
    fdtoverlay -i kernel/bcm2710-rpi-3-b-plus.dtb -o kernel/emulated.dtb kernel/disable-bt.dtbo
    # Every start is on a new layer over the image, which stays as it was. A card's size must be a power of two.
    rm -f card.qcow2 serial.log
    qemu-img create -q -f qcow2 -F raw -b $IMAGE card.qcow2 8G
    # systemd's hardware watchdog is off: QEMU restarts the machine as soon as it is turned on.
    exec qemu-system-aarch64 -M raspi3b -kernel kernel/kernel8.img -dtb kernel/emulated.dtb \
      -drive file=card.qcow2,format=qcow2,if=sd -display none -monitor none -serial file:serial.log -no-reboot \
      -device usb-net,netdev=net,mac=00:16:3e:00:00:01 -netdev user,id=net,hostfwd=tcp::80-:80 -object filter-dump,id=dump,netdev=net,file=net.pcap \
      -append "earlycon=pl011,mmio32,0x3f201000 console=ttyAMA0,115200 root=/dev/mmcblk0p2 rootfstype=ext4 rootwait dwc_otg.fiq_fsm_enable=0 systemd.show_status=1 systemd.watchdog_sec=0 systemd.journald.forward_to_console=1"
"""


def serial_log():
    answer = docker("exec", EMULATOR, "cat", "serial.log", check=False, quiet=True)
    return answer.stdout if answer.returncode == 0 else ""


def serial_copy():
    """The console of an emulator that has already stopped."""
    return workshop("cat serial.log", check=False, quiet=True).stdout


def home_answers():
    """What the web page of the home in the emulator says about its first start; None while it does not answer."""
    answer = docker("exec", EMULATOR, "curl", "-s", "-m", "10", "http://127.0.0.1/api/setup", check=False, quiet=True)
    try:
        return json.loads(answer.stdout) if answer.returncode == 0 else None
    except ValueError:
        return None


def emulate(args=None):
    """QEMU has no Pi 4/5 with a network, so this is a Pi 3: it shows that the system starts, not the real boot."""
    limit, base = getattr(args, "seconds", 900), getattr(args, "base", False)
    docker("rm", "-f", EMULATOR, check=False, quiet=True)
    # Without --rm: when the emulator itself fails, its message is in the container's log.
    docker("run", "-d", "--name", EMULATOR, "-e", "IMAGE=" + ("base.img" if base else HOME_IMAGE), "-p",
           "127.0.0.1:%d:80" % HOME_PORT, "-v", WORK + ":/work", WORKSHOP, "sh", "-euc", EMULATE, quiet=True)
    started = time.monotonic()
    log, listening = "", started
    keep = getattr(args, "keep", False)
    try:
        while time.monotonic() - started < limit:
            time.sleep(3)
            log = serial_log() or log
            took = time.monotonic() - started
            if base and " login:" in log:
                print("The Raspberry Pi image started in the emulator in %d s." % took)
                return True
            # Its page is asked too, but QEMU's network for a Pi 3 does not always work: the home's own log is enough.
            listens = not base and HOME_LISTENS in log
            said = None if base else home_answers()
            if said is None and listens and time.monotonic() - listening > 60:
                print("The Perecix Home image started in the emulator in %d s and serves its page there; the emulated "
                      "network did not let it be opened from here." % (listening - started))
                return True
            listening = listening if listens else time.monotonic()
            if said is not None:
                print("The Perecix Home image started in the emulator in %d s; its first start: %s" % (took, json.dumps(said)))
                if keep:
                    print("It runs on: http://127.0.0.1:%d/ (docker rm -f %s stops it)" % (HOME_PORT, EMULATOR))
                return said == {"needed": True, "installed": True}
            if "Kernel panic" in log or not docker("ps", "-q", "-f", "name=" + EMULATOR, quiet=True).stdout.strip():
                break
        keep = False
        said = docker("logs", EMULATOR, check=False, quiet=True).stdout + (serial_copy() or log)
        print("The image did not start. The end of its console:\n" + "\n".join(said.splitlines()[-25:]))
        return False
    finally:
        if not keep:
            docker("rm", "-f", EMULATOR, check=False, quiet=True)


WIFI = r"""
    trap 'umount /mnt 2>/dev/null || true; [ -z "${loop:-}" ] || losetup -d "$loop"; rm -f wifi.img wifi-card.qcow2' EXIT
    cp --sparse=always $IMAGE wifi.img
    offset=$(sfdisk -J wifi.img | python3 -c 'import json,sys; print(json.load(sys.stdin)["partitiontable"]["partitions"][1]["start"]*512)')
    loop=$(losetup -f --show -o $offset wifi.img); mount "$loop" /mnt
    cp -r /src/boot/wifi /mnt/opt/perecix-home/app/boot/; cp /src/boot/sample/wifi.sh /src/boot/sample/wifi_phone.py /mnt/root/; chmod +x /mnt/root/wifi.sh
    printf '[keyfile]\nunmanaged-devices=interface-name:wlan1;interface-name:wlan2\n' > /mnt/etc/NetworkManager/conf.d/trial.conf
    umount /mnt; losetup -d "$loop"; loop=
    qemu-img create -q -f qcow2 -F raw -b wifi.img wifi-card.qcow2 8G
    timeout $LIMIT qemu-system-aarch64 -M raspi3b -kernel kernel/kernel8.img -dtb kernel/emulated.dtb \
      -drive file=wifi-card.qcow2,format=qcow2,if=sd -display none -monitor none -serial stdio -no-reboot \
      -append "console=ttyAMA0,115200 root=/dev/mmcblk0p2 rootfstype=ext4 rootwait dwc_otg.fiq_fsm_enable=0 quiet init=/root/wifi.sh" \
      < /dev/null | tee /tmp/console | sed -u -n '/networks and radios/,$p' || true
    grep -q "WIFI-TEST OK" /tmp/console || { tail -40 /tmp/console; exit 1; }
"""


def wifi(args=None):
    """The first connection without a cable, in the emulated Raspberry Pi with three virtual radios."""
    return workshop(WIFI, "--privileged", "-e", "IMAGE=" + HOME_IMAGE, "-e", "LIMIT=%d" % (getattr(args, "seconds", None) or 900),
                    "-v", "%s:/src:ro" % ROOT, check=False).returncode == 0


DRIVE_STARTS = r"""
    trap 'umount /mnt 2>/dev/null || true; [ -z "${loop:-}" ] || losetup -d "$loop"; rm -f start.img start-card.qcow2 machine.qcow2' EXIT
    [ -f drive/disk.raw ] || { echo "No machine to look at: python -m tools.boot_env drive"; exit 1; }
    offset=$(( $(sfdisk -J perecix-drive.img | python3 -c 'import json,sys; print(json.load(sys.stdin)["partitiontable"]["partitions"][0]["start"])') * 512 ))
    mkdir -p kernel
    mcopy -n -o -i perecix-drive.img@@$offset ::kernel8.img ::bcm2710-rpi-3-b-plus.dtb ::overlays/disable-bt.dtbo ::cmdline.txt kernel/
    fdtoverlay -i kernel/bcm2710-rpi-3-b-plus.dtb -o kernel/emulated.dtb kernel/disable-bt.dtbo
    root=$(grep -o 'root=PARTUUID=[^ ]*' kernel/cmdline.txt)
    cp --sparse=always perecix-drive.img start.img
    offset=$(sfdisk -J start.img | python3 -c 'import json,sys; print(json.load(sys.stdin)["partitiontable"]["partitions"][1]["start"]*512)')
    loop=$(losetup -f --show -o $offset start.img); mount "$loop" /mnt
    cp /src/boot/sample/drive_starts.sh /src/boot/sample/drive_phone.py /mnt/root/
    printf '[Service]\nExecStart=/bin/sh /root/drive_starts.sh\n' > /mnt/etc/systemd/system/trial.service
    ln -s /etc/systemd/system/trial.service /mnt/etc/systemd/system/multi-user.target.wants/trial.service
    umount /mnt; losetup -d "$loop"; loop=
    qemu-img create -q -f qcow2 -F raw -b start.img start-card.qcow2 16G
    qemu-img create -q -f qcow2 -F raw -b drive/disk.raw machine.qcow2
    timeout $LIMIT qemu-system-aarch64 -M raspi3b -kernel kernel/kernel8.img -dtb kernel/emulated.dtb \
      -drive file=start-card.qcow2,format=qcow2,if=sd -drive file=machine.qcow2,format=qcow2,if=none,id=machine -device usb-storage,drive=machine \
      -display none -monitor none -serial stdio -no-reboot \
      -append "console=ttyAMA0,115200 $root rootfstype=ext4 rootwait dwc_otg.fiq_fsm_enable=0 systemd.show_status=1 systemd.watchdog_sec=0" \
      < /dev/null > /tmp/console 2>&1 &
    for i in $(seq $LIMIT); do sleep 1; grep -q "DRIVE-TEST" /tmp/console && break; done
    kill %1 || true
    grep -a -B3 "DRIVE-TEST" /tmp/console || tail -40 /tmp/console
    grep -q "DRIVE-TEST OK" /tmp/console
"""


def drive_starts(args=None):
    """The boot drive's own image in the emulator, with the virtual disk of `drive` as the machine's: does it start, and
    does it see the machine and not itself?"""
    return workshop(DRIVE_STARTS, "--privileged", "-e", "LIMIT=%d" % (getattr(args, "seconds", None) or 1200), "-v", "%s:/src:ro" % ROOT, check=False).returncode == 0


# --- the test Home Assistant --------------------------------------------------------------------------------------

def ha_answers():
    try:
        with urllib.request.urlopen("http://127.0.0.1:%d/manifest.json" % HA_PORT, timeout=3) as answer:
            return answer.status == 200
    except OSError:
        return False


def ha_login():
    """The test home's own throwaway sign-in, made here at the first start."""
    path = STATE / "ha-login.json"
    if not path.exists():
        STATE.mkdir(parents=True, exist_ok=True)
        with os.fdopen(os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "w") as file:
            json.dump({"username": "minta", "password": secrets.token_urlsafe(12)}, file)
    return path


def ha(args=None):
    docker("rm", "-f", HA_CONTAINER, check=False, quiet=True)
    if getattr(args, "fresh", False):
        docker("volume", "rm", "-f", HA_VOLUME, quiet=True)
    docker("create", "--name", HA_CONTAINER, "-p", "127.0.0.1:%d:8123" % HA_PORT, "-v", HA_VOLUME + ":/config", HA_IMAGE,
           quiet=True)
    docker("cp", str(BOOT / "sample" / "config") + "/.", HA_CONTAINER + ":/config/", quiet=True)
    docker("start", HA_CONTAINER, quiet=True)
    for _ in range(90):
        if ha_answers():
            break
        time.sleep(2)
    else:
        print("The test Home Assistant did not start: docker logs " + HA_CONTAINER)
        return False
    login = ha_login()
    seed = (BOOT / "sample" / "seed.py").read_text(encoding="utf-8")
    result = docker("exec", "-i", "-e", "SAMPLE_LOGIN=" + login.read_text(encoding="utf-8"), HA_CONTAINER, "python3", "-",
                    input=seed, check=False, quiet=True)
    print(result.stdout.strip())
    if result.returncode:
        return False
    print("The test Home Assistant: http://127.0.0.1:%d/ (sign-in: %s)" % (HA_PORT, login.relative_to(ROOT)))
    return True


def ha_stop(_args=None):
    # Home Assistant writes its rooms and devices to its files when it stops: it gets the time for it.
    docker("stop", "-t", "60", HA_CONTAINER, check=False, quiet=True)
    return True


# --- PH -> HA, into a new Home Assistant ----------------------------------------------------------------------------

NETWORK, SUBNET = "perecix-boot-net", "10.77.0."
DEVICES = {"shelly": 11, "hue": 12, "cast": 13}  # the simulated devices' addresses in it
NEW_HA, NEW_HA_VOLUME, NEW_HA_PORT = "perecix-boot-ha-new", "perecix-boot-ha-new", 18124


def devices_start():
    docker("network", "create", "--subnet", SUBNET + "0/24", NETWORK, check=False, quiet=True)
    for name, number in DEVICES.items():
        docker("rm", "-f", "perecix-boot-device-" + name, check=False, quiet=True)
        docker("run", "-d", "--name", "perecix-boot-device-" + name, "--network", NETWORK, "--ip", SUBNET + str(number),
               "-v", "%s:/src:ro" % ROOT, "-e", "PYTHONPATH=/src", "-e", "PYTHONDONTWRITEBYTECODE=1", "--entrypoint", "python3",
               HA_IMAGE, "/src/boot/sample/devices.py", name, quiet=True)


def python(*arguments):
    subprocess.run([sys.executable, *arguments], cwd=ROOT, check=True)


def move(args=None):
    """An invented Perecix Home moves into a new Home Assistant, which has no account yet."""
    devices_start()
    docker("rm", "-f", NEW_HA, check=False, quiet=True)
    docker("volume", "rm", "-f", NEW_HA_VOLUME, quiet=True)
    try:
        with tempfile.TemporaryDirectory() as folder:
            home, target = Path(folder) / "home", Path(folder) / "ha"
            python("boot/sample/home.py", str(home))
            python("-m", "boot.migration.to_ha", str(home), str(target))
            docker("create", "--name", NEW_HA, "--network", NETWORK, "-p", "127.0.0.1:%d:8123" % NEW_HA_PORT, "-v",
                   NEW_HA_VOLUME + ":/config", HA_IMAGE, quiet=True)
            docker("cp", str(target) + "/.", NEW_HA + ":/config/", quiet=True)
        docker("start", NEW_HA, quiet=True)
        for _ in range(120):
            time.sleep(2)
            answer = docker("exec", NEW_HA, "cat", "/config/perecix_import_result.json", check=False, quiet=True)
            if answer.returncode == 0 and answer.stdout.strip():
                break
        else:
            print("Nothing moved: docker logs " + NEW_HA)
            return False
        result = json.loads(answer.stdout)
        for device in result["ready"]:
            print("moved    %s (%s)%s" % (device["name"], device["room"], "" if device["placed"] else ", but not found in it"))
        for device in result["missing"]:
            print("left     %s: %s" % (device["name"], device["reason"]))
        for item in result["rules"]["ready"]:
            print("moved    %s %s%s" % (item["kind"], item["name"], "" if item["enabled"] else ", switched off"))
        for item in result["rules"]["missing"]:
            print("left     %s %s: %s %s" % (item["kind"], item["name"], item["reason"], item["what"] or ""))
        with urllib.request.urlopen("http://127.0.0.1:%d/api/onboarding" % NEW_HA_PORT, timeout=10) as page:
            untouched = not any(step["done"] for step in json.load(page))
        time.sleep(1)
        left = docker("exec", NEW_HA, "sh", "-c", "grep -l perecix_import /config/configuration.yaml; "
                      "ls -d /config/perecix_import.json /config/custom_components/perecix_import 2>/dev/null", check=False, quiet=True).stdout.split()
        print("The first page still waits for the user: %s; left behind of the move: %s" % (untouched, ", ".join(left) or "nothing"))
        rules = sorted(item["name"] for item in result["rules"]["ready"]) == sorted(sample_rules.MOVE) \
            and {item["name"]: item["reason"] for item in result["rules"]["missing"]} == sample_rules.STAY
        print("Every scene and automation is where it should be:", rules)
        return len(result["ready"]) == len(DEVICES) and all(device["placed"] for device in result["ready"]) and untouched and not left and rules
    finally:
        if not getattr(args, "keep", False):
            docker("rm", "-f", NEW_HA, *("perecix-boot-device-" + name for name in DEVICES), check=False, quiet=True)
            docker("volume", "rm", "-f", NEW_HA_VOLUME, check=False, quiet=True)


# --- HA -> PH, from Home Assistant's own backup ---------------------------------------------------------------------

def take(_args=None):
    """The home that "move" put into Home Assistant comes back: HA makes its backups, and the home from the Raspberry Pi
    image, with this folder's program, reads them and adds the devices."""
    keep = argparse.Namespace(keep=True)
    try:
        if not move(keep):
            return False
        used = docker("exec", "-i", NEW_HA, "python3", "-", input=(BOOT / "sample" / "backup.py").read_text(encoding="utf-8"), check=False, quiet=True)
        if used.returncode:
            print("What came over does not work in Home Assistant, or it made no backup:\n" + used.stdout[-2000:])
            return False
        with tempfile.TemporaryDirectory() as folder:
            for name in ("open", "protected"):
                docker("cp", "%s:/config/%s.tar" % (NEW_HA, name), folder, quiet=True)
            return workshop((BOOT / "sample" / "take.sh").read_text(encoding="utf-8"), "--privileged", "--network", NETWORK,
                            "-v", "%s:/backups:ro" % folder, "-v", "%s:/src:ro" % ROOT, check=False).returncode == 0
    finally:
        docker("rm", "-f", NEW_HA, *("perecix-boot-device-" + name for name in DEVICES), check=False, quiet=True)
        docker("volume", "rm", "-f", NEW_HA_VOLUME, check=False, quiet=True)


# --- the boot drive, on a virtual disk ------------------------------------------------------------------------------

HAOS_VERSION = "18.4"  # for a virtual machine; a Raspberry Pi has its own images of the same system
HAOS_URL = "https://github.com/home-assistant/operating-system/releases/download/%s/haos_generic-aarch64-%s.img.xz" % (HAOS_VERSION, HAOS_VERSION)
HAOS_SHA256 = "16580d8baad9eae15e6e912a044526bed885cb8037cd0d426946bc03e1c0267b"
HAOS_RUNS = "perecix-boot-haos"
GET_HAOS = r"""
    [ -f haos-generic.img ] && exit 0
    curl -fsSL --retry 3 -o haos.part "$URL"
    echo "$SHA  haos.part" | sha256sum -c - || { rm haos.part; exit 1; }
    xz -T0 -dc haos.part > haos.img.part; rm haos.part; mv haos.img.part haos-generic.img
"""
RUN_HAOS = r"""
    cp /usr/share/AAVMF/AAVMF_VARS.fd /tmp/vars.fd
    exec qemu-system-aarch64 -M virt -cpu cortex-a72 -accel tcg,thread=multi -smp 4 -m 2560 -display none \
      -monitor unix:/tmp/monitor,server,nowait -serial file:haos.log \
      -drive if=pflash,format=raw,readonly=on,file=/usr/share/AAVMF/AAVMF_CODE.no-secboot.fd -drive if=pflash,format=raw,file=/tmp/vars.fd \
      -drive file=drive/disk.raw,format=raw,if=virtio -device virtio-net-pci,netdev=n,romfile="" -netdev user,id=n -device virtio-rng-pci
"""
STOP_HAOS = "import socket,time; s=socket.socket(socket.AF_UNIX); s.connect('/tmp/monitor'); s.sendall(b'system_powerdown\\n'); time.sleep(2)"


def drive_to_ha(args, stage):
    """The invented home on the virtual disk, HA in its place, and HA started from it until it has taken the home over."""
    with tempfile.TemporaryDirectory() as folder:
        home = Path(folder) / "home"
        python("boot/sample/home.py", str(home))
        if stage("to-ha", "-v", "%s:/home-sample:ro" % home):
            return False
    docker("run", "-d", "--name", HAOS_RUNS, "--network", NETWORK, "-v", WORK + ":/work", WORKSHOP, "sh", "-euc", RUN_HAOS, quiet=True)
    until = time.monotonic() + (getattr(args, "seconds", None) or 3600)
    while looked := stage("peek"):
        if looked != 3:  # it took something over, but not what it should have
            return False
        if time.monotonic() > until or not docker("ps", "-q", "--filter", "name=" + HAOS_RUNS, quiet=True).stdout.strip():
            print("HA took nothing over: haos.log in the volume " + WORK)
            return False
        time.sleep(30)
    time.sleep(60)  # it writes its own lists a little later
    docker("exec", HAOS_RUNS, "python3", "-c", STOP_HAOS, quiet=True)
    try:
        docker("wait", HAOS_RUNS, quiet=True, timeout=600)
    except subprocess.TimeoutExpired:
        print("HA did not stop in 10 minutes: its power is cut, as it happens in a real home")
    docker("rm", "-f", HAOS_RUNS, check=False, quiet=True)
    return True


PACKAGES = "PYTHONPATH=$(python3 -B /src/boot/sample/packages.py); export PYTHONPATH; "


def disks(_args=None):
    """tests/test_boot_disks.py, which needs Linux and root."""
    return workshop(PACKAGES + "cd /src && exec python3 -B -m unittest tests.test_boot_disks", "--privileged", "--network", "none", "-v", "%s:/src:ro" % ROOT,
                    check=False).returncode == 0


def drive(args=None):
    """PH -> HA -> PH and both ways back with the boot drive's own code, on a virtual disk; HA really starts from it, which
    takes over half an hour in the emulator. `--resume` goes on from the disk that HA has left."""
    def stage(name, *more):
        return workshop(PACKAGES + "exec python3 /src/boot/sample/drive.py " + name, "--privileged", "-v", "%s:/src:ro" % ROOT, "-e", "PYTHONDONTWRITEBYTECODE=1",
                        *more, check=False).returncode

    workshop(GET_HAOS, "-e", "URL=" + HAOS_URL, "-e", "SHA=" + HAOS_SHA256)
    devices_start()
    docker("rm", "-f", HAOS_RUNS, check=False, quiet=True)
    try:
        if not getattr(args, "resume", False) and not drive_to_ha(args, stage) or stage("to-ph"):
            return False
        return workshop((BOOT / "sample" / "take.sh").read_text(encoding="utf-8"), "--privileged", "--network", NETWORK,
                        "-e", "DISK=drive/disk.raw", "-e", "PLAY=arrives.py", "-v", "%s:/src:ro" % ROOT, check=False).returncode == 0 and stage("returns") == 0
    finally:
        docker("rm", "-f", HAOS_RUNS, *("perecix-boot-device-" + name for name in DEVICES), check=False, quiet=True)


# --- all of it ----------------------------------------------------------------------------------------------------

def check(args=None):
    results = {"downloads and the workshop": has_image(WORKSHOP) and has_image(HA_IMAGE)
               and workshop("test -f base.img", check=False, quiet=True).returncode == 0}
    if not results["downloads and the workshop"]:
        raise SystemExit("Something is missing: python -m tools.boot_env setup")
    # A loop device over a file, as the image build will use: only this one step needs --privileged.
    results["opening the image's partitions"] = workshop(LOOP, "--privileged", check=False).returncode == 0
    results["the test Home Assistant"] = ha(args)
    ha_stop()
    results["the emulator"] = emulate(args)
    for name, worked in results.items():
        print("%s  %s" % ("OK    " if worked else "FAILED", name))
    return all(results.values())


LOOP = r"""
    loop=$(losetup -f --show -r -P base.img)
    trap 'umount /mnt 2>/dev/null || true; losetup -d "$loop"' EXIT
    # A container's /dev does not get the partitions' nodes by itself.
    for part in /sys/class/block/$(basename "$loop")p*; do
      node=/dev/$(basename "$part"); [ -e "$node" ] || mknod "$node" b $(tr : ' ' < "$part/dev")
    done
    mount -o ro,noload "${loop}p2" /mnt
    . /mnt/etc/os-release; echo "In the image: $PRETTY_NAME, $(ls /mnt/usr/bin/python3.*[0-9] | xargs -n1 basename)"
"""


def shell(_args=None):
    docker("run", "--rm", "-it", "-v", WORK + ":/work", WORKSHOP, "bash", check=False)
    return True


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    commands = parser.add_subparsers(dest="command", required=True)
    for name, run in (("setup", setup), ("payload", payload), ("image", image), ("update", update), ("update-stick", update_stick), ("drive-image", drive_image), ("drive-starts", drive_starts), ("offline", offline), ("emulate", emulate), ("ha", ha), ("ha-stop", ha_stop), ("wifi", wifi), ("move", move), ("take", take), ("disks", disks), ("drive", drive), ("check", check),
                      ("shell", shell)):
        command = commands.add_parser(name)
        command.set_defaults(run=run)
        if name == "update":
            command.add_argument("--trial-id", required=True)
            command.add_argument("--manifest", type=Path, required=True)
        if name == "image":
            command.add_argument("--reuse-payload", action="store_true", help="verify the tagged volume against data/boot and export the image")
        if name in ("emulate", "check"):
            command.add_argument("--seconds", type=int, default=900, help="how long the image may take to start")
            command.add_argument("--base", action="store_true", help="the untouched Raspberry Pi image, not ours")
        if name in ("emulate", "move"):
            command.add_argument("--keep", action="store_true", help="leave it running afterwards")
        if name == "drive":
            command.add_argument("--resume", action="store_true", help="go on from the virtual disk that HA has left")
        if name in ("ha", "check"):
            command.add_argument("--fresh", action="store_true", help="forget the test home and make it again")
    args = parser.parse_args()
    if pinned() and args.command not in ("payload", "image", "update"):
        raise ValueError("Unsupported pinned workshop command")
    return 1 if args.run(args) is False else 0


if __name__ == "__main__":
    sys.exit(main())
