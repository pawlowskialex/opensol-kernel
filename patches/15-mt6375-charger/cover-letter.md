Subject: [PATCH 0/20] Add the MediaTek MT6375 sub-PMIC: charger, ADC, OTG boost and TCPC
To: Lee Jones (mfd); Sebastian Reichel (power/supply); Jonathan Cameron (iio); Liam Girdwood, Mark Brown (regulator); Heikki Krogerus, Greg Kroah-Hartman (usb/typec); Rob Herring, Krzysztof Kozlowski, Conor Dooley (DT); Matthias Brugger, AngeloGioacchino Del Regno (MediaTek)
Cc: ChiYuan Huang, Alina Yu (Richtek); Pali Rohár (bq27xxx); Qii Wang, Andi Shyti (i2c-mt65xx); linux-pm, linux-iio, linux-usb, linux-i2c, devicetree, linux-mediatek, linux-arm-kernel, linux-kernel lists
(re-run scripts/get_maintainer.pl on the final patches before sending)
Base: v7.4-rc2 (rebase onto the subsystem's current -next before sending)
Depends on: kernel patches: nothing; DT patches 18-20: the MT6789 dtsi series, the I2C controller nodes (DC-1 input series) and the DC-1 battery DT

The MediaTek MT6375 is a sub-PMIC with a switching charger, an ADC, a USB
OTG boost and a USB Type-C/PD port controller. The Daylight DC-1 tablet
(MT8781, an MT6789 variant) charges through it. It has the register
layout of the MT6370, so patches 2-3 make it a variant of the mt6370 MFD
driver (more banks, other interrupt registers, write-1-to-clear status).

The charger takes its battery limits from monitored-battery and its input
current from the supplying Type-C/PD power supply, else from BC1.2, else
500 mA. The OTG boost is its own cell without a compatible (inside the
charger it formed a probe cycle with the TCPC). The sub-PMIC forwards
only rising edges of the TCPC's alert, so an alert that stays asserted
stalls the port; patch 8 makes the TCPCI core program the hardware alert
mask with the alerts tcpci_irq() handles, which also helps the other
glue drivers that never write it. On the DC-1 the battery's thermistor
is not wired to the charger, so patch 14 stops charging while the
battery's temperature (from its gauge, found with the core iterator of
patch 5) is outside the monitored battery's operating range. Patches
12-13 and 15-16 let an RT9471 charge in parallel as a secondary charger
(half the current each, only on >= 9 V / 18 W PD, in fast charge, with
the battery inside its alert-celsius range).

Independent fixes that can be picked up on their own: 10 (bq27xxx: don't
report full while unsupplied; the gauges keep FC set until a configured
clear threshold) and 11 (i2c-mt65xx: the regulator lookup otherwise takes
a child's vbus-supply as the bus supply). The RT9471 secondary mode
(12-13) can also go separately. Patch 17 adds a MAINTAINERS entry naming
Alex Pawlowski as maintainer of the MT6375 drivers and bindings.

Patches:
  1. dt-bindings: mfd: Add MediaTek MT6375
  2. mfd: mt6370: Take the chip specifics from match data
  3. mfd: mt6370: Add MediaTek MT6375 support
  4. iio: adc: Add MediaTek MT6375 charger ADC
  5. power: supply: core: Add power_supply_for_each_supplicant()
  6. power: supply: Add MediaTek MT6375 charger
  7. regulator: Add MediaTek MT6375 USB OTG boost regulator
  8. usb: typec: tcpci: Program the alert mask in tcpci_init()
  9. usb: typec: tcpm: Add MediaTek MT6375 TCPC driver
 10. power: supply: bq27xxx: Don't report full while unsupplied
 11. i2c: mt65xx: Only take the bus supply from the controller's node
 12. dt-bindings: power: supply: richtek,rt9471: Add secondary-charger mode
 13. power: supply: rt9471: Support use as a secondary charger
 14. power: supply: mt6375: Stop charging outside the battery's temperature range
 15. dt-bindings: power: supply: mediatek,mt6375-charger: Add a parallel charger
 16. power: supply: mt6375: Charge in parallel with a secondary charger
 17. MAINTAINERS: Add an entry for the MediaTek MT6375 drivers
 18. arm64: dts: mediatek: mt8781-daylight-dc1: Add the MT6375 charger
 19. arm64: dts: mediatek: mt8781-daylight-dc1: Add the secondary charger
 20. arm64: dts: mediatek: mt8781-daylight-dc1: Charge with both chargers

Testing: W=1, dt_binding_check, dtbs_check 0, checkpatch --strict clean
apart from MAINTAINERS (now added). On the DC-1: PD contract at boot and
on replug (12 V / 3 A on a 100 W charger, 12 V / 1.67 A on a 20 W one),
1.9 A into the pack with 2 A set; unplugged -> discharging; source role
with AirPods (OTG boost on, about 80 mA drawn); a USB-A wall charger
detected as DCP with 1.5 A input; ADC readings agree with the pack gauge.
The RT9471 binds as a secondary and stays off (HZ, charging off, BC1.2
off). With the battery's range narrowed to 0-25 C for a test, attaching
a 12 V PD source at 27.9 C stopped charging (health Hot, charge enable
off), and it stayed off when the driver was unbound and bound again.
Parallel charging (patches 15-16, 20) on a 12 V / 3 A source: 3.97 A into
the battery from 34 % to 63 % (each charger 2 A), battery at most
31.7 C, MT6375 at most 53 C; 23 % to full in about 3 hours; the
secondary dropped out at 895 mA (96 %). The MT6375 binds and charges
alone while the RT9471's driver is not bound, and the RT9471's charge
enable pin goes off when its driver is unbound. Unplugging the source
while both charge, and unbinding the MT6375 driver while both charge,
turn the RT9471 off (charge enable pin off, input off).

Credit: the register map and init values come from MediaTek's (Richtek's)
GPL vendor driver; no code was copied.

Open questions for reviewers: BC1.2 detection does not hand D+/D- back
from the USB PHY. Patch 8 changes the hardware alert mask for every TCPCI
glue driver; mt6360 clears the mask in its vendor init and never sets it
again, and now ends up with the core's mask (untested there): was its
all-masked state intended?

Tool use: this series was written with an AI coding assistant
(Anthropic's Claude, in Claude Code). It wrote most of the code and the
changelogs, from the vendor kernel and boot-firmware state (GPL sources
and register dumps), the community port where credited, and
measurements on the device; it also ran the builds, checkpatch,
dt_binding_check/dtbs_check and the on-device tests listed above.
[ALEX] I have reviewed every patch, understand it, and tested it as
described; I take responsibility for it.
