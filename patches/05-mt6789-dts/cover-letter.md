Subject: [PATCH 0/2] arm64: dts: mediatek: Add MT6789 and the Daylight DC-1
To: Matthias Brugger, AngeloGioacchino Del Regno (MediaTek); Rob Herring, Krzysztof Kozlowski, Conor Dooley (DT)
Cc: devicetree, linux-mediatek, linux-arm-kernel, linux-kernel lists
(re-run scripts/get_maintainer.pl on the final patches before sending)
Base: v7.4-rc2 (rebase onto the subsystem's current -next before sending)
Depends on: the MT6789 bindings series (sent together), the MT6789 clock series (clock and reset headers) and the MT6789 pinctrl series (binding)

This series adds an initial device tree for the MediaTek MT6789 (Helio
G99) and for the Daylight DC-1, a 10.5" tablet with a 1200x1600 reflective
LCD built around the MT8781 (an MT6789 variant), an MT6366 PMIC, UFS
storage, a microSD slot and an MT7902 SDIO Wi-Fi/Bluetooth chip.

The SoC dtsi covers the CPUs with their caches and PMUs, GIC, timers,
PSCI, the system clock controllers, pin controller (with the pin function
header), PMIC wrapper, watchdog, keypad, UARTs, both MSDC controllers and
the UFS host and PHY. The board file is enough to boot from UFS with a
framebuffer console on the panel the bootloader left running, the keys,
microSD and Wi-Fi. The boot framebuffer reservation is no-map, which
simpledrm needs on arm64.

Patches:
  1. arm64: dts: mediatek: Add MediaTek MT6789 SoC
  2. arm64: dts: mediatek: Add Daylight DC-1

Testing: dtbs_check and W=1 dtc report 0 findings. On v7.4-rc2 plus the
clock and pinctrl series the DC-1 boots to a full userspace in about 40 s:
8/8 CPUs (6x A55 + 2x A76), UFS root, MT6366 with 32 regulators, RTC and
keys, microSD with card detect, MT7902 Wi-Fi (mt7921s) and Bluetooth
(btmtksdio), keypad, simpledrm with fbcon on the boot framebuffer; 0 probe
failures and 0 deferred probes.

Credit: based on the work of Arseniy Velikanov and on the Daylight DC-1
bring-up by Denys Vitali et al. (dc-1-pmos); stated in both patches.

Tool use: this series was written with an AI coding assistant
(Anthropic's Claude, in Claude Code). It wrote most of the code and the
changelogs, from the vendor kernel and boot-firmware state (GPL sources
and register dumps), the community port where credited, and
measurements on the device; it also ran the builds, checkpatch,
dt_binding_check/dtbs_check and the on-device tests listed above.
[ALEX] I have reviewed every patch, understand it, and tested it as
described; I take responsibility for it.
