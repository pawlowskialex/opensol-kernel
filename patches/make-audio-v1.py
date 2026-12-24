#!/usr/bin/env python3
"""Build series 17 (MT6789 audio) on top of v7.4-rc2.

Run inside a clean kernel worktree at v7.4-rc2 (cwd). Applies the patch sets
in patches/files/audio/ as eight commits:

  1. ASoC: dt-bindings: mt8186-afe-pcm: Add MT6789
  2a0. ASoC: mediatek: mt8186: Take the audio clock gate parents from DT
  2a. ASoC: mediatek: mt8186: Prepare for SoC variants
  2a2. ASoC: mediatek: mt8186: Add MT6789 support
  2b. ASoC: mediatek: mt8186: Allow the DL1 right channel on the ADDA left output
  3. ASoC: mediatek: common: Add auxiliary devices to the sound card
  4. ASoC: dt-bindings: mediatek: Add MT6789 sound card with MT6366
  5. ASoC: mediatek: mt8186-mt6366: Add MT6789 sound card

The MT6789 AFE is the MT8186 AFE (docs/audio.md: identical register offsets,
IRQs and memory interfaces) except for the memory interface enable register
(AFE_AGENT_ON), the missing TDM/ETDM, CM1, 3rd DAC and ADDA6 blocks, the
missing infracfg DCM control and audio system reset. Patch 2a0 takes the
audio gate parents from the AFE's DT clocks instead of MT8186 clock names,
patch 2a moves the differences into a per-SoC data structure (MT8186 only,
no functional change), patch 2a2 adds the MT6789 data. The DT side is in
make-dts-m2.py.
"""
import subprocess

ME = "Alex Pawlowski <pawlowski.alx@gmail.com>"
F = "/opensol/patches/files/audio/"


def run(*a):
    subprocess.run(a, check=True)


def commit(patch, subject, body):
    run("git", "apply", "--index", F + patch)
    msg = f"{subject}\n\n{body}\n\nSigned-off-by: {ME}\n"
    run("git", "-c", "user.name=Alex Pawlowski", "-c", "user.email=pawlowski.alx@gmail.com",
        "commit", "-q", "-m", msg)
    print("committed:", subject)


commit("01-afe-binding.patch", "ASoC: dt-bindings: mt8186-afe-pcm: Add MT6789",
       "The MT6789 audio front end is the MT8186 one without the TDM interface.\n"
       "It sits in a power domain, has no TDM clocks and no audio system reset\n"
       "in the watchdog. Add its compatible.")
commit("02a0-gate-parents-dt.patch", "ASoC: mediatek: mt8186: Take the audio clock gate parents from DT",
       "The audio subsystem clock gates name their topckgen parents by their\n"
       "global clock names, which are specific to the MT8186 clock driver. The\n"
       "same muxes are already inputs of the AFE in DT (top_mux_audio,\n"
       "top_mux_aud_1, top_mux_aud_eng1, top_mux_aud_eng2 and top_mux_audio_h),\n"
       "so look them up there, by clock-names, instead.\n\n"
       "On MT8186 these clocks are CLK_TOP_AUDIO, CLK_TOP_AUD_1,\n"
       "CLK_TOP_AUD_ENGEN1, CLK_TOP_AUD_ENGEN2 and CLK_TOP_AUDIO_H, the clocks\n"
       "the gates use today, so the clock tree does not change. Other SoCs with\n"
       "this AFE can reuse the gates with their own clock drivers.")
commit("02a-afe-soc-data.patch", "ASoC: mediatek: mt8186: Prepare for SoC variants",
       "Other SoCs, such as MT6789, have this AFE with a few differences: the\n"
       "memory interface enable register, the register range, an extra ADDA\n"
       "FIFO auto-reset control, and whether the TDM path, the third DAC and\n"
       "ADDA6 ADC, the infracfg DCM control and the audio system reset exist.\n\n"
       "Move these into per-SoC data, selected by the compatible, with the\n"
       "MT8186 values. The UL7 and UL8 memory interfaces and the channel\n"
       "merger take their input from the interconnect ports the TDM path adds,\n"
       "so move their DAIs, widgets and routes into separate arrays that are\n"
       "registered together with the TDM DAI. No functional change.")
commit("02a2-afe-mt6789.patch", "ASoC: mediatek: mt8186: Add MT6789 support",
       "The MT6789 AFE has the register layout, interrupts and memory\n"
       "interfaces of the MT8186 AFE. It differs in:\n\n"
       "- the memory interface enable bits, which are in AFE_AGENT_ON (0x1b00)\n"
       "  instead of AFE_DAC_CON0, at the same positions;\n"
       "- no TDM/ETDM interface, channel merger or the interconnect ports from\n"
       "  CONN58 on; no third DAC and no ADDA6 ADC, nor their clock gates;\n"
       "- no audio bus DCM control in infracfg, and no audio system reset.\n\n"
       "Add per-SoC data for MT6789 and its compatible.")
commit("02b-adda-dl1-cross.patch", "ASoC: mediatek: mt8186: Allow the DL1 right channel on the ADDA left output",
       "The interconnect can route DL1_CH2 to ADDA_DL_CH1, but only the\n"
       "opposite cross connection has a control. Add the missing one so that\n"
       "boards whose speakers are wired the other way round can swap the\n"
       "channels in their mixer configuration.\n\n"
       "Tested on MT6789: with DL1_CH2 routed to ADDA_DL_CH1 as well, a\n"
       "right-channel signal plays on both codec outputs.")
commit("03-common-aux-devs.patch", "ASoC: mediatek: common: Add auxiliary devices to the sound card",
       "Parse the standard aux-devs property so that boards can describe\n"
       "amplifiers and similar components that are not on a DAI link.")
commit("04-card-binding.patch", "ASoC: dt-bindings: mediatek: Add MT6789 sound card with MT6366",
       "Describe the sound card of MT6789 boards that use the codec of the\n"
       "MT6366 PMIC, with optional amplifiers behind the codec outputs.")
commit("05-card.patch", "ASoC: mediatek: mt8186-mt6366: Add MT6789 sound card",
       "MT6789 boards with the MT6366 codec use the AFE DAIs and the codec link\n"
       "of the MT8186 cards. Add a card for them with its own DAI links: the\n"
       "front ends of the MT8186 cards without UL7, which MT6789 lacks, and the\n"
       "ADDA link with only the MT6366 codec, as the microphones of such boards\n"
       "are on the codec rather than on an AP DMIC. The I2S, PCM, TDM and audio\n"
       "DSP links of the Chromebooks are left out.\n\n"
       "Amplifiers behind the codec outputs are described in DT as auxiliary\n"
       "devices and connect to a \"Speakers\" endpoint, and the microphones to an\n"
       "\"Internal Mic\" source. The card is fully routed so that an unconnected\n"
       "amplifier input does not keep the amplifier powered.")
