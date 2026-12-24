Subject: [PATCH 0/10] ASoC: mediatek: mt8186: Add MT6789 support and the Daylight DC-1 card
To: Mark Brown, Liam Girdwood (ASoC); Matthias Brugger, AngeloGioacchino Del Regno (MediaTek); Rob Herring, Krzysztof Kozlowski, Conor Dooley (DT)
Cc: Jiaxin Yu (mt8186 AFE); Jaroslav Kysela, Takashi Iwai; linux-sound, devicetree, linux-mediatek, linux-arm-kernel, linux-kernel lists
(re-run scripts/get_maintainer.pl on the final patches before sending)
Base: v7.4-rc2 (rebase onto the subsystem's current -next before sending)
Depends on: kernel patches: nothing; DT patches 9-10: the MT6789 clock and dtsi series and the DC-1 I2C/lid DT

The audio front end of the MediaTek MT6789 (Helio G99) shares its register
offsets (all 721 registers both headers define), 27 IRQs, memory
interfaces and audio clock gate bits with MT8186. This series adds it as a
variant of the mt8186 AFE driver instead of a new driver, and adds the
sound card of the Daylight DC-1 tablet (MT8781, an MT6789 variant) to the
mt8186-mt6366 machine driver.

Patch 2 makes the audio clock gates take their parents from the AFE's DT
clocks instead of MT8186 clock names (the same clocks on MT8186). Patch 3
moves the SoC differences into per-SoC data with MT8186's values, with no
functional change for MT8186; the UL7/UL8 DAIs and the channel merger,
which use the interconnect ports of the TDM path, get their own static
arrays, registered with the TDM DAI. Patch 4 fills in MT6789: the memif
enable register (AFE_AGENT_ON), max_register, no TDM/ETDM, CM1, UL7/UL8,
third DAC or ADDA6, no infracfg DCM write, no audiosys reset, and ADDA
FIFO bit 28 handled like mt8186's bit 29. The MT6366 codec needs no
change: the board swaps left and right, and patch 5 lets the mixer cross
DL1 in the AFE.

The card has its own DAI links and probe in the mt8186-mt6366 machine
driver: the MT8186 front ends without UL7, and an ADDA link with only the
MT6366 codec; the Chromebook links and probe are unchanged. It feeds a
"Speakers" endpoint from two GPIO-enabled simple-audio-amplifier aux
devices (patch 6 adds aux devices to the common card code) and routes an
"Internal Mic" to the codec's DMIC inputs. It is fully routed: an
amplifier with an unconnected input stays powered and made static during
boot.

Patches:
  1. ASoC: dt-bindings: mt8186-afe-pcm: Add MT6789
  2. ASoC: mediatek: mt8186: Take the audio clock gate parents from DT
  3. ASoC: mediatek: mt8186: Prepare for SoC variants
  4. ASoC: mediatek: mt8186: Add MT6789 support
  5. ASoC: mediatek: mt8186: Allow the DL1 right channel on the ADDA left output
  6. ASoC: mediatek: common: Add auxiliary devices to the sound card
  7. ASoC: dt-bindings: mediatek: Add MT6789 sound card with MT6366
  8. ASoC: mediatek: mt8186-mt6366: Add MT6789 sound card
  9. arm64: dts: mediatek: mt6789: Add the audio front end
  10. arm64: dts: mediatek: mt8781-daylight-dc1: Enable audio

Testing: dt_binding_check (both schemas), W=1 of sound/soc/mediatek/,
dtbs_check clean; checkpatch --strict with two expected warnings (a
non-const per-SoC regmap_config copy, MAINTAINERS for the new binding,
which the ASoC and MediaTek entries cover); every patch builds W=1
clean; dtbs_check of the MT8186 Chromebook DTBs shows no AFE or new card
warnings. On the DC-1 (listening tests): stereo speakers with left and right
on the correct sides, no pops, no static during boot; silent playback
leaves the AFE registers as the vendor driver programs them. Microphones:
room floor about -75 dBFS and a 1 kHz tone at -83 to -88 dBFS, both as
with the vendor driver; capture registers match it.

Open questions for reviewers: MediaTek, does AFE_ADDA_UL_DL_CON0 bit 28
exist on MT8186 as well? The MT8186 header does not define it; MT6789 sets
it through its own data and MT8186's path is unchanged. Known and
inherited from mt8186: DAPM reads the volatile AFE_AUD_PAD_TOP while the
regmap is cache-only at card init (-EBUSY in the log). MT6789 lacks
ADDA_UL_CH3/4 and DL12_CH3/4; their mixer controls remain, unused.

Tool use: this series was written with an AI coding assistant
(Anthropic's Claude, in Claude Code). It wrote most of the code and the
changelogs, from the vendor kernel and boot-firmware state (GPL sources
and register dumps), the community port where credited, and
measurements on the device; it also ran the builds, checkpatch,
dt_binding_check/dtbs_check and the on-device tests listed above.
[ALEX] I have reviewed every patch, understand it, and tested it as
described; I take responsibility for it.
