#!/bin/sh
# In the emulated boot drive (python -m tools.boot_env drive-starts): asks its page as a phone does, and tells the console.
# Through the kernel's log: the sign-in prompt closes the serial line that was opened before it.
cd /opt/perecix-home/app
say() { while IFS= read -r line; do printf '<1>trial: %.900s\n' "$line" > /dev/kmsg; done; }
( while sleep 60; do
    systemctl show perecix-wifi perecix-drive -p Id -p ActiveState -p SubState -p NRestarts | paste -sd ' ' - | say
    journalctl -b -q --no-pager -o cat -n 4 -u perecix-wifi -u perecix-drive | say
  done ) &
/opt/perecix-home/venv/bin/python /root/drive_phone.py 2>&1 | say
