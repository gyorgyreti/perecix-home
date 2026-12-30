. /src/boot/sample/update_scope.sh
for file in cuts/*; do
  [ -e "$file" ] || continue
  i=${file#cuts/}
  case "$i" in *[!0-9]*) continue;; esac
  owned_loop "$file"
  owned_dm "$name-cut-$i"
  dmsetup remove "$name-cut-$i"
  detach "$file"
done
owned_loop "$name.img"
owned_dm "$name"
owned_dm "$name-disk"
dmsetup remove "$name"
dmsetup remove "$name-disk"
detach "$name.img"
