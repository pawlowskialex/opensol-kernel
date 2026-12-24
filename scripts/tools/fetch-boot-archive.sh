#!/usr/bin/env bash
# Copy the newest (or the named) boot archive from the DC-1 and decode it.
#
#   fetch-boot-archive.sh <dest-dir> [archive-name]
#
# Archives are written on the tablet by opensol-pstore-archive at every boot
# (docs/tracing.md). Produces in <dest-dir>: the raw archive, plus
#   prev-console.txt    console of the previous boot from the relocated
#                       ramoops (debug-met@9f670000), if present
#   prev-dmesg.txt      its panic/oops dump record, if any
#   reset.txt           the boot-chain lines that say why this boot started
set -euo pipefail
here="$(cd "$(dirname "$0")/../.." && pwd)"
dest=$1 name=${2:-}
dc1() { "$here/scripts/dc1" "$@"; }
[ -n "$name" ] || name=$(dc1 'sudo ls -1 /var/lib/opensol/boots | tail -n 1')
mkdir -p "$dest"
dc1 "sudo tar -C /var/lib/opensol/boots -cf - '$name'" | tar -C "$dest" -xf -
a="$dest/$name"
if [ -f "$a/opensol-ramoops.bin" ]; then
    # Layout: 1 MiB (boot-trials default) or 2 MiB with a 256 KiB
    # function-trace zone (console header at 0x130000).
    lay="--mem-size 0x100000"
    if python3 -c 'import sys; d=open(sys.argv[1],"rb").read(); sys.exit(d[0x130000:0x130004]!=b"DBGC")' "$a/opensol-ramoops.bin"; then
        lay="--mem-size 0x200000 --ftrace 0x40000"
    fi
    dec() { python3 "$here/scripts/tools/ramoops-decode.py" "$a/opensol-ramoops.bin" $lay "$@"; }
    dec --info > "$dest/prev-zones.txt"
    dec --zone console > "$dest/prev-console.txt" 2>/dev/null || true
    dec --zone dmesg > "$dest/prev-dmesg.txt" 2>/dev/null || true
    # Function trace, symbolised if the kernel's System.map is known
    # (FETCH_SYSTEM_MAP=out/<name>/System.map).
    if [ "${lay#*ftrace}" != "$lay" ]; then
        dec --zone ftrace ${FETCH_SYSTEM_MAP:+--system-map "$FETCH_SYSTEM_MAP"} \
            > "$dest/prev-ftrace.txt" 2>/dev/null || true
    fi
fi
grep -a -E 'Current boot|retry =|BOOT_REASON|WDT reboot|wdt_status|exp_type|LASTPC|full pmic reset|is abnormal|boot failure' \
    "$a/logstore.txt" > "$dest/reset.txt" || true
echo "$a"
