#!/usr/bin/env bash
# Build the development payload FIT for a kernel and pack it with U-Boot
# (inside opensol-env, after uboot-build.sh and a kbuild of <name>).
#
#   [OUT_NAME=<dir>] uboot-payload.sh <name> [TEMPLATE_BOOT_IMG]
#
# Output in /work/out/uboot/<name>/ (or /work/out/uboot/$OUT_NAME/, to keep an
# earlier image of the same kernel): payload.itb, blob.bin (the uncompressed
# kernel slot, for QEMU), boot.img (template: device-data/backups/boot_a.img).
set -euo pipefail
name=${1:?kernel out-name}
tmpl=${2:-/opensol/device-data/backups/boot_a.img}
k=/work/out/$name out=/work/out/uboot/${OUT_NAME:-$name}
mkimage=/work/build/uboot/tools/mkimage
# Same header command line as install-kernel.sh (LK drops the first 20 bytes;
# ramoops moves to debug-met, which survives a reset).
cmdline=${CMDLINE-"opensol-lk-eats-this ramoops.mem_address=0x9f670000 ramoops.mem_size=0x100000 ramoops.console_size=0x80000 ramoops.record_size=0x40000 ramoops.pmsg_size=0x10000 ramoops.ftrace_size=0x1000"}
[ -f $k/Image ] && [ -f $k/dtbs/mt8781-daylight-dc1.dtb ] || { echo "no kernel $name" >&2; exit 1; }
mkdir -p $out
gzip -9 -n -c $k/Image > $out/Image.gz
cp $k/dtbs/mt8781-daylight-dc1.dtb $out/dc1.dtb
cp /opensol/uboot/payload.its $out/
(cd $out && $mkimage -q -f payload.its payload.itb)
cp $k/release $out/
python3 -I /opensol/scripts/bootimg.py uboot "$tmpl" $out/boot.img \
    --uboot /work/out/uboot/u-boot.bin --fit $out/payload.itb --blob-out $out/blob.bin \
    ${cmdline:+--cmdline "$cmdline"}
