# 27: mtk-pmic-keys: long-press reset bits of MT6357/MT6358/MT6359

Generator: `patches/make-pmic-keys-v1.py` (on v7.4-rc2). One patch:

1. Input: mtk-pmic-keys - Fix the long-press reset bits of MT6357/8/9
   (`Fixes:` 994673dc6657, 297770ec5c93, bc25e6bf032e, all verified on
   GitHub; `Cc: stable`).

## The bug

Mainline describes the long-press reset controls of MT6357, MT6358 (and
MT6366, which the DC-1 has) and MT6359 with the MT6397 bit positions:
power key reset enable BIT(6), home key BIT(5), duration GENMASK(9, 8).
These PMICs have them where MT6331 does: BIT(9), BIT(8), GENMASK(13, 12).
Sources: MediaTek's LK (`platform/mediatek/common/pmic/mt6358/
mt6358_psc.c`: `RG_PWRKEY_KEY_MODE` bit 8, `RG_PWRKEY_RST_EN` bit 9) and
the vendor `mtk-pmic-keys.c` (HelloVolla/android_kernel_volla_mt6789:
MT6357/MT6358/MT6359/MT6366 `PWRKEY_RST_SHIFT` 9, `HOMEKEY_RST_SHIFT` 8,
`RST_DU_SHIFT` 12). MT6357's home key additionally had its key index
(`MTK_PMIC_HOMEKEY_INDEX` = 1) as its reset enable mask.

Effect: probing clears the real enable bits (inside the wrong duration
mask) and sets reserved ones, so the long-press reset the bootloader set
up stops working, and `mediatek,long-press-mode` can't enable it. On the
DC-1 (opensol116, `mediatek,long-press-mode = <1>`, `power-off-time-sec =
<0>`): TOP_RST_MISC (PMIC 0x14c, read through the pwrap regmap debugfs)
= 0x0005, bit 9 clear — holding the power key won't reset a hung tablet.

First seen in the Advan X1 MT6789 port's tree (2026-11-22, its commit
"fix MT6358/MT6366 PMIC long-press HW reset bits"); checked here against
the vendor sources and the live register (2026-11-24).

## State

Generator: 10+/9−, checkpatch --strict clean apart from the
unknown-commit warnings of the local tree. In the integration since
42c4a445c; installed with opensol117 (2026-11-24). **Hardware-tested:**
TOP_RST_MISC = 0x0225 (bit 9 set; bit 5, which the old mask cleared, as
the bootloader left it); the owner held the power key on a running tablet
and it hard-reset (2026-11-24 19:02: the previous boot's journal stops
mid-run, no shutdown), the first time since our kernels took over.
