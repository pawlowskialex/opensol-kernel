#!/usr/bin/env bash
# DEVELOPMENT ONLY (in the container): build the decoder module from the
# current series 23 generator as a renamed, hot-swappable copy, so that the
# backend can be tested on a running kernel without a reboot.
#
#   vdec-mod.sh N [BUILD]     -> /work/mod/vcN/mtk-vcodec-decN.ko
#
# BUILD is the kernel build directory of the running kernel (default
# opensol113, the installed one; the dev-regions shim is applied only for
# opensol93, whose DT lacks the decoder's new regions). The copy
# is the module "mtk-vcodec-decN" with platform driver name
# "mtk-vcodec-decN" and its three exported symbols renamed, so it loads next
# to the original. CONFIG_MODULE_UNLOAD is off, so every load needs a
# new N. On the tablet (scripts/tools/vdec/vdec-swap.sh does this):
#   echo 16025000.video-codec > /sys/bus/platform/drivers/<current>/unbind
#   insmod mtk-vcodec-decN.ko
# Only the decoder module is rebuilt; mtk-vcodec-common/-dbgfs stay loaded.
set -euo pipefail
. /opensol/scripts/versions.env
n=$1
build=/work/build/${2:-opensol113}
wt=/work/wt/vdecgen
out=/work/mod/vc$n
v=drivers/media/platform/mediatek/vcodec

[ -d "$wt" ] || git -C /work/linux worktree add -q --detach "$wt" $MAINLINE_TAG
cd "$wt"
git checkout -q -f --detach $MAINLINE_TAG
git clean -qfd
python3 /opensol/patches/make-vdec-v1.py >/dev/null
# development only, for opensol93 (DT without the new regions, common module
# from before the series' HEVC register index): map the blocks the DT lacks.
# A kernel built with the full series must NOT get this: the enum change
# shifts the decoder device struct the installed common module uses.
if [ "${2:-opensol113}" = opensol93 ]; then
    python3 /opensol/patches/debug/vdec-dbg/dev-regions.py
fi

rm -rf "$out"
mkdir -p "$out/vcodec"
cp -r "$v/decoder" "$v/common" "$out/vcodec/"
# the decoder includes ../../vpu and ../../scp headers
ln -s "$wt/drivers/media/platform/mediatek/vpu" "$out/vpu"
d=$out/vcodec/decoder
sed -i "s/#define MTK_VCODEC_DEC_NAME\t\"mtk-vcodec-dec\"/#define MTK_VCODEC_DEC_NAME\t\"mtk-vcodec-dec$n\"/" \
    "$d/mtk_vcodec_dec_drv.h"
grep -q "\"mtk-vcodec-dec$n\"" "$d/mtk_vcodec_dec_drv.h"
{
    sed -e "s/^obj-\$(CONFIG_VIDEO_MEDIATEK_VCODEC) += mtk-vcodec-dec.o \\\\/obj-m += mtk-vcodec-dec$n.o/" \
        -e '/^[[:space:]]*mtk-vcodec-dec-hw.o$/d' \
        -e "s/^mtk-vcodec-dec-y :=/mtk-vcodec-dec$n-y :=/" \
        -e '/^mtk-vcodec-dec-hw-y/d' "$d/Makefile"
    for s in mtk_vcodec_init_dec_clk mtk_vcodec_dec_enable_hardware mtk_vcodec_dec_disable_hardware; do
        echo "ccflags-y += -D$s=${s}_$n"
    done
} > "$d/Makefile.new"
mv "$d/Makefile.new" "$d/Makefile"
make -s -C /work/wt/dts O="$build" ARCH=arm64 LLVM=1 -j"${JOBS:-8}" M="$d" modules
cp "$d/mtk-vcodec-dec$n.ko" "$out/"
modinfo -F vermagic "$out/mtk-vcodec-dec$n.ko"
echo "$out/mtk-vcodec-dec$n.ko"
