Subject: [PATCH 0/13] dt-bindings: Add MediaTek MT6789 and the Daylight DC-1
To: Rob Herring, Krzysztof Kozlowski, Conor Dooley (DT); Matthias Brugger, AngeloGioacchino Del Regno (MediaTek)
Cc: subsystem maintainers of the touched schemas (serial, watchdog, i2c, nvmem, mmc, pwrap, ufs, phy, timer); devicetree, linux-mediatek, linux-arm-kernel, linux-kernel lists
(re-run scripts/get_maintainer.pl on the final patches before sending)
Base: v7.4-rc2 (rebase onto the subsystem's current -next before sending)
Depends on: nothing; the users are the MT6789 dtsi and DC-1 dts in the "arm64: dts: mediatek: Add MT6789 and the Daylight DC-1" series, which should go together with this one

This series adds the device tree bindings needed to boot the MediaTek
MT6789 (Helio G99) and the Daylight DC-1 tablet, which is built around the
MT8781, an MT6789 variant: a vendor prefix for Daylight Computer Co., the
board compatible ("daylight,dc-1", "mediatek,mt8781", "mediatek,mt6789"),
and MT6789 compatibles for blocks that work with existing drivers through
fallbacks.

Most patches are one-line compatible additions. Three describe more than a
compatible: the UFS host's reset lines (the driver already requests them by
name and pulses them before enabling the host controller), and the extra
clocks the MT6789 UFS host and MMC controllers need. Without the UFS crypto
and UniPro tick clocks the UniPro link times out.

Patches:
  1. dt-bindings: vendor-prefixes: Add Daylight Computer Co.
  2. dt-bindings: arm: mediatek: Add Daylight DC-1
  3. dt-bindings: timer: mediatek: Add MT6789 system timer
  4. dt-bindings: serial: mediatek,uart: Add MT6789
  5. dt-bindings: watchdog: mediatek,mtk-wdt: Add MT6789
  6. dt-bindings: i2c: i2c-mt65xx: Add MT6789
  7. dt-bindings: nvmem: mediatek: efuse: Add MT6789
  8. dt-bindings: mmc: mtk-sd: Add MT6789
  9. dt-bindings: soc: mediatek: pwrap: Add MT6789
 10. dt-bindings: ufs: mediatek,ufs: Add MT6789 and describe resets
 11. dt-bindings: phy: mediatek,ufs-phy: Add MT6789
 12. dt-bindings: ufs: mediatek,ufs: Describe the MT6789 clocks
 13. dt-bindings: mmc: mtk-sd: Describe the MT6789 clocks

Testing: checkpatch --strict and dt_binding_check clean. The DC-1 DT
written against these bindings passes dtbs_check with 0 findings and boots
v7.4-rc2 (plus the MT6789 clock and pinctrl series) to a full userspace:
8/8 CPUs, UFS root through ufshcd-mtk with the MT8183 fallback and the
described resets, both MSDC controllers (microSD with card detect, SDIO
Wi-Fi), MT6366 via pwrap, 0 probe failures and 0 deferred probes.

Tool use: this series was written with an AI coding assistant
(Anthropic's Claude, in Claude Code). It wrote most of the code and the
changelogs, from the vendor kernel and boot-firmware state (GPL sources
and register dumps), the community port where credited, and
measurements on the device; it also ran the builds, checkpatch,
dt_binding_check/dtbs_check and the on-device tests listed above.
[ALEX] I have reviewed every patch, understand it, and tested it as
described; I take responsibility for it.
