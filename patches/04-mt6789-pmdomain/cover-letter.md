Subject: [PATCH 0/5] pmdomain: mediatek: Add MT6789 power domains
To: Ulf Hansson (pmdomain); Matthias Brugger, AngeloGioacchino Del Regno (MediaTek); Lee Jones (mfd binding); Rob Herring, Krzysztof Kozlowski, Conor Dooley (DT)
Cc: linux-pm, devicetree, linux-mediatek, linux-arm-kernel, linux-kernel lists
(re-run scripts/get_maintainer.pl on the final patches before sending)
Base: v7.4-rc2 (rebase onto the subsystem's current -next before sending)
Depends on: patches 1-4: nothing; patch 5 (DT): the MT6789 clock series (clock IDs) and the MT6789 dtsi series

This series adds the 15 SCPSYS power domains of the MediaTek MT6789 (Helio
G99): MD, CONN, MFG0-3, ISP, IPE, VDEC, VENC, DISP, AUDIO and the three CAM
domains. Tested on the Daylight DC-1 tablet (MT8781, an MT6789 variant).

The INFRACFG bus protection registers sit at the MT8192 offsets, so those
definitions are reused, and the DT uses access-controllers rather than the
deprecated mediatek,infracfg. The driver needs no new options.

The DT patch only describes MD, CONN, MFG0-3 and AUDIO. DISP and the
domains nested under it reference mmsys clocks, which come with the
display series; describing them earlier would make the whole controller
defer.

Patches:
  1. dt-bindings: power: mediatek: Add MT6789 power controller
  2. dt-bindings: mfd: mediatek: mt8195-scpsys: Add MT6789
  3. pmdomain: mediatek: Add MT6789 power domains
  4. arm64: dts: mediatek: mt6789: Add power domains
  5. arm64: dts: mediatek: mt8781-daylight-dc1: Supply the GPU power domains

Testing: checkpatch --strict, dt_binding_check and dtbs_check clean. On
the DC-1: 0 deferred probes; MFG0-3 power on for each GPU job under
panfrost and off again at runtime suspend; AUDIO, CONN and MD stay off.
PWR_STATUS (0x16c/0x170) and the SRAM PDN/ACK bits (8 and 12) were checked
against the hardware.

Credit: the domain table is based on the dc-1-pmos community port (Denys
Vitali, github.com/denysvitali/dc-1-linux-kernel), rewritten in mainline
style; all 15 domains and 22 bus-protection steps were compared field by
field against it.

Open questions for reviewers: the community port waits 100 us after the
power ack; this series drops that delay because MediaTek's MT6781
sequences have none. If MFG power-on ever proves flaky, that is the first
suspect.

Tool use: this series was written with an AI coding assistant
(Anthropic's Claude, in Claude Code). It wrote most of the code and the
changelogs, from the vendor kernel and boot-firmware state (GPL sources
and register dumps), the community port where credited, and
measurements on the device; it also ran the builds, checkpatch,
dt_binding_check/dtbs_check and the on-device tests listed above.
[ALEX] I have reviewed every patch, understand it, and tested it as
described; I take responsibility for it.
