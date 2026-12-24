Subject: [PATCH 0/2] phy: mediatek: mipi-dsi: Add MT6789 support
To: Vinod Koul, Neil Armstrong (phy); Chunfeng Yun, Chun-Kuang Hu, Philipp Zabel (MediaTek PHY/DSI); Rob Herring, Krzysztof Kozlowski, Conor Dooley (DT)
Cc: Matthias Brugger, AngeloGioacchino Del Regno; linux-phy, dri-devel, devicetree, linux-mediatek, linux-arm-kernel, linux-kernel lists
(re-run scripts/get_maintainer.pl on the final patches before sending)
Base: v7.4-rc2 (rebase onto the subsystem's current -next before sending)
Depends on: nothing

This adds the MT6789 (Helio G99) MIPI D-PHY transmitter, used by the DSI
panel of the Daylight DC-1 tablet (MT8781, an MT6789 variant). It has
MT8183's register layout; the only difference is that the bandgap
low-pass filter stays off, as the boot firmware leaves it.

Patches:
  1. dt-bindings: phy: mediatek,dsi-phy: Add MT6789
  2. phy: mediatek: mipi-dsi: Add MT6789 support

Testing: on the DC-1 the PLL word for the panel's 672 Mbps per lane
matches the bootloader's bit for bit, and the DSI panel initialises from
cold at 60 and 120 Hz (TE GPIO 236-237 edges per 2 s, 46/46 boots with a
live panel).

Tool use: this series was written with an AI coding assistant
(Anthropic's Claude, in Claude Code). It wrote most of the code and the
changelogs, from the vendor kernel and boot-firmware state (GPL sources
and register dumps), the community port where credited, and
measurements on the device; it also ran the builds, checkpatch,
dt_binding_check/dtbs_check and the on-device tests listed above.
[ALEX] I have reviewed every patch, understand it, and tested it as
described; I take responsibility for it.
