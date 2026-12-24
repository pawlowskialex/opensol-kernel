# M2 step 2: I²C, touch, pen and accelerometer (2026-11-12)

**Kernel:** `opensol/m2-integration` 7510bd818 = M2 step 1 + series 07 + 08,
built as `7.4.0-rc2-opensol15` with `configs/dc1-m2.config` (M1 config +
`CONFIG_I2C_HID_OF=y`).

## Result

| | |
|---|---|
| Boot to SSH | ~35 s, 0 deferred probes |
| I²C | 10 controllers in the dtsi, I²C0/6/9 enabled. No driver change (MT8188 fallback) |
| Touch | ILI2910 on mainline `ilitek_ts_i2c` (new compatible only). Events across the panel, 10 contacts advertised |
| Pen | **HID over I²C** (2d1f:0199) on `i2c-hid-of` + hid-generic. Pressure, hover distance, tilt X/Y, eraser. No driver change |
| Accelerometer | MC3416 on `mc3230` (new chip data). 1 g at rest, mount matrix exposed |

## What this step taught us

1. **The Wacom digitizer speaks standard HID over I²C.** Reading the HID
   descriptor at register 0x0001 replaced the community's `wacom_i2c` rework
   with a DT node and one binding-doc patch. Tilt works now; it never did
   under `wacom_i2c`.
2. **The I²C "slave address register" quirk is already in mainline** as
   MT8188's v3 register layout. The community driver patch is dead code
   behind its own MT8188 fallback compatible.
3. **The MC3416 on this unit reports product code 0x26,** not the 0x22 the
   community used, and its scale was always correct ("10 g" was m/s²).
4. **The S35390A RTC holds no valid time.** The community kernel sets the
   system clock to 2000-01-01 from it, so it isn't described.

## Open

- Owner check of on-screen behaviour (GNOME pointer/pen mapping, two-finger
  gestures, barrel button). The kernel-side capture didn't exercise those.
- Pen visible-area calibration (the community remapped a few hundred units
  at the edges) belongs in userspace (libwacom/libinput), if still needed.
- Next: RT4539 frontlights (09, new driver), then display (12).
