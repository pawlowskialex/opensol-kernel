#!/usr/bin/env bash
# Regenerate the M2 series branches and rebuild opensol/m2-integration:
#   MAINLINE_TAG + 01 + 02 + 03 + 04 + 07 + 08 + 09 + 10 + 17 + 15 + 14 + 20 + 22 + 18 + 24 + 25 + 27 + 29 + 11 + 13 + 12 (kernel) + 21 + 26 + 23 + 05 + M2 DT commits
#   (the DT commits include series 16, which is DT only).
# 04, 07, 08, 09, 10, 12 and 13 are regenerated from their generators each run; 01-03 and 05
# are taken from their branches as they are. 12 is based on 02 (it extends 02's files),
# 21 on 12 and 26 on 21.
set -euo pipefail
. /opensol/scripts/versions.env
# All series are generated one after another in one shared worktree.
gen() {  # gen <branch> <generator> [base]
    local wt=/work/wt/gen base=${3:-$MAINLINE_TAG}
    [ -d "$wt" ] || git -C /work/linux worktree add -q --detach "$wt" $MAINLINE_TAG
    cd "$wt"
    git checkout -q -f -B "$1" "$base"
    git clean -qfd
    python3 "$2" >/dev/null
    echo "$1: $(git rev-list --count "$base"..HEAD) commits"
    git checkout -q --detach
}
gen opensol/04-mt6789-pmdomain /opensol/patches/make-pmdomain-v1.py
gen opensol/07-dc1-input /opensol/patches/make-input-v1.py
gen opensol/08-mc3416 /opensol/patches/make-mc3416-v1.py
gen opensol/09-rt4539 /opensol/patches/make-rt4539-v1.py
gen opensol/13-mt6789-gpu /opensol/patches/make-gpu-v1.py
gen opensol/10-mt6789-thermal /opensol/patches/make-thermal-v1.py
gen opensol/17-mt6789-audio /opensol/patches/make-audio-v1.py
gen opensol/15-mt6375-charger /opensol/patches/make-charger-v1.py
gen opensol/14-mt6789-usb /opensol/patches/make-usb-v1.py
gen opensol/20-mt76-wifi /opensol/patches/make-wifi-v1.py
gen opensol/22-mmc-reprobe /opensol/patches/make-mmc-reprobe-v1.py
gen opensol/23-mt6789-vdec /opensol/patches/make-vdec-v1.py
gen opensol/18-mn29005 /opensol/patches/make-mn29005-v1.py
gen opensol/24-mt6358-auxadc /opensol/patches/make-auxadc-v1.py
gen opensol/25-mtk-ufs /opensol/patches/make-ufs-v1.py
gen opensol/27-mtk-pmic-keys /opensol/patches/make-pmic-keys-v1.py
gen opensol/29-rt9471-reset /opensol/patches/make-rt9471-reset-v1.py
gen opensol/11-mt6789-iommu /opensol/patches/make-iommu-v1.py
gen opensol/12-mt6789-display /opensol/patches/make-display-v1.py opensol/02-mt6789-clk
gen opensol/21-mt6789-disp-pm /opensol/patches/make-disp-pm-v1.py opensol/12-mt6789-display
gen opensol/26-mt6789-vrr /opensol/patches/make-vrr-v1.py opensol/21-mt6789-disp-pm
gen opensol/28-dc1-mono-panel /opensol/patches/make-mono-v1.py opensol/26-mt6789-vrr

cd /work/wt/dts
git checkout -q -f -B opensol/m2-integration $MAINLINE_TAG
git clean -qfd
for s in 01-mt6789-bindings 02-mt6789-clk 03-mt6789-pinctrl 04-mt6789-pmdomain 07-dc1-input 08-mc3416 09-rt4539 10-mt6789-thermal 17-mt6789-audio 15-mt6375-charger 14-mt6789-usb 20-mt76-wifi 22-mmc-reprobe 18-mn29005 24-mt6358-auxadc 25-mtk-ufs 27-mtk-pmic-keys 29-rt9471-reset 11-mt6789-iommu 13-mt6789-gpu 23-mt6789-vdec 05-mt6789-dts; do
    git cherry-pick "$MAINLINE_TAG..opensol/$s" >/dev/null
    if [ "$s" = 13-mt6789-gpu ]; then
        git cherry-pick "opensol/02-mt6789-clk..opensol/12-mt6789-display" >/dev/null
        git cherry-pick "opensol/12-mt6789-display..opensol/21-mt6789-disp-pm" >/dev/null
        git cherry-pick "opensol/21-mt6789-disp-pm..opensol/26-mt6789-vrr" >/dev/null
        git cherry-pick "opensol/26-mt6789-vrr..opensol/28-dc1-mono-panel" >/dev/null
    fi
done
python3 /opensol/patches/make-dts-m2.py >/dev/null
echo "m2-integration: $(git rev-list --count $MAINLINE_TAG..HEAD) commits, HEAD $(git rev-parse --short HEAD)"
