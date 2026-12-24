# The home from its image, with no network at all: it has to start, and its first account has to be made
# (python -m tools.boot_env offline). The image is only read: what is written goes to memory.
set -eu
B=$(sfdisk -J perecix-home.img | python3 -c 'import json,sys;print(json.load(sys.stdin)["partitiontable"]["partitions"][1]["start"]*512)')
L=$(losetup -f --show -r -o $B perecix-home.img); mkdir -p /ro /rw /m; mount -o ro,noload $L /ro; mount -t tmpfs tmpfs /rw; mkdir /rw/u /rw/w
mount -t overlay overlay -o lowerdir=/ro,upperdir=/rw/u,workdir=/rw/w /m
trap 'kill %1 2>/dev/null || true; sleep 1; umount -R /m /rw /ro 2>/dev/null || true; losetup -d $L || true' EXIT
mount -t proc proc /m/proc; mount --bind /dev /m/dev
mkdir -m 700 /m/var/lib/perecix-home; chroot /m chown perecix:perecix /var/lib/perecix-home
s=$(date +%s)
chroot /m setpriv --reuid=perecix --regid=perecix --clear-groups --inh-caps=+net_bind_service --ambient-caps=+net_bind_service sh -c 'export PYTHONDONTWRITEBYTECODE=1; cd /opt/perecix-home/app && ../venv/bin/python -m tools.home_machine /var/lib/perecix-home && exec sh boot/image/run.sh' > /tmp/log 2>&1 &
for i in $(seq 40); do curl -s -m 3 http://127.0.0.1/api/setup && break; sleep 1; done; echo " after $(( $(date +%s) - s )) s"
J='Content-Type: application/json'; O='Origin: http://127.0.0.1'
curl -s -w ' %{http_code}\n' -c /tmp/c -H "$J" -H "$O" -d '{"email":"elso@example.com","password":"egy-hosszu-jelszo","language":"hu","timezone":"Europe/Budapest"}' http://127.0.0.1/api/setup
sleep 6
curl -s -b /tmp/c http://127.0.0.1/api/state | python3 -c 'import json,sys; s=json.load(sys.stdin); ok=[e["online"] for e in s["edges"]]==[True]; print("the controller is online:", ok); sys.exit(not ok)'
