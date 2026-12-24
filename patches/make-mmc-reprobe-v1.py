#!/usr/bin/env python3
"""Build series 22 (SDIO cards re-probed after a power cut in suspend) on v7.4-rc2.

Run inside a clean kernel worktree at v7.4-rc2 (cwd). Produces:

  1. mmc: sdio: Re-probe cards that can't resume after a power cut
  2. mmc: core: Re-probe the MediaTek MT7902 after a power cut

The DT side (DC-1: no keep-power-in-suspend on the Wi-Fi host) is in
make-dts-m2.py. Facts (DC-1, 2026-11-17, docs/power.md): kept powered, the
MT7902 draws ~27 mA in s2idle (it never deep-sleeps); powered off it saves
that. Resuming it after the power cut in mt7921s/btmtksdio (firmware reload in
the resume path, WIP branch wip/wifi-poweroff) makes the reloaded Wi-Fi
firmware trip its watchdog (WHISR WDT_INT) after 1-2 s; a fresh probe always
works (unbind/rebind 3/3, this series 3/3 on opensol82: Wi-Fi back after
7.6-7.9 s, Bluetooth up, deepest SPM level).
"""
import subprocess
import sys

ME = "Alex Pawlowski <pawlowski.alx@gmail.com>"


def run(*a):
    subprocess.run(a, check=True)


def edit(path, old, new, count=1):
    s = open(path).read()
    if s.count(old) != count:
        sys.exit(f"{path}: anchor found {s.count(old)}x (want {count}):\n{old}")
    open(path, "w").write(s.replace(old, new))


def commit(subject, body):
    msg = f"{subject}\n\n{body}\n\nSigned-off-by: {ME}\n"
    run("git", "add", "-A")
    run("git", "-c", "user.name=Alex Pawlowski", "-c", "user.email=pawlowski.alx@gmail.com",
        "commit", "-q", "-m", msg)
    print("committed:", subject)


# ------------------------------------------------------------ 1: mechanism
edit("include/linux/mmc/card.h",
     "#define MMC_QUIRK_FIXED_SECURE_ERASE_TRIM_TIME\t(1<<20) /* Secure erase/trim time is fixed regardless of size */\n",
     "#define MMC_QUIRK_FIXED_SECURE_ERASE_TRIM_TIME\t(1<<20) /* Secure erase/trim time is fixed regardless of size */\n"
     "#define MMC_QUIRK_REPROBE_AFTER_POWER_LOSS\t(1<<21) /* SDIO: re-probe after a power cut */\n")
edit("drivers/mmc/core/card.h", """static inline int mmc_card_broken_mdt(const struct mmc_card *c)
{
	return c->quirks & MMC_QUIRK_BROKEN_MDT;
}
""", """static inline int mmc_card_broken_mdt(const struct mmc_card *c)
{
	return c->quirks & MMC_QUIRK_BROKEN_MDT;
}

static inline int mmc_card_reprobe_after_power_loss(const struct mmc_card *c)
{
	return c->quirks & MMC_QUIRK_REPROBE_AFTER_POWER_LOSS;
}
""")
edit("drivers/mmc/core/sdio.c", """ * Therefore all registered functions must have drivers with suspend
 * and resume methods.  Failing that we simply remove the whole card.
 */
static int mmc_sdio_pre_suspend(struct mmc_host *host)
{
	int i;

	for (i = 0; i < host->card->sdio_funcs; i++) {""", """ * Therefore all registered functions must have drivers with suspend
 * and resume methods.  Failing that we simply remove the whole card.
 *
 * A card that can't be resumed after losing power is removed as well
 * when the host doesn't keep it powered in suspend, and re-detected
 * after resume, even when it is non-removable.
 */
static int mmc_sdio_pre_suspend(struct mmc_host *host)
{
	bool power_loss = !(host->pm_caps & MMC_PM_KEEP_POWER) &&
			  mmc_card_reprobe_after_power_loss(host->card);
	int i;

	if (power_loss)
		goto remove;

	for (i = 0; i < host->card->sdio_funcs; i++) {""")
edit("drivers/mmc/core/sdio.c", """remove:
	if (!mmc_card_is_removable(host)) {
		dev_warn(mmc_dev(host),
			 "missing suspend/resume ops for non-removable SDIO card\\n");
		/* Don't remove a non-removable card - we can't re-detect it. */
		return 0;
	}
""", """remove:
	if (!mmc_card_is_removable(host)) {
		if (!power_loss) {
			dev_warn(mmc_dev(host),
				 "missing suspend/resume ops for non-removable SDIO card\\n");
			/* Don't remove a non-removable card - we can't re-detect it. */
			return 0;
		}

		/* Let the rescan after resume detect it again. */
		host->rescan_entered = 0;
	}
""")
commit("mmc: sdio: Re-probe cards that can't resume after a power cut",
       "Some SDIO cards can't be brought back by their drivers after losing\n"
       "power: the firmware has to be loaded again, and the drivers only get\n"
       "that right at probe. On a host that doesn't keep the card powered in\n"
       "system suspend, such a card comes back broken.\n\n"
       "Add a card quirk for them. With the quirk, and without\n"
       "MMC_PM_KEEP_POWER, remove the card before suspend, as is already done\n"
       "for removable cards whose drivers can't suspend, and let the rescan\n"
       "after resume detect it again; for a non-removable card, allow that\n"
       "rescan to run once more.\n\n"
       "Function drivers can do this themselves: brcmfmac doesn't ask for\n"
       "MMC_PM_KEEP_POWER when no wakeup is armed and probes its device again\n"
       "on resume, and a driver could call mmc_hw_reset() on resume, which\n"
       "for a card with more than one function driver removes and re-detects\n"
       "the whole card. For a combo card that means changing every function\n"
       "driver, and with the MT7902 (next patch) the firmware reloaded from\n"
       "mt7921s' resume path still failed, while re-detecting the card from\n"
       "the core always worked. Removing the card before suspend also keeps\n"
       "the drivers from resuming on a card that has lost its state.")

# ------------------------------------------------------------ 2: MT7902 quirk
edit("drivers/mmc/core/quirks.h",
     "static const struct mmc_fixup __maybe_unused sdio_fixup_methods[] = {\n",
     "static const struct mmc_fixup __maybe_unused sdio_fixup_methods[] = {\n"
     "\t/*\n"
     "\t * MT7902: the Wi-Fi firmware hangs when reloaded after a power cut.\n"
     "\t * 0x7902 is the card (and its Wi-Fi function, see mt7921/sdio.c);\n"
     "\t * SDIO_DEVICE_ID_MEDIATEK_MT7902 (0x790a) is its Bluetooth function.\n"
     "\t */\n"
     "\tSDIO_FIXUP(SDIO_VENDOR_ID_MEDIATEK, 0x7902,\n"
     "\t\t   add_quirk, MMC_QUIRK_REPROBE_AFTER_POWER_LOSS),\n\n")
commit("mmc: core: Re-probe the MediaTek MT7902 after a power cut",
       "When the MT7902 Wi-Fi/Bluetooth combo card loses power in system\n"
       "suspend, Wi-Fi firmware loaded again from the driver's resume path\n"
       "runs for a second or two and then trips its watchdog, while a fresh\n"
       "probe always works. Re-probe the card instead of resuming it in that\n"
       "case. The card's ID is 0x7902, as its Wi-Fi function's (mt7921s\n"
       "matches that); SDIO_DEVICE_ID_MEDIATEK_MT7902 (0x790a) is the ID of\n"
       "its Bluetooth function.\n\n"
       "Tested on a Daylight DC-1 (MT8781 with an MT7902 on SDIO, host without\n"
       "keep-power-in-suspend): Wi-Fi passes traffic again 7.6-7.9 s after\n"
       "resume, Bluetooth comes back, and suspend no longer pays the ~27 mA\n"
       "the powered card draws.")
