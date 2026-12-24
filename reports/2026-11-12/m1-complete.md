# M1 complete: clean mainline boot on the Daylight DC-1 (2026-11-12)

**Kernel:** v7.4-rc2 plus series 02 (MT6789 clocks v3) and 03 (MT6789
pinctrl v1). Four commits, no community code, no debug code.
**DTB:** `mt8781-daylight-dc1.dts` + `mt6789.dtsi` from series 05, written
against the series 01–03 bindings. `dtbs_check` and W=1 `dtc` report 0
findings (the community board file had 189). The DTB is 18.6 KB.

## Result (`device-data/test-m1-final.txt`)

| | |
|---|---|
| Boot to SSH | about 40 s from `systemctl reboot` (LK → dtbswap → kernel → pmOS userspace) |
| CPUs | 8/8 online (A55×6 + A76×2) |
| Storage | UFS root (`ufshcd-mtk`, MT8183 fallback, resets per the new binding) |
| PMIC | MT6366 via pwrap: 32 regulators, RTC, keys |
| MMC | MSDC0 (microSD, card detect), MSDC1 (SDIO) |
| Wireless | MT7902 Wi-Fi (`mt7921s`) and Bluetooth (`btmtksdio`) |
| Input | keypad matrix (vol−, Quick Action → KEY_PROG1, Back → KEY_PROG2), PMIC keys (power, vol+) |
| Display | `simpledrm` on LK's scanout, `fb0` + fbcon 150×100 |
| Probe failures / deferred | 0 / 0 |

## What M1 taught us (all reflected in the patches)

1. **GPU rail coupling must stay out of the base DT.** Mainline's generic
   coupler rejects coupled non-always-on rails, `mt6358-regulator` then fails
   its whole probe, and every PMIC supply disappears.
2. **Clock IDs must be dense per provider.** v2's `topckgen` IDs had gaps, so
   `ufs_sel` was out of range and UFS failed.
3. **The DISP power domain needs mmsys clocks.** Without them the whole SCPSYS
   controller defers. The DISP domain moves to the display series, and since
   no M1 device uses a power domain, the pmdomain series moves to M2.
4. **The bootloader framebuffer reservation must be `no-map`.** arm64 refuses
   write-combined mappings of linear-mapped RAM, which caused simpledrm to fail
   with `-ENOMEM` (ioremap) and later `-ENXIO` (memremap).
5. **The UFS host's reset lines are pulsed on every HCE enable.** They're kept,
   and the binding now describes them.
6. **MT6366 has no VLDO28, and the PMIC ADC node must exist** (disabled is fine).
   Otherwise the MFD cell probes without DT and fails.

## Resolved: panel showed LK's last screen on some boots

LK double-buffers its splash: frames are spaced 0x76c000 apart inside the
reservation at `0xfe8c1000`, and the buffer and pitch on the glass vary per
boot (buffer 1 at `0xff02d000` with a 4800-byte pitch has been seen, as well
as buffer 0 at 4864). A static `simple-framebuffer` therefore pointed at an
invisible buffer about half the time.

**Fix:** the boot shim now does what a bootloader is supposed to do for
simple-framebuffer
(`patches/community/dtbswap-live-framebuffer.diff`):
- It reads OVL0's enabled layer (`SRC_CON`, `Ln_ADDR`, `Ln_PITCH`,
  `Ln_SRC_SIZE`).
- It validates the layer: exactly 1200×1600, pitch 4800 or 4864, and inside
  the reservation.
- It patches `/chosen/framebuffer@…/{reg,stride}` and draws its progress bars
  there too.

The DT uses `reg` (not `memory-region`, which simpledrm would prefer) with
the reservation `no-map`. A host unit test covers it
(`scripts/tests/stub-fbpatch-test.sh`). Verified on hardware on 2026-11-12:
on a buffer-1 boot, simpledrm initialised on `ff02d000.framebuffer` with
stride 4800.

Found along the way: arm64 needs the FDT 8-byte aligned, but dc-1-pmos'
`pack.sh` (and our copy) only aligned to 4. That worked only because the
original stub is a multiple of 16 bytes. A bigger stub produced an
"invalid device tree blob" hang, after which the watchdog returned the device
to slot a. Fixed in `scripts/bootimg.py`; upstream fix in
`patches/community/dtbswap-pack-align8.diff`.

## Follow-ups

- Add `mmc0`/`mmc1` aliases. Without them the SDIO controller enumerates as
  mmc0.
- Rework the Wi-Fi reset regulator hack into `mmc-pwrseq-simple`.
- MCUSYS clock controller: never booted on a DC-1.
- Get authorship/Signed-off-by agreement from Arseniy Velikanov (clk v3 is
  his; the pinctrl tables are his port) before sending anything.
