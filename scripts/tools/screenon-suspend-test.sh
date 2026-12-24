#!/bin/sh
# opensol: does one s2idle with the screen on keep later (blanked) suspends
# shallow? Fresh boot expected. Snapshots: prepared clocks, genpd, TF-A LPM
# blockers (opensol_lpm_dbg module, $1 = .ko path), SPM flags after each s2idle.
# Mode "blankfirst" skips the screen-on suspend (reference run).
ko=$1; mode=${2:-screenon}; out=/var/tmp/opensol-screenon.log; d=/var/tmp/opensol-screenon
psm() { runuser -u user -- env XDG_RUNTIME_DIR=/run/user/10000 DBUS_SESSION_BUS_ADDRESS=unix:path=/run/user/10000/bus \
    gdbus call --session --dest org.gnome.Mutter.DisplayConfig --object-path /org/gnome/Mutter/DisplayConfig \
    --method org.freedesktop.DBus.Properties.Set org.gnome.Mutter.DisplayConfig PowerSaveMode "<int32 $1>" >/dev/null 2>&1; }
snap() {
	awk '($2>0 || $3>0)' /sys/kernel/debug/clk/clk_summary | awk '{print $1, $2, $3, $4}' > $d/clk-$1.txt
	cat /sys/kernel/debug/pm_genpd/pm_genpd_summary > $d/genpd-$1.txt 2>/dev/null
	ls /sys/kernel/debug/ | grep -q opensol_lpm_dbg && cat /sys/kernel/debug/opensol_lpm_dbg*/state > $d/lpm-$1.txt 2>/dev/null
}
sus() {
	rtcwake -d rtc0 -m mem -s 60 > /dev/null 2>&1; sleep 3
	echo "$1: flags $(python3 /var/tmp/mmio-dump.py 10006000 84c 850 | cut -d= -f2 | tr "\n" " ") dpms=$(cat /sys/class/drm/card*-DSI-1/dpms) wake=$(cat /sys/power/pm_wakeup_irq 2>/dev/null)" >> $out
	snap "after-$1"
}
rm -rf $d; mkdir -p $d; : > $out
echo "== $(uname -r) mode=$mode $(date)" >> $out
lsmod | grep -q opensol_lpm_dbg || insmod $ko
if [ $mode = screenon ]; then
	psm 0; sleep 20
	echo "screen: $(cat /sys/class/drm/card*-DSI-1/dpms)" >> $out
	snap pre-on
	sus on
fi
psm 3; sleep 60
snap pre-blank1
sus blank1
sleep 30
snap pre-blank2
sus blank2
echo done >> $out
