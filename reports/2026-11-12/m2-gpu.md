# M2 step 1: power domains and the GPU on mainline (2026-11-12)

**Kernel:** v7.4-rc2 plus series 02 (clocks v3, with GPU clock fixes), 03,
04 (SCPSYS power domains) and 13 (GPU). This is branch
`opensol/m2-integration`, built as `7.4.0-rc2-opensol14`.
**DTB:** 05 plus the three M2 DT commits (`patches/make-dts-m2.py`).
`dtbs_check` and W=1 report 0 findings.

## Result

| | |
|---|---|
| Boot to SSH | about 35 s, 0 deferred probes |
| Power domains | MD, CONN, MFG0–3, AUDIO registered, all off at probe. MFG0–3 power on and off under panfrost |
| GPU | Mali-G57 MC2 (`id 0x9093`, 2 cores) on panfrost. `Mali-G57 MC2 (Panfrost)` renders with a correct readback pixel |
| DVFS | 390–1100 MHz, verified in hardware: the mux reads MFGPLL, and frame time × MHz stays ≈ 35 k across 4 OPPs |
| GPU rails | VGPU 675–900 mV per OPP. VSRAM_GPU is held at VGPU + 100 mV (775–950 mV) by `mtk-regulator-coupler` |
| MAINPLL | stays at 2184 MHz |

## What this step taught us

1. **The community's 100 µs post-ack power-on delay isn't needed.**
   MediaTek's MT6781 sequences (same SPM layout) have none, and the MFG
   domains cycle fine without it. The PWR_ON-before-PWR_ON_2ND power-off
   order is kept, because MT6781's code does that on every domain.
2. **The GPU's reference mux could have retuned MAINPLL.**
   - `mfg_ref_sel` is parent 0 of the GPU mux and forwards rate requests to
     MAINPLL dividers.
   - CCF prefers the first parent on a tie, and 390 MHz is exactly MAINPLL/6
     at 2340 MHz.
   - LK leaves the GPU on that path (364 MHz).
   - Fix: `mfg_ref_sel` no longer forwards rate requests (series 02).
3. **Mainline's MediaTek MFG mux notifier undoes reparenting.**
   - It restores the parent it saw before the rate change. On the first
     change the core moves the mux to MFGPLL, so the hardware went back to
     364 MHz while devfreq reported up to 1100 MHz.
   - Caught by reading `CLK_CFG_4` and by frame times that were flat across
     OPPs.
   - Fixed generically (series 13, patch 1). MT8186/MT8188 don't hit it,
     because their firmware leaves the mux on the PLL.
4. **The GPU clock gate needs `CLK_SET_RATE_PARENT`.** Without it, devfreq
   scales only the voltage.
5. **Panfrost needs no code.** MT6789's data is MT8370's, so the binding uses
   MT8370 as a fallback compatible.

## Test-loop incident: dc1-boot-sync was never paused

On every test-slot boot, including the M1 boots, `dc1-boot-sync` did three
things:
- downloaded the release `jagar-boot.img`;
- wrote it to `boot_a`, the proven slot;
- re-armed that slot.

The mask from the M1 session never held: the dc-1-pmos initramfs
(`installer/src/system/boot.sh`) lifts it on every boot.

- **Damage:** none. `boot_a` still matches the 09:38 backup (sha256
  `5977ee5c…`).
- **Fix:** a drop-in `ConditionPathExists=!/var/lib/dc1/no-auto-update`.
  `dc1-test-kernel` now refuses to stage without it. See `docs/dev-loop.md`.

## Open

- **Device-link messages.** The power controller logs "Failed to create
  device link (0x180) with supplier mt6358-regulator" for MFG0 and MFG1 at
  0.15 s. The domain supplies work. Not root-caused.
- **No thermal throttling until LVTS (series 10).** dc-1-pmos userspace sets
  an 812 MHz floor at boot.
- **GNOME still composites in software.** Mutter's KMS device is simpledrm,
  and the display series (12) fixes that.
- **Credit before sending:** Denys Vitali for the domain table (04), and
  Arseniy Velikanov for 02.
