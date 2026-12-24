#!/usr/bin/env python3
"""Build the MT6789 pinctrl series (v1) on top of v7.4-rc2.

Run inside the kernel worktree (cwd) with the community tree available as the
ref fwd/v7.4-rc2 (source of the driver tables). Two commits, authored by
Alex Pawlowski:

  1. dt-bindings: pinctrl: mediatek: Add MT6789 pin controller
     - new per-SoC schema, modelled on mediatek,mt6878-pinctrl.yaml, with the
       MT8192-family drive (mA) and PUPD/R1R0 + RSEL pull encodings.
  2. pinctrl: mediatek: Add MT6789 pin controller driver
     - tables from MediaTek's downstream driver as ported by Arseniy Velikanov
       (copyrights kept), plus the community's DRV_ADV entries for GPIO140/141/
       144/145 found on the Daylight DC-1.
     - drive strength uses the standard mA mapping (rev1): every MT6789 pin is
       DRV_GRP4 (2..16 mA), so raw value N == (N + 1) * 2 mA.
     - whitespace fixes, MODULE_DEVICE_TABLE, clean Kconfig help.

The pinfunc header (pin/mux macros, DT-only) goes with the SoC dtsi series as
arch/arm64/boot/dts/mediatek/mt6789-pinfunc.h, like MT6878/MT8196.
"""
import shutil
import subprocess
import sys

ME = "Alex Pawlowski <pawlowski.alx@gmail.com>"
D = "drivers/pinctrl/mediatek/"


def run(*a, **kw):
    return subprocess.run(a, check=True, **kw)


def show(path):
    return run("git", "show", f"fwd/v7.4-rc2:{path}", capture_output=True, text=True).stdout


def edit(path, old, new):
    s = open(path).read()
    if s.count(old) != 1:
        sys.exit(f"{path}: anchor found {s.count(old)}x:\n{old}")
    open(path, "w").write(s.replace(old, new))


def commit(subject, body, trailers=""):
    run("git", "add", "-A")
    run("git", "-c", "user.name=Alex Pawlowski", "-c", "user.email=pawlowski.alx@gmail.com",
        "commit", "-q", "--author", ME, "-m", f"{subject}\n\n{body}\n\n{trailers}Signed-off-by: {ME}\n")
    print("committed:", subject)


# 1. binding
shutil.copy("/opensol/patches/files/mediatek,mt6789-pinctrl.yaml",
            "Documentation/devicetree/bindings/pinctrl/mediatek,mt6789-pinctrl.yaml")
commit("dt-bindings: pinctrl: mediatek: Add MT6789 pin controller",
       "Add a binding for the pin controller found in the MediaTek MT6789\n"
       "(Helio G99) SoC and its MT8781 variant. It has seven pin IO register\n"
       "groups plus an EINT block, 188 GPIOs, and supports PUPD/R1/R0 and RSEL\n"
       "pull configurations.")

# 2. driver
for f in ("pinctrl-mt6789.c", "pinctrl-mtk-mt6789.h"):
    open(D + f, "w").write(show(D + f))
c = D + "pinctrl-mt6789.c"
edit(c, "  \t.eint_hw = &mt6789_eint_hw,\n  \t.base_names = mt6789_pinctrl_register_base_names,\n",
        "\t.eint_hw = &mt6789_eint_hw,\n\t.base_names = mt6789_pinctrl_register_base_names,\n")
edit(c, "\t.drive_set = mtk_pinconf_drive_set_raw,\n\t.drive_get = mtk_pinconf_drive_get_raw,\n",
        "\t.drive_set = mtk_pinconf_drive_set_rev1,\n\t.drive_get = mtk_pinconf_drive_get_rev1,\n")
edit(c, "\t{ /* sentinel */ }\n};\n\nstatic struct platform_driver",
        "\t{ /* sentinel */ }\n};\nMODULE_DEVICE_TABLE(of, mt6789_pinctrl_of_match);\n\nstatic struct platform_driver")
edit(c, " * SCL/SDA pairs for i2c5 and i2c7; without these ranges the stock pin states\n"
        " * fail on the first pin and never apply the second pin's pull/drive settings.\n",
        " * SCL/SDA pairs for i2c5 and i2c7; without these ranges a pin configuration\n"
        " * that sets their enhanced drive fails on the first pin and never applies\n"
        " * the second pin's pull/drive settings.\n")
s = open(c).read()
if "MODULE_LICENSE" not in s:
    s = s.rstrip("\n") + '\nMODULE_LICENSE("GPL");\n'
open(c, "w").write(s)

edit(D + "Kconfig", "config PINCTRL_MT6795\n",
     "config PINCTRL_MT6789\n"
     "\tbool \"MediaTek MT6789 pin control\"\n"
     "\tdepends on OF\n"
     "\tdepends on ARM64 || COMPILE_TEST\n"
     "\tdefault ARM64 && ARCH_MEDIATEK\n"
     "\tselect PINCTRL_MTK_PARIS\n"
     "\thelp\n"
     "\t  Say yes here to support the pin controller and GPIO driver\n"
     "\t  found in the MediaTek MT6789 (Helio G99) and MT8781 SoCs.\n\n"
     "config PINCTRL_MT6795\n")
edit(D + "Makefile", "obj-$(CONFIG_PINCTRL_MT6795)",
     "obj-$(CONFIG_PINCTRL_MT6789)\t\t+= pinctrl-mt6789.o\nobj-$(CONFIG_PINCTRL_MT6795)")
commit("pinctrl: mediatek: Add MT6789 pin controller driver",
       "Add a driver for the MediaTek MT6789 pin controller, based on the\n"
       "Paris common code.\n\n"
       "The pin and register tables come from MediaTek's downstream driver\n"
       "(Light Hsieh) as ported to mainline by Arseniy Velikanov, with the\n"
       "advanced drive fields for GPIO140/141/144/145 (the i2c5 and i2c7\n"
       "pins) from the dc-1-pmos community port (Denys Vitali). Drive strength\n"
       "uses the common mA mapping, since every MT6789 pin is a 2-16 mA\n"
       "(DRV_GRP4) pin.",
       trailers="Link: https://github.com/denysvitali/dc-1-linux-kernel/commit/13a9ff84359314491e960094f594c0cdbf99eda8\n")
