#!/bin/sh
# opensol: does the MT7902 deep-sleep when "KeepFullPwr 0" is sent another
# way? Debug kernel opensol80 (patches/debug/mt7902-cc + mt7902-dslp). For each
# mode (0 upstream CE, 1 CE with data_size, 2 UNI CHIP_CONFIG): set it, resend
# the deep-sleep setting through debugfs, settle 120 s, sample 240 s (blanked).
out=/var/tmp/opensol-ccmode.log; pc=/sys/module/mt76_connac_lib/parameters; pd=/sys/module/mt7921s/parameters
pl=/sys/module/mt7921_common/parameters
g=/sys/class/power_supply/bq78z100-0; pi=/sys/module/bq27xxx_battery/parameters/poll_interval
psm() { runuser -u user -- env XDG_RUNTIME_DIR=/run/user/10000 DBUS_SESSION_BUS_ADDRESS=unix:path=/run/user/10000/bus \
    gdbus call --session --dest org.gnome.Mutter.DisplayConfig --object-path /org/gnome/Mutter/DisplayConfig \
    --method org.freedesktop.DBus.Properties.Set org.gnome.Mutter.DisplayConfig PowerSaveMode "<int32 $1>" >/dev/null 2>&1; }
cnt() { echo "own=$(cat $pd/dbg_own) dslp=$(cat $pd/dbg_dslp) rdy_max=$(cat $pd/dbg_rdy_max_us) rdy=$(cat $pd/dbg_rdy_us) lp_sleepy=$(cat $pl/dbg_lp_sleepy) lp_awake=$(cat $pl/dbg_lp_awake) cc_sent=$(cat $pc/dbg_cc_sent)"; }
samp() { n=0; s=0; while [ $n -lt 24 ]; do v=$(cat $pi); echo $v > $pi; sleep 10; s=$((s + $(cat $g/current_now))); n=$((n + 1)); done; echo "$1: avg_uA=$((s / n)) $(cnt)" >> $out; }
ds=$(ls -d /sys/kernel/debug/ieee80211/phy*/mt76)
: > $out
echo "== $(uname -r) $(date)" >> $out
psm 3; sleep 30
for m in 0 1 2; do
	echo $m > $pc/dbg_cc_mode
	n0=$(dmesg | wc -l)
	echo 0 > $ds/deep-sleep; sleep 1; echo 1 > $ds/deep-sleep
	echo "mode $m set $(date +%T): $(cnt)" >> $out
	dmesg | tail -n +$n0 | grep -i "opensol: chip\|timeout\|fail" | tail -4 >> $out
	sleep 120
	samp "mode $m"
done
echo 0 > $pc/dbg_cc_mode; echo 0 > $ds/deep-sleep; sleep 1; echo 1 > $ds/deep-sleep
nmcli -t -f DEVICE,STATE dev | head -1 >> $out
echo done >> $out
