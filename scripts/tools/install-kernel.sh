#!/usr/bin/env bash
# Install a built kernel as the daily kernel on slot b.
#
#   install-kernel.sh <name> [--image-only]
#
# <name> is a kbuild output in the Docker volume (/work/out/<name>, with
# Image, release and dc1-padded.dtb; see docs/dev-loop.md "Loop"). The
# install image is the proven boot_a template with the kernel, the padded
# DTB, the live-framebuffer stub and the relocated-ramoops command line
# swapped in. It is kept as device-data/backups/boot_b-<name>.img and written
# with reinstall-slot-b.sh, which boots it and marks slot b successful only
# if the release came up with a live panel. The kernel's modules must already
# be on the tablet (a boot-trials.sh test boot installs them).
#
# STUB=/work/out/<stub>.bin overrides the live-framebuffer stub (default
# dtbswap-livefb-sw.bin; dtbswap-livefb-sw-clk.bin drops clk_ignore_unused).
#
# --image-only builds the image and the backup copy without touching the
# tablet.
set -euo pipefail
here="$(cd "$(dirname "$0")/../.." && pwd)"
name=$1 only=${2:-}
cmdline="opensol-lk-eats-this ramoops.mem_address=0x9f670000 ramoops.mem_size=0x100000 ramoops.console_size=0x80000 ramoops.record_size=0x40000 ramoops.pmsg_size=0x10000 ramoops.ftrace_size=0x1000"
cd "$here"
mkdir -p out/trials
mkdir -p "out/$name-install"
docker run --rm -v opensol-work:/work -v "$here:/opensol" -w /opensol opensol-env:latest bash -c "
    set -e
    test -f /work/out/$name/dc1-padded.dtb || bash /opensol/scripts/in-container/pad-dtb.sh \
        /work/out/$name/dtbs/mt8781-daylight-dc1.dtb /work/out/$name/dc1-padded.dtb
    python3 -I scripts/bootimg.py swap device-data/backups/boot_a.img out/$name-install/boot.img \
        --kernel /work/out/$name/Image --dtb /work/out/$name/dc1-padded.dtb \
        --stub ${STUB:-/work/out/dtbswap-livefb-sw.bin} --cmdline '$cmdline'
    cat /work/out/$name/release > out/$name-install/release
" | tail -1
cp "out/$name-install/boot.img" "device-data/backups/boot_b-$name.img"
rel=$(cat "out/$name-install/release")
echo "image: device-data/backups/boot_b-$name.img ($rel)"
[ "$only" = --image-only ] && exit 0
"$here/scripts/tools/reinstall-slot-b.sh" "device-data/backups/boot_b-$name.img" "$rel" \
    | tee "out/trials/install-$name.log" | grep -E "running|TE/2s|slot b:" | tail -3
