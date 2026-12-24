#!/usr/bin/env bash
# Prepare a DTB for the dtbswap stub (same constraints as dc-1-pmos
# boot/dtbswap/pack.sh): the stub can only overwrite existing properties, so
# pre-size /chosen/bootargs and add 4-byte initrd placeholders.
#   pad-dtb.sh <in.dtb> <out.dtb>
set -euo pipefail
cp "$1" "$2"
fdtput -t s "$2" /chosen bootargs "$(printf '%1023s' '')"
fdtput -t x "$2" /chosen linux,initrd-start 0
fdtput -t x "$2" /chosen linux,initrd-end 0
fdtget "$2" /memory@40000000 reg >/dev/null
echo "padded $2 ($(stat -c %s "$2") bytes)"
