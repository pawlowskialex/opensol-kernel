#!/bin/sh
# opensol: does the MT7902 deep-sleep once the MT6366's RTC_32K1V8_1 32 kHz
# output is ungated (as coreboot does on MT6358/MT6366 boards)? Needs the debug
# kernel with regmap debugfs writes + mt7921s dbg_* counters (opensol76).
# Owner approved 2026-11-16. Undo: 0x114 = 2 (TOP_CKPDN_CON1_SET bit 1), rebind.
out=/var/tmp/opensol-32k.log; r=/sys/kernel/debug/regmap/10026000.pwrap/registers
msdc=/sys/bus/platform/drivers/mtk-msdc; p=/sys/module/mt7921s/parameters
g=/sys/class/power_supply/bq78z100-0; pi=/sys/module/bq27xxx_battery/parameters/poll_interval
reg() { grep "^0112:" $r; }
cnt() { echo "own=$(cat $p/dbg_own) dslp=$(cat $p/dbg_dslp) dslp_long=$(cat $p/dbg_dslp_long) rdy_max_us=$(cat $p/dbg_rdy_max_us) last=$(printf %x $(cat $p/dbg_last))"; }
samp() {
	sleep 120; n=0; s=0
	while [ $n -lt 24 ]; do v=$(cat $pi); echo $v > $pi; sleep 10; s=$((s + $(cat $g/current_now))); n=$((n + 1)); done
	echo "$1: avg_uA=$((s / n)) $(cnt) $(reg) $(date +%T)" >> $out
}
rebind() { echo 11240000.mmc > $msdc/unbind; sleep 3; echo 11240000.mmc > $msdc/bind; }
waitwifi() { i=0; while [ $i -lt 24 ]; do nmcli -t -f DEVICE,STATE dev | grep -q '^wlan0:connected' && return 0; sleep 5; i=$((i+1)); done; return 1; }
restore() {
	echo "114 2" > $r
	echo "undo: $(reg)" >> $out
	rebind
	if waitwifi; then echo "restored $(date +%T) $(cnt)" >> $out; else echo "wifi not back, reboot" >> $out; sync; systemctl reboot; fi
}
: > $out
echo "== $(uname -r) $(date)" >> $out
samp base
trap restore EXIT
trap 'exit 1' INT TERM
echo "116 2" > $r
echo "write 116=2: $(reg)" >> $out
rebind
waitwifi && echo "wifi up $(date +%T) $(cnt)" >> $out || echo "wifi NOT up with 32k on" >> $out
dmesg | grep -i "mt7921s" | tail -5 >> $out
samp 32k-on
sleep 60
samp 32k-on-2
