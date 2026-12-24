Subject: [PATCH 0/30] drm/mediatek: Add MT6789 display support
To: Chun-Kuang Hu, Philipp Zabel (drm/mediatek); David Airlie, Simona Vetter (drm); Rob Herring, Krzysztof Kozlowski, Conor Dooley (DT); Matthias Brugger, AngeloGioacchino Del Regno (MediaTek)
Cc: Jitao Shi (DSI); dri-devel, devicetree, linux-mediatek, linux-arm-kernel, linux-kernel lists
(re-run scripts/get_maintainer.pl on the final patches before sending)
Base: v7.4-rc2 (rebase onto the subsystem's current -next before sending)
Depends on: build: nothing; runtime: MT6789 mmsys/mutex (soc/mediatek), MT6789 MIPI-TX (phy), MT6789 IOMMU/SMI
Note: too large for one posting; plan is the generic fixes (13, 14, 20, 21-24) first, then the pipeline (1-19) and the DSI part (25-30)

This series brings up the display pipeline of the MediaTek MT6789 (Helio
G99) from cold, tested on the Daylight DC-1 tablet (MT8781, an MT6789
variant) with its 1200x1600 DSC panel. The bootloader leaves the pipeline
scanning out a splash (OVL0_2L cascaded into OVL0, DSI in video mode), so
much of the series is about taking over a running pipeline safely.

Pipeline: OVL (bypass shadow, drain on stop, and stopping the boot
loader's scanout before the first modeset), RDMA, a DSC encoder whose
registers and PPS are derived from the sink's drm_dsc_config, and the
mmsys main path. The DSI host completes the panel's DSC configuration
with the DSC helpers when the panel attaches (as msm does) and the CRTC
hands it to the DSC block; a configuration the encoder cannot handle
fails the atomic check. The gamma block has MT8195's 12-bit LUT layout (confirmed on the
hardware), so its binding uses the mediatek,mt8195-disp-gamma fallback
and needs no driver change. The DSC CON/MODE values now equal the
bootloader's (DSC 1.2 empty-flag select; MODE low half only). DSI: the
lane rate requested by the peripheral, DSC-compressed video, a
nanosecond-based D-PHY timing calculation, plain horizontal word counts,
and stopping a boot video stream at a frame end before the engine reset.

Generic fixes that apply to every MediaTek SoC and can be picked up on
their own: 13 (OVL IRQ returned IRQ_NONE after clearing a pending
interrupt, so the line got disabled), 14 (OVL interrupts left enabled by
the boot loader are disabled at probe, as RDMA already does), 20 (NULL
CRTC state dereference on frame-done during init), 21-24 (DSI:
interrupted wait taken as completion, unbounded busy wait in hard IRQ,
register access after a failed power-on, command mode after the engine
reset). The boot loader take-over itself (16) is MT6789 OVL driver data
and changes nothing on other SoCs.

Patches:
  1. dt-bindings: display: mediatek: dsi: Add MT6789
  2. dt-bindings: display: mediatek: ovl: Allow a boot framebuffer region
  3. dt-bindings: display: mediatek: ovl: Add MT6789
  4. dt-bindings: display: mediatek: ovl-2l: Add MT6789
  5. dt-bindings: display: mediatek: rdma: Add MT6789
  6. dt-bindings: display: mediatek: color: Add MT6789
  7. dt-bindings: display: mediatek: ccorr: Add MT6789
  8. dt-bindings: display: mediatek: aal: Add MT6789
  9. dt-bindings: display: mediatek: gamma: Add MT6789
 10. dt-bindings: display: mediatek: postmask: Add MT6789
 11. dt-bindings: display: mediatek: dither: Add MT6789
 12. dt-bindings: display: mediatek: dsc: Add MT6789
 13. drm/mediatek: ovl: Do not report acknowledged interrupts as unhandled
 14. drm/mediatek: ovl: Disable the interrupts left on by the boot loader
 15. drm/mediatek: ovl: Add MT6789 support
 16. drm/mediatek: ovl: Stop a scanout left by the boot loader on MT6789
 17. drm/mediatek: rdma: Add MT6789 support
 18. drm/mediatek: Add MT6789 DSC encoder support
 19. drm/mediatek: Add MT6789 support
 20. drm/mediatek: crtc: Ignore frame-done before the CRTC has a state
 21. drm/mediatek: dsi: Don't treat an interrupted wait as completion
 22. drm/mediatek: dsi: Bound the busy wait in the interrupt handler
 23. drm/mediatek: dsi: Don't touch the hardware when power-on failed
 24. drm/mediatek: dsi: Start in command mode after the engine reset
 25. drm/mediatek: dsi: Use the lane rate requested by the peripheral
 26. drm/mediatek: dsi: Support DSC-compressed video streams
 27. drm/mediatek: dsi: Add the nanosecond-based D-PHY timing calculation
 28. drm/mediatek: dsi: Add plain horizontal word counts for video mode
 29. drm/mediatek: dsi: Stop a boot video stream at a frame end before the reset
 30. drm/mediatek: dsi: Add MT6789 support

Testing: on the DC-1 the panel lights from cold with DSC at 60 and 120 Hz,
blank/unblank works, TE GPIO 236-237 edges per 2 s, 46/46 boots with a
live panel (before patches 20 and 30, about one boot in ten hit the NULL
dereference or the stuck OVL).
[ALEX] Re-test after the 2026-11-24 rework (14, 16, 18, 26: take-over in
the OVL driver, OVL interrupts masked at probe, DSC config completed by
the DSI host): cold boot, DSC picture, both modes, blank/unblank. With the current DSC values the encoder
reads back CON = 0x00014001 and MODE = 0x00010101, as the bootloader
programs them (TE 237 / 2 s). Gamma: on the hardware the LUT SRAM behaves
as MT8195's (even entries absolute, odd entries differences); with the
old MT8183 fallback the desktop's gamma ramp scrambled the colours.

Credit: the mechanism of patch 29 (stuck OVL after clearing OVL_EN
mid-fetch, frame-end stop in hard IRQ context) was worked out by the
dc-1-pmos community port (github.com/denysvitali/dc-1-linux-kernel);
stated in the patch. Several patches were written from that port's
analysis of the vendor driver.

Open questions for reviewers: patch 15's drain on stop polls for 100 ms
and then clears OVL_EN anyway, which can leave the OVL stuck if a layer
still fetches. With patch 29 the drain no longer times out in testing, but
it should rather fail safe or reset the OVL; suggestions welcome.
[ALEX] Visual check of the gamma LUT with GNOME's ramp and night light is
still open.

Tool use: this series was written with an AI coding assistant
(Anthropic's Claude, in Claude Code). It wrote most of the code and the
changelogs, from the vendor kernel and boot-firmware state (GPL sources
and register dumps), the community port where credited, and
measurements on the device; it also ran the builds, checkpatch,
dt_binding_check/dtbs_check and the on-device tests listed above.
[ALEX] I have reviewed every patch, understand it, and tested it as
described; I take responsibility for it.
