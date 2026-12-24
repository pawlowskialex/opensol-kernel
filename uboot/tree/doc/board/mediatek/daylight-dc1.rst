.. SPDX-License-Identifier: GPL-2.0+

Daylight DC-1
=============

The Daylight DC-1 is a tablet with a black-and-white 1200x1600 display,
based on the MediaTek MT6789 (Helio G99, sold as MT8781): two Cortex-A76
and six Cortex-A55 cores, 8 GiB of RAM, UFS storage and a microSD slot.

How U-Boot runs
---------------

The DC-1's preloader and LK bootloader are signed and always run; LK
loads the kernel from the Android boot image of the active slot
(``boot_a`` or ``boot_b``). U-Boot takes the kernel's place in that boot
image:

- LK enters it like a Linux kernel: MMU off, at EL1, ``x0`` pointing to
  the devicetree LK built. ``u-boot.bin`` therefore carries the arm64
  Linux image header and is position independent.
- U-Boot takes the DRAM banks from LK's devicetree and relocates below
  4 GiB and below every reserved region of both devicetrees. No-map
  reserved memory (secure world, coprocessors) stays unmapped.
- Its control devicetree is the DC-1's Linux devicetree, built into
  U-Boot; LK's own devicetree is only read.
- The console is the panel: LK leaves the display running with its splash
  on the bottom overlay layer and the "orange state" warning on a layer
  above it. U-Boot switches the layers above the splash off and draws on
  the splash buffer as a simple-framebuffer, rotated by 180 degrees. The
  framebuffer node passed to Linux points at the same buffer.
- There is no serial console. Input is the volume and power keys.
- LK leaves its watchdog running; U-Boot keeps feeding it. A U-Boot that
  hangs is reset by the watchdog, and LK eventually falls back to the
  other slot.

Building
--------

.. code-block:: bash

   $ export CROSS_COMPILE=aarch64-linux-gnu-
   $ make daylight_dc1_defconfig
   $ make

Packing a boot image
--------------------

The kernel of the boot image is ``u-boot.bin``, gzip-compressed. LK of
the DC-1 does not verify the image of an unlocked device, but expects
the layout of a stock image: boot image header version 4, the AVB
signature page and the AVB footer at the end of the 64 MiB partition.
The simplest way to get that is to take the device's own boot image
and replace only the kernel (and the size fields that depend on it):

- kernel: ``gzip -9 -n u-boot.bin``;
- ramdisk, header command line, AVB signature page and footer: as in the
  stock image (U-Boot exports LK's command line and ramdisk to the
  environment as ``lk_bootargs``, ``lk_initrd_start`` and
  ``lk_initrd_size``; the default boot does not use them).

Flash the image to the inactive slot first, e.g.
``fastboot flash boot_b boot.img`` and ``fastboot set_active b``, so
that LK can fall back to the other slot.

The development option ``CONFIG_MT6789_LK_PAYLOAD_OFFSET`` makes U-Boot
look for a FIT image appended to itself at that offset inside the
kernel payload (``payload_addr``), e.g. a kernel and devicetree to boot
when nothing is found on storage.

Booting
-------

The default environment (``board/mediatek/mt6789/mt6789.env``):

1. scans UFS for the partition named ``userdata`` and an EFI system
   partition named ``super`` (the layout of the installation the board
   was brought up on: the Android GPT's ``super`` partition reformatted
   as FAT; adapt ``storage_report`` for other layouts);
2. runs ``/EFI/BOOT/BOOTAA64.EFI`` from the EFI system partition (e.g.
   systemd-boot) with ``bootefi``;
3. falls back to ``/boot/extlinux/extlinux.conf`` on ``userdata``
   (``sysboot``), then to the FIT appended to U-Boot;
4. resets after 30 s if nothing booted.

Standard boot (``bootflow scan``) is not used for UFS: it scans only the
first 30 partitions of a device, and only partition 1 when none is marked
bootable, while ``userdata`` is partition 57 of the Android GPT. The
microSD card is booted with standard boot (extlinux or EFI), from the boot
menu only, so that a card prepared for another device can't take over
the normal boot.

Boot menu
---------

Hold Volume Up once the DC-1 logo appears, until the menu shows. Volume
Up and Down move, Power selects. The entries boot normally, boot without
the EFI system partition, boot from the microSD card, boot the FIT in the
boot image, reboot or power off; after 30 s the first entry is booted.

Holding Power and Volume Up at power-on opens LK's own menu instead.

What works
----------

- display console and boot menu;
- power, home (Volume Up) and keypad keys;
- UFS (the default environment writes nothing to it; EFI variables are
  kept in RAM only);
- microSD;
- EFI boot (systemd-boot, Linux EFI stub with initrd), extlinux, booti
  and bootm;
- watchdog, reset and power off (PSCI).

Not supported: USB, Wi-Fi, the battery charger (it stays as LK set it
up), the display hardware beyond the framebuffer LK left running.
