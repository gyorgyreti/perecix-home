# The disk of the running machine of update.sh as a power cut would leave it at this very moment: what the system still
# has in its memory is not on it. `take` makes COUNT such moments, EVERY seconds apart; `look` starts the home from each
# as the machine would (python -m tools.boot_env update).
set -eu
name=perecix-update-trial
under=$(dmsetup info -c --noheadings --separator : -o major,minor $name-disk)
size=$(dmsetup table $name | cut -d' ' -f2)
case $1 in
take)
  for i in $(seq 0 63); do [ -e "/dev/loop$i" ] || mknod "/dev/loop$i" b 7 "$i"; done
  mkdir -p cuts
  for i in $(seq "$COUNT"); do
    truncate -s 1500M "cuts/$i"; cow=$(losetup -f --show "cuts/$i")
    dmsetup suspend --nolockfs $name  # nothing is flushed first: a power cut does not wait either
    echo "0 $size snapshot $under $cow N 8" | dmsetup create "$name-cut-$i" --noudevsync || { dmsetup resume $name; exit 1; }
    dmsetup resume $name
    sleep "$EVERY"
  done;;
look)
  mkdir -p /m; bad=0
  for i in $(seq "${FIRST:-1}" "$COUNT"); do
    dmsetup mknodes "$name-cut-$i"
    mount "/dev/mapper/$name-cut-$i" /m
    mount -t proc proc /m/proc; mount --bind /dev /m/dev; mount -t tmpfs tmpfs /m/tmp
    phase=$(sed -n 's/.*"phase": "\([a-z]*\)".*/\1/p' /m/var/lib/perecix-update/state.json 2>/dev/null || true)
    now=$(cat /m/opt/perecix-home/app/VERSION)
    (cd / && chroot /m env -C /opt/perecix-home/confirmed/app PATH=/usr/sbin:/usr/bin:/sbin:/bin /opt/perecix-home/confirmed/venv/bin/python -m boot.update.service recover) > /tmp/said 2>&1 || { echo "recover failed"; cat /tmp/said; bad=1; }
    then=$(cat /m/opt/perecix-home/app/VERSION)
    chroot /m setpriv --reuid=perecix --regid=perecix --clear-groups --inh-caps=+net_bind_service --ambient-caps=+net_bind_service sh -c 'export PYTHONDONTWRITEBYTECODE=1 PATH=/usr/bin:/bin; cd /opt/perecix-home/app && ../venv/bin/python -m tools.home_machine /var/lib/perecix-home >/dev/null && exec sh boot/image/run.sh' > /tmp/log 2>&1 &
    said=
    for _ in $(seq 60); do said=$(curl -s -m 3 http://127.0.0.1/api/alive || true); case $said in *'"controller": true'*) break;; esac; sleep 0.5; done
    setup=$(curl -s -m 3 http://127.0.0.1/api/setup || true)
    case "$said$setup" in *"\"version\": \"$then\""*'"controller": true'*'"needed": false'*) ok=OK;; *) ok=BAD; bad=1; echo "$said $setup"; cat /tmp/said; tail -5 /tmp/log;; esac
    echo "cut $i: phase ${phase:-none}, $now, after the start $then: $ok"
    chroot /m pkill -KILL -u perecix || true; wait || true
    for _ in $(seq 20); do umount -R /m 2>/dev/null && break; sleep 0.5; done
    dmsetup remove "$name-cut-$i"
  done
  exit $bad;;
clean)
  for i in $(seq "$COUNT"); do dmsetup remove "$name-cut-$i" 2>/dev/null || true; done
  for cow in $(losetup -a | grep /cuts/ | cut -d: -f1); do losetup -d "$cow"; done
  rm -rf cuts;;
esac
