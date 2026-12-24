#!/usr/bin/env bash
# Read-only survey of a DC-1 running stock Sol:OS (or any Android) over adb.
# Writes NOTHING to the device. Output goes to device-data/<serial>-<date>/,
# which is git-ignored: it contains serial numbers and device identifiers.
set -euo pipefail

here="$(cd "$(dirname "$0")/.." && pwd)"
serial=$(adb get-serialno)
out="$here/device-data/${serial}-$(date +%Y%m%d-%H%M%S)"
mkdir -p "$out"

sh_() { adb shell "$@" 2>&1 || true; }
save() { local name=$1; shift; sh_ "$@" >"$out/$name"; }

save getprop.txt                getprop
save uname.txt                  uname -a
save cpuinfo.txt                cat /proc/cpuinfo
save meminfo.txt                cat /proc/meminfo
save partitions.txt             cat /proc/partitions
save by-name.txt                'ls -l /dev/block/by-name/ 2>/dev/null || ls -l /dev/block/platform/*/by-name/ /dev/block/platform/*/*/by-name/'
save cmdline.txt                cat /proc/cmdline
save bootconfig.txt             cat /proc/bootconfig
save mounts.txt                 cat /proc/mounts
save modules.txt                cat /proc/modules
save i2c-devices.txt            'for d in /sys/bus/i2c/devices/*; do printf "%s name=%s driver=%s of=%s\n" "${d##*/}" "$(cat $d/name 2>/dev/null)" "$(basename "$(readlink $d/driver 2>/dev/null)" 2>/dev/null)" "$(cat $d/of_node/compatible 2>/dev/null | tr "\0" ",")"; done'
save platform-drivers.txt       'for d in /sys/bus/platform/drivers/*; do echo "${d##*/}: $(ls $d 2>/dev/null | grep -v -e bind -e uevent -e module | tr "\n" " ")"; done'
save input-devices.txt          cat /proc/bus/input/devices
save backlight.txt              'for b in /sys/class/backlight/* /sys/class/leds/*; do echo "$b $(cat $b/brightness 2>/dev/null)/$(cat $b/max_brightness 2>/dev/null)"; done'
save power-supply.txt           'for p in /sys/class/power_supply/*; do echo "== $p"; cat $p/uevent 2>/dev/null; done'
save thermal.txt                'for t in /sys/class/thermal/thermal_zone*; do echo "${t##*/} $(cat $t/type 2>/dev/null) $(cat $t/temp 2>/dev/null)"; done'
save drm.txt                    'ls -l /sys/class/drm/ 2>&1; cat /sys/class/drm/*/modes 2>/dev/null'
save sound.txt                  'cat /proc/asound/cards /proc/asound/pcm 2>&1'
save cpufreq.txt                'for c in /sys/devices/system/cpu/cpufreq/policy*; do echo "${c##*/}: $(cat $c/scaling_available_frequencies $c/cpuinfo_min_freq $c/cpuinfo_max_freq 2>/dev/null | tr "\n" " ")"; done'
save devicetree-compatible.txt  'cat /proc/device-tree/compatible /proc/device-tree/model 2>&1 | tr "\0" "\n"'
save dmesg.txt                  dmesg

# The live device tree, if the shell user can read it (often allowed on MTK).
if adb shell 'test -r /sys/firmware/fdt' 2>/dev/null; then
    adb exec-out cat /sys/firmware/fdt >"$out/fdt.dtb" 2>/dev/null || true
fi
if adb shell 'test -d /proc/device-tree' 2>/dev/null; then
    adb shell 'cd /proc/device-tree && find . -name compatible 2>/dev/null | while read f; do printf "%s\t" "${f%/compatible}"; tr "\0" "," < "$f"; echo; done' \
        >"$out/devicetree-nodes.tsv" 2>/dev/null || true
fi

# Summary of what matters for a port.
{
    echo "serial:            $serial"
    for p in ro.product.model ro.product.device ro.product.board ro.board.platform \
             ro.build.fingerprint ro.build.version.release ro.build.version.security_patch \
             ro.boot.flash.locked ro.boot.verifiedbootstate ro.boot.vbmeta.device_state \
             ro.oem_unlock_supported sys.oem_unlock_allowed ro.boot.slot_suffix \
             ro.boot.hardware ro.vendor.mediatek.platform ro.kernel.version; do
        printf '%-36s %s\n' "$p" "$(grep "^\[$p\]" "$out/getprop.txt" | sed 's/.*: \[\(.*\)\]/\1/')"
    done
    echo "kernel:            $(cat "$out/uname.txt")"
    echo "dmesg readable:    $(grep -qiE 'permission denied|not permitted' "$out/dmesg.txt" && echo no || echo yes)"
    echo "fdt captured:      $([ -s "$out/fdt.dtb" ] && echo yes || echo no)"
    echo "dt nodes listed:   $([ -s "$out/devicetree-nodes.tsv" ] && wc -l <"$out/devicetree-nodes.tsv" || echo 0)"
} | tee "$out/SUMMARY.txt"
echo "saved to $out"
