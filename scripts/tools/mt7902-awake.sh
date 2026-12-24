#!/bin/sh
# opensol: MT7902 awake-current split (blanked): baseline, function drivers
# unbound (chip powered), SDIO host unbound (chip off). Gauge current_now
# (AverageCurrent) sampled every 10 s for 240 s after 120 s settling.
out=/var/tmp/opensol-mt7902-awake.log
g=/sys/class/power_supply/bq78z100-0; p=/sys/module/bq27xxx_battery/parameters/poll_interval
msdc=/sys/bus/platform/drivers/mtk-msdc
samp() {
	sleep 120; n=0; s=0
	while [ $n -lt 24 ]; do v=$(cat $p); echo $v > $p; sleep 10; c=$(cat $g/current_now); s=$((s + c)); n=$((n + 1)); done
	echo "$1 avg_uA=$((s / n)) $(date +%T)" >> $out
}
restore() {
	[ -e $msdc/11240000.mmc ] || echo 11240000.mmc > $msdc/bind
	sleep 5
	[ -e /sys/bus/sdio/drivers/mt7921s/mmc0:0001:1 ] || echo mmc0:0001:1 > /sys/bus/sdio/drivers/mt7921s/bind
	[ -e /sys/bus/sdio/drivers/btmtksdio/mmc0:0001:2 ] || echo mmc0:0001:2 > /sys/bus/sdio/drivers/btmtksdio/bind
	i=0; while [ $i -lt 24 ]; do nmcli -t -f DEVICE,STATE dev | grep -q '^wlan0:connected' && break; sleep 5; i=$((i + 1)); done
	nmcli -t -f DEVICE,STATE dev | grep -q '^wlan0:connected' && echo "restored $(date +%T)" >> $out || { echo "wifi not back, reboot" >> $out; sync; systemctl reboot; }
}
trap restore EXIT
trap 'exit 1' INT TERM
: > $out
echo "== $(uname -r) $(date)" >> $out
samp base
echo mmc0:0001:2 > /sys/bus/sdio/drivers/btmtksdio/unbind
echo mmc0:0001:1 > /sys/bus/sdio/drivers/mt7921s/unbind
samp funcs-unbound
echo 11240000.mmc > $msdc/unbind
samp host-unbound
restore; trap - EXIT
sleep 60
samp base2
