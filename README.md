# opensol

Mainline Linux for the [Daylight DC-1](https://daylightcomputer.com), the
10.5" black and white tablet (codename `jagar`, MediaTek MT8781 / Helio G99,
the same chip as the MT6789).

opensol is Linux v7.4-rc2 plus 187 patches, written to be sent upstream, and a
mainline U-Boot that makes the tablet boot like a PC. The goal is that an
unmodified kernel.org kernel and an ordinary distribution run on the DC-1.

> **Experimental.** opensol has run daily on one DC-1 since November 2026, and
> on no other. The DC-1 has **no general recovery path** if its boot chain is
> damaged. opensol only ever writes one of the two `boot` partitions and keeps
> a working system on the other, but you use it at your own risk.

## What works

| | |
|---|---|
| Display | cold start, 118 and 59 Hz, variable refresh down to 6 Hz, front lights (white and amber) |
| Graphics | Mali-G57 with panfrost |
| Input | touch, pen (pressure, tilt, eraser), buttons, accelerometer, light sensor (uncalibrated) |
| Video | hardware decoding of H.264, HEVC, VP9, VP8 and MPEG-2 up to 4096x2304, without vendor firmware |
| Audio | stereo speakers, microphones |
| Wireless | Wi-Fi; Bluetooth comes up, Bluetooth audio is untested |
| Storage | internal UFS, microSD |
| USB-C | device and host mode, PD charging at 12 V / 3 A, powering accessories |
| Battery | gauge, both chargers in parallel (23 to 100 % in about 3 hours), charging only between 0 and 50 °C |
| Power | 0.97 W with the screen on and the lights low, about 8 mW asleep (s2idle) |
| Boot | U-Boot with a boot menu, EFI, systemd-boot or `extlinux.conf` |

Known problems and what is still open: [docs/status.md](docs/status.md).

## Try it

You need a DC-1 with an unlocked bootloader that already runs
[dc-1-pmos](https://github.com/denysvitali/dc-1-pmos). opensol installs next to
it, on the other boot slot, and uses its root filesystem. If opensol doesn't
start, the tablet goes back to dc-1-pmos by itself.

- **Install:** [docs/install.md](docs/install.md), with a prebuilt
  [release](https://github.com/pawlowskialex/opensol-kernel/releases)
- **Build it yourself:** [docs/building.md](docs/building.md). In short, with
  Docker:

  ```sh
  scripts/opensol image && scripts/opensol workspace && scripts/opensol series
  scripts/opensol kernel opensol-test1
  scripts/opensol release opensol-test1    # out/opensol-dc1-opensol-test1.tar.gz
  ```

- **Just read the source:** the kernel is the branch
  [`opensol/v7.4`](https://github.com/pawlowskialex/dc-1-linux-kernel/tree/opensol/v7.4),
  U-Boot is
  [`opensol/dc1`](https://github.com/pawlowskialex/u-boot/tree/opensol/dc1).
  Both are generated from this repository.

## How it boots

```
LK (signed, unchangeable) → U-Boot (in the boot partition) → EFI → Linux
```

LK, MediaTek's bootloader, loads whatever is in the `boot` partition without
checking a signature. opensol puts mainline U-Boot there. U-Boot reads the
kernel from the root filesystem, so a kernel update is a file copy. More in
[docs/architecture.md](docs/architecture.md).

## What is in this repository

| | |
|---|---|
| [`patches/`](patches/README.md) | the kernel patches, one directory per upstream series; `patches/series` is the order |
| [`uboot/`](uboot/README.md) | U-Boot: patches, board files, environment |
| `install/` | the installer that runs on the tablet |
| `configs/dc1-display.config` | the kernel configuration |
| `userspace/` | the ALSA profile (UCM) for speakers and microphones |
| `scripts/` | building, testing on the tablet, measuring; see [docs/tools.md](docs/tools.md) |

**Documentation**

- [status](docs/status.md): known problems, untested parts, plans
- [hardware](docs/hardware.md): every component, its driver, its state
- [architecture](docs/architecture.md): boot chain, kernel and distribution strategy
- [building](docs/building.md), [testing on the tablet](docs/dev-loop.md),
  [tools](docs/tools.md), [lessons](docs/lessons.md)
- [upstream plan](docs/upstream-plan.md): the patch series and what each needs before sending

**Working notes.** These are lab journals in time order, with measurements,
wrong turns and corrections. They're long, but they hold most of what is known
about this hardware: [display](docs/display.md), [power, charging and
suspend](docs/power.md), [audio](docs/audio.md), [USB](docs/usb.md), [video
decoder](docs/video.md), [orientation](docs/orientation.md), [boot tracing](docs/tracing.md),
[sensor co-processor](docs/scp.md), and the dated [reports](reports/). In them,
"the owner" is the maintainer, and `opensolNN` is a numbered test kernel.

## Upstream

Nothing has been sent upstream yet. Most of the code and changelogs were
written with an AI coding assistant (Anthropic's Claude) and tested on the
tablet. The patches carry a `Signed-off-by`, but each one still gets a human
review before it is sent. Please don't submit them on the project's behalf.

## Credits

- [dc-1-pmos](https://github.com/denysvitali/dc-1-pmos) and its
  [kernel](https://github.com/denysvitali/dc-1-linux-kernel), by Denys Vitali
  and contributors, brought Linux to the DC-1 first. opensol builds on their
  reverse engineering, uses their method to boot, and installs next to their
  system. Patches that use their data say so.
- Arseniy Velikanov wrote the MT6789 clock drivers.

## Contributing

Reports from a second tablet are the most useful thing right now, good or bad:
open an issue with the opensol version, what you did, and `dmesg`. Remove
serial numbers and Wi-Fi names from logs first. Patches are welcome; see
[docs/building.md](docs/building.md#changing-a-patch) for how the kernel
patches are generated.

**Never** write `preloader`, `lk`, `dtbo`, `vendor_boot` or the UFS boot LUNs,
and don't propose changes that do.

## Licence

Tooling and documentation: MIT ([LICENSE](LICENSE)). Kernel patches: GPL-2.0.
U-Boot patches: GPL-2.0+. Files with an SPDX identifier follow it.
