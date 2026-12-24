Subject: [PATCH 0/3] mmc: sdio: Re-probe cards that lose power in suspend
To: Ulf Hansson (mmc); Matthias Brugger, AngeloGioacchino Del Regno (MediaTek, DT patch); Rob Herring, Krzysztof Kozlowski, Conor Dooley (DT)
Cc: linux-mmc, devicetree, linux-mediatek, linux-arm-kernel, linux-kernel lists
(re-run scripts/get_maintainer.pl on the final patches before sending)
Base: v7.4-rc2 (rebase onto the subsystem's current -next before sending)
Depends on: patches 1-2: nothing; DT patch 3: the MT6789 dtsi and DC-1 DT series

The MT7902 SDIO Wi-Fi/Bluetooth chip of the Daylight DC-1 tablet (MT8781,
an MT6789 variant) never enters its own deep sleep: powered, it draws
about 27 mA in s2idle, 90 % of the tablet's 30 mA. Powering it off in
suspend works, but resuming it in the drivers after a power cut does not
(the reloaded Wi-Fi firmware trips its watchdog 1-2 s after starting),
while a fresh probe always works.

Patch 1 adds a card quirk, MMC_QUIRK_REPROBE_AFTER_POWER_LOSS: with it,
and a host without MMC_PM_KEEP_POWER, mmc_sdio_pre_suspend() removes the
card before suspend (the existing path for removable cards whose drivers
cannot suspend) and lets the rescan after resume re-detect a
non-removable card. Patch 2 sets it for the MT7902 (0x037a:0x7902). Patch
3 drops keep-power-in-suspend and wakeup-source from the DC-1's SDIO host.

Patches:
  1. mmc: sdio: Re-probe cards that can't resume after a power cut
  2. mmc: core: Re-probe the MediaTek MT7902 after a power cut
  3. arm64: dts: mediatek: mt8781-daylight-dc1: Power the Wi-Fi card off in suspend

Testing: W=1 (drivers/mmc/core/) and CHECK_DTBS clean; checkpatch
--strict leaves two CHECKs on the quirk define, which follows the style of
the surrounding lines. On the DC-1: 3/3 60 s s2idle cycles at the deepest
SPM level; Wi-Fi passes traffic 7.6-7.9 s after resume (3.9-5.1 s when
kept powered; it reconnects either way without WoWLAN); Bluetooth comes
back; no warnings. The s2idle current drops from about 30 to about 2 mA.
The removal happens at prepare (userspace frozen); the rescan runs on the
freezable workqueue. Wi-Fi and Bluetooth devices are re-created on every
resume (new netdev and hci); NetworkManager and BlueZ handle that.

Open questions for reviewers: is a card quirk the right interface, or
would you prefer a host/DT property or a flag the SDIO function driver
sets? Whether the MT7921S (0x7901) needs the same is untested.

Tool use: this series was written with an AI coding assistant
(Anthropic's Claude, in Claude Code). It wrote most of the code and the
changelogs, from the vendor kernel and boot-firmware state (GPL sources
and register dumps), the community port where credited, and
measurements on the device; it also ran the builds, checkpatch,
dt_binding_check/dtbs_check and the on-device tests listed above.
[ALEX] I have reviewed every patch, understand it, and tested it as
described; I take responsibility for it.
