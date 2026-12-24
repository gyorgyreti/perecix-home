# The home's image as a running machine, with its real services (python -m tools.boot_env update): systemd is the
# container's first process and the image's own disk its root. What belongs to a real Raspberry Pi's hardware is off.
# The disk is a device-mapper one, so the trial can look at it as a power cut would leave it (update_cuts.sh).
set -eu
name=perecix-update-trial
if [ ! -f trial.img ]; then
  cp --sparse=always perecix-home.img part-trial.img
  truncate -s 7G part-trial.img
  echo ", +" | sfdisk -q -N 2 part-trial.img
  mv part-trial.img trial.img
fi
start=$(sfdisk -J trial.img | python3 -c 'import json,sys; print(json.load(sys.stdin)["partitiontable"]["partitions"][1]["start"]*512)')
loop=$(losetup -f --show -o "$start" trial.img)
dmsetup remove $name 2>/dev/null || true; dmsetup remove $name-disk 2>/dev/null || true
echo "0 $(blockdev --getsz "$loop") linear $loop 0" | dmsetup create $name-disk --noudevsync
echo "0 $(blockdev --getsz "$loop") snapshot-origin $(dmsetup info -c --noheadings --separator : -o major,minor $name-disk)" | dmsetup create $name --noudevsync
dmsetup mknodes; disk=/dev/mapper/$name
e2fsck -fp $disk >/dev/null || [ $? -le 1 ]
resize2fs $disk >/dev/null 2>&1
mkdir -p /m; mount $disk /m
if [ ! -d /m/root/updates ]; then
  python3 /src/boot/sample/updates.py
  mkdir /m/root/updates; mv updates/*.update /m/root/updates/
  version=$(cat /m/opt/perecix-home/app/VERSION)
  cp updates/release_keys.json "/m/opt/perecix-home/releases/$version/app/controller/release_keys.json"
  rm -rf updates
  for unit in NetworkManager perecix-wifi rpi-resize rpi-eeprom-update sshd ssh bluetooth hciuart apt-daily.timer apt-daily-upgrade.timer \
      systemd-resolved wpa_supplicant ModemManager systemd-udevd systemd-udev-trigger systemd-modules-load systemd-timesyncd getty@tty1 \
      serial-getty@ttyAMA0 dev-hugepages.mount boot-firmware.mount systemd-networkd rpi-zram-writeback dev-zram0.swap; do
    case $unit in *.*) ;; *) unit=$unit.service ;; esac
    ln -sf /dev/null "/m/etc/systemd/system/$unit"
  done
  : > /m/etc/fstab
  mkdir -p /m/etc/systemd/journald.conf.d; printf '[Journal]\nStorage=persistent\nForwardToConsole=yes\nTTYPath=/dev/console\n' > /m/etc/systemd/journald.conf.d/trial.conf
fi
mount --rbind /proc /m/proc; mount --rbind /sys /m/sys; mount --rbind /dev /m/dev
mount -t tmpfs tmpfs /m/run; mount -t tmpfs tmpfs /m/tmp
mkdir -p /m/mnt/old; cd /m; pivot_root . mnt/old
umount -l /mnt/old
exec env -i container=docker PATH=/usr/sbin:/usr/bin:/sbin:/bin /sbin/init
