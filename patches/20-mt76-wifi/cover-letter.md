Subject: [PATCH 0/2] wifi: mt76: mt7921s: MT7902 driver-own fix and power saving over SDIO
To: Felix Fietkau, Lorenzo Bianconi, Ryder Lee, Shayne Chen, Sean Wang (mt76)
Cc: Matthias Brugger, AngeloGioacchino Del Regno; linux-wireless, linux-mediatek, linux-arm-kernel, linux-kernel lists
(re-run scripts/get_maintainer.pl on the final patches before sending)
Base: v7.4-rc2 (rebase onto the subsystem's current -next before sending)
Depends on: nothing

Two mt76 changes for the MT7902 over SDIO, found on the Daylight DC-1
tablet (MT8781, an MT6789 variant). Nothing here is specific to the board;
both patches can be picked up on their own.

The MT7902 firmware never sets D2HRM3R_IS_DRIVER_OWN, while WHLPCR alone
reports driver own within about 2 ms. Waiting for the mailbox ACK makes
every driver-own request fail after 1 s with -EIO and resets the chip, so
runtime PM loses all traffic and every resume fails (patch 1). With that
fixed, patch 2 enables runtime PM and deep sleep by default for the
MT7902 on SDIO; PCIe keeps them off, as it was not tested.

Patches:
  1. wifi: mt76: mt7921s: Don't wait for the mailbox ACK on MT7902
  2. wifi: mt76: mt7921: Enable power saving on the MT7902 over SDIO

Testing: checkpatch --strict and W=1 (mt7921/) clean. On the DC-1 with
runtime PM and deep sleep: 0 % ping loss, SDIO interrupts 1800 -> 152/s,
resume 15 ms instead of -EIO followed by a 7.7 s reset; idle power with
the screen off 0.58 -> 0.40 W together with NO_HZ_IDLE.

Open questions for reviewers: MediaTek's MT7902 commit 6d32fb257689 says
runtime PM "is not yet supported by the driver". On the DC-1 the chip
never reaches its own deep sleep with or without it (about 27 mA whenever
powered), so patch 2's gain is the reduced SDIO polling, not chip sleep;
no regressions have been seen since enabling it. Is there a known reason
to keep it off? Whether PCIe MT7902 has the same missing ACK (patch 1) is
untested.

Tool use: this series was written with an AI coding assistant
(Anthropic's Claude, in Claude Code). It wrote most of the code and the
changelogs, from the vendor kernel and boot-firmware state (GPL sources
and register dumps), the community port where credited, and
measurements on the device; it also ran the builds, checkpatch,
dt_binding_check/dtbs_check and the on-device tests listed above.
[ALEX] I have reviewed every patch, understand it, and tested it as
described; I take responsibility for it.
