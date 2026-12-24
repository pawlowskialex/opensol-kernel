# SCP (sensor co-processor): what we know (2026-11-15)

Not used by opensol. Nothing loads it under our kernels.

## Hardware (factory DT `scp@10500000` and friends)

- **Core:** MediaTek "RV55" RISC-V, one core with **two harts**
  (`core_nums = 1`, `twohart = 1`; firmware strings "core%lu, hart%lu").
- **SRAM:** 768 KiB at 0x10500000 (`scp_sramSize = 0xc0000`).
- **Registers:** cfg 0x10724000, clock control 0x10721000 (`scp_clk_ctrl`),
  core0 cfg 0x10730000 (+0x3000), core1 0x10740000, bus tracker 0x10752000,
  L1 cache 0x10760000 (256 KiB window), secure cfg 0x107a5000.
- **Host messaging:** five mailboxes at 0x107fb000, 0x107fc000, ..., 0x107ff000
  (base + set 0x100 + clear 0x10c, init word at 0x107a5020.. +4 each); mbox4
  doubles as `scp_audio_mbox` (disabled). IRQs: ipc0/ipc1 SPI 466/467,
  mbox0–4 SPI 468–472. IPI send/receive tables in the node.
- **Memory:** `scp-share@8f000000` (7.6 MiB) and `scp@bf800000` (6 MiB),
  nomap (from a stock-Android log); both are holes in our RAM map already.
- **Power and clocks (`scp_dvfs`):** OPPs 250 / 330 / 400 / 624 MHz at
  0.55 / 0.60 / 0.65 / 0.725 V (vsram 0.75 V); ULPOSC oscillator
  calibration (targets 250/330/400 MHz); supplies `vcore_sshub` and
  `vsram_others_sshub` (MT6366) and a DVFSRC vscp request; vcore request by
  GPIO (`gpio-vreq`); `secure_access = "enable"`.
- Same generation as MT8192/MT8195's SCP (RISC-V, mailboxes, cfg at
  0x1072xxxx), not MT8186's (ARM Cortex-M, 256 KiB). See [video](video.md).

## Stock firmware (`scp_a` partition, copy in `device-data/firmware/scp/`)

- MediaTek partition format: `tinysys-scp-RV55_A` (0x4e7e4 bytes, SRAM
  image) and `tinysys-scp-RV55_A_dram` (0x760c), each followed by `cert1`
  and `cert2` (signatures).
- FreeRTOS 10.1.0.1 SMP, LLVM build for RV55; `project/RV55_A/mt6789/`.
- It's the **sensor hub**: accelerometer, step/motion recognition, and the
  **MN29005 ambient light sensor driver** (`mn29xxx`: two channels, lux with
  dynamic integration time and gain). So on stock, ALS is read by the SCP
  (GPIO132/133 muxed to SCP_SCL0/SDA0), not by Linux. Under our kernels the
  pins are muxed to the AP's I2C1 and Linux reads it (series 18).
- Own DVFS, sleep and resource-request code; accesses the PMIC through the
  PMIC wrapper (`pwrap_swinf_tinysys`).
- On stock it wakes the system from SPM `system_bus` sleep
  (`R12_SC_SCP2SPM_WAKEUP_B` in the stock log).

## Who loads it

- **Not the boot loader.** The LK log (`out/tracing/expdb.bin`) shows LK
  loading and verifying `sspm`, `mcupm` (`tinysys-mcupm-RV33_A`), `dpm` and
  `spmfw`, but not `scp`. On stock, the Android kernel loads it.
- So under our kernels the SCP is idle. A mainline remoteproc driver would
  own loading; open question: whether TF-A/DEVAPC (`secure_access`, the
  secure cfg region) let Linux reset and start it.
- Note for suspend: LK *does* load the SPM firmware (`spmfw`) and DPM, so
  they are present under our kernels.
