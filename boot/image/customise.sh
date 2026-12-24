# Makes the Perecix Home image out of the official Raspberry Pi OS Lite one (python -m tools.boot_env image).
# Runs in the workshop container, with --privileged for the loop device; writes files in /work only.
set -eu
name=$1  # the machine's name on the network: perecix.local
out=perecix-home.img
payload=/work/payload.tar.gz  # the first release, made as every update's (python -m tools.boot_env payload)
trap 'umount -R /mnt 2>/dev/null || true; [ -z "${loop:-}" ] || losetup -d "$loop"' EXIT

cp --sparse=always base.img part.img
truncate -s +1200M part.img  # room for the packages; the first start grows the partition to the whole card
echo ", +" | sfdisk -q -N 2 part.img
loop=$(losetup -f --show -P part.img)
for part in /sys/class/block/$(basename "$loop")p*; do
  node=/dev/$(basename "$part"); [ -e "$node" ] || mknod "$node" b $(tr : ' ' < "$part/dev")
done
e2fsck -fp "${loop}p2" >/dev/null || [ $? -le 1 ]
resize2fs "${loop}p2" >/dev/null 2>&1
mount "${loop}p2" /mnt
mount "${loop}p1" /mnt/boot/firmware
for place in proc sys dev; do mount --rbind /$place /mnt/$place; mount --make-rslave /mnt/$place; done
mv /mnt/etc/resolv.conf /mnt/etc/resolv.conf.kept 2>/dev/null || true
cp /etc/resolv.conf /mnt/etc/resolv.conf
printf '#!/bin/sh\nexit 101\n' > /mnt/usr/sbin/policy-rc.d; chmod +x /mnt/usr/sbin/policy-rc.d  # nothing starts here

in_image() { chroot /mnt /usr/bin/env -i PATH=/usr/sbin:/usr/bin:/sbin:/bin DEBIAN_FRONTEND=noninteractive LC_ALL=C.UTF-8 "$@"; }
in_image apt-get update -q
in_image apt-get install -yq --no-install-recommends python3-venv unattended-upgrades
# Placed by the updater itself, so what a home gets later is made the same way as what it begins with.
mkdir -p /mnt/tmp/first; tar -xzf $payload -C /mnt/tmp/first; cp $payload /mnt/tmp/payload.tar.gz
in_image python3 -m venv /tmp/first/venv
in_image /tmp/first/venv/bin/pip install -q --no-cache-dir --no-index --find-links /tmp/first/wheels cryptography
in_image env -C /tmp/first/app /tmp/first/venv/bin/python -m boot.update.service place /tmp/payload.tar.gz \
  "$(cat /mnt/tmp/first/app/VERSION)" "$(cat /work/payload.unpacked)"
rm -rf /mnt/tmp/first /mnt/tmp/payload.tar.gz
in_image useradd --system --home-dir /var/lib/perecix-home --shell /usr/sbin/nologin perecix

here=/mnt/opt/perecix-home/app/boot/image
cp $here/perecix-home.avahi.xml /mnt/etc/avahi/services/perecix-home.service
# On the machine's own setup Wi-Fi every name leads to its page, so a phone shows it by itself.
echo 'address=/#/10.42.0.1' > /mnt/etc/NetworkManager/dnsmasq-shared.d/perecix-setup.conf
# Debian's own security fixes come by themselves.
printf 'APT::Periodic::Update-Package-Lists "1";\nAPT::Periodic::Unattended-Upgrade "1";\n' > /mnt/etc/apt/apt.conf.d/20auto-upgrades
echo "$name" > /mnt/etc/hostname
sed -i "s/^127\.0\.1\.1.*/127.0.1.1\t$name/" /mnt/etc/hosts
# The image has no account, so nothing asks for one on the screen, and nobody can sign in but the owner's own choice in
# Raspberry Pi Imager. The web page is the only way in.
in_image systemctl disable userconfig.service
in_image systemctl mask userconfig.service

# Nothing of this build, and nothing that has to differ from machine to machine, stays in it.
in_image apt-get clean
rm -rf /mnt/var/lib/apt/lists/* /mnt/usr/sbin/policy-rc.d /mnt/root/.cache /mnt/tmp/* /mnt/var/lib/perecix-home /mnt/var/lib/perecix-update
rm -f /mnt/etc/ssh/ssh_host_* /mnt/var/lib/systemd/random-seed /mnt/etc/resolv.conf
: > /mnt/etc/machine-id
mv /mnt/etc/resolv.conf.kept /mnt/etc/resolv.conf 2>/dev/null || true
grep -E '^[^:]+:[^*!:]' /mnt/etc/shadow && { echo "an account in the image has a password"; exit 1; } || true
df -h /mnt | tail -1
umount -R /mnt
e2fsck -fp "${loop}p2" >/dev/null || [ $? -le 1 ]
losetup -d "$loop"; loop=
mv part.img $out
ls -la $out
