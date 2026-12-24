#!/bin/sh
# Log a charge on the tablet (dual charging step 1: the 2 A heat check,
# docs/dev-loop.md). Read-only: it writes nothing to the
# hardware. Copy to /var/tmp and run as root under systemd-run, so it
# survives SSH logouts:
#   scripts/dc1 'sudo systemd-run --unit=opensol-chargelog sh /var/tmp/charge-log.sh [secs] [max_hours]'
# Output: /var/tmp/chargelog-<date>.tsv (one line per interval) and journal
# warnings (`journalctl -u opensol-chargelog`) when the pack reaches 45 °C,
# the charger die 100 °C, or GPIO151 (RT9471 CE#) is not high. Stops by
# itself 10 min after the pack reports Full, after max_hours, or when
# /var/tmp/chargelog.STOP exists.
set -u
iv=${1:-30} maxh=${2:-10}
out=/var/tmp/chargelog-$(date +%Y%m%d-%H%M).tsv
ps=/sys/class/power_supply
g=$ps/bq78z100-0 c=$ps/mt6375-charger r=$ps/rt9471-7-0053
t=$(ls -d $ps/tcpm-source-psy-* 2>/dev/null | head -1)
adc=$(grep -l mt6375-adc /sys/bus/iio/devices/iio:device*/name | head -1 | xargs dirname)
rd() { cat "$1" 2>/dev/null || echo NA; }
# ADC channel by label, scaled to mV/mA/°C (raw * scale, + offset for temp)
adcv() {
    for l in "$adc"/in_*_label; do
        [ "$(cat "$l")" = "$1" ] || continue
        b=${l%_label}
        raw=$(rd "${b}_raw") sc=$(rd "${b}_scale") off=$(cat "${b}_offset" 2>/dev/null || echo 0)
        awk -v r="$raw" -v s="$sc" -v o="$off" 'BEGIN { if (r == "NA") print "NA"; else if (s >= 100) printf "%.1f\n", (r + o) * s / 1000; else printf "%.0f\n", r * s }'
        return
    done
    echo NA
}
zones=$(for z in /sys/class/thermal/thermal_zone*; do cat "$z/type"; done)
{
    printf 'time\tcap\tstatus\tv_pack_mV\ti_pack_mA\tt_pack_C\tchg_status\tchg_type\tchg_health\tccc_mA\ticl_mA\tpd_mV\tpd_mA'
    printf '\tvbus_mV\tibus_mA\tvbat_mV\tibat_mA\tvsys_mV\ttjc_C\trt_status\tgpio151'
    for z in $zones; do printf '\t%s' "$z"; done
    printf '\n'
} > "$out"
echo "logging to $out every ${iv}s, max ${maxh}h"
end=$(( $(date +%s) + maxh * 3600 )) full_since=
while :; do
    now=$(date +%s)
    [ -e /var/tmp/chargelog.STOP ] && { echo "stop file"; break; }
    [ "$now" -ge "$end" ] && { echo "max time"; break; }
    st=$(rd $g/status) tp=$(rd $g/temp)
    gpio=$(grep 'gpio-151 ' /sys/kernel/debug/gpio 2>/dev/null | grep -o ' out [a-z]*\| in [a-z]*' | tr -d ' ')
    tjc=$(adcv temp_jc)
    {
        printf '%s\t%s\t%s\t%s\t%s\t%s' "$(date +%H:%M:%S)" "$(rd $g/capacity)" "$st" \
            "$(( $(rd $g/voltage_now) / 1000 ))" "$(( $(rd $g/current_now) / 1000 ))" \
            "$(awk -v t="$tp" 'BEGIN { printf "%.1f", t / 10 }')"
        printf '\t%s\t%s\t%s\t%s\t%s' "$(rd $c/status)" "$(rd $c/charge_type)" "$(rd $c/health)" \
            "$(( $(rd $c/constant_charge_current) / 1000 ))" "$(( $(rd $c/input_current_limit) / 1000 ))"
        printf '\t%s\t%s' "$(( $(rd "$t/voltage_now") / 1000 ))" "$(( $(rd "$t/current_max") / 1000 ))"
        printf '\t%s\t%s\t%s\t%s\t%s\t%s' "$(adcv vbus)" "$(adcv ibus)" "$(adcv vbat)" "$(adcv ibat)" "$(adcv vsys)" "$tjc"
        printf '\t%s\t%s' "$(rd $r/status | tr ' ' _)" "${gpio:-NA}"
        for z in /sys/class/thermal/thermal_zone*; do
            printf '\t%s' "$(awk -v t="$(rd "$z/temp")" 'BEGIN { printf "%.1f", t / 1000 }')"
        done
        printf '\n'
    } >> "$out"
    [ "$tp" != NA ] && [ "$tp" -ge 450 ] && echo "WARN pack $tp (0.1 °C)"
    awk -v t="$tjc" 'BEGIN { exit !(t != "NA" && t >= 100) }' && echo "WARN charger die $tjc °C"
    [ "$gpio" = outhi ] || echo "WARN GPIO151 is '$gpio' (RT9471 CE# not held high)"
    if [ "$st" = Full ]; then
        full_since=${full_since:-$now}
        [ $((now - full_since)) -ge 600 ] && { echo "full for 10 min"; break; }
    else
        full_since=
    fi
    sleep "$iv"
done
echo "done: $out"
