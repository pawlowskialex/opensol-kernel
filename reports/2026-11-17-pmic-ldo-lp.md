# MT6366 regulators vs the vendor suspend golden table (2026-11-17)

Research plus a prototype. Nothing was written to the tablet. The only
device access was read-only (`regulator_summary`). No vendor code was copied.

## Verdict

None of the six "gaps" is a gap against what the stock DC-1 actually runs.
The golden table `mtk_power_gs_6366_array.c` is MediaTek's generic MT6789 +
MT6366 reference. It disagrees with the DC-1 stock DT and with the DC-1
stock TF-A:

| Rail | Feeds on the DC-1 | Stock behaviour | Off / LP safe? |
|---|---|---|---|
| `vcn18` | SDIO host (MSDC1, Wi-Fi) I/O supply "vio-a", 1.8 V | on whenever the SDIO card is powered, including suspend (`keep-power-in-suspend`) | **no**, not while WLAN-3V3 is on |
| `vmc` | SDIO host I/O supply "vio-b", 1.8 V (on MT6358 boards VMC is the MSDC1 pad supply) | same as `vcn18` | **no**, not while WLAN-3V3 is on |
| `vcn28` | unknown, no consumer in either stock DT | `regulator-always-on` in the stock base DT | yes in practice (the `-sw-pm` test boot switched it off and nothing missed it). It only goes off once `regulator_ignore_unused` is gone |
| `vrf18` | panel VDDI (DSI `vddio`) | software-on. TF-A does **not** add SRCLKEN1 control | leave it. The HW1 on/off bit has no effect while software keeps it on |
| `vdram2` | DRAM VDDQ (0.6 V) | software-on, **no** SRCLKEN0 LP. TF-A leaves it out on purpose | unknown. MediaTek enables it on MT8186 (coreboot) but not on MT6789 |
| `vsram_core` | stock consumer `md_vsram` (modem SRAM, modem unused) | software-on, **no** LP. TF-A leaves it out | unknown, probably harmless |

Expected gain from changing any of them: on the order of an LDO's quiescent
current (tens of µA each; no datasheet, **estimate**). That is far below the
gauge's resolution. For comparison, switching off `vcn28`, `vbif28` and
`sdcard-io` made no measurable difference (power.md, 2026-11-15).

## Evidence

### What `vcn18` and `vmc` feed

- Stock dtbo: `mt6358_vcn18_reg` → `/fragment@40:vioa-supply` and
  `mt6358_vmc_reg` → `/fragment@40:viob-supply`
  (`device-data/factory/dtbo_a-overlay.dts:1741-1742`). The node itself is at
  `:972-1017`: `mmc1` (the SDIO host at 11240000, for the MT7902), with
  `keep-power-in-suspend` at `:993` and vioa/viob at `:1002-1003`.
  Fragments 37/38 (`:913-929`) pin both rails to 1.8 V.
- Stock driver: the stock `mtk-sd` driver (platform driver list: `mtk-sd:
  11230000.mmc 11240000.mmc`) is Daylight's patched `mtk-sd.c`
  (github.com/makedaylight/android_kernel_5.10_daylight_mt6789,
  `drivers/mmc/host/mtk-sd.c`). It gets `vioa`/`viob` as optional supplies
  (`:4387-4405`), enables them at `MMC_POWER_UP` (`:2559-2571`) and disables
  them at `MMC_POWER_OFF` (`:2613-2620`). The LineageOS tree's `mtk-mmc.c`
  doesn't have them; that is not the driver stock uses.
- With `keep-power-in-suspend` the card is not powered off in system
  suspend. So on stock both rails stay on in suspend whenever Wi-Fi is up.
- Mainline precedent: MT6358's VMC is the SDIO/SD host's `vqmmc-supply` on
  `mt8183-evb.dts:135` and `mt8183-pumpkin.dts:221` (SDIO, also
  `keep-power-in-suspend`).

### Who sets up SRCLKEN low-power control on this board: the stock TF-A

- `tee_a.bin` (BL31 v2.4, built 2026-02-10) contains the init names
  `pmic_lowpower_init` and `spm_lp_setting_init`. Its code at 0x11a00-0x12348
  (disassembled with binutils from `nix shell nixpkgs#binutils-unwrapped-all-targets`)
  read-modify-writes PMIC registers through the pwrap. It always sets OP_CFG
  first, then OP_EN:
  - one function sets bit 1 (HW0 = SRCLKEN0, low-power) for vcore, vmodem,
    vs1, vs2, vdram1, vsram_others, vxo22, vmddr, va12, vaux18, vaud28 and
    vusb. It also gives vrf12/vfe28 HW1 on/off control (CFG bit 2 cleared,
    EN bit 2 set) and vbif28 HW0 on/off control;
  - a second function does the same with bit 3 (HW2, deep idle), without
    vaud28.
- **No reference to vdram2 (0x1b0a/0x1b10), vsram_core (0x1ca4/0x1caa) or
  vrf18 (0x1c1e/0x1c24)** anywhere in the image (MOVZ immediate scan,
  `/tmp/pmic-ldo/scripts/immscan2.py`). Every rail it does handle shows up
  at 2-4 sites. This matches the live awake state exactly: every other
  golden OP entry matches, and vcore has 0x1490 = 0xb (SW+HW0+HW2).
- The table matches coreboot's MT8186 + MT6366 `lp_setting[]`
  (coreboot `src/soc/mediatek/mt8186/mt6366.c:190-300`, commit f9d72e3745a7)
  except for VDRAM2 HW0 LP (`:272-274`) and VRF18 HW1 (`:224`). Coreboot
  switches VSRAM_CORE off entirely on MT8186 (`:180-183`).
- Upstream TF-A has the same design for MT8189
  (`plat/mediatek/drivers/spm/mt8189/mt_spm_pmic_lp.c`): `spm_lp_setting_init`
  at platform setup plus per-suspend changes in `do_spm_low_power`. So the
  owner of this configuration on these SoCs is TF-A, and MT6789's TF-A
  chose not to put vdram2/vsram_core into LP.
- The LineageOS vendor kernel has no PMIC LP code (no `pmic_lp_setting`).
  The golden table is only used by an on-demand debugfs compare
  (`lpm/modules/debug/mt6789/dbg_power_gs.c:15-35`).

### Field layout (verified)

Bit names are from coreboot (`RG_*_SW_OP_EN` [0], `HW0_OP_EN` [1],
`HW1_OP_EN` [2], `HW2_OP_EN` [3]; `HWn_OP_CFG` same bits, 1 = low-power,
0 = on/off). The vcore case matches: OP_EN 0x1490 = 0xb, OP_CFG 0x1496 =
0x10a. Register offsets from CON0 (checked against every OP entry in the
golden table, `/tmp/pmic-ldo` script, all 37 match): bucks OP_EN +0x8 /
OP_CFG +0xe; LDOs +0x2 / +0x8; VSRAM LDOs (incl. MT6366 VSRAM_CORE, CON0
0x1c9c) +0x8 / +0xe.

## How LP mode should be modelled upstream

- Mainline `mt6358-regulator.c` never touches OP_EN/OP_CFG. Its modes are
  only buck AUTO/FORCE_PWM (`mt6358_map_mode`); LDOs have no modes.
- `mt6359-regulator.c`, `mt6315-regulator.c`: REGULATOR_MODE_IDLE = the
  *software* LP bit (forced LP, always). That is wrong for a rail that has to
  run at full load while awake.
- `mt6363-regulator.c` (2025, MediaTek/Collabora): treats OP_EN/OP_CFG as
  **firmware-owned**. It saves them at probe (`mt6363_backup_op_setting`,
  `:693-713`) and restores them in `set_load` below `lp_imax_uA`
  (`:450-480`). No DT property.
- `regulator-state-mem { regulator-mode = ...; }` does not fit.
  `regulator_get_suspend_state()` returns NULL for `PM_SUSPEND_TO_IDLE`
  (`drivers/regulator/core.c:567-583`), and MT6789 has only s2idle (no PSCI
  SYSTEM_SUSPEND). Also, the hardware applies the setting whenever SRCLKEN0
  drops, not only in system suspend.
- Closest precedents for DT-described hardware sleep-signal control:
  `ti,regulator-ext-sleep-control` (`mfd/ti,tps65910.yaml:106`) and
  `maxim,active-fps-source`/`maxim,suspend-fps-source`
  (`regulator/maxim,max77620-regulator.yaml:61`). Rohm's `bd71815` writes
  such settings from `.of_parse_cb` (`set_hw_dvs_levels`).
- So the upstream-shaped design is an **optional vendor property per
  regulator, applied in `.of_parse_cb`**. Without the property the firmware's
  setting stays, which keeps behaviour unchanged for every existing board.
  Realistically it can only go upstream with a user that is justified. On
  the DC-1 that contradicts MediaTek's own firmware choice, so **I don't
  recommend sending it**, unless the staged test below shows a benefit, which
  is unlikely to be measurable.
- For `vcn18`/`vmc` the upstream-correct model is consumer control by the
  SDIO host: `vqmmc-supply = <&mt6366_vmc_reg>` on `&mmc1`, as on
  MT8183 EVB/Pumpkin. The WLAN reset line, now abused as `vqmmc`
  (`reg_wlan_rst`), moves to an `mmc-pwrseq-simple` `reset-gpios`. Mainline
  `mtk-sd` has no second I/O supply, so `vcn18` stays `regulator-always-on`
  with a comment. This touches the Wi-Fi power path and only saves anything
  if the chip is powered off across suspend (the pending owner decision).
  So it is **not prototyped**: coordinate it with the MT7902 work.
- `vcn28`: our DT is already right (no always-on, no consumer). It goes off
  with the `-sw-pm` stub (no `regulator_ignore_unused`). That's a stub
  matter, not a kernel patch.

## Prototype (worktree `/work/wt/pmic-ldo`, branch `wip/pmic-ldo`, on `opensol/m2-integration` 195f28bdd)

1. `64cc34050` regulator: dt-bindings: mediatek,mt6358: Add SRCLKEN
   low-power control. Adds `mediatek,srclken-lp` (uint32 array, 1-3 items,
   values 0-2) to every regulator node via `$defs`; the example uses it on
   vmddr.
2. `63f5e7967` regulator: mt6358: Support SRCLKEN-controlled low-power mode.
   Adds `op_en_reg`/`op_cfg_reg` per regulator type and `.of_parse_cb`:
   sets OP_CFG bits, then OP_EN bits (the same order as TF-A); without the
   property it does nothing.
3. `c49ec74a5` (EXPERIMENTAL) dts: dc1: `mediatek,srclken-lp = <0>` on
   `vsram-core`.
4. `f7b74d833` (EXPERIMENTAL) dts: dc1: the same on `vdram2`.

Checks (build dir `/work/build/pmic-ldo`, config from opensol74 +
olddefconfig, LLVM=1): W=1 `drivers/regulator/mt6358-regulator.o` clean;
`dt_binding_check DT_SCHEMA_FILES=regulator/mediatek,mt6358-regulator.yaml`
clean; `CHECK_DTBS=y mediatek/mt8781-daylight-dc1.dtb` clean (negative test:
`<3>` is rejected); CHECK_DTBS for mt8183-evb/pumpkin/kukui-krane and
mt8186-evb/corsola steelix/magneton: no regulator warnings (only the
existing sound `model` warnings); `make dtbs` OK. `checkpatch --strict`:
only "Missing Signed-off-by" (by policy). No kernel image was built.

## Staged test plan (only if the owner wants it; benefit not measurable)

Registers (pwrap regmap, `sudo cat /sys/kernel/debug/regmap/10026000.pwrap/registers`):
VDRAM2 CON0 0x1b08, OP_EN 0x1b0a, OP_CFG 0x1b10; VSRAM_CORE CON0 0x1c9c,
OP_EN 0x1ca4, OP_CFG 0x1caa.
Today (opensol74, from the saved dump `/tmp/gs/live.txt`; the tablet was unreachable for a re-read): 1b08 0001, 1b0a 0001, 1b10 0000, 1c9c 0001, 1ca4 0001,
1caa 0000.

0. Build: `scripts/opensol kbuild c49ec74a5 /opensol/configs/dc1-display.config
   -opensol76 opensol76` (stage 1), and `f7b74d833` → `opensol77` (stage 2).
1. **Stage 1: vsram_core** (risk: low-medium; the load is unknown, a failure
   shows up as a hang or crash in or after s2idle).
   `boot-trials.sh opensol76 1 --stub /work/out/dtbswap-trace-sw-clk.bin`.
   Expect: 1ca4 **0003**, 1caa **0002**, everything else as today; TE 236;
   `regulator_summary` unchanged. Then three 120 s s2idle cycles
   (`/var/tmp/opensol-s2idle-measure.sh 120` under `systemd-run`): resume
   OK, SPM flags 0x84c/0x850 still 0xf8001bff/0x4001e06e, display, touch
   and Wi-Fi back, dmesg clean.
2. **Stage 2: + vdram2** (risk: medium-high; this is the DRAM VDDQ rail and
   a failure can corrupt memory on resume). `sync` first and keep writes
   minimal. `boot-trials.sh opensol77 1 ...`. Expect: 1b0a **0003**, 1b10
   **0002**, plus the stage 1 values. Before suspending, fill RAM with a
   checksummed pattern (`head -c 1G /dev/urandom > /dev/shm/p &&
   sha256sum /dev/shm/p`). Run three 120 s s2idle cycles and one of 1800 s,
   and re-check the sum after each. Any mismatch, oops or hang: stop.
3. Optional measurement: 2 × 1800 s against opensol74 with the same
   pre-sleep load. Expected Δ ≪ 1 mA, so probably inconclusive.

**Undo: the bits probably survive a warm reboot.** Nothing in TF-A clears
them, and whether the preloader or a PMIC watchdog reset does is unknown. So
after going back to opensol74 (`reinstall-slot-b.sh`), read the six
registers. If 0x1b0a/0x1ca4 are still 0x0003, power off fully (USB
unplugged), wait about 10 s, power on and read again. **Unverified:** that a
PMIC power-off resets them. If it doesn't, a one-off kernel that clears the
bits would be needed. Write the result into power.md either way.

## Uncertain

- The exact LP/enable arbitration between the software and SRCLKEN sources
  is inferred from MediaTek's own configurations (TF-A, coreboot, golden
  table), not from a datasheet.
- Why MediaTek's MT6789 TF-A leaves out vdram2/vsram_core, and what else
  `vsram_core` feeds on MT6789 besides the modem SRAM.
- LDO quiescent currents (no datasheet), hence the savings estimate.
- What `vcn28` feeds; which pin `vcn18` really powers (an MSDC1 pad group
  or the MT7902's VIO).
- Whether PMIC registers reset on warm reboot or power-off.
