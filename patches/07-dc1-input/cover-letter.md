Subject: [PATCH 0/6] arm64: mediatek: Daylight DC-1 touchscreen, pen, lid switch and RTC
To: Dmitry Torokhov (input); Jiri Kosina, Benjamin Tissoires (HID); Matthias Brugger, AngeloGioacchino Del Regno (MediaTek); Rob Herring, Krzysztof Kozlowski, Conor Dooley (DT)
Cc: linux-input, devicetree, linux-mediatek, linux-arm-kernel, linux-kernel lists
(re-run scripts/get_maintainer.pl on the final patches before sending)
Base: v7.4-rc2 (rebase onto the subsystem's current -next before sending)
Depends on: patches 1-3: nothing; DT patches 4-6: the MT6789 bindings (I2C), clock and dtsi series; patch 5's accelerometer node uses the binding from the "iio: accel: mc3230: Add MC3416 support" series

This series enables the input devices of the Daylight DC-1 tablet (MT8781,
an MT6789 variant) with existing drivers. The MT6789 I2C controllers need
no driver change: they use the MT8188 fallback, whose register layout they
share.

The touchscreen is an ILI2910 (protocol 0x600, 10 contacts) that works
with the unmodified ilitek_ts_i2c protocol code, so it only needs a
compatible. The pen digitizer serves a valid HID descriptor (vendor
0x2d1f, product 0x0199) and is driven by i2c-hid-of and hid-generic; the
only binding gap is the reset GPIO and post-reset delay, which i2c-hid-of
already supports (patch 3). Both report in the glass frame, 180 degrees
from the panel's scanout, so the DT inverts both axes.

The lid switch is a plain gpio-keys SW_LID on GPIO1, and the board's
Seiko S-35390A RTC uses the existing rtc-s35390a driver; aliases keep the
PMIC RTC as rtc0. Its alarm output is left out, as it was seen stuck
asserted.

Patches:
  1. dt-bindings: input: touchscreen: trivial-touch: Add ILI2910
  2. Input: ilitek_ts_i2c - Add ILI2910 compatible
  3. dt-bindings: input: hid-over-i2c: Document the reset GPIO
  4. arm64: dts: mediatek: mt6789: Add I2C controllers
  5. arm64: dts: mediatek: mt8781-daylight-dc1: Add touchscreen, pen and accelerometer
  6. arm64: dts: mediatek: mt8781-daylight-dc1: Add the lid switch and board RTC

Testing: on the DC-1, ilitek_ts and the HID stylus probe with 0 deferred.
A 40 s capture while the screen was used showed touch positions across the
full range and 12 touch sequences with multitouch slots, and pen pressure
(up to 2444), hover distance, tilt X/Y, eraser and BTN_TOUCH; the barrel
button works through hid-generic. Touch and pen orientation were checked
under mutter with the panel rotated. The RTC reads the same time as the
PMIC RTC; with the cover open the lid pin reads 1 and SW_LID is 0.
Closing the cover has not been observed yet.

Tool use: this series was written with an AI coding assistant
(Anthropic's Claude, in Claude Code). It wrote most of the code and the
changelogs, from the vendor kernel and boot-firmware state (GPL sources
and register dumps), the community port where credited, and
measurements on the device; it also ran the builds, checkpatch,
dt_binding_check/dtbs_check and the on-device tests listed above.
[ALEX] I have reviewed every patch, understand it, and tested it as
described; I take responsibility for it.
