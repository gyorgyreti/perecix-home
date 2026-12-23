# The home from the image on a network with the simulated devices, with this folder's program (tools/boot_env.py take);
# after a switch, from the virtual disk that the boot drive has written (tools/boot_env.py drive).
set -eu
disk=${DISK:-perecix-home.img}
B=$(sfdisk -J "$disk" | python3 -c 'import json,sys;print(json.load(sys.stdin)["partitiontable"]["partitions"][1]["start"]*512)')
L=$(losetup -f --show -r -o $B "$disk"); mkdir -p /ro /rw /m; mount -o ro,noload $L /ro; mount -t tmpfs tmpfs /rw; mkdir /rw/u /rw/w
mount -t overlay overlay -o lowerdir=/ro,upperdir=/rw/u,workdir=/rw/w /m
trap 'kill %1 2>/dev/null || true; sleep 1; umount -R /m /rw /ro 2>/dev/null || true; losetup -d $L || true' EXIT
mount --bind /src /m/opt/perecix-home/app
mount -t proc proc /m/proc; mount --bind /dev /m/dev
mkdir -p -m 700 /m/var/lib/perecix-home; chroot /m chown perecix:perecix /var/lib/perecix-home
chroot /m setpriv --reuid=perecix --regid=perecix --clear-groups --inh-caps=+net_bind_service --ambient-caps=+net_bind_service sh -c 'export PYTHONDONTWRITEBYTECODE=1; cd /opt/perecix-home/app && ../venv/bin/python -m tools.home_machine /var/lib/perecix-home && exec sh boot/image/run.sh' > /tmp/log 2>&1 &
for i in $(seq 40); do curl -s -m 3 http://127.0.0.1/api/setup >/dev/null && break; sleep 1; done
python3 /src/boot/sample/${PLAY:-take.py} || { tail -40 /tmp/log; exit 1; }
