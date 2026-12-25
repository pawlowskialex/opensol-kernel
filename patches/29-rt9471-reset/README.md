# 29: rt9471: wait after the register reset

Generator: `patches/make-rt9471-reset-v1.py` (on v7.4). **Not sent.** One
patch for the mainline driver, independent of series 15. Installed since
opensol122 (2026-12-25).

1. power: supply: rt9471: Wait after the register reset (`Fixes:`
   4a1a5f6781d8, verified on GitHub; `Cc: stable`)

## The bug

`rt9471_init_regs` starts with `REG_RST`; the next register write followed
3 µs after it. On the DC-1 the probe failed in 12 of 52 starts (2026-11-21 to
2026-12-25), with -110 or -6, and the second charger stayed off.

Bus traces from the start of the kernel (`trace_event=i2c`) show the same
picture in all failed starts: device ID read fine, reset acknowledged, the
write after it (`01 c0`) fails. The pack gauge on the same bus is not
accessed before that. Repeating reset + write by hand on the running system
(300 times, pauses of 0–5 ms) never failed, so the state of the chip at boot
matters; which part of it isn't known.

## Test (2026-12-25, Linux 7.4, charger plugged in)

Two kernels that differ only in this patch, started alternately 6 times each:
without the patch 5 of 6 probes failed, with it 0 of 6. Before that, the
kernel without the patch failed 4 of 7.

The 10 ms are an estimate, not from a datasheet.
