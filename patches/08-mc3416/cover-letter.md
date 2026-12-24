Subject: [PATCH 0/2] iio: accel: mc3230: Add MC3416 support
To: Jonathan Cameron (iio); Rob Herring, Krzysztof Kozlowski, Conor Dooley (DT)
Cc: David Lechner, Nuno Sá, Andy Shevchenko; linux-iio, devicetree, linux-kernel lists
(re-run scripts/get_maintainer.pl on the final patches before sending)
Base: v7.4-rc2 (rebase onto the subsystem's current -next before sending)
Depends on: nothing (the DT user is in the Daylight DC-1 input series)

The Daylight DC-1 tablet (MT8781, an MT6789 variant) has an mCube MC3416
accelerometer. This series adds it to the mc3230 driver: 16-bit
little-endian samples at 0x0d/0x0f/0x11, standby encoded as 0 rather than
3, and the range reset to +-2g.

Patch 1 moves mc3230 and mc3510c out of trivial-devices into their own
schema. The driver already reads mount-matrix, but a trivial device cannot
carry it, so a board describing the mounting failed dtbs_check.

Patches:
  1. dt-bindings: iio: accel: Add mCube MC3230 family
  2. iio: accel: mc3230: Add MC3416 support

Testing: on the DC-1 the part reads CHIP_ID 0xa0 and PRODUCT_CODE 0x26,
RANGE 0x00 (+-2g). At rest the Z axis reads -16428, about 1 g at 16384
LSB/g; the scale is 0.000598550 m/s^2 per LSB and in_mount_matrix is
exposed.

Open questions for reviewers: no public MC3416 datasheet was found, so the
product code (0x26 on this part) and the standby encoding come from the
device only. If anyone has the datasheet, a confirmation would help.

Tool use: this series was written with an AI coding assistant
(Anthropic's Claude, in Claude Code). It wrote most of the code and the
changelogs, from the vendor kernel and boot-firmware state (GPL sources
and register dumps), the community port where credited, and
measurements on the device; it also ran the builds, checkpatch,
dt_binding_check/dtbs_check and the on-device tests listed above.
[ALEX] I have reviewed every patch, understand it, and tested it as
described; I take responsibility for it.
