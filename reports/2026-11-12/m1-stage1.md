# M1 stage 1: minimal mainline boot proven on hardware (2026-11-12)

**Result:** `7.4.0-rc2-opensol3-m1s1+` boots the DC-1 to a full userspace
over SSH. The kernel is v7.4-rc2 plus only the community MT6789 clock,
pinctrl, and SCPSYS power-domain code: 27 files, +7326 lines. The branch is
`opensol/m1-stage1` in the work volume. That import is a bring-up vehicle,
not for submission.

| Works | Missing (expected for M1) |
|---|---|
| UFS root (`ufshcd-mtk`, mt8183 fallback), MT6366 PMIC via pwrap (regulators, keys, RTC), MSDC0/1, MT7902 Wi-Fi + BT over SDIO, keypad, PMIC keys, watchdog, efuse, UART driver bound | Display (no MT6789 DRM/IOMMU/SMI/GCE), GPU, audio, thermal/LVTS, cpufreq, I²C peripherals, USB |

DTB: the community DTB with 64 out-of-scope nodes disabled
(`scripts/in-container/m1-dtb.sh`, removed after M1; see commit 44e7cbb), plus the fix below. Snapshot:
`device-data/test-m1-stage1-decoupled.txt`.

## What it took (feeds directly into the clean M1 DTS)

1. **Remove the GPU regulator coupling.** `vgpu` and `vsram-gpu` carry
   `regulator-coupled-with` and `regulator-coupled-max-spread`.
   - Mainline's MediaTek coupler doesn't list MT6789.
   - The generic coupler rejects any coupled rail that isn't always-on
     (`-ENOTSUPP`).
   - `mt6358-regulator` aborts its whole probe on the first failed rail, so
     *every* PMIC supply vanished. UFS and MMC then deferred forever, root
     never mounted, and nothing came up on the display.
   - The coupling (plus the one-line coupler change adding MT6789) belongs in
     the GPU series.
2. **The `simple-framebuffer` needs `memory-region`.** LK's scanout buffer is
   a mapped reservation (not `no-map`). Without a `memory-region` link,
   simpledrm `ioremap()`s RAM and fails with `-ENOMEM`. The fix was in
   `m1-dtb.sh`. **It has not yet been verified on hardware**: the passing
   boot used the DTB without it, to keep variables minimal.

## Bisect record

| Kernel | DTB | Result |
|---|---|---|
| community@v7.4-rc2 | M1 (disabled nodes) | ✅ |
| stage 1 | M1 | ❌ no root (PMIC regulators absent) |
| stage 1 + `initcall_debug` + simplefb fix | M1 + simplefb fix | ❌ same |
| stage 1 + early TOPRGU kick | M1 + simplefb fix | ❌ same, so the watchdog is not the cause |
| community minus `arch/arm64`/`init`/`fs` hacks | M1 | ✅ those hacks are not needed |
| **stage 1** | **M1, GPU rails decoupled** | **✅** |

Notes:
- Hung test boots do **not** reliably self-recover: the initramfs keeps
  servicing the watchdog. Each one cost a manual power-button hold.
- `pstore`/ramoops comes back empty after a reset, and `expdb` holds only
  MediaTek's RGU record ("AP Watchdog").
- The persistent journal is the best post-mortem channel *once root mounts*.
