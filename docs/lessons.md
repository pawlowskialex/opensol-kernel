# Lessons that save time

Hard-won facts about this hardware and about testing on it.

- **After any suspend-related change, check the sensors after a suspend**
  (`scripts/tools/lvts-resume-test.sh`): boot tests only check the display,
  and the LVTS loss after a deep s2idle went unnoticed from opensol74 on.
  Blocks in a domain that the deepest SPM level powers down (infra) lose
  their registers; their drivers need a full reprogram on resume.
- **Check what the hardware really sees** (registers, kretprobes, firmware
  status words), not just sysfs. Every hard bug so far showed up there first.
- **The pack gauge's `charge_now` is Impedance Track remaining capacity *at
  the present load*,** not a coulomb count: sleep deltas shrink when the
  awake load before the suspend is higher (a 2 mA "result" came from that).
  Compare only runs with the same pre-sleep load; use long sleeps.
- **The SPM's debug flags (0x84c/0x850) are the truth about sleep depth;**
  the TF-A constraint counters and `SPM_BK_VTCXO_DUR` were misleading.
- **`clk_ignore_unused` hides clock-tree bugs:** orphan clocks
  (`/sys/kernel/debug/clk/clk_orphan_summary`) and consumers missing from
  the DT. Without it, find them with a `clk_summary` audit on a normal boot
  (on in hardware, enable count 0) and compare with the stock DT's clocks.
- **On MediaTek, a prepared clock keeps its PLL powered** (PLL on/off is in
  prepare/unprepare); a driver holding a lifetime `clk_prepare` keeps the
  PLL on in suspend (panfrost, fixed in 13/4).
- **Never gate MediaTek infra CG bits by hand,** and don't read
  `clk_summary` or raw `/dev/mem` in clock-gated regions after a manual
  change: unclocked reads fault (SError).
- **A test kernel that can't mount root doesn't fall back:** the dc-1-pmos
  initramfs keeps the watchdog fed. Its root shell is on the USB ACM port
  (`/dev/cu.usbmodemdc1_system3`): `scripts/tools/dc1-serial.py` for dmesg,
  then sysrq `b` once per remaining slot try.
- **`modprobe.blacklist=` is ignored by the dc-1-pmos initramfs;** use the
  kernel's `module_blacklist=`.
- **`/var/tmp` has `protected_regular`:** root can't write a file another
  user created there; let root create its own logs.
- **Regulators without a DT node have no constraints** and are never
  switched off by the regulator core (`VM18`, `VMDDR`, `VMODEM`).
- **A "dead" device may be an unpowered rail:** diff the stock dtbo's
  always-on regulators against the live regulator states (VCN33 for the
  pack gauge).
- **The factory DT is on the tablet** (`vendor_boot_a`, `dtbo_a`; decompiled
  in `device-data/factory/`); stock logs survive in `out/tracing/expdb.bin`
  and the ramoops copies (LK/preloader log, SPM).
- **The MT6375 forwards only interrupt edges:** any alert left set stalls
  the port.
- **Optional `*-supply` lookups search child nodes** (i2c5 deadlock).
- **Probe cycles defer silently:** `/sys/kernel/debug/devices_deferred`.
- **genpd keeps boot-on domains powered until `sync_state()`;** one
  driverless node with `power-domains` blocks it for good (series 21).
- **Runtime PM is all-or-nothing per domain:** a device without runtime PM
  counts as always active; and a parent glue needs its own system-sleep
  handling when the core holds the device resumed across suspend (MUSB, 14/8).
- **Firmware handshakes can differ per chip** behind a shared driver (the
  MT7902 never sets the MT7921's mailbox ACK).
- **LK's command line can carry vendor switches** that silently disable
  kernel features (`swiotlb=noforce`); the stub filters it.
- A boot test must check the display (TE ~236 edges / 2 s); `boot-trials.sh`
  does.
- **The MT6375 keeps CHG_EN across a warm reboot,** and kernels before
  opensol112 never set it: leave charging enabled before switching away
  from a kernel that disabled it. Unbinding the charger also unbinds the
  gauge (its `power-supplies` device link).
- **The RT9471 clears HZ when VBUS appears;** only its CE pin holds it off
  reliably (15/10).
- **`bootefi addr:size` forgets where the image was loaded from;** start a
  loader with `bootefi addr` right after its `load`, or systemd-boot can't
  find its partition ("Booting <NULL>").
- **`apk add` runs postmarketOS hooks** (`mkinitfs`, `boot-deploy`) that
  write to `/boot`; check `/boot/opensol` and slot b afterwards.
- **Suspending again within ~10 s of a resume** catches the MT7902
  re-probe and keeps the SPM out of its deepest level; space suspend tests
  ≥ 20 s apart.
- **The DC-1 panel is black and white:** check colour-path changes in
  registers, not by eye. But do look at saturated colours: if they show as
  stripes, the grey conversion is missing.

