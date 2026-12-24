#!/usr/bin/env bash
# Acceptance run for an INSTALLED kernel (slot marked successful): reboot N
# times and check every boot comes back on it with a live panel.
#
#   accept-trials.sh <release> <count> [--tag TAG]
#
# Results: out/trials/<tag>.tsv (default tag accept-<release>): kernel, slot
# metadata, the boot chain's wdt_status for that boot (0x2 = clean reboot,
# 0x800 = the ATF reset variant, docs/tracing.md), DRAM path (cold/warm),
# "failed to initialize panel" count, TE (GPIO83) edges in 2 s, and the boot
# path (sd-boot = U-Boot + systemd-boot from the ESP, efi = U-Boot + EFI
# stub via extlinux, u-boot-noefi = a U-Boot fallback, stub),
# the number of thermal zones and of LVTS probe errors in the kernel log.
# Stop between reboots with `touch out/trials/STOP`.
set -uo pipefail
here="$(cd "$(dirname "$0")/../.." && pwd)"
rel=$1 count=$2; shift 2; tag=accept-${rel%+}
[ "${1:-}" = --tag ] && tag=$2
dc1() { "$here/scripts/dc1" "$@"; }
log="$here/out/trials/$tag.tsv"; mkdir -p "$here/out/trials"
[ -f "$log" ] || printf 'n\tkernel\tslotinfo\twdt\tdram\tpanel_fail\tte_2s\tpath\tzones\tlvts_err\n' > "$log"
wait_ssh() { local end=$((SECONDS + 420)); while [ $SECONDS -lt $end ]; do
    r=$(dc1 'uname -r' 2>/dev/null) && { echo "$r"; return 0; }; sleep 8; done; return 1; }
for i in $(seq 1 "$count"); do
    [ -e "$here/out/trials/STOP" ] && { rm -f "$here/out/trials/STOP"; echo "stopped before $i"; exit 0; }
    dc1 'sudo systemctl reboot' >/dev/null 2>&1; sleep 35
    r=$(wait_ssh) || { echo "$i: no SSH within 7 min; needs a human"; exit 1; }
    sleep 20  # let opensol-pstore-archive save this boot's log-store
    info=$(dc1 'sudo dc1-slotctl status | tail -1 | tr -s " " | tr "\t" " "
        d=/var/lib/opensol/boots/$(ls -t /var/lib/opensol/boots | head -1)
        grep -a -m1 -o "aee exception info wdt_status: 0x[0-9a-f]*" $d/logstore.txt | sed "s/.*: //"
        grep -a -q "for cold boot" $d/logstore.txt && echo cold || echo warm
        sudo dmesg | grep -c "failed to initialize panel"
        sudo timeout 2 gpiomon -c gpiochip0 83 2>/dev/null | wc -l
        test -d /sys/firmware/efi && { grep -q "^initrd=" /proc/cmdline && echo sd-boot || echo efi; } || { test -e /sys/firmware/devicetree/base/chosen/u-boot,version && echo u-boot-noefi || echo stub; }
        ls /sys/class/thermal | grep -c thermal_zone
        sudo dmesg | grep -c -E "lvts.*(Failed to initialize|sensing devices)"' 2>/dev/null | tr '\n' '\t')
    printf '%s\t%s\t%s\n' "$i" "$r" "$info" >> "$log"
    echo "$i: $r $info"
    [ "$r" = "$rel" ] || { echo "$i: came back on $r, not $rel; stopping"; exit 1; }
done
