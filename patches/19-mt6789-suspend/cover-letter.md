Subject: [PATCH 0/2] arm64: dts: mediatek: Add MT6789 CPU idle states and DC-1 suspend-to-idle
To: Matthias Brugger, AngeloGioacchino Del Regno (MediaTek); Rob Herring, Krzysztof Kozlowski, Conor Dooley (DT)
Cc: devicetree, linux-mediatek, linux-arm-kernel, linux-kernel lists
(re-run scripts/get_maintainer.pl on the final patches before sending)
Base: v7.4-rc2 (rebase onto the subsystem's current -next before sending)
Depends on: the MT6789 dtsi series; applies on the DC-1 USB DT

The first patch adds the PSCI CPU_SUSPEND states of the MediaTek MT6789
(Helio G99) for CPU off and cluster off, with the stock DT's parameters
and latencies, as mainline does for MT8186. The MCUSYS/system idle states
are left out.

The second patch adds the stock s2idle state (10 ms entry/exit, a maximum
residency so the governors never pick it at runtime) to the board DT of
the Daylight DC-1 tablet (MT8781, an MT6789 variant). It goes into the
board file rather than the SoC dtsi because it needs the SPM firmware,
which the DC-1's boot chain always loads. With it the SPM runs the
suspend and, once unused clocks are off and the drivers release their
PLLs, reaches its deepest level (infra power-off, 32 kHz).

Patches:
  1. arm64: dts: mediatek: mt6789: Add CPU idle states
  2. arm64: dts: mediatek: mt8781-daylight-dc1: Add the suspend-to-idle state

Testing: dtbs_check and checkpatch --strict clean. On the DC-1 every CPU
spends 75-98 % of its idle time in cluster off; about 1 % of CPU_SUSPEND
calls return NOT_SUPPORTED (counted as rejected). s2idle with RTC and
power-key wake, at the SPM's deepest level (flags 0xf8001bff /
0x4001e06e). Suspend current went from 72 to about 30 mA as USB, panfrost
and the clock tree released their clocks, and to about 2 mA with the
Wi-Fi card powered off in suspend. The deepest level powers the infra
domain down, so drivers of blocks there must reprogram them on resume
(see the LVTS resume fix).

Tool use: this series was written with an AI coding assistant
(Anthropic's Claude, in Claude Code). It wrote most of the code and the
changelogs, from the vendor kernel and boot-firmware state (GPL sources
and register dumps), the community port where credited, and
measurements on the device; it also ran the builds, checkpatch,
dt_binding_check/dtbs_check and the on-device tests listed above.
[ALEX] I have reviewed every patch, understand it, and tested it as
described; I take responsibility for it.
