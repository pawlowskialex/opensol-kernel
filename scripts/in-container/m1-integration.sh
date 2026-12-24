#!/usr/bin/env bash
# Rebuild opensol/m1-integration = v7.4-rc2 + series 01, 02, 03, 05 (in that
# order) in the dts worktree, then copy the current patches/files/dts on top
# (uncommitted) so DT edits can be checked before they are folded into 05.
set -euo pipefail
cd /work/wt/dts
git checkout -q -f -B opensol/m1-integration v7.4-rc2
git clean -qfd
for s in 01-mt6789-bindings 02-mt6789-clk 03-mt6789-pinctrl 05-mt6789-dts; do
    git cherry-pick "v7.4-rc2..opensol/$s" >/dev/null
done
cp /opensol/patches/files/dts/{mt6789.dtsi,mt6789-pinfunc.h,mt8781-daylight-dc1.dts} arch/arm64/boot/dts/mediatek/
git status --short | sed 's/^/  dirty: /'
echo "m1-integration: $(git rev-list --count v7.4-rc2..HEAD) commits"
