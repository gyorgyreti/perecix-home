# The disk of the running machine of update.sh as a power cut would leave it at this very moment: what the system still
# has in its memory is not on it (python -m tools.boot_env update).
#   take FIRST LAST EVERY PHASE …   such moments, EVERY seconds apart, from when the updater reaches PHASE; then the next
#                                   four, numbered on. It says "ready" when it waits (--pid of the machine)
#   look FIRST LAST                 starts the home from each as the machine would. BROKEN is a release that cannot
#                                   start: the machine is started again until the updater gives it up.
set -eu
. /src/boot/sample/update_scope.sh
owned_loop "$name.img"
owned_dm "$name"
owned_dm "$name-disk"
under=$(dmsetup info -c --noheadings --separator : -o major,minor $name-disk)
size=$(dmsetup table $name | cut -d' ' -f2)
recover() {
  chroot /m env -C /opt/perecix-home/confirmed/app PATH=/usr/sbin:/usr/bin:/sbin:/bin /opt/perecix-home/confirmed/venv/bin/python -m boot.update.service recover >> /tmp/said 2>&1
}
case $1 in
take)
  shift
  for i in $(seq 0 127); do [ -e "/dev/loop$i" ] || mknod "/dev/loop$i" b 7 "$i"; done
  mkdir -p cuts
  last=$(($# / 4 * 4 - 2)); eval "last=\${$last}"
  for i in $(seq "$1" "$last"); do truncate -s 1500M "cuts/$i"; losetup -f --show "cuts/$i" > "cuts/$i.loop"; owned_loop "cuts/$i"; done
  echo ready
  while [ $# -gt 0 ]; do
    reached=no
    for _ in $(seq 6000); do
      if grep -q "\"phase\": \"$4\"" /proc/1/root/var/lib/perecix-update/state.json 2>/dev/null; then reached=yes; break; fi
      sleep 0.01
    done
    [ "$reached" = yes ] || { echo "Missing phase $4"; exit 1; }
    for i in $(seq "$1" "$2"); do
      dmsetup suspend --nolockfs $name  # nothing is flushed first: a power cut does not wait either
      echo "0 $size snapshot $under $(cat "cuts/$i.loop") N 8" | dmsetup create "$name-cut-$i" --uuid "$name-cut-$i" --noudevsync || { dmsetup resume $name; exit 1; }
      dmsetup resume $name
      sleep "$3"
    done
    shift 4
  done;;
look)
  mkdir -p /m; bad=0
  for i in $(seq "$2" "$3"); do
    owned_dm "$name-cut-$i"
    owned_loop "cuts/$i"
    dmsetup mknodes "$name-cut-$i"
    mount "/dev/mapper/$name-cut-$i" /m
    mount -t proc proc /m/proc; mount --bind /dev /m/dev; mount -t tmpfs tmpfs /m/tmp
    phase=$(sed -n 's/.*"phase": "\([a-z]*\)".*/\1/p' /m/var/lib/perecix-update/state.json 2>/dev/null || true)
    now=$(cat /m/opt/perecix-home/app/VERSION); starts=1; : > /tmp/said
    recover || { echo "recover failed"; cat /tmp/said; bad=1; }
    while [ "$(cat /m/opt/perecix-home/app/VERSION)" = "${BROKEN:-}" ] && [ $starts -lt 6 ]; do starts=$((starts + 1)); recover || true; done
    chroot /m sh /opt/trial_controllers.sh check 900.0.0 900.0.1 900.0.2 || bad=1
    then=$(cat /m/opt/perecix-home/app/VERSION)
    chroot /m setpriv --reuid=perecix --regid=perecix --clear-groups --inh-caps=+net_bind_service --ambient-caps=+net_bind_service sh -c 'export PYTHONDONTWRITEBYTECODE=1 PATH=/usr/bin:/bin; cd /opt/perecix-home/app && ../venv/bin/python -m tools.home_machine /var/lib/perecix-home >/dev/null && exec sh boot/image/run.sh' > /tmp/log 2>&1 &
    said=
    for _ in $(seq 60); do said=$(curl -s -m 3 http://127.0.0.1/api/alive || true); case $said in *'"controller": true'*) break;; esac; sleep 0.5; done
    setup=$(curl -s -m 3 http://127.0.0.1/api/setup || true)
    case "$said$setup" in *"\"version\": \"$then\""*'"controller": true'*'"needed": false'*) ok=OK;; *) ok=BAD; bad=1; echo "$said $setup"; cat /tmp/said; tail -5 /tmp/log;; esac
    echo "cut $i: phase ${phase:-none}, $now, after $starts start(s) $then: $ok"
    chroot /m pkill -KILL -u perecix || true; wait || true
    for _ in $(seq 20); do umount -R /m 2>/dev/null && break; sleep 0.5; done
    owned_dm "$name-cut-$i"
    dmsetup remove "$name-cut-$i"
    detach "cuts/$i"  # they grow as the machine works on
  done
  exit $bad;;
esac
