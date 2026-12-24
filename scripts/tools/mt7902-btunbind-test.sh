#!/bin/sh
# opensol: MT7902 with only the Bluetooth driver unbound (Wi-Fi up): deep sleep?
out=/var/tmp/opensol-btunbind.log; pd=/sys/module/mt7921s/parameters; pl=/sys/module/mt7921_common/parameters
g=/sys/class/power_supply/bq78z100-0; pi=/sys/module/bq27xxx_battery/parameters/poll_interval
cnt() { echo "own=$(cat $pd/dbg_own) dslp=$(cat $pd/dbg_dslp) rdy_max=$(cat $pd/dbg_rdy_max_us) lp_sleepy=$(cat $pl/dbg_lp_sleepy)"; }
samp() { n=0; s=0; while [ $n -lt 24 ]; do v=$(cat $pi); echo $v > $pi; sleep 10; s=$((s + $(cat $g/current_now))); n=$((n + 1)); done; echo "$1: avg_uA=$((s / n)) $(cnt)" >> $out; }
trap 'echo mmc0:0001:2 > /sys/bus/sdio/drivers/btmtksdio/bind 2>/dev/null; echo "rebound $(date +%T)" >> $out' EXIT
: > $out
echo "== $(uname -r) $(date) bt=$(cat /sys/class/bluetooth/hci0/power/runtime_status 2>/dev/null)" >> $out
samp base
echo mmc0:0001:2 > /sys/bus/sdio/drivers/btmtksdio/unbind
echo "bt unbound $(date +%T) $(cnt)" >> $out
sleep 60
samp bt-unbound
echo done >> $out
