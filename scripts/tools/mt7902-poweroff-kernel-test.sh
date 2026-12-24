#!/bin/sh
# opensol: kernel power-off of the MT7902 in s2idle (no keep-power-in-suspend):
# per cycle time until the gateway answers, Bluetooth state, SPM flags; then
# warnings/errors from mt7921s/btmtksdio/mmc.
secs=${1:-60}; cycles=${2:-3}; out=/var/tmp/opensol-poweroff-kernel.log
gw=$(ip route | awk '/^default/ {print $3; exit}')
now() { awk '{print $1}' /proc/uptime; }
psm() { runuser -u user -- env XDG_RUNTIME_DIR=/run/user/10000 DBUS_SESSION_BUS_ADDRESS=unix:path=/run/user/10000/bus \
    gdbus call --session --dest org.gnome.Mutter.DisplayConfig --object-path /org/gnome/Mutter/DisplayConfig \
    --method org.freedesktop.DBus.Properties.Set org.gnome.Mutter.DisplayConfig PowerSaveMode "<int32 $1>" >/dev/null 2>&1; }
: > $out
n0=$(dmesg | wc -l)
echo "== $(uname -r) $(date) keep-power=$(test -e /proc/device-tree/soc/mmc@11240000/keep-power-in-suspend && echo yes || echo no) gw=$gw" >> $out
psm 3; sleep 30
i=1
while [ $i -le $cycles ]; do
	rtcwake -d rtc0 -m mem -s $secs > /dev/null 2>&1
	t0=$(now); tp=""; j=0
	while [ $j -lt 120 ]; do
		ping -c 1 -W 1 $gw > /dev/null 2>&1 && { tp=$(now); break; }
		sleep 0.25; j=$((j + 1))
	done
	sleep 5
	echo "cycle $i: gateway after $(awk -v a=$t0 -v b=${tp:-0} 'BEGIN{print (b?b-a:-1)}') s, bt=$(bluetoothctl show 2>/dev/null | awk '/Powered/ {print $2}'), flags $(python3 /var/tmp/mmio-dump.py 10006000 84c 850 | cut -d= -f2 | tr "\n" " ")" >> $out
	[ -z "$tp" ] && { echo "wifi not back" >> $out; break; }
	sleep 15
	i=$((i + 1))
done
dmesg | tail -n +$n0 | grep -i -E "warn|error|fail|timeout|mt7921s|btmtksdio|hci0|mmc0|call trace" | grep -v "msdc_track_cmd_data" | head -40 >> $out
echo done >> $out
