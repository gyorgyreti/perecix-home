set -eu
case "$TRIAL_ID" in *[!0-9a-f]*) exit 1;; esac
[ "${#TRIAL_ID}" = 32 ]
[ "$(stat -c '%d:%i' /work)" = "$WORK_ID" ]
cd /work
name=perecix-update-$TRIAL_ID

owned_dm() {
  [ "$(dmsetup info -c --noheadings -o uuid "$1" | tr -d ' ')" = "$1" ]
}

owned_loop() {
  [ -f "$1" ] && [ ! -L "$1" ] || exit 1
  device=$(cat "$1.loop")
  printf '%s\n' "$device" | grep -Exq '/dev/loop[0-9]+'
  [ "$(losetup -j "$1" --list -n -O NAME)" = "$device" ]
  [ "$(losetup -n --list -O BACK-INO "$device" | tr -d ' ')" = "$(stat -c %i "$1")" ]
}

detach() {
  owned_loop "$1"
  losetup -d "$device"
  rm "$1.loop" "$1"
}
