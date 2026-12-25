# Status

As of December 2026, kernel opensol121 (v7.4-rc2). What works is in the
[README](../README.md); every component is in [hardware.md](hardware.md).

## Known problems

- **USB-C power:** once, the port ended up repeating PD hard resets and stayed
  that way across a restart. Unbinding and rebinding the `mt6375-tcpc` driver
  fixed it. The cause is unknown.
- **Second charger:** in about one start in four (12 of 52) it doesn't answer
  on I²C while its driver sets it up. It then stays off, and the first charger
  works alone, so charging is slower. To start it by hand:
  `echo 7-0053 | sudo tee /sys/bus/i2c/drivers/rt9471/bind`.
- **Charging without a temperature reading:** charging stops outside 0–50 °C,
  but if the battery gauge can't be read at all, charging continues.
- **Night light:** the picture is converted to grey before the desktop's night
  light is applied, so with it on, fine vertical stripes can appear.
- **Light sensor:** reports raw counts, not lux, so automatic brightness will
  be wrong.
- **Wi-Fi after sleep** takes about 8 seconds to return: the card is powered
  off during sleep and set up again.
- **One harmless audio error** (`-16`, register `0xe40`) in the log at start.
- **The bootloader** sometimes restarts the tablet once by itself, on 5–9 % of
  restarts with any kernel. It looks like a longer start.
- `dc1-frontlight` and `dc1-audio`, services of dc-1-pmos, report failure on
  opensol. The hardware works without them.

## Not tested

- Any DC-1 other than the maintainer's.
- opensol on the current, Alpine-based dc-1-pmos.
- Bluetooth audio.
- The lid switch with a real cover.
- On opensol119 and later: powering a USB-C accessory, and charging from a
  USB-A wall charger. Both worked on earlier kernels.
- Charging in the cold, and whether the temperature limit holds during sleep.
- The video decoder's conformance suites after its last rework. Before it:
  H.264 129/135 and HEVC 142/147, see [video.md](video.md).

## Not supported

The DC-1 has no usable cameras, modem or GPS. The sensor
co-processor, the video encoder and the AI accelerator aren't used.

## Plans

- **Send the patches upstream**, in small series:
  [upstream-plan.md](upstream-plan.md). Fixes for existing drivers go first.
- **U-Boot standard boot** instead of the hand-written boot script, then the
  U-Boot board upstream.
- **A generic distribution image** that boots without dc-1-pmos.
- Light sensor calibration.
- Memory frequency scaling, to use less power while awake.
