#!/usr/bin/env bash
# Rebuild opensol/m1-integration = MAINLINE_TAG + series 01, 02, 03, 05 (in that
# order) in the dts worktree, then copy the current patches/files/dts on top
# (uncommitted) so DT edits can be checked before they are folded into 05.
set -euo pipefail
. /opensol/scripts/versions.env
cd /work/wt/dts
git checkout -q -f -B opensol/m1-integration $MAINLINE_TAG
git clean -qfd
for s in 01-mt6789-bindings 02-mt6789-clk 03-mt6789-pinctrl 05-mt6789-dts; do
    git cherry-pick "$MAINLINE_TAG..opensol/$s" >/dev/null
done
cp /opensol/patches/files/dts/{mt6789.dtsi,mt6789-pinfunc.h,mt8781-daylight-dc1.dts} arch/arm64/boot/dts/mediatek/
git status --short | sed 's/^/  dirty: /'
echo "m1-integration: $(git rev-list --count $MAINLINE_TAG..HEAD) commits"
