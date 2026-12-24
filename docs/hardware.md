# DC-1 hardware and mainline status

Component identification comes from dc-1-pmos's
[hardware reference](https://github.com/denysvitali/dc-1-pmos/blob/main/docs/hardware.md),
which draws on FCC photos and live probing. "Community" means the pinned
`jagar` tree in `scripts/versions.env`. "Mainline" means the `MAINLINE_TAG`
(v7.4-rc2), checked against the tree on 2026-11-12. Status updated
2026-11-17.

Legend: ✅ in mainline · 🟢 done in an opensol series, hardware-tested, not yet sent · 🟡 mainline driver exists but needs a compatible, DT,
or small fix · 🔴 new driver required · ⚫ not upstreamable as written; needs
a redesign.

## SoC (MT6789 / MT8781V)

| Block | Community | Mainline | Upstream work |
|---|---|---|---|
| CPUs 2×A76 + 6×A55, GICv3, arch timer, PSCI | dtsi | 🟡 generic | dtsi only |
| Clock controllers (topckgen, apmixed, infra_ao, mfg, cam, img/ipe, mdp, vdec, venc, imp_iic_wrap, mcusys) | `clk-mt6789-*.c`, from Velikanov's port | 🟢 | **series 02** (Velikanov v3: generic bindings, dense IDs). mm + audsys clocks deferred to display/audio. MCUSYS untested on the DC-1 |
| Pinctrl / GPIO / EINT | `pinctrl-mt6789.c` | 🟢 | **series 03** (own binding like MT6878; rev1 mA drive) |
| SCPSYS power domains | `mt6789-pm-domain.c` plus "live overlay" bridges | 🟢 | **series 04**: data-only addition to `mtk-pm-domains` (MD, CONN, MFG0–3, AUDIO; DISP + nested with 12); overlay bridges dropped |
| PMIC wrapper (pwrap) | mt8195 fallback compatible | 🟢 | binding in **01**, node in **05** |
| UART, systimer, watchdog, efuse, SPI, I²C (×10) | fallback compatibles | 🟢/🟡 | UART/timer/WDT/efuse/I²C bindings in **01** and nodes (except I²C) in **05**; SPI binding and I²C nodes still to do |
| I²C wrapper clocks ("north/west" wrappers) | i2c-mt65xx hacks | ⚫ | model the wrappers as clocks, not i2c quirks |
| UFS host + M-PHY | `mt8183` fallback | 🟢 | bindings in **01** (incl. the reset lines the driver pulses on HCE enable), nodes in **05** |
| MSDC (microSD = MSDC0, MT7902 SDIO = MSDC1) | `mtk-sd` | 🟢 | binding in **01**, nodes in **05**; the Wi-Fi reset still uses a fixed-regulator hack (→ `mmc-pwrseq-simple`) |
| USB: MUSB OTG + T-PHY | musb/tphy changes | 🟢 | **series 14**: mainline MUSB glue + 2 glue fixes and 1 core fix; T-PHY forced VBUS-valid (VBUS goes to the MT6375); role switch from TCPM. Device mode (ECM/SSH over USB) and host mode (hubs, Ethernet, storage) tested 2026-11-14, host mode also with the hub attached across boot (opensol58); DMA since opensol60 (config + DMA zones + stub fix, no patch) |
| IOMMU (M4U) + SMI larbs | `mtk_iommu` / `mtk-smi` | 🟢 | **series 11**: MT6789 plat data, port header, two generic mtk_iommu fixes; boot splash identity-mapped via `iommu-addresses` instead of "preserve LK display" logic |
| GCE / CMDQ | `mtk-cmdq-mailbox` | 🟡 | compatible + plat data |
| Display: MMSYS, MUTEX, OVL/OVL-2L, RDMA, COLOR, CCORR, AAL, GAMMA, DITHER, POSTMASK, DSC, DSI | ~3.6k lines in `drm/mediatek` | 🟢 | **series 12 (12a–12f)**: MT6789 data the mt8186/mt8188 way plus cold-init fixes, no handoff choreography; **series 21**: DISP domain off when blanked; open: gamma LUT (relay) ([display](display.md)) |
| MIPI-TX (DSI PHY) | `phy-mtk-mipi-dsi-mt6789.c` | 🟢 | **series 12c** |
| GPU Mali-G57 MC2 | Panfrost + bridge hacks | 🟢 | **series 13**: MT8370-fallback compatible, regulator coupler entry, clk-mux notifier fix; DVFS 390–1100 MHz verified; throttled by series 10 |
| CPU DVFS | `mediatek-cpufreq-hw` variant | 🟢 | **series 10**: variant (latency register at +0x114) + binding; 500–2000 / 725–2200 MHz verified by loop timing |
| Thermal LVTS | `lvts_thermal` MT6789 data | 🟢 | **series 10**: MT6789 data, per-controller `count_rc` calibration (48-byte efuse stream at 0x1a4), 13 zones with CPU/GPU cooling; controllers reprogrammed on resume (patch 5: the deepest s2idle level powers their domain off); configuration writes wait for the device-access bit (patch 6: the probe failed with -EIO on ~1 in 30 boots before; 50/50 after) |
| cpuidle / suspend | WFI-only custom driver | 🟡 | **series 19** (+ 20 for Wi-Fi): PSCI cpuidle with the stock CPU-off/cluster-off states; s2idle with RTC and power-key wake through the SPM's deepest level (board DT, boot-chain firmware; `docs/power.md` "Firmware rule"); ≈2 mA asleep with the Wi-Fi card off (series 22, opensol82) |
| SCP (tinysys) | new mbox + scp driver | 🔴 | defer: RV55 RISC-V sensor hub, not loaded by LK (idle under our kernels); stock firmware drives the ALS; see [scp](scp.md) |
| Audio AFE | 13.9k-line vendor port | 🟢 | **series 17**: the MT6789 AFE is the MT8186 AFE (same registers, IRQs, memifs) → variant of the mainline mt8186 driver |
| Video decoder (VDEC) | — | 🟢 | **series 23**: firmware-less mtk-vcodec backends (H.264, HEVC, VP9, VP8, MPEG-2 via V4L2 stateless; no VCU/SCP firmware), installed since opensol101; see [video](video.md) |
| Video encoder, camera ISP, APU, modem, GNSS | — | — | out of scope (unused on DC-1, or no use case) |

## Board

| Function | Part | Bus | Community | Mainline | Upstream work |
|---|---|---|---|---|---|
| Panel | Novatek NT36523 module, black and white (reflective, no colour filter), 1200×1600, DSI + DSC, "60/120 Hz" (really 59.18/118.37 Hz at 672 Mbps per lane) | DSI0 | `panel-novatek-nt36523` variant | 🟢 | **series 12e**: DC-1 compatible + init table in the existing driver, no runtime gates; mode clock = measured line rate (257 707 kHz). **Series 26**: variable refresh 6–118 Hz (DSI VFP early stop) |
| Panel bias | TPS65132-style ± rail | I²C | regulator tweak | 🟡 | DT |
| Frontlight white / amber | 2× Richtek RT4539 | i2c-5 / i2c-2 | `rt4539.c` | 🟢 | **series 09**: backlight-class driver from the datasheet, one device per chip; the panel takes the white one as its `backlight` |
| Touch | Ilitek ILI2910 | I²C | `ilitek_ts_i2c` + new `tchip,ilitek` binding | 🟢 | **series 07**: existing `ilitek,ili2xxx` binding (compatible only) |
| Pen | Wacom EMR (W9000-class) | i2c-9 @0x09 | `wacom_i2c` + DT, regulators, window remap | 🟢 | **series 07**: HID over I²C (HID descriptor at 0x0001), no `wacom_i2c` changes; tilt and eraser work |
| Accelerometer | mCube MC3416 | i2c-6 | `mc3230` + MC3416 | 🟢 | **series 08**: MC3416 in `mc3230` + own binding with mount-matrix |
| Ambient light | ELAN MN29005 (ID 0x88) | i2c-1 @0x49 (GPIO132/133; SCP pins on stock) | new IIO driver `mn29005` | 🟢 | **series 18**: one-shot reads with three auto-selected gain ranges, `in_illuminance_raw` in high-gain counts (uncalibrated, no lux); hardware-tested on opensol65 2026-11-15 |
| Hall (cover) | GPIO1, active low | — | custom `hall-switch` driver | 🟢 | **series 07 DT**: `gpio-keys` `SW_LID`, wakeup source. **Never seen to change (2026-11-20):** a magnet along all edges front and back and held on the two built-in magnet spots, both poles: no interrupt, GPIO1 level stayed high (polled at 10 Hz); GPIO1 is GPIO mode, input, pull-up, as stock (a plain `hall-switch` on GPIO1, no supply); no rail that stock keeps on is off. Untested until someone tries the DC-1 cover |
| Keys | power/vol+ (PMIC), vol−/Quick/Back (keypad matrix) | — | `mtk-pmic-keys`, `mt6779-keypad` | 🟢 | DT in **05** (Quick Action/Back → KEY_PROG1/2) |
| PMIC | MT6366 (MT6358 family): regulators, RTC, keys, codec, FGADC | pwrap | `mt6358` | ✅/🟢 | regulators, RTC, keys ✅; codec ✅ unchanged (series 17 uses its stereo HP mode; no L/R patch needed); AUXADC 🟢 (`mt6359-auxadc`, enabled in series 16; MT6358 `batt_v` channel looks buggy in mainline, `docs/power.md`); the FGADC coulomb counter isn't needed (the pack gauge works) |
| Charger + Type-C PD | MT6375 | I²C | new charger + `tcpci_mt6375` | 🟢 | **series 15** (MFD + charger + OTG regulator + TCPCI, modelled on mt6370): PD 12 V / 3 A sink, 5 V / 500 mA source and BC1.2 (DCP → 1.5 A) and the ADC tested 2026-11-14; stops charging outside the battery's `operating-range-celsius` (DC-1: 0–50 °C, from the pack gauge; patch 11, 2026-11-20). Has a TS ADC channel; the board's thermistor network is unknown |
| 2nd charger | RT9471 | I²C7 @0x53 | unbound | ✅ + 🟢 | in-tree `rt9471` + **series 15 patches 9–10**: `richtek,secondary-charger` keeps input and charging off and its CE pin (GPIO151) deasserted until the primary enables it (the chip clears HZ when VBUS appears, so registers alone don't hold it off). Bound and held off since opensol112. Parallel-charging policy in the MT6375 driver (15/12–13), dormant until the DT link; untested on hardware (`docs/power.md`) |
| Pack gauge | TI BQ78Z100 @0x55 | i2c7 (stock 50 kHz) | disabled ("non-answering") | 🟢 | **series 16 (DT only), installed as opensol41:** mainline `bq27xxx` (`ti,bq78z100`). It needs the PMIC **VCN33** rail on at 3.3 V (stock: always-on; off under LK, which is why it NAKed). Capacity, learned full charge, cycle count, pack temperature. DT only (`docs/power.md`) |
| RTC | Seiko S35390A @0x30 | i2c8 | alarm IRQ support | 🟢 | **series 07 DT**: `rtc-s35390a` as `rtc1` (PMIC RTC stays `rtc0`); alarm output GPIO14 stays undescribed (stuck asserted) |
| Wi-Fi + BT | MT7902 SDIO | MSDC1 | `mt7921s` + `btmtksdio` | ✅/🟢 | DT in **05** (firmware is in linux-firmware); **series 20**: driver-own fix + power saving on by default (runtime PM, clean resume). The chip never reaches its own deep sleep (≈27 mA powered, `docs/power.md`), so **series 22** powers the card off in suspend and re-probes it (Wi-Fi back after ≈8 s) |
| Speaker amps | 2× RT9101 behind the codec's HP buffers, enables GPIO158/159, supply VIBR 2.8 V | — | machine driver | 🟢 | **series 17**: two `simple-audio-amplifier`s as card aux devices; the board swaps L/R (crossed in the AFE via UCM) |
| Mics | 2× DMIC | MT6366 AIN0/2 | — | 🟢 | **series 17**: codec DMIC mode → MTKAIF → UL1; level as on dc-1-pmos (≈ −60 dBFS speech, no software gain) |
| microSD | — | MSDC0 | ✅ | 🟢 | DT in **05**. Works in Linux and U-Boot (16 GB SDHC, 2026-11-18). Card detect (GPIO7, active low, pull-up) reads low with and without a card, so an empty slot gets probed (CMD8/CMD55 errors in Linux at boot) and insertion is only noticed through the edge (`uboot/README.md` stage 5) |
| Battery | 8000 mAh, 4.35 V | — | — | — | `simple-battery` node |

Unused on this board, out of scope: cameras, modem, GNSS, gyro,
magnetometer, NFC, the 6 GHz band.
