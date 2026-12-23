#!/bin/sh
# In the emulated boot drive (python -m tools.boot_env drive-starts): asks its page as a phone does, and tells the console.
cd /opt/perecix-home/app
/opt/perecix-home/venv/bin/python /root/drive_phone.py > /dev/ttyAMA0 2>&1 || true
