# Display series (12): working notes

Started 2026-11-12. Current state: docs/dev-loop.md. Orientation
background: `docs/orientation.md`.

## Plan

| Part | Content | State |
|---|---|---|
| 1 | mmsys clocks (Arseniy's v2 driver), mmsys compatible, DISP power domain, mdpsys/mmsys/MIPI-TX/DSI nodes (DSI and MIPI-TX disabled), panel node with `rotation`/`width-mm`/`height-mm`, TPS65132, `simple-framebuffer` → `panel` phandle; touch/pen inverted into the panel frame | ✅ hardware-tested (opensol18) |
| 2 | MIPI-TX driver (MT6789 data), DSI driver data, mmsys routing + mutex data, DDP component compatibles, DRM path, NT36523N panel driver entry; cold init | Not started |

Generators: `patches/make-display-v1.py` (kernel + bindings, based on
`opensol/02-mt6789-clk` because it extends 02's clock files) and the last two
commits of `patches/make-dts-m2.py`. Config: `configs/dc1-display.config` =
`dc1-m2.config` + `CONFIG_COMMON_CLK_MT6789_MMSYS=y`.

## Decisions (part 1)

- **IOMMU: needed after all (revised in part 2).** The community DT has every
  display `iommus` commented out and scans out of CMA below 4 GiB. That only
  works because it hacks `mtk-smi.c` to clear `MMU_EN` on larbs 0/1 after
  every DISP power-up ("power loss resets MMU_EN to one on MT6789"), and
  links OVL to its larb. Mainline's SMI driver only ever *sets* `MMU_EN` for
  ports an IOMMU client claims, so physical scanout survives only until the
  first DISP power cycle (genpd idling the domain, or a screen blank). The
  upstream path is the M4U + SMI (series 11) before or with the DRM data.
- **DISP power-domain clocks follow MT8186** (MT6789's sibling): basic
  `disp`, `mdp`, then `subsys-*` SMI clocks, plus MDP SMI0 from the vendor
  table. The community node listed `mdp` after the subsys clocks, which the
  mainline driver (it splits by count, basic first) would have mis-assigned.
- **mmsys has no `power-domains`,** as on MT8186: DISP needs mmsys clocks, so
  the reverse dependency would be a probe cycle.
- **Compatibles:** `mediatek,mt6789-dsi` and `mediatek,mt6789-mipi-tx` stand
  alone (no fallback): the DSI has no shadow-register control (unlike MT8186)
  and the MIPI-TX lane/PLL bias setup differs from MT8183.
- **Panel compatible:** `daylight,dc-1-sharp-nt36523n` with fallback
  `novatek,nt36523n`, following `lenovo,j606f-boe-nt36523w`. Single DSI link,
  so `port`, not `ports`. Extra supplies `avdd-supply`/`avee-supply` (TPS65132
  outputs), required only for this variant.
- **Panel reset is described `GPIO_ACTIVE_LOW`** (physical RESX); the
  community used ACTIVE_HIGH with a driver that inverts. The mainline driver
  requests it `GPIOD_OUT_HIGH` (asserted) at probe, so binding the panel
  driver resets the panel. Matters for part 2, not part 1 (DSI disabled, so no
  panel device).

## Measurements

### TPS65132 (I²C2 @0x3e), 2026-11-12 on opensol16

- Reads need a **repeated start** (write register, then read in one
  transaction; `scripts/tools/i2c-regs.py` or SMBus byte-data). A write, STOP,
  then a read returns 0x00 for every register.
- Values as LK leaves them: VPOS (0x00) = 0x0e, VNEG (0x01) = 0x0e, i.e.
  ±5.4 V; DISP (0x03) = 0x03; CONTROL (0xff) = 0x00.
- So the community's "VPOS/VNEG read 0x1f" and "CONTROL reads 0x7f" did not
  reproduce. The DT pins both rails at 5.4 V.

### LK's live pipeline (opensol16, `reports/2026-11-12/lk-display-regs.txt`)

Read with `scripts/tools/mmio-dump.py` (32-bit `/dev/mem` loads; only safe
while DISP is powered).

- **Layers (2026-11-18):** OVL0_2L layer 0 holds LK's logo; OVL0 layer 1
  (`0xff02d000`, pitch 4800, per-pixel alpha) holds the "not verified"
  (orange state) warning on top. U-Boot draws on the logo layer and
  switches the layers above it off (`uboot/README.md` stage 7); the old
  stub's detection picked the warning layer (alpha 0xff needed there).
- **Path:** OVL0_2L (layer 0 at `0xfe8c1000`, the splash buffer) → OVL0
  (`MMSYS_OVL_CON` 0xf04 = 0x9, OVL0_2L cascaded into OVL0) → RDMA0
  (0xf18 = 0x1, 0xf28 = 0) → COLOR0 (0xf0c = 0x1) → CCORR0 → AAL0 → GAMMA0 →
  POSTMASK0 → DITHER0 (all EN = 1) → DSC0 (0xf20 = 0x4) → DSI0 (0xf38 = 0x2,
  0xf30 = 0x2).
- **DSC is on** (DSC0 CON = 0x00014001). DSI `SIZE_CON` = 0x06400190
  (1600 lines × 400 pixels, i.e. 1200 / 3), `PSCTRL` word count 1200.
- **DSI timing:** VSA 2, VBP 6, **VFP 1716**, VACT 1600; HSA/HBP/HFP word
  counts 52/172/80. VFP is 1716 = 2 × 1662 − (2 + 6 + 1600): the 120 Hz panel
  timing with the vertical total doubled, which gives about 60 Hz.
- **MIPI-TX:** PLL on (`PLL_CON1` bit 4), PCW 0x67627627, posdiv /4 →
  **672 Mbps per lane**; `LANE_CON` = 0x80; `PLL_CON4` = 0x00ff12e0;
  `SW_CTRL_CON4` (0x60) = 0; all five `*_SW_CTL_EN` = 0 (lanes driven by the
  controller).
  - The community driver writes `LANE_CON` 0x3fff0180/0x3fff0080 and sets
    `SW_CTRL_CON4` bit 8; LK leaves neither. Check before copying.
  - **Correction:** the community DRM driver also runs **DSC** (a real
    encoder hard-coded for 1200×1600, 8 bpc → 8 bpp, slices 2 × 600 × 20;
    `mtk_ddp_comp.c` in `fwd/v7.4-rc2`), with the same doubled-VFP 60 Hz
    mode. The "772.5 Mbps" in the community notes is not what it drives.
    Mainline's MediaTek DSC component is relay-only, so DSC is new work.
- **mmsys clock gates:** CG0 = 0xfe848040, CG1 = 0xfffffbfe (set = gated): all
  pipeline gates above, SMI, DSI0 and the DSI clock domain are on.
- **Mutex 0** enabled (0x20 = 1), MOD = 0x167b7, SOF = 0x41.

## Command line

LK keeps the boot.img header command line but drops its first 20 bytes (see
`docs/orientation.md`). The dtbswap stub
(`dc-1-pmos-fork/boot/dtbswap/main.c`, `extra_args`) appends
`pd_ignore_unused clk_ignore_unused regulator_ignore_unused
mtk_cmdq_mailbox.jagar_mt6789_probe_stage=4 cma=256M@0-4G` to LK's command
line. The first three are what keep the DISP
domain, the mmsys gates and the TPS65132 rails on while nothing claims them.

## Hardware test: opensol17 (part 1)

Kernel `opensol17`, built from m2-integration `7394fa690` with
`configs/dc1-display.config`.

**Before booting:** delete the pen line from
`/etc/udev/rules.d/91-opensol-input.rules` (this tree no longer inverts the
pen in DT; see `docs/orientation.md`).

**Hang risk: low, but not zero.** If the mmsys or mdpsys clock provider never
registers, the whole SCPSYS controller defers, and UFS (root) waits on it, so
the boot would stall in the initramfs. Everything else added is either
disabled (DSI, MIPI-TX) or only parsed (the panel node).

**Expected:**
- boot console upright on the glass (fbcon takes the rotation hint from the
  connector's panel orientation);
- `/sys/kernel/debug/dri/*/state` or `modetest -c`: the simpledrm connector
  has `panel orientation` = Upside Down and 160 × 213 mm;
- `genpd` summary lists `disp` on; mmsys/mdpsys clocks in `clk_summary`;
- TPS65132 registers two regulators at 5.4 V, panel stays lit (TE on GPIO83
  keeps toggling);
- **desktop probably upside down** while the `dc1-orientation` bridge runs:
  it sets logical transform 2, and mutter now adds the panel's 180° on top.

**Then check** (one action at a time with the owner):
1. stop the bridge, set logical transform 0: desktop upright?
2. mutter's own auto-rotation (bridge stopped): does it double-rotate with the
   display-frame mount matrix (iio-sensor-proxy says `bottom-up` when upright)?
3. touch and pen in upright portrait.

### opensol17 result (2026-11-12)

Booted. simpledrm up at 0.10 s, nothing deferred, panel live (TE 236 edges /
2 s; DISP status bit 21 set). Mutter: "Unknown 10"" (size from the panel
node), panel orientation applied. The orientation consequences (desktop, pen,
console) are in `docs/orientation.md`, "With the panel described".

- **DISP is `KEEP_DEFAULT_OFF` in series 04,** so scpsys warns "A default off
  power domain has been ON" and genpd records it off without touching the
  hardware. Harmless now. Revisit with part 2: MT8186's DIS domain is not
  default-off, and the boot firmware always leaves it on here.

### opensol18 (2026-11-12): did not boot, no trace

opensol17 + `CONFIG_FRAMEBUFFER_CONSOLE_ROTATION=y` + touch/pen
`touchscreen-inverted-x/y`. LK used slot b's one try and was back in slot a
within ~50 s; the owner saw no console from it; no journal entry, pstore
empty. So it died before root, probably before fbcon took over.

Ruled out:
- **Image alignment:** `bootimg.py` aligns DTB and kernel to 8 bytes, and the
  stub copies the kernel byte by byte to `0x44000000`.
- **fbcon rotation in general:** the same tree with PL011 added (`qemu18`)
  boots in QEMU virt with a `simple-framebuffer` + rotated `panel` node
  (`scripts/tests/qemu-simplefb-panel.sh`), with the panel's hint, with
  `fbcon=rotate:2`, and with LK's 4864-byte stride: simpledrm and the rotated
  console come up, then the expected "no root" panic.
  - QEMU detail: a bare `panel` node makes fw_devlink defer simpledrm forever
    (the panel is a supplier that never probes). On the DC-1 the panel sits
    under the disabled DSI host, so no link is made. The script marks it
    disabled.
- Kernel size: kernel.gz 10.69 MB vs 10.68 MB for opensol17.

**Retry of the identical image booted** (2026-11-12 20:27). So the first
failure was transient, cause unknown. Watch for a repeat; if it recurs, boot
with the debug panel console (`add-debug-console.sh`).

### opensol18 result

- Owner: boot console **upright**, desktop **upright**, finger and pen land
  correctly in upright portrait (with the device state listed in
  `docs/orientation.md`).
- fbcon `rotate` = 2; `dc1-orientation` skipped; mutter logical transform 0.
- TPS65132: `panel_avdd`/`panel_avee` registered at 5.4 V, enabled; TE still
  236 edges / 2 s; 40 mmsys/mdpsys clocks registered and on; nothing deferred.

## Part 2: what cold init needs (2026-11-12 analysis of `fwd/v7.4-rc2`)

About 85 % of the community's DRM/DSI diff is LK-takeover choreography
(handoff state machines, idle proofs, probe-stage gates, QoS capture) or
debug. What is real hardware data or a real requirement:

### Panel (NT36523N, production)

- **Needs DSC.** Production panels keep DSC on from MTP. The right cold-boot
  init table is the short "production" one, byte-for-byte what LK sends:
  `FF 20; FB 01; 18 04; 19 02; FF 10; FB 01; 35 00; 11; wait 122 ms; 29`.
  The long "pre-TS" table (GOA timings + DSC off) is for pre-production
  samples and is wrong with a DSC host; it is still the community default.
- **Modes** (clock 261267 kHz nominal; h 1200/1230/1250/1310):
  60 Hz v 1600/3316/3318/3324 (preferred, = LK's VFP 1716), 120 Hz v
  1600/1654/1656/1662 (measured 118.4 Hz). 4 lanes, RGB888,
  `VIDEO | SYNC_PULSE | CLOCK_NON_CONTINUOUS | LPM`, EoT on (LK: TXRX_CTRL
  0x1003c, MODE_CTRL 1).
- **DSC config:** DSC 1.2, 8 bpc → 8 bpp, 2 slices of 600 × 20, chunk 600;
  initial_xmit_delay 512, initial_dec_delay 581, first_line_bpg_offset 13,
  initial_offset 6144, final_offset 4336, initial_scale 32, scale_inc 492,
  scale_dec 8, nfl_bpg 1402, slice_bpg 1172, rc_model 8192, edge 6, quant
  limits 11/11, tgt offsets 3/3, flatness 3/12 ("decoded from the shipped MP
  panel parameters"; consistent with LK's DSC0 registers).
- **Lane rate 672 Mbps** (factory; matches LK's PLL). Mainline's
  `pixelclock * bpp / lanes` gives 1567 (24 bpp) or 522 (8 bpp): neither.
- **Power-on:** VDDI (VRF18) on, 2.5 ms; VPOS then VNEG at 5.4 V; 16 ms;
  reset deassert / assert 12 µs / deassert; **92 ms**; init. Power-off: reset,
  VNEG, VPOS, VDDI after `28; 10; 70 ms`. No DCS backlight (the RT4539s are
  separate). TE: only `35 00`; GPIO83 is a liveness probe, not needed in video
  mode.
- Provenance: mode and tables recovered by the community from the unstripped
  vendor module `panel-sharp-nt36523n-vdo-120hz.ko` (credit needed).

### DSI host

- Driver data = MT8186's (`reg_cmdq_off` 0xd00, `reg_vm_cmd_off` 0x200,
  `reg_shadow_dbg_off` 0xc00, `has_size_ctl`) with `has_shadow_ctl = false`
  (**unverified**; cheap test: write 0x3 to 0xc00 and read back) and
  `support_per_frame_lp = false` (vendor: 60 Hz object stores zero there;
  don't program HSTX_CKL_WC).
- **PHY timing:** the vendor integer-MHz formula (community
  `mtk_dsi_phy_timconfig_mt6789`) reproduces LK's TIMECON0-3 exactly at
  672 Mbps (LPX 8, HS_PREP 8, HS_ZERO 12, HS_TRAIL 7, TA_GO 28, TA_SURE 10,
  TA_GET 35, DA_HS_EXIT 13, CONT_DET 3, CLK_ZERO 26, CLK_TRAIL 7,
  CLK_HS_PREP 5, CLK_HS_POST 12, CLK_HS_EXIT 12). Mainline's formula
  differs in most fields.
- **Horizontal word counts:** `ALIGN(hsa*3-10,4)`, `ALIGN(hbp*3-10,4)`,
  `ALIGN(hfp*3-12,4)` = 52/172/80 = LK exactly (bpp 3 even with DSC).
  Mainline's per-line-LP subtraction gives ~50/46/25.
- **DSC on the DSI side:** PS_WC [14:0], PS_SEL [19:16] with
  `PACKED_PS_24BIT_DSC` = 5, WC = chunk × slices = 1200, SIZE_CON width =
  WC / 3 = 400. LK's PSCTRL also has data type 0x0B in [31:26] (compressed
  pixel stream); the community writes 0 and it works. Unclear.
- Engine reset does not reset MODE_CTRL: force CMD mode and START = 0 after
  reset (cheap guard; matters for DPMS re-init).
- **Open:** whether VM_DONE fires on MT6789 when leaving video mode
  (mainline's power-off waits for it; the community stops at FRAME_DONE,
  bit 4, then writes CMD mode). Test before relying on DPMS.
- Not needed cold: the handoff state machine (`needs_cmd_mode_init`),
  `defer_irq_enable` (LK's DSI INTEN is 0 anyway).

### Pipeline

- **DRM main path:** OVL0, RDMA0, COLOR0, CCORR, AAL0, GAMMA, POSTMASK0,
  DITHER0, **DSC0**, DSI0 (= MT8186's + DSC0). No ovl_adaptor.
- **mmsys routes:** MT8186's layout (0xf04, 0xf0c, 0xf14, 0xf18, 0xf20,
  0xf28, 0xf30) plus DITHER0_MOUT bit 2 = DSC0, DSI0_SEL_IN 2 = DSC0,
  DSC0_MOUT 0xf38 (bit 1 = DSI0). OVL_CON: LK leaves 0x9 (OVL0_2L cascaded
  into OVL0's background); route the whole low nibble. SW0_RST_B 0x160.
- **Mutex:** MT8186 layout and SOF (0x41 = DSI0 SOF | EOF); MOD bits:
  OVL0 0, OVL0_2L 1, RDMA0 2, RSZ0 3, COLOR0 4, CCORR0 5, AAL0 7, GAMMA0 8,
  POSTMASK0 9, DITHER0 10, DSC_WRAP0 13, DSI0 14, WDMA0 15, DISP_PWM0 16.
  LK's 0x167b7 includes DSI0 (14) and PWM0 (16); mainline never puts the
  output engine in MOD. Whether the hardware needs bit 14 is unproven.
- **OVL:** mt8192 data + `OVL_EN` bit 22 (bypass shadow; LK runs with it).
  Never clear OVL EN while layer DMA runs ("traps MT6789 in h_w_rst"): stop
  sources, wait idle, then EN, then SW reset. LK leaves OVL INTEN = 0x201e
  set, and mainline's handler returns IRQ_NONE when nothing is registered,
  so the spurious-IRQ detector can kill the line.
- **OVL QoS** (GREQ 0x1f8 = 0xf1ff5555, URG 0x1fc = 0x5555, BUF_HIGH
  0x220.. = 0x80000000): the community restores LK's values after DISP power
  loss; whether they are reset defaults is unknown. Recorded in
  `reports/2026-11-12/lk-display-regs.txt`.
- **RDMA:** FIFO 48992 (also `mediatek,rdma-fifo-size`), output-valid
  threshold 0 (vendor) vs mainline's 70 %.
- **CCORR:** MT8192 data (11-bit matrix), not MT8183's (community DT bug).
- **COLOR** (mt8173), **AAL** (mt8183), **POSTMASK** (mt8192), **DITHER**
  (mt8183), **GAMMA** (mt8195) work through fallbacks.
- **DSC encoder:** mainline's is bypass-only. The community programs a real
  encoder with hard-coded registers and a 20-word PPS; DSC SHADOW 0x200 =
  0x40 under mask 0x60, then FORCE_COMMIT before EN. LK's CON = 0x00014001
  vs the community's 0x00010080. Needs a generic implementation from
  `drm_dsc_config`.

### IOMMU and SMI (series 11, now a prerequisite)

Scoped against mainline 2026-11-12:
- **M4U** (0x14016000, one bank, bclk `CLK_MM_SMI_IOMMU`, DISP domain): the
  MT8186 programming model. New compatible `mediatek,mt6789-iommu-mm` with
  ~25 lines of plat data: MT8186's flags minus `PGTABLE_PA_35_EN` (unverified
  on MT6789; the DC-1 has 8 GiB, so tables can land above 4 GiB), the
  community's larb region mask, its own `larbid_remap`. IRQ SPI 303 is
  inferred (every MT6789 display IRQ is MT8186's minus 10), not read from the
  vendor DTB. No TF-A involvement found.
- **SMI:** common = MT6893's data (`has_gals`, `bus_sel` 0x4514) plus init
  registers; larbs = MT6893's larb gen with MT6789 ostd tables. Display ports:
  larb0 = POSTMASK0 (0), OVL_RDMA0_HDR (1), OVL_RDMA0 (2); larb1 =
  OVL_2L_RDMA0_HDR (0), OVL_2L_RDMA0 (1), DISP_RDMA0 (2), WDMA0 (3).
  The community port header uses a macro mainline lacks; rewrite with
  `MTK_M4U_ID(larb, port)`.
- **LK's state** (read on opensol18, `lk-display-regs.txt`): M4U `PT_BASE`
  = 0x4 (no page table: LK never uses the M4U), larb0/1 `NONSEC_CON` all 0
  (`MMU_EN` off: physical scanout), larb OSTD 0x3f3f, SMI common `BUS_SEL`
  = 0 (the driver will write 0x4514 under LK's live scanout; harmless only if
  DRM takes over promptly).
- **Keeping DISP on until DRM takes over:** give `simple-framebuffer`
  `power-domains` and the clocks LK's scanout uses (simpledrm holds both), and
  drop `KEEP_DEFAULT_OFF` from DISP (MT8186's DIS is not default-off; the
  firmware always leaves it on).

### Order

1. ✅ **opensol19:** IOMMU + SMI + larbs, framebuffer holds DISP and its
   clocks, DISP not default-off. No DRM yet. Expect: unchanged splash/desktop,
   IOMMU and larbs probe, DISP never power-cycles.
2. **opensol20:** DRM takeover: mmsys routes, mutex, DDP components, DSI
   (MT6789 timing + DSC), DSC encoder, NT36523N production entry.

### opensol19 result (2026-11-12): step 1 done

Series 11 (IOMMU + SMI) + DISP not default-off + framebuffer holding DISP and
its clocks. Owner: boot console and desktop upright, no blink. Kernel:
`mtk-iommu` bound both display larbs, nothing deferred; genpd `disp` on with
the framebuffer as an always-active consumer and smi/larbs/iommu suspended;
TE 236 / 2 s.

- Cost: simpledrm now probes at **1.23 s** (was 0.10 s), since it waits for
  the mmsys clocks and SCPSYS. Early-hang debugging needs the debug console
  (`add-debug-console.sh`) more than before.

## opensol20 (2026-11-13): first cold-init boot on the DSI pipeline

Integration `4cc4e5358`: series 11 + 12 (part 1, MIPI-TX, the DSI/panel set
in `patches/files/display/dsi/`, the DRM set in `patches/files/display/drm/`)
and the pipeline DT. Both patch sets were written by subagents from the
community analysis above and integrated by `make-display-v1.py` (`git am`).

- **It lights the panel from cold.** mediatek-drm binds at 1.32 s (removing
  simpledrm), fbdev on the DSI pipeline at 1.58 s; DSI-1 connected with both
  modes; TE 237 / 2 s after the panel driver reset and re-initialised the
  panel; no DSI or DSC errors. The panel decodes our DSC stream: the
  encoder's 20 PPS words equal the community's, geometry equals LK's.
- **Gamma LUT broke the desktop:** wrong colours, fine lines in flat areas,
  exaggerated edges. GNOME loads a gamma ramp; with the MT8183 fallback the
  driver writes it in the MT8183 layout and enables the LUT (CFG 0x102).
  Writing CFG = 0x101 (relay, LK's value) through `/dev/mem` restored the
  image (owner check), and each mutter reconfiguration re-broke it. Fix:
  patch 0021, MT6789 gamma without a LUT (relay). The LUT layout is unknown.
- DSC `CON` bit 7 (community) does not stick; setting LK's `CON` bit 14 and
  `MODE` bit 16 live changed nothing visible. Left as in the driver data.
- The OVL does the panel's 180° in hardware (plane `rotation=4` at logical
  transform 0).
- Not exercised yet: DPMS off/on (VM_DONE question), the 120 Hz mode, DISP
  power cycling with the IOMMU.

New tools: `scripts/tools/mmio-write.py` (single register poke, experiments
only).

### opensol21 (2026-11-13): silent failure on first try

opensol20 + gamma patch 0021. The first boot attempt never reached the
journal; LK fell back to slot a (slot b try used). Second such failure after
opensol18's first attempt (whose identical retry booted). opensol18 had no
DRM changes, so this looks like an intermittent early-boot problem in our
test kernels, not the display series. Retrying the identical image.

**Identical retry booted** and everything works (owner: clean picture,
upright, auto-rotation, finger and pen correct; gamma stays in relay).

**Owner's clue about the failed attempt:** the console looked scrambled the
moment Linux took over from LK. Cause found in the *good* boot's log: at
1.3227 s, when the IOMMU binds the larbs, translation faults
`fault type=0x5 iova=0xff73xxxx ... larb=0 port=2` (OVL0's layer read):
LK's OVL0 still fetches its splash (0xff02d000..) by physical address when
its port is switched to translation. ~10 faults before DRM reprogrammed the
engine on the good boot; a race, so on a bad boot plausibly a fault storm,
noise on screen and a dead system. (opensol18's earlier silent failure had no
IOMMU, so that one remains unexplained.)

Fix (opensol22): identity-map the splash for OVL0 and OVL0_2L with
`iommu-addresses` on the `fb_mem` reserved-memory node and `memory-region`
on the OVL nodes (the upstream mechanism, used by Exynos 7870 boards), plus
`iommu/mediatek: Report reserved regions from the device tree` (one call to
`iommu_dma_get_resv_regions()`) and an OVL binding change allowing
`memory-region`.

### opensol22 (identity map): silent failure on first try, too

Owner's view of the failure: LK splash, the stub's bar strip (drawn on every
boot; 8 bars = success), then the screen **goes white** and stays so until
the watchdog brings up slot a (~30 s). No Linux console text before the
white, i.e. death before ~1.2 s (when simpledrm's console starts since
opensol19). White = the panel lost its drive (panel reset or supplies).
Tally of first boots of freshly staged images: 17 ok, 18 fail (retry ok),
19 ok, 20 ok, 21 fail (retry ok), 22 fail. The identity map did not fix it,
so the IOMMU faults are a separate (real) issue.

Next: `opensol22d` = opensol22 + `add-debug-console.sh` (jagar_fbcon,
initcall_debug), DTB with `fb_mem` mapped (no `no-map`), to see where the
kernel stops.

**opensol22d attempt 1 (2026-11-13): failed too.** Owner: 8 bars (stub
succeeded), console scrolled, past "initrd", more lines too fast to read,
then the screen went blank and the watchdog brought up slot a. pstore empty
again. Next attempt is filmed to read the last lines.

### Unattended boot trials (2026-11-13, `scripts/tools/boot-trials.sh`)

With the owner's go-ahead, test kernels are booted unattended: stage, reboot,
wait for SSH, record which kernel came up (failures fall back to slot a by
themselves), log dmesg of good boots in `out/trials/`.

| Batch | Image | Result | Notes |
|---|---|---|---|
| b1 | opensol22 | 0/4 | plus 22a, 22d ×2 earlier: **0/7** |
| b2 | opensol21 | 2/2 | IOMMU faults: 0 and 10 |
| b2 | opensol22 kernel + opensol21 DTB | 2/3 | faults 10, 10 |
| b3 | opensol23 (map-before-attach fix, split `fb_mem`) | 8/10 | **0 IOMMU faults on every good boot**; panel live |
| b4 | opensol23 + `initcall_blacklist=mtk_drm_init` | 9/10 | no DRM/DSI/panel at all; still fails |
| b5 | opensol16b (= opensol16, pre-display, rebuilt) | 8/10 | **same failure rate before any display work** |

- **opensol22's DT identity map is fatal every time.** Cause (read in the
  code): the IOMMU core installs a device's `IOMMU_RESV_DIRECT` mappings in
  the default domain *before* the first attach, and `mtk_iommu_map()` /
  `mtk_iommu_iova_to_phys()` dereference `dom->bank`/`dom->iop`, which only
  exist after `mtk_iommu_domain_finalise()`: a NULL dereference while the
  display devices are probed. Fix: `iommu/mediatek: Don't touch the page
  table before the domain is attached` (the core retries after attach).
- Also: `iommu-addresses` must equal the node's `reg` to be a direct
  mapping (otherwise it is only a reservation), and the MediaTek display
  IOVA window ends at 0xff7fffff. So `fb_mem` now covers LK's two scanout
  buffers (0xfe8c1000, 0xed8000) and a second no-map node the rest.
- **An intermittent failure remains without the identity map** (~1 in 4:
  opensol18 1/2, opensol21 3/4 counting earlier boots, the 22/21 mix 2/3).
  The fault count varies per boot (0 or 10 logged), consistent with LK's OVL
  faulting until DRM takes over; a long enough fault storm could starve a
  CPU until the watchdog fires. opensol18 (no IOMMU) also failed once, so
  there may be a second cause.
- Panel-console debugging cannot see this crash: the panel driver resets the
  panel (white) just before the takeover where the crash happens. pstore is
  wiped by the boot chain even across a clean reboot.

- **opensol23 fixes the takeover race** (identity map works: zero IOMMU
  faults in 8 good boots) but **not the intermittent failure** (2/10).
- **The intermittent failure is not the display takeover:** it happens with
  the whole MediaTek DRM driver blacklisted (1/10).
- Not a slow boot either: `/init` starts at 1.6–1.7 s in every good boot and
  the LK-armed watchdog (31 s, not fed by the kernel before userspace:
  `CONFIG_WATCHDOG_HANDLE_BOOT_ENABLED` is off) is reprogrammed at 1.21 s.
- Good boots show no intermittent warnings (every warning appears in all of
  them).

- **Conclusion (2026-11-13): the intermittent boot failure predates the
  display series.** opensol16b (M2 final, no display patches) fails 2/10,
  like opensol23 with or without the DRM driver. It lives in the M2/M1
  kernels or the boot chain (LK A/B retry, dtbswap stub). Open, separate
  investigation; next bisection steps: the M1 kernel, and the community
  kernel booted from slot b (tests the boot chain itself).
- **Update (later on 2026-11-13, `docs/tracing.md`):** with post-mortem
  tracing the failures split into kinds. One *is* a display bug: an OVL
  frame-done IRQ during mediatek-drm bind, before the CRTC has a state, gives
  a NULL dereference in `mtk_crtc_ddp_config()` (fix: drm patch 0022). The
  other kind is a fast software reset before the kernel's ramoops starts,
  which can explain the pre-display failures.

## State at the end of the 2026-11-13 session

- **opensol23** (integration `7cc8350a6`, `configs/dc1-display.config`) is
  the current display kernel: cold-init DSI + DSC panel, IOMMU with the boot
  splash identity-mapped (no faults), gamma in relay, OVL hardware 180°;
  owner-verified picture, rotation, touch and pen (on opensol21; opensol23
  adds only the IOMMU fixes and passed 8 unattended boots with the panel
  live).
- Device: `91-opensol-input.rules` (touch identity only on DTs with a panel
  rotation), `dc1-orientation` skipped on opensol kernels; frontlight saved
  levels 800/400.
- Open display items: gamma LUT layout; DPMS off/on (VM_DONE); 120 Hz mode;
  DSC `CON`/`MODE` bits vs LK; OVL QoS registers; series 12 must be split
  into reviewable series (clk, mmsys/mutex, drm, dsi, panel, phy) before
  sending; port header licence (11); AI sign-off policy (all series).

## Blank/unblank (DPMS), 2026-11-13 on opensol23

- **Works.** `PowerSaveMode` 3/0 through mutter's DisplayConfig, and GNOME's
  own idle blank: TE drops to 0 when blanked and returns (237 / 2 s) when
  unblanked; no DSI/VM_DONE timeouts or errors in dmesg. Picture correct
  after unblank (owner).
- **The DISP domain stayed on while blanked** (until opensol63): COLOR,
  CCORR, AAL, GAMMA, mutex and DSI don't use runtime PM, so genpd counts
  them as always active (mainline behaviour, same on MT8186); and the
  driverless DSC/DITHER/POSTMASK nodes blocked the power controller's
  `sync_state()`, so genpd's `stay_on` kept the boot-on DISP domain powered
  regardless. Fixed by series 21 (opensol64), see below.
- Misleading on the way: after an unblank forced over D-Bus the screen stays
  black until input (GNOME's screen shield, not the driver; a pen tap or VT
  switch brings it back). DSC status register 0x010 reads 0 or 0x507
  depending on timing; it is not a liveness signal.
- **Frontlights while blanked:** dc-1-pmos' `dc1-screen-backlight` (watches
  every `drm/*/dpms`, toggles every `backlight/*/bl_power`) works on our
  kernel; it only failed because its unit `Requires=` the community's
  `dc1-display-gate`, which fails on mainline DRM. Device change:
  `/etc/systemd/system/dc1-display-gate.service.d/50-opensol.conf` =
  `ConditionKernelVersion=!*opensol*` (the gate is skipped on opensol
  kernels, so the helper starts). Undo: delete it and `systemctl
  daemon-reload`. Owner check: lights go out with the panel and come back.
- Upstream follow-up: the panel node could reference a backlight
  (`backlight = <...>`) so DRM switches it with the panel, but the binding
  takes one backlight and the DC-1 has two RT4539s (white, amber). Needs a
  decision in series 09 (pair them in the driver, as the community did, or
  leave blanking of the second light to userspace).

## 120 Hz and touch-to-wake (2026-11-13, opensol23)

- **120 Hz works.** mutter offers `1200x1600@120.000` (and 60, preferred).
  Switched with `ApplyMonitorsConfig` (temporary): CRTC mode `120 261266
  1200 1230 1250 1310 1600 1654 1656 1662`, TE 474 edges / 2 s (= 118.5 Hz,
  same as the community's measured 118.4 Hz), no errors. Owner: correct
  picture, "super smooth". 60 Hz stays the preferred mode (power); the
  vblank is short at 120 Hz (62 lines), see the community notes.
- **Finger touch does not wake a blanked screen; pen and power button do.**
  Not a driver issue: the ILI2910 keeps interrupting while the panel is off
  (284 → 327 IRQs for two taps). mutter ignores touch mapped to a built-in
  panel while that panel is off (accidental-wake protection).

## Gamma LUT layout: open (2026-11-13; superseded 2026-11-19, see "Gamma LUT and DSC registers" below)

- MT8183 layout (512 × 10-bit, alternating absolute/difference): scrambled
  colours, fine lines, exaggerated edges (opensol20).
- MT8195 layout (1024 × 12-bit, 4 banks via `DISP_GAMMA_BANK` 0x100 with
  data mode bit 2): near-noise (experiment kernel `opensol24g`, branch
  `exp/gamma8195`, not in any series).
- Writing a 10-bit identity ramp to 0x700.. through `/dev/mem` (bank 0,
  10-bit mode, LUT enabled) changed nothing, and the entries **read back
  unchanged** (0x700 = 0x00000200, 0x704 = 0x00200202, …): the LUT is not
  directly writable while the block runs this way. Probably an SRAM access /
  commit sequence (or shadowing) that neither mainline layout performs.
- Needs MediaTek's vendor gamma driver for this family (mediatek_v2
  `mtk_disp_gamma.c`, MT6789/MT6768-class data) to settle. Until then
  MT6789 exposes no gamma LUT (patch 0028, relay mode).

## Upstream preparation (2026-11-13)

- **Series 12 split per subsystem** (12a clk, 12b soc mmsys/mutex, 12c phy,
  12d drm/mediatek, 12e panel, 12f DT); see `patches/12-mt6789-display/README.md`.
- **Port header (11) rewritten as an independent, dual-licensed header**
  generated from the 132 (name, larb, port) facts; checkpatch's licence
  warning is gone. Alternative if reviewers object: ask MediaTek to relicense.
- **Panel backlight = white front light** (`backlight = <&frontlight_white>`
  in the panel node, 12f patch 2). Verified on opensol25 with the userspace
  helper stopped: blanking sets the white light's `bl_power` to 4 and the
  RT4539 driver programs 0 (`backlight_get_brightness()`); unblank restores
  it; amber untouched (still handled by `dc1-screen-backlight`). Decision:
  keep two backlight devices rather than the community's paired
  "brightness + warmth" device, whose custom sysfs ABI would be hard to
  upstream.


## Display power domain off when blanked (series 21, opensol64, 2026-11-15)

- **Series 21** (`patches/make-disp-pm-v1.py`, on top of series 12):
  `devm_pm_runtime_enable()` in COLOR/CCORR/AAL/GAMMA/DSI and in
  `mtk-mutex`; a bind-only driver (`mediatek-disp-comp`) for DITHER,
  POSTMASK and DSC so `sync_state()` runs. While the CRTC runs, it holds the
  domain through OVL (`mtk_crtc_atomic_enable()` →
  `pm_runtime_resume_and_get(ddp_comp[0])`); the panel's DSI commands fall
  inside that window.
- **Boot:** no "sync_state() pending" any more; every DISP device shows
  "suspended" except OVL0 and the SMI/IOMMU path it uses. TE 236.
- **Blank/unblank with real power loss:** blanked → `disp off-0`;
  unblank → `on`, TE 236–237, correct image (owner), no IOMMU faults,
  underflows or DSI errors. 1 + 5 cycles via Mutter `PowerSaveMode` (3/0)
  all clean; pen tap from GNOME's own blank also restores it. So the cold
  path (larb `MMU_EN`, OVL request limits, DSC/DSI) is rebuilt correctly
  by the CRTC enable.
- GNOME quirk (not the driver): after `org.gnome.ScreenSaver.SetActive
  false` Mutter sometimes leaves DPMS off until real input; the lock screen
  also blanks on its own after a short idle. `PowerSaveMode` always works.
- **Power:** blanked 0.40 W (opensol63) → **0.37 W**.
- **s2idle unchanged:** 10 min on opensol64, 6 968 → 6 956 mAh in 608 s ≈
  71 mA (opensol63: 72 mA). So the domain switching off helps the awake,
  blanked state, not suspend (in system suspend the display is already
  quiescent; within the gauge's ±1 mAh).

## Gamma LUT and DSC registers (2026-11-18, opensol103/104)

- **Gamma LUT: MT6789 = MT8195 layout.** The vendor driver
  (`mediatek_v2/mtk_disp_gamma.c`, Volla MT8781 tree) runs MT6789 with
  `gamma_data_mode = 2` (factory DT), i.e. HW_12BIT_MODE_12BIT: 4 banks of
  256 entries selected in `DISP_GAMMA_BANK` (0x100, bit 2 = 12-bit mode),
  LUT0 window 0x700 (R 11:0, G 23:12), LUT1 window 0xB00 (B 11:0), plus a
  double-buffered SRAM select at 0x14 that mainline doesn't use. On
  opensol103 (MT8195 data forced) GNOME's ramp loads, CFG 0x102, BANK 0x7,
  and probing one odd entry showed diff storage: even entries absolute,
  odd entries = previous + the low bits of the written difference, reads
  return absolute values. So the binding/DT now use the
  `mediatek,mt8195-disp-gamma` fallback and the old relay-only patch is
  gone (12d README). Owner's visual check: GNOME's ramp fine; night light closed 2026-11-20: the DC-1 panel is black and white (reflective), so there is no colour to check; night light only lowers G/B, which shows as a darker image with fewer grey levels (owner saw exactly that; the LUT in the hardware matched mutter's 2267 K ramp, `scripts/tools/gamma-lut.py`).
- **DSC CON/MODE now equal LK's** (0x00014001 / 0x00010101 with the
  encoder on): CON bits 15:14 are `DSC_EMPTY_FLAG_SEL`, which the vendor
  sets to 1 for DSC 1.2 (`0x4080 | UFOE_SEL`); bit 7 is unnamed and doesn't
  stick on MT6789. The vendor writes only MODE bits 15:0 (slice mode, RGB
  swap, init delay height 1 in video mode). Found from the vendor
  `mtk_disp_dsc.c`; the earlier live poke of these bits had shown no
  visible difference.

## Frame pacing under GNOME (2026-11-19, opensol107, owner report)

Owner: workspace swipes and Chrome scrolling "don't always hit 60 fps".
Tools: `scripts/tools/frame-trace.sh` (vblank events, GPU jobs, devfreq,
cpufreq while toggling the overview), `frame-trace-user.sh` (same during the
owner's own use, plus `top`), `input-timing.py` (input report rate).

- **The compositor never missed a frame.** Overview toggles: 569 page flips,
  each on the next vblank. 60 s of the owner swiping workspaces and
  scrolling Chrome: 3550 flips, every one on consecutive vblanks. Mutter's
  GPU jobs are small (fragment p50 0.25 ms, p90 3.7 ms, max 4.4 ms; GPU
  devfreq floor 812 MHz from dc-1-pmos userspace, went to 1100 MHz twice).
- **The panel refreshes at 59.2 Hz, not 60:** vblank period 16.90 ms
  (16.74–17.06) while the mode says 60 Hz (261 266 kHz, 1310 x 3324). TE
  ~236 edges / 2 s was always 59 Hz, also under LK. FPS counters therefore
  read ~59. **Corrected 2026-11-20 (opensol110, test boot, not installed):**
  see "Mode clock" below.
  Vblank timestamps are `high-prec=false` (taken in the IRQ), jitter
  ±0.15 ms.
- **Touch input is fine:** `ilitek_ts` reports at 126 Hz, 7.6–8.2 ms apart
  (p10–p90).
- **CPU frequency reacts fast:** cpufreq-hw reports 1 µs transition latency,
  so schedutil may change frequency every 1 µs; ~515 changes/s per CPU
  during the session.
- **Chrome (ANGLE/GLES on panfrost, Wayland) is the uneven part:** of 702
  Chrome frames (GPU job bursts) 630 followed the previous one by one
  vblank, 33 by two, 11 by 3–10; 41–59 frames/s while scrolling, one 80 ms
  GPU burst. Neither CPU (renderer ≤ 37 %, system 96 % idle by `top`) nor GPU
  is saturated, so it's Chrome's own scheduling, not a kernel limit found so
  far. Not yet tried: an A/B with the `performance` governor while scrolling
  Chrome.

## Mode clock = the link's real line rate (2026-11-20, opensol110)

- TE over 20 s on opensol109 (120 Hz mode, GNOME fixed rate): 2368 rising
  edges, **118.365 Hz**, period 8.448 ms (p1/p99 8.340/8.559), no
  outliers. The link (672 Mbps per lane, `hs_rate`) sends a line in
  5.083 µs, so the pixel clock for htotal 1310 is **257 707 kHz**, not the
  261 266 kHz the modes claimed (60/120 × totals).
- Nothing in the MediaTek DSI path derives the link rate from the mode
  clock (`hs_rate` wins in `mtk_dsi_poweron`); the clock feeds
  `mode_valid`, the VRR porch/hold computation (now exact) and
  `drm_mode_vrefresh()` users (RDMA FIFO threshold).
- Change: both DC-1 modes `.clock = 257707` (12e patch 2, input
  `patches/files/display/dsi/0010-…`). opensol110 = integration c2e500369
  (only that diff against opensol109's f41f2f3b5); checkpatch --strict
  clean; test boot OK (TE 236/2 s, known log lines only, no IOMMU faults).
  Mutter lists `1200x1600@118.365(+vrr)` and `@59.183(+vrr)`;
  `vrr_range` 6–118; measured **59.1817 Hz** in the 59.183 mode (was 1.4 %
  off). GNOME's saved `<rate>120.000</rate>` no longer matches, so it falls
  back to the preferred mode until the rate is chosen again (or
  `monitors.xml` is edited to 118.365) when installing.

## VRR on the DSI panel (series 26, installed since opensol109; range 6–118 Hz since the mode-clock fix; GNOME 51 uses it only for fullscreen windows)

### What stock does

- The factory DT's DRM options: `MTK_DRM_OPT_MSYNC2_0` = 0 (MediaTek's DSI
  VRR, "Msync 2.0", off), `MTK_DRM_OPT_LFR` = 1 (low frame rate when idle).
  The panel module is the video-mode `panel-sharp-nt36523n-vdo-120hz` with
  fixed 60/120 Hz modes. Mainline has no adaptive sync for DSI; mutter's
  VRR needs a `vrr_capable` connector.

### The mechanism (vendor `mediatek_v2/mtk_dsi.c`, Volla MT8781 tree)

- `DSI_VFP_EARLY_STOP` (0x3c): bit 0 `VFP_EARLY_STOP_EN`, bit 1
  `SKIP_VSA_EN`, bit 7 `UNCON_EN`, **bit 8 `VFP_EARLY_STOP` (trigger)**,
  bits 30:16 `MIN_NL` (minimum VFP lines).
- Vendor sequence: `EARLY_STOP` = EN | MIN_NL(normal VFP), `DSI_VFP_NL` (0x28)
  = the maximum VFP (`max_vfp_for_msync` from the panel); per frame, after
  the new layer configuration is in, write EN | MIN_NL | bit 8 (via CMDQ in
  `mtk_crtc` before the frame's EOF wait). Disable: EN 0, VFP_NL back.
- The 120 Hz mode (v 1600/1654/1656/1662, VFP 54) and the 60 Hz mode
  (VFP 1716) differ only in VFP, same pixel clock and init sequence: the
  panel already takes either porch. Line time in video mode ≈ 5.08 µs
  (118.5 Hz at vtotal 1662).

### Experiments on opensol107 (live `/dev/mem`, 120 Hz mode active)

`scripts/tools/vrr-probe.py`: early stop with MIN_NL 54 and VFP_NL 1716:

| Phase | Setting | Panel rate (TE, GPIO83) |
|---|---|---|
| A | 120 Hz mode as is | 118.5 Hz |
| B | early stop on, VFP_NL 1716, no trigger | 59.2 Hz |
| C | trigger ~89/s (268 in 3 s) | 89 Hz |
| D | trigger 40/s | 79 Hz (each frame ends at a trigger or at the 16.9 ms maximum) |

The trigger bit reads back cleared (self-clearing); no display errors.

`scripts/tools/vrr-floor.py`: VFP_NL stretched, no trigger, ~5 s each:

| Target | VFP_NL | Measured |
|---|---|---|
| 48 Hz | 2495 | 48.0 Hz |
| 40 Hz | 3315 | 39.8 Hz |
| 30 Hz | 4956 | 29.8 Hz |
| 24 Hz | 6598 | 24.0 Hz |
| 20 Hz | 8239 | 20.0 Hz |
| 15 Hz | 11521 | 15.0 Hz |
| 10 Hz | 18086 | 10.0 Hz |
| 5 Hz | 37781 → reads back 5013 | 29.7 Hz (wrapped) |
| 8 Hz | 23010 | 8.0 Hz (2026-11-19 afternoon, opensol108, GNOME screen) |
| 7 Hz | 26527 | 7.0 Hz |
| 6 Hz | 31216 | 6.0 Hz |
| 5.8 Hz | 32348 | 5.7 Hz |

- **VFP_NL is 15 bits** (max 32767 lines): the hardware floor is
  ≈ 1e6 / ((32767 + 1608) × 5.08 µs) ≈ **5.7 Hz**.
  The panel follows down to there (the four steps above, ~5 s each; owner:
  "I didn't see anything off"). With the panel's range set to the
  minimum, the driver's idle repeat would be ≈5.9 Hz (it fires 1/32 of
  the frame time + 0.2 ms before the hardware's own timeout).
- **Owner (watching both runs): "it looked fine"** at every step down to
  10 Hz: no flicker, shimmer or brightness change seen. Image retention or
  flicker over longer periods at a low rate is not tested yet (a reflective
  LCD's pixels hold charge; still check minutes of static content).
- Everything restored by the scripts (VFP_NL 54, EARLY_STOP 0).

### Timing semantics (measured 2026-11-19, opensol107)

`scripts/tools/vrr-timing.py` polls `DSI_STATE_DBG7` (0x164) and writes the
two registers at chosen points of a frame; one-off probes for the rest.
All live on the running panel, restored afterwards.

- **`DSI_STATE_DBG7` bits 15:12 are the part of the frame being sent,** one
  bit each: 12 = VFP, 15 = VSA, 14 = VBP, 13 = VACT (54 / 2 / 6 / 1600
  lines in the 120 Hz mode, exactly).
- **No register counts the lines of the porch.** `DSI_STATE_DBG9` (0x16c,
  "line counter") stays 0 in video mode; 0x1d4 has the line (31:16) and
  word count of the active area only and reads 0x10001 in the porch.
- **`DSI_VFP_NL` is latched at the start of a frame** (start of VSA): a
  write in VACT, VSA, VBP or in the porch changes the porch after the next
  frame start, never the one in progress (grow 1716 → 3432 at line 198,
  shrink 1716 → 54 at line 789, and a write 40 lines before the end all
  left the current porch at 1716). So MediaTek's Msync trick of adding
  100 lines before an update (`DSI_ADD_VFP_FOR_MSYNC`) does nothing on
  MT6789, where the vendor driver leaves the DSI shadow registers on.
- **The trigger (bit 8) is sticky:** in the porch at or after `MIN_NL` it
  ends the porch at once (within a line); before `MIN_NL` the porch ends
  exactly at `MIN_NL` (54, or 1001 with `MIN_NL` 1000); in VSA/VBP/VACT it
  stays pending and the porch after that frame has `MIN_NL` lines. **It
  reads back as 1 until the frame it causes has started,** then 0.
- The enable bit and `MIN_NL` act at once. Writing the register without
  the trigger bit cancels a pending trigger; clearing EN in a stretched
  porch leaves that porch at its latched length.
- From `EARLY_STOP` = 0, one write of EN | MIN_NL | trigger works (pending
  until the next frame start).
- **The OVL starts at the frame start** (with VSA, not with VACT), and
  **OVL0's frame-done status comes 30 lines (0.15 ms) before the DSI's
  porch begins.**
- **OVL0's state machine is readable:** `FLOW_CTRL_DBG` (0x240) bits 9:0,
  one-hot, names from the vendor driver's dump: 0x20 "processing" during
  the frame, 0x2 "wait_SOF" from the moment the frame-done status is set
  (never later than it, 8 frames sampled) until the frame start. OVL0_2L
  stays at 0x1 "idle" (it has no layer to fetch).
- Reading the DSI block with the display blanked (domain off) returns
  zeros on this SoC; don't rely on it.

### Implementation (series 26, 2026-11-19)

`patches/26-mt6789-vrr` (generator `patches/make-vrr-v1.py`, on top of 21):

1. **Panel** (`panel-novatek-nt36523`): the DC-1 panel reports 6 Hz (the
   lowest whole rate the DSI can make; 10 Hz until opensol108) up to its
   fastest mode as `display_info.monitor_range`.
2. **DSI** (`mtk_dsi.c`, `has_vfp_early_stop` for MT6789): `vrr_capable`
   on the connector (set when the panel reports a range);
   `mtk_dsi_vrr_enable()` programs `VFP_NL` for the panel's lowest rate
   (31632 lines for 6 Hz by the mode's clock; the real rate is 1.3 % lower,
   as for the fixed modes) and `EARLY_STOP` = EN | MIN_NL(mode VFP);
   `mtk_dsi_vrr_start_frame()` writes the trigger; `mtk_dsi_vrr_state()`
   says what happens about the next frame (starting / held / due). VRR is
   switched off in the bridge's disable, before the panel gets its
   display-off and sleep-in commands in the running stream.
3. **OVL** (`mtk_disp_ovl.c`): `mtk_ovl_frame_idle()`, the state machine
   in "wait_SOF".
4. **CRTC** (`mtk_crtc.c`): `VRR_ENABLED` switches it on. An update that
   arrives while the pipeline is idle (OVL in wait_SOF) and the next frame
   is held is written at once and the frame started from the commit; one
   that arrives while a frame is processed is written at that frame's
   frame-done interrupt (as before) and the next frame started there; a
   timer repeats the frame when the DSI has waited for its longest time
   (the lowest rate). Vblank events mark frame starts, so a flip's
   timestamp is the start of its frame.

**Why a timer, and how the update between frames is safe:** the pipeline
is written by the CPU with `BYPASS_SHADOW`, so an update must not straddle
a frame start, and nothing tells how far a porch is. But when the OVL is
idle and no trigger is pending, the last frame started after the last
trigger write, so the next one can't start by itself earlier than the
longest frame time after that write. If the driver starts every frame
itself (the timer for idle repeats), that bound always exists; the driver
stops updating 1/32 of the frame time + 0.2 ms before the bound (161.3 of
166.7 ms with the 6 Hz floor) and the timer fires then, so idle refresh is
6.2 Hz and the hardware's own timeout (5.9 Hz real) is only the safety
net.

**Design history (same day):**
- First version: bound from the frame-done interrupt's time, DSI "in the
  porch" from `DSI_STATE_DBG7`. Dropped: the handler is often later than
  the 0.15 ms before the porch when the CPU wakes from deep idle, exactly
  in the idle case.
- An independent review of the second version (timer, trigger time) found
  that an update landing in the 0.15 ms between the frame-done interrupt
  and the porch start saw "frame being sent" and waited for the timer
  (up to 97 ms), and that a late frame-done interrupt could apply an
  update during the next frame. Both are closed by asking the OVL's state
  instead of the DSI's and using the same check in the interrupt. It also
  found that the panel's power-down commands ran with VRR still on (now
  switched off first), and that a repeated frame released the commit's
  vblank wait early (a repeat with an update queued no longer counts as a
  vblank).
- Known cost, accepted: after an update shown from the commit, the commit
  worker's `drm_atomic_helper_wait_for_vblanks()` waits for the next
  frame start (up to 97 ms when idle; its timeout is 1 s). Blocking
  commits take that much longer; `drm_atomic_helper_wait_for_flip_done()`
  in the commit tail would avoid it but changes every MediaTek SoC.

**Not handled:** DSI commands sent in video mode while VRR is on, other
than at power-down (the DC-1 sends none); pipelines with shadow registers
or CMDQ (other SoCs); a link more than 3 % faster than the mode's pixel
clock says (the guard; the DC-1's is 1.3 % slower).

**Userspace:** mutter needs `vrr_capable` on the connector and sets
`VRR_ENABLED` when its "Variable Refresh Rate" display setting is chosen.
Test client without a compositor: `scripts/tools/vrr-kms/` (flips at
programmed rates from a text VT, reports flip timestamps against commit
times and the panel's real frames from TE).

### First results (2026-11-19, opensol108, test boot)

Test boot OK on the first try (12.9 s, TE 237, no IOMMU faults, GNOME as
before; `EARLY_STOP` 0 until VRR is asked for). `vrr_range` in debugfs:
10–120; mutter 51 lists `1200x1600@120.000+vrr` and `@60.000+vrr` without
any experimental switch.

`scripts/tools/vrr-kms/run.sh` (full output:
`out/trials/vrr-kms-results.txt`), flips at a programmed rate, the
panel's frames counted from TE:

| Phase | Fixed 120 Hz: panel | VRR: panel | VRR: flip timestamp after the commit (min / median / max) |
|---|---|---|---|
| 120 flips/s | 118.3 Hz | 118.3 Hz | 0.13 / 7.8 / 8.1 ms (a frame is always in progress) |
| 60 flips/s | 118.3 Hz | 59.99 Hz, 121 frames for 121 flips | 0.11 / 0.21 / 0.32 ms |
| 30 flips/s | 118.3 Hz | 29.99 Hz, 61 for 61 | 0.12 / 0.21 / 3.8 ms |
| 15 flips/s | | 15.00 Hz, 31 for 31 | 0.12 / 0.21 / 0.27 ms |
| 5 flips/s | | 14.3 Hz (flips plus two repeats each) | 0.22 / 3.8 / 7.7 ms |
| idle | | 10.33 Hz, frame time 96.6–97.0 ms | |
| 5–60 ms apart, random | | 32.8 Hz, 133 for 133 | 0.10 / 0.21 / 2.6 ms |

- With a fixed rate the same flips got their timestamp 0.4–9 ms after the
  commit (the next vblank). With VRR a flip that finds the pipeline idle
  is on its way 0.2 ms after the commit, and the vblank count advances by
  one per frame.
- At 5 flips/s the timer's repeat (96.7 ms after the last frame) falls
  6.6 ms before the next flip, so that flip waits for the repeat's end:
  the 7.7 ms maximum, and 3 frames per flip.
- After the run: `VFP_NL` 54 again, `EARLY_STOP` 0x00360001 (the enable
  bit stays set by design), GNOME back at 118 Hz, nothing in the kernel
  log.

### Floor at 6 Hz (opensol109, same day)

The owner saw nothing off in the `vrr-kms` runs (no tearing, no flicker)
nor at 8, 7, 6 and 5.7 Hz on the GNOME screen, so the panel's range is now
6–120 Hz. opensol109 (integration f41f2f3b5) test boot OK (13.3 s, TE 236,
no IOMMU faults, `vrr_range` 6–120); `vrr-kms`:

| Flips | Panel (TE) | Frame time min / max |
|---|---|---|
| 60/s | 59.98 Hz, 121 for 121 | 15.3 / 18.4 ms |
| 15/s | 14.99 Hz, 31 for 31 | 66.2 / 67.5 ms |
| 8/s | 8.00 Hz, 25 for 25 | 124.4 / 125.6 ms |
| 5/s | 10.0 Hz (each flip and one repeat) | 37.9 / 161.4 ms |
| idle | **6.20 Hz** | 161.1 / 161.4 ms |
| 5–60 ms apart | 33.9 Hz, 104 for 104 | 8.4 / 60.2 ms |
| 120/s | 118.3 Hz | 8.3 / 8.9 ms |

Flip timestamps 0.21 ms (median) after the commit in every phase but
120/s. One oddity: the first `run.sh` about 2 min after the boot printed
nothing and left VRR off; the rerun a minute later was normal. Not
investigated (the session may not have been up yet).

### Power with a static picture (opensol109, on battery, 2026-11-19)

`scripts/tools/vrr-power.sh 60 2` (`out/power/vrr-20261119-0931.tsv`):
`vrr-kms` holds a static white page on a text VT (mutter switched away),
Wi-Fi on, front lights amber 400 / white 40, pack gauge current × voltage,
three 60 s phases, two rounds:

| Case | Panel (TE) | Mean after 15 s | Settled (last samples) |
|---|---|---|---|
| fixed 120 Hz mode | 118 Hz | 1.11 W | ≈258 mA, **1.10 W** |
| fixed 60 Hz mode | 59 Hz | 0.93 W | ≈209 mA, **0.89 W** |
| VRR, idle | 6 Hz | 0.80 W | ≈176–181 mA and still falling, **≈0.76 W** |

- The gauge's current is smoothed: after a phase change it takes more than
  40 s to settle (VRR: 238 → 176 mA over the phase), so the 60 s means
  understate the differences; the settled column is the better figure and
  the VRR one is an upper bound. Longer phases would tighten it.
- **A static page costs ≈0.34 W less than at 120 Hz (−31 %) and ≈0.13 W
  less than at 60 Hz (−15 %).** 120 → 60 Hz saves ≈0.21 W, so the
  refresh-dependent part is ≈3.6 mW per Hz and VRR idle removes nearly all
  of it.
- Only the idle case: with content changing, the rate and the power follow
  the compositor's frames.

### GNOME's variable mode (2026-11-20, opensol109, mutter 51.1)

- The owner chose `1200x1600@120.000+vrr`; mutter reports it as current
  (`refresh-rate-mode` variable). **But the CRTC's `VRR_ENABLED` stays 0
  on the desktop** (`scripts/tools/drm-props.py`, no DRM master needed) and
  the panel runs at 118 Hz (TE 472–473 / 2 s) with a still screen.
- Mutter 51 enables VRR only while a fullscreen window is the view's
  candidate (`meta-compositor-view-native.c`: `update_fullscreen_actor()` →
  `meta_onscreen_native_allow_vrr()`; `maybe_update_vrr()` sets
  `VRR_ENABLED` only when allowed). The candidate must be the top window,
  exactly cover the view, have a single scanout-candidate surface, not be
  obscured, no effects/transitions, and unredirection must not be
  inhibited. So the desktop always runs at the fixed rate: compositor
  policy, not a kernel limit.
- Neither test client triggered it: GStreamer's `waylandsink
  fullscreen=true` (video in a subsurface) and Chromium `--kiosk` (static
  page) both left `VRR_ENABLED` 0. Not investigated further (mutter's
  `META_DEBUG_RENDER` topic would say why; it needs a shell restart).
  **Caveat:** shortly after these tests GNOME was found blanked and locked
  (ScreenSaver active, `PowerSaveMode` 3); if the lock screen was already
  up, the test windows were obscured and couldn't qualify. Repeat with
  the session unlocked before concluding anything about these clients.

### Still to test

(As of 2026-11-21 these need a compositor that enables VRR on the desktop:
mutter 51 doesn't, see "GNOME's variable mode" above; the owner plans their
own compositor.)

1. A compositor with the variable mode on the desktop: reading and
   scrolling, TE rate follows; blank/unblank; one s2idle cycle with VRR on.
2. Power in real use under GNOME (the static-page figures above are
   without a compositor), and longer phases for settled gauge readings.
3. Long static content at the floor (retention/flicker; so far only
   seconds at a time): owner.

**Upstream angle:** MediaTek DSI VRR doesn't exist in mainline, and no DSI
panel driver reports a refresh range yet; this would be the first. The DSI
part is generic (any SoC with the register sets `has_vfp_early_stop`); the
range comes from the panel driver. Open for reviewers: where `vrr_capable`
should be set (now in the DSI bridge's `mode_valid`, the only hook after
the panel's `get_modes`).

## Review rework of 12/21/26 (2026-11-24, built, not booted)

From the review of 2026-11-22. Generators: `make-display-v1.py`
(patch files in `patches/files/display/`), `make-disp-pm-v1.py`,
`make-vrr-v1.py`. W=1 clean at every commit, checkpatch `--strict` clean.

- **Boot take-over in the OVL driver.** The CRTC no longer stops
  `ddp_comp[0]` in `mtk_crtc_ddp_hw_init()`. The MT6789 OVL data has
  `stop_boot_scanout`: in `mtk_ovl_clk_enable()` (called by the CRTC before
  it routes and resets), an OVL that is still enabled is stopped with the
  drain and gets `BGCLR_SEL_IN` cleared. Only LK can leave it enabled there
  (hw_fini clears OVL_EN, a DISP power-off resets it). The OVL0 route mask is
  `GENMASK(1, 0)` now, so LK's OVL0_2L cascade bits (OVL_CON 0x9) stay until
  DISP powers off; OVL0 ignores them once `BGCLR_SEL_IN` is clear. Difference
  to the tested sequence: OVL0 is stopped when its own clock comes on, before
  the clocks of RDMA0..DSI (the DSI stopped LK's stream at a frame end at
  bind, so the OVL is between frames either way).
- **OVL interrupts masked at probe** (INTEN/INTSTA = 0, clock briefly on,
  before `request_irq`, as the RDMA driver does). Covers OVL0_2L too, which
  LK leaves with INTEN 0x201e and which is never bound.
- **DSC completed by the DSI host at attach** (msm model), handed to the DSC
  block by the CRTC (`get_dsc_config`/`set_dsc_config` DDP ops), rejected in
  `mode_valid()` if the encoder can't do it. The panel struct has only the
  inputs; DSC 1.2 uses the DSC 1.2a first-line BPG offset formula
  (12 + 9·min(34, h−8)/100 = 13 for 20-line slices), without which the
  decoder delay etc. would not match the panel. A userspace harness (the
  helper and driver code compiled on the Mac) gave identical DSC registers,
  20 PPS words, word count 1200 and SIZE_CON width 400 for the old and the
  new path.
- **21:** the DSI holds runtime-PM references (poweron/poweroff, boot-stream
  stop, each transfer); DITHER/DSC/OD/POSTMASK/UFOE get one component driver
  that owns their devices (`mtk_ddp_comp_init()` only looks devices up).
- **26:** `vrr_capable` is set by `drm_bridge_connector` after `get_modes()`
  from `monitor_range` (new first patch), not from the DSI's `mode_valid()`.

## The panel needs a grey picture (series 28, 2026-12-25)

The panel is black and white but is driven like a colour panel: three
subpixels per pixel, RGB data, no colour filters. A saturated colour lights
only some of the subpixels. The YouTube logo (red) showed as stripes on
opensol120.

- **Cause:** DISP_CCORR0 (0x1400b000) held the identity matrix. dc-1-pmos's
  kernel writes the BT.709 luma to all three channels there
  (`mtk_ccorr_config()`); series 12 had left that out.
- **Proof:** writing the same five values live
  (`scripts/tools/grey-matrix.py grey`) made the logo an even grey.
- **Fix:** series 28. The panel driver reports a monochrome panel, and
  drm/mediatek converts to grey after any CTM from userspace.
- **Left:** the gamma table comes after the matrix and has one curve per
  channel. A desktop's night light lowers green and blue there, so the three
  subpixels differ again while it's on.
