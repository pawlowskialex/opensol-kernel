Subject: [PATCH 0/2] arm64: dts: mediatek: mt8781-daylight-dc1: Add the battery fuel gauge
To: Matthias Brugger, AngeloGioacchino Del Regno (MediaTek); Rob Herring, Krzysztof Kozlowski, Conor Dooley (DT)
Cc: devicetree, linux-mediatek, linux-arm-kernel, linux-kernel lists
(re-run scripts/get_maintainer.pl on the final patches before sending)
Base: v7.4-rc2 (rebase onto the subsystem's current -next before sending)
Depends on: the MT6789 dtsi series and the DC-1 input series (i2c7 controller node); applies on the DC-1 audio DT

Two DT patches for the Daylight DC-1 tablet (MT8781, an MT6789 variant)
that need no driver change. The first enables the MT6366 PMIC AUXADC,
which mt6359-auxadc already supports. The second adds the battery pack's
TI BQ78Z100 gauge on i2c7 (50 kHz, the stock value), which mainline
bq27xxx already handles as ti,bq78z100.

The gauge only answers with VCN33 on: without it the gauge NAKs every
transfer while another device on the same bus still answers. The stock
firmware keeps the rail at 3.3 V, the bootloader leaves it off, so the DT
makes it always-on. What VCN33 feeds on the board is not known without a
schematic; the DT comment says so. No monitored-battery is given: the
driver has no data-memory support for this chip, so a battery node would
only print a warning.

Patches:
  1. arm64: dts: mediatek: mt8781-daylight-dc1: Enable the PMIC AUXADC
  2. arm64: dts: mediatek: mt8781-daylight-dc1: Add the battery fuel gauge

Testing: checkpatch --strict clean, CHECK_DTBS 0 findings. On the DC-1
the bq78z100-0 power supply reports Full, 96 %, 4.167 V, 26.7 C, 4 cycles,
full charge 7810 mAh (design 7800 mAh), health Good; the matching thermal
zone reads 26.7 C and UPower shows the battery; no new warnings. With the
ADC enabled, the accelerometer stays iio:device0.

Tool use: this series was written with an AI coding assistant
(Anthropic's Claude, in Claude Code). It wrote most of the code and the
changelogs, from the vendor kernel and boot-firmware state (GPL sources
and register dumps), the community port where credited, and
measurements on the device; it also ran the builds, checkpatch,
dt_binding_check/dtbs_check and the on-device tests listed above.
[ALEX] I have reviewed every patch, understand it, and tested it as
described; I take responsibility for it.
