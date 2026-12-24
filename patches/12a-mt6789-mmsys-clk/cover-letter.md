Subject: [PATCH 0/2] clk: mediatek: Add MT6789 mmsys clock controller
To: Michael Turquette, Stephen Boyd (clk); Matthias Brugger, AngeloGioacchino Del Regno (MediaTek); Rob Herring, Krzysztof Kozlowski, Conor Dooley (DT)
Cc: Arseniy Velikanov; linux-clk, devicetree, linux-mediatek, linux-arm-kernel, linux-kernel lists
(re-run scripts/get_maintainer.pl on the final patches before sending)
Base: v7.4-rc2 (rebase onto the subsystem's current -next before sending)
Depends on: "clk: mediatek: Add MT6789 clock controllers" (v3)

This adds the MT6789 (Helio G99) mmsys clock controller: the binding with
its CLK_MM_* IDs and the clock driver. It is the mmsys part of Arseniy
Velikanov's v2 MT6789 clock series, which v3 left out so that it could go
with the display work; the display pipeline, the DISP power domain and the
domains nested under it all need these clocks. Tested on the Daylight DC-1
tablet (MT8781, an MT6789 variant).

Patches:
  1. dt-bindings: arm: mediatek: mmsys: Add MT6789
  2. clk: mediatek: Add MT6789 mmsys clock controller

Testing: checkpatch --strict (only the usual MAINTAINERS note for a new
file covered by drivers/clk/mediatek/), dt_binding_check, dtbs_check 0. On
the DC-1 the mmsys clocks register and the panel stays lit on the
bootloader's pipeline; the display pipeline then initialises from cold
on them (DSC panel at 60 and 120 Hz, 46/46 boots with a live panel).

Credit: both patches are Arseniy Velikanov's v2 code, with his authorship
and Signed-off-by kept; the AI assistance described below applies to the
changes made on top of his v2.

Tool use: this series was written with an AI coding assistant
(Anthropic's Claude, in Claude Code). It wrote most of the code and the
changelogs, from the vendor kernel and boot-firmware state (GPL sources
and register dumps), the community port where credited, and
measurements on the device; it also ran the builds, checkpatch,
dt_binding_check/dtbs_check and the on-device tests listed above.
[ALEX] I have reviewed every patch, understand it, and tested it as
described; I take responsibility for it.
