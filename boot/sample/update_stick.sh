#!/bin/sh
# In the emulated Raspberry Pi with an update on a USB stick (python -m tools.boot_env update-stick): makes the home's
# account, asks the updater as the home does, and tells the console through the kernel's log.
say() { printf '<1>trial: %.900s\n' "$*" > /dev/kmsg; }
state() { cat /var/lib/perecix-update/state.json 2>/dev/null; }
ask() {
  u=/var/lib/perecix-home/update; install -d -o perecix -g perecix $u
  echo "{\"op\": \"$1\"}" > $u/new; chown perecix $u/new; mv $u/new $u/request.json
}
wait_for() {  # what the state has to say, and for how long
  for _ in $(seq "$2"); do
    case $(state) in *"$1"*) return 0;; *'"none"'*|*went_back*|*refused*) break;; esac
    sleep 5
  done
  say "$(state)"; journalctl -b -q --no-pager -o cat -n 15 -u perecix-update -u perecix-home | while IFS= read -r line; do say "$line"; done
  say "STICK-TEST FAILED: no $1"; exit 1
}
until curl -s -m 20 http://127.0.0.1/api/alive | grep -q '"controller": true'; do sleep 5; done
curl -s -m 120 -H 'Content-Type: application/json' -H 'Origin: http://127.0.0.1' -d '{"email":"first@example.com","password":"a-trial-password","language":"en","timezone":"Europe/Budapest"}' http://127.0.0.1/api/setup
say "the home runs; $(lsblk -nro PATH,TRAN,FSTYPE,MOUNTPOINTS | grep -E '/sd|/mmc' | tr '\n' ';')"
ask look; wait_for '"found"' 60; say "$(state)"
from=$(cut -d. -f1 /proc/uptime); ask install_stick; wait_for '"trying"' 360
say "it starts the new release after $(($(cut -d. -f1 /proc/uptime) - from)) s"
wait_for '"updated"' 180
sh /opt/trial_controllers.sh check 900.0.0 || { say "STICK-TEST FAILED: controllers"; exit 1; }
said="$(curl -s -m 20 http://127.0.0.1/api/alive) $(curl -s -m 20 http://127.0.0.1/api/setup)"; say "$(state) $said"
case $said in *'"900.0.0"'*'"needed": false'*) say "STICK-TEST OK";; *) say "STICK-TEST FAILED";; esac
