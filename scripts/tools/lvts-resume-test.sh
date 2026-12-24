#!/bin/sh
# opensol: do the LVTS thermal sensors survive s2idle? Reads every thermal zone
# and the first LVTS controller's registers before and after N s2idle cycles.
secs=${1:-60}; cycles=${2:-3}; out=/var/tmp/opensol-lvts-resume.log
# blank through Mutter first (the deepest SPM level, with infra power-off, is
# only reached from a blanked screen)
psm() { runuser -u user -- env XDG_RUNTIME_DIR=/run/user/10000 DBUS_SESSION_BUS_ADDRESS=unix:path=/run/user/10000/bus \
    gdbus call --session --dest org.gnome.Mutter.DisplayConfig --object-path /org/gnome/Mutter/DisplayConfig \
    --method org.freedesktop.DBus.Properties.Set org.gnome.Mutter.DisplayConfig PowerSaveMode "<int32 $1>" >/dev/null 2>&1; }
zones() { for z in /sys/class/thermal/thermal_zone*; do printf "%s=%s " $(cat $z/type) "$(cat $z/temp 2>/dev/null || echo ERR)"; done; }
: > $out
echo "== $(uname -r) $(date)" >> $out
psm 3; sleep 60
echo "blanked ($(cat /sys/class/drm/card*-DSI-1/dpms)): $(zones)" >> $out
python3 /var/tmp/mmio-dump.py 1100b000 50 54 90 b0 30 34 130 230 330 | tr "\n" " " >> $out; echo >> $out
i=1
while [ $i -le $cycles ]; do
	rtcwake -d rtc0 -m mem -s $secs > /dev/null 2>&1
	sleep 1
	echo "after s2idle $i ($(python3 /var/tmp/mmio-dump.py 10006000 84c 850 | cut -d= -f2 | tr "\n" " ")): $(zones)" >> $out
	i=$((i + 1))
	# the MT7902 is re-probed after resume (series 22, ~8 s); suspending
	# again before that keeps the SPM out of its deepest level
	sleep 20
done
python3 /var/tmp/mmio-dump.py 1100b000 50 54 90 b0 30 34 130 230 330 | tr "\n" " " >> $out; echo >> $out
dmesg | grep -i lvts | tail -5 >> $out
echo done >> $out
