# Power: battery, charging (M4, series 15/16): findings

Started 2026-11-14. The page is a journal in time order; this first section
is the summary to read.

## Summary (2026-11-21, opensol113 installed)

- **Battery (series 16, DT only):** the BQ78Z100 pack gauge on i2c7 works
  with mainline `bq27xxx` once the PMIC's VCN33 rail is on (stock keeps it
  on; LK leaves it off). Power supply `bq78z100-0`, a pack-temperature
  thermal zone, UPower. The PMIC AUXADC is enabled too.
- **Charger (series 15):** our MT6375 drivers, modelled on mainline MT6370:
  MFD core (banked regmap, edge-only IRQ, `regmap-irq`), ADC (IIO), charger,
  OTG boost regulator, TCPCI glue. Plus two generic fixes: bq27xxx "full
  while unsupplied" and the i2c-mt65xx bus-supply lookup.
  - Charge current 2 A, CV 4.35 V (stock values, from the `battery` node).
  - Input from the USB-C PD contract (TCPM power supply; 12 V / 3 A on the
    owner's 100 W charger, measured 1.9 A into the pack), else BC1.2 (USB-A
    wall charger → 1.5 A), else 500 mA.
  - Source role for accessories: 5 V / 500 mA (AirPods case charged).
  - Charger ADC: VBUS, IBUS, VSYS, VBAT, IBAT, die temperature, TS.
  - **Battery temperature window (15/11, 2026-11-20):** charging stops
    outside the battery's `operating-range-celsius` (DC-1: 0–50 °C, as
    stock) using the pack gauge's temperature ("Battery temperature
    window" below).
- **Open:** a long charge from below 80 % (heat at 2 A); the TCPC's
  "I2C interface error" fault (masked, source unknown); the window's
  resume/cold side and behaviour across s2idle. (MAINTAINERS added; the
  `mt6359-auxadc` MT6358 `batt_v` fix is series 24, 2026-11-18.)
- **Idle power and suspend (series 19, 20, 21, 22, 10/5, 13/4, 14/8;
  sections at the end):** PSCI CPU idle states, `NO_HZ_IDLE`, MT7902
  runtime PM (driver-own fix), display power domain off when blanked,
  unused clocks off, MUSB runtime PM, panfrost releasing its PLL in
  suspend. s2idle reaches the SPM's deepest level (infra off, 32 kHz; SPM
  firmware from the boot chain, DC-1 board DT only, "Firmware rule"),
  with RTC and power-key wake. **0.97 W screen on, 0.37 W blanked,
  ≈2 mA asleep** (was 72 → 42 → 30 mA; the last 27 mA were the MT7902,
  which never deep-sleeps on its own and is now powered off in suspend and
  re-probed, series 22). LVTS is reprogrammed after the infra power-off
  (10/5). Since 2026-11-20 no `*_ignore_unused` flags: `vcn28` and
  `vbif28` go off at boot, nothing changes in sleep. Ruled out for sleep: DVFSRC (vcore already 0.55 V in sleep),
  PMIC low-power settings (match stock TF-A), Type-C DRP, other MT7902
  firmware builds (only linux-firmware's works with mt76).
- **Second charger:** the RT9471 charges in parallel on stock (2 A + 2 A).
  Ours is bound and held off by its CE pin (15/10; the chip clears HZ when
  VBUS appears); the parallel-charging policy (15/12–13) waits for the
  2 A heat check and a watched test ("Second charger", "RT9471 held off by
  its enable pin" below).
- **Pitfalls found here:** VCN33 for the gauge; the MT6375 forwards only
  interrupt edges (stuck alerts silence the TCPC); the regulator core's
  child-node supply lookup (i2c5 deadlock); probe cycles between charger,
  TCPC and OTG regulator; TCPM ignores CC changes during its port reset
  (hence `self-powered`). Each is described where it was found below.

## Battery gauge findings (morning of 2026-11-14, opensol41)

- **Installed: opensol41 = opensol37 + series 16** (`patches/16-dc1-battery/`,
  DT only). The battery shows up in the kernel (`bq78z100-0`, plus a
  thermal zone with the pack temperature) and in UPower/GNOME. Charging
  is still unmanaged (below); series 15 is next.
- **The BQ78Z100 pack gauge works with mainline `bq27xxx`.** It only
  needs the PMIC **VCN33** rail on (stock keeps it on permanently at
  3.3 V). With the rail off, every address on the pack side NAKs. That is
  why dc-1-pmos never got an ACK at `0x55`. Bound at runtime as
  `bq78z100`, the unmodified mainline driver reports everything stock
  Sol:OS reports: 96 %, 4.167 V, 26.8 °C, cycle count 4, full charge
  7810 mAh, design 7800 mAh, health Good.
  - This gives a learned capacity, a real state of charge and a live
    **pack temperature**, with no new gauge driver. The community's
    `mt6358_fg` coulomb counter (series 16 as planned) is not needed for
    the battery.
- **Which rail: VCN33 alone** (bisected with opensol40p, below). VSIM1,
  which stock also keeps on, is not needed. We don't know what VCN33 feeds
  on the board. Most likely it's the pull-up or level-shifter supply of
  the pack-side I²C, since `0x53` on the same bus answers without it.
- **PMIC AUXADC (MT6366):** the mainline `mt6359-auxadc` driver works
  once the DT node is enabled. The community disabled it only to keep the
  accelerometer at `iio:device0`; the accelerometer still gets
  `iio:device0` with the ADC enabled. There is a mainline bug in its
  MT6358 `batt_v` channel (below).
- **Charger (MT6375) on opensol kernels:** unmanaged. It runs on what LK
  programmed: input limit 500 mA, charge current 500 mA, CV 4.35 V,
  14.5 V OVP, charger watchdog off. That is conservative and safe, but
  slow: under load the tablet can discharge while plugged in (dc-1-pmos
  measured −250 mA at 500 mA input).

## Charger registers as LK leaves them (2026-11-14, opensol37 and 38p)

Read with `scripts/tools/i2c-regs.py 5 34 …` (MT6375 PMU bank, i2c5
`0x34`). Same values on both boots:

| Reg | Value | Meaning |
|---|---|---|
| 0x00 | 0x72 | vendor 0x7, rev 2 |
| 0x20 CHG_TOP1 | 0xb3 | CHG_EN = 1 |
| 0x21 CHG_TOP2 | 0x43 | VBUS OVP 14.5 V |
| 0x22 AICR | 0x12 | 500 mA input limit |
| 0x23 MIVR | 0x06 | 4.5 V input regulation |
| 0x25 VCHG | 0x2d | CV 4.35 V |
| 0x26 ICHG | 0x0a | 500 mA charge current |
| 0x2a CHG_WDT | 0x01 | watchdog off |
| 0x34 CHG_STAT | 0x05 | state 5 (end of charge) |
| 0xe0 STAT0 | 0xe1 | power good (plugged in) |

## Pack gauge (BQ78Z100, i2c7 `0x55`)

- **Bus:** i2c7 `@11f00000`, pins GPIO144/145 function 1. The secondary
  charger RT9471 at `0x53` answers with or without the rail. Without an
  `i2c7` alias the bus is `i2c-10`.
- **Stock settings** (factory `dtbo_a`, fragment 55): i2c7 at **50 kHz**,
  a `default` pin state with `bias-pull-up = <MTK_PULL_SET_RSEL_111>`
  (and `drive-strength-adv = 7`) and a `sleep` state with RSEL_000.
  Its children are the simple-battery node and
  `fuel-gauge@55 { compatible = "ti,bq78z100"; charger = <&mt6375_chg>;
  io-channels = <&auxadc 3>; io-channel-names = "version-channel";
  version-lookup-table = <52 1 312 2 615 3 905 4>; max_bat_temp = 50; … }`.
  The `version-channel` is the **SoC** AUXADC channel 3, a pack-variant
  ID; the label resolves to `/fragment@55/.../io-channels`, i.e.
  `auxadc`, not the PMIC.
- **Stock always-on rails** (fragments 45–50 and 53): vio28, vdram1,
  vdram2, vbif28, vaux18, vsim1, and `vcn33_wifi` at 3.3 V. Under
  opensol37 VCN33 (left at 3.5 V) and VSIM1 (1.86 V) are **off**. Everything
  else on that list is on.
- **Stock disables MediaTek's own gauge:** `mtk_gauge` gets
  `DISABLE_MTKBATTERY = 1` (fragment 57). Stock's `battery` power supply
  (TI, serial `ID_004_UTL`) is the BQ. The MT6358 battery profile in the
  base DT (Q_MAX ≈ 3000 mAh, 4.32 → 2.80 V) is MediaTek reference data,
  not this 8000 mAh pack.
- **Register map:** the bq27z561-style standard commands (what `bq27xxx`
  uses for `bq78z100`), *not* SBS. Values at 2026-11-14 ~09:15, plugged
  in, charger in end-of-charge:

  | Cmd | Value | Meaning |
  |---|---|---|
  | 0x06 Temperature | 0x0bb7 | 26.8 °C |
  | 0x08 Voltage | 0x1043 | 4163 mV |
  | 0x0a BatteryStatus | 0x00e0 | INIT, DSG, FC (fully charged) |
  | 0x0c Current | 0 | |
  | 0x10 RemainingCapacity | 0x1d26 | 7462 mAh |
  | 0x12 FullChargeCapacity | 0x1e82 | 7810 mAh |
  | 0x2a CycleCount | 4 | |
  | 0x2c RelativeStateOfCharge | 0x60 | 96 % |
  | 0x2e StateOfHealth | 0x64 | 100 % |
  | 0x30 ChargingVoltage | 0 | the pack requests no charge (FC) |
  | 0x32 ChargingCurrent | 0 | |
  | 0x3c DesignCapacity | 0x1e78 | 7800 mAh |

- **The pack reports what it wants charged:** ChargingVoltage and
  ChargingCurrent (0 at "fully charged") plus a temperature, the inputs a
  safe charge policy needs. dc-1-pmos currently charges at 3.15 A with no
  pack temperature.
- **Board-side voltage at "full":** the PMIC BATADC reads 4.349 V (= the
  charger CV) while the pack says 4.167 V at ~0 mA. The pack has
  presumably opened its charge FET at FC, so the board side floats at CV.
- The SoC AUXADC `version-channel` is not read yet; our DT doesn't enable
  the SoC AUXADC.

## PMIC AUXADC (MT6366, mainline `mt6359-auxadc`)

- Enabled by dropping `status = "disabled"` from the `adc` node
  (opensol38p). It shows up as `iio:device1`, `MT6358`.
- **The first BATADC read after probe was wrong** (raw 21965, 3.62 V).
  Every later read was 26391–26396, 4.349 V. The probe resets the ADC;
  the first conversion after that may not be settled.
- **Mainline bug, MT6358 `batt_v` (VBAT impedance channel):**
  `mt6358_read_imp()` returns the register without masking the ready bit
  15 (raw 59164 = 0x8000 | 26396), and the channel uses the MT6359 ratio
  7/2. Masked, its raw equals BATADC's (26396 vs 26395), which uses 3/1,
  so 7/2 would give 5.07 V. The ratio for MT6358/MT6366 should be 3/1.
  Possible upstream fix; check the MT6358 datasheet or vendor driver
  first.
- `batt_temp` (BAT_TEMP, ratio 2/1) reads raw ≈ 920 = 809 mV. Stock's
  NTC pull-up is `RBAT_PULL_UP_VOLT = 2800`; the pull-up resistor isn't in
  the DT. Whether BAT_TEMP is wired to a pack NTC at all is open. The BQ
  temperature makes it moot.

## Probe kernels (debug only, branch `opensol/debug-power` in `/work/linux`)

| Kernel | DT change on top of opensol37 | Result |
|---|---|---|
| opensol38p | PMIC AUXADC enabled; i2c7 at 100 kHz, no children | ADC works; `0x53` ACK, `0x55` NAK (same as dc-1-pmos) |
| opensol39p | + VCN33 3.3 V always-on, + `vsim1` node always-on, i2c7 at 50 kHz | **`0x55` ACKs**; `bq27xxx` binds and reports correctly |
| opensol40p | VSIM1 back to boot state (off), only VCN33 always-on | **`0x55` ACKs**: VCN33 is the rail |

All three are single test boots via `boot-trials.sh` (live panel, TE
236/2 s), then `reinstall-slot-b.sh` back to opensol37. The patches are in
`patches/debug/power/` (branches `opensol/debug-power` and
`opensol/debug-power-vcn33only` in `/work/linux`). Factory dumps (read-only
`cat` of `vendor_boot_a` and `dtbo_a`): `device-data/factory/`
(git-ignored), decompiled as `vendor_boot_a-base.dts` and
`dtbo_a-overlay.dts`. No device changes remain: opensol37 is back on
slot b (marked successful, metadata crc `0xc564513f` as before), and the
probe kernels' modules have been deleted.

## Consequences for the upstream plan

- **Series 16 shrinks to DT:** an `i2c7` node with pins, a
  `ti,bq78z100` node (in the end without `monitored-battery`: the driver
  can't use it for this chip), and VCN33 always-on at 3.3 V. Mainline `bq27xxx` binds it as is. The DT needs a comment on why
  VCN33 stays on, until the board schematic or a measurement says what it
  feeds. A new MT6358 coulomb-counter driver is no longer needed for the
  battery.
- **Enable the PMIC AUXADC in the board DT** (no consumer yet; it costs
  nothing and the accelerometer stays `iio:device0`).
- **Fix for `mt6359-auxadc`:** MT6358 `batt_v`, mask plus 3/1 ratio (see
  above): **series 24** (2026-11-18), two patches with `Fixes:` tags, still
  needed on v7.4-rc3. opensol104: `batt_v` 26399–26402 = `bat_adc` 26401,
  both scale 5400.
- **Series 15 (MT6375 charger + TCPC)** is still needed to charge faster
  than 500 mA. It can now follow the pack: its temperature (stock caps
  `max_bat_temp` at 50 °C) and its ChargingVoltage/ChargingCurrent
  requests.

## Next steps (as of the morning; see the summary at the top)

1. ~~Series 16 DT~~: done 2026-11-14, opensol41 installed.
2. ~~Series 15~~: done the same day (journal below).
3. Read the SoC AUXADC `version-channel` (needs the SoC AUXADC node). Low
   priority.

## Series 15: MT6375 charger (started 2026-11-14)

### Sources

- **Vendor driver (GPL-2.0, MediaTek copyright, Richtek author):** the
  MediaTek 5.15 `kernel_device_modules` tree, mirrored at
  `nest-open-source.googlesource.com/manifest_repos/kernel_device_modules-5.15`:
  `drivers/mfd/mt6375.c`, `drivers/power/supply/mt6375-charger.c`,
  `drivers/iio/adc/mt6375-adc.c`, `drivers/misc/mediatek/typec/tcpc/tcpc_mt6375.c`.
  Local copies: `~/Projects/opensol-ref/vendor-mt6375/` (reference only;
  register map and init values, not code to copy).
- **Factory DT** (`device-data/factory/`): `/soc/i2c@11017000/mt6375@34`,
  with `adc`, `chg`, `tcpc` and `dbg` children.
- **Mainline model:** MT6370, same vendor and same design: `drivers/mfd/mt6370.c`
  (banked regmap + `regmap-irq`), `power/supply/mt6370-charger.c`,
  `usb/typec/tcpm/tcpci_mt6370.c`, `iio/adc/mt6370-adc.c`.

### Chip layout (vendor MFD)

- Six I²C addresses on i2c5, one bank each; regmap address = bank << 8 |
  register, 16-bit big-endian: TCPC `0x4e` (bank 0, plus bank 0xf2 = TCPC
  "RT2" with 2-byte addressing), PMU `0x34` (bank 1), BM `0x1a` (2, the
  MediaTek gauge), HK1 `0x4a` (3) and HK2 `0x64` (4, the ADC), TM `0x3f`
  (5, test mode).
- `DEV_INFO` 0x100 = 0x72: vendor ID 0x7, revision 2.
- **Interrupts:** one line, SoC **GPIO4, active low** (factory: pio 4,
  `IRQ_TYPE_LEVEL_LOW`, wakeup source). Status 0x1D0–0x1DF (write-1-to-clear),
  masks 0x1F0–0x1FF (1 = masked). Hardware IRQ number = (reg − 0x1D0) × 8 +
  bit. The factory DT uses: `fl_pwr_rdy` 0, `fl_detach` 1, `fl_vbus_ov` 8,
  `fl_chg_tout` 11, `fl_aicc_done` 18, `fl_pe_done` 19, `fl_wdt` 23,
  `fl_batpro_done` 27, `fl_bc12_dn` 31, `adc_vbat_mon_ov` 43, `adc_donei` 44,
  `pd_evt` 120 (the TCPC alert, cascaded through the PMU).
- **Vendor probe:** checks the vendor ID, masks and clears all 16 IRQ
  registers, then populates its children. No unlock or reset.

### Charger registers (PMU bank; vendor field map)

| Reg | Field | Range |
|---|---|---|
| 0x106 bit 0 | SHIP_RST_DIS | |
| 0x117 | BATINT [6:0], BATPROTECT_EN [7] | 3.9–4.71 V, 10 mV |
| 0x120 | CHG_EN 0, BUCK_EN 1, HZ 3, BATFET_DISDLY 5, BATFET_DIS 6, PP_PG_FLAG 7 | |
| 0x121 [1:0] | VBUS_OV | 5.8 / 6.5 / 11 / 14.5 V |
| 0x122 | IAICR [6:0], ILIM_EN [7] | 100–3225 mA, 25 mA, code 2 = 100 mA |
| 0x123 [6:0] | VMIVR | 3.9–13.4 V, 100 mV |
| 0x125 | CV [6:0], VREC [7] | 3.9–4.71 V, 10 mV; VREC 100/200 mV |
| 0x126 [5:0] | CC (ICHG) | 300–3150 mA, 50 mA, code 6 = 300 mA |
| 0x127 | CHG_TMR [5:4], CHG_TMR_EN [7] | 5–20 h, 5 h |
| 0x128 | EOC_RST 0, TE 1, IEOC [7:4] | 100–800 mA, 50 mA, code 1 = 100 mA |
| 0x129 bit 7 | BLEED_DIS_EN | |
| 0x12a | WDT [1:0], WDT_RST 2, WDT_EN 3 | 8 / 40 / 80 / 160 s |
| 0x12b | PE20_CODE, PE10_INC, PE_SEL, PE_EN (pump express) | |
| 0x12c/0x12d | AICC_VTH/EN, AICC_RPT/ONESHOT (input current auto-detection) | |
| 0x130–0x132 | OTG_LBP, OTG_V, OTG_CC | |
| 0x133 | IRCMP_V [2:0], IRCMP_R [6:4] | |
| 0x134 [3:0] | IC_STAT | 0 sleep, 1 VBUS ready, 2 trickle, 3 pre, 4 fast, 5 EOC, 6 background, 7 done, 8 fault, 15 OTG |
| 0x150 | DCDT_SEL [5:4], BC12_EN [7] | |
| 0x151 [3:0] | PORT_STAT (BC1.2 result) | 8 Apple 10 W, 9 Samsung, 10 Apple 5 W, 11 Apple 12 W, 12 unknown TA, 13 SDP, 14 CDP, 15 DCP |
| 0x1e0 bit 0 | ST_PWR_RDY | |
| 0x1e1 bit 7 | ST_MIVR (input voltage regulation active) | |

The vendor charger init: AICC one-shot on, BC1.2 off (the TCPC side starts
it), the DT values, ILIM off, the watchdog off until a charger is attached,
and `PP_PG_FLAG` acknowledged ("BATSYSUV occurred").

### LK state (opensol41, 2026-11-14, plugged in, pack full)

Full dump: `device-data/mt6375-lk-state-20261114.txt` (`scripts/tools/i2c-dump.py`,
read-only; IRQ status regs are write-1-to-clear, so reading them is safe).

- CHG_EN 1, BUCK_EN 1, HZ 0, BATFET on; OVP 14.5 V; AICR 500 mA (ILIM off);
  MIVR 4.5 V; CV 4.35 V, VREC 100 mV; ICHG 500 mA; timer on, 10 h;
  **termination off** (TE 0), IEOC 150 mA; watchdog off (40 s); AICC
  one-shot set, AICC result 500 mA; BATINT 4.2 V, BATPROTECT off.
- IC_STAT 5 (EOC); `PORT_STAT` 13 = **SDP**: LK's BC1.2 detection saw a
  standard downstream port, hence the 500 mA input limit.
- IRQ masks all 0xff. Pending status bits left from boot: 0x1D0 = 0xfb,
  0x1D1 = 0xd0, 0x1D2 = 0x02, 0x1D3 = 0xa0, 0x1D4 = 0x05, 0x1D8 = 0x18.
- **TCPC** (0x4e): VID 0x29cf, PID 0x6375, DID 0x0212, TCPCI rev 0x11.
  ROLE_CONTROL 0x0a (Rd/Rd), POWER_STATUS 0x0c (VBUS present),
  CC_STATUS 0x10 (both CC lines "open"), FAULT_STATUS 0x80 (registers at
  reset defaults: nobody initialized the TCPC).

### Stock policy (factory DT)

- `chg` node: AICR 500 mA, MIVR 4.4 V, CV 4.2 V in the base DT (never used:
  the charger algorithm sets 4.35 V), ICHG 2 A, IEOC 300 mA (overlay), WDT
  40 s, termination on, OVP 14.5 V, IR compensation 16.7 mΩ / 32 mV, timer
  15 h (overlay).
- `charger` (MediaTek charger algorithm "Basic"): battery CV 4.35 V; charge
  only between 0 and 50 °C (hysteresis 6 / 3 °C); 500 mA on SDP, 1.5 A on
  CDP, 2 A on DCP/PD with a 3.2 A input limit; dynamic MIVR (4.4 / 4.2 V);
  max charger voltage 13 V; `charger_configuration = 1` = dual charger with
  the RT9471. The JEITA CV table is present but not enabled.
- TCPC sink PDOs (overlay): 5 V / 3 A, 9 V / 3 A, 12 V / 3 A; one source PDO
  5 V / 500 mA.

### Design (mainline shape, modelled on MT6370)

1. `dt-bindings: mfd: Add MediaTek MT6375` (+ charger and TCPC child
   bindings, or one binding with the children described inline).
2. `mfd: Add MediaTek MT6375`: i2c driver for `0x34`; dummy clients for the
   other banks; banked regmap; `regmap-irq` (status 0x1D0, mask 0x1F0, ack
   = status, 16 registers); cells: charger, TCPC (ADC later).
3. `power: supply: Add MediaTek MT6375 charger`. v1: online, status,
   charge type, USB type (BC1.2), input current limit, constant charge
   current/voltage (capped by `monitored-battery`), input voltage limit,
   termination current; interrupts for power-ready/detach, BC1.2 done,
   VBUS OVP, charge timeout. Input current from BC1.2 (SDP 500 mA, CDP
   1.5 A, DCP 2 A) and later from the Type-C/PD supply.
4. `usb: typec: tcpci_mt6375`: TCPCI glue with the vendor PHY init (like
   `tcpci_mt6370`), alert on hwirq 120, `usb-c-connector` with the sink
   PDOs above.
5. DT for the DC-1: the MT6375 node, a `simple-battery` node with CV 4.35 V,
   current cap and the 0–50 °C window for the charger.

**Safety:** the BQ78Z100 is a protector as well as a gauge: it opens its own
FETs on over-temperature, over-current and over-voltage (it reported FC and
requested 0 V / 0 A when full). The charger driver is a second layer, not
the only one. First boots that write charger registers are staged with the
owner watching; the first versions only raise limits up to what stock uses.

### First driver test: opensol42 (2026-11-14)

opensol42 = opensol41 + series 15 v1 (`patches/make-charger-v1.py`: MT6375
binding, MFD core, charger; DT: MT6375 on i2c5 with IRQ GPIO4, `battery`
node with CV 4.35 V / 2 A). Checks: W=1 clean, `dt_binding_check` and
dtbs_check clean, checkpatch clean apart from MAINTAINERS. One test boot,
live panel (TE 234 / 2 s).

- The MFD probes (vendor ID 0x7), registers its IRQ chip on GPIO4, and the
  charger probes **without writing any charger register**: LK's CV 4.35 V
  and ICHG 500 mA are within the battery limits.
- `mt6375-charger`: online 1, Charging / Fast (IC_STAT 5 with CHG_EN), input
  limit 500 mA, MIVR 4.5 V, ICHG 500 mA (max 2 A), CV 4.35 V (max 4.35 V),
  IEOC 150 mA, USB type SDP. UPower shows it as line power, online.
- IRQ counts stay 0 at idle (no storm from stale events; `init_ack_masked`
  cleared them).
- Not yet tested: the interrupts on plug/unplug (needs the owner), the
  writable limits.

### v2: input policy and Type-C/PD (opensol43, built, not booted yet)

- **Charger:** at probe, CV is capped at the battery's 4.35 V and the charge
  current is **set to the battery's 2 A** (stock's value; LK leaves 500 mA).
  The input current follows the supplying Type-C/PD power supply (TCPM's
  `CURRENT_MAX`, through `power-supplies = <&mt6375_tcpc>`). Without one
  (default Rp, no PD) it follows BC1.2: SDP 500 mA, CDP/DCP 1.5 A. It is
  capped at 3.2 A (stock's input limit). MIVR is kept 800 mV below the
  contract voltage, or at 4.5 V at 5 V. The input is re-evaluated on
  power-ready, detach and BC1.2 interrupts and when the supply changes.
  Detach goes back to 500 mA / 4.5 V.
- **TCPC:** `tcpci_mt6375` = TCPCI glue on bank 0 of the MFD regmap, alert =
  MFD IRQ 120. Init (vendor values): software reset, tTCPCFilter 250 µs, PHY
  timings (0x80 = 0x74, 0x81 = 0x3a, 0x82 = 0x82, 0x86 = 0x36, 0xac = 0x3c),
  VCONN current-limit mode, CC filter 250 µs, open CC 40 ms on system UVP,
  the Look4Connection alert, bleed discharge off, SYSCTRL1 = 0x38. Sink
  only (no OTG/VBUS source yet): sink PDOs 5 V / 3 A (USB data), 9 V / 3 A,
  12 V / 3 A, like stock; 12 V is well inside the 14.5 V OVP that LK sets.
- **Checks:** W=1, `dt_binding_check`, dtbs_check and checkpatch clean
  (apart from MAINTAINERS).
- **The TCPC software reset briefly drops Rd:** the source may cut VBUS for
  a moment at probe, as with the vendor driver. The battery carries the
  system.

**Test plan for opensol43, with the owner at the device** (it writes charger
registers and negotiates PD):
1. Boot with the charger connected; record the charger and TCPM supplies,
   the PD contract (`/sys/class/typec`, the source's PDOs from the TCPM
   log), AICR/MIVR/ICHG, the pack current (BQ) and temperatures.
2. Unplug: detach and power-ready interrupts, input back to 500 mA.
3. Plug back in: BC1.2 and PD again; the contract and limits re-applied.
4. A non-PD source (a computer port or an old USB-A charger) if one is at
   hand: BC1.2 type and the matching input limit.

### Hardware test, opensol43–45 (2026-11-14, owner at the device)

- **opensol43** (v2 as built): both drivers probe; ICHG set to 2 A, input
  500 mA. On the owner's computer hub (C-to-C, cable of doubtful quality) the
  TCPC saw no Rp at all, the same as under LK. With a 20 W PD charger the PD
  path still didn't start: **bug 1**, below. The plug interrupts work:
  `detach` and `pwr_rdy` fired once each per unplug and replug.
- **Bug 1 (fixed in v3): the TCPC alert stuck after the init's software
  reset.** `tcpci_init()` clears FAULT_STATUS *before* calling the glue's
  `init`; the glue's reset sets FAULT_STATUS bit 7 (all registers reset)
  again. ALERT.FAULT then stays set, the alert line never deasserts, and the
  sub-PMIC forwards only *edges* of it (PD_EVT, 0x1DF bit 0), so no further
  alert ever arrived (TCPC IRQ count stayed 1, ALERT = 0x0203, CC_STATUS
  showed Rp 3.0 A on CC1). Clearing FAULT_STATUS and ALERT by hand and
  replugging gave a full PD contract on the 20 W charger (5 V / 3 A, 9 V /
  2.22 A, 12 V / 1.67 A, PPS 3.3–11 V): **12 V / 1.67 A, AICR 1.65 A, MIVR
  11.2 V**. Fix: the glue clears FAULT_STATUS right after its reset.
- **Stale BC1.2 result (fixed in v3):** `bc12_dn` never fires (detection is
  not started by anything), so PORT_STAT is whatever LK detected, possibly
  for another source. The charger now uses BC1.2 only after a detection
  finished during the present attachment, and reports the USB type as
  Unknown otherwise; without a Type-C current that means 500 mA.
- **opensol44** (bugs fixed): no stuck alert. A source that is attached
  across boot was still missed: Rp appears during TCPM's `PORT_RESET_WAIT_OFF`,
  which ignores CC changes by design, and nothing changes afterwards
  (reproduced on a clean reboot without touching the cable).
- **Bug 2 (fixed in v3): the connector is `self-powered`** (it is a battery
  device; gs101 does the same). TCPM then opens CC at the port reset, the
  source drops VBUS for about 0.2 s and attaches again from scratch.
- **opensol45 = v3, 100 W charger (5/9/12/15/20 V at 3 A, PPS 3.3–11 V)
  attached across boot:** attached and negotiated at 1.6 s, **12 V / 3 A**;
  charger input 3 A, MIVR 11.2 V, ICHG 2 A. Unplug: VBUS off, detach,
  SNK_UNATTACHED. Replug: attach, 12 V / 3 A again, limits re-applied.
  No VBUS OVP or timer events. The pack was still full (96 %, FC set,
  requesting 0 V / 0 A), so it took only ~16 mA: **the 2 A charge rate is not
  measured yet**; do that with the battery below ~80 %.
- Remaining for series 15: BC1.2 detection (needs the USB PHY's D+/D-
  handover), OTG/source role, the ADC, MAINTAINERS, the charge-rate
  measurement, pack temperature limits (stock: 0–50 °C).

### Battery status while unplugged near full; charge rate (opensol46, 2026-11-14)

- **Owner report:** GNOME showed the battery charging (fully charged, not on
  battery) with the charger unplugged. The kernel side was right (charger
  and TCPM supplies offline), but `bq27xxx` reports **Full** whenever the
  gauge's FC flag is set, and the BQ78Z100 keeps FC latched until the charge
  drops below its clear threshold. Here FC was still set at 96 % with
  −283 mA, and had cleared at 95 % (BatteryStatus 0xe0 → 0xc0). UPower then
  reports "fully-charged" and `on-battery: no`.
- **Fix (series 15, patch 5):** `bq27xxx` ignores FC when the battery has
  described suppliers and none of them is online, and reports the status
  from the current instead. The DT links the gauge to the charger
  (`power-supplies = <&mt6375_charger>`), which also refreshes the gauge
  0.5 s after each plug event instead of on its 360 s poll. Boards without
  the link are unaffected.
- opensol46: unplugged at 95 % → Discharging, UPower `on-battery: yes`. FC
  had already cleared, so the fixed case itself (FC still set right after a
  full charge) still has to be seen once: unplug right after "Full".
- **Charge rate (100 W charger, 12 V / 3 A contract, ICHG 2 A, 95 → 96 %):**
  pack current 1.75 → 1.92 A, tapering to 1.79 A after 4 min as the pack
  neared CV; pack 4.238 → 4.269 V; pack temperature 25.3 → 25.7 °C; hottest
  thermal zone 33 °C. Log: `out/trials/opensol46-charge-95.txt`.
- **The pack's own requests while charging:** ChargingVoltage 0x10fe =
  **4350 mV**, ChargingCurrent 0x1388 = **5000 mA** (BatteryStatus 0x80,
  INIT only). Our 4.35 V / 2 A is within both.
- 2026-11-14: the owner confirms GNOME now shows charging/discharging
  correctly on opensol46. At that point the tablet was plugged in at 100 %,
  still charging (+481 mA, tapering). The FC-latched unplug case itself
  is still unobserved by a log.

### USB OTG: supplying VBUS (opensol47–50, 2026-11-14)

The owner's AirPods did not charge from the tablet: the port was sink-only.
Added: an OTG boost regulator, a dual-role port (try sink) with stock's one
source PDO, 5 V / 500 mA.

- **opensol47** (regulator inside the charger driver, connector
  `vbus-supply` → it): neither the charger nor the gauge registered, and
  the whole **i2c5 controller** stayed deferred (white front light gone too).
- **opensol48** (regulator split into its own MFD cell, which breaks the
  charger ↔ TCPC probe cycle): i2c5 still deferred. kretprobes showed
  `mtk_i2c_probe()` returning `-EPROBE_DEFER` before adding the adapter.
  **Cause:** i2c-mt65xx gets an optional bus supply named `vbus`; with no
  `vbus-supply` in the controller's node, the regulator core's
  `of_get_child_regulator()` searches *all descendants* and finds the USB-C
  connector's `vbus-supply`, a regulator that can only appear once the bus
  has probed. **Fix (series 15, patch 7):** i2c-mt65xx only gets a bus
  supply when its own node has `vbus-supply`.
- **opensol49:** everything probes. The AirPods (Rd) were detected (Try.SNK,
  then SRC_ATTACHED, VBUS requested), but TCPM dropped back to unattached
  after 480 ms without seeing VBUS. TCPC ALERT stayed at 0x0203 with
  FAULT_STATUS 0x01 (I²C interface error). **Cause:** the TCPCI core never
  writes the hardware ALERT_MASK (only a software mask), so the reset default
  0x0fff lets FAULT and others drive the alert line; the core doesn't clear
  FAULT_STATUS, the line stays asserted, and the sub-PMIC's edge-only PD_EVT
  never fires again. **Fix (patch 5):** the glue programs ALERT_MASK with the
  alerts the core handles, and its IRQ handler loops until no unmasked alert
  is pending.
- **opensol50:** with the AirPods attached across boot: SRC_ATTACHED, OTG
  regulator enabled (5 V, 500 mA), CHG_TOP1 = 0xb7 (OTG_EN), IC_STAT 15
  (OTG), TCPC POWER_STATUS 0x0c (VBUS present). TCPM sent
  Source_Capabilities until it gave up (the AirPods case is not PD) and
  settled in SRC_READY. Battery current −414 → −493 mA, i.e. the case draws
  about 80 mA. FAULT_STATUS still reads 0x01 (I²C interface error, source
  unknown); it is masked now and harmless. Not yet checked: the case's LED,
  and that charging from the 100 W PD charger still works on this kernel.
- **Confirmed by the owner:** the AirPods case showed charging. Back on the
  100 W charger, opensol50 negotiated 12 V / 3 A as a sink again (OTG
  regulator off, CHG_TOP1 0xb3, IC_STAT 4 fast charge), input 3 A / MIVR
  11.2 V, pack +1.12 A at 96 %, 24.8 °C. **opensol50 installed on slot b**
  (2026-11-14).
- **USB-A port (A-to-C cable, opensol50):** Rp default, no PD (TCPM sent a
  hard reset, got no capabilities, settled in SNK_READY at 5 V with current
  0); no BC1.2 detection ran (`bc12_dn` 0), so the charger stayed at the
  500 mA USB default: pack +184 mA at 99 %. Correct for a computer port; a
  USB-A wall charger (DCP, up to 1.5 A) would also get only 500 mA until
  BC1.2 is implemented.

### BC1.2 detection (opensol51, 2026-11-14)

- On the owner's USB-A wall charger (A-to-C cable), opensol50 stayed at the
  500 mA default: BC12_EN (0x150 bit 7) was 0 and nothing started a
  detection. Setting it by hand fired `bc12_dn` within 2 s with PORT_STAT 15
  (DCP), and the driver raised the input to 1.5 A by itself. **No USB PHY
  handover was needed:** our DT doesn't enable the SoC USB controller or
  PHY, so D+/D- are free. (The vendor driver switches the PHY to a
  vendor-only "BC11" mode first; once USB data is enabled, this needs a
  real handover.)
- **Driver (series 15, patch 3):** detection runs once per attachment:
  BC12_EN 0 → 1 on power-ready; on `bc12_dn` the result is used, and D+/D-
  are released (BC12_EN 0) unless the port is a dedicated charger (DCP,
  Apple, Samsung), which keeps it set as in the vendor driver. Detach clears
  it.
- **opensol51 with the USB-A wall charger attached across boot:** DCP
  detected, input limit 1.5 A, BC12_EN left at 1. TCPM's two PD hard-reset
  attempts on this non-PD source cut the charger input briefly each time
  (`pwr_rdy`/`detach` 6 each over the boot, `bc12_dn` 7), and each
  re-attach redetected correctly. **opensol51 installed on slot b.**

### Charger ADC (2026-11-14, opensol51)

Register map (PMU bank, vendor `mt6375-adc.c`): CFG1 0x1A4 (bit 7 ADCEN,
bit 6 ZCV), CFG3 0x1A6 (bits 7:4 = one-shot channel; clears when done,
about 4 ms), CHEN 0x1A7–0x1A8, results 16-bit big-endian at 0x1AA +
(channel − 1) × 2; VBATMON at 0x19C. Channels: 1 CHGVIN, 2 USBDP, 3 VSYS,
4 VBAT, 5 IBUS, 6 IBAT, 7 USBDM, 8 TEMP_JC, 9 VREFTS, 10 TS, 11 PDVBUS,
12/13 CC1/2, 14/15 SBU1/2, 16 FGCIC1. Scales per LSB: VSYS/VBAT/VREFTS/TS
1.25 mV, CHGVIN 6.25 mV, PDVBUS 25 mV, IBUS/IBAT/D+/D-/CC/SBU 2.5 (mA or
mV), TEMP_JC raw − 56 °C.

LK leaves ADCEN and ZCV on (CFG1 0xc0). One reading with
`scripts/tools/mt6375-adc.py` on a USB-A wall charger (DCP, input limit
1.5 A), pack at ~100 %:

| Channel | ADC | BQ78Z100 |
|---|---|---|
| CHGVIN | 5012 mV | |
| IBUS | 372 mA | |
| VSYS | 4360 mV | |
| VBAT (charger pin) | 4360 mV | 4324 mV |
| IBAT | 15 mA | 21 mA |
| TEMP_JC | 26 °C | pack 24.9 °C |
| VREFTS / TS | 1804 / 1283 mV | |

The two gauges agree. The die temperature formula is the vendor's; earlier
dc-1-pmos notes report ~100 °C under load, which may come from a different
scaling. The TS network is unknown, so TS can't be converted.
- **IIO driver (series 15, patch 3; opensol52):** `mt6375-adc` on its own
  MFD cell (`adc { compatible = "mediatek,mt6375-adc"; #io-channel-cells }`),
  channels `vbus`, `vsys`, `vbat`, `ibus`, `ibat`, `temp_jc`, `ts`, `vref_ts`
  (IDs in `dt-bindings/iio/adc/mediatek,mt6375-adc.h`), standard IIO units
  (mV, mA, m°C via offset −56 and scale 1000). The D+/D−, CC, SBU, PD-VBUS
  and gauge channels are left out. On the USB-A wall charger: VBUS 4.81 V,
  IBUS 520 mA, VSYS/VBAT 4.36 V, IBAT 15 mA, TEMP_JC 27 °C. It is
  `iio:device2`; the accelerometer stays `iio:device0`. **opensol52
  installed on slot b.**

### RT9471 held off by its enable pin (series 15 patch 10, 2026-11-20)

- Found on opensol110: RT9471 FUNC 0x00 (HZ clear, CHG_EN 0) although the
  driver sets HZ at probe; CEB (GPIO151) asserted. Plugging 12 V PD in
  with HZ set clears it again (FUNC 0x20 → 0x00, opensol112); unplugging
  doesn't. With HZ clear: ICSTAT 0xf1 (VBUS ready), STAT0 0xc0 (VBUS good,
  charger ready), no load taken (MT6375 IBUS 828 mA, 802–812 mA after
  setting HZ). Stock (vendor `rt9471.c`) drives its secondary with a hidden
  FORCE_HZ bit (0x42 bit 2, passcode 0x69 0x96) and keeps CEB high until the
  charger framework enables it.
- Fix: the secondary's CE pin now follows charge enable (deasserted at
  probe and whenever STATUS=0). opensol112: GPIO151 high on battery and on
  12 V PD; the MT6375 charges normally (1.23 A at 89 %, health Good).

### Battery temperature window (series 15 patch 11, 2026-11-20)

- Stock charges only between 0 and 50 °C (MediaTek's charger framework,
  from the gauge). The MT6375 has no battery thermistor input we know of,
  so the driver does it: with `operating-range-celsius` on the monitored
  battery (DC-1: `<0 50>`), it reads the temperature of the battery it
  supplies (the BQ78Z100, via the gauge's `power-supplies` link) on every
  attach and every 30 s while attached (freezable workqueue); outside the
  range it clears CHG_EN (PMU 0x20 bit 0 = 0x120) and reports health
  Cold/Hot; it resumes 3 °C inside. No temperature = no change. Unbinding
  the driver sets CHG_EN again (the chip keeps CHG_EN across a warm
  reboot, and older kernels never set it); since 2026-11-23 only while the
  health is Good, not when charging was stopped for the temperature (the
  review's B1, the review of 2026-11-22).
- Semantics as smb347 (hard limits) and ab8500 (charging stops outside
  `temp_min`/`temp_max`), although the struct comment speaks of shutdown.
- **Test (opensol111, DTB window 0–25 °C, 2026-11-20):** 12 V / 3 A PD
  plugged at 27.9 °C: "mt6375-charger: Battery at 27.9 C: charging
  stopped" 1 s after attach, status Not charging, health Hot, PMU 0x20 =
  0xb2 (bit 0 clear), battery −52 mA. Unbind → 0xb3. Back on opensol110:
  charging at 1.83 A. Not exercised: the resume (needs < 22 °C), the cold
  side, behaviour across s2idle (no checks while the system sleeps; the
  MT6375 keeps charging as set). A hardware backstop may be the BQ78Z100's
  own charge-suspend temperatures (data flash, not read yet).
- **Teardown fixes, opensol114 (integration 3bcfe35ea, 2026-11-23, not
  installed):** unbind restores CHG_EN only with health Good; the works
  are initialised before and disabled (`disable_work_sync()`) right after
  the power supply is registered, so they stop before it is freed and
  can't be queued again; patch 13's secondary is turned off through both
  STATUS and ONLINE independently, counts as on (retried every 10 s, the
  MT6375 keeps half the input) until both worked, and is turned off on
  unbind; its work is freezable. **Test (opensol114 with the 0–25 °C
  DTB):** no source: unbind/rebind clean, CHG_EN stays 1. 12 V PD at
  26.1 °C: "charging stopped", health Hot, 0x120 = 0xb2; **unbind → 0xb2
  (stays off;** opensol113 sets 0xb3 here); rebind → stopped again, Hot.
  Back on opensol113 (reinstall-slot-b): 0xb3, health Good. The secondary
  teardown waits for step 2 (no DT link yet).
- **"No battery temperature to check" on normal boots:** the first check
  runs at ≈1.4 s, before bq27xxx is bound; the 30 s re-check reads it. The
  message (once per boot) is expected; it could be avoided by not checking
  before the battery exists.

### Rework after the review (2026-11-24, built, not booted)

Review items S3/S5/S6/S7/S10 and the NITs; the patch list and old → new
numbering are in `patches/15-mt6375-charger/README.md`. What changes on
the device:
- The MFD is a variant of `mt6370.c`: **the kernel config needs
  `CONFIG_MFD_MT6370=y`** (`CONFIG_MFD_MT6375` is gone; without it, none of
  the MT6375 drivers build).
- The TCPCI core now writes ALERT_MASK (same value the glue wrote:
  TX success/failed/discarded, RX status, RX hard reset, CC status, power
  status), but after its "clear all alerts" instead of before; the glue
  has no IRQ loop any more. Edge-only PD_EVT stays safe because
  `tcpci_irq()` returns only with no unmasked alert pending.
- The secondary's window comes from the battery's `alert-celsius`
  (DT: `<15 45>`, same as the old constant; without the property the
  fallback is also 15–45 °C).
- New charger health values: Overvoltage after `vbus_ov`, Safety timer
  expire after an unrecovered `chg_tout`, until the next power-ready.
- User writes of `input_current_limit` are capped at the source's limit,
  `input_voltage_limit` floored at the source's MIVR.
- RT9471 shutdown: CE pin off before the register reset (was after).
- ADC: `ADC_EN` is cleared on unbind only if the driver set it (LK leaves
  it on, so no change on the DC-1).

## Suspend and CPU idle (series 19, started 2026-11-15)

- **State on opensol60:** `/sys/power/mem_sleep` offers only `[s2idle]`;
  no `deep` (TF-A doesn't advertise PSCI SYSTEM_SUSPEND). No cpuidle driver
  (`current_driver` = none): idle CPUs only execute WFI. dc-1-pmos masks
  `sleep.target`. PSCI v1.1.
- **PSCI CPU_OFF/CPU_ON work** (runtime hotplug of cpu3 and cpu7: "CPU
  killed (polled 0 ms)", back online), so TF-A's core power-down path is
  usable.
- **Stock DT idle states** (`device-data/factory/vendor_boot_a-base.dts`,
  `idle-states`, entry-method psci; entry/exit/residency in us):

  | state | psci-suspend-param | entry/exit/residency |
  |---|---|---|
  | cpuoff_l / cpuoff_b | 0x10001 / 0x10002 | 50/100/1600, 50/100/1400 |
  | clusteroff_l / _b | 0x1010101 / 0x1010102 | 100/250/2100, 100/250/1900 |
  | mcusysoff | 0x1010701 | 450/600/4000 |
  | system_mem / _pll / _bus | 0x1010f01 / 02 / 03 | 700/850, 800/950, 1300/2800; 4000 |
  | s2idle | 0x1011f01 | 10000/10000/max (only for suspend-to-idle) |

  Little cores list cpuoff_l, clusteroff_l, then mcusys/system/s2idle; big
  cores the _b variants. Mainline MT8186 (same 2×A76 + 6×A55 layout) uses
  only the CPU-off and cluster-off pair; series 19 starts the same way. The
  MCUSYS/system states use MediaTek state IDs that probably need the
  vendor's SPM resource setup.
- **Community:** a WFI-only cpuidle driver with `enter_s2idle` (frozen
  timekeeping in s2idle); s2idle cycles with RTC wake worked on their
  kernel, but no power saving was ever measured. They never tried PSCI
  states.
- **Measuring:** `scripts/tools/power-sample.sh <tag>` on battery (USB
  unplugged): pack-gauge current and voltage every 2 s, both front lights,
  cpuidle residency; phases screen on / blanked (GNOME screensaver).

## Second charger: RT9471 in parallel (stock dual charging, noted 2026-11-15)

From the factory overlay (`device-data/factory/dtbo_a-overlay.dts`,
fragments 61/66/81/82):

- `slave-charger@53`, `richtek,rt9471`, `chg_name = "secondary_chg"`, on the
  same bus as in the stock DT, IRQ on GPIO8 (EINT, pull-up), **CEB on GPIO151
  (active low), driven high at boot** = secondary off until the vendor charger
  framework enables it. Also linked to `u2port0` as `usb2-phy` (BC1.2).
- Vendor dual-charger ("dcs") settings: `dcs_input_current` 3.2 A,
  `dcs_chg1_charger_current` 2 A (MT6375), `dcs_chg2_charger_current` 2 A
  (RT9471), `dual_polling_ieoc` 450 mA (secondary drops out when the charge
  current tapers below it), `slave_mivr_diff` 100 mV, `max_charger_voltage`
  13 V, `charger_configuration = 1` (base DT: 0).
- So stock charges with up to ~4 A (0.5 C for 8000 mAh), split over two
  chips for heat. We use the MT6375 alone at 2 A, i.e. the primary's share.
- To match stock: the mainline `rt9471` driver resets the chip at probe
  (needs a "keep configuration" option and the CEB GPIO), and mainline has
  no parallel-charger framework; a policy must enable the secondary only on
  a strong source (12 V PD), split the current and drop it at taper. Do the
  long-charge heat check at 2 A first.
- **2 A heat check, done 2026-11-23 (opensol113, MT6375 alone, RT9471
  held off; `scripts/tools/charge-log.sh`, log copied to
  `out/power/chargelog-20261123-0800.tsv`):** 12 V / 3 A PD, from 6 % at
  08:00 to 100 % at 11:57, tablet idle on the desktop, room temperature.
  - Constant current at 1.93 A into the pack (gauge) until 88 % / 4.26 V
    (11:12; ≈26 %/h); ≈10 W from the charger (11.8 V × 0.80–0.87 A).
    Short dips to 1.45–1.8 A are system load (the gauge measures the
    pack, not the charger).
  - Then the taper: 1.73 A at 90 %, 1.05 A at 96 %, 0.63 A at 100 %
    (4.32 V), 0.35 A at 12:21; the gauge reported Full (0 mA, 4.32 V) at
    12:36, 4 h 37 min after the start.
  - **Pack: 28.0 → 31.8 °C maximum** (reached at ≈72 %, flat at 31–32 °C
    for the last hour of constant current, cooling during the taper).
    **Charger die (TEMP_JC): 42 → 47 °C maximum.** SoC sensors ≤ 37 °C.
  - GPIO151 high (CE# deasserted) and the RT9471 "Not charging" in every
    sample; no warnings.
  - So 2 A is far from any limit. For 4 A, pack heating scales roughly
    with I² (+3.8 °C at 2 A → very roughly +12–15 °C), near 40 °C at this
    room temperature, inside the 15–45 °C window of patch 13 but close
    enough to its upper edge that the cut-off may trigger on a warm day.
  - The charger reports `charge_type` Fast during the constant-voltage
    taper as well (could be `Taper`; cosmetic).
- **Dual charging step 2, 2026-11-23 (test DTBs: RT9471 phandle 121,
  `mediatek,parallel-charger` on the MT6375 charger, battery 4 A; window
  0–50 °C; 12 V / 3 A PD; pack discharged to 23 % with
  `scripts/tools/discharge-load.sh` first, ≈6 W, 3 h 38 min from 98 %).**
  - **opensol114p (patch 13 as written):** both chargers on 10–15 s after
    plug-in (GPIO151 low, each 1.5 A input, 2 A charge, RT9471 CV 4.30 V),
    but only **3.50 A** into the pack: the MT6375 charged 1.3–1.5 A of
    its 2 A, its input current reading stayed at 1392 mA and CHG_STAT1
    (0x1e1) read 0x40. Raising the MT6375's input limit to 2 A by hand:
    0x1e1 = 0x00, MT6375 1.95 A, pack 3.88 A, input reading 1.57 A ×
    11.96 V = 18.8 W for ≈16.6 W into pack and system. **So the RT9471 is
    fed from behind the MT6375's input current sense: the MT6375's IAICR
    limits both chargers together,** and 0x1e1 bit 6 is evidently its
    input-current-regulation flag (vendor names only bit 7, ST_MIVR).
    Patch 13's split (MT6375 at source − share) halved the total input.
    Log: `out/power/chargelog-20261123-1942-dual-opensol114p.tsv`.
  - **Fix (opensol115, integration cb60d5852):** the MT6375 keeps the
    source's input limit (3 A, covers both); only the secondary gets half
    (binding text and changelog say so). **opensol115p:** MT6375 3 A
    input, RT9471 1.5 A; 0x1e1 = 0x00; **3.96 A into the pack** (MT6375
    1.94 A, the rest the RT9471), 19.9 W in (11.92 V × 1.67 A), charger die
    52 °C (47 °C max with the MT6375 alone), pack 30.5 °C at 35 %.
  - **Full run on opensol115p (`out/power/chargelog-20261123-2003-dual-
    opensol115p.tsv`, idle desktop):** 3.97 A from 34 % to 63 % (20:03–
    20:40, 38 min ≥ 3.9 A); then the taper, because the RT9471 stops at
    its 4.30 V (CV −50 mV) and the pack voltage the chargers see reaches
    it early at 4 A: 3.46 A at 70 %, 2.36 A at 79 %. The RT9471 reported
    Full at 82 % (21:09, its own termination) while the MT6375 still gave
    1.95 A; the driver's taper rule turned it off (GPIO151 high) at 96 %
    when the pack current fell to 895 mA (21:54); pack Full at 22:42, i.e.
    23 → 100 % in ≈3 h (single charger: 6 → 100 % in 4 h 37 min).
    **Pack 30.2 → 31.7 °C maximum** (it had been warmed to 39 °C by the
    discharge and cooled to 31 °C before the plug-in), **charger die 53 °C
    maximum.** The I² estimate (≈40 °C) was far too pessimistic.
  - Replug at 07:03 (100 %): the MT6375 briefly restarted fast charging,
    the driver enabled the RT9471 and turned it off again within 90 s when
    the MT6375 reached EOC (IC_STAT 5). The unplug happened after the
    taper had turned the RT9471 off, so **unplugging while it is on is
    still untested.**
  - **MT6375 safety timer:** "Charge safety timer expired" at 06:12, 10 h
    10 min after the plug-in, with the pack full since 22:42 (IC_STAT 5,
    CHG_EN still 1). The chip's 10 h timer (0x127, vendor default
    `chg_tmr = 10`, enabled) runs on through EOC; the vendor framework
    handles the timeout (`CHARGER_DEV_NOTIFY_SAFETY_TIMEOUT`), our driver
    only logs it. Whether the chip recharges after the expiry without a
    replug is unknown. Also on single charging (not dual-specific): to do
    (re-arm the timer at EOC, or report `SAFETY_TIMER_EXPIRE` health and
    re-arm on recharge).
  - **opensol116 (integration a035eda35, 2026-11-24): dual charging in
    the DC-1 DT (patch 17), plus the open items:** (a) patch 13 looks the
    RT9471 up when it would enable it: with the RT9471 driver unbound the
    MT6375 driver bound, charged (3 A input) and nothing deferred; (b)
    tested at 85 % with both charging: unplug → RT9471 off, GPIO151 high
    within one 5 s sample; MT6375 driver unbound → RT9471 off, CHG_EN 1;
    rebound → both on again; (c) patch 10 turns GPIO151 off when the
    RT9471 driver is unbound (STATUS=1 → low; unbind → high, read in the
    pinctrl debugfs, 3rd digit = output); (d) patch 4 re-arms the safety
    timer when it expires after the end of charge (untested: shortest
    timer 5 h; the next long plug-in shows it: no "expired" warning
    means re-armed).
  - Single i2c7 burst at plug-in on opensol114p ("bq27xxx: error reading
    current/temperature", 10 lines at one instant), none after.
  - Open before installing: patch 13's probe waits for the RT9471, so an
    RT9471 probe failure (i2c7 -110, 2 in ≈45 boots) leaves the MT6375
    driver unbound (charging on LK's settings, no temperature window);
    it should charge alone and pick up the secondary later.
- **Mainline `rt9471` at probe (read 2026-11-15):** drives
  `charge-enable-gpios` to its active level (on the DC-1: CEB = GPIO151,
  active low), then applies `rt9471_init_regs`, whose **first entry is
  `INFO` = 0x80 (REG_RST)**, followed by WDT off, BATFET_DIS_DLY 0, AUTO_AICR
  0, VAC_OVP 14 V, JEITA off, BC1.2 off (re-enabled at the end of probe);
  `shutdown()` resets the chip again. So bound as is, the secondary would
  charge on its reset defaults as soon as VBUS is present, uncoordinated
  with the MT6375 (and its BC1.2 would run alongside the MT6375's).
  Needed: keep LK's/the board's configuration (no reset; or a DT-described
  safe default: charging disabled until enabled), BC1.2 off on this board
  (the MT6375 does it), and an enable path. Where the dual-charging policy
  lives (kernel vs. userspace; mainline has no parallel-charger framework)
  is an owner decision.

### Baseline: opensol60 on battery (2026-11-15)

`scripts/tools/power-sample.sh opensol60-base2 180` (USB unplugged, Wi-Fi
connected and idle, GNOME lock screen; 3 min per phase, settled second half;
`out/power/opensol60-base2.tsv`):

| state | current | power |
|---|---|---|
| screen on, front lights amber 400 / white 168 (of 4095) | 274 mA | 1.16 W |
| blanked: panel DPMS off, both lights `bl_power` 4 | 137 mA | 0.58 W |

- The pack gauge's `current_now` is heavily filtered: after a change it
  takes ~1–2 min to settle, so only the second half of each phase counts.
- 0.58 W blanked ≈ 53 h for the ~31 Wh pack, doing nothing. No cpuidle
  states (WFI only), no suspend.
- Blanking from a script needs `XDG_RUNTIME_DIR` as well as the session bus
  address (`org.gnome.ScreenSaver.SetActive`); without it the call fails
  silently. `actual_brightness` keeps the stored level while the lights are
  off; `bl_power` = 4 shows they are.

### opensol61: CPU idle states and where the idle power goes (2026-11-15)

- **opensol61 booted** (test boot, TE 236): `psci_idle` registers WFI,
  cpu-off and cluster-off for every CPU; no hang. With `HZ_PERIODIC` the
  `ladder` governor wins at boot and never promotes; with `menu` (switched
  at runtime) every CPU spends 75–98 % of idle time in cluster-off. A
  handful of PSCI calls return NOT_SUPPORTED (-95, ~1 %) and count as
  `rejected`; CPU PM notifiers never veto. Next kernel: `NO_HZ_IDLE` (as
  in arm64 defconfig), which also makes `menu` the default.
- **Power: no measurable change** (`power-sample.sh`, settled values):

  | | screen on | blanked | blanked, Wi-Fi radio off |
  |---|---|---|---|
  | opensol60 (WFI only) | 1.16 W | 0.58 W | |
  | opensol61 + menu | 1.17 W | 0.57–0.58 W | 0.51 W |

- **Wi-Fi ≈ 75 mW** of the blanked power. The MT7902 SDIO host takes
  ~1 700–2 000 IRQ/s while idle: the mt76 SDIO thread polls the chip,
  independent of traffic. mt76 `runtime-pm` (debugfs) breaks the link
  (92 % ping loss; with `deep-sleep` too, no SSH at all): unusable.
  802.11 power save (`nmcli dev modify wlan0 802-11-wireless.powersave 3`,
  not persistent) keeps the link (0 % loss, 5–166 ms) but doesn't change
  the IRQ rate. All three were reverted by `systemd-run` safety nets.
- **Other idle wake-ups:** timer broadcast IPIs ~1 550/s plus the systimer
  ~260/s (periodic tick + `local-timer-stop` states), function-call IPIs
  ~1 200/s.
- **Powered while blanked** (genpd + regulator summary): DISP domain on
  (COLOR/CCORR/AAL/GAMMA/mutex/DSI have no runtime PM), `vgpu` 756 mV
  enabled although the GPU domains are off, `vcore` 725 mV and `vdram1`
  1.125 V (no DVFSRC/EMI scaling), pen (`wacom-1v8/3v3`), touch
  (`vctp-3v3`), `vusb`, `vaud28`, Wi-Fi rails. GPU and audio domains off.
- So the remaining ~0.5 W is mostly the SoC staying fully awake (no
  MCUSYS/system idle states, no SPM, no vcore/DRAM scaling) plus the
  display path; CPU idle alone can't reach it.

### s2idle, first tests on opensol61 (2026-11-15)

Prerequisites: `rtcwake`, `rtc0` (MT6358 RTC) with a wake alarm and wakeup
enabled; the power key is not a wakeup source; `pm_test` available.

- **Dry run 1** (`pm_test=devices`, run straight after the Wi-Fi
  runtime-pm/deep-sleep experiment, whose chip resets were still in the
  log: "driver own failed", firmware reloads): **hang after "Suspending
  console(s)"**, hardware watchdog reset (`wdt_status 0x2`, `exp_type 0x1`),
  LK fell back to slot a (test slot b dead). No owner action needed.
  Archive: `out/trials/opensol61-s2idle-devtest/`.
- **Dry run 2** (fresh boot, `console_suspend=N`, `pm_print_times=1`, run
  from `systemd-run`): **passed**. Devices suspended in 348 ms; resume
  took **9.4 s** because of Wi-Fi: `mt7921s` resume returned **-EIO** after
  1.0 s, `wiphy_resume` took **7.7 s** (re-initialises, then reconnects),
  `btmtksdio` 1.0 s; also `mt7921s Message 0004005c timeout` during the
  suspended phase. Touch resume 0.64 s, pen 0.18 s, everything else < 30 ms.
  Display alive afterwards (TE 236 / 2 s), Wi-Fi reconnected.
- So the dry-run blocker is the MT7902 SDIO driver's suspend/resume (the
  community saw the same -EIO). Most likely also the cause of the first
  hang (chip already in a bad state).
- **Real s2idle** (opensol61, `menu`, Wi-Fi radio off first; `rtcwake -d rtc0
  -m mem -s 120` from a `systemd-run` job, `/var/tmp/opensol-s2idle.sh`):
  **works.** Slept 123 s, woke on the RTC alarm; devices resumed in 1.7 s
  (only `mt7921s` -EIO again, 1.0 s, with the radio off); display back
  (GNOME blanks after the wake; unblanked: TE 237), Wi-Fi reconnected after
  the radio came back on; `suspend_stats` 2 ok / 0 fail.
- **Sleep power ≈ 85–90 mA ≈ 0.37 W**: charge 7 334 → 7 331 mAh over 127 s
  (~85 mA, 1 mAh resolution), first filtered reading after the wake -89 mA.
  Awake, blanked, Wi-Fi off: 0.51 W. So s2idle as it is saves ~0.14 W;
  ~3.5 days standby on the ~31 Wh pack. The SoC still stays awake (CPUs in
  cluster-off only, no SPM system state, DRAM and vcore at full level).

**Firmware rule (owner, revised 2026-11-15 evening).** The first rule (no
features on firmware that only the stock LK loads) assumed a boot chain
without LK. On the DC-1 the preloader verifies LK even when unlocked, and LK
verifies and loads `spmfw`, `sspm`, `mcupm` and `dpm` on every boot ("Own
SPM firmware?" below), and series 10 already depends on the MCUPM. Now:

- **Firmware the boot chain provides is allowed** (TF-A; LK's `spmfw`,
  `sspm`, `mcupm`, `dpm`), used only through standard interfaces (PSCI,
  existing mainline MediaTek drivers), the Chromebook model (coreboot
  loads the SPM/MCUPM blobs there). Still out: firmware only the Android
  kernel loads (SCP) and relying on hardware state LK happens to leave.
- **The board DT declares what its boot chain provides.** SPM-based states
  (mcusysoff 0x1010701, system_* 0x1010f0x, s2idle 0x1011f01) go into the
  DC-1 board DT, not `mt6789.dtsi`, so boards whose bootloader replaces LK
  (e.g. the Infinix U-Boot) don't get them unless they load the firmware.
- **SoC dtsi and drivers must work, possibly degraded, without it:** a
  missing firmware means a driver that doesn't probe or a feature that
  stays off, never a hang.
- To check before upstreaming: series 10 (`cpufreq-hw` needs the MCUPM) is
  in `mt6789.dtsi`; verify it fails cleanly without the MCUPM and consider
  moving it to the board DT. The vendor SPM setup (`lpm`) must not rely on
  LK-configured state.

### Wi-Fi driver-own fix (series 20) and tickless idle: opensol62 (2026-11-15)

- **Cause of the MT7902 failures** (kretprobes on `mt76s_read_pcr`,
  `mt7921s_mcu_drv_pmctrl`, `mt7921s_mcu_fw_pmctrl`, runtime PM only,
  deep sleep never enabled): after `WHLPCR_FW_OWN_REQ_CLR` the driver-own
  bit (WHLPCR bit 8) reads set within ~2 ms, but the second poll,
  `D2HRM3R_IS_DRIVER_OWN` (only while the MCU runs), never succeeds; every
  driver-own then fails after 1 s with -EIO and the chip is reset. During
  firmware download (WHLPCR only) the handover always works. The MT7902
  firmware just doesn't set that mailbox ACK.
- **Series 20** (`patches/make-wifi-v1.py`): skip the D2HRM3R wait on MT7902.
- **opensol62** = opensol61 + series 20 + `NO_HZ_IDLE` (menu is now the
  default governor). Test boot OK (TE 237).
  - Wake-ups settled (10 s idle): timer broadcast 1 550 → 22/s, systimer
    258 → 81/s, arch timer 208 → 143/s.
  - Wi-Fi `runtime-pm` 1: **0 % loss** (5–126 ms), chip dozes ~70 % of the
    time, SDIO IRQs 1 800 → 152/s, no "driver own failed". `deep-sleep` 1
    as well: still 0 % loss, no errors.
  - Power (`power-sample.sh`, runtime-pm and deep-sleep on via debugfs):

    | | screen on | blanked |
    |---|---|---|
    | opensol60 | 1.16 W | 0.58 W |
    | opensol61 (cpuidle) | 1.17 W | 0.57 W |
    | **opensol62** | **0.97 W** | **0.40 W** |

  - Runtime PM and deep sleep are off by default for SDIO (debugfs 0 after
    boot); they need a default-on change in the driver or a udev/systemd
    rule before this counts for daily use.
- **s2idle with Wi-Fi on (opensol62):** resume clean: `mt7921s` 15 ms (was
  1.0 s and -EIO), `wiphy_resume` 0.38 s (was 7.7 s), `btmtksdio` 9 ms;
  Wi-Fi connected right after. **10-minute s2idle: 7 174 → 7 162 mAh in
  602 s ≈ 72 mA ≈ 0.30 W** (first filtered reading after the wake 70 mA);
  ~4.3 days on the pack. (A 2-minute run suggested ~57 mA: too short for the
  gauge's 1 mAh resolution.)
- **Series 20 patch 2** (opensol63): runtime PM and deep sleep on by default
  for the MT7902 on SDIO (mainline had them off for every MT7902; PCIe left
  as is). After boot: debugfs runtime-pm 1, deep-sleep 1, 0 % ping loss.
- **Power-key wake works** (opensol63): s2idle with a 300 s RTC fallback,
  woken after 28 s by a short press; `pm_wakeup_irq` 151 = MT6366 PMIC
  interrupt (`mt6358-irq`, EINT 137). The power key node already has
  `wakeup-source`; `mtk-pmic-keys` arms it with `enable_irq_wake()`, so it
  doesn't show up in `/sys/class/wakeup`.
- After the power-key wake, the owner confirmed **touch and pen work**
  (display: TE 237 / DPMS On; Wi-Fi reconnected). Full resume path OK.
- **opensol64** (series 21, display domain off when blanked): blanked
  0.40 → 0.37 W; s2idle unchanged at ≈71 mA ≈ 0.30 W (10 min). See
  `docs/display.md`.

### Own SPM firmware? (checked 2026-11-15)

- `spmfw_a` (copy in `device-data/firmware/spm/`): MediaTek partition
  format, `spmfw` 0x28a3 bytes (`spm_firmware.bin`, `pcm_suspend_moet_V14`)
  + `cert1`/`cert2`. **LK verifies it** (`img_auth_required = 1`, "spmfw cert
  chain vfy pass", "image spmfw auth pass"), like `sspm`, `mcupm` (RV33)
  and `dpm`. So LK will only load MediaTek-signed SPM code.
- The SPM's PCM sequencer ISA is undocumented; even ChromeOS boards use
  MediaTek's binary `spm_firmware.bin` (from coreboot's blobs), so there
  is no open SPM firmware to start from.
- Our own SPM code would have to (a) be loaded by Linux directly into the
  SPM, if TF-A/DEVAPC let the normal world write its instruction memory
  (unknown; probing protected registers can fault, so not tried), and
  (b) match what MediaTek's signed TF-A expects when it enters and leaves
  suspend through the SPM.
- Note: preloader and LK are signed and always run on the DC-1, also in the
  planned chain (U-Boot as the boot.img payload, LK stays), so LK loads
  the signed `spmfw`/`sspm`/`mcupm`/`dpm` on every boot regardless.
- **LK can't be replaced on the DC-1** (preloader log in
  `out/tracing/expdb.bin`): `[SEC] S-CHIP`, `sbc_en = 1`, `lock_state =
  0x4`, and for `lk_b` `img_auth_required = 1` → "cert verify, part = lk_b
  ... ok" → "img auth ok". The preloader checks LK's signature although the
  tablet is unlocked, so LK (and the signed firmware it loads) runs on every
  boot. Projects that replace LK on other MT6789 devices (e.g. the Infinix
  X676B U-Boot) rely on phones where that check is absent.

### SPM s2idle state, DT only: opensol67 (2026-11-15)

Background: `reports/2026-11-15-lpm-study.md` (vendor kernel enters every
SPM state through plain `cpuidle-psci`; Linux only sends three one-time
MediaTek SIP SMCs at boot, not sent by us).

- **Change (series 19, DC-1 board DT):** `s2idle: cluster-s2idle`
  (psci-suspend-param 0x01011f01, local-timer-stop, entry/exit 10 ms,
  min-residency 0xffffffff, as stock) appended to every CPU's
  `cpu-idle-states`; label `idle_states` on the SoC's `idle-states` node.
  The node name has to start with `cluster-`/`cpu-` for dtbs_check.
- **Test boot opensol67:** OK, TE 236. cpuidle lists the state as state3 on
  every CPU; at runtime the governor never picks it (usage 0 while the
  CPU-off/cluster-off states count up), as intended.
- **SPM proof registers** (`mmio-dump.py 10006000 110 17c 634 638 640`; SPM
  = the SCPSYS block, always powered), baseline before any suspend:
  PCM_REG13_DATA 0x84000a00, VTCXO_EVENT_COUNT_STA 0, BK_WAKE_EVENT 0,
  BK_VTCXO_DUR 0, BK_PCM_TIMER 0.
- **First s2idle with the state (2026-11-15 14:37, owner present, on the
  charger):** 60 s with RTC wake, `rc=0`, `suspend_stats` ok. Each CPU's
  `cluster-s2idle` `s2idle/usage` went 0 → 1. **The SPM ran the sleep:**
  `SPM_BK_PCM_TIMER` 0x1e4114 = 1 982 740 / 32768 = **60.5 s**;
  `SPM_BK_WAKE_EVENT` 0x40 = bit 6 `R12_EINT_EVENT_B` (vendor
  `lpm_pcm_def.h`; the RTC alarm arrives as a PMIC EINT). **But 26 MHz stayed
  on:** `SPM_BK_VTCXO_DUR` and `SPM_VTCXO_EVENT_COUNT_STA` still 0 (the
  vendor logger counts a "26M off" only when VTCXO_DUR ≠ 0). Display back
  after unblank (TE 236), Wi-Fi reconnected. `SPM_SW_FLAG_0` after the
  sleep = 0x04cf8418, including `DISABLE_VCORE_DVS`/`DFS` (vendor
  `lpm_spm_comm.h`). The `mtk-msdc 11230000` cmd 8/55 errors after resume
  are the empty microSD slot being probed, as on every boot (22 per boot).
- Open: why 26 MHz stays requested (clocks/PLLs/MTCMOS Linux keeps on, the
  three SIP SMCs we don't send, DVFSRC not started, or SSPM/MCUPM
  requests); the vendor logger reads `SRC_REQ_STA_0..2` (0x114–0x11c),
  `SPM_SW_RSV_2..6` (0x618–0x628) and `PCM_WDT_LATCH_SPARE_0/1`
  (0x84c/0x850) for that, but those have to be read right after a
  resume, not later. And the power: a ≥10 min s2idle on battery to compare
  with the 0.30 W of cluster-off-only s2idle.
- **10-minute SPM s2idle on battery (2026-11-15 14:43, Wi-Fi on):** SPM
  slept 599.8 s (`SPM_BK_PCM_TIMER` 0x012bebd6), RTC/EINT wake, 26 MHz again
  never off (VTCXO_DUR 0). **No power figure:** the pack was just off the
  charger and the gauge held `charge_now` = `charge_full` = 7772 mAh
  (capacity 100 %) through the whole run, even after forcing a bq27xxx
  refresh (writing `poll_interval`). Measure only below ~95 % (the
  opensol62 baseline started at 7174 mAh).
- **Lead for the 26 MHz:** right after resume `SPM_SRC_REQ` (0x0b8) = 0x9b =
  the SPM's own software requests `APSRC`, `F26M`, `INFRA`, `VRF18`,
  `DDREN` all set (field names from vendor `spm_reg.h`); `SRC_REQ_STA_0..2`
  also show SSPM (INFRA, VRF18), INFRASYS and MCUPM (APSRC, DDREN)
  requests. The stock DT's `mtk_lpm` node has a `resource-ctrl-list`
  (`bus26m`, `infra`, `syspll`, `dram_s0`, `dram_s1`, all `value = 0`) and
  a `constraint-list` (`bus26m`, `syspll`, `dram`, `cpu-buck-ldo`, all
  `value = 1`); the vendor kernel sends each entry once at boot through
  `MTK_SIP_MTK_LPM_CONTROL` (0xC2000507, SPM_DBG user, `DOE_RESOURCE_CTRL`
  / `DOE_RC`: `lpm/platform/lpm_resource_ctrl.c`, `lpm_rc.c`). Most
  likely the boot chain holds those resources until the kernel releases
  them, and we never do. Those are vendor SIP calls, not a standard
  interface: outside the firmware rule as written, owner decision.
- **What blocks the deeper constraints (2026-11-15, debug module
  `patches/debug/lpm-dbg/`, read-only `GET` queries through
  `MTK_SIP_MTK_LPM_CONTROL`, SPM_DBG user):** all four constraints are
  already enabled by TF-A (`RC_SWITCH` = 1 each), so the stock
  constraint-enable calls change nothing. After the two suspends: idle count
  2, only `cpu-buck-ldo` used (count 2); `bus26m`, `syspll`, `dram` never
  (count 0). `COND_BLOCK`: 0x1e for all three = clock-gate groups INFRA_0–3
  (stock DT `spm-cond-list`, cg-shift 0); bus26m also bits 16/17 = UNIVPLL,
  MFGPLL (pll-shift 16) and bit 30 (unknown). `BLOCK_DETAIL` per group
  (mapped with our `clk-mt6789-infra_ao.c`): INFRA_0 0x3af8800 =
  `i2c_pseudo`, `pwm_hclk`, `pwm1–4`, `pwm`, `uart1–3`; INFRA_1 0x802 =
  `spi0`, `cpum`; INFRA_2 0x6000642 = `ssusb`, `spi1–5`; INFRA_3
  0xc0000000 = `spi6_ck`, `spi7_ck`. Only `ssusb` has a user (the MUSB at
  11200000, enable count 1); the rest are physically on (status bit 0)
  with enable count 0, because **our dtbswap stub appends
  `clk_ignore_unused`** (with `pd_ignore_unused regulator_ignore_unused`,
  a leftover of the community display bring-up, `docs/display.md`
  "Command line"), so `clk_disable_unused` never runs.
- **Gating them by hand crashed the SoC (opensol67, 15:02):** writing the
  infra CG set registers (0x10001080/88/a4/c0) for the PWM, UART1–3 and SPI
  bits (not `i2c_pseudo`, `cpum`) went through, and unbinding the USB
  controller gated `ssusb`; then reading `clk_summary` hit an SError in
  `mtk_cg_bit_is_cleared` at offset 0xe00 = an `imp_iic_wrap` (I2C wrapper
  clock controller) status register, read 0xdeadbeef → panic → watchdog →
  slot a (no owner action). So at least one of these "infra clocks" also
  gates bus access to the I2C wrappers' region: not all INFRA CG bits are
  leaf clocks, and gating behind the clock framework's back is unsafe.
  Console: `out/tracing/opensol67-usb-unbind/`. opensol66 reinstalled on
  slot b afterwards.
- **Way forward:** let Linux disable unused clocks itself (drop
  `clk_ignore_unused` from the stub; boot-path change, staged), after
  making the clock tree model that dependency (critical/parent marking for
  whatever the `imp_iic_wrap` access needs; find which bit by bisecting
  with only `mmio-dump` of 0x11e02e00/0x11eb4e00/0x1101be00/0x11f01e00 —
  a read that also crashes, so one bit per test boot); and runtime PM for
  the MUSB glue so `ssusb` drops while USB is idle.
- **The I2C crash was a clock-tree bug (series 02):** testing on opensol66
  showed the USB unbind alone crashes it (0.4 s later an I2C clock enable
  faulted in an `imp_iic_wrap` register). All `imp_iic_wrap` gates were
  orphans (parent `"top_i2c"` doesn't exist), so `i2c_sel` (on
  univpll_d5_d4) had enable count 0 and UNIVPLL was held only by the USB
  mux; the unbind switched UNIVPLL off under the I2C wrappers. Fixed in
  series 02 (parent `ifrao_i2c_pseudo`, as the vendor driver). opensol68:
  no orphans; `i2c_sel` gated while I2C is idle (topckgen 0xb0 bit 15);
  after unbinding USB, accelerometer, charger, gauge and ALS all read fine
  through their drivers. **Raw `/dev/mem` reads of the I2C region and
  `clk_summary` can now fault** when the I2C clocks are off (reading the C
  wrapper at 0x1101be00 after the unbind did); access only through drivers.
  The PWM/UART/SPI gating was harmless.
- **Next: boot without `clk_ignore_unused`.** Test stub
  `/work/out/dtbswap-trace-sw-clk.bin` = `dtbswap-trace-sw.bin` without that
  flag (`patches/community/dtbswap-no-clk-ignore-unused.diff`; work dir
  `/work/stub-build/trace-sw-clk`); `pd_ignore_unused` and
  `regulator_ignore_unused` stay for now.
- **Boot without `clk_ignore_unused` (opensol68 + `dtbswap-trace-sw-clk.bin`,
  2026-11-15 15:25, owner's go): UFS died.** "clk: Disabling unused clocks"
  at 1.80 s, then from 2.0 s UFS PHY adapter errors, UIC command timeouts,
  task-management timeouts, resets; root never mounted. Log pulled over the
  USB serial shell: `out/tracing/opensol68-noclkign/dmesg-serial.txt`,
  clock counts in `ufs-clks.txt`. Disabled as unused: `ifrao_unipro_tick`
  (26 MHz) and `ifrao_u_aes` (+ `aes_ufsfde_sel`); `ifrao_ufs`,
  `ifrao_unipro_sysclk`, `ifrao_u_bclk` stayed on (UFS host and PHY hold
  them). Stock gives the UFS host `ufs`, `ufs_mp`, `unipro_tick`,
  `unipro_sys`, `ufs_aes`, `ufsfde_ck`, `ufs_ck`; our node has only `ufs`
  (and the mainline binding allows only that for mt8183-compatible hosts;
  MT8195 has 8 named clocks). Next: describe `unipro_tick` and `ufs_aes`
  for the MT6789 UFS host (binding + DT), then retry.
- **Recovery without hands:** the dc-1-pmos initramfs pets the watchdog when
  root fails, so no fallback; but its root shell is on the gadget's second
  ACM port (`/dev/cu.usbmodemdc1_system3` on the Mac):
  `scripts/tools/dc1-serial.py` runs a command there (dmesg), and
  `echo b > /proc/sysrq-trigger` reboots: once per remaining slot try (2 for
  `boot-trials.sh`), then LK falls back to slot a.
- **opensol69 (+ UFS `ufs_aes`/`unipro_tick`) without `clk_ignore_unused`
  booted** (2026-11-15 16:05, TE 237): display, GPU, touch/pen devices, 29
  I2C devices, audio card, gauge/accel/ALS, Wi-Fi; dmesg errors identical to
  the same kernel with the flag. Infra CG status after boot e.g. group 0
  0x8bef9b00 (was 0x00001000). **But its first s2idle crashed:** Wi-Fi
  firmware messages timed out during suspend entry (console suspended, no
  detail), the suspend aborted, and the first SD-host (MSDC0) access after it
  aborted (`msdc_ungate_clock`, synchronous external abort): MSDC0's bus
  clock `msdc5hclk_sel` (stock `bus_clk`) had been gated as unused at boot.
  Console: `out/tracing/opensol69-noclkign-s2idle/`.
- **Audit on a normal boot** (`out/tracing/opensol69-clk_summary.txt`): 182
  clocks are on in hardware with enable count 0, i.e. what
  `clk_disable_unused` turns off (audio, camera, MDP, PWM/UART/SPI, CCIF,
  GCE, MSDC0 extras, PLL dividers…). The firmware muxes `spm_sel`,
  `sspm_sel`, `mcupm_sel`, `dvfsrc_sel`, `bus_aximem_sel`, `dxcc_sel`,
  `spmi_mst_sel` are among them, but they are gate-less muxes on MAINPLL
  dividers (MAINPLL has users), so nothing actually stops them. Still: mark
  them `CLK_IS_CRITICAL` before upstreaming, as MT8186/MT8188 do (MT6789 has
  no critical clocks at all).
- **opensol70 (+ MSDC0 `bus_clk` = `msdc50_0_hclk_sel`) without
  `clk_ignore_unused`, `no_console_suspend`:** boots; s2idle works (no
  crash). First 60 s run: the s2idle state was entered 121 576 times and TF-A
  never slept (idle count 0, SPM registers 0; boot-time clock frozen, not
  corrected) — not reproduced since. Second run: one entry, SPM 59.8 s, EINT
  wake (pm_wakeup_irq 151 = PMIC), and **the only clock-gate blocker left was
  INFRA_2 bit 1 = SSUSB** (bus26m also UNIVPLL, MFGPLL, bit 30). Third run
  with USB unbound: **syspll and dram fully unblocked** (`cond_block` 0),
  bus26m blocked only by bit 17 (MFGPLL) and bit 30; TF-A still chose
  cpu-buck-ldo, and 26 MHz stayed on. `SPM_SRC_REQ` now 0x80 = only the SPM
  software `DDREN` request (was 0x9b): the stock boot-time resource release
  (`release` in the debug module) is the next candidate.
- **MFGPLL:** all MFG power domains off while the GPU is idle; the GPU clock
  `mfgcfg_bg3d` stays enabled in runtime suspend (MT6789 uses the mt8370
  panfrost data: `GPU_PM_CLK_DIS` only, not `GPU_PM_RT`) and is released in
  system suspend, yet TF-A still saw MFGPLL on. Open.
- **Resource release + deep sleep (opensol70, USB unbound, 2026-11-15
  16:31):** writing the debug module's `release` sent the stock boot-time
  calls; all nine returned 0. The next 60 s s2idle (SPM 60.2 s, EINT wake)
  showed the same constraint counters (cpu-buck-ldo 1, others 0) and
  `SPM_BK_VTCXO_DUR` 0, **but the SPM firmware's debug flags show the full
  deep-sleep sequence**: `PCM_WDT_LATCH_SPARE_0` 0xf8001bff = 26M, INFRA,
  APSRC, VRF18 and DDREN each SLEEP + WAKE; `PCM_WDT_LATCH_SPARE_1`
  0x4007800e = SYSPLL_OFF/ON, BUS_CLK_OFF/ON, SRCLKEN2_LOW/HIGH (bit names
  from vendor `lpm_spm_comm.h`; decode with those). After the first opensol67
  s2idle (with `clk_ignore_unused`) they were 0xf8001800 / 0x40000002: none
  of these steps. So the constraint counters and VTCXO_DUR are not the right
  indicators; the debug flags are. Not yet known which change made the
  difference (clocks off, USB unbound, or the release calls): repeat with
  each one alone and read 0x84c/0x850 after every suspend. Power not
  measured yet (on the charger, 99 %).
- **Factor tests (opensol70, fresh boot each, on the charger, 2026-11-15
  16:40–17:00; `/var/tmp/opensol-flagtest.sh`, flags = 0x84c/0x850):**

  | Run | unused clocks off | USB | release calls | result |
  |---|---|---|---|---|
  | A | yes | bound | no | woken after 6 s by IRQ 180 = GIC SPI 128 (MUSB, charger connected); SPM didn't run |
  | B | yes | unbound | no | **deep sleep**: 0xf8001bff / 0x4007800e, SPM 61.1 s |
  | (16:31) | yes | unbound | yes | deep sleep, same flags |
  | D | no (`clk_ignore_unused`) | unbound | no | no deep-sleep steps: 0xf8001800 / 0x40000002; `SPM_SRC_REQ` 0x9b (0x80 with clocks off) |

  So: **the vendor resource-release SMCs are not needed**; what's needed is
  Linux switching off unused clocks (drop `clk_ignore_unused`, with the
  series 02 I2C parent fix and the UFS/MSDC0 clocks described) and the USB
  controller releasing its clock (SSUSB/UNIVPLL) and not waking the system:
  MUSB runtime PM. All standard kernel mechanisms; no firmware call from
  Linux. (The 121 576-entry s2idle run earlier was probably the same USB
  interrupt.) Power not measured yet.
- **USB runtime PM (series 14 patches 7–8, opensol71/72, 2026-11-15
  evening, owner away):** the MUSB glue gates its clocks while the controller
  is runtime-suspended (role `none`) and during system sleep. With the USB
  driver bound and role `none` (set via
  `/sys/class/usb_role/11200000.usb-role-switch/role`; the cable to the Mac
  stayed in): deep-sleep flags 0xf8001bff/0x4007800e, `SPM_SRC_REQ` 0x80.
  With the gadget link active: full 60 s s2idle, RTC wake, USB fine after.
  opensol71 (runtime PM only) still had INFRA_2 bit 1 on during s2idle:
  `musb_suspend()` resumes the controller and holds it until system resume.
  Remaining for bus26m per `COND_BLOCK`: bit 17 MFGPLL and bit 30; whether
  26 MHz really stops needs the power measurement.
- **Why MFGPLL stays on in s2idle:** `panfrost_clk_init()` does a
  `clk_prepare()` of the GPU clock held for the device's lifetime, then
  `panfrost_clks_enable()` a `clk_prepare_enable()`; system suspend
  (`GPU_PM_CLK_DIS`) undoes only the latter. `mfgcfg_bg3d` keeps prepare
  count 1 → `mfg_pll_sel` → `mfgpll` stays prepared, and MediaTek PLLs are
  powered in prepare (`mtk_pll_prepare`). Options, none taken (generic
  panfrost behaviour, affects every Mali SoC; owner decision): unprepare in
  system suspend when `GPU_PM_CLK_DIS` is set; or `GPU_PM_RT` for MT6789
  (clocks off in runtime suspend too); or check how MT8186/MT8188
  Chromebooks reach bus26m with the same driver. Measure first: the SPM
  flags already show 26M sleep steps.
- **Reliability without `clk_ignore_unused` (opensol72 +
  `dtbswap-trace-sw-clk.bin`, 2026-11-15 night, unattended):** 5/5 test boots
  OK, TE 236–237, no IOMMU faults, no fallback; dmesg error lines identical
  to the normal stub (`out/trials/opensol72-noclk-x5.tsv`). Ready for an
  install decision (`STUB=/work/out/dtbswap-livefb-sw-clk.bin
  scripts/tools/install-kernel.sh opensol72`), owner's call.
- **Bit 30 of the condition mask** = "blocked by a PLL" summary flag (vendor
  `mt6893_cond.h`, same layout: bits 0–15 clock-gate groups, 16–29 PLLs,
  30 PLL summary, 31 idle check failed). So with USB idle, **the only
  bus26m blocker left is MFGPLL** (panfrost's lifetime `clk_prepare`).
- **Upstream context for MFGPLL (searched 2026-11-15):** Adrián Larumbe's
  panfrost series "Move all device power up and down into RPM callbacks"
  (v4, July 2026, https://lkml.iu.edu/2607.3/09415.html) keeps clocks
  prepared from probe and gates them in runtime suspend with `GPU_PM_RT`;
  per its description the lifetime prepare stays, so MediaTek PLLs (powered
  in prepare) would stay on. `GPU_PM_RT` precedent: RZ/G3E
  (https://lkml.iu.edu/2512.0/08859.html). Coordinate with that series
  before proposing anything for MT6789.
- **Installed: opensol72 with `dtbswap-livefb-sw-clk.bin`** (owner,
  2026-11-15 night). First boot: no `clk_ignore_unused`, TE 236, 29 I2C
  devices, sound card, s2idle state3, USB device mode (SSH over USB). Owner:
  power measurement later; **no panfrost refactor** for MFGPLL (stays a
  bus26m blocker).
- **Deep-sleep power (opensol72 installed, 2026-11-15 21:03–21:39, on
  battery, USB unplugged, Wi-Fi up, `/var/tmp/opensol-s2idle-measure.sh
  1800`):** gauge counting (7673 → 7665 mAh in 302 s awake, ~95 mA);
  s2idle 1804 s: **7665 → 7643 mAh = 22 mAh ≈ 44 mA ≈ 0.19 W** at 4.28 V
  (was ≈72 mA / 0.30 W with cluster-off-only s2idle, opensol62/64). SPM
  slept 1800.4 s (`SPM_BK_PCM_TIMER` 0x038432cf), flags 0xf8001bff /
  0x4007800e, `SPM_SRC_REQ` 0x80. ≈7 days of standby on the 7.6 Ah left
  (was ≈4.3). ±1 mAh gauge resolution ≈ ±5 %. Not yet known what the
  remaining 44 mA are (Wi-Fi chip, panel/touch/pen rails, regulators kept on
  by `regulator_ignore_unused`, 26 MHz via MFGPLL).
- **RT9471 as LK leaves it (opensol72, read-only via `i2c-regs.py 7 53`,
  2026-11-15):** reset defaults: TOP 0xc1 (watchdog on), FUNC 0x41
  (`CHG_EN` 1), IBUS 0x70 (AICR 2.4 A, auto-AICR on), VBUS 0x46 (MIVR 4.5 V),
  PRECHG 0x42 (150 mA), VCHG 0x1e (**4.20 V**; the pack is 4.35 V), ICHG
  0x28 (**2.0 A**), EOC 0x32 (termination on, 200 mA), INFO 0x69, JEITA
  0xb8, DPDMDET 0xb0 (**BC1.2 on**), ICSTAT 0 (no VBUS). CEB = GPIO151 is a
  GPIO output **driven high** (pins dump `0111001110`), so only the pin keeps
  it from charging. Undescribed in our DT, so nothing touches it.
- **`pd_ignore_unused` / `regulator_ignore_unused` audit (opensol72,
  2026-11-15):** regulators on with no user: `VMODEM`, `VM18`, `VMDDR` (no DT
  node, so no constraints: the regulator core never switches those off; stock
  doesn't describe `vm18`/`vmddr` either — DRAM rails, LK/SPM's business) and
  `vcn28`, `vbif28` (DT-described; stock marks `vcn28` always-on, not
  `vbif28`). Power domains: all off at runtime anyway (`conn`, `md` have no
  users). `out/tracing/opensol72-{regulator,genpd}_summary.txt`.
- **Boot without any ignore_unused flag** (stubs
  `dtbswap-{trace,livefb}-sw-pm.bin`, `patches/community/dtbswap-no-ignore-unused.diff`;
  opensol72, test boot): "genpd: Disabling unused power domains" at 1.78 s;
  after 30 s the regulator core disabled `vcn28`, `vbif28` and `sdcard-io`
  (the microSD I/O supply, enabled by MSDC0 when a card is present). Display
  TE 236, 29 I2C devices, gauge/accel/ALS, Wi-Fi connected, Bluetooth
  powered, sound card, all input devices: fine. What `vcn28` feeds on the
  DC-1 is unknown (stock keeps it on); nothing we use missed it.
- **Same measurement without any ignore_unused flag** (opensol72 +
  `dtbswap-trace-sw-pm.bin`, 21:45–22:22): 7606 → 7584 mAh in 1804 s =
  **22 mAh ≈ 44 mA**, deep-sleep flags as before. Switching off `vcn28`,
  `vbif28` and `sdcard-io` makes no measurable difference in s2idle; the
  flag cleanup matters for upstream, not for power.
- **RT9471 bound as secondary (opensol73 test boot, on battery,
  2026-11-15 22:30):** `rt9471-7-0053` registered; TOP 0xc0 (watchdog
  off), FUNC 0x20 (**HZ, CHG_EN 0**), IBUS 0x0a, VCHG 0x1e, ICHG 0x28,
  DPDMDET 0x31 (**BC1.2 off**); GPIO151 output **low** (CEB asserted, so
  only the registers hold it off from here on). No MT6375 link yet, so
  charging behaviour is unchanged. Next: 2 A heat check (owner plugs in
  below ~80 %), then the `mediatek,parallel-charger` link + battery 4 A,
  staged.
- **Overnight breakdown (opensol72, 2026-11-16 00:25–02:34, on battery,
  `/var/tmp/opensol-breakdown.sh`, cumulative phases, 1804 s s2idle each,
  ±1 mAh ≈ ±2 mA):** Wi-Fi radio off 21 mAh (42 mA); + pen unbound
  (`wacom-3v3`/`1v8` off) 21 mAh (42 mA); + touch unbound 25 mAh (50 mA);
  all restored 21 mAh (42 mA). All with the deep-sleep flags, RTC wake.
  So Wi-Fi (radio), pen and touch are not where the ≈42 mA go: i2c-hid
  already powers the pen down in suspend; unbinding the touch driver makes
  it worse (it no longer puts the chip to sleep). Left: SoC/PMIC/DRAM floor,
  the 26 MHz level not reached (MFGPLL), the MT7902 chip itself (`wlan-3v3`
  stays on with the radio off), the panel's logic supply (`vrf18`), the
  MT6375/TCPC, the pack gauge.
- **Breakdown 2: without the GPU driver** (opensol72 test boot with
  `module_blacklist=panfrost` — `modprobe.blacklist` is ignored by the
  dc-1-pmos initramfs; GNOME renders in software; MFGPLL chain unprepared;
  2026-11-16 07:32–08:37, on battery, 1804 s s2idle each):
  - no GPU: **6840 → 6839 mAh = 1 mAh ≈ 2 mA** (gauge resolution: 0–4 mA);
  - no GPU + Wi-Fi SDIO host unbound (`wlan-3v3` off): 1 mAh ≈ 2 mA.
  - `cond_block` 0 for every constraint; flags 0xf8001bff / **0x4001e06e**
    = VCORE_DVFS_START, SYSPLL_OFF/ON, **INFRA_MTCMOS_OFF/ON**,
    **SCP_CLK_TO_32K/26M**, BUS_CLK_OFF/ON (vs 0x4007800e with the GPU:
    no infra power-off, no 32 kHz switch). The SPM reaches its deepest
    (bus26m) level.
  - So **the GPU PLL held prepared by panfrost costs ≈40 mA in s2idle**
    (≈42 → ≈2 mA, a factor of ~20: weeks–months of standby instead of a
    week). The Wi-Fi chip's own draw is below the gauge's resolution.
  - Logs: `/var/tmp/opensol-breakdown2.log` on the tablet (scratch).
- **Panfrost fix (series 13 patch 4, opensol74, 2026-11-16):** with
  panfrost loaded, a 60 s and a 30 min s2idle reach the deepest SPM level
  (flags 0x4001e06e: INFRA_MTCMOS_OFF, SCP_CLK_TO_32K); GPU renders correctly
  before and after (`gpu-frame.py`: p50 4.3–4.5 ms, pixel OK). Gauge delta
  in 1803 s: 15 mAh (≈30 mA). `vgpu` stays enabled (one user, 756 mV) while
  the GPU is runtime-suspended; panfrost's GPU_PM_VREG_OFF should drop it in
  system suspend.
- **Caveat on all gauge-based sleep figures:** `charge_now` is the
  bq78z100's Impedance Track *remaining capacity at the present load*, not
  a coulomb count. The sleep deltas fall as the awake current before the
  suspend rises: 85–94 mA before → 21–22 mAh (all baselines); 124 mA →
  15 mAh (opensol74); 207–225 mA (no GPU, GNOME rendering in software) →
  1 mAh. So the "≈2 mA without the GPU driver" is mostly an artifact of the
  heavier pre-sleep load (the depressed "before" value recovers at light
  load), and comparisons are only valid with the same pre-sleep load. The
  SPM flags are unaffected. Better protocol: blank the screen, let the load
  settle ~10 min, longer sleeps, same conditions in every compared run.
- **Panfrost fix, repeat with matched pre-sleep load** (opensol74, 87 mA
  awake before, like the opensol72 baselines' 85–94 mA): 15 mAh in 1803 s
  ≈ **30 mA** (deepest flags again). So the fix saves ≈12 mA (42–44 → 30 mA,
  ≈28 %). Still ≈30 mA at the deepest SPM level: candidates now outside the
  SoC's clock tree: vcore not lowered in sleep (`SPM_SW_FLAG_0`
  DISABLE_VCORE_DVS/DFS; no DVFSRC driver), Type-C DRP toggling in the
  MT6375 TCPC, panel logic supply, DRAM self-refresh, PMIC.
- **Installed: opensol74** (owner, 2026-11-16 morning; `-sw-clk` stub):
  panfrost fix, RT9471 node (off), dual-charging code dormant. First boot:
  TE 236, 30 I2C devices, GPU OK, RT9471 FUNC 0x20 / DPDMDET 0x31.
- **DVFSRC study (2026-11-16, read-only; nothing written to the device):**
  - **Driver side: MT6789 is mainline's MT8195 data.** The vendor matches
    `mediatek,mt6789-dvfsrc` to its `mt6873_data`. Its registers (SW_REQ
    0xc, VCORE 0x6c, SW_BW 0x26c, PEAK 0x278, HRT 0x290, LEVEL 0xd44,
    TARGET 0xd48), ops (v2 level decoding, vcore level in SW_REQ[6:4],
    VSCP in VCORE[14:12]) and 21-entry OPP table are identical to mainline
    `mt8195_data`. So the DT can use `"mediatek,mt6789-dvfsrc",
    "mediatek,mt8195-dvfsrc"` with no driver change. Only the regulator
    needs an MT6789 entry: 550/600/650/725 mV (MT8195: …/750). Mainline
    needs a clock: `CLK_TOP_DVFSRC_SEL` (vendor DT has none; the mux is on
    in hardware, 26 MHz). Mainline indexes `opps_desc[dram_type]` from the
    INIT SMC without a bounds check (vendor does the same); MT8195 data has
    one entry, so a non-zero DRAM type would read out of bounds.
  - **No mainline DT uses DVFSRC** (MT8183/MT8195 dtsi have no node), so
    nothing in mainline votes vcore or bandwidth for the display.
  - **Hazard while the screen is on:** `disp_sel` runs at 546 MHz
    (`MAINPLL_D4`), which the vendor mm OPP table pairs with **725 mV**
    (vendor `mmdvfs` lowers the clock and votes `dvfsrc-vcore`; MSDC1 votes
    650 mV for SDR104). After `DVFSRC_START` with no votes, the hardware may
    drop vcore to 550 mV under a 546 MHz display: corruption or a hang.
    A board floor (`regulator-min-microvolt = <725000>`) would be safe but
    gains nothing; a real gain needs a display vote (vcore while DISP is
    on, released when blanked) or lowering `disp_sel`.
  - **Sleep: DVFSRC most likely doesn't matter.** `DISABLE_VCORE_DVS/DFS`
    in `SPM_SW_FLAG_0` is part of every suspend/constraint flag set in
    upstream TF-A (MT8186/8188/8189), whether DVFSRC runs or not: it is no
    sign of a missing DVFSRC. In sleep the PMIC lowers vcore by itself when
    SRCLKEN0 drops (26M sleep step, which our deepest flags show). MT6366
    VCORE buck (pwrap regmap, live): `0x148a` = 0x0008 → **VOSEL_SLEEP
    0.55 V** (0.5 V + 8 × 6.25 mV; same as DVFSRC's lowest level),
    `0x1490` = 0x000b and `0x1496` = 0x010a (HW0/HW2 op enable and LP
    config, field names from the MT6358 family layout, not verified against
    a datasheet), `0x149e`/`0x14aa` = 0x24 → 725 mV awake. So vcore should
    already be at 0.55 V in our deep s2idle.
  - Conclusion: DVFSRC is an **awake-power** feature (blanked 0.37 W and
    screen-on), not a fix for the ≈30 mA in s2idle. Read with
    `sudo grep -E "^14(8|9|a)[0-9a-f]:"
    /sys/kernel/debug/regmap/10026000.pwrap/registers`.
- **Hunting the ≈30 mA (owner's choice, 2026-11-16):** re-reading the
  opensol74 matched-load run, the `after60` reading was taken at the same
  awake load as `before` (90 vs 87 mA) and still gives ≈31 mA, so 30 mA is
  not the load artifact. `SPM_BK_PCM_TIMER` (0x640) = 0x03840149 ticks
  ≈ 1800 s: the SPM slept the whole time, one s2idle entry. Board state
  while blanked: panel reset asserted (GPIO85), TPS65132 enables (GPIO38/39)
  low, front lights off, amps (GPIO158/159) off; VDDI (`vrf18`) stays on;
  Bluetooth powered (not discoverable); Type-C port DRP. `vgpu` is on while
  awake; panfrost's MT8370 data has `GPU_PM_VREG_OFF`, so it should drop in
  system suspend.
  - **A/B/A run** (`scripts/tools/sleep-aba.sh`, copied to `/var/tmp`,
    `systemd-run --unit opensol-aba`, log `/var/tmp/opensol-sleep-aba.log`;
    started 11:40, 3600 s s2idle per phase): A = baseline, B = pen unbound
    + Wi-Fi/BT SDIO host unbound (`wlan-3v3` off) + Type-C `port_type`
    sink, A again. Each phase is compared at its own settled awake load.
    The script restores everything on exit (`port_type` dual, rebinds) and
    reboots if Wi-Fi doesn't reconnect.
  - **Phases A and B (2026-11-16 11:40–14:21):** sleep charge =
    before − after − awake rate × 307 s (awake rate from pre→before):

    | Phase | awake | before → after (mAh) | net in 3603 s | ≈ sleep current |
    |---|---|---|---|---|
    | A baseline | 83 mA | 6545 → 6508 | 37 − 7.1 = 29.9 mAh | **30 mA** |
    | B pen + SDIO host + Type-C sink | 53 mA | 6494 → 6487 | 7 − 4.5 = 2.5 mAh | **≈2–3 mA** |

    In B the gauge read 6494 mAh both right before and right after the hour.
    Same deepest SPM flags (0xf8001bff / 0x4001e06e) and one s2idle entry in
    both, wake IRQ 151 (PMIC EINT, RTC). So **≈27 mA come from the MT7902
    (Wi-Fi chip/Bluetooth) or the Type-C DRP toggling**; the pen was already
    ruled out (overnight breakdown). Repeat baseline A2 (14:20–15:40):
    6465 → 6428 = 37 − 6.9 = 30.1 mAh → **30 mA** again (reproducible to
    ~1 mA). Log copy: `/var/tmp/opensol-sleep-aba-1.log`. Next:
    single-factor phases T (Type-C sink only), W (SDIO host unbound only),
    R (Bluetooth rfkill only), unit `opensol-twr`, started 15:41.
  - **Phases T and W:**

    | Phase | awake | before → after (mAh) | net in 3603 s | ≈ sleep current |
    |---|---|---|---|---|
    | T Type-C sink-only | 96 mA | 6405 → 6363 | 42 − 8.2 = 33.8 mAh | **34 mA** (no gain) |
    | W SDIO host unbound (`wlan-3v3` off) | 57 mA | 6349 → 6341 | 8 − 4.9 = 3.1 mAh | **≈3 mA** |

    **The powered MT7902 costs ≈27 mA in s2idle** (Type-C DRP toggling
    doesn't matter). The overnight "Wi-Fi radio off" phase didn't help, so
    it is not the Wi-Fi association; candidates: Bluetooth (powered, page
    scan, `btmtksdio`), or the chip not reaching its firmware-own low-power
    state in suspend (`mt792x_mcu_fw_pmctrl` / `btmtksdio_fw_pmctrl`).
    It also costs ≈30 mA awake (blanked: 57 vs 82–96 mA; the SDIO polling
    noted under opensol61).
  - **Phase R (Bluetooth rfkill-blocked only, 18:22–19:42):** 6319 → 6282
    = 37 − 7.3 = 29.7 mAh → **30 mA**: Bluetooth isn't it either. With the
    overnight "Wi-Fi radio off" result, neither radio being up matters;
    only cutting the chip's power (`wlan-3v3`) does. The chip draws ≈27 mA
    whenever it is powered, awake or in s2idle, with mt76 runtime PM and
    deep sleep on (debugfs `runtime-pm` 1, `deep-sleep` 1, `doze time` 69 %
    of the total). `low power wakes` is counted only on PCIe (always 0 on
    SDIO). Stock wires the chip the same way (WLAN-3V3 load switch GPIO152,
    reset as `vqmmc` GPIO89, `keep-power-in-suspend`), plus an out-of-band
    wake EINT (`mediatek,mt79xx-wifi`, EINT 21) and MSDC1 `vioa`/`viob`
    supplies; VCN33 (`mt6358_vcn33_wifi_reg`) is always on there too.
    Suspect: the chip never reaches its low-power clock state (e.g. no
    32 kHz sleep clock, or the firmware-own handshake not really taking
    effect on the MT7902). Next: awake split (`scripts/tools/mt7902-awake.sh`):
    function drivers unbound vs host unbound.
  - **Awake split (`scripts/tools/mt7902-awake.sh`, 2026-11-16 19:44–20:09,
    blanked, gauge average over 240 s):** baseline 87 mA (repeat 93);
    `mt7921s` + `btmtksdio` unbound with the chip still powered **75 mA**;
    SDIO host unbound (`wlan-3v3` off) **57 mA**. So ≈18 mA remain with the
    chip powered and no driver (it may be left in driver own after remove),
    the drivers add 12–18 mA.
  - **Datasheets:** none public for the MT7902 (MediaTek: NDA). A related
    MediaTek Wi-Fi 6 RF chip's datasheet (MT7976CN, seen 2026-11-16; marked
    confidential, not to be cited or copied) has a bidirectional `SLP_CLK`
    pin and an `XO_REQ` crystal-enable input, so a sleep clock feed is a
    plausible requirement for the MT7902's low-power state too (unverified).
  - **PMIC vs the vendor's suspend golden table** (vendor
    `drivers/misc/mediatek/lpm/modules/debug/mt6789/mtk_power_gs_6366_array.c`,
    "suspend_32kless": the board has no 32.768 kHz crystal; compare with
    `scripts/tools/pmic-gs-compare.py <table> <regmap dump>`, dump =
    `/sys/kernel/debug/regmap/10026000.pwrap/registers`). The table names
    confirm the vcore reading above (`BUCK_VCORE_OP_EN` 0x1490 = 3,
    `OP_CFG` 0x1496 bit 1 = HW0 LP). Differences that persist in sleep
    (read awake; CPU/GPU bucks and status bits excluded):
    - LDOs on that stock has off in suspend: `vcn18`, `vcn28`, `vmc`
      (`vcn33` on on purpose for the gauge);
    - LDOs not following SRCLKEN into LP mode: `vrf18` (OP_EN 0x1c1e bit 2),
      `vsram_core` (0x1ca4/0x1caa bit 1), `vdram2` (0x1b0a/0x1b10 bit 1);
    - DCXO buffers: `DCXO_CW00` 0x788 = 0x4e1d (stock 0x06d8 under mask
      0x3ff8: one buffer forced on via EN_M, one in SW mode off where stock
      has mode 3), `DCXO_CW11/14/16` differ;
    - `SCK_TOP_CKPDN_CON0` 0x51a = 0x46 (stock 0x7f: more RTC-domain clocks
      powered down).
    Mainline never programs these (LK's state stays). Each is worth well
    under ~1 mA; none explains the MT7902's ≈27 mA (it is on its own
    WLAN-3V3 load switch; `vcn28` off made no difference earlier).
  - The vendor MT7902 driver (out-of-tree `gen4m`) is not in the LineageOS
    kernel tree we have; its suspend/low-power path is the next source.
- **Does the MT7902 ever deep-sleep? (2026-11-16 evening, debug kernel
  opensol75 = opensol74 + `patches/debug/mt7902-dslp/`, two test boots
  with `dtbswap-trace-sw-clk.bin`, both OK/TE 236; opensol74 reinstalled
  afterwards.)** MediaTek's vendor driver (`gen4m`, public copy
  `hmtheboy154/gen4-mt7902`, from Xiaomi's BSP) after every driver own
  polls `MCR_WCIR` WLAN_READY (bit 21) and then reads `MCR_D2HRM1R`;
  `0x77889901` means "woke from deep sleep". The debug patch does the same
  and counts (read-only `/sys/module/mt7921s/parameters/dbg_*`):
  - awake, blanked, Wi-Fi associated with 802.11 PS **on** (nl80211
    `GET_POWER_SAVE`, `scripts/tools/nl80211-ps.py`): 0 deep-sleep wakes
    in 412 driver owns (133 after > 500 ms in firmware own, up to 8.5 s);
    `D2HRM1R` always `0x00000003`; firmware ready **56–353 µs** after
    driver own (a wake from deep sleep restarts the crystal and would take
    milliseconds);
  - one 120 s s2idle (SPM deepest flags, 120.6 s): same, no marker;
  - Wi-Fi **and** Bluetooth rfkill-blocked for 120 s: same.
  So the chip never leaves its awake state: "firmware own" only returns the
  bus. That matches the ≈27 mA whenever it is powered.
  - mt76 asks for deep sleep exactly as the vendor does (`KeepFullPwr 0`
    chip config); upstream's MT7902 MCU commit (6d32fb257689, Sean Wang,
    2026-02-19) says "runtime pm is not yet supported by the driver"; no
    later upstream commit adds it (checked to 2026-10-29).
  - **Stock files** (read-only from `super` → `vendor_a`, ext4,
    `/firmware`): Wi-Fi firmware `MT7902_E1_ASIC_L_X86_GEN4M` built
    2024-01-23 (ours: linux-firmware 2025-12-12, no variant tag; the
    `L_X86_GEN4M` 2025-08-26 string is in the BT file; correction from
    `reports/2026-11-17-mt7902-firmware.md`); `wifi.cfg`
    with `KeepFullPwr 0`, `Wow 1`, `MobileLikeSuspend 1`,
    `EfuseBufferModeCal 2` (auto: efuse if programmed, else
    `EEPROM_MT7902_1.bin`, a MediaTek reference image with MAC
    00:0c:43:…); our chip's efuse is programmed (permanent MACs
    00:90:07:…), so stock would use the efuse too. The stock firmware does
    **not** work with mt76 (MCU `00020001` timeouts;
    `scripts/tools/mt7902-stockfw-test.sh [prefix]` restores by itself).
    Same for the Xiaomi BSP build (`MT7902_E1_ASIC_CCN10`, 2025-05-21, from
    gen4-mt7902). Both time out on MCU `0x00020001` =
    `MCU_UNI_CMD_DEV_INFO_UPDATE` (UNI command set, first command when the
    interface is added): only the linux-firmware line (2025-08 and later)
    speaks what mt76 sends. Third-party files stay outside the repo.
  - **Firmware survey** (`reports/2026-11-17-mt7902-firmware.md`): 10
    MT7902 Wi-Fi builds found (linux-firmware has exactly one, 2025-12-12,
    the one the tablet runs: sha256 b5958ac7…); also tested Amazon Fire
    Max 11's `ROM_RAM_MOBILE_TABLET` 2025-06-25: same `00020001` timeout.
    And the newest build anywhere, `MT7902_E1_ASIC_CCN10` 2026-07-03
    (`asmitsharma-alt/mt7902-linux-driver`, origin unstated, plausible:
    MediaTek CI tag, same layout as the 2025-05 CCN10, matching BT twin;
    most likely a Windows driver build), tested 2026-11-17 on opensol74:
    loads, then the same `00020001` timeouts. The CCN10 (Windows) line
    doesn't speak mt76's UNI commands; only linux-firmware's build does.
    Other SDIO users: onn 12" Tablet Pro (also MT6789; GPL vendor driver
    source public), Lenovo TB350FU, Amazon Fire Max 11.
  - **PMIC gaps reviewed** (`reports/2026-11-17-pmic-ldo-lp.md`,
    `reports/2026-11-17-pmic-clk.md`): the vendor golden table is a generic
    MediaTek reference; the DC-1's stock TF-A sets exactly the SRCLKEN LP
    bits we have, and the DCXO values are the preloader's (stock kernel
    doesn't change them). `vcn18`/`vmc` are the Wi-Fi SDIO I/O supplies
    (vio-a/vio-b). Nothing worth changing; prototype kept on
    `wip/pmic-ldo` (not for sending). But: the MT6366's second 32 kHz
    output `RTC_32K1V8_1` is gated (0x112 = 0x001e, bit 1), and coreboot
    ungates it on every MT6358/MT6366 Chromebook (incl. MT8186 + MT7921S
    SDIO boards): candidate MT7902 sleep clock, tested next
    (`scripts/tools/mt7902-32k-test.sh`, debug kernel opensol76 =
    opensol74 + dslp counters + regmap debugfs writes, owner approved).
  - **32 kHz test result (2026-11-16 21:57–22:17, opensol76):** 0x116 = 2
    → 0x112 = `001c` (output on), SDIO host rebound, Wi-Fi up; over 618
    driver owns with the output on: **0 deep-sleep wakes**, max ready time
    unchanged (1374 µs, from before the write), `D2HRM1R` still 3. Current
    157 → 85 mA only because the screen blanked after the test boot (85 mA
    = the usual blanked figure). Undone (0x114 = 2 → `001e`), Wi-Fi back.
    So `RTC_32K1V8_1` is not the MT7902's missing piece (not wired, or not
    the cause).
  - Stock modules: `wlan_mt7902_sdio_mt6789`, `btmtk_sdio_unify`,
    `wlan_sdio_reset`, `connfem` (no FEM node in the stock DT).
  - Remaining explanations: the chip lacks its sleep clock on this board
    (MediaTek Wi-Fi chips of this family have a bidirectional sleep-clock
    pin; the board is "32kless"), or the firmware's deep sleep needs host
    setup that MediaTek hasn't upstreamed. Not distinguishable without a
    schematic or MediaTek; unknown whether stock Android reaches it.
  - Practical option (owner's call): power the chip off across system
    suspend (drop `keep-power-in-suspend` / handle it in mt7921s) → s2idle
    ≈3 mA, at the cost of a firmware reload and Wi-Fi reconnect per resume.
- **Cost of powering the MT7902 off across s2idle** (opensol76, 2026-11-16
  22:18–22:28, `scripts/tools/mt7902-poweroff-cycles.sh <secs> <n> [off|keep]`,
  60 s s2idle, RTC wake, 3 cycles each): time from resume until the
  gateway answers. **Chip kept powered (today): 3.9–5.1 s.** mac80211 drops
  the association in suspend without WoWLAN, so it reconnects anyway;
  NetworkManager shows "connected" after 0.04 s, which is stale. **Chip
  powered off** (SDIO host unbound before, rebound after, i.e. firmware
  reload + reconnect): **7.7–8.2 s**, 3/3 clean, no driver errors. So
  power-off costs ≈3 s of Wi-Fi return time for ≈27 of the 30 mA in sleep.
  Kernel shape still to design: without `keep-power-in-suspend` the mmc
  core powers the card off itself (`mmc_sdio_suspend()` → `mmc_power_off()`,
  `WARN_ON` if SDIO IRQs are claimed), but mt7921s/btmtksdio expect their
  firmware to survive (resume → driver own fails → chip reset); a clean
  version needs an explicit power-loss path in both drivers.
- **Regression found and fixed: LVTS dead after the first deep s2idle
  (2026-11-16 night).** Found while checking TS3_0 = GPU: every CPU/GPU/SoC
  zone read "No data available". On opensol74 (installed) the 13 zones
  read normally after boot and return `-ENODATA` after the first s2idle at
  the deepest level (0x4001e06e = infra power-off): the LVTS controller
  registers come back at reset values (0x1100b050 0xc20306f8 → 0x02000000,
  EDATA/measurements 0). So since opensol74 the installed kernel loses
  thermal throttling and the critical trip after the first suspend, until
  reboot. Mainline `lvts_resume()` only re-enables; fix = series 10 patch 5
  (reprogram the controllers on resume, forget the cached thresholds).
  opensol79 (= opensol74 + patch 5) test-booted: 3 × 60 s s2idle at the
  deepest level, all zones read after each resume, OFFSETH/OFFSETL back to
  the fresh-boot values. **Install pending the owner's OK.** Test:
  `scripts/tools/lvts-resume-test.sh <secs> <cycles>` (blanks via Mutter
  first).
  Soak (opensol79 test boot, 2026-11-17 00:14–01:40): 1 h s2idle at the
  deepest level, one entry; 5682 → 5645 mAh = 37 − 7.1 = 29.9 mAh → 30 mA
  (unchanged from opensol74); afterwards all zones and thresholds intact,
  two more deep cycles fine. opensol74 reinstalled on slot b afterwards
  (install of 79 is the owner's call).
- **Side finding: a suspend with the screen on keeps later suspends
  shallow.** On one opensol77 boot the first s2idle happened with the screen
  on (test boot, GNOME lit): flags 0x4007800e (no infra power-off), and the
  following blanked suspends stayed at 0x4007800e too; a fresh boot,
  blanked first, reached 0x4001e06e every time. **Not reproduced** on a
  fresh opensol79 boot (screen-on s2idle, then two blanked: all 0x4001e06e,
  `scripts/tools/screenon-suspend-test.sh`, which also snapshots clocks,
  genpd and the TF-A blockers). Intermittent; capture with that script if
  it recurs. **Likely explained 2026-11-20 (opensol110):** since series 22
  the MT7902 is re-probed for ~8 s after each resume; `lvts-resume-test.sh`
  suspended again 3 s after waking, and those cycles stopped at 0x4007800e
  (cycle 1 deep). With 20 s between cycles all three reached 0x4001e06e
  (Wi-Fi back each time). The script now waits 20 s.
- **No `pd_`/`regulator_ignore_unused` on the daily kernel (2026-11-20,
  opensol110, owner: "drop them"):** removed from the default extlinux
  entry (backup `extlinux.conf.opensol110-ignore-unused`; the "opensol109
  (previous)" entry keeps them). genpd changed no domain state (the unused
  ones, conn and md, were already off); the regulator core switched off
  `vcn28` and `vbif28` at 34 s (`sdcard-io` stays: the card is in). Wi-Fi,
  BT, sound, 5 input devices, 22 I2C devices, gauge, accelerometer, ALS,
  microSD (`mmcblk1`), VDEC, panel 118 Hz, 0 IOMMU faults; s2idle deepest
  level in 3 spaced cycles, thermal zones intact. One new line: `rt9471-7-0053:
  driver failed to report 'load_switch' property: -110` at 5.95 s (an I2C
  transfer timeout, not a NAK; first in 41 journaled boots, before any
  regulator changed; i2c7 is shared with the BQ78Z100, which stretches
  the clock). Watch item: if it recurs, look at gauge clock stretching on
  i2c7.
- **MT7902 host-side levers, all without effect (2026-11-16/17 night,
  debug kernel opensol80 = opensol79 + `patches/debug/mt7902-dslp` +
  `patches/debug/mt7902-cc`; vendor-driver comparison in
  `reports/2026-11-17-mt7902-vendor-sdio-diff.md`):**
  - `KeepFullPwr 0` sent three ways (`scripts/tools/mt7902-ccmode-test.sh`:
    upstream CE command with data_size 0, CE with data_size set, UNI
    CHIP_CONFIG as mt7925): 0 deep-sleep wakes in each, blanked 83–85 mA in
    each. The setting is sent: 0 at boot, 1 during association, 0 once
    authorized (`mt76_connac_sta_state_dp()`).
  - The firmware's own low-power handshake works: `MCU_EVENT_LP_INFO`
    "sleepy" (state 1) about once per second (1148 in 13 min), never
    "awake". The Wi-Fi firmware considers itself idle; the host hands over;
    the chip still doesn't power down.
  - Bluetooth driver unbound (Wi-Fi up, `scripts/tools/mt7902-btunbind-test.sh`):
    82.5 → 78.3 mA (≈ Bluetooth's own share), 0 deep-sleep wakes.
  - Earlier: radios off, s2idle, PMIC 32 kHz output, other firmware builds.
  So the chip is held awake below the driver: the firmware build (the
  linux-firmware line, a laptop "X86" build and the only one that speaks
  mt76's UNI commands) or the board (sleep clock/power wiring). The vendor
  driver has no host-side clock or power step that mt76 lacks. Practical
  remaining option: power the chip off across system suspend (≈3 s slower
  Wi-Fi return, measured above); owner's call.
- **MT7902 power-off in system suspend: kernel implementation, WIP
  (2026-11-17, owner approved the approach).** Branch `wip/wifi-poweroff`
  (worktree `/work/wt/wifioff`, on the opensol79 source). DT drops
  `keep-power-in-suspend`/`wakeup-source` from `&mmc1`; mt7921s records
  `sdio.power_off` (no `MMC_PM_KEEP_POWER`), no WoWLAN then; suspend
  quiesces, releases the SDIO IRQ, the core cuts `wlan-3v3`; resume re-runs
  probe's bring-up; btmtksdio releases its IRQ, rejects frames and re-runs
  its setup (firmware) from a freezable work after thaw. Test:
  `scripts/tools/mt7902-poweroff-kernel-test.sh` (opensol81 test boots with
  `no_console_suspend`; each failure = watchdog reset → slot a; opensol79
  reinstalled afterwards). Found and fixed along the way:
  - stale SDIO TX credit from the old firmware stalls the first download →
    reset `sdio->sched`/`pse_mcu_quota_max` to probe state;
  - runtime PM can hand the chip to the firmware mid-init and
    `mt76_connac_pm_wake()` won't wake it while `pm->suspended` → runtime PM
    off during the re-init (the mt76 mutex instead deadlocks: the stat
    worker takes it while `mt7921s_mac_reset()` parks it);
  - Bluetooth: a WMT command to the dead function makes `btmtksdio_txrx_work`
    hold the SDIO host for seconds (blocks Wi-Fi's resume) → mirror its
    reset path (`HW_RESET_ACTIVE`), defer to after thaw;
  - cfg80211's regulatory work races with suspend (`SET_CLC` 0x5c timeout,
    pre-existing) and its `mt792x_reset()` can run across the power cut →
    re-assert `pm->suspended` after `flush_work(reset_work)`, clear reset
    state on resume.
  - **Remaining blocker:** the firmware reloaded inside resume runs for
    1–2 s, then stops: no TX credit returned, no responses, `WHISR` shows
    `WDT_INT` (bit 5), `ABNORMAL_INT` (6), `FW_OWN_BACK_INT` (7) — the Wi-Fi
    firmware's watchdog fired. The same firmware started at probe or after
    an unbind/rebind (driver remove → `mt7921s_wfsys_reset()`, card power
    cycle, fresh probe) runs fine, 3/3. Once (cycle 1 of one run) it worked
    after the driver's reset work had happened to run before the power cut.
    Not yet understood.
- **Series 22 (re-probe after the power cut) measured** (opensol82 test
  boot, 2026-11-17 10:15–11:36, `sleep-aba.sh 3600 A`): 1 h s2idle at the
  deepest level (0xf8001bff/0x4001e06e, one entry); 4516 → 4506 mAh =
  10 − 8.1 (95 mA awake × 307 s) = 1.9 mAh → **≈2 mA in s2idle** (30 mA
  before; the gauge read 4516 right before and right after the hour).
  Standby on the ≈7.7 Ah pack: from ≈10 days to over a year in theory
  (self-discharge and gauge limits dominate at that level).

## RT9471 setup fails in one start out of four (counted 2026-12-25)

The journal since 2026-11-21 has 52 starts of opensol kernels; in 12 of them
the RT9471's probe failed with "Failed to init registers", 6 times with -110
and 6 times with -6. The earlier figure (2 in about 45) was too low.

- It comes in groups: 9 starts in a row on 2026-12-17 (opensol119, uboot8),
  then none in the next 7 opensol starts, then both starts on 2026-12-25
  (opensol120 and 121, new U-Boot). So neither the kernel version nor the
  U-Boot build explains it.
- Binding the driver again later worked both times it was tried.
- The device ID is read correctly before the failure. The first write of
  `rt9471_init_regs` resets the chip, and the next write follows within a few
  microseconds. Not known: which write fails, and whether a delay after the
  reset or a retry cures it.

**Solved the same day (series 29, opensol122).** Bus traces of 13 starts on
Linux 7.4 without a fix: 9 failed, always at the first write after the reset.
With a 10 ms pause after the reset, 0 of 6 failed, alternating with the
unfixed kernel, which failed 5 of 6. Details: `patches/29-rt9471-reset/README.md`.

The BQ78Z100's read errors on the same bus (`error reading current` and
others, about 65 a day from 2026-12-21 to 12-24) are something else: one
transfer runs into the 2 s timeout and the next one works. 23 000 reads in a row
of both chips, with pauses of 0 to 10 ms, had no error. Cause unknown.
