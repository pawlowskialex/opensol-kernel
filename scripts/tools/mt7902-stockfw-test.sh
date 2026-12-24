#!/bin/sh
# opensol: try another MT7902 Wi-Fi firmware build with mt76, then restore.
# Usage: mt7902-stockfw-test.sh [PREFIX]  (files PREFIX-WIFI_RAM_CODE_MT7902_1.bin and
# PREFIX-WIFI_MT7902_patch_mcu_1_1_hdr.bin; default /var/tmp/stock). Deep-sleep
# counters (dbg_*) exist only on the opensol75 debug kernel.
pre=${1:-/var/tmp/stock}
out=/var/tmp/opensol-stockfw.log; msdc=/sys/bus/platform/drivers/mtk-msdc
u=/lib/firmware/updates/mediatek; p=/sys/module/mt7921s/parameters
rebind() { echo 11240000.mmc > $msdc/unbind; sleep 3; echo 11240000.mmc > $msdc/bind; }
waitwifi() { i=0; while [ $i -lt 24 ]; do nmcli -t -f DEVICE,STATE dev | grep -q '^wlan0:connected' && return 0; sleep 5; i=$((i+1)); done; return 1; }
restore() {
	rm -f $u/WIFI_RAM_CODE_MT7902_1.bin $u/WIFI_MT7902_patch_mcu_1_1_hdr.bin
	rebind
	if waitwifi; then echo "restored $(date +%T)" >> $out; else echo "wifi not back, reboot" >> $out; sync; systemctl reboot; fi
}
trap restore EXIT
trap 'exit 1' INT TERM
: > $out
mkdir -p $u
cp $pre-WIFI_RAM_CODE_MT7902_1.bin $u/WIFI_RAM_CODE_MT7902_1.bin
cp $pre-WIFI_MT7902_patch_mcu_1_1_hdr.bin $u/WIFI_MT7902_patch_mcu_1_1_hdr.bin
n0=$(dmesg | wc -l)
rebind
if waitwifi; then echo "$pre: wifi up $(date +%T)" >> $out; else echo "$pre: wifi NOT up" >> $out; fi
dmesg | tail -n +$n0 | grep -i "mt7921s\|firmware" | head -12 >> $out
grep -H "" $p/dbg_* >> $out 2>/dev/null
sleep 180
echo "after 180 s:" >> $out
grep -H "" $p/dbg_* >> $out 2>/dev/null
ping -c 5 -W 2 192.168.1.1 | tail -2 >> $out
python3 /var/tmp/nl80211-ps.py wlan0 >> $out 2>&1
