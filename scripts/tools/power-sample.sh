#!/usr/bin/env bash
# Measure battery drain on the tablet, on battery (USB unplugged).
#
#   power-sample.sh <tag> [seconds-per-phase] [nowifi]   (default 120)
#
# Runs a sampler on the tablet under systemd-run (so it survives the SSH
# logout and the Wi-Fi link stays quiet while it runs): phase "on" with the
# screen as it is, then phase "blank" with GNOME's screensaver active (panel
# and front lights off). Every 2 s it logs the pack gauge's current_now (uA,
# negative = discharge) and voltage_now (uV), the backlight, and the summed
# cpuidle residency per state. The script waits for the run, fetches
# /var/tmp/opensol-power-<tag>.tsv to out/power/ and prints the mean power
# per phase. With "nowifi", a third phase "blank-nowifi" turns the Wi-Fi radio
# off (nmcli) and back on afterwards; SSH is unavailable meanwhile. Unblanks
# the screen at the end (GNOME then shows the lock
# screen).
set -euo pipefail
here="$(cd "$(dirname "$0")/../.." && pwd)"
tag=$1 secs=${2:-120} nowifi=${3:-}
dc1() { "$here/scripts/dc1" "$@"; }
mkdir -p "$here/out/power"

dc1 "sudo tee /var/tmp/opensol-power.sh >/dev/null" <<'EOF'
#!/bin/sh
# opensol power sampler (scripts/tools/power-sample.sh)
tag=$1 secs=$2 phases="on blank${3:+ blank-nowifi}" out=/var/tmp/opensol-power-$1.tsv
g=/sys/class/power_supply/bq78z100-0
bl() { for b in /sys/class/backlight/*; do printf '%s=%s/p%s ' "${b##*/}" "$(cat "$b/actual_brightness")" "$(cat "$b/bl_power")"; done; }  # p4 = off
gs() { runuser -u user -- env XDG_RUNTIME_DIR=/run/user/10000 DBUS_SESSION_BUS_ADDRESS=unix:path=/run/user/10000/bus \
    gdbus call --session --dest org.gnome.ScreenSaver --object-path /org/gnome/ScreenSaver \
    --method org.gnome.ScreenSaver.SetActive "$1" >/dev/null 2>&1; }
# DPMS through Mutter (0 on, 3 off): the screensaver's unblank is ignored
# until real input at times, PowerSaveMode always reaches the kernel.
psm() { runuser -u user -- env XDG_RUNTIME_DIR=/run/user/10000 DBUS_SESSION_BUS_ADDRESS=unix:path=/run/user/10000/bus \
    gdbus call --session --dest org.gnome.Mutter.DisplayConfig --object-path /org/gnome/Mutter/DisplayConfig \
    --method org.freedesktop.DBus.Properties.Set org.gnome.Mutter.DisplayConfig PowerSaveMode "<int32 $1>" >/dev/null 2>&1; }
idle() {  # summed residency (us) per cpuidle state index, across CPUs
    for s in 0 1 2 3; do
        t=0
        for f in /sys/devices/system/cpu/cpu*/cpuidle/state$s/time; do
            [ -e "$f" ] && t=$((t + $(cat "$f")))
        done
        printf '%s ' "$t"
    done
}
printf 'phase\tuptime\tcurrent_uA\tvoltage_uV\tbacklight\tidle_us_per_state\n' > "$out"
for phase in $phases; do
    [ "$phase" = on ] && { gs false; psm 0; sleep 10; }   # GNOME may have idle-blanked
    [ "$phase" = blank ] && { gs true; sleep 10; }
    [ "$phase" = blank-nowifi ] && { nmcli radio wifi off; sleep 5; }
    end=$(( $(cut -d. -f1 /proc/uptime) + secs ))
    while [ "$(cut -d. -f1 /proc/uptime)" -lt "$end" ]; do
        printf '%s\t%s\t%s\t%s\t%s\t%s\n' "$phase" "$(cut -d' ' -f1 /proc/uptime)" \
            "$(cat $g/current_now)" "$(cat $g/voltage_now)" \
            "$(bl)" "$(idle)" >> "$out"
        sleep 2
    done
done
[ "${3:-}" ] && { nmcli radio wifi on; sleep 15; }
gs false
echo done >> "$out.done"
EOF
dc1 "sudo chmod +x /var/tmp/opensol-power.sh; sudo rm -f /var/tmp/opensol-power-$tag.tsv /var/tmp/opensol-power-$tag.tsv.done;
     cat /sys/class/power_supply/mt6375-charger/online | grep -q 0 || echo 'WARNING: charger online (plugged in)';
     sudo systemd-run --unit=opensol-power-$tag /var/tmp/opensol-power.sh $tag $secs $nowifi >/dev/null && echo started"
nph=2; [ -n "$nowifi" ] && nph=3
sleep $(( nph * secs + 40 ))
until dc1 "test -e /var/tmp/opensol-power-$tag.tsv.done" 2>/dev/null; do sleep 10; done
dc1 "cat /var/tmp/opensol-power-$tag.tsv" > "$here/out/power/$tag.tsv"
python3 - "$here/out/power/$tag.tsv" <<'P'
import sys, collections
rows = [l.rstrip("\n").split("\t") for l in open(sys.argv[1])][1:]
by = collections.defaultdict(list)
for r in rows:
    by[r[0]].append(r)
for ph, rs in by.items():
    rs = rs[len(rs)//2:] or rs  # the gauge filters heavily: use the settled second half
    p = [int(r[2]) * int(r[3]) / 1e12 for r in rs]  # W, negative = discharge
    i = [int(r[2]) / 1000 for r in rs]
    print(f"{ph:6s} n={len(rs):3d} current {sum(i)/len(i):8.1f} mA  power {sum(p)/len(p):7.3f} W  backlight {rs[-1][4]}")
P
