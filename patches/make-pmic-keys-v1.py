#!/usr/bin/env python3
"""Build series 27 (mtk-pmic-keys: long-press reset bits of MT6357/58/59)
on top of v7.4-rc2. Run inside a clean kernel worktree at v7.4-rc2 (cwd).

  1. Input: mtk-pmic-keys - Fix the long-press reset bits of MT6357/8/9

Found on the DC-1 (MT6366 = MT6358 family, mediatek,long-press-mode = <1>):
TOP_RST_MISC (0x14c) reads 0x0005 under mainline, i.e. RG_PWRKEY_RST_EN
(bit 9) cleared by the driver, so holding the power key no longer resets a
hung tablet. MediaTek's LK (mt6358_psc.c: RG_PWRKEY_KEY_MODE bit 8,
RG_PWRKEY_RST_EN bit 9) and vendor mtk-pmic-keys.c (MT6357/MT6358/MT6359/
MT6366: PWRKEY_RST 9, HOMEKEY_RST 8, RST_DU 13:12) agree; that is the layout
mainline already uses for MT6331. First seen in the Advan X1 MT6789 port's
tree (2026-11-22); checked against the vendor sources and the live register.
"""
import subprocess
import sys

ME = "Alex Pawlowski <pawlowski.alx@gmail.com>"
F = "drivers/input/keyboard/mtk-pmic-keys.c"


def run(*a):
    subprocess.run(a, check=True)


def edit(path, old, new, count=1):
    s = open(path).read()
    if s.count(old) != count:
        sys.exit(f"{path}: anchor found {s.count(old)}x (want {count}):\n{old}")
    open(path, "w").write(s.replace(old, new, count))


def commit(subject, body, trailers=""):
    msg = f"{subject}\n\n{body}\n\n{trailers}Signed-off-by: {ME}\n"
    run("git", "add", "-A")
    run("git", "-c", "user.name=Alex Pawlowski", "-c", "user.email=pawlowski.alx@gmail.com",
        "commit", "-q", "-m", msg)
    print("committed:", subject)


# The MT6331 layout, which MT6357, MT6358 (MT6366) and MT6359 share
edit(F, """#define MTK_PMIC_MT6331_RST_DU_MASK	GENMASK(13, 12)
#define MTK_PMIC_MT6331_PWRKEY_RST	BIT(9)
#define MTK_PMIC_MT6331_HOMEKEY_RST	BIT(8)
""", """/* Also the layout of MT6357, MT6358 and MT6359 */
#define MTK_PMIC_MT6331_RST_DU_MASK	GENMASK(13, 12)
#define MTK_PMIC_MT6331_PWRKEY_RST	BIT(9)
#define MTK_PMIC_MT6331_HOMEKEY_RST	BIT(8)
""")
src = open(F).read()
for chip in ("mt6357", "mt6358", "mt6359"):
    start = src.index(f"static const struct mtk_pmic_regs {chip}_regs = {{")
    end = src.index("\n};\n", start)
    block = src[start:end]
    new = (block.replace("MTK_PMIC_PWRKEY_RST)", "MTK_PMIC_MT6331_PWRKEY_RST)")
                .replace("MTK_PMIC_HOMEKEY_RST)", "MTK_PMIC_MT6331_HOMEKEY_RST)")
                .replace("MTK_PMIC_HOMEKEY_INDEX)", "MTK_PMIC_MT6331_HOMEKEY_RST)")
                .replace(".rst_lprst_mask = MTK_PMIC_RST_DU_MASK,",
                         ".rst_lprst_mask = MTK_PMIC_MT6331_RST_DU_MASK,"))
    if new.count("MT6331") != 3:
        sys.exit(f"{chip}: expected 3 replacements, got:\n{new}")
    src = src[:start] + new + src[end:]
open(F, "w").write(src)

commit("Input: mtk-pmic-keys - Fix the long-press reset bits of MT6357/8/9",
       "MT6357, MT6358 (and its variant MT6366) and MT6359 have the long-press\n"
       "reset controls of TOP_RST_MISC where MT6331 has them: the power key's\n"
       "reset enable in bit 9, the home key's in bit 8 and the press duration\n"
       "in bits 13:12, as in MediaTek's bootloader and vendor driver. The\n"
       "driver uses the MT6397 positions for them (bits 6, 5 and 9:8), so it\n"
       "sets reserved bits and clears the real enables: the long-press reset\n"
       "that the bootloader set up stops working once the driver probes, and\n"
       "mediatek,long-press-mode cannot turn it on.\n\n"
       "MT6357's home key also had its key index (1) as its reset enable mask.\n\n"
       "Use the MT6331 bits for these PMICs. On a Daylight DC-1 (MT6366),\n"
       "TOP_RST_MISC read 0x0005 with mediatek,long-press-mode = <1> before\n"
       "this change.",
       "Fixes: 994673dc6657 (\"Input: mtk-pmic-keys - add support for MT6358\")\n"
       "Fixes: 297770ec5c93 (\"Input: mtk-pmic-keys: add MT6357 support\")\n"
       "Fixes: bc25e6bf032e (\"Input: mtk-pmic-keys - add support for MT6359 PMIC keys\")\n"
       "Cc: stable@vger.kernel.org\n")
