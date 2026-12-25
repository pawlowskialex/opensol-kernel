# Upstream plan

The order is chosen so that **each milestone is a usable mainline boot** and
every series can be reviewed on its own. Series numbers match `patches/NN-*`
and the `opensol/NN-*` branches. Maintainers below come from `MAINTAINERS`.
Re-check them with `scripts/get_maintainer.pl` before sending.

## Status (2026-11-21)

**M1 is complete:** v7.4-rc2 + 02 + 03 (kernel) and 05 (DT) boot the DC-1 to a
full userspace with a simpledrm console, with 0 probe failures and
`dtbs_check` 0. Details: [m1-complete](../reports/2026-11-12/m1-complete.md).

**M2 is functionally complete on the owner's DC-1**, which runs these series
daily since 2026-11-14 (opensol37, slot b):
- power domains (04);
- I²C peripherals: touch, pen, accelerometer, front lights, lid switch, RTC
  (07–09);
- CPU frequency scaling and thermal (10);
- IOMMU/SMI (11);
- the display from cold, DSI + DSC panel at 59.2/118.4 Hz (12), with
  variable refresh rate 6–118 Hz (26);
- the GPU (13).

**From M4, audio (17) is done too:** stereo speakers and microphones.
Suspend (s2idle) at the SoC's deepest level, CPU idle and idle-power work
(19, 20, 21, 22): ≈2 mA asleep since 2026-11-17. Hardware video decode (23): H.264, HEVC, VP9,
VP8 and MPEG-2 in the kernel (2026-11-18). Charging with stock's 0–50 °C
window (15/11, 2026-11-20). The daily kernel is opensol113 (2026-11-20),
booted LK → U-Boot → systemd-boot (ESP) → EFI stub.
Details: [m2-gpu](../reports/2026-11-12/m2-gpu.md), [display](display.md),
[audio](audio.md), the series READMEs.

**Nothing has been sent yet.** Every patch needs the maintainer's review and sign-off
(see "Process"). Arseniy Velikanov and the dc-1-pmos community are credited
("DCO" below).

| # | Series | State | Blocker before sending |
|---|---|---|---|
| 01 | MT6789/DC-1 bindings (13): vendor prefix, board, timer, UART, WDT, I²C, efuse, MMC, pwrap, UFS host (+ resets), UFS PHY, MT6789 UFS and MMC clocks (2026-11-15) | ✅ checkpatch / dt_binding_check clean | Send together with 05 (bindings need a user) |
| 02 | MT6789 clocks **v3** of Arseniy Velikanov's series | ✅ hardware-tested; W=1 / checkpatch / dt_binding_check clean | Arseniy stays author (his posted v2 carries his Signed-off-by; abandoned; GPL: credit, cc him); our patch 1 adds `MUX_CLR_SET_UPD_FLAGS()` for the critical bus/firmware muxes (2026-11-18); mention the `imp_iic_wrap` orphan-parent and UFS reset-bank fixes; check the Advan X1 port hasn't posted its own MT6789 clocks |
| 03 | MT6789 pinctrl v1 | ✅ hardware-tested; W=1 / checkpatch / dt_binding_check clean | Credit Arseniy for the table port (attribution) |
| 04 | MT6789 SCPSYS power domains (+ DT node: MD, CONN, MFG0–3, AUDIO) | ✅ hardware-tested 2026-11-12; checkpatch / dt_binding_check / dtbs_check clean | Credit the community port (domain table) in the commit message. DISP + nested domains wait for mmsys clocks (12) |
| 05 | MT6789 dtsi + Daylight DC-1 dts | ✅ hardware-tested; dtbs_check 0, W=1 clean | 01–03 |
| 13 | MT6789 Mali-G57: clk-mux notifier fix, binding (MT8370 fallback), regulator coupler, GPU DT, DC-1 enable | ✅ hardware-tested 2026-11-12: panfrost renders, DVFS 390–1100 MHz verified in hardware | Needs 02's GPU clock fixes. Patches 4 and 5 (panfrost: PLL unprepared in system suspend; GPU supply off in runtime suspend, 2026-11-18, sending of 5 is the owner's call) go to dri-devel on their own; they build on Adrián Larumbe's RPM rework, merged for v7.4 |
| 10 | MT6789 cpufreq-hw variant (latency at +0x114) + binding; LVTS MT6789 (per-controller count_rc calibration) + binding; DT: performance domains, LVTS, 13 thermal zones with CPU/GPU cooling, CPU supplies; **LVTS reprogrammed on resume** (patches 5–6: move without functional change + fix, generic, 2026-11-16, split 2026-12-17); **LVTS configuration writes wait for the device-access bit** (patch 7, generic fix, `Fixes: f5f633b18234`, 2026-11-20) | ✅ hardware-tested 2026-11-13 (opensol30); patch 6 on opensol79: CPU scaling verified by loop timing, EDATA = computed values, zones bound to cpufreq/devfreq cooling; patch 7 on opensol113: 50/50 boots with all zones (before: probe -EIO on ~1 in 30 boots); see `patches/10-mt6789-thermal/README.md` | Credit the community port (layouts, init commands) in the commit message; send patches 5–7 separately (all LVTS SoCs) |
| 07 | MT6789 I²C controllers (DT only; MT8188 fallback), ILI2910 touch (compatible), pen as HID over I²C (binding: reset GPIO), DC-1 DT incl. lid switch (`gpio-keys`) and S-35390A RTC | ✅ hardware-tested 2026-11-12 (touch + pen events, tilt, eraser); lid/RTC 2026-11-14 (RTC reads; lid open state only); 4 simultaneous touch contacts 2026-11-20 | Lid closing never observed (a magnet didn't trigger it; needs the DC-1 cover) |
| 08 | mc3230: MC3416 + own binding (mount-matrix) | ✅ hardware-tested 2026-11-12 | — |
| 09 | RT4539 backlight driver (from datasheet DS4539-01) + binding, DC-1 frontlights + I²C aliases | ✅ hardware-tested 2026-11-12 (white + amber on, EN power cycle); low end checked in darkness 2026-11-20 (no visible difference between dimming modes, PFM, transitions) | MAINTAINERS entry (Alex) added 2026-11-18; dc-1-pmos warmth helpers are userspace, not a blocker |
| 11 | MT6789 multimedia IOMMU + SMI (+ two generic mtk_iommu fixes) | ✅ hardware-tested 2026-11-13 with the display | Credit the community port for the SoC tables (done in the commit message, 2026-11-18); the port header is our own, dual-licensed; explain the expected "direct mapping" warning (README) |
| 12 (12a–12f) | Display: mmsys clocks, mmsys/mutex, MIPI-TX, drm/mediatek data + cold-init fixes, NT36523 DC-1 panel, DT | ✅ hardware-tested 2026-11-13: cold init, DSC, 60/120 Hz, blank/unblank, 46/46 boots with a live panel | Arseniy as author (12a, credit only); dc-1-pmos panel data credited (12e); gamma via the `mt8195-disp-gamma` fallback (LUT verified in registers; the panel is black and white); DSC registers = LK's; panel mode clock = measured line rate (118.365/59.183 Hz, 2026-11-20); 12d to be split into fixes / pipeline / DSI postings |
| 14 | MT6789 USB: MUSB binding (MT6789, graph port), T-PHY binding + forced VBUS-valid, MUSB glue PHY-mode ordering fix, MUSB host start in OTG mode, gadget (un)bind during a host session, glue exit/remove balance fix, glue runtime/system PM (clocks gated when idle; needed for deep sleep), DT | ✅ hardware-tested 2026-11-14 (opensol53/55): device mode 480 Mbit/s with ECM/SSH; host mode with hubs, Ethernet, storage; opensol58: hub across boot | Property naming; community credited for the forced session bits (commit message); send 14/4–8 (MUSB) separately, 14/7 with a Fixes tag |
| 15 | MT6375: binding, MFD (banked regmap + regmap-irq), ADC, charger (battery limits, input from Type-C/PD or BC1.2), OTG boost regulator, TCPCI glue, bq27xxx and i2c-mt65xx fixes, DC-1 DT (self-powered DRP, sink 5/9/12 V, source 5 V / 500 mA) | ✅ hardware-tested 2026-11-14 (opensol45–50): PD 12 V / 3 A at boot and on replug, 1.9 A into the pack, OTG source (AirPods), BC1.2 DCP; checkpatch / dt_binding_check / dtbs_check clean | Long-charge heat check (owner); MAINTAINERS entry (Alex) added 2026-11-18; bq27xxx (15/7) and i2c-mt65xx (15/8) go separately. Since 2026-11-20: patch 11 stops charging outside the battery's `operating-range-celsius` (tested with a narrowed window), patch 10's RT9471 secondary keeps its CE pin off until enabled (the chip clears HZ on VBUS); parallel charging (12–13) untested on hardware |
| 16 | DC-1 battery, DT only: PMIC AUXADC enabled; i2c7 + BQ78Z100 pack gauge (mainline `bq27xxx`); VCN33 always on | ✅ hardware-tested 2026-11-14 (opensol41, installed): bq27xxx power supply, pack thermal zone and UPower all report; checkpatch / dtbs_check clean | After 05 and 07; what VCN33 feeds is unknown (stated in the DT comment) |
| 17 | MT6789 AFE as a variant of the mt8186 driver, DL1 cross-route control, aux devices in the MTK card, DC-1 card (GPIO amplifiers), DT | ✅ hardware-tested 2026-11-14 (owner listening): stereo, correct L/R, no pops or boot static; mics as dc-1-pmos; review rework (2026-12-17, opensol120): same mixer/DAPM/clocks, loopback A/B equal, owner's listening check OK, installed | Patch 2 split (2026-11-18); review rework 2026-12-17 (10 patches); ask MediaTek about AFE_ADDA_UL_DL_CON0 bit 28 on MT8186 in the cover letter; the card binding is covered by existing entries |
| 18 | ELAN MN29005 ambient light sensor: binding, IIO driver (ALS only, one-shot, auto range), DC-1 DT (I2C1) | ✅ hardware-tested 2026-11-15 (opensol65); W=1 / checkpatch / dt_binding_check / dtbs_check clean | Vendor `elan` unconfirmed (no datasheet; MediaTek GPL driver); MAINTAINERS entry (Alex) added 2026-11-18; supply rail unknown (stock reads it via the SCP) |
| 19 | MT6789 CPU idle states (CPU off, cluster off) + DC-1 s2idle state (SPM, board DT) | ✅ idle states installed (opensol63–66); s2idle state hardware-tested 2026-11-15 (opensol67–72): SPM deep sleep once unused clocks are off and USB idles; ≈2 mA with series 22 (2026-11-17) | Installs use the stub without `clk_ignore_unused` (`-sw-clk`) |
| 20 | mt76: MT7902 SDIO driver-own (no D2HRM3R ACK), power saving on by default for SDIO | ✅ hardware-tested 2026-11-15: 0 % loss with runtime PM + deep sleep, resume 15 ms instead of -EIO | Answered 2026-11-17: MediaTek's MT7902 commit (6d32fb257689) says runtime PM "is not yet supported"; the chip never reaches its deep sleep with or without it (`docs/power.md`), so patch 2's benefit is the SDIO polling only; linux-wireless |
| 21 | drm/mediatek + mtk-mutex: runtime PM in DDP components, bind driverless DITHER/POSTMASK/DSC (sync_state); no CMDQ request without `mboxes` (patch 4, 2026-11-18) | ✅ hardware-tested 2026-11-15 (opensol64): DISP off when blanked, clean unblank | Placement of the bind-only driver; test on a mainline MT8186/MT8195 board if possible |
| 22 | mmc: SDIO card quirk to re-probe (not resume) cards that lose power in suspend; MT7902 entry; DC-1 DT: Wi-Fi host without keep-power | ✅ hardware-tested 2026-11-17 (opensol82): 3/3 s2idle, Wi-Fi back after 7.6–7.9 s, BT up; W=1/CHECK_DTBS clean | mmc maintainers: quirk vs host/driver flag; MT7921S untested |
| 23 | media: mtk-vcodec firmware-less MT6789 decoders: H.264, VP8, VP9, MPEG-2, HEVC (two mainline fixes first: S_FMT busy, IRQ without context; binding, no-firmware type, hold-capture, shared VP9 layouts, 5 backends + shared code with buffer checks and try_ctrl); DT; reworked 2026-11-24 after the review, REMOVE_BUFS dropped (VP9 276/305 expected), not yet re-tested on the tablet | ✅ installed (opensol101, 2026-11-18): JVT-AVC_V1 129/135, JVT-FR-EXT 48/69, VP8 61/61, VP9 303/305, HEVC 142/147, MPEG-2 frame and field pictures; v4l2-compliance 57/57; fuzzing, concurrency and suspend clean; ~300 fps 1080p H.264, 4K HEVC ~80 / VP9 53 fps; checkpatch/dt_binding_check/CHECK_DTBS clean; playback +0.16 W (1080p30, zero-copy, 2026-11-20) | acceptability of LDVT/vendor-library-derived register knowledge; REMOVE_BUFS needs a vb2/m2m proposal on linux-media first |
| 24 | iio: mt6359-auxadc: MT6357/MT6358 impedance reading masked, MT6358 VBAT scale 3/1 (two fixes) | ✅ opensol104 (2026-11-18): `batt_v` = `bat_adc` (26399–26402 vs 26401) | none; `Fixes:` tags; linux-iio |
| 25 | scsi: ufs: ufs-mediatek: no `PA_TXHSADAPTTYPE` write on pre-UniPro-1.8 hosts | ✅ opensol106 (2026-11-18): the per-boot `dme-set … 0x15d4` error gone, HS-G3 x2 unchanged | none; `Fixes: 7212d624f863`; linux-scsi |
| 26 | drm/mediatek + panel: variable refresh rate on the MT6789 DSI (VFP early stop; `vrr_capable`/`VRR_ENABLED`; DC-1 panel range 6–120 Hz) | ✅ installed (opensol109, 2026-11-19): panel frames = flips from 60 down to 8/s, 6.2 Hz idle, flip 0.2 ms after the commit; static page ≈0.76 W at the floor vs ≈1.10 W at 118 Hz; W=1 + checkpatch clean. Range now 6–118 Hz (mode clock fix). mutter 51 only enables VRR for fullscreen windows; the owner's compositor will drive it |  where `vrr_capable` is set; the panel's range as `monitor_range`; the floor is by eye, no data sheet |
| 28 | drm: monochrome panels: `display_info.monochrome`, set for the DC-1 panel; drm/mediatek converts to grey with CCORR | ✅ installed (opensol121, 2026-12-25): coloured areas are an even grey, also after blanking; W=1 clean | is a flag in `drm_display_info` acceptable |
| — | dtbswap: live splash buffer + 8-byte payload alignment | Offered as [denysvitali/dc-1-pmos#25](https://github.com/denysvitali/dc-1-pmos/pull/25) (CI awaiting maintainer approval) | Their call |
| — | Community tree carried to v7.4-rc2 | Offered as draft [denysvitali/dc-1-linux-kernel#7](https://github.com/denysvitali/dc-1-linux-kernel/pull/7) | Their call; wait for v7.4 final |

Submission order once unblocked:
1. 02 and 03 to the clk and pinctrl maintainers. Each binding goes with its
   driver.
2. 01 + 05 to the MediaTek SoC tree, noting the dependency on 02/03 headers.

## Lessons M1 taught (keep these true in later series)

- **No coupled regulators in a DT without a matching coupler.** Mainline's
  generic coupler rejects non-always-on coupled rails, and `mt6358-regulator`
  then fails its whole probe.
- **Clock IDs must be dense per provider.** `mtk_clk_simple_probe()` sizes the
  table by count. Check with `scripts/tools/clkids.py check`.
- **A power domain may only reference clocks whose provider exists.**
  Otherwise the entire SCPSYS controller defers.
- **The bootloader framebuffer must be `no-map`** for simpledrm on arm64.
- Probes of `CLK_IS_CRITICAL`-less clock trees relied on LK's
  `clk_ignore_unused`/`pd_ignore_unused`. Done since: critical muxes marked
  (02/1), consumers added, and all three `*_ignore_unused` flags dropped
  (2026-11-20, `docs/power.md`).

## M2 — Daily-usable tablet

| # | Series | Subsystem |
|---|---|---|
| 04 | SCPSYS power domains (DISP + nested IPE/ISP/VENC/VDEC/CAM in the driver; their DT nodes come with 12). One extension: PWR_ON-first power-off order | pmdomain (Ulf Hansson) |
| 06 | (never made: the aliases went into 05/07; the Wi-Fi reset → `mmc-pwrseq-simple` rework is still owed, review 2026-11-22 blocker 7) | soc dts |
| 07 | I²C on MT6789 (DT only), ILI2910 touch, pen as HID over I²C (no wacom_i2c changes needed) | input (Dmitry Torokhov), DT (Rob Herring) |
| 08 | mc3230: add MC3416 (+ own binding for mount-matrix) | iio (Jonathan Cameron) |
| 09 | RT4539 backlight driver (one instance per chip, from the public datasheet) | backlight (Lee Jones, Daniel Thompson) |
| 10 | LVTS MT6789 data + thermal zones; cpufreq-hw MT6789 | thermal (Daniel Lezcano), cpufreq (Viresh Kumar) |
| 11 | MT6789 IOMMU/SMI/larb + GCE/CMDQ data | iommu (Yong Wu), mailbox |
| 12 | **Display**: mmsys clocks + routing, OVL/RDMA/DSC/DSI data, MIPI-TX PHY, NT36523 DC-1 panel | drm/mediatek (Chun-Kuang Hu, Philipp Zabel), drm/panel (Neil Armstrong) |
| 13 | Mali-G57: MT6789 compatible (MT8370 fallback, no panfrost change), GPU rail coupling (+ coupler entry), clk-mux notifier fix | drm/panfrost (Boris Brezillon, Steven Price), clk (Stephen Boyd), soc/mediatek |

Series 12 is the critical path. The community driver works because LK leaves
the pipeline running, and it then carries about 1.5k lines of choreography to
take ownership safely. Upstream will want a pipeline that initializes from
cold. The fixed MIPI-TX cold path (`DSI_SW_CTL_EN`, verified on hardware on
2026-08-24) shows cold init is achievable.

## M3 — Generic distros

- U-Boot MT6789 board as the `boot.img` payload; EFI boot. See
  [architecture](architecture.md#u-boot-as-the-bootimg-payload-installed-since-2026-11-18) and
  [`uboot/README.md`](../uboot/README.md) (installed on the DC-1
  2026-11-18: EFI boot from extlinux on UFS, keys, boot menu, microSD;
  since 2026-11-21 an ESP (the former `super` partition, GPT untouched)
  with systemd-boot as the default boot path; the series is in
  `uboot/patches/`). U-Boot series: `arm: mediatek` (MT6789 SoC), `board:
  mediatek` (MT6789 board, DC-1 defconfig); the DC-1 dts comes via
  dts/upstream once it is in Linux.
- Device and kernel packages in upstream pmaports. UCM to alsa-ucm-conf.
  hwdb to systemd.

## M4 — Power, charging, audio

| # | Series | Subsystem |
|---|---|---|
| 15 | MT6375 MFD + charger + TCPCI (modelled on mt6370) | mfd, power/supply (Sebastian Reichel), usb/typec (Heikki Krogerus) |
| 16 | **DT only, done 2026-11-14 (`patches/16-dc1-battery/`):** the BQ78Z100 pack gauge binds to mainline `bq27xxx` once VCN33 is on. Add i2c7, `ti,bq78z100` (no `monitored-battery`: the driver can't use it for this chip), VCN33 always-on, and enable the PMIC AUXADC (`docs/power.md`); the `mt6359-auxadc` MT6358 `batt_v` fix is series 24 | arm64 dts (the fix is series 24: iio) |
| 17 | **Done ahead of M4 (2026-11-14):** MT6789 as a variant of the mt8186 AFE driver (audio gates registered by the AFE driver, as on mt8186), DC-1 card in the mt8186-mt6366 machine | ASoC (Mark Brown) |
| 18 | **Done ahead of M4 (2026-11-15):** ELAN MN29005 ALS, new IIO driver (`patches/18-mn29005/`) | iio (Jonathan Cameron) |
| 19 | CPU idle states (DT); DC-1 s2idle state (SPM, board DT, boot-chain firmware; `docs/power.md` "Firmware rule") | arm64 dts |
| 20 | mt76: MT7902 SDIO driver-own fix, power saving on by default | linux-wireless |
| 22 | mmc: re-probe SDIO cards that can't resume after a power cut (card quirk, MT7902); DC-1 DT | mmc (Ulf Hansson), arm64 dts |
| 23 | media: mtk-vcodec: MT6789 decoders without firmware (H.264, VP8, VP9, MPEG-2, HEVC); DT | linux-media (MediaTek vcodec maintainers), arm64 dts |
| 21 | drm/mediatek + mtk-mutex: runtime PM in DDP comps, bind driverless comps (sync_state) | dri-devel / soc |
| 26 | drm/mediatek + panel: variable refresh rate on the MT6789 DSI (after 12; DSI adaptive sync is new to mainline) | dri-devel |

## Workarounds in the dc-1-pmos kernel and what replaces them

| Workaround | Replacement | State |
|---|---|---|
| `jagar_fbcon.c`, `head.S`/`setup.c`/`pi/map_*` checkpoints | `simple-framebuffer` (no-map) + simpledrm/fbcon | ✅ M1 |
| `init/main.c`, `fs/init.c` watchdog checkpoints | none needed (proven by bisect) | ✅ M1 |
| `clk.c` defaulting `clk_ignore_unused` | consumers in the DT, critical muxes (02/1); no `*_ignore_unused` since 2026-11-20 | ✅ |
| `mt6789-pm-domain.c` legacy/handoff, live overlays | generic SCPSYS data (04) | ✅ 04 |
| `cpuidle-jagar.c` | PSCI cpuidle with `idle-states` | ✅ 19 |
| `hall-switch.c` | `gpio-keys`, `SW_LID` | ✅ 07 (2026-11-14) |
| vendor AFE import (~14k lines) + four `mt6358` codec patches | MT6789 variant of the mt8186 AFE; codec unchanged (stereo HP mode + AFE cross-route in UCM) | ✅ 17 (2026-11-14) |
| `mediatek-cpufreq-hw` / LVTS community variants | small variant + data patches | ✅ 10 (2026-11-13) |
| `JAGAR:` trace prints | dropped | ✅ |

## Related MT6789 work (checked 2026-11-15; rechecked 2026-11-18)

- **2026-11-22:** the Advan X1 port reorganised its tree into upstream
  subsystem series (`patches/01-clk` … `07-dts`): MT6789 clocks (incl. IMP
  I²C wrapper and MMSYS), pinctrl, power domains, pwrap, regulator
  coupler, mmsys, mutex, SMI, SPI, I²C, efuse, watchdog, LVTS (2), DISP
  PWM, GPU, MIPI-TX, display pipeline, DSI/DSC, an ICNL9922C panel, SoC
  and board DTs. That overlaps 01–05, 10–13 almost one for one; not
  posted yet. The two should be coordinated before either is posted. Their mtk-pmic-keys fix was
  verified and became our series 27.

- **2026-11-18:** no MT6789 clock series on the lists since Arseniy's v2
  (July 2025). The Advan X1 port is very active (LVTS bring-up and
  touch commits on 2026-11-18) but hasn't posted its clock series. Adrián
  Larumbe's panfrost RPM/perfcnt series (v4, July 2026) is merged for
  v7.4 (`Consolidate device clock management and reset` etc.,
  2026-10-12); series 13's panfrost patches build on it.

- **MTKMainline** (github.com/MTKMainline, "MT6789/MT6768/MT6769V
  Mainline"): despite the name, no Linux kernel work. Android projects for
  the Samsung Galaxy A15 (MT6789): a Magisk module ("Nexusify"), LineageOS
  and TWRP device trees; inactive since 2026-01. Not useful.
- **mtk-mainline** (gitlab.com/mtk-mainline): mainline forks for older Helio
  SoCs (MT6755/62/63/68), inactive since 2023–24. No MT6789.
- **Advan X1 port** (github.com/sysretq0/advan-x1-port, MT6789 phone,
  started 2026-11-12): "email-ready" clock series (topckgen, apmixedsys,
  infracfg_ao + bindings) and SoC/board DTs on pristine mainline. **Overlaps
  series 02 / Velikanov's clock series:** check before sending clocks, to
  avoid two competing MT6789 clock series on the list.
- **Zinwa Q25 port** (github.com/wolf109909/zinwa-q25-linux, MT6789 phone,
  Linux 7.3.3): 24 SoC patches, including parts we don't have:
  `regulator: mtk-dvfsrc` (MT6789), `interconnect: mediatek` EMI (DRAM/vcore
  scaling, relevant for power), clock FHCTL, CMDQ, display PWM. Origin and
  sign-offs unchecked.
- **U-Boot for the Infinix Note 12 Pro** (github.com/mnnoee/u-boot-mtk-g99,
  branch mt6789-stable, fork of ellyq/u-boot-mtk-g99; U-Boot 2025.10-rc5,
  last push 2026-10-13): replaces LK by flashing U-Boot, wrapped in an LK
  container, into `lk_a`/`lk_b`. Display text, USB fastboot/ACM/UMS (MUSB,
  PIO), UFS, buttons work; SD card and booting Linux don't. **Not possible
  on the DC-1:** its preloader verifies LK's signature even when unlocked
  (see below), and our rule forbids writing `lk_*` anyway. Useful as
  reference for the M3 plan (U-Boot as the boot.img payload behind LK):
  MT6789 clocks, MUSB, display, pinctrl drivers for U-Boot.
- **Volla tablet vendor kernel** (github.com/HelloVolla/android_kernel_volla_mt8781,
  branch volla-16.0, MT8781 = MT6789 sibling, updated 2026-10): MediaTek's
  vendor GPL source, the reference the Advan port uses. Likely answers for
  suspend (SPM/lpm, the MCUSYS/system idle states), video decode (VDEC and
  its firmware path), the dual-charger algorithm (RT9471) and MUSB. Reference
  only: read, don't copy.

## Process

- **AI-generated patches (blocker before sending anything).** Every kernel
  patch in `patches/` was generated with an AI assistant, and the generators
  add the maintainer's `Signed-off-by`. The kernel's
  `Documentation/process/coding-assistants.rst` says AI agents must not add
  `Signed-off-by`: the human reviews the code, then adds their own sign-off
  and takes responsibility. `generated-content.rst` asks for transparency
  (which tools, which parts, how tested) in changelogs or the cover letter.
  Before sending: the maintainer reviews and signs each patch, and the cover
  letter discloses the assistance.
  - **Send path (2026-11-18):** `scripts/tools/prepare-send.sh <series>`
    exports a series from its branch with every `Signed-off-by: Alex
    Pawlowski` line the generators wrote removed (other people's sign-offs,
    e.g. Arseniy's in 02, stay), into `out/send/<series>/`, next to the
    series' `cover-letter.md`. After reviewing, sign with `git am`
    + `git rebase --exec 'git commit --amend --no-edit -s'` (or `b4 prep`
    + `b4 trailers`).
  - **Cover letters:** `patches/<series>/cover-letter.md`, one per series,
    with the disclosure below; lines marked `[ALEX]` are statements only
    the maintainer can make and must be checked or rewritten before sending.

  **Disclosure paragraph (template for every cover letter):**

  > Tool use: this series was written with an AI coding assistant
  > (Anthropic's Claude, in Claude Code). It wrote most of the code and the
  > changelogs, from the vendor kernel and boot-firmware state (GPL sources
  > and register dumps), the community port where credited, and
  > measurements on the device; it also ran the builds, checkpatch,
  > dt_binding_check/dtbs_check and the on-device tests listed above.
  > [ALEX] I have reviewed every patch, understand it, and tested it as
  > described; I take responsibility for it.

- **DCO.** Never forge anyone's `Signed-off-by`. Code from a posted series
  that carries its author's sign-off (Arseniy's v2) keeps him as author,
  plus our `Co-developed-by:`/`Signed-off-by:`. Code or data taken from the
  dc-1-pmos community tree, whose commits mostly lack sign-offs, goes in
  under DCO (b) (GPL-2.0 work, modified by us) with our sign-off and a
  credit line in the commit message (name + `Link:` to the community
  commit).
- **checkpatch state (2026-11-18, `--strict`, all series):** clean except
  findings kept on purpose: 02 Kconfig help shorter than 4 lines (as every
  MediaTek clock entry), 03 `MTK_PIN(` open-ended lines (mainline pinctrl
  table style), 12d one quoted crash-log line, 17 a non-const ops copy
  (intentional), 22 `(1<<21)` (the style of every quirk in `card.h`), 23
  two simple index macros and one clarity parenthesis. "New file,
  MAINTAINERS?" warnings: new drivers have entries (09, 15, 18, naming
  Alex); the rest is covered by subsystem entries.
- **Each patch must pass:**
  - `checkpatch.pl --strict`
  - `dt_binding_check` / `dtbs_check`
  - a W=1 build
  - a boot on the DC-1 via `scripts/dc1-test-kernel` (see
    [dev-loop](dev-loop.md))
- **Sending:** use `b4 prep` / `b4 send`.
- **Test claims:** every `Tested-by` names the hardware and the verification
  signal. For display, that means the TE GPIO edge rate and a DCS `0x0a`
  readback, not dmesg.
- **Community posts** (PRs and issues on dc-1-pmos and dc-1-linux-kernel) stay
  purely technical.
