#!/usr/bin/env python3
"""Generate arch/arm64/boot/dts/mediatek/mt8781-daylight-dc1.dts (M1 scope).

  make-dc1-dts.py <community-jagar.dts> <community-pwrap.dtsi> <out.dts>

Proven values are lifted mechanically from the community board file, with
these transformations:
  - PMIC: compatible "mediatek,mt6366", "mediatek,mt6358"; regulators node
    renamed to `regulators`; GPU rail coupling removed (it belongs with the GPU
    series: mainline's generic coupler rejects coupled non-always-on rails and
    mt6358-regulator then fails its whole probe); disabled auxadc dropped.
  - Pin drive strengths converted from raw register values to mA
    (all MT6789 pins are DRV_GRP4: raw N == (N + 1) * 2 mA).
  - All bring-up comments stripped.
"""
import re
import sys

jagar, pwrap, out = sys.argv[1:4]
J = open(jagar).read()
P = open(pwrap).read()


def strip_comments(s):
    s = re.sub(r"/\*.*?\*/", "", s, flags=re.S)
    s = re.sub(r"[ \t]*//[^\n]*", "", s)
    s = re.sub(r"\n[ \t]*\n([ \t]*\n)+", "\n\n", s)   # collapse blank runs
    s = re.sub(r"\{\n\s*\n", "{\n", s)                  # no blank line after {
    s = re.sub(r"\n\s*\n(\s*\};)", r"\n\1", s)          # no blank line before };
    return s


def node(src, label):
    m = re.search(r"^([ \t]*)" + re.escape(label) + r": [^\n]*\{", src, re.M)
    if not m:
        sys.exit(f"node {label} not found")
    i, depth = m.end(), 1
    while depth:
        depth += {"{": 1, "}": -1}.get(src[i], 0)
        i += 1
    return src[m.start():i + 1]


def drive_ma(s):
    return re.sub(r"drive-strength = <(\d+)>;",
                  lambda m: f"drive-strength = <{(int(m.group(1)) + 1) * 2}>;", s)


# ---------------------------------------------------------------- PMIC
pm = strip_comments(P)
pm = pm.replace('compatible = "mediatek,mt6358";',
                'compatible = "mediatek,mt6366", "mediatek,mt6358";', 1)
pm = pm.replace("mt6366_regulator: mt6366-regulator {", "mt6366_regulators: regulators {")
pm = re.sub(r"\n[ \t]*regulator-coupled-(with|max-spread) = <[^>]*>;", "", pm)
# describe the PMIC AUXADC (enabled: mt6359-auxadc works; the community disabled
# it only to keep the accelerometer at iio:device0, which it stays anyway); without a node the
# MFD still instantiates the cell and the driver fails with -EINVAL
pm = re.sub(r"(\n[ \t]*)auxadc \{[^}]*\};", r'\1adc {\1\tcompatible = "mediatek,mt6358-auxadc";\1\t#io-channel-cells = <1>;\1};', pm)
pm = re.sub(r"\n[ \t]*status = \"okay\";\n", "\n", pm, count=1)   # pwrap is enabled in the dtsi
for bad in ("coupled", "mt6366-regulator {"):
    if bad in pm:
        sys.exit(f"PMIC transform left '{bad}'")

# ---------------------------------------------------------------- pieces
resmem = strip_comments(node(J, "reserved-memory") if re.search(r"^\s*reserved-memory: ", J, re.M)
                        else re.search(r"^\treserved-memory \{.*?^\t\};", J, re.M | re.S).group(0))
regs = "\n\n".join(strip_comments(node(J, l)) for l in
                   ("reg_vsys", "reg_wlan_3v3", "reg_wlan_rst", "reg_vqmmc_sd"))
# The Wi-Fi card's reset (GPIO89) is a power sequence, not an I/O supply: the
# community and stock DTs model it as a 1.8 V fixed regulator used as vqmmc.
# Keep its pins and timing in an mmc-pwrseq-simple, and describe the card's
# I/O as what it is, a fixed 1.8 V rail (review 2026-11-22, blocker 7).
wlan_rst = strip_comments(node(J, "reg_wlan_rst"))
if "gpio = <&pio 89 GPIO_ACTIVE_HIGH>;" not in wlan_rst or "startup-delay-us = <200000>;" not in wlan_rst:
    sys.exit("reg_wlan_rst changed:\n" + wlan_rst)
_lead = wlan_rst[:len(wlan_rst) - len(wlan_rst.lstrip("\t"))]
regs = regs.replace(wlan_rst, "\n".join((_lead + l) if l else l for l in """wlan_pwrseq: wlan-pwrseq {
	compatible = "mmc-pwrseq-simple";
	pinctrl-names = "default";
	pinctrl-0 = <&wlan_rst_pins>;
	reset-gpios = <&pio 89 GPIO_ACTIVE_LOW>;
	post-power-on-delay-ms = <200>;
};""".splitlines()))
if "reg_wlan_rst" in regs:
    sys.exit("reg_wlan_rst left in regs")
pins = "\n\n".join(drive_ma(strip_comments(node(J, l))) for l in
                   ("mmc0_pins_default", "mmc1_pins_default", "mmc1_pins_uhs",
                    "keypad_pins", "wlan_rst_pins"))


def indent(s, n=1):
    return "\n".join(("\t" * n + l) if l.strip() else l for l in s.splitlines())


def dedent(s):
    lines = s.splitlines()
    k = min(len(l) - len(l.lstrip("\t")) for l in lines if l.strip())
    return "\n".join(l[k:] for l in lines)


dts = f"""// SPDX-License-Identifier: (GPL-2.0-only OR MIT)
/*
 * Copyright (c) 2026 Alex Pawlowski <pawlowski.alx@gmail.com>
 *
 * Board facts (rails, pin groups, firmware carveouts) are from the
 * dc-1-pmos community bring-up by Denys Vitali et al.
 */

/dts-v1/;

#include <dt-bindings/gpio/gpio.h>
#include <dt-bindings/input/input.h>
#include <dt-bindings/interrupt-controller/irq.h>
#include <dt-bindings/regulator/mediatek,mt6397-regulator.h>
#include "mt6789.dtsi"
#include "mt6789-pinfunc.h"

/ {{
	model = "Daylight Computer DC-1";
	compatible = "daylight,dc-1", "mediatek,mt8781", "mediatek,mt6789";

	chosen {{
		#address-cells = <2>;
		#size-cells = <2>;
		ranges;

		framebuffer@fe8c1000 {{
			compatible = "simple-framebuffer";
			/* LK's first buffer; the boot loader updates reg if it shows the other */
			reg = <0 0xfe8c1000 0 (4864 * 1600)>;
			width = <1200>;
			height = <1600>;
			stride = <4864>;
			format = "a8r8g8b8";
		}};
	}};

	memory@40000000 {{
		device_type = "memory";
		/* LK patches in the actual size */
		reg = <0 0x40000000 0x2 0x00000000>;
	}};

{indent(dedent(resmem))}

{indent(dedent(regs))}
}};

&keypad {{
	pinctrl-names = "default";
	pinctrl-0 = <&keypad_pins>;
	keypad,num-rows = <2>;
	keypad,num-columns = <2>;
	linux,keymap = <MATRIX_KEY(0, 0, KEY_VOLUMEDOWN)
			MATRIX_KEY(0, 1, KEY_PROG1)
			MATRIX_KEY(1, 1, KEY_PROG2)>;
	status = "okay";
}};

&mmc0 {{
	pinctrl-names = "default", "state_uhs";
	pinctrl-0 = <&mmc0_pins_default>;
	pinctrl-1 = <&mmc0_pins_default>;
	bus-width = <4>;
	max-frequency = <25000000>;
	cd-debounce-delay-ms = <0>;
	cd-gpios = <&pio 7 GPIO_ACTIVE_LOW>;
	disable-wp;
	no-mmc;
	no-sdio;
	vmmc-supply = <&mt6366_vmch_reg>;
	vqmmc-supply = <&reg_vqmmc_sd>;
	status = "okay";
}};

&mmc1 {{
	pinctrl-names = "default", "state_uhs";
	pinctrl-0 = <&mmc1_pins_default>;
	pinctrl-1 = <&mmc1_pins_uhs>;
	bus-width = <4>;
	max-frequency = <200000000>;
	mmc-pwrseq = <&wlan_pwrseq>;
	cap-sd-highspeed;
	cap-sdio-irq;
	keep-power-in-suspend;
	no-mmc;
	no-sd;
	non-removable;
	post-power-on-delay-ms = <15>;
	sd-uhs-sdr25;
	sd-uhs-sdr50;
	sd-uhs-sdr104;
	wakeup-source;
	vmmc-supply = <&reg_wlan_3v3>;
	vqmmc-supply = <&mt6366_vmc_reg>;
	status = "okay";
}};

&pio {{
{indent(dedent(pins))}
}};

{pm.strip()}

&ufshci {{
	vcc-supply = <&mt6366_vemc_reg>;
	status = "okay";
}};

&ufsphy {{
	status = "okay";
}};
"""
# LK's scanout must be outside the linear map: arm64 refuses write-combined
# memremap()/ioremap() of mapped RAM, so simpledrm fails (-ENXIO/-ENOMEM)
dts, n = re.subn(r"(fb_mem: framebuffer@fe8c1000 \{\n\t*reg = <[^>]*>;)", r"\1\n\t\t\tno-map;", dts)
assert n == 1
# pin group node names must end in -pins
for old, new in (("mmc0-pins-default-state", "mmc0-default-pins"),
                 ("mmc1-pins-default-state", "mmc1-default-pins"),
                 ("mmc1-pins-uhs-state", "mmc1-uhs-pins")):
    dts = dts.replace(old + " {", new + " {")
# MT6366 has no VLDO28 (mediatek,mt6358-regulator.yaml); nothing consumes it here
dts, n = re.subn(r"\n\t*mt6366_vldo28_reg: vldo28 \{[^}]*\};\n", "\n", dts)
assert n == 1 and "vldo28" not in dts
# Always-on PMIC rails: only what the board needs without a consumer
# (2026-11-24 experiments, docs/power.md "PMIC rails"). VMC is the SDIO
# host's pad supply (vqmmc of the Wi-Fi host), VRF18 the panel's vddio,
# VRF12/VAUX18/VIO28 have no user; VCN18 powers the Wi-Fi card, which must
# be up before mmc-pwrseq releases its reset.
for rail in ("vrf12", "vrf18", "vio28", "vaux18", "vmc"):
    dts, n = re.subn(r"(\n\t*mt6366_%s_reg: %s \{[^}]*?)\n\t*regulator-always-on;" % (rail, rail), r"\1", dts)
    if n != 1:
        sys.exit(f"{rail}: always-on not found")
dts, n = re.subn(r"(\n(\t*)mt6366_vcn18_reg: vcn18 \{)",
                 r"\n\2/*\n\2 * The Wi-Fi/Bluetooth card's 1.8 V supply: it has to be up before\n"
                 r"\2 * mmc-pwrseq releases the card's reset.\n\2 */\1", dts)
assert n == 1
dts = re.sub(r"\n{3,}", "\n\n", dts)
open(out, "w").write(dts)
print(f"wrote {out}: {len(dts.splitlines())} lines")
