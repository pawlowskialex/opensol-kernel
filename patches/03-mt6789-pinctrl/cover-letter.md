Subject: [PATCH 0/2] pinctrl: mediatek: Add MT6789 pin controller
To: Linus Walleij (pinctrl); Sean Wang, Matthias Brugger, AngeloGioacchino Del Regno (MediaTek); Rob Herring, Krzysztof Kozlowski, Conor Dooley (DT)
Cc: Arseniy Velikanov; linux-gpio, devicetree, linux-mediatek, linux-arm-kernel, linux-kernel lists
(re-run scripts/get_maintainer.pl on the final patches before sending)
Base: v7.4-rc2 (rebase onto the subsystem's current -next before sending)
Depends on: nothing

This series adds the MediaTek MT6789 (Helio G99) pin controller, using the
Paris common code. It is needed to boot the Daylight DC-1 tablet (MT8781,
an MT6789 variant).

The binding is its own schema, like MT6878: 8 register ranges, 188 GPIOs,
MT8192-family drive strength (mA) and PUPD/R1R0 plus RSEL pull encodings.
Every MT6789 pin is a 2-16 mA (DRV_GRP4) pin, so the driver uses the common
mA drive mapping. The advanced drive fields of GPIO140/141/144/145 are
included. The pin function header goes with the SoC dtsi
(arch/arm64/boot/dts/mediatek/mt6789-pinfunc.h), as for MT6878/MT8196.

Patches:
  1. dt-bindings: pinctrl: mediatek: Add MT6789 pin controller
  2. pinctrl: mediatek: Add MT6789 pin controller driver

Testing: W=1, checkpatch --strict and dt_binding_check clean. Booted on a
DC-1 with v7.4-rc2 plus the MT6789 clock series and this series: the MSDC0
and MSDC1 pin states apply, microSD and the MT7902 SDIO Wi-Fi work.

Credit: the pin and register tables come from MediaTek's downstream driver
(Light Hsieh) as ported to mainline by Arseniy Velikanov, who did not post
them; this is stated in patch 2.

Tool use: this series was written with an AI coding assistant
(Anthropic's Claude, in Claude Code). It wrote most of the code and the
changelogs, from the vendor kernel and boot-firmware state (GPL sources
and register dumps), the community port where credited, and
measurements on the device; it also ran the builds, checkpatch,
dt_binding_check/dtbs_check and the on-device tests listed above.
[ALEX] I have reviewed every patch, understand it, and tested it as
described; I take responsibility for it.
