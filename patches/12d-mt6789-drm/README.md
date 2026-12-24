# MT6789 display pipeline and DSI host (12d)

To: drm/mediatek (Chun-Kuang Hu, Philipp Zabel), DT, dri-devel.

1–12: bindings (DSI; OVL `memory-region` for the boot framebuffer; OVL,
OVL-2L, RDMA, COLOR, CCORR, AAL, GAMMA, POSTMASK, DITHER, DSC compatibles)
13. drm/mediatek: ovl: Do not report acknowledged interrupts as unhandled (fix)
14. drm/mediatek: ovl: Disable the interrupts left on by the boot loader
    (fix, all SoCs; new 2026-11-24, at probe before request_irq, as RDMA)
15. drm/mediatek: ovl: Add MT6789 support (bypass shadow, drain on stop)
16. drm/mediatek: ovl: Stop a scanout left by the boot loader on MT6789
    (replaces "crtc: Stop the pipeline head before routing", 2026-11-24)
17. drm/mediatek: rdma: Add MT6789 support
18. drm/mediatek: Add MT6789 DSC encoder support (registers + PPS from the
    sink's drm_dsc_config, handed over through DDP ops)
19. drm/mediatek: Add MT6789 support (mmsys data, main path)
20. drm/mediatek: crtc: Ignore frame-done before the CRTC has a state (fix,
    all SoCs; found with the post-mortem tracing, `docs/tracing.md`)
21–24. drm/mediatek: dsi: generic fixes (interrupted wait, bounded IRQ busy
wait, no hardware access after failed power-on, command mode after reset)
25. drm/mediatek: dsi: Use the lane rate requested by the peripheral
26. drm/mediatek: dsi: Support DSC compressed video streams (completes the
    DSC config at attach)
27. drm/mediatek: dsi: Add the nanosecond-based D-PHY timing calculation
28. drm/mediatek: dsi: Add plain horizontal word counts for video mode
29. drm/mediatek: dsi: Stop a boot video stream at a frame end before the
    reset (in every installed kernel since the display work; missing from
    this directory until the 2026-11-18 re-export; moved before the MT6789
    support 2026-12-17 (review), which now sets `has_frame_done_int`)
30. drm/mediatek: dsi: Add MT6789 support

**Review rework (2026-11-24), not yet
booted:**

- Boot take-over out of shared code: the old 15 stopped `ddp_comp[0]` and
  cleared its background in `mtk_crtc_ddp_hw_init()` for every SoC. Now 16
  does it in the MT6789 OVL (pdata `stop_boot_scanout`), from
  `mtk_ovl_clk_enable()`: the CRTC enables the clocks before it routes and
  resets, and an OVL is only still enabled there if LK left it so. Same
  register writes as before (drain, OVL_EN off, BGCLR_SEL_IN off); the 12b
  route mask no longer clears OVL0_2L's cascade bits (OVL_CON stays 0x9
  until DISP powers off).
- 14 (new): OVL INTEN/INTSTA cleared at probe with the clock briefly on,
  before the IRQ is requested (RDMA does that already). Also covers OVL0_2L,
  which is never bound. 13 stays (correct on its own). 20 stays: the window
  is closed for OVL/RDMA heads, but ETHDR (ovl_adaptor head, MT8195) does
  not mask at probe; its changelog says so.
- DSC: the DSI host completes the panel's config at attach (msm's
  `dsi_populate_dsc_params()` model, DSC 1.2a first-line BPG offset as i915),
  the word count uses the completed `slice_chunk_size`, and the CRTC hands the
  config from the output (`get_dsc_config`) to the DSC block
  (`set_dsc_config`). No OF-graph walk to the panel. An unsupported config
  fails `mode_valid()` (atomic check) instead of falling back to relay.
  Registers and PPS verified identical to the previous driver (harness).
- `Fixes:` corrected: 13 → 119f5173628a (the IRQ_NONE return is in the
  original driver), 20 → b74d921b900b (registering the vblank callback at
  CRTC creation opened the window). 21 uses `read_poll_timeout_atomic()`.
  27 cites the D-PHY minimums next to MediaTek's values. Binding changelogs
  (1, 3, 4, 12) argue from hardware differences.

**Gamma (2026-11-18): no driver patch any more.** MT6789's gamma block has
the MT8195 LUT layout, so the binding (patch 7) gives it the
`mediatek,mt8195-disp-gamma` fallback (like MT8188) and the DT uses it; the
former "gamma: Add MT6789 without a gamma LUT" (relay only) is dropped.
Evidence: the vendor driver runs MT6789 in `gamma_data_mode` 2
(HW_12BIT_MODE_12BIT: 4 banks × 256, R/G in the 0x700 window, B in 0xB00,
bank register 0x100 with the 12-bit bit 2), the factory DT says
`gamma_data_mode = <2>`, and on opensol103 the SRAM behaves as MT8195's:
even entries absolute, odd entries the difference to the previous one
(writing 0x004004 to an odd entry reads back as the even entry + 4, writing
0xc06c06 as + 6, i.e. only the low bits of a difference are kept), CFG
0x102 (LUT on), BANK 0x7. The earlier scrambled colours came from the
MT8183 layout (512 × 10 bit) of the old fallback. The owner's visual check
of GNOME's ramp: fine. Night light: closed 2026-11-20: the DC-1 panel is black and white (reflective), so there is no colour to check; night light only lowers G/B, which shows as a darker image with fewer grey levels (owner saw exactly that; the LUT in the hardware matched mutter's 2267 K ramp, `scripts/tools/gamma-lut.py`).

**DSC (2026-11-18, patch 17):** CON now gets the DSC 1.2 empty-flag select
(bits 15:14 = 1, from the vendor driver's `DSC_EMPTY_FLAG_SEL`, set for
`ver == 2`) instead of the community's bit 7 (which doesn't stick), and only
MODE bits 15:0 are written (the vendor masks 0xffff). On opensol103 CON =
0x00014001 and MODE = 0x00010101, identical to LK's (`reports/2026-11-12/
lk-display-regs.txt`); TE 237.

Needs 12b (mmsys/mutex), 12c (PHY), 11 (IOMMU) at runtime. Too large for one
posting: send the generic fixes (13, 14, 20, 21–24) first, then pipeline
(1–19) and DSI (25–30). Patches 13–19 and 21–29 were written by subagents from the
community port's analysis (`docs/display.md`) and need careful review.

Known weak spot (2026-11-13, `docs/tracing.md`): 15's "drain on stop" polls
100 ms and then clears `OVL_EN` anyway, which can leave the OVL stuck if a
layer still fetches. With patch 29 (stop the boot video stream at a frame
end before the DSI reset) the drain no longer times out in testing; 15
should still fail safe (or reset the OVL) instead of clearing `OVL_EN` on a
busy engine.
