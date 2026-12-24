Subject: [PATCH 0/5] soc: mediatek: mmsys, mutex: Add MT6789 support
To: Matthias Brugger, AngeloGioacchino Del Regno (MediaTek SoC); Chun-Kuang Hu, Philipp Zabel (mmsys/mutex); Rob Herring, Krzysztof Kozlowski, Conor Dooley (DT)
Cc: devicetree, linux-mediatek, linux-arm-kernel, linux-kernel lists
(re-run scripts/get_maintainer.pl on the final patches before sending)
Base: v7.4-rc2 (rebase onto the subsystem's current -next before sending)
Depends on: "clk: mediatek: Add MT6789 mmsys clock controller" (mediatek,mt6789-mmsys binding)

This adds MT6789 (Helio G99) support to the MediaTek mmsys and display
mutex drivers, part of bringing up the display of the Daylight DC-1 tablet
(MT8781, an MT6789 variant) from cold.

The mmsys routing follows MT8186's layout plus the DSC encoder; as on
MT8186, the OVL0 route only takes the OVL0 bits of OVL_CON. Patch 4
is a generic change behind a per-SoC flag: it lets output engines be set
in the mutex MOD register, where the MT6789 bootloader and the vendor
driver both put DSI0.

Patches:
  1. soc: mediatek: mmsys: Add MT6789 support
  2. dt-bindings: soc: mediatek: mutex: Add MT6789
  3. soc: mediatek: mmsys: Add MT6789 display routing
  4. soc: mediatek: mutex: Allow output engines in the MOD register
  5. soc: mediatek: mutex: Add MT6789 support

Testing: as part of the MT6789 display stack on the DC-1: the pipeline
(OVL, RDMA, DSC, DSI) lights the DSC panel from cold at 60 and 120 Hz,
blank/unblank works, TE GPIO 236-237 edges per 2 s, 46/46 boots with a
live panel.

Open questions for reviewers: whether the hardware actually needs DSI0 in
the mutex MOD register (patch 4) is unproven; it is what the bootloader
and the vendor driver program.

Tool use: this series was written with an AI coding assistant
(Anthropic's Claude, in Claude Code). It wrote most of the code and the
changelogs, from the vendor kernel and boot-firmware state (GPL sources
and register dumps), the community port where credited, and
measurements on the device; it also ran the builds, checkpatch,
dt_binding_check/dtbs_check and the on-device tests listed above.
[ALEX] I have reviewed every patch, understand it, and tested it as
described; I take responsibility for it.
