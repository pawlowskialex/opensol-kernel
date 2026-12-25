#!/usr/bin/env bash
# Export the M2 series to /work/out/patches/<dir>/ after m2-integration.sh.
# Series 16 is DT only (no opensol/16-* branch).
# Kernel commits come from opensol/NN-* (based on MAINLINE_TAG; 12 is based on 02);
# DT commits come from opensol/m2-integration (they apply on top of 05) and
# are numbered after the kernel commits of their series. DT commits are
# assigned to a series by subject (table below), so adding one only needs a
# line here. Subjects are un-numbered ([PATCH]) until a series is prepared
# for sending with b4. Series 12 (display) is split per subsystem by
# split-display.py.
set -euo pipefail
. /opensol/scripts/versions.env
cd /work/wt/dts
I=opensol/m2-integration
out=/work/out/patches
rm -rf "$out" && mkdir -p "$out"

# DT commit subject (after "arm64: dts: mediatek: ") -> series directory
declare -A series_of=(
    ["mt6789: Add power domains"]=04-mt6789-pmdomain
    ["mt6789: Add GPU"]=13-mt6789-gpu
    ["mt8781-daylight-dc1: Enable the GPU"]=13-mt6789-gpu
    ["mt6789: Add I2C controllers"]=07-dc1-input
    ["mt8781-daylight-dc1: Add touchscreen, pen and accelerometer"]=07-dc1-input
    ["mt8781-daylight-dc1: Add front lights"]=09-rt4539
    ["mt6789: Add the display SMI and IOMMU"]=11-mt6789-iommu
    ["mt6789: Add display power domain, mmsys and DSI"]=12-mt6789-display
    ["mt8781-daylight-dc1: Describe the display panel"]=12-mt6789-display
    ["mt8781-daylight-dc1: Keep the boot display powered"]=12-mt6789-display
    ["mt6789: Add the display pipeline"]=12-mt6789-display
    ["mt8781-daylight-dc1: Enable the display"]=12-mt6789-display
    ["mt8781-daylight-dc1: Keep the boot splash mapped"]=12-mt6789-display
    ["mt6789: Add CPU frequency scaling"]=10-mt6789-thermal
    ["mt8781-daylight-dc1: Add the lid switch and board RTC"]=07-dc1-input
    ["mt6789: Add the audio front end"]=17-mt6789-audio
    ["mt8781-daylight-dc1: Enable audio"]=17-mt6789-audio
    ["mt6789: Add LVTS thermal sensors and zones"]=10-mt6789-thermal
    ["mt8781-daylight-dc1: Describe the CPU supplies"]=10-mt6789-thermal
    ["mt8781-daylight-dc1: Add the battery fuel gauge"]=16-dc1-battery
    ["mt8781-daylight-dc1: Supply the GPU power domains"]=04-mt6789-pmdomain
    ["mt8781-daylight-dc1: Add the MT6375 charger"]=15-mt6375-charger
    ["mt8781-daylight-dc1: Add the secondary charger"]=15-mt6375-charger
    ["mt8781-daylight-dc1: Charge with both chargers"]=15-mt6375-charger
    ["mt6789: Add the USB controller"]=14-mt6789-usb
    ["mt8781-daylight-dc1: Enable USB"]=14-mt6789-usb
    ["mt6789: Add CPU idle states"]=19-mt6789-suspend
    ["mt8781-daylight-dc1: Add the suspend-to-idle state"]=19-mt6789-suspend
    ["mt8781-daylight-dc1: Add the ambient light sensor"]=18-mn29005
    ["mt8781-daylight-dc1: Power the Wi-Fi card off in suspend"]=22-mmc-reprobe
    ["mt6789: Add the video decoder"]=23-mt6789-vdec
)
declare -A base_of=( [12-mt6789-display]=opensol/02-mt6789-clk [21-mt6789-disp-pm]=opensol/12-mt6789-display
                     [26-mt6789-vrr]=opensol/21-mt6789-disp-pm
                     [28-dc1-mono-panel]=opensol/26-mt6789-vrr )

# DT commits after 05's last commit (subject "...: Add Daylight DC-1")
dc1=$(git log --format=%H --grep='^arm64: dts: mediatek: Add Daylight DC-1$' -1 "$I")
mapfile -t dt < <(git rev-list --reverse "$dc1..$I" -- arch/arm64/boot/dts)

for s in 04-mt6789-pmdomain 07-dc1-input 08-mc3416 09-rt4539 10-mt6789-thermal 11-mt6789-iommu 13-mt6789-gpu 14-mt6789-usb 15-mt6375-charger 16-dc1-battery 17-mt6789-audio 18-mn29005 19-mt6789-suspend 20-mt76-wifi 21-mt6789-disp-pm 22-mmc-reprobe 23-mt6789-vdec 24-mt6358-auxadc 25-mtk-ufs 26-mt6789-vrr 27-mtk-pmic-keys 28-dc1-mono-panel 29-rt9471-reset; do
    b=opensol/$s base=${base_of[$s]:-$MAINLINE_TAG} n=0
    if git rev-parse -q --verify "$b" >/dev/null; then  # DT-only series have no branch
        n=$(git rev-list --count "$base..$b")
        git format-patch -q -N --base=$MAINLINE_TAG -o "$out/$s" "$base..$b"
    fi
    for c in "${dt[@]}"; do
        subj=$(git log -1 --format=%s "$c"); subj=${subj#arm64: dts: mediatek: }
        [ "${series_of[$subj]:-}" = "$s" ] || continue
        n=$((n + 1))
        git format-patch -q -N --start-number "$n" -o "$out/$s" -1 "$c"
    done
    echo "$s: $(ls "$out/$s" | wc -l) patches"
done
for c in "${dt[@]}"; do
    subj=$(git log -1 --format=%s "$c"); subj=${subj#arm64: dts: mediatek: }
    [ -n "${series_of[$subj]:-}" ] || echo "WARNING: DT commit not assigned to a series: $subj" >&2
done

# Series 12 is exported as per-subsystem series (12a..12f).
python3 /opensol/scripts/in-container/split-display.py
