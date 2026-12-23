#!/bin/bash
# Runs in the emulated Raspberry Pi in place of its system (python -m tools.boot_env wifi), as its first process. Three
# virtual radios: the Pi's own, a home router's and a phone's. The Pi's program is the real one, with NetworkManager.
export PATH=/usr/sbin:/usr/bin:/sbin:/bin LC_ALL=C.UTF-8 TERM=dumb NO_COLOR=1 PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
finish() { echo "WIFI-TEST $1"; sync; sleep 2; echo o > /proc/sysrq-trigger; sleep 60; }
trap 'finish "FAILED (the script ended)"' EXIT
mount -t proc proc /proc; mount -t sysfs sys /sys; mount -t devtmpfs dev /dev 2>/dev/null; mkdir -p /dev/pts /dev/shm
mount -t tmpfs run /run; mount -t tmpfs tmp /tmp; mount -o remount,rw /; mount /dev/mmcblk0p1 /boot/firmware
echo 3 > /proc/sys/kernel/printk
mkdir -p /run/dbus /run/netns /var/lib/NetworkManager
ip link set lo up
python=/opt/perecix-home/venv/bin/python
# NetworkManager takes a device only when udev has told about it.
/usr/lib/systemd/systemd-udevd --daemon; udevadm trigger; udevadm settle -t 60
modprobe mac80211_hwsim radios=3 || finish "FAILED (no virtual radio)"
sleep 2
for n in 1 2; do
  phy=$(cat /sys/class/net/wlan$n/phy80211/name); [ $n = 1 ] && place=router || place=phone
  ip netns add $place; iw phy "$phy" set netns name $place; ip -n $place link set lo up
done
rfkill unblock all

# The home's router: WPA2, and it gives addresses.
cat > /tmp/router.conf <<'C'
network={
  ssid="Otthon"
  mode=2
  frequency=2437
  key_mgmt=WPA-PSK
  proto=RSN
  pairwise=CCMP
  psk="helyes-jelszo"
}
C

dbus-uuidgen --ensure; dbus-daemon --system --fork
wpa_supplicant -u -s -B
NetworkManager --no-daemon > /tmp/nm.log 2>&1 &
udevadm settle -t 30
for i in $(seq 60); do nmcli general >/dev/null 2>&1 && break; sleep 1; done
echo "networks and radios are up after $(cut -d. -f1 /proc/uptime) s"

# As on a new Raspberry Pi, the radios are blocked until the program switches them on: the router starts after that.
rfkill --noheadings -o SOFT list wlan | tr '\n' ' '; echo "(the radios before the program starts)"
( until ip -n router link set wlan1 up 2>/dev/null; do sleep 0.5; done
  ip netns exec router wpa_supplicant -B -i wlan1 -c /tmp/router.conf -f /tmp/router.log
  ip -n router addr add 192.168.77.1/24 dev wlan1
  ip netns exec router dnsmasq --no-resolv --no-hosts --port=0 --interface=wlan1 --dhcp-range=192.168.77.10,192.168.77.50,1h --pid-file=/tmp/router.pid --dhcp-leasefile=/tmp/leases
) &

cd /opt/perecix-home/app
mkdir -p /var/lib/perecix-home
$python -m boot.wifi.setup /var/lib/perecix-home > /tmp/setup.log 2>&1 &
setup=$!
ip netns exec phone $python /root/wifi_phone.py; phone=$?
[ $phone = 0 ] && { wait $setup; }
nmcli device; iw dev; cat /tmp/router.log; echo "--- the program said"; cat /tmp/setup.log
echo "--- its connections"; nmcli -t -f NAME,TYPE,DEVICE connection show; ip -4 -brief addr show wlan0; cat /proc/cmdline > /dev/null; cat /boot/firmware/cmdline.txt
ls -l /etc/NetworkManager/system-connections /etc/netplan
good=yes
grep -q "Wi-Fi setup: joined" /tmp/setup.log || good="no: not joined"
grep -q "wrong_password" /tmp/setup.log || good="no: the wrong password was not told"
ip -4 -brief addr show wlan0 | grep -q 192.168.77. || good="no: no address from the router"
nmcli -t -f NAME connection show | grep -q perecix-setup && good="no: the setup network is still there"
ip netns exec router ping -c 2 -W 5 "$(ip -4 -brief addr show wlan0 | grep -o '192[0-9.]*')" >/dev/null || good="no: the router cannot reach it"
grep -q "ieee80211_regdom=HU" /boot/firmware/cmdline.txt || good="no: the country was not kept"
[ "$good" = yes ] || { echo "--- NetworkManager"; tail -40 /tmp/nm.log; }
trap - EXIT
[ "$good" = yes ] && finish OK || finish "FAILED ($good)"
