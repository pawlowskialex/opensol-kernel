#!/usr/bin/env python3
"""Generate U-Boot's drivers/pinctrl/mediatek/pinctrl-mt6789.c from Linux.

  gen-pinctrl-mt6789.py LINUX_TREE OUT.c

Reads drivers/pinctrl/mediatek/pinctrl-mt6789.c and pinctrl-mtk-mt6789.h of
an opensol kernel tree (series 03) and writes the U-Boot driver:

- the register field tables, copied (both use PIN_FIELD_BASE with the same
  arguments); Linux's SR (= DIR) and DRV_ADV tables have no U-Boot
  counterpart and are left out;
- the pins (number, name, drive group) with an I/O type taken from Linux's
  pull type: PU/PD and PU/PD+RSEL pins use the pull-up/pull-down registers
  (IO_TYPE_GRP0; U-Boot ignores RSEL), PUPD/R1/R0 pins (MSDC) the PUPD, R1
  and R0 registers (IO_TYPE_GRP1);
- no groups/functions: the devicetree uses "pinmux" properties;
- no virtual EINT-only pins (past GPIO187): no pin configuration, no mode.
"""
import os
import re
import sys

LINUX, OUT = sys.argv[1], sys.argv[2]
D = os.path.join(LINUX, "drivers/pinctrl/mediatek")
c = open(os.path.join(D, "pinctrl-mt6789.c")).read()
h = open(os.path.join(D, "pinctrl-mtk-mt6789.h")).read()

ranges = {}
for m in re.finditer(r"static const struct mtk_pin_field_calc mt6789_pin_(\w+)_range\[\] = \{(.*?)\};",
                     c, re.S):
    body = re.sub(r"/\*.*?\*/", "", m.group(2), flags=re.S)
    lines = []
    for l in (l.strip() for l in body.splitlines()):
        if not l:
            continue
        f = re.fullmatch(r"PIN_FIELD\(([^,]+),([^,]+),(.*)\),", l)
        if f:  # Linux's single-base form: base index 0
            l = f"PIN_FIELD_BASE({f.group(1).strip()},{f.group(2)}, 0,{f.group(3)}),"
        assert l.startswith(("PIN_FIELD_BASE(", "PINS_FIELD_BASE(")), (m.group(1), l)
        lines.append(l)
    ranges[m.group(1)] = lines

REGS = [("MODE", "mode"), ("DIR", "dir"), ("DI", "di"), ("DO", "do"), ("SMT", "smt"),
        ("IES", "ies"), ("PU", "pu"), ("PD", "pd"), ("DRV", "drv"), ("PUPD", "pupd"),
        ("R0", "r0"), ("R1", "r1"), ("RSEL", "rsel")]
for _, n in REGS:
    assert n in ranges, f"no {n} range in Linux"
dropped = sorted(set(ranges) - {n for _, n in REGS})

bases = re.search(r"mt6789_pinctrl_register_base_names\[\] = \{(.*?)\};", c, re.S)
bases = re.findall(r'"(\w+)"', bases.group(1))

pull = re.search(r"mt6789_pull_type\[\] = \{(.*?)\};", c, re.S).group(1)
pull = re.findall(r"(MTK_PULL_\w+)\s*/\*\s*(\d+)\s*\*/", pull)
pull = {int(n): t for t, n in pull}
IOTYPE = {"MTK_PULL_PU_PD_TYPE": "IO_TYPE_GRP0", "MTK_PULL_PU_PD_RSEL_TYPE": "IO_TYPE_GRP0",
          "MTK_PULL_PUPD_R1R0_TYPE": "IO_TYPE_GRP1"}

pins = []
for m in re.finditer(r'MTK_PIN\(\s*(\d+),\s*"(\w+)",\s*MTK_EINT_FUNCTION\([^)]*\),\s*(DRV_GRP\d)', h):
    n = int(m.group(1))
    if n not in pull:  # virtual EINT-only pins past the last GPIO
        continue
    pins.append((n, m.group(2), m.group(3), IOTYPE[pull[n]]))
assert [p[0] for p in pins] == list(range(len(pins))), "pins not 0..n-1"
assert len(pull) == len(pins), (len(pull), len(pins))
virtual = len(re.findall(r"MTK_PIN\(", h)) - len(pins)

o = []
w = o.append
w("""// SPDX-License-Identifier: GPL-2.0
/*
 * MediaTek MT6789 pin controller.
 *
 * Tables converted from the Linux driver (drivers/pinctrl/mediatek/
 * pinctrl-mt6789.c and pinctrl-mtk-mt6789.h, Copyright (C) 2021 MediaTek
 * Inc.) by opensol's uboot/gen-pinctrl-mt6789.py.
 */

#include <dm.h>
#include "pinctrl-mtk-common.h"

#define PIN_FIELD_BASE(_s_pin, _e_pin, _i_base, _s_addr, _x_addrs, _s_bit,	\\
		       _x_bits)							\\
	PIN_FIELD_BASE_CALC(_s_pin, _e_pin, _i_base, _s_addr, _x_addrs, _s_bit,	\\
			    _x_bits, 32, 0)

#define PINS_FIELD_BASE(_s_pin, _e_pin, _i_base, _s_addr, _x_addrs, _s_bit,	\\
			_x_bits)						\\
	PIN_FIELD_BASE_CALC(_s_pin, _e_pin, _i_base, _s_addr, _x_addrs, _s_bit,	\\
			    _x_bits, 32, 1)
""")
w("static const char * const mt6789_pinctrl_register_base_names[] = {")
w("\t" + ", ".join(f'"{b}"' for b in bases) + ",")
w("};\n")
for _, n in REGS:
    w(f"static const struct mtk_pin_field_calc mt6789_pin_{n}_range[] = {{")
    for l in ranges[n]:
        w(f"\t{l}")
    w("};\n")
w("static const struct mtk_pin_reg_calc mt6789_reg_cals[PINCTRL_PIN_REG_MAX] = {")
for r, n in REGS:
    w(f"\t[PINCTRL_PIN_REG_{r}] = MTK_RANGE(mt6789_pin_{n}_range),")
w("};\n")
w("static const struct mtk_pin_desc mt6789_pins[] = {")
for n, name, drv, io in pins:
    w(f'\tMTK_TYPED_PIN({n}, "{name}", {drv}, {io}),')
w("};\n")
w("""static const struct mtk_io_type_desc mt6789_io_type_desc[] = {
	[IO_TYPE_GRP0] = {
		.name = "mt6789",
		.bias_set = mtk_pinconf_bias_set_pu_pd,
		.drive_set = mtk_pinconf_drive_set_v1,
		.input_enable = mtk_pinconf_input_enable_v1,
	},
	[IO_TYPE_GRP1] = {
		.name = "MSDC",
		.bias_set = mtk_pinconf_bias_set_pupd_r1_r0,
		.drive_set = mtk_pinconf_drive_set_v1,
		.input_enable = mtk_pinconf_input_enable_v1,
	},
};

static struct mtk_pinctrl_soc mt6789_data = {
	.name = "mt6789_pinctrl",
	.reg_cal = mt6789_reg_cals,
	.pins = mt6789_pins,
	.npins = ARRAY_SIZE(mt6789_pins),
	.io_type = mt6789_io_type_desc,
	.ntype = ARRAY_SIZE(mt6789_io_type_desc),
	.gpio_mode = 0,
	.base_names = mt6789_pinctrl_register_base_names,
	.nbase_names = ARRAY_SIZE(mt6789_pinctrl_register_base_names),
	.base_calc = 1,
	.rev = MTK_PINCTRL_V1,
};

static int mtk_pinctrl_mt6789_probe(struct udevice *dev)
{
	return mtk_pinctrl_common_probe(dev, &mt6789_data);
}

static const struct udevice_id mt6789_pctrl_match[] = {
	{ .compatible = "mediatek,mt6789-pinctrl" },
	{ /* sentinel */ }
};

U_BOOT_DRIVER(mt6789_pinctrl) = {
	.name = "mt6789_pinctrl",
	.id = UCLASS_PINCTRL,
	.of_match = mt6789_pctrl_match,
	.ops = &mtk_pinctrl_ops,
	.bind = mtk_pinctrl_common_bind,
	.probe = mtk_pinctrl_mt6789_probe,
	.priv_auto = sizeof(struct mtk_pinctrl_priv),
};""")
open(OUT, "w").write("\n".join(o) + "\n")
print(f"{OUT}: {len(pins)} pins ({virtual} virtual EINT pins left out), "
      f"{len(REGS)} field tables, bases {bases}; tables left out: {dropped}")
