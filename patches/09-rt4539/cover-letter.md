Subject: [PATCH 0/4] backlight: Add Richtek RT4539 driver
To: Lee Jones, Daniel Thompson, Jingoo Han (backlight); Pavel Machek (leds binding); Rob Herring, Krzysztof Kozlowski, Conor Dooley (DT); Matthias Brugger, AngeloGioacchino Del Regno (MediaTek, DT patch)
Cc: Helge Deller; dri-devel, linux-leds, linux-fbdev, devicetree, linux-mediatek, linux-arm-kernel, linux-kernel lists
(re-run scripts/get_maintainer.pl on the final patches before sending)
Base: v7.4-rc2 (rebase onto the subsystem's current -next before sending)
Depends on: patches 1-3: nothing; DT patch 4: the MT6789 dtsi series and the MT6789 I2C controller nodes (Daylight DC-1 input series)

The Richtek RT4539 is an I2C-controlled boost LED driver with six sinks.
The Daylight DC-1 tablet (MT8781, an MT6789 variant) uses two of them for
its front lights, one with white and one with amber LEDs. The driver is
written from Richtek's public datasheet DS4539-01.

Each chip is one backlight device of type raw, 0-4095 (12-bit, linear),
with brightness from the I2C registers. The LED current comes from
led-max-microamp and the enabled sinks from led-sources. Power-up follows
the EN pin with a 20 ms wait (the stock firmware's delay; the datasheet
gives none); brightness 0 clears BL_EN and drops EN. The MTP register is
outside the regmap and never written. Colour mixing of the two chips is
left to userspace.

Patch 3 adds a MAINTAINERS entry naming Alex Pawlowski as maintainer of
the driver and its binding.

Patches:
  1. dt-bindings: leds: backlight: Add Richtek RT4539
  2. backlight: Add Richtek RT4539 driver
  3. MAINTAINERS: Add an entry for the Richtek RT4539 backlight driver
  4. arm64: dts: mediatek: mt8781-daylight-dc1: Add front lights

Testing: on the DC-1 frontlight-white and frontlight-amber register as
raw, 0-4095, linear, with 0 deferred. White at 400 was confirmed on by
eye, and the registers read back as programmed (0x02 = 0x62, 0x03 = 0x04,
0x04/0x05 = 0x0190, 0x07 = 0x01, 0x0b = 0x96 for BL_EN + FB1/FB2/FB4);
white off then 800 goes through a full EN power cycle without errors;
amber reads back the same values.

Open questions for reviewers: the stock firmware also programs the slope
(0x06), soft-start (0x08) and PFM (0x09) registers; this driver leaves
them at reset values, as they only shape transitions and light-load
efficiency. If named DT properties for them are wanted, they can be added.
Flicker or steps at low brightness have not been judged yet.

Tool use: this series was written with an AI coding assistant
(Anthropic's Claude, in Claude Code). It wrote most of the code and the
changelogs, from the vendor kernel and boot-firmware state (GPL sources
and register dumps), the community port where credited, and
measurements on the device; it also ran the builds, checkpatch,
dt_binding_check/dtbs_check and the on-device tests listed above.
[ALEX] I have reviewed every patch, understand it, and tested it as
described; I take responsibility for it.
