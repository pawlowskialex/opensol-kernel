#!/bin/sh
# Discharge the tablet with synthetic load down to a target capacity (e.g.
# before a charging test). Run as root under systemd-run on the tablet,
# unplugged:
#   scripts/dc1 'sudo systemd-run --unit=opensol-discharge sh /var/tmp/discharge-load.sh [target%] [max_hours]'
# Load: a busy loop per CPU, three offscreen GPU loops (gpu-frame.py, as the
# desktop user), both front lights at full, the panel kept on (Mutter
# PowerSaveMode 0, screensaver off, every minute). ≈5.5 W measured with the
# first three on a charger (2026-11-23), so 100 → 25 % takes about 4 h.
# Stops at the target capacity, at a pack temperature of 45 °C, after
# max_hours, or when /var/tmp/discharge.STOP exists; then ends the loads and
# restores the front lights (brightness and bl_power) as found. A charger
# plugged in meanwhile only pauses the target check (logged).
# Log: /var/tmp/discharge-<date>.tsv every 30 s; events in the unit's journal.
set -u
target=${1:-25} maxh=${2:-6}
B=/sys/class/power_supply/bq78z100-0 C=/sys/class/power_supply/mt6375-charger
A=/sys/class/backlight/frontlight-amber W=/sys/class/backlight/frontlight-white
GPU=/var/tmp/gpu-frame.py
out=/var/tmp/discharge-$(date +%Y%m%d-%H%M).tsv
a0=$(cat $A/brightness) w0=$(cat $W/brightness) ap=$(cat $A/bl_power) wp=$(cat $W/bl_power)
ses() { runuser -u user -- env XDG_RUNTIME_DIR=/run/user/10000 \
    DBUS_SESSION_BUS_ADDRESS=unix:path=/run/user/10000/bus "$@" >/dev/null 2>&1; }
wake() {
    ses gdbus call --session --dest org.gnome.ScreenSaver --object-path /org/gnome/ScreenSaver \
        --method org.gnome.ScreenSaver.SetActive false
    ses gdbus call --session --dest org.gnome.Mutter.DisplayConfig --object-path /org/gnome/Mutter/DisplayConfig \
        --method org.freedesktop.DBus.Properties.Set org.gnome.Mutter.DisplayConfig PowerSaveMode "<int32 0>"
}
lights() { echo "$3" > $A/bl_power; echo "$4" > $W/bl_power; echo "$1" > $A/brightness; echo "$2" > $W/brightness; }
pids=""
stop() {
    # shellcheck disable=SC2086
    [ -n "$pids" ] && kill $pids 2>/dev/null
    pkill -f "$GPU" 2>/dev/null
    lights "$a0" "$w0" "$ap" "$wp"
    echo "loads stopped, front lights restored ($a0/$w0, bl_power $ap/$wp): $out"
}
trap stop EXIT
trap 'exit 1' INT TERM

[ "$(cat $C/online)" = 1 ] && echo "note: a charger is attached; the target check waits for it to go"
for _ in $(seq "$(nproc)"); do sh -c 'while :; do :; done' & pids="$pids $!"; done
for _ in 1 2 3; do runuser -u user -- python3 -I "$GPU" 100000000 0 32 >/dev/null 2>&1 & pids="$pids $!"; done
wake
sleep 3
lights 4095 4095 0 0
printf 'time\tcap\tv_mV\ti_mA\tt_pack_C\tcharger\tcpu_l0_C\tbig_MHz\tgpu_MHz\n' > "$out"
echo "load on, target ${target} %, max ${maxh} h, log $out"
end=$(( $(date +%s) + maxh * 3600 )) n=0
while :; do
    cap=$(cat $B/capacity) tp=$(cat $B/temp) on=$(cat $C/online)
    printf '%s\t%s\t%s\t%s\t%s\t%s\t%s\t%s\t%s\n' "$(date +%H:%M:%S)" "$cap" \
        $(( $(cat $B/voltage_now) / 1000 )) $(( $(cat $B/current_now) / 1000 )) \
        "$(awk -v t="$tp" 'BEGIN { printf "%.1f", t / 10 }')" "$on" \
        $(( $(cat /sys/class/thermal/thermal_zone0/temp) / 1000 )) \
        $(( $(cat /sys/devices/system/cpu/cpu7/cpufreq/scaling_cur_freq) / 1000 )) \
        "$(( $(cat /sys/class/devfreq/*.gpu/cur_freq 2>/dev/null || echo 0) / 1000000 ))" >> "$out"
    [ -e /var/tmp/discharge.STOP ] && { echo "stop file"; break; }
    [ "$(date +%s)" -ge "$end" ] && { echo "max time"; break; }
    [ "$tp" -ge 450 ] && { echo "pack at $tp (0.1 °C): stopping"; break; }
    [ "$on" = 0 ] && [ "$cap" -le "$target" ] && { echo "reached $cap %"; break; }
    # GNOME re-blanks after its idle delay; unblanking restores its own
    # brightness for the white light (dc-1-pmos's backlight helper)
    n=$((n + 1)); [ $((n % 2)) = 0 ] && { wake; lights 4095 4095 0 0; }
    sleep 30
done
