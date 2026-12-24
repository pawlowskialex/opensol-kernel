#!/usr/bin/env python3
"""Build series 20 (MT7902 over SDIO, mt76) on top of v7.4-rc2.

Run inside a clean kernel worktree at v7.4-rc2 (cwd). Produces:

  1. wifi: mt76: mt7921s: Don't wait for the mailbox ACK on MT7902
  2. wifi: mt76: mt7921: Enable power saving on the MT7902 over SDIO

Hardware facts (DC-1, MT7902 on MSDC1, opensol61, 2026-11-15, kretprobes on
mt76s_read_pcr and mt7921s_mcu_{drv,fw}_pmctrl): after WHLPCR_FW_OWN_REQ_CLR
the driver-own bit (WHLPCR bit 8) reads set within ~2 ms, but the second
poll, D2HRM3R_IS_DRIVER_OWN (done only while the MCU runs), never succeeds:
every driver-own request then fails after its 1 s timeout with -EIO and the
chip is reset. That breaks runtime PM (100 % packet loss) and system resume
(-EIO, 1 s, then a 7.7 s re-initialisation in wiphy_resume). During firmware
download (MCU not running, WHLPCR only) the same handover always works.
See docs/power.md.
"""
import subprocess
import sys

ME = "Alex Pawlowski <pawlowski.alx@gmail.com>"
MCU = "drivers/net/wireless/mediatek/mt76/mt7921/sdio_mcu.c"
INIT = "drivers/net/wireless/mediatek/mt76/mt7921/init.c"


def run(*a):
    subprocess.run(a, check=True)


def edit(path, old, new, count=1):
    s = open(path).read()
    if s.count(old) != count:
        sys.exit(f"{path}: anchor found {s.count(old)}x (want {count}):\n{old}")
    open(path, "w").write(s.replace(old, new))


def commit(subject, body, trailers=""):
    msg = f"{subject}\n\n{body}\n\n{trailers}Signed-off-by: {ME}\n"
    run("git", "add", "-A")
    run("git", "-c", "user.name=Alex Pawlowski", "-c", "user.email=pawlowski.alx@gmail.com",
        "commit", "-q", "-m", msg)
    print("committed:", subject)


edit(MCU, """	if (!err && test_bit(MT76_STATE_MCU_RUNNING, &dev->mphy.state))
		err = readx_poll_timeout(mt7921s_read_rm3r, dev, status,""",
     """	/* The MT7902 firmware doesn't acknowledge driver own in D2HRM3R */
	if (!err && test_bit(MT76_STATE_MCU_RUNNING, &dev->mphy.state) &&
	    !is_mt7902(&dev->mt76))
		err = readx_poll_timeout(mt7921s_read_rm3r, dev, status,""")
commit("wifi: mt76: mt7921s: Don't wait for the mailbox ACK on MT7902",
       "Returning the MT7902 to driver own over SDIO always fails while its\n"
       "firmware runs: WHLPCR reports driver own within a few milliseconds,\n"
       "but D2HRM3R_IS_DRIVER_OWN is never set, so mt7921s_mcu_drv_pmctrl()\n"
       "times out after a second and the chip gets reset. Runtime PM then\n"
       "loses nearly all traffic, and every system resume fails with -EIO\n"
       "and a full re-initialisation.\n\n"
       "Wait for the mailbox ACK only on chips whose firmware provides it,\n"
       "and rely on WHLPCR alone on the MT7902.",
       trailers='Fixes: 02b7a65719a0 ("wifi: mt76: mt7921: add MT7902 SDIO device support")\n'
                "Cc: stable@vger.kernel.org\n")

edit(INIT, """	if (!mt76_is_usb(&dev->mt76) &&
	    !is_mt7902(&dev->mt76)) {""", """	if (!mt76_is_usb(&dev->mt76) &&
	    !(is_mt7902(&dev->mt76) && mt76_is_mmio(&dev->mt76))) {""")
commit("wifi: mt76: mt7921: Enable power saving on the MT7902 over SDIO",
       "Runtime PM and deep sleep are off by default on the MT7902; commit\n"
       "6d32fb257689 (\"wifi: mt76: mt7921: add MT7902 MCU support\") says\n"
       "\"runtime pm is not yet supported by the driver\". Over SDIO the reason\n"
       "was the driver-own handshake fixed in the previous patch: they\n"
       "work now that returning to driver own no longer waits for\n"
       "a mailbox ACK the firmware never sends: no packet loss with both\n"
       "enabled, and the host stops polling the card: on a Daylight DC-1 the\n"
       "SDIO interrupt rate at idle drops from about 1800/s to 150/s. The\n"
       "chip's own draw doesn't change; it doesn't reach its deep-sleep state\n"
       "either way. System suspend and resume work with them enabled too.\n\n"
       "Enable them by default on SDIO; keep them off on PCIe, which this\n"
       "wasn't tested on.")
