# Installing opensol on a DC-1

opensol installs next to [dc-1-pmos](https://github.com/denysvitali/dc-1-pmos).
The DC-1 has two boot slots, `boot_a` and `boot_b`. dc-1-pmos keeps its slot,
opensol goes to the other one, and both use the same root filesystem, so your
files and programs are the same in both.

## Before you start

**What has and hasn't been tested**
- The kernel runs daily on one DC-1, on the older, postmarketOS-based
  dc-1-pmos with GNOME.
- dc-1-pmos is now based on Alpine with Plasma Mobile. The installer was tested
  against that version's boot image and tools on simulated partitions. **Nobody
  has reported running opensol on it yet.**
- The U-Boot in the current source was tested in QEMU. An earlier build of it
  runs on the DC-1 every day; this one hasn't been started there yet.

**What can go wrong**
- opensol doesn't start: the bootloader tries twice, then returns to dc-1-pmos.
- opensol hangs while starting: hold the power button until the tablet turns
  off, then start it again. It then returns to dc-1-pmos, at the latest after
  the second try.
- The installer writes one `boot` partition, and changes the slot choice in
  `misc` with dc-1-pmos's own tool. It never writes the bootloader. Don't flash
  `preloader`, `lk`, `dtbo` or `vendor_boot` yourself: there is no general way
  to recover from a damaged boot chain.

**What you need**
- A DC-1 running dc-1-pmos, started normally at least once since its last
  update. Its [installation guide](https://github.com/denysvitali/dc-1-pmos/blob/main/docs/installation.md)
  covers unlocking the bootloader, **which erases the tablet**.
- A terminal on the tablet, or SSH.
- 200 MB free, and a charged battery.
- A backup of anything you can't lose.

## Install

On the tablet, with dc-1-pmos running:

1. Get `opensol-dc1-<version>.tar.gz` and its `.sha256` file. **There is no
   prebuilt release yet**: it follows once this guide has been run on a tablet
   from start to finish. Until then,
   [build them](https://github.com/pawlowskialex/opensol-kernel/blob/main/docs/building.md)
   and copy them to the tablet. Releases will appear
   [here](https://github.com/pawlowskialex/opensol-kernel/releases).
2. Check and unpack:

   ```sh
   sha256sum -c opensol-dc1-*.sha256
   tar xzf opensol-dc1-*.tar.gz
   cd opensol-dc1-*/
   ```
3. Look at what would happen. This changes nothing:

   ```sh
   sudo ./opensol-install check
   ```
4. Install, and restart:

   ```sh
   sudo ./opensol-install install
   sudo reboot
   ```

U-Boot shows text on the screen for a few seconds, then Linux starts.

## Keep it, or go back

opensol is on trial until you confirm it. Check that the screen, touch and
Wi-Fi work (`uname -r` shows `opensol`), then:

```sh
sudo ./opensol-install confirm
```

Without this, the tablet returns to dc-1-pmos after the second start.

**Switch to dc-1-pmos** (`a` is its slot, unless `check` showed `b`):

```sh
sudo dc1-slotctl prefer a && sudo reboot
```

**Switch back to opensol:** the same with the other slot.

**Update opensol:** switch to dc-1-pmos and install the new release there. The
new kernel is on trial again.

**Remove opensol:** switch to dc-1-pmos, then
`sudo ./opensol-install uninstall`. This restores the other boot slot from its
backup.

## Updates of dc-1-pmos

dc-1-pmos updates its kernel by writing the slot it isn't running from, which
is opensol's. The installer therefore:

- turns off dc-1-pmos's automatic updates (`/var/lib/dc1/no-auto-update`);
- keeps its slot updater from acting while opensol runs.

If you upgrade its kernel package while dc-1-pmos is running, opensol's slot is
overwritten. Install opensol again afterwards. Your files aren't affected.

## What the installer changes

| Where | What |
|---|---|
| the other `boot` partition | U-Boot, with a copy of the kernel as a last resort. The first content is saved in `/var/lib/opensol/` |
| `misc` | which slot starts, through `dc1-slotctl` |
| `/boot/opensol/`, `/boot/extlinux/` | kernel, devicetree, dc-1-pmos's initramfs, boot entry |
| `/lib/modules/<version>/` | modules |
| `/etc/udev/rules.d/91-opensol-input.rules` | touch orientation, only active on opensol |
| `/usr/share/alsa/ucm2/conf.d/mt6789-dc1/` | audio profile |
| `/etc/conf.d/dc1-boot-sync` (OpenRC) or drop-ins for `dc1-boot-sync`, `dc1-display-gate`, `dc1-orientation` (systemd) | see "Updates of dc-1-pmos"; two workarounds that opensol doesn't need |

## If something doesn't work

- **U-Boot's menu:** hold Volume Up while U-Boot starts. Volume Up and Down
  move, Power selects.
- **Black screen, but the tablet is on:** dc-1-pmos has a charging mode that
  starts when you plug a charger into a tablet that is off. Press Power briefly
  to continue to the desktop.
- **Logs:** `dmesg`, and after a failed start `/sys/fs/pstore/`.
- **Report it:** [open an issue](https://github.com/pawlowskialex/opensol-kernel/issues)
  with the version, the output of `./opensol-install check` and `dmesg`.
  Remove serial numbers and Wi-Fi names first.
