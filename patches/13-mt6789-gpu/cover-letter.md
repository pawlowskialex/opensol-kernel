Subject: [PATCH 0/7] arm64: mediatek: Enable the MT6789 Mali-G57 GPU
To: Boris Brezillon, Steven Price (panfrost); Michael Turquette, Stephen Boyd (clk); Matthias Brugger, AngeloGioacchino Del Regno (MediaTek); Rob Herring, Krzysztof Kozlowski, Conor Dooley (DT)
Cc: Adrián Larumbe (panfrost runtime PM); David Airlie, Simona Vetter; dri-devel, linux-clk, devicetree, linux-mediatek, linux-arm-kernel, linux-kernel lists
(re-run scripts/get_maintainer.pl on the final patches before sending)
Base: v7.4-rc2 (rebase onto the subsystem's current -next before sending)
Depends on: patches 1-5: nothing; the GPU clock changes in the MT6789 clock series (v3) rely on patch 1; DT patches 6-7: the MT6789 clock, power-domain and dtsi series

This enables the Mali-G57 MC2 of the MediaTek MT6789 (Helio G99) with
panfrost, tested on the Daylight DC-1 tablet (MT8781, an MT6789 variant).
No panfrost change is needed for MT6789 itself: its data would be
field-for-field identical to MT8370's, so the binding uses the
mediatek,mt8370-mali fallback. VGPU and VSRAM_GPU are coupled through
mtk-regulator-coupler (patch 3); MFG0 takes vsram_gpu and MFG1 vgpu, as on
mt8186-corsola. The OPP table covers 390-1100 MHz at 675-900 mV.

Patch 1 is a generic clk fix: the MFG mux notifier saves the hardware
parent before a rate change and restores it afterwards, which undoes a
reparent the core makes in the same transaction. MT8186/MT8188 firmware
already leaves the mux on MFGPLL, so it does not show there; on MT6789 the
GPU stayed on mfg_ref_sel at every OPP.

Patches 4 and 5 are generic panfrost changes for GPU_PM_CLK_DIS /
GPU_PM_VREG_OFF users (MediaTek only) and go to dri-devel separately from
the MT6789 enablement, coordinated with Adrián Larumbe's panfrost runtime
PM work. Patch 4 drops the clock prepare in system suspend: on MediaTek a
prepared clock keeps its PLL powered, and MFGPLL kept the SPM from its
deepest suspend level. Patch 5 is optional ([ALEX] decide whether to
send it): it drops the OPP table's supply vote in runtime suspend, so
the GPU rails turn off while the GPU idles. It is safe because every
board using GPU_PM_VREG_OFF also gives that rail to the GPU's top power
domain as domain-supply or keeps it always-on (checked across all mainline
MediaTek DTs).

Patches:
  1. clk: mediatek: mux: Keep the parent chosen during a rate change
  2. dt-bindings: gpu: mali-bifrost: Add MT6789
  3. soc: mediatek: mtk-regulator-coupler: Add support for MT6789
  4. drm/panfrost: Unprepare the clocks in system suspend
  5. drm/panfrost: Drop the GPU supply in runtime suspend (optional)
  6. arm64: dts: mediatek: mt6789: Add GPU
  7. arm64: dts: mediatek: mt8781-daylight-dc1: Enable the GPU

Testing: on the DC-1 panfrost binds (id 0x9093, shader_present 0x5) with
0 deferred probes, MFG0-3 power on per job and off at runtime suspend. A
fixed GL load renders with a correct readback pixel and its frame time
scales as 1/f: p50 x MHz = 34.9k-35.4k at 390, 545, 812 and 1100 MHz, the
GPU mux reads MFGPLL in hardware, MAINPLL stays at 2184 MHz. Patch 4:
s2idle reaches the deepest SPM level (flags 0xf8001bff / 0x4001e06e),
GPU renders before and after, suspend current 42-44 -> about 30 mA.
Patch 5: vgpu and vsram_gpu off while MFG0-3 are off, vgpu at 900 mV while
rendering at 1100 MHz; 100 frames each with 60 and 120 ms gaps (every
frame resumes the GPU) all correct; about 0.5-0.8 ms more per resume from
runtime suspend; s2idle still at the deepest level.

Tool use: this series was written with an AI coding assistant
(Anthropic's Claude, in Claude Code). It wrote most of the code and the
changelogs, from the vendor kernel and boot-firmware state (GPL sources
and register dumps), the community port where credited, and
measurements on the device; it also ran the builds, checkpatch,
dt_binding_check/dtbs_check and the on-device tests listed above.
[ALEX] I have reviewed every patch, understand it, and tested it as
described; I take responsibility for it.
