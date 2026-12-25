# Architecture

## Boot chain

```
BROM ─▶ preloader ─▶ TF-A/LK (signed; builds DTB from signed lk_main_dtb + dtbo)
                         │  arm64 boot protocol, x0 = LK's FDT
                         ▼
                 boot_a / boot_b  ◀── the ONLY unauthenticated stage we control
                         │
        dc-1-pmos:          dtbswap stub ─▶ Linux Image + our DTB
        opensol (2026-11-21, installed):
                            U-Boot ─▶ EFI ─▶ systemd-boot (ESP = former `super`) ─▶ kernel EFI stub
                            (fallback: U-Boot ─▶ extlinux.conf on userdata ─▶ kernel EFI stub)
        target:             U-Boot ─▶ EFI ─▶ systemd-boot/GRUB ─▶ any distro
```

Facts established on hardware by dc-1-pmos. We rely on them and do not
re-verify them:

- The bootloader is unlockable with `fastboot flashing unlock`. LK keeps A/B
  slots, with slot metadata at byte 2048 of `misc`.
- `lk_main_dtb` and `dtbo` are signed (`sbc_en=1`), so LK's runtime DTB cannot
  be replaced. The DTB in `vendor_boot` never reaches Linux.
- `boot.img` is **not** authenticated, but it still needs a structurally
  valid AVB0 signature page and footer.
- `kexec` hangs on this SoC, so a Linux-based second stage is out.
- LK leaves the display PLL, DSI, and OVL running with a framebuffer in
  scanout. The kernel's cold display-init path has only been exercised
  through DPMS off/on cycles.

### U-Boot as the boot.img payload (installed since 2026-11-18)

dtbswap proves that a payload in the `boot` slot gets control with the MMU off
and LK's FDT in `x0`. That is exactly the entry state U-Boot expects as a
chain-loaded "prior stage" bootloader (`CONFIG_OF_HAS_PRIOR_STAGE`). U-Boot
there would give us:

1. **Distro-agnostic boot.** EFI boot with the DTB from `/boot/dtbs`, so
   Fedora, Debian, Arch, and postmarketOS all boot the same way, and kernel
   updates no longer need a boot-image rebuild.
2. **Boot menu and recovery** using the volume and power keys. Booting from
   microSD at all is already a large safety win.
3. **Clean kernel handoff.** U-Boot passes a `simple-framebuffer` node for
   LK's scanout, so the kernel needs none of the early-fbcon or `head.S` hacks
   the community tree carries today.

U-Boot needs these, roughly in order:

- An MT6789 board with DRAM size taken from the prior-stage FDT.
- A `simple-framebuffer` video driver for LK's scanout (the console), and the
  MT6789 UART if the test pads ever get found.
- `mtk-sd` for microSD. The driver is already in U-Boot; it needs an MT6789
  compatible and clocks left as LK set them.
- UFS. U-Boot has a UFS core; MediaTek host support needs checking.
- PMIC keys or GPIO keys for the menu.

State 2026-11-21 ([`uboot/README.md`](../uboot/README.md)): mainline U-Boot
(v2027.01-rc2 + 10 patches) is the installed boot path on slot b. Done from
the list above: the MT6789 board (DRAM from LK's FDT), the panel console,
UFS, microSD, PMIC and keypad keys with a boot menu, and EFI boot. **An EFI
system partition exists since 2026-11-21:** the Android `super` partition
(9 GiB, unused by Linux) reformatted FAT32 with its GPT entry untouched
(name and type stay; the S-CHIP's GPT is never edited). U-Boot starts
`/EFI/BOOT/BOOTAA64.EFI` from it (systemd-boot), which boots the kernel from
the ESP with its own initramfs, devicetree and command line; U-Boot falls
back to `extlinux.conf` on userdata. Not done: the UART, a generic distro
image. dtbswap remains dc-1-pmos's method (credit to them); our stub-based
images are kept for rollback.

## Kernel strategy

- **Base:** the latest mainline `-rc`, pinned in `scripts/versions.env`. No
  long-lived board branch. Work happens on topic branches, one per upstream
  series, that rebase onto each new `-rc1`.
- **Source material:** the community `jagar` branch is used as a reference for
  register values, sequences, and DT facts. Code is lifted only with its
  authors' sign-off, then rewritten to upstream standards.
- **Integration branch:** `opensol/next` merges every topic branch for
  hardware testing. It is rebuilt from scratch, never rebased by hand.
- **Rule for generic drivers:** no board names, no "LK handoff" state machines,
  no diagnostics left in. If hardware only works because LK left it running,
  the fix is a proper cold init (or a documented `simple-framebuffer`
  hand-over), not a quirk.

## Userspace and distro strategy

We do not build yet another distro. "The OS" is:

1. **postmarketOS, upstreamed.** That means `device-daylight-dc1` and the
   kernel package in upstream pmaports, with the kernel package converging on
   `linux-postmarketos-mediatek-mt6789` and then `linux-next`/stable. This
   happens together with dc-1-pmos, which already has the GNOME Mobile
   integration, installer, and A/B updater.
2. **Generic EFI distros** once U-Boot lands (M3). The proof point is an
   unmodified Fedora or Debian aarch64 image booting from microSD.
3. **Device-specific userspace goes to the matching upstream:**
   - UCM profile → alsa-ucm-conf
   - hwdb entries (keys, accelerometer mount matrix) → systemd
   - Frontlight warmth control → a small portable daemon or GNOME/KDE settings
     integration, not kernel policy
   - Wi-Fi/BT firmware → linux-firmware (MT7902 firmware is already there)

Display UX notes, specific to a 59/118 Hz (variable down to 6 Hz)
greyscale reflective LCD with no e-ink waveforms:
- A normal Wayland compositor works as-is.
- The kernel converts the picture to grey (series 28), since the panel has
  three subpixels per pixel but no colour filters.
- OVL planes only rotate 0/180°, so portrait-native UI avoids a GPU blit
  every frame.
