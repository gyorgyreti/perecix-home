# Makes the boot drive's image out of the Perecix Home one (python -m tools.boot_env drive-image): the same system, which
# starts the drive's page (boot/drive) and not a home, with the images of both systems on it. In the workshop container.
set -eu
out=perecix-drive.img
trap 'umount -R /mnt 2>/dev/null || true; [ -z "${loop:-}" ] || losetup -d "$loop"; rm -f part-drive.img ph.img.xz' EXIT
xz -T0 -2 -kc perecix-home.img > ph.img.xz
room=$(( $(cat ph.img.xz haos_rpi*.img.xz | wc -c) / 1048576 + 200 ))
cp --sparse=always perecix-home.img part-drive.img
truncate -s "+${room}M" part-drive.img
echo ", +" | sfdisk -q -N 2 part-drive.img
# A disk id of its own: the machine's own disk may hold a Perecix Home made from the same image, and the system is started
# by this id. With the same one the machine could run from the disk that is about to be written.
old=$(sfdisk --disk-id part-drive.img | cut -c3-); new=$(od -An -N4 -tx4 /dev/urandom | tr -d ' ')
sfdisk -q --disk-id part-drive.img "0x$new"
loop=$(losetup -f --show -P part-drive.img)
for part in /sys/class/block/$(basename "$loop")p*; do
  node=/dev/$(basename "$part"); [ -e "$node" ] || mknod "$node" b $(tr : ' ' < "$part/dev")
done
e2fsck -fp "${loop}p2" >/dev/null || [ $? -le 1 ]
resize2fs "${loop}p2" >/dev/null 2>&1
tune2fs -U random "${loop}p2" >/dev/null
mount "${loop}p2" /mnt
mount "${loop}p1" /mnt/boot/firmware
sed -i "s/$old-/$new-/g" /mnt/etc/fstab /mnt/boot/firmware/cmdline.txt
grep -q "PARTUUID=$new-02" /mnt/boot/firmware/cmdline.txt && grep -q "PARTUUID=$new-02" /mnt/etc/fstab
! grep -q "$old" /mnt/etc/fstab /mnt/boot/firmware/cmdline.txt

rm -rf /mnt/opt/perecix-home/app; mkdir /mnt/opt/perecix-home/app
tar -xf /tmp/app.tar -C /mnt/opt/perecix-home/app --no-same-owner
# The drive is not a home: its services are its own files, not links to a release, and it does not update itself.
rm -f /mnt/etc/systemd/system/perecix-*.service /mnt/etc/systemd/system/perecix-*.path /mnt/etc/systemd/system/multi-user.target.wants/perecix-*
cp /mnt/opt/perecix-home/app/boot/image/perecix-drive.service /mnt/etc/systemd/system/
# The drive gets onto the home's network as a Perecix Home does, in every home again.
sed -i -e 's#/var/lib/perecix-home$#/var/lib/perecix-drive --again#' -e 's/^Before=.*/Before=perecix-drive.service/' /mnt/opt/perecix-home/app/boot/image/perecix-wifi.service
grep -q -- '--again' /mnt/opt/perecix-home/app/boot/image/perecix-wifi.service
cp /mnt/opt/perecix-home/app/boot/image/perecix-wifi.service /mnt/etc/systemd/system/
in_image() { chroot /mnt /usr/bin/env -i PATH=/usr/sbin:/usr/bin:/sbin:/bin LC_ALL=C.UTF-8 "$@"; }
in_image systemctl enable perecix-drive.service perecix-wifi.service
# Nothing is installed by itself while a disk is being written, or as the drive is pulled out. A new drive has the new versions.
in_image systemctl mask apt-daily.timer apt-daily-upgrade.timer unattended-upgrades.service
name=perecix-boot
echo "$name" > /mnt/etc/hostname
sed -i "s/^127\.0\.1\.1.*/127.0.1.1\t$name/" /mnt/etc/hosts
mkdir -p -m 700 /mnt/var/lib/perecix-drive; mkdir -p /mnt/var/lib/perecix-drive/images
cp ph.img.xz /mnt/var/lib/perecix-drive/images/
for model in rpi4 rpi5; do
  for image in haos_$model-64-*.img.xz; do [ -f "$image" ] && cp "$image" /mnt/var/lib/perecix-drive/images/ha-$model.img.xz; done
done
ls -la /mnt/var/lib/perecix-drive/images
df -h /mnt | tail -1
umount -R /mnt
e2fsck -fp "${loop}p2" >/dev/null || [ $? -le 1 ]
losetup -d "$loop"; loop=
mv part-drive.img $out
ls -las $out
