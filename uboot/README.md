# U-Boot as the boot.img payload (M3)

LK (signed, always runs) loads the Android boot image's kernel. U-Boot takes
the kernel's place there, as the dtbswap stub does today
(`docs/architecture.md`, "Target: U-Boot as the boot.img payload").

```
LK ──(arm64 boot protocol: MMU off, x0 = LK's FDT, EL1)──▶ U-Boot @ 0x40000000
   └─ boot.img kernel slot = gzip( u-boot.bin | pad | FIT @ +4 MiB )
U-Boot ── /EFI/BOOT/BOOTAA64.EFI on the ESP (= systemd-boot) ──▶ kernel EFI stub + initramfs + dtb
       └─ fallbacks: extlinux.conf on userdata (UFS) ──▶ kernel EFI stub,
          then kernel+dtb from /boot/opensol with LK's initrd,
          then the FIT in the boot image, then reset after 30 s
```

## Current state (2026-11-24)

Installed on slot b since 2026-12-25: the U-Boot of the opensol121 release
(branch `opensol/dc1` 80bc28969, same source as uboot8 apart from the pin range
in 0011 and a newer control devicetree), written by `install/opensol-install`.
The ESP boot menu works with it. Before that:
`device-data/backups/boot_b-uboot8-opensol83.img`
(U-Boot `2027.01-rc2-00013-g2aefa94f6f9b`, sha256 24556367…, 2026-11-24,
the review fixes below), the default boot path through systemd-boot on the
ESP ("ESP" below); acceptance 10/10 with opensol117
(`out/trials/accept-uboot8-o117.tsv`) and opensol119 (`accept-uboot8-o119.tsv`, 2026-12-17). Previous: `boot_b-uboot7-opensol83.img`.
Owner test on uboot8 (2026-11-24 19:03): the Volume Up menu opens and
Volume Down (keypad, clock now enabled by the driver) moves in it. Not
checked by hand yet: microSD detection in U-Boot. Open: upstream
submission ("Patches for review"), a kernel install script for the
ESP + extlinux layout. The stages further below are in the order they were
done; the 2026-11-18 paragraph describes uboot6.

### Review fixes (2026-11-24, uboot8: built and QEMU-tested, not booted)

From the review of 2026-11-22 (blockers 10–12, "U-Boot" under
"Should fix"). Branch head `2aefa94f6f` (U-Boot
`2027.01-rc2-00013-g2aefa94f6f9b`), 13 commits; boot image
`/work/out/uboot/uboot8-opensol83/boot.img` (sha256 24556367…; same
template, header command line and opensol83 fallback FIT as uboot7).
uboot7's build outputs are kept in `/work/out/uboot/prev-uboot7/`.

- **Series order (blocker 10):** generic fixes and drivers first, then the
  SoC, clk, pinctrl and the board; the NOT FOR UPSTREAM devicetree commit
  is last, and `uboot/patches/` is the series without it (01/12–12/12).
  Every commit builds ("Patches for review").
- **Environment (blocker 11):** `mtk_cmdq_mailbox.jagar_mt6789_probe_stage=4`
  removed from `bootargs_extra` (a dc-1-pmos downstream parameter, a no-op
  on opensol; it only reached the `boot_ufs`/`boot_payload` fallbacks);
  comments say sysboot/bootefi where they said "standard boot"; the ESP
  lookup is marked as this install's. Why the environment is hand-written
  and what an upstream one looks like: "Environment and standard boot"
  below. The boot flow is otherwise unchanged.
- **UFS PHY (blocker 12):** the `-u-boot.dtsi` no longer deletes `phys`
  from `&ufshci`; `CONFIG_PHY_MTK_UFS=y`. U-Boot powers the M-PHY on (its
  clocks "unipro"/"mp", then the release of the forced power/isolation
  bits) as Linux's `phy-mtk-ufs` does at probe. The old comment ("Linux
  leaves it alone too, its ufsphy node is disabled") was wrong: the DC-1 DT
  enables `&ufsphy` and Linux uses it. **Needs a boot test with an
  acceptance run** (if UFS fails, the boot falls back to the FIT in the
  boot image).
- **reset-mediatek set/clear mode:** the clock driver's private
  infracfg_ao reset driver is gone; `reset: mediatek: support set/clear
  reset registers` adds Linux's `MTK_RST_SET_CLR` scheme
  (`mediatek_reset_bind_set_clr()`: bank offsets + index map), and
  clk-mt6789 binds it (`CONFIG_RESET_MEDIATEK`, `CONFIG_SYSCON`). Same
  registers and bits as before (set at 0x120/0x130/0x140/0x150, clear 4
  bytes above), now written through the syscon regmap.
- **OF_BOARD → OF_BOARD_FIXUP:** the board patches the built-in DT in
  `board_fix_fdt()` instead of `board_fdt_blob_setup()` returning -EEXIST
  ("Patches for review"). The QEMU hand-over is identical to uboot7's
  apart from `u-boot,version` and the removed jagar flag; the console
  picture is byte-identical.
- **SoC/board code:** OVL engines found by compatible
  (`mediatek,mt6789-disp-ovl-2l`, `mediatek,mt6789-disp-ovl`) instead of
  hard-coded bases; more than 48 reserved regions is logged instead of
  silently dropped; `MT6789_DRAM_BASE/_MAX/_MMIO_SIZE` are the
  `CONFIG_MTK_MEM_MAP_*` values; the `ifneq (TARGET_MT6789)` Makefile case
  is the new hidden `MTK_MEM_MAP_FROM_DT`; `mt6789_lk_fdt()` is declared in
  `asm/arch-mediatek/mt6789.h`; `include/configs/mt6789.h` moved to the SoC
  patch.
- **Patches:** pxe gets `Fixes: 841abbc6d561` and compares the initrd and
  kernel labels instead of pointers; the UFS reset patch gets
  `Fixes: 6cca3db2bd91`; the regulator patch holds `vin-supply` only from
  the first enable to the last disable (it was enabled on every enable
  and never released); the a8r8g8b8 patch also covers the TrueType console
  (dark text was ANDed into the background, alpha 0) and is motivated by
  the format; keys split into PMIC keys and keypad; the keypad enables its
  "kpd" clock, honours `debounce-delay-ms` and rejects double-key mode;
  mtk-pwrap reports a PMIC function that fails to bind.
- **Behaviour change to check on the device:** the microSD I/O regulator's
  supply (`vsim2`) is now switched off when U-Boot powers the card off
  (the power cycle during card init) and on again with it; before, it
  stayed on once enabled.
- `doc/board/mediatek/daylight-dc1.rst` (in the board patch).
- `qemu-smoke.sh` now waits up to 60 s for the hand-over: in QEMU the
  PMIC keys can't be read, and U-Boot's `button` command returns success
  on a read error (`cmd/button.c`: `return !ret`), so `menu_check` opens
  the menu and the default entry boots after 30 s. uboot7 did the same;
  on the DC-1 a failing PMIC read would too (menu for 30 s, then the
  normal boot).

### ESP (2026-11-21, owner's go)

- The former Android `super` partition (UFS user LUN, `/dev/sdc56`,
  GPT entry 56, LBA 241664–2600959 at 4 KiB, 9 GiB) is now FAT32
  `OPENSOL-ESP` (UUID F7F7-EA2A, `mkfs.fat -F 32`, 4 KiB logical sectors as
  the LUN has). **The GPT was not touched:** the entry is still named
  `super` with type `EBD0A0A2-B9E5-4433-87C0-68B6B72699C7` (basic data),
  so systemd's `bootctl` needs `SYSTEMD_RELAX_ESP_CHECKS=1`; U-Boot finds
  FAT by content. Linux mounts it at `/efi` (`/etc/fstab`: `UUID=F7F7-EA2A
  /efi vfat defaults,nofail,umask=0077,x-systemd.device-timeout=10s`;
  previous fstab `/etc/fstab.before-esp`). Content: systemd-boot
  (`EFI/BOOT/BOOTAA64.EFI`, `EFI/systemd/`), `loader/`, one directory per
  kernel (`opensol119/`, `opensol117/` since 2026-12-17), `README.txt`.
- **Backup of the Android image** (stock system/vendor dynamic partitions,
  liblp "gDla" geometry at 4 KiB): `device-data/backups/
  super-sdc56-used.img.zst` (2.56 GB, zstd -19 --long=27; the only copy
  since 2026-11-20): the 9 GiB partition with the liblp metadata (first
  1 MiB) and every logical partition's extents byte for byte, the
  unallocated 4.7 GiB zeroed (it held leftovers of earlier updates; no
  partition and no dm-verity hashtree covers it). Verified range by range
  against the full raw image (raw sha256 `0453571d…`, taken with `dd` on
  2026-11-21; the full gzip copies on the Mac and in `/var/backup/` were
  deleted after the check). sha256 of the decompressed compact image
  `f71e83b851a2d2823af33e7ad08b274b92c51f865c2993cba539ee2f1c677032`
  (`super-sdc56-used.sha256`). Contents per the metadata (v10.2, 4 KiB
  blocks, 3 slots): `system_a` 3071 MiB, `product_a` 818 MiB, `vendor_a`
  589 MiB, `vendor_dlkm_a` 23 MiB, `odm_dlkm_a` 0.3 MiB, `system_b` 24 MiB
  (update leftover), all ext4 (stock Daylight Android). Nothing on the DC-1 used it
  (not mounted, no device-mapper, no references in dc-1-pmos or the
  initramfs; LK doesn't read it). **Undo:** `sudo umount /efi`, restore
  `/etc/fstab.before-esp`, `zstd -dc --long=27 super-sdc56-used.img.zst
  | sudo dd of=/dev/disk/by-partlabel/super bs=4M conv=fsync` (zstd from
  the Mac over SSH, or copy the file over first; the tablet has no zstd),
  then check the sha256 of the partition against `super-sdc56-used.sha256`.
- First boot afterwards (opensol113): unchanged (extlinux on userdata,
  EFI stub, TE 472, 14 thermal zones), `/efi` mounted.
- **systemd-boot (2026-11-21, owner: "systemd-boot is fine"):** `apk add
  systemd-boot` (262.2) on the tablet; `/efi/EFI/BOOT/BOOTAA64.EFI` and
  `/efi/EFI/systemd/systemd-bootaa64.efi` (sha256 8589a829…);
  `/efi/loader/loader.conf` (`default opensol119.conf` since 2026-12-17, `timeout 3`,
  `editor no`); entries `opensol119.conf` and `opensol117.conf` (previous)
  with `linux`/`initrd`/`devicetree` from `/efi/<name>/` (systemd-boot only
  reads the ESP) and the extlinux command line. Keys in its menu: U-Boot's
  button-kbd (Volume Up/Down, Power = Enter). Side effect: postmarketOS's
  `boot-deploy` hook now also writes a systemd-boot + `pmos.conf` entry to
  `/boot/EFI`, `/boot/loader` on userdata; nothing reads those.
- **U-Boot environment** (board patch, 0011 then, 0012 since uboot8):
  `storage_report` also finds `esp` (`part number scsi N super`) and
  lists `/EFI/BOOT`; new `boot_esp`
  loads the kernel DTB from userdata, then `BOOTAA64.EFI` from the ESP, and
  runs `bootefi ${kernel_addr_r} ${esp_fdt}`; `boot_auto` runs it before
  `boot_extlinux`; boot menu entry 1 "Boot without the ESP (extlinux on
  userdata)". **Lesson:** `bootefi addr:size` clears the recorded load
  (`efi_clear_bootdev()`), the image then has no device path ("Booting
  <NULL>") and systemd-boot exits ("invoking systemd-boot directly as UEFI
  network boot NBP is not supported", r = 3); without the size, bootefi
  uses the last `load`'s path, so the loader must be loaded last. Both
  failed attempts fell through to extlinux as designed.
- **Installed on slot b 2026-11-21:** `device-data/backups/
  boot_b-uboot7-opensol83.img` (sha256 0fe5d6b3…, U-Boot
  `2027.01-rc2-00011-gbf64da101bca`; only the environment differs from
  uboot6; same opensol83 control DT and fallback FIT). Linux sees
  `initrd=\opensol113\initramfs.lz4 …` in `/proc/cmdline`, systemd-boot's
  `LoaderFirmwareInfo` "Das U-Boot", U-Boot's DT fixups (log, live
  framebuffer) arrive through EFI_DT_FIXUP. FAT with 4 KiB sectors on UFS
  reads fine. Acceptance 10/10 (`out/trials/accept-uboot7-sdboot.tsv`:
  all `sd-boot`, TE 470–474, 14 zones, one 0x800 cold reset as usual).

State 2026-11-18 (uboot6, `device-data/backups/boot_b-uboot6-opensol83.img`,
replaced by uboot7 on 2026-11-21). Works on the DC-1: a visible, upright panel console (owner
confirmed), UFS, microSD, EFI boot from `extlinux.conf`, keys and the boot
menu (Volume Up after the logo; tested), watchdog, boot log in Linux's
devicetree. Only generic boot methods (extlinux, EFI); removable media
boot only from the menu.

## Stage 1 (2026-11-17): the stub's handover

**Stage 1 booted the DC-1 on the first try.** The goal of stage 1 is
the same handover as the `-sw-clk` stub, done by U-Boot:

- entered like a kernel (Linux image header, position independent);
- DRAM layout from LK's FDT; relocates below 4 GiB and below every
  reserved region of both trees (lands just under `dfdmcu` at 0xfe000000);
- memory map without the no-map reserved regions (as Linux), except the one
  holding LK's FDT;
- console on the panel: simple-framebuffer on LK's splash buffer, pointed at
  the buffer display overlay 0 really scans out (the stub's logic), black on
  white, 16×32 font; no serial, no input (`stdin=nulldev`);
- LK's command line (minus `swiotlb=noforce`) + `bootargs_extra` (the stub's
  flags), LK's ramdisk (vendor_boot + boot ramdisks + bootconfig) passed in
  place;
- boots the FIT appended to itself: kernel (gzip, sha256) at 0x44000000
  where the stub puts it, the DC-1 dtb; `ft_board_setup` points the
  framebuffer node at the live buffer.

The devicetree Linux receives differs from the stub's only in
`u-boot,version`, `u-boot,bootconf` and a `/memreserve/` for the initrd
(Linux still frees it). SMBIOS generation is off (U-Boot would point
`/chosen/smbios3-entrypoint` into its own, unreserved memory).

No watchdog driver: LK leaves TOPRGU armed (31 s; Linux's mtk-wdt finds it
running at 1.28 s), so a U-Boot hang, or U-Boot stopping at its prompt,
ends in a watchdog reset and LK's slot fallback.

(Stage 1 had no storage, keys, EFI or watchdog driver; all added below.
Still open: splitting the DC-1 bits (env extras) from the SoC.)

## Stage 7: a visible console (2026-11-18)

Until this stage nobody had seen U-Boot's console: the panel kept showing
LK's logo. The owner's description gave it away: LK shows the DC-1 logo,
then the "not verified" (orange state) warning **on another layer**.

- **LK's layers:** OVL0_2L layer 0 = the logo (`0xfe8c1000`, pitch 4864),
  cascaded into OVL0, whose only enabled layer (1) = the warning
  (`0xff02d000`, pitch 4800, `SRC_CON` 0x2), blended per pixel. The
  live-buffer detection (ours and the stub's) picks OVL0's enabled layer,
  i.e. the warning layer, on top.
- **U-Boot drew transparent pixels:** simplefb treated `a8r8g8b8` as
  `x8r8g8b8` and wrote alpha 0, so its clear made the warning layer vanish
  (only the logo stayed) and all text was invisible. Linux's simpledrm
  converts to ARGB with alpha 0xff, which is why the stub era showed the
  kernel log over both layers. Fix: `video: draw opaque pixels on
  a8r8g8b8 framebuffers` (new `VIDEO_A8R8G8B8`, console colours and BMP
  pixels with alpha 0xff).
- **Upside down:** the panel is mounted rotated; `rot = <2>` on the
  framebuffer node in `mt8781-daylight-dc1-u-boot.dtsi` (U-Boot only) +
  `CONFIG_CONSOLE_ROTATION`. Owner: readable, black on white, covers both
  LK layers.
- **Root layer (owner's choice, 2026-11-18):** U-Boot draws where LK's
  logo is and switches the overlay off. `find_live_fb()` walks the layers
  bottom to top (OVL0_2L 0–1, then OVL0 0–3), takes the lowest enabled
  layer of the panel's geometry inside the splash reservation, and clears
  the enable bits (`SRC_CON`, layer enables only, never the engine) of
  every enabled layer above it. The boot log says what it did:
  "Display: OVL0_2L layer 0 at 0xfe8c1000 (pitch 4864); layers switched
  off: OVL0_2L 0x0, OVL0 0x2". Linux's simpledrm gets the same buffer
  (`fe8c1000.framebuffer`). Without a match (e.g. QEMU) nothing is written.
  (A first version drew opaquely on the warning layer instead; I had taken
  the owner's "yes" for that option.) The opaque `a8r8g8b8` fix stays: the
  root layer's blend mode is unknown, the community console also writes
  alpha 0xff there, and it is the correct handling of the format.
- U-Boot's built-in logo is off (`# CONFIG_VIDEO_LOGO is not set`): it was
  drawn unrotated, i.e. upside down.
- A misleading observation on the way: OVL0's interrupt status showed no
  frame-done bits within 0.2 s after clearing, although the layer is
  scanned out; that register is no liveness test here.
- Debugging aids used: `EXTRA_CONFIG=CONFIG_CMD_CACHE=y`, a temporary
  `dbg_display` script (bdinfo, `md` of OVL0, cache on/off markers).
- Installed as `boot_b-uboot6-opensol83.img` (2026-11-18; owner: text and
  orientation fine, no artifacts; acceptance 3/3, all `efi`, one 0x800 cold
  reboot as usual: `out/trials/accept-uboot6-opensol83.tsv`); the top-layer version before it was
  `boot_b-uboot5-opensol83.img` (acceptance 3/3). One test run
  lost its last slot-b try to the boot chain's no-handover reset (LK log:
  cold path, retry already 0; `docs/tracing.md` "mode A") and came up on
  slot a: not a U-Boot failure.

## Stage 6: keys and boot menu (2026-11-18; menu tested)

- `button-mtk-pmic.c` (power and home keys of MT6358-family PMICs via the
  PMIC wrapper, Linux's mtk-pmic-keys registers: TOPSTATUS 0x28, bit 1
  power, bit 3 home, 0 = pressed) and `button-mtk-keypad.c` (MT6779-style
  keypad: key = row × 9 + col, MEM 0x4 + key / 16 × 4, bit key % 16, 0 =
  pressed; debounce 16 ms, row/column select as Linux). mtk-pwrap now
  binds the PMIC's other functions (keys) by compatible.
- DC-1 keys: Volume Up (PMIC home), Power (PMIC), Volume Down, Key 0,1
  and Key 1,1 (keypad; PROG1/PROG2 in Linux). Remapped to Up, Enter, Down
  (`BUTTON_REMAP_PHONE_KEYS`); `stdin=button-kbd`. The lid switch
  (gpio-keys, SW_LID = code 0) is found but ignored by the keyboard.
- **Menu:** `menu_check` runs after `storage_report`: if Volume Up is held,
  `bootmenu 30` (Boot opensol / Boot the kernel in the boot image / Reboot
  / Power off; default after 30 s). `bootdelay=-2`: no key poll at the
  autoboot prompt (a held key there would stop at an unusable console).
- **How to open it:** reboot (or power on normally), then hold Volume Up
  once the DC-1 logo is up, until the white U-Boot menu appears. Power +
  Volume Up *at power-on* opens LK's own bootloader menu instead.
- Trial `uboot-s7`: all five keys and the lid found, all "off"; installed
  as `boot_b-uboot2-opensol83.img`, acceptance 5/5 (`accept-uboot2-
  opensol83.tsv`, all `efi`). **Menu test (2026-11-18):** holding Volume
  Up paused the boot, Power resumed it; U-Boot's log: "Volume Up on",
  "U-Boot Boot Menu", "1. Boot opensol" selected. The menu was invisible
  then (stage 7) and is visible since. **Owner test (2026-11-20):** the
  visible menu works on the installed U-Boot (`boot_b-uboot6-opensol83.img`).

## Stage 5: microSD (2026-11-18, works)

Built: `pinctrl-mt6789.c` (generated by `gen-pinctrl-mt6789.py` from the
kernel's series 03 tables: 188 GPIOs, 13 field tables, I/O type from
Linux's pull type; virtual EINT pins and DRV_ADV left out), MMC (`mtk-sd`
via the `mt8183-mmc` fallback, MSDC0), PMIC wrapper + MT6358 regulators
(vmch, vsim2), GPIO regulator (vqmmc, GPIO157). MSDC1 (the MT7902 SDIO
card) is disabled for U-Boot. The pin controller's own default state
(speaker amp enables GPIO158/159 low) is applied when it probes, as in
Linux.

- **Card detect carries no information:** GPIO7 (active low, pull-up on)
  reads low with and without a card, in Linux and in U-Boot (the stock DT
  has the same setting). So both try the slot on every boot: an empty slot
  costs U-Boot four "Card did not respond" timeouts (CMD timeouts); Linux
  logs CMD8/CMD55 errors and noticed a card inserted at run time only
  through the edge on the pin.
- **The card did not answer in U-Boot** (CMD8/CMD55 `-EIO`, `MMC_TRACE`
  build) while Linux used it: the microSD I/O regulator (`sdcard-io`,
  `regulator-gpio` on GPIO157, 3.0 V) is fed by `vsim2` (1.8 V, PMIC), which
  Linux enables as its `vin-supply` and U-Boot ignored; LK leaves it off.
  Fix: `power: regulator: common: enable the input supply` (fixed and GPIO
  regulators enable `vin-supply` first; until uboot8 it was never disabled
  again, since uboot8 it is released with the regulator's last disable).
  After that: SD 3.0, SC16G 14.8 GiB, 4-bit, 25 MHz, GPT and FAT read.
- **A stray card must not take over the boot.** The card the owner had
  was an Armbian image for an RK35xx board (`/boot/boot.scr`, a Rockchip
  kernel); the earlier builds would have run its boot script through the
  standard-boot scan (partition 1 is scanned), and with slot b marked
  successful LK would not have fallen back. Now `bootmeths=extlinux efi`
  (no board scripts, no EFI boot-manager entries) and the normal boot does
  not scan removable media; microSD is the boot-menu entry "Boot from
  microSD (EFI or extlinux)".
- **Device change:** the owner's card was reformatted (2026-11-18, owner's
  request): GPT, one FAT32 EFI system partition "OPENSOL-SD", file
  `OPENSOL.TXT`.
- `uboot-build.sh` takes `EXTRA_CONFIG="CONFIG_...=y ..."` for debug builds
  (e.g. `CONFIG_MMC_TRACE=y`).

## Installed (2026-11-18)

Slot b runs U-Boot since 2026-11-18 (owner's OK):
`device-data/backups/boot_b-uboot-opensol83.img` via `reinstall-slot-b.sh`,
then `accept-trials.sh 7.4.0-rc2-opensol83+ 10`: 10/10, every boot through
EFI (`path` column), TE 234–237, `wdt_status` 0x2 except one 0x800 cold
reboot (the boot-chain variant also seen with the stub, `docs/tracing.md`).
Rollback: `reinstall-slot-b.sh device-data/backups/boot_b-opensol83.img
7.4.0-rc2-opensol83+` (stub). Test boots still work as before
(`boot-trials.sh ... --image`), but afterwards reinstall the U-Boot image.

## Stage 4: EFI boot via extlinux, no LK in the kernel path (2026-11-18, works)

Trial `uboot-s5c` (opensol83): U-Boot finds `/boot/extlinux/extlinux.conf`
on userdata (`sysboot`), loads kernel, initramfs and DTB from
`/boot/opensol/`, and starts the kernel **through its EFI stub** ("EFI
v2.11 by Das U-Boot", runtime services remapped, `/sys/firmware/efi` and
efivars present). Command line and initramfs come only from
`extlinux.conf` (`uboot/extlinux.conf` in this repo); nothing from LK's
command line, bootconfig or vendor ramdisk. Errors/warnings identical to
the stub boot of the same kernel; Wi-Fi, USB, panel (simpledrm on the live
buffer, TE 236) fine.

- **initramfs:** the dc-1-pmos system initramfs (the boot image's 5 MB LZ4
  ramdisk). It finds root by `PARTNAME=userdata` + label `jagar-root` and
  reads neither the command line nor bootconfig
  (`installer/src/system/boot.sh`, `partlib.sh` in dc-1-pmos). LK's
  vendor_boot ramdisk (Android recovery binaries, vendor modules, fstabs,
  58 MB unpacked) is not needed: ~22 MB more RAM free.
- **Command line** (in `extlinux.conf`): console, log buffer, ramoops in
  debug-met, `pd_ignore_unused regulator_ignore_unused cma=256M@0-4G`.
- **Why `sysboot` and not `bootflow scan`:** bootstd scans at most 30
  partitions per device and, with none marked bootable, only partition 1;
  userdata is 57 in the Android GPT, which we don't touch. `bootflow scan`
  still runs first, for removable media later.
- **U-Boot fix:** `boot: pxe: pass the initrd to EFI kernels`. With an EFI
  (PE) kernel, extlinux called `efi_binary_run()` without the initrd it
  had loaded; Linux then panicked "Unable to mount root fs"
  (`uboot-s5`, watchdog → LK fell back to slot a, as designed).
- **SMBIOS off** (`# CONFIG_SMBIOS is not set`): with SMBIOS support but no
  table, EFI init failed ("Cannot initialize UEFI sub-system"); a
  generated table would also land in `/chosen/smbios3-entrypoint` on the
  booti path, pointing at unreserved memory.
- **Kernel:** `CONFIG_EFI=y` (`EFI_STUB`) since opensol83; the stub boot
  still works ("UEFI not found").
- **Device changes:** `/boot/extlinux/extlinux.conf`, `/boot/opensol/`
  (opensol83 `Image` + dtb, `initramfs.lz4`). Undo: `sudo rm -r
  /boot/extlinux /boot/opensol`.
- Boot order now: `storage_report`, `bootflow scan -lb`, `boot_extlinux`,
  `boot_ufs` (kernel+dtb from /boot/opensol, LK's initrd/cmdline),
  `boot_payload` (FIT in the boot image), `boot_failed` (reset in 30 s).

## Stage 3: kernel from UFS (2026-11-18, works on the DC-1)

`boot_ufs` loads `/boot/opensol/Image` and `mt8781-daylight-dc1.dtb` from
the userdata partition (found by `storage_report`) and `booti`s them with
LK's initrd and command line; the appended FIT stays as the fallback.
Trial `uboot-s3`: "27629576 bytes read in 28 ms (941.1 MiB/s)", opensol82
up, TE 232. A new kernel is now a file copy (below), not a boot image.

**Device change:** `/boot/opensol/{Image,mt8781-daylight-dc1.dtb}` on the
tablet's root (opensol82, sha256 aadd68b3… / 2e13b08e…). Only U-Boot reads
them; the stub-booted install ignores them. Undo: `sudo rm -r
/boot/opensol`. Update: copy a kernel's `Image` and dtb there and
`sync`/reboot cleanly (U-Boot's ext4 reader does not replay the journal;
a clean shutdown checkpoints it). Its modules must be in `/lib/modules`.

### Stage 2 on the DC-1 (2026-11-18)

- `uboot-s2`: `Controller enable failed`. U-Boot's ufs-mediatek looked up
  the HCI/UniPro/crypto resets but never pulsed them; Linux does before
  every HCE enable. Linux still booted fine after U-Boot's failed attempt.
- Fix: an infracfg_ao reset controller in `clk-mt6789.c` (since uboot8
  through reset-mediatek's set/clear mode) and the host reset in
  ufs-mediatek (patch `ufs: mediatek: reset the host controller
  before enabling it`). Offsets from the **stock DT's `ti,syscon-reset`
  table** (HCI 0x130/15, UniPro 0x140/7, crypto 0x150/21): our kernel's
  series 02 has UniPro and crypto one bank too high
  (`patches/02-mt6789-clk/README.md`).
- `uboot-s2b`: UFS up, HS-G3 ×2 lanes, LUNs 0–2 (SK hynix
  H9QT0G6CN6X146, 4 MB / 4 MB / 119.1 GB), `userdata` = scsi 2:57, `/boot`
  listed from ext4. 0 bootflows (no extlinux.conf/EFI anywhere yet).

## Stage 2: clocks, UFS, watchdog (built and QEMU-tested 2026-11-18)

- **`clk-mt6789.c`**, generated from the kernel's tables by
  `gen-clk-mt6789.py` (14 PLLs, 56 factors, 63 muxes, 62 infracfg_ao gates;
  audio dividers and the multimedia/camera blocks left out). Copyright of
  the tables: MediaTek and Arseniy Velikanov (series 02), credited in the
  file header and the commit (GPL; attribution, no permission needed).
- **UFS** (`ufs-mediatek`, matched by our `mt8183-ufshci` fallback). The
  U-Boot DT override (`mt8781-daylight-dc1-u-boot.dtsi`) dropped `phys`
  then, claiming Linux left the M-PHY alone; that was wrong (the DC-1 DT
  enables `&ufsphy`, Linux uses it), and since uboot8 (2026-11-24) U-Boot
  uses the PHY too (`PHY_MTK_UFS`). Resets: none in U-Boot then (the
  driver only logs that). **Read-only:** the UFS core writes the
  persistent `bRefClkFreq` attribute only if the node has a `ref_clk` clock
  (ours has none; never add one); otherwise only the volatile `fDeviceInit`
  flag, as Linux does. EFI variables are RAM-only (`EFI_VARIABLE_NO_STORE`)
  until there is an ESP, so nothing writes to UFS.
- **Watchdog** (`mtk_wdt`, via the `mt6589-wdt` fallback): started at
  ~16 s (the driver's cap) and fed while U-Boot runs. Because of that,
  `boot_failed` resets after 30 s instead of waiting at the prompt.
- **Boot log in the DT:** with `fdt_bootlog=1` (default for now) the
  console output goes into `/chosen/opensol,u-boot-log` of the tree passed
  to Linux (the tail that fits the FDT pad, minus 4 KiB for later fixups).
  Read it on the tablet with `tr -d '\0' <
  /sys/firmware/devicetree/base/chosen/opensol,u-boot-log`.
- **bootcmd:** `storage_report` (bootflow scan of everything, the userdata
  partition, `ls /boot`), then the payload as in stage 1, then `boot_failed`.
- QEMU: the UFS driver's SiP SMC needs EL3 or EL2 to be answered, so the
  smoke test now runs with `virtualization=on` (U-Boot at EL2 there, EL1 on
  the DC-1). UFS fails there (no hardware), U-Boot still boots the payload.
- Open: `Cannot initialize UEFI sub-system`: probably the missing SMBIOS
  table (turned off in stage 1 because bootm points
  `/chosen/smbios3-entrypoint` into unreserved memory); revisit for EFI.

## First boot on the DC-1 (2026-11-17)

`boot-trials.sh opensol82 1 --image /work/out/uboot/opensol82/boot.img
--tag uboot-s1`: **OK on the first try** (slot b, U-Boot
`2027.01-rc2-00003-g69fc4c596543`, kernel opensol82; `out/trials/uboot-s1*`).

- `u-boot,version` and `u-boot,bootconf = "dc1"` in `/chosen`;
- `/proc/cmdline` identical to the stub boot's (LK's line without
  `swiotlb=noforce`, plus the stub's flags);
- initrd 0x66f00000–0x68980944 as before, "Freeing initrd memory: 27136K";
  "Memory: 7734936K/8388608K available … 385564K reserved" identical to the
  stub boot (the `/memreserve/` costs nothing);
- the live-buffer readback worked: simpledrm came up on `ff02d000`
  (LK's buffer 1 that boot, pitch 4800), so U-Boot's console was on the
  visible buffer;
- panel live (TE 237 / 2 s), no IOMMU faults, uptime 20.7 s at the check;
- error/warning lines vs. the last stub boot of opensol82: that boot's
  LVTS probe failure is absent; new `rt9471 7-0053: Failed to init registers`
  (-ENXIO), which also happened on stub boots (opensol76, 77, 81-dbg5): a
  known intermittent, not U-Boot.

Slot b was put back to the installed opensol82 image afterwards
(`reinstall-slot-b.sh`).

## Layout

| path | what |
|---|---|
| `BASE` | U-Boot base tag (`v2027.01-rc2`) |
| `make-uboot.py` | generator: copies files from `tree/` onto a clean worktree, edits existing files, writes the defconfig, commits the 13 commits below |
| `gen-clk-mt6789.py`, `gen-pinctrl-mt6789.py` | convert the kernel's MT6789 clock and pin tables (series 02, 03) into U-Boot drivers |
| `tree/` | new files: `arch/arm/mach-mediatek/mt6789/` and `arch/arm/include/asm/arch-mediatek/mt6789.h` (SoC: DRAM, ram top, mem map), `board/mediatek/mt6789/` (live fb, LK env, payload, env file), `include/configs/mt6789.h`, `drivers/button/` (PMIC keys, keypad), `doc/board/mediatek/daylight-dc1.rst`, the `-u-boot.dtsi` |
| `daylight_dc1_defconfig` | the defconfig |
| `extlinux.conf` | reference copy of the tablet's `/boot/extlinux/extlinux.conf` |
| `payload.its` | development payload FIT (kernel + dtb) |
| `qemu-smoke.sh` | QEMU test of the real binary (below) |
| `patches/` | the exported series ("Patches for review") |

The branch `opensol/dc1` in `/work/u-boot` (worktree `/work/wt/uboot`) is
generated; never edit it by hand. Commits, in order:

1. `ufs: mediatek: reset the host controller before enabling it`
2. `boot: pxe: pass the initrd to EFI kernels`
3. `power: regulator: common: enable the input supply`
4. `video: draw opaque pixels on a8r8g8b8 framebuffers`
5. `power: pmic: mtk-pwrap: bind the PMIC's other functions`
6. `button: add MediaTek PMIC keys driver`
7. `button: add MediaTek keypad driver`
8. `reset: mediatek: support set/clear reset registers`
9. `arm: mediatek: add MT6789 chain-loaded by LK`
10. `clk: mediatek: add MT6789 clock driver` (generated; tables by MediaTek
    and Arseniy Velikanov, credited)
11. `pinctrl: mediatek: add MT6789 pin controller` (generated; MediaTek)
12. `board: mediatek: add MT6789 board, Daylight DC-1` (with the doc)
13. `NOT FOR UPSTREAM: arm: dts: add Daylight DC-1` (the kernel build's
    preprocessed DC-1 source and the MT6789 clock/reset binding headers;
    stands in for the dts/upstream sync and goes away with it)

## Build and test

```sh
# U-Boot. Control DT from a kernel build dir (default /work/build/opensol82),
# clock/pin tables and binding headers from a kernel source (default
# /work/wt/dts, which moves with the kernel integration; uboot8 used
# /work/tmp/uboot-ksrc = `git archive a035eda35` of drivers/clk/mediatek,
# drivers/pinctrl/mediatek and the two binding headers, which generates the
# same files as uboot7's source did)
docker run --rm -v opensol-work:/work -v "$PWD:/opensol:ro" opensol-env:latest \
    bash /opensol/scripts/in-container/uboot-build.sh /work/build/opensol83 /work/tmp/uboot-ksrc
# payload FIT + boot image for kernel <name> -> /work/out/uboot/<name>/boot.img
# (OUT_NAME=<dir> writes to /work/out/uboot/<dir>/ instead)
docker run --rm -e OUT_NAME=uboot8-opensol83 -v opensol-work:/work -v "$PWD:/opensol:ro" \
    opensol-env:latest bash /opensol/scripts/in-container/uboot-payload.sh opensol83
# QEMU smoke test (no device): out/uboot-qemu/{handover.dts,console.png,u-boot.log}
uboot/qemu-smoke.sh
# export the series (all but the NOT FOR UPSTREAM head) and checkpatch it
docker run --rm -v opensol-work:/work -v "$PWD:/opensol:ro" opensol-env:latest bash -c '
    cd /work/wt/uboot && rm -rf /work/out/uboot/patches &&
    git format-patch -q --no-signature -o /work/out/uboot/patches $(cat /opensol/uboot/BASE)..HEAD~1 &&
    ./scripts/checkpatch.pl --no-tree /work/out/uboot/patches/*.patch'
rm -f uboot/patches/*.patch && docker run --rm -v opensol-work:/work opensol-env:latest \
    tar -C /work/out/uboot/patches -cf - . | tar -C uboot/patches -xf -
# one test boot on slot b (from slot a, 2 tries, logs u-boot,version)
scripts/tools/boot-trials.sh opensol83 1 --image /work/out/uboot/uboot8-opensol83/boot.img
# afterwards, put the installed image back on slot b (docs/dev-loop.md)
scripts/tools/reinstall-slot-b.sh device-data/backups/boot_b-uboot8-opensol83.img 7.4.0-rc2-opensol119+
```

`bootimg.py uboot` packs the image (template `boot_a.img`, header command
line as `install-kernel.sh`); it refuses a U-Boot whose pre-relocation
footprint (image, .bss, early stack: the header's `image_size`, 0xe1d80)
reaches the payload offset.

**QEMU smoke test.** QEMU's `virt` has RAM at 0x40000000 and enters an
arm64 Image with x0 = an FDT, like LK. The script gives it LK's placements
(ramdisk at 0x66f00000, FDT behind the image; QEMU's default 0x48000000+
falls into the DC-1's reserved memory) and a 4 KiB test "kernel" that spins,
then reads x0 and dumps the handed-over FDT and the console framebuffer. Not
covered: the overlay readback (no OVL0 in QEMU: the DT's buffer 0 is used),
LK's real tree, EL1 under GenieZone, caches as LK leaves them. The stub
already reads `cntpct_el0` in the same context, so U-Boot's timer is fine.

## Findings while building it

- With this PIE build `gd->reloc_off` is relative to the *link* address
  (`CONFIG_TEXT_BASE`), not the load address; the board records the load
  address PC-relatively before relocation instead (QEMU loads at
  0x40200000, LK at 0x40000000).
- Anything written before relocation must live in `.data`: `.bss` overlaps
  the appended devicetree until relocation.
- `bd->bi_dram` is gone in this U-Boot; banks are `gd->dram[]`.
- The `framebuffer@ff799000` reserved-memory node is in our DC-1 DT, not
  added by U-Boot.

## Environment and standard boot

`tree/board/mediatek/mt6789/mt6789.env` boots with hand-written scripts
(`boot_esp`: `load` + `bootefi`; `boot_extlinux`: `sysboot`) instead of
standard boot (bootstd, `bootflow scan`), because bootstd can't reach
the partitions on the DC-1's UFS:

- `boot/bootdev-uclass.c` scans at most `MAX_PART_PER_BOOTDEV` = 30
  partitions per device (partitions 1–29);
- with `BOOTFLOWIF_ONLY_BOOTABLE` (the default scan) and no partition
  marked bootable in the GPT, it scans only partition 1;
- the Android GPT (left untouched) has `userdata` as partition 57 and this
  install's ESP (the reformatted `super`) as 56, on LUN 2, and nothing is
  marked bootable.

`storage_report` therefore does more than report: it finds the partitions
(`part number scsi N userdata` / `super`) and sets `udev` and `esp`, which
`boot_esp`, `boot_extlinux` and `boot_ufs` need. Dropping it without a
replacement would break every UFS boot. The ESP lookup by the name `super`
is a choice of this installation, not a property of the board.

An upstreamable environment would be:

- standard boot: `boot_targets=scsi` (microSD stays a menu entry, see
  stage 5), `bootmeths=efi extlinux`, `bootcmd=bootflow scan -lb`;
- a bootstd patch so that the scan reaches these partitions: a limit
  taken from the partition table instead of the fixed 30, and a rule for
  disks with no bootable flag other than "partition 1 only" (e.g. scan the
  EFI system partitions by type GUID, or every partition with a
  filesystem). Marking the ESP bootable in the GPT would not be enough
  on its own: partition 56 is still beyond the limit of 30;
- the ESP found by bootstd (its `efi` bootmeth loads `BOOTAA64.EFI` with
  the right device path), so no name lookup and no `udev`/`esp`; the
  devicetree from `fdtfile` (set at run time from the board, e.g.
  `mediatek/mt8781-daylight-dc1.dtb`) or from the loader;
- `BUTTON_CMD` (`button_cmd_0_name=Volume Up`, `button_cmd_0=bootmenu`)
  instead of `menu_check`, and `BOOT_RETRY` (as `qcom-phone.config`) so
  that a failed boot returns to the menu instead of `boot_failed`'s reset;
- no `boot_ufs`/`boot_payload`/`fdt_bootlog`/`lk_args` (development
  aids) and no command-line extras: those belong in the loader entries.

## Patches for review

`uboot/patches/` holds the series as exported from `opensol/dc1`: every
commit but the NOT FOR UPSTREAM devicetree head, numbered 01/12–12/12
(list under "Layout"). Each commit builds: 01–08 with
`mt8365_evk_defconfig` plus the drivers they touch (TrueType and
regulator objects also for sandbox; `ut dm power_regulator*` passes),
09–11 as objects with the DC-1 config, 12 as the full DC-1 build, both
with the DT commit cherry-picked (it stands in for the dts/upstream sync).

Sending plan (review "Blockers" 10):

- now, on their own: 01 (ufs, `Fixes:`), 02 (pxe, `Fixes:`), 03
  (regulator), 04 (video), 05+06+07 (pwrap and the keys), 08
  (reset-mediatek);
- after the MT6789 bindings and the DC-1 devicetree are in Linux and
  reach `dts/upstream` (`OF_UPSTREAM`, `CONFIG_DEFAULT_DEVICE_TREE=
  "mediatek/mt8781-daylight-dc1"`): 09–12. Before that, the environment
  needs the rework above, and the development aids
  (`MT6789_LK_PAYLOAD_OFFSET`, `fdt_bootlog`, `boot_ufs`, `boot_payload`)
  go or stay out of the defconfig.

checkpatch (`scripts/checkpatch.pl --no-tree`): only "Missing
Signed-off-by" (the owner signs; `docs/upstream-plan.md` "Process"),
"does MAINTAINERS need updating" for new files (they are listed in
`board/mediatek/mt6789/MAINTAINERS`, which comes with 12) and "use the
livetree API" in 09 and 12 (raw FDT access before relocation and to the
tree LK passed).

**OF_BOARD vs OF_BOARD_FIXUP** (review "Should fix"): done in uboot8.
`OF_BOARD` with `board_fdt_blob_setup()` returning -EEXIST kept the
built-in tree and patched it in place; `OF_BOARD_FIXUP` is the option
meant for that. The fixup moved from `fdtdec_setup()` to `fix_fdt()`
(after `dram_init()`, before `reloc_fdt()`); nothing before that reads the
framebuffer node (simplefb reads it at probe, after relocation).
