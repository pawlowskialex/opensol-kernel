Subject: [PATCH 0/6] arm64: dts: mediatek: Add the MT6789 display pipeline and the Daylight DC-1 panel
To: Matthias Brugger, AngeloGioacchino Del Regno (MediaTek); Rob Herring, Krzysztof Kozlowski, Conor Dooley (DT)
Cc: devicetree, linux-mediatek, linux-arm-kernel, linux-kernel lists
(re-run scripts/get_maintainer.pl on the final patches before sending)
Base: v7.4-rc2 (rebase onto the subsystem's current -next before sending)
Depends on: the MT6789 dtsi, power-domain, front-light and SMI/IOMMU DT patches, and every display binding (mmsys clocks, mmsys/mutex, MIPI-TX, drm/mediatek, NT36523 panel series)

This describes the display of the Daylight DC-1 tablet (MT8781, an MT6789
variant): the DISP power domain with mmsys and the DSI host, the panel
with its rotation and size, the TPS65132 bias supplies and the white front
light as backlight, and then the OVL/RDMA/color/DSC/DSI pipeline.

The DT is staged so that each step boots: first the boot framebuffer holds
the DISP domain and its clocks, so simpledrm keeps working while the
display drivers are not yet enabled; the pipeline is then added and
enabled. The last patch keeps the bootloader's splash identity-mapped in
the IOMMU (iommu-addresses) until the display driver takes over the
overlay engine.

Patches:
  1. arm64: dts: mediatek: mt6789: Add display power domain, mmsys and DSI
  2. arm64: dts: mediatek: mt8781-daylight-dc1: Describe the display panel
  3. arm64: dts: mediatek: mt8781-daylight-dc1: Keep the boot display powered
  4. arm64: dts: mediatek: mt6789: Add the display pipeline
  5. arm64: dts: mediatek: mt8781-daylight-dc1: Enable the display
  6. arm64: dts: mediatek: mt8781-daylight-dc1: Keep the boot splash mapped

Testing: dtbs_check 0. On the DC-1 simpledrm reads rotation and size from
the panel node and the console is upright; with the pipeline enabled the
panel lights from cold with DSC at 60 and 120 Hz, blank/unblank works,
TE GPIO 236-237 edges per 2 s, 46/46 boots with a live panel, and no IOMMU
faults with the splash mapping (up to 10 per boot without it).

Tool use: this series was written with an AI coding assistant
(Anthropic's Claude, in Claude Code). It wrote most of the code and the
changelogs, from the vendor kernel and boot-firmware state (GPL sources
and register dumps), the community port where credited, and
measurements on the device; it also ran the builds, checkpatch,
dt_binding_check/dtbs_check and the on-device tests listed above.
[ALEX] I have reviewed every patch, understand it, and tested it as
described; I take responsibility for it.
