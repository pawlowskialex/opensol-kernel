#!/usr/bin/env bash
# Regenerate the opensol U-Boot branch and build it (inside opensol-env).
#
#   uboot-build.sh KERNEL_BUILD_DIR [KERNEL_SRC]
#       KERNEL_SRC defaults to /work/wt/series (its source: binding
#       headers and the clock tables for clk-mt6789.c)
#
# The control devicetree is the kernel build's preprocessed DC-1 source, so
# U-Boot and the kernel it boots describe the board the same way.
# Branch: opensol/dc1 in /work/u-boot (worktree /work/wt/uboot).
# Output: /work/out/uboot/{u-boot.bin,u-boot,System.map,.config,branch}.
set -euo pipefail
kbuild=${1:?kernel build directory}
ksrc=${2:-/work/wt/series}
dts=$kbuild/arch/arm64/boot/dts/mediatek/.mt8781-daylight-dc1.dtb.dts.tmp
base=$(cat /opensol/uboot/BASE)
src=/work/u-boot wt=/work/wt/uboot build=/work/build/uboot out=/work/out/uboot
[ -f "$dts" ] || { echo "no preprocessed DTS at $dts" >&2; exit 1; }
# A failed run must not leave the previous U-Boot behind for packing.
rm -f $out/u-boot.bin

git -C $src rev-parse -q --verify "$base^{commit}" >/dev/null || git -C $src fetch -q --tags origin
if [ -d $wt ]; then git -C $wt checkout -q --detach && git -C $wt reset -q --hard && git -C $wt clean -qfdx; fi
[ -d $wt ] || git -C $src worktree add -q --detach $wt "$base"
git -C $wt checkout -q --detach "$base"
# Fixed, so everyone gets the same commit IDs.
export GIT_AUTHOR_DATE="2026-12-24T12:00:00Z" GIT_COMMITTER_DATE="2026-12-24T12:00:00Z"
python3 /opensol/uboot/make-uboot.py $wt "$dts" "$ksrc"
git -C $src branch -f opensol/dc1 "$(git -C $wt rev-parse HEAD)"

mkdir -p $build $out
make -C $wt O=$build -s daylight_dc1_defconfig
# Debug builds: EXTRA_CONFIG="CONFIG_FOO=y CONFIG_BAR=0x10" (not committed
# to the defconfig).
if [ -n "${EXTRA_CONFIG:-}" ]; then
    for c in $EXTRA_CONFIG; do echo "$c" >> $build/.config; done
    make -C $wt O=$build -s olddefconfig
fi
rm -f $build/u-boot.bin
make -C $wt O=$build -s -j"$(nproc)"
[ -f $build/u-boot.bin ] || { echo "build failed" >&2; exit 1; }
cp $build/u-boot.bin $build/u-boot $build/System.map $build/.config $out/
git -C $wt log --oneline "$base"..HEAD > $out/branch
ls -l $out/u-boot.bin
