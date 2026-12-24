# Audio (series 17): plan and findings

Started 2026-11-14 at the owner's choice of next item.

## Current state (2026-11-14): done, installed as opensol37

- **Speakers:** stereo, left and right on the correct sides, clean, no
  pops, no static during boot. The owner found it better than the
  community kernel.
- **Microphones:** working, at the same level as the vendor driver.
- **Kernel:** `patches/17-mt6789-audio/` (README: design, checks, "Before
  sending").
- **Mixer configuration:** `userspace/ucm2/conf.d/mt6789-dc1/`, installed on
  the tablet (see "Device changes" below).
- **Key decisions:**
  - MT6789 as a variant of the mainline mt8186 AFE driver.
  - No codec patch: the stereo headphone mode plus an AFE cross-route for
    the board's L/R swap.
  - A fully routed card, so idle amps stay off.
- **Open:**
  - split patch 2 before sending;
  - MAINTAINERS for the card binding;
  - bit 28 of `AFE_ADDA_UL_DL_CON0` on MT8186;
  - filtering the unused ADDA_UL_CH3/4 / DL12_CH3/4 controls;
  - the UCM to alsa-ucm-conf.

The sections below are the working journal in order. The first plan was a
rewrite modelled on mt8186; the register comparison turned it into a
variant of the mt8186 driver.

## Hardware

Source: community DT `mt8781-daylight-jagar-audio.dtsi` and dc-1-pmos
`docs/hw/audio.md`; confirmed on our side by the series 17 tests (2026-11-14).

- **AFE:** MT6789 AFE at 0x11210000, IRQ SPI 234, power domain AUDIO.
  The domain is already in series 04.
- **Codec:** in the MT6366 PMIC (mainline `mt6358` codec driver), connected
  through MTKAIF (GPIO169–176). Avdd comes from VAUD28.
- **Speakers:** RT9101 amp behind the codec's headphone buffers. Its rail is
  VIBR pinned at 2.8 V; enables are GPIO158 and GPIO159.
- **Microphones:** two DMICs on AIN0/AIN2.
- **No headset jack.**
- **State on dc-1-pmos:** speakers (L/R) and DMIC capture work.

## Key finding: the MT6789 AFE is an MT8186 AFE

The comparison is between the community's `sound/soc/mediatek/mt6789/`
(a vendor BSP import, ~14k lines, no Signed-off-by) and mainline
`sound/soc/mediatek/mt8186/`.

**Registers** (`mt6789-reg.h` vs `mt8186-reg.h`):
- All 721 registers both headers define have **identical offsets**.
- 1613 of 1619 shared definitions are identical. The six that differ are
  ADDA/ADDA6 UL FIFO test/auto-reset bit positions.
- Only in MT8186: the ETDM (TDM) block and CONN58–69.
- Only in MT6789: `AFE_AGENT_ON` / `_SET` / `_CLR` (0x1b00–0x1b08),
  `AFE_DAC_CON0_USER1/2`, the SPM request/ack registers, and BT security.

**IRQ table:** the 27 IRQs are identical.

**Memory interfaces:**
- **Same:** every common memif is identical except its enable register.
  MT6789 uses `AFE_AGENT_ON` where MT8186 uses `AFE_DAC_CON0`, with the same
  bit positions.
- **Not on MT6789:** DL12 has no 4-channel mode.
- **Only on MT6789:** three modem/voice memifs (DAI, DAI2, MOD_DAI), not
  needed.

**DAIs:** MT6789 has no TDM and has an extra I2S5. The vendor "hostless"
speech/echo-ref/impedance DAIs are not needed upstream.

**Clocks:**
- **Shared:** the `aud_*` gates and `top_*` muxes, by largely the same
  names.
- **MT8186 only:** TDM, ADDA6, the 3rd DAC and ETDM clocks.
- **MT6789 only:** APLL1/2 D4 dividers, the I2S3 mclk, DIV3/DIV5/DIVB and
  general3 ASRC.
- **Where they come from:** series 02 deliberately leaves the audio gates
  out. Mainline mt8186 registers them inside the AFE driver
  (`mt8186-audsys-clk.c`), which is the model to follow.

## Plan

Add MT6789 as a variant of the mainline mt8186 AFE driver, not a new
directory. That means:

1. **Binding:** an MT6789 compatible in the mt8186 AFE binding (or its own
   schema if the clock list differs too much).
2. **AFE variant data:**
   - memif enable register;
   - no TDM/ETDM DAI and no 4-channel DL12;
   - the MT6789 clock list and audsys gates;
   - the ADDA FIFO bit differences.
3. **Codec:** the `mt6358` codec as is, first. The community's
   board-specific codec changes (DAC-R power-up, L/R swap, mux changes) get
   re-examined one by one. The generic volume-readback fix `6e54631df`
   stands alone.
4. **Machine driver:** either the mt8186-mt6366 one or a minimal one
   (ADDA ↔ MT6366 codec, DMIC, speaker amp as `simple-audio-amplifier` on
   the enable GPIOs). To be decided after reading `mt8186-mt6366.c`.
5. **DT:** AFE node, codec/MTKAIF pins, VIBR at 2.8 V, amp enables.

## Ground truth to collect before writing code

- Boot slot a (dc-1-pmos, audio works) and dump AFE and codec registers
  while playing **silence** (`aplay` from /dev/zero), so the speakers make
  no sound.
- Registers to dump: AUDIO_TOP_CON*, AFE_DAC_CON0, AFE_AGENT_ON, the CONN
  routing, memif registers, and the MTKAIF/ADDA setup.
- This gives the register state of a working playback path to compare our
  driver against.
- Loud speaker tests need the owner's OK (dc-1-pmos notes say so too).

## Ground truth captured (2026-11-14, dc-1-pmos build-456, slot a)

`device-data/audio/` (local only: `device-data/` is git-ignored):
- `dc1pmos-afe-idle.txt` / `dc1pmos-afe-playing.txt`: AFE regmap, 1731
  registers, through debugfs, so the driver keeps the block powered;
- `dc1pmos-pmic-playing.txt`: the MT6366 regmap behind the pwrap;
- `dc1pmos-mixer-playing.txt`: `amixer contents`.

**How it was captured:** with the UCM HiFi enable sequence applied
(`/usr/share/alsa/ucm2/conf.d/mt6789-mt6366/HiFi.conf`), `aplay` of zeros
to `hw:0,0` (DL1 → ADDA → codec HP buffers → RT9101) ran for 20 s, and the
dump was taken 6 s in. The stream was RUNNING. Afterwards the UCM disable
sequence ran and the tablet went back to slot b.

PipeWire on dc-1-pmos offers only "Dummy Output", so playback has to go
through ALSA directly.

**Results:**
- 233 AFE registers differ between idle and playing.
- **The enable split is confirmed on hardware:** during playback
  `AFE_DAC_CON0` = 0x1 (AFE_ON only), while DL1's enable bit is in
  `AFE_AGENT_ON` (0x1b00 = 0x10).
- `AUDIO_TOP_CON0` = 0xb0fd4038 while playing.

## Implementation v1 (2026-11-14): opensol33/34

Generator `patches/make-audio-v1.py` (series 17, patch sets in
`patches/files/audio/`), DT in `make-dts-m2.py`, config:
`SND_SOC_MT8186=m`, `SND_SOC_MT8186_MT6366=m`,
`SND_SOC_SIMPLE_AMPLIFIER=m`.

**AFE: an MT6789 variant of the mt8186 driver** (`struct
mt8186_afe_soc_data`). The MT6789 entry differs from MT8186 in:
- memif enable register `AFE_AGENT_ON`;
- `max_register` 0x1b08;
- the topckgen names of the audio gate parents;
- no TDM/ETDM, CM1, CONN58+ (UL7/UL8) or 3rd DAC/ADDA6, nor their clocks and
  gates; their memif widgets and routes are filtered out;
- no infracfg DCM write, and the audiosys reset is optional;
- ADDA FIFO bit 28, handled like mt8186's bit 29.

**Machine:** `mediatek,mt6789-mt6366-sound` in the mt8186-mt6366 driver.
- It ignores the links the DC-1 doesn't wire: I2S0/1/3, PCM 1 (bt-sco),
  TDM IN and AFE_SOF_*.
- The ADDA link keeps only the MT6366 codec, no AP `dmic-codec`.
- A "Speakers" endpoint is fed by two `simple-audio-amplifier` aux devices,
  one per enable GPIO (158, 159), both supplied by VIBR at 2.8 V.
- To support those, the common MTK card now parses `aux-devs`.

**Checks:** checkpatch shows only two warnings: a non-const regmap_config
copy (intentional) and MAINTAINERS for the new binding. dt_binding_check,
W=1 and dtbs_check are clean.

**On hardware (opensol33/34, silent playback, `aplay` of zeros to
`hw:0,0` with the UCM routing applied):**
- The card registers, with the same PCM devices as dc-1-pmos.
- DL1 runs: hw_ptr advances at 48 kHz.
- DAPM powers "Speakers" through both amps; VIBR is on at 2.8 V.
- **AFE registers match dc-1-pmos** apart from pointers and the unused
  I2S/PCM2 configuration. After the FIFO fix, `AFE_ADDA_UL_DL_CON0` =
  0x70006001, as on dc-1-pmos.
- **The codec differs** where the community patched mt6358: DL L/R swap
  (`AFE_UL_DL_CON0` bit 14), DAC-R power-up, and the HPR mux from DAC-R.
  Mainline's speaker mode ("LoudSPK") feeds both HP buffers from line-out
  with DAC-R off. The community commits are 9c9f6eadc, eaa3bba52, 6b573c9c7
  and 586fc14a7, unconditional and therefore not upstreamable.
- Known and inherited from mt8186: a -EBUSY read of the volatile
  `AFE_AUD_PAD_TOP` while the regmap is cache-only at card init.

**Next:** an audible test (needs the owner's OK). First try the HP muxes in
"Audio Playback", the normal stereo headphone mode, which also feeds the
"Ext Spk Amp" outputs and needs no codec change. Play left-only and
right-only at low volume and note which speaker sounds.

## Audible test (2026-11-14, opensol34, owner listening)

Tones at about −30 dBFS: 440 Hz on the left channel only, then 880 Hz on
the right channel only, with "Headphone Volume" 18,18, "Lineout Volume"
12,12 and ADDA_DL_GAIN at maximum (the dc-1-pmos UCM levels).

| HP muxes | Left tone | Right tone | Pops |
|---|---|---|---|
| "LoudSPK Playback" (mainline speaker mode) | heard | **silent** | before each tone |
| "Audio Playback" (stereo headphone mode) | heard | heard | none |

**Why A fails:** mainline's `mtk_hp_spk_enable()` feeds both HP buffers
from line-out (the left DAC) and leaves DAC-R off. That is the bug the
community worked around in the codec.

**The fix needs no kernel change:** the stereo headphone mode drives the
same "Headphone L/R Ext Spk Amp" outputs, clean and without pops. Use
"Audio Playback" in the speaker UCM (Verb/Speaker). The community's four
mt6358 patches are not needed.

Still open: whether left and right come out of the correct speakers
(the community reported the board swapping them).

## L/R, boot static, UCM (2026-11-14, opensol35–37)

**The board swaps left and right** (owner: the left-channel tone came from
the right speaker). The AFE can route DL1_CH2 into ADDA_DL_CH1; with the
cross bit set by hand mid-tone, the right channel moved from one speaker to
both. Fixes:
- new commit 02b adds the missing "ADDA_DL_CH1 DL1_CH2 Switch";
- the UCM crosses DL1 (`ADDA_DL_CH1 ← DL1_CH2`, `ADDA_DL_CH2 ← DL1_CH1`).
No codec patch.

**Static during boot (opensol35):** the amplifier DRV widgets were powered
while idle. A `simple-audio-amplifier` has INL and INR, and we wire one
input per amp; DAPM treats the dangling input pin as an active source, so
both amps ran from card registration on. Fixes:
- **card:** `fully_routed`, plus an "Internal Mic" source widget routed to
  AIN0/AIN2 in DT, so capture still powers;
- **DT:** a pinctrl hog on `&pio` holds GPIO158/159 output-low from
  pin-controller probe until the amp driver takes over.

On opensol37 the amps are off while idle (GPIO158/159 low), on during
playback through PipeWire, and off again when PipeWire suspends the sink.

**Card name:** the DT model is "mt6789-dc1", so it no longer matches
dc-1-pmos' UCM (`conf.d/mt6789-mt6366`, LoudSPK mode, vendor control
names) on the shared root filesystem.

**UCM:** `userspace/ucm2/conf.d/mt6789-dc1/`: HiFi verb, Speaker on hw:0,0,
Mic on hw:0,9.

**Device changes (2026-11-14):**
- UCM installed at `/usr/share/alsa/ucm2/conf.d/mt6789-dc1/`. Undo: remove
  the directory.
- The WirePlumber card profile was switched from "off" to "HiFi"
  (`~/.local/state/wireplumber/default-profile`,
  `alsa_card.platform-sound`). The name is the same on both slots, so
  dc-1-pmos gets HiFi too. Undo: `wpctl set-profile <card> 0`, or delete
  that line.

**Owner check (2026-11-14, opensol37):** no static at all during boot,
"better than the community kernel, which had some static".

**Owner check, L/R through PipeWire with the UCM (opensol37):** the
left-channel tone plays on the left speaker and the right-channel tone on
the right. Stereo is correct.

## Microphones (2026-11-14, opensol37)

UCM Mic on hw:0,9 (UL1 ← ADDA_UL_CH1/2, "Mic Type Mux" = DMIC; the codec's
`mt6358_dmic_enable()` runs).

Raw ALSA levels (S16, 48 kHz):

| Condition | Level |
|---|---|
| Room only | about −72…−76 dBFS RMS |
| Owner talking near the tablet | about −60 dBFS RMS, peaks −46 dBFS |
| 1 kHz tone from the Mac speaker next to it | 1 kHz component −126 → −88 dBFS (+38 dB) |

- Every capture starts with about 1.5 s of exact zeros (DMIC start-up).
- **The mics work.** The level fits a digital mic of about −26 dBFS
  sensitivity at 94 dB SPL with no digital gain; speech at normal distance
  is about 60 dB SPL.
- **PipeWire:** the source volume had dropped to 28% (cubic scale, about
  −33 dB) and was reset to 100%.

**Not yet compared with the vendor driver.** The dc-1-pmos reference run
was invalid: its AFE was already suspended and the codec UL off when the
registers were dumped, so the recording didn't cover the tone (its
recording shows the same start-up zeros). Redo with the dump taken
mid-recording before concluding anything about gain.

**Vendor reference, redone properly (dc-1-pmos, same Mac-tone test).** The
earlier run failed because dc-1-pmos kills background jobs when the SSH
session ends, which killed arecord; this time the session stayed open.

| | Room | 1 kHz tone | Start-up zeros |
|---|---|---|---|
| dc-1-pmos | −75 dBFS | −83…−85 dBFS | yes |
| opensol37 | −76 dBFS | −88 dBFS | yes |

The levels are equivalent; the difference is within placement and timing.
The capture registers match too: the AFE differs only in IRQ and memif
bookkeeping and the MTKAIF sync phase in `AFE_AUD_PAD_TOP`, and the PMIC
differences are dc-1-pmos' playback state. **The mic level is what this
hardware gives without software gain; nothing is missing in our driver.**
Raise it in PipeWire or the desktop if needed.

## Hiss at low volume: hardware volume in the UCM (2026-11-19, opensol107)

- **Owner report:** YouTube at low volume sounds noisy, more on the right
  speaker; a steady hiss.
- **Cause:** the UCM fixed "Headphone Volume" at 18 (+8 dB, maximum) and
  declared no hardware volume, so PipeWire attenuated in software only
  (sink at 0.14 ≈ −51 dB). The analog noise of the codec's headphone stage
  and the speaker amplifiers behind it stayed at full gain while the music
  went down.
- **A/B test (owner listening):** "Headphone Volume" 0 (−10 dB) with the
  PipeWire volume raised from 0.14 to 0.28 (same loudness): hiss clearly
  quieter.
- **Fix:** `userspace/ucm2/conf.d/mt6789-dc1/HiFi.conf` declares
  `PlaybackMixerElem "Headphone"` / `PlaybackVolume "Headphone Volume"` for
  the Speaker device and no longer sets the volume in the verb. PipeWire
  now turns the analog stage down first (volume 1.0 → 18, 0.6 → 5, 0.28 and
  below → 0) and only attenuates in software below −10 dB.
- **Device change:** installed to `/usr/share/alsa/ucm2/conf.d/mt6789-dc1/`
  (previous copy `/var/tmp/HiFi.conf.before-hwvol`; the stray macOS `._*`
  files there were removed), user PipeWire/WirePlumber restarted. Undo:
  copy the old file back and restart them.
- **Left over:** the floor that remains comes from the amplifiers' fixed
  gain; the right speaker (fed from the codec's left output, HPL) may still
  hiss more than the left. Nothing else in software lowers it.

## Review rework (2026-12-17, opensol120, installed)

From a review on 2026-11-22. Series 17 is now 10
patches (`patches/17-mt6789-audio/README.md`):
- **Gate parents from DT (new patch 2):** the audio clock gates take their
  parents from the AFE's own clock inputs (`top_mux_audio`,
  `top_mux_aud_1`, `top_mux_aud_eng1/2`, `top_mux_audio_h`, via
  `clk_parent_data.fw_name`) instead of global MT8186 clock names. The
  per-SoC table of topckgen names is gone; on MT8186 the DT points at the
  same clocks (`CLK_TOP_AUDIO` etc.).
- **Static TDM arrays (patch 3):** the UL7/UL8 DAIs, the channel merger
  and the routes from "TDM IN" moved into `mt8186_memif_tdm_*` arrays,
  registered by `mt8186_dai_memif_tdm_register()` only with `has_tdm`;
  `mt8186_dai_tdm_register()` checks `has_tdm` itself. No more name-prefix
  filtering of `devm_kmemdup` copies. UL7/UL8 are no longer registered on
  MT6789 (they were dead PCMs).
- **Audiosys reset:** `has_audiosys_reset` (MT8186 yes, required as
  before; MT6789 no). The AFE binding forbids `resets`/`reset-names` on
  MT6789.
- **Own card:** `mt6789_mt6366_dai_links[]` and
  `mt6789_mt6366_soc_card_probe()` in `mt8186-mt6366.c`; the Chromebook
  links and probe are untouched. Front ends as before minus Capture_7, in
  the same order, so UCM's PCM 0 (playback) and 9 (capture) stay. ADDA link
  with only `mt6358-sound`, `init = mt8186_mt6366_init`. Back ends: HW gain
  1/2, SRC 1/2, CONNSYS I2S, hostless UL1/2/3/5/6 (I2S2 dropped; it was
  never wired).
- **Card binding:** describes any MT6789 board whose only codec is the
  MT6366 and documents the MTKAIF `pinctrl-names` the driver looks up.
- Not done: the volatile `AFE_AUD_PAD_TOP` read at boot (inherited from
  mt8186, unchanged).

Checks: W=1 of `sound/soc/mediatek/` at every commit, checkpatch (the two
known warnings), dt_binding_check of both schemas, MT8186 Chromebook
`dtbs_check` (only the existing "model is required" card warnings),
DC-1 `CHECK_DTBS` clean; integration diff against opensol119 = only the
audio files.

Test boots of opensol120 (integration e1b117f65, 2026-12-17, twice, slot
b, `-sw-pm` stub; `out/audio-refactor/`), compared with opensol119:
- mixer controls identical (219 lines); audio clock gates under the same
  parents; DAPM: 395 widgets with identical state and paths, only the two
  UL7/UL8 DAI widgets gone; PCMs: Capture_7 gone, the hostless PCMs moved
  from 16–21 to 15–20; AFE DAIs 38 instead of 40;
- acoustic loopback (`/var/tmp/loop.py` on the tablet, copy in
  `out/audio-refactor/`: 1 kHz at −20 dBFS on the speakers through
  PipeWire, recorded with both internal mics, 3 runs, volumes logged:
  sink 0.56, codec "Headphone" −7 dB, PGA 0):

  | kernel | tone (mic 1 / mic 2) | silence floor |
  |---|---|---|
  | opensol119 | −42.9…−45.2 / −43.8…−45.7 dBFS | −74.8…−75.6 dBFS |
  | opensol120 | −43.7…−43.9 / −44.6…−44.9 dBFS | −73.7…−75.0 dBFS |

  Same within the run-to-run spread (room noise). A first opensol120 run
  without the volume log read −46 / −77 dBFS, before and after one s2idle
  cycle (audio works after resume).
- Owner's listening check on a third test boot (L/R, pops, volume steps):
  "everything works". **Installed 2026-12-17 evening** as the daily kernel
  (opensol119 = previous).
