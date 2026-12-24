#!/usr/bin/env bash
# Test-only commit (2026-11-18): give MT6789's gamma block MT8195's 12-bit LUT
# layout (4 banks x 256, R/G in LUT0, B in LUT1, odd entries as differences),
# as the vendor driver's gamma_data_mode 2 (HW_12BIT_MODE_12BIT) suggests.
# Applied on top of the integration HEAD in /work/wt/dts by a detached commit.
set -euo pipefail
cd /work/wt/dts
git checkout -q --detach
python3 - <<'P'
p = "drivers/gpu/drm/mediatek/mtk_disp_gamma.c"
s = open(p).read()
old = """static const struct mtk_disp_gamma_data mt6789_gamma_driver_data = {
	.lut_size = 0,
};"""
new = """static const struct mtk_disp_gamma_data mt6789_gamma_driver_data = {
	.lut_bank_size = 256,
	.lut_bits = 12,
	.lut_diff = true,
	.lut_size = 1024,
};"""
assert s.count(old) == 1
open(p, "w").write(s.replace(old, new))
P
git -c user.name="Alex Pawlowski" -c user.email=pawlowski.alx@gmail.com commit -q -am "TEST: MT6789 gamma with the MT8195 12-bit LUT layout"
git branch -f opensol/test-gamma12 HEAD
git checkout -q opensol/m2-integration
git log --oneline -2
