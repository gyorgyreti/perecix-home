# The home's image as a running machine, with its real services (python -m tools.boot_env update): systemd is the
# container's first process and the image's own disk its root. What belongs to a real Raspberry Pi's hardware is off.
# The disk is a device-mapper one, so the trial can look at it as a power cut would leave it (update_cuts.sh).
. /src/boot/sample/update_scope.sh
[ ! -e "$name.img" ]
cp --sparse=always /src/data/boot/perecix-home.img "$name.img"
cp /src/data/boot/payload.json /src/data/boot/payload.tar.gz .
truncate -s 7G "$name.img"
echo ", +" | sfdisk -q -N 2 "$name.img"
start=$(sfdisk -J "$name.img" | python3 -c 'import json,sys; print(json.load(sys.stdin)["partitiontable"]["partitions"][1]["start"]*512)')
loop=$(losetup -f --show -o "$start" "$name.img")
echo "$loop" > "$name.img.loop"
owned_loop "$name.img"
echo "0 $(blockdev --getsz "$loop") linear $loop 0" | dmsetup create $name-disk --uuid "$name-disk" --noudevsync
echo "0 $(blockdev --getsz "$loop") snapshot-origin $(dmsetup info -c --noheadings --separator : -o major,minor $name-disk)" | dmsetup create $name --uuid "$name" --noudevsync
dmsetup mknodes "$name"; disk=/dev/mapper/$name
e2fsck -fp $disk >/dev/null || [ $? -le 1 ]
resize2fs $disk >/dev/null 2>&1
mkdir -p /m; mount $disk /m
if [ ! -d /m/root/updates ]; then
  python3 /src/boot/sample/updates.py
  mkdir /m/root/updates; mv updates/*.update /m/root/updates/
  cp /src/boot/sample/trial_controllers.sh /m/opt/
  mkdir /m/opt/trial-controllers
  mv updates/release_keys.json updates/perecix-controller-* /m/opt/trial-controllers/
  chroot /m sh /opt/trial_controllers.sh seed 900.0.0 900.0.1 900.0.2
  rm -rf /m/opt/trial-controllers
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
