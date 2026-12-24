#!/bin/sh
# opensol: s2idle A/B/A power comparison with matched awake load (runs on the
# tablet as root, under systemd-run; screen blanked, on battery).
#
# Each phase: apply the configuration, settle 600 s, read the gauge ("pre"),
# 300 s awake ("before"; pre->before = awake rate at this configuration),
# s2idle for $1 s, read right after resume ("after0") and after 300 s awake
# ("after"). Sleep charge = before - after - awake_rate * (after - after0 + ~5 s).
# Before and after are read at the same load, so the gauge's load-dependent
# remaining-capacity offset cancels (docs/power.md, gauge caveat).
#
# Phases: A = baseline; B = pen unbound (wacom rails off) + Wi-Fi/BT SDIO host
# unbound (wlan-3v3 off) + Type-C port sink-only (no DRP toggling);
# T = Type-C sink-only only; W = SDIO host unbound only; R = Bluetooth
# rfkill-blocked only; N = Wi-Fi radio off (nmcli) only.
# Restored at the end (and on any exit); reboots if Wi-Fi doesn't come back.
#
# Usage: sudo systemd-run --unit opensol-aba sh /var/tmp/sleep-aba.sh [secs] [phases]
#        phases default "A B A"; log /var/tmp/opensol-sleep-aba.log
secs=${1:-3600}; phases=${2:-"A B A"}
out=/var/tmp/opensol-sleep-aba.log
g=/sys/class/power_supply/bq78z100-0; p=/sys/module/bq27xxx_battery/parameters/poll_interval
msdc=/sys/bus/platform/drivers/mtk-msdc; hid=/sys/bus/i2c/drivers/i2c_hid_of
tc=/sys/class/typec/port0/port_type

rd() { v=$(cat $p); echo $v > $p; sleep 2; echo "$(date +%s) $1 charge=$(cat $g/charge_now) volt=$(cat $g/voltage_now) cur=$(cat $g/current_now) cap=$(cat $g/capacity) status=$(cat $g/status)" >> $out; }
regs() { for r in wacom-3v3 wacom-1v8 vctp-3v3 wlan-3v3 vgpu; do for d in /sys/class/regulator/regulator.*; do [ "$(cat $d/name)" = $r ] && printf "%s=%s " $r "$(cat $d/state)"; done; done; printf "typec=%s" "$(cat $tc)"; }
s2u() { cat /sys/devices/system/cpu/cpu0/cpuidle/state*/s2idle/usage 2>/dev/null | tr "\n" " "; }

pen_off() { echo 9-0009 > $hid/unbind; }
sdio_off() { echo 11240000.mmc > $msdc/unbind; }
tc_sink() { echo sink > $tc; }
restore() {
	rfkill unblock bluetooth
	nmcli radio wifi on
	echo dual > $tc
	[ -e $msdc/11240000.mmc ] || echo 11240000.mmc > $msdc/bind
	[ -e $hid/9-0009 ] || echo 9-0009 > $hid/bind
}
wifi_back() {
	i=0
	while [ $i -lt 24 ]; do
		nmcli -t -f DEVICE,STATE dev 2>/dev/null | grep -q '^wlan0:connected' && return 0
		sleep 5; i=$((i + 1))
	done
	return 1
}
finish() {
	restore
	if wifi_back; then
		echo "restored $(date) $(regs)" >> $out
	else
		echo "wifi not back $(date), rebooting" >> $out; sync; systemctl reboot
	fi
}
trap finish EXIT
trap 'exit 1' INT TERM

phase() {
	restore; sleep 5
	case $1 in
	B) pen_off; sdio_off; tc_sink ;;
	T) tc_sink ;;
	W) sdio_off ;;
	R) rfkill block bluetooth ;;
	N) nmcli radio wifi off ;;
	esac
	sleep 3
	echo "== phase $1 $(date) $(regs)" >> $out
	sleep 600
	rd "$1-pre"
	sleep 300
	rd "$1-before"
	echo "s2idle usage before: $(s2u)" >> $out
	rtcwake -d rtc0 -m mem -s $secs >> $out 2>&1
	rd "$1-after0"
	echo "flags $(python3 /var/tmp/mmio-dump.py 10006000 84c 850 640 b8 | cut -d= -f2 | tr "\n" " ") wake_irq=$(cat /sys/power/pm_wakeup_irq 2>/dev/null) s2idle usage after: $(s2u)" >> $out
	sleep 300
	rd "$1-after"
}

: > $out
echo "== $(uname -r) secs=$secs phases=$phases start $(date) usb=$(cat /sys/class/usb_role/*/role)" >> $out
for ph in $phases; do phase $ph; done
echo "done $(date)" >> $out
