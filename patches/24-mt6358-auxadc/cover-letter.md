Subject: [PATCH 0/2] iio: adc: mt6359: Fix two MT6358 AUXADC readings
To: Jonathan Cameron (iio)
Cc: AngeloGioacchino Del Regno, Matthias Brugger; David Lechner, Nuno Sá, Andy Shevchenko; linux-iio, linux-mediatek, linux-arm-kernel, linux-kernel lists
(re-run scripts/get_maintainer.pl on the final patches before sending)
Base: v7.4-rc2 (rebase onto the subsystem's current -next before sending)
Depends on: nothing

Two fixes for mt6359-auxadc, found on the MT6366 (an MT6358 variant) of
the Daylight DC-1 tablet (MT8781, an MT6789 variant). Both are
independent fixes, carry a Fixes: tag for the commit that added the
driver, and are still present in mainline.

mt6358_read_imp() returned the data register including its ready bit 15,
while the regular read path masks to the channel width. And the MT6358
battery voltage channel used MT6359's 7/2 ratio: on MT6358 the masked
VBAT raw value equals BATADC's, which the driver already scales by 3/1 to
the correct voltage; 7/2 gives 5.07 V for a 4.35 V battery.

Patches:
  1. iio: adc: mt6359: Mask the ready bit in MT6357/MT6358 impedance readings
  2. iio: adc: mt6359: Fix the MT6358 battery voltage scale

Testing: on the DC-1, batt_v now reads raw 26399-26402 with scale 5400
(3 x 1800 mV), and bat_adc 26401 with the same scale, read back to back;
before, batt_v read 59164 (0x8000 | 26396) with scale 6300.

Tool use: this series was written with an AI coding assistant
(Anthropic's Claude, in Claude Code). It wrote most of the code and the
changelogs, from the vendor kernel and boot-firmware state (GPL sources
and register dumps), the community port where credited, and
measurements on the device; it also ran the builds, checkpatch,
dt_binding_check/dtbs_check and the on-device tests listed above.
[ALEX] I have reviewed every patch, understand it, and tested it as
described; I take responsibility for it.
