#!/bin/sh
# opensol: what would powering the MT7902 off across s2idle cost? Each cycle:
# unbind the SDIO host (wlan-3v3 off), s2idle $1 s (RTC), rebind, time until
# wlan0 is connected and the gateway answers. Userspace emulation of a kernel
# "power off in suspend" mode; reboots if Wi-Fi never returns.
secs=${1:-60}; cycles=${2:-3}; mode=${3:-off}   # mode keep = chip stays powered (today)
out=/var/tmp/opensol-poweroff.log; msdc=/sys/bus/platform/drivers/mtk-msdc
gw=$(ip route | awk '/^default/ {print $3; exit}')
now() { awk '{print $1}' /proc/uptime; }
: >> $out
echo "== $(uname -r) $(date) secs=$secs cycles=$cycles mode=$mode gw=$gw" >> $out
i=1
while [ $i -le $cycles ]; do
	[ $mode = off ] && echo 11240000.mmc > $msdc/unbind
	rtcwake -d rtc0 -m mem -s $secs > /dev/null 2>&1
	t0=$(now)
	[ $mode = off ] && echo 11240000.mmc > $msdc/bind
	tc=""; tp=""; j=0
	while [ $j -lt 120 ]; do
		[ -z "$tc" ] && nmcli -t -f DEVICE,STATE dev | grep -q '^wlan0:connected' && tc=$(now)
		[ -n "$tc" ] && ping -c 1 -W 1 $gw > /dev/null 2>&1 && { tp=$(now); break; }
		sleep 0.25; j=$((j + 1))
	done
	echo "cycle $i: connected after $(awk -v a=$t0 -v b=${tc:-0} 'BEGIN{print (b?b-a:-1)}') s, gateway after $(awk -v a=$t0 -v b=${tp:-0} 'BEGIN{print (b?b-a:-1)}') s" >> $out
	[ -z "$tp" ] && { echo "wifi not back, reboot" >> $out; sync; systemctl reboot; exit 1; }
	sleep 20
	i=$((i + 1))
done
dmesg | grep -i -E "mt7921s|btmtksdio" | grep -i -E "fail|error|timeout" | tail -5 >> $out
echo "done $(date)" >> $out
