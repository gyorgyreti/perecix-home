# What the trial of update.sh leaves in Docker's machine: its devices and its disk. The images stay.
name=perecix-update-trial
for device in $(dmsetup ls | cut -f1 | grep "^$name-cut-"); do dmsetup remove "$device"; done
dmsetup remove $name 2>/dev/null; dmsetup remove $name-disk 2>/dev/null
losetup -a | grep -E '/(cuts/[0-9]+|trial\.img)\)' | cut -d: -f1 | while read -r loop; do losetup -d "$loop"; done
rm -rf cuts trial.img part-trial.img updates
