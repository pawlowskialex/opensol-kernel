#!/usr/bin/env bash
# Regenerate patches/files/dts/{mt8781-daylight-dc1.dts,mt6789-pinfunc.h} from
# the community tree (ref fwd/v7.4-rc2 in /work/linux). mt6789.dtsi is
# hand-written and not regenerated.
set -euo pipefail
cd /work/linux
t=$(mktemp -d)
git show fwd/v7.4-rc2:arch/arm64/boot/dts/mediatek/mt8781-daylight-jagar.dts > "$t/jagar.dts"
python3 -I /opensol/scripts/tools/dts-node.py "$t/jagar.dts" pwrap > "$t/pwrap.dtsi"
python3 -I /opensol/patches/make-dc1-dts.py "$t/jagar.dts" "$t/pwrap.dtsi" /opensol/patches/files/dts/mt8781-daylight-dc1.dts
git show fwd/v7.4-rc2:include/dt-bindings/pinctrl/mediatek,mt6789-pinfunc.h \
  | sed -e 's|^#include "mt65xx.h"|#include <dt-bindings/pinctrl/mt65xx.h>|' \
        -e 's|^#endif /\* __6789_PINFUNC_H \*/|#endif /* __MT6789_PINFUNC_H */|' \
  > /opensol/patches/files/dts/mt6789-pinfunc.h
rm -rf "$t"
