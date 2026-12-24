# Forward-port of the community tree to v7.4-rc2 — 2026-11-12

Vehicle: the whole community delta (`f5098b6..40b46d6`) as one three-way
merge onto `v7.4-rc2`, branch `fwd/v7.4-rc2` in the work volume. This tests
feasibility only. Upstream series are written separately.

## Conflicts (10 files): `patches/fwd-v7.4-rc2/resolve.py`

| File | Cause | Resolution |
|---|---|---|
| `drivers/rtc/rtc-s35390a.c` (15 hunks) | Mainline added alarm/IRQ support itself | Take mainline's driver. **The community's alarm patch is obsolete upstream.** |
| `drivers/pmdomain/mediatek/mtk-pm-domains.{c,h}` | Mainline added simple/modem-secure power sequences (MT6858 work) and took `BIT(13)` | Community `PWR_OFF_ON_FIRST` moves to `BIT(15)`. Keep the community power-on delay. Mainline moved the RTFF handling into a switch |
| `drivers/gpu/drm/mediatek/mtk_dsi.c` | Mainline moved `lane_ready`/`clk_hs_mode` from power-on to `pre_enable` | Keep the community order (proven on this panel). **Needs a decision before upstreaming** |
| `drivers/hid/hid-multitouch.c` | Mainline took quirk `BIT(26)` and class `0x0117` | Community moves to `BIT(27)` / `0x0118` |
| `arch/arm64/kernel/setup.c`, `init/main.c`, `Makefile` | Mainline dropped `early_ioremap_reset()` on arm64 and refactored `kernel_init` | Keep the debug checkpoints; do not reintroduce the reset. (These hacks are scheduled to be dropped anyway) |
| `mtk-cmdq-mailbox.c`, `musb/mediatek.c` | Whitespace; new `devm_kzalloc_obj()` | Take mainline |

## API breakage: 1

v7.4 changed `MMSYS_ROUTE(from, to, …)` to `MMSYS_ROUTE(from, fsid, to, tsid, …)`.
`patches/fwd-v7.4-rc2/fix-mmsys-route.py` rewrites the 21 MT6789 routes.
After that, `make -k` reports no further errors.

## Hardware result

`7.4.0-rc2-opensol2+` (Debian clang 19) boots on the DC-1 from slot b. The
health check matches the stock-release baseline on every subsystem: display,
GPU, Wi-Fi, BT, touch, pen digitizer, keys, audio, thermal, charger, and
fuel gauge. There are no failed units and 3 error-level kernel messages, the
same set as stock. Snapshot: `device-data/test-opensol2-v7.4rc2.txt`
(git-ignored).

Notes:
- The battery shows "Discharging" at 99 % while the charger shows
  "Charging". The pack is at its 4.35 V limit, so this is float, not a
  regression.
- Mainline now carries MT6858 power-domain support, so another MediaTek
  phone SoC is being upstreamed in parallel. Its authors are likely
  reviewers for MT6789.
