Subject: [PATCH 0/4] iio: light: Add ELAN MN29005 ambient light sensor driver
To: Jonathan Cameron (iio); Rob Herring, Krzysztof Kozlowski, Conor Dooley (DT); Matthias Brugger, AngeloGioacchino Del Regno (MediaTek, DT patch)
Cc: David Lechner, Nuno Sá, Andy Shevchenko; linux-iio, devicetree, linux-mediatek, linux-arm-kernel, linux-kernel lists
(re-run scripts/get_maintainer.pl on the final patches before sending)
Base: v7.4-rc2 (rebase onto the subsystem's current -next before sending)
Depends on: patches 1-3: nothing; DT patch 4: the MT6789 dtsi series and the MT6789 I2C controller nodes (DC-1 input series)

The Daylight DC-1 tablet (MT8781, an MT6789 variant) has an MN29005
ambient light sensor behind the display. On the stock firmware the SCP
reads it; this adds a Linux IIO driver for it.

There is no public datasheet. The register layout, the "conversion done"
method and the three gain/integration presets come from MediaTek's GPL
driver for the part (in the OnePlus MT6893 vendor kernel); the driver was
written from that source. It is ALS only and one-shot: each read powers
the ALS up, waits for one conversion (with the low threshold above the
high one, every result sets exactly one comparator flag, which the driver
polls), reads status and data in one burst and powers it off again. The
range switches automatically between the three presets, at most three
conversions per read. The output is in_illuminance_raw in high-range
counts with no scale: the sensor sits behind the display and is
uncalibrated. Proximity is not supported.

Patch 3 adds a MAINTAINERS entry naming Alex Pawlowski as maintainer of
the driver and its binding.

Patches:
  1. dt-bindings: iio: light: Add ELAN MN29005
  2. iio: light: Add ELAN MN29005 ambient light sensor driver
  3. MAINTAINERS: Add an entry for the ELAN MN29005 light sensor driver
  4. arm64: dts: mediatek: mt8781-daylight-dc1: Add the ambient light sensor

Testing: W=1, checkpatch --strict, dt_binding_check and dtbs_check clean.
On the DC-1 the driver probes on I2C1 at 0x49. Indoor daylight reads
347000-456000 (22000-28000 counts in the middle range); reads take
10-13 ms and vary by < 1 %; the front lights at full brightness change
the reading by < 1 %. iio-sensor-proxy finds it and reads it only while a
client claims it, so idle power is unchanged. Range switching in the
dark and in bright light has not been exercised yet.

Open questions for reviewers: the vendor prefix. The vendor driver's
header guard is __ELAN_MN_SENSOR__, hence elan,mn29005; it has not been
confirmed from a package marking or datasheet. The supply is not
described (the part runs from a rail that is on anyway); which rail it is
remains open.

Tool use: this series was written with an AI coding assistant
(Anthropic's Claude, in Claude Code). It wrote most of the code and the
changelogs, from the vendor kernel and boot-firmware state (GPL sources
and register dumps), the community port where credited, and
measurements on the device; it also ran the builds, checkpatch,
dt_binding_check/dtbs_check and the on-device tests listed above.
[ALEX] I have reviewed every patch, understand it, and tested it as
described; I take responsibility for it.
