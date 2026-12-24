# Hardware video decode

**Status 2026-11-18 (late): done.** H.264, HEVC, VP9, VP8 and MPEG-2 decode
in the kernel through the V4L2 stateless API (mainline mtk-vcodec + one
firmware-less backend per codec on shared code, series 23,
`patches/23-mt6789-vdec/README.md` has the per-suite results and what
fails). Installed since opensol101 (2026-11-18 night); the daily kernel is
**opensol113** since 2026-11-20 (same decoder source). Hot-swap tools
default to opensol113. Playback power: +0.16 W for 1080p30 (below).

- Conformance (fluster, GStreamer `v4l2sl*dec`): H.264 JVT-AVC_V1 129/135,
  JVT-FR-EXT 48/69 (interlaced, MBAFF, monochrome, High 10; the rest is
  FMO/ASO, SP, 4:2:2: not in the hardware or the API), VP8 61/61, VP9
  303/305 as installed (+ profile 2 and resolution changes on inter frames;
  profile 1 is not in the hardware), **276/305 expected after the review
  rework of 2026-11-24**, which drops VIDIOC_REMOVE_BUFS (below), HEVC
  142/147 (Main and Main 10), MPEG-2 frame and field pictures within IDCT
  tolerance. Up to 4096x2304.
- **Review rework (2026-11-24, not yet on the tablet):** buffer-size checks
  for every buffer a picture uses, a `try_ctrl` for the control values that
  reach registers, the S_FMT busy fix and the interrupt fix as `Fixes:`
  patches first, REMOVE_BUFS and `dma_bits` dropped, VP9 layouts shared with
  the LAT driver, binding/DT corrections. Details and what must be re-tested:
  `patches/23-mt6789-vdec/README.md` ("Review rework", "Testing").
- Speed (`perf.py`): ~300 fps 1080p H.264; 4K H.264 64, HEVC 73-82, VP9 53
  fps. Fuzzing, 8 concurrent decodes, suspend in the middle of a decode:
  clean. v4l2-compliance 57/57.
- MPEG-2 field pictures: fixed 2026-11-18 (night), installed with
  opensol101; see "MPEG-2 field pictures, solved" below.
- Power: 1080p30 H.264 playback costs **+0.16 W (+38 mA)** over the still GNOME desktop (2026-11-20, opensol109, `scripts/tools/video-power.sh 180 2 dmabuf`: 2.76 → 2.92 W, both rounds within 0.003 W; `v4l2slh264dec` → zero-copy MM21 dma-buf → `waylandsink` fullscreen, 0 frames dropped, CPU 3 % of 8 cores, GPU at its 390 MHz floor; GNOME fixed 120 Hz, VRR not engaged; white front light at 4095, which dominates the absolute figures). CPU conversion to linear NV12 instead: 13 % CPU (not power-measured). `out/power/video-dmabuf-20261119-1058.tsv`. Owner: the zero-copy picture looked right (MM21 dma-buf displayed correctly by mutter).
- Kernels on the way: opensol93 (H.264 only, morning); opensol98 (all
  codecs and DT regions, test boot), opensol99 (+ wait fix, H.264 list
  slots, MPEG-2 fields), opensol100 (+ shared-code refactor, integration
  06a74e902), opensol101 (+ MPEG-2 field fix, integration de65687b2): each
  test-booted with `regress.sh` on the booted kernel.

## Codec backends (2026-11-18, evening)

Everything below was found with the hot-swap loop (`scripts/tools/vdec/
vdec-swap.sh N`: the decoder module from the generator, renamed
`mtk-vcodec-decN`, swapped in on the running kernel; no reboots) and the
register-level sources listed below.

- **The done interrupt works for every codec.** SPI 458 fires once per
  picture (counted in /proc/interrupts: 5 interrupts for 5 VP9 frames).
  Mainline's handler acknowledges MISC +0xa4 and wakes the context, which is
  why polling MISC +0xa4 bit 16 after the H.264 picture-finished flag saw it
  only "for 345 of 900 pictures": the handler had usually cleared it already.
  All backends sleep on the context's wait queue (interruptibly, since the
  handler's wake-up is `wake_up_interruptible()`: see "Interrupt wait bug"
  below) in 20 ms slices, with the stall detection between slices (H.264
  and VP8 also accept their picture-finished flags in case an interrupt is
  missed); the loop is `vdec_hw_wait()` in `vdec_req_hw_common.c`.
- **Per-codec sub-block power-down masks** (MISC +0xc8/+0xcc/+0x178, clock
  select +0x84): H.264 0xfff7/0x51e30182/0xfffffe60/2, VP8
  0xff7f/0x71201102/0xfffffffb/1, VP9 0xfdff/0x71e31182/0xfffff041/2, HEVC
  0xfeff/0x77e30180/0xfffdfa60/2, MPEG-2 0xfffe/0x7f6a11df/0xfffffffb/1 (the
  vendor library's values).
- **VP8:** first decode bit-exact; reference chroma through YC_SEP and MC
  +0xb64/+0xb68/+0xb6c (last/golden/altref; the H.264 P-list chroma table
  slots 1-3), as guessed from the H.264 layout.
- **VP9:** the hardware parses the compressed header on command, but
  software forward updates + upload work (the tile decoder doesn't need the
  bool decoder to have run over the header). Symbol counts by WDMA (VP9 +0x1dc
  .. +0x1ec). 4096x2304 decodes although the stock library limits itself to
  4096x2176. 10-bit: MT2110T with MC +0xcec, PP +0xb8c, PP +0xb90 = 1.
- **HEVC:** first decodes bit-exact (x265 I/P/B with TMVP). SPS +0xa8 bits
  22:20 take log2 of the *maximum* PCM block size (LDVT's name was right, the
  stock library's helper notes wrong); with the difference, the IPCM vectors
  fail and leave state that breaks the next vectors. Main 10 = MT2110T as VP9.
- **MPEG-2:** the motion compensation unit writes the output itself (no
  post-processor); MC +0x90 (ADDRSWAP) = 3 or 4 selects MM21 for its writes,
  MC +0x768 (NBM_CTRL) = 3 makes it read MM21 references from the legacy
  slots R1/R2, = 4 from the H.264 list tables instead (both work). The new
  MC +0x850/+0x854/+0x858 output registers have no visible effect. Field
  pictures: see "MPEG-2 field pictures, solved" below. MPEG-1 isn't
  expressible in the V4L2 API. Conformance checked against the ISO reference
  decoder (`scripts/tools/vdec/mpeg2-conf.py`; `mpeg2decode` cross-built for
  the tablet in /var/tmp/vdec/bin).
- **VP9 resolution changes on inter frames** (vp90-2-21-resize_inter_*,
  vp90-2-05/18-resize): the hardware side (reference scale factors, steps,
  sizes, RRF block sizes, per-reference pitch) was right from the start; what
  was missing is V4L2: GStreamer only follows a mid-stream size change
  without stopping the stream if the driver has VIDIOC_REMOVE_BUFS (it adds
  buffers of the new size and removes old ones). With it, downscaled
  references were bit-exact but the first frame *larger* than its LAST
  reference was garbage: GStreamer removed that reference buffer right after
  queuing the request that still used it (it was no longer in its DPB), so
  the timestamp lookup failed. The driver's REMOVE_BUFS then first let the
  queued requests decode (polled `v4l2_m2m_num_src_bufs_ready`, 500 ms
  bound). Per-reference pitch: buffers of the old size have the old stride,
  kept per CAPTURE buffer.
  **Dropped 2026-11-24 (review blocker):** the poll ran under the
  device-wide `dev_mutex` (every decoder instance stalled), ignored its
  timeout, and `dev-stateless-decoder.rst` allows exactly what GStreamer
  does ("the driver will increase the reference count of all the resources
  associated with reference frames", so the client may close them after
  queueing). A conformant driver would have to keep every referenced
  buffer's memory alive itself; that needs vb2/m2m support (a removal that
  waits for, or pins, the buffers that queued requests reference), to be
  proposed on linux-media separately. **Cost until then:** GStreamer stops
  the stream at such a change and reallocates, the frames after it lose
  their references: VP9-TEST-VECTORS 276/305 instead of 303/305 (the 24
  `vp90-2-21-resize_inter_*`, `vp90-2-05-resize`, `vp90-2-18-resize`,
  `vp90-2-22-svc_1280x720_3`; measured before REMOVE_BUFS existed,
  `out/vdec/regress-vc33/summary.txt`). Players that reallocate on a size
  change see a glitch at the change, as on any driver without REMOVE_BUFS.
  The backend still handles references of another size and pitch (and now
  checks them against their own size and the spec's scaling limits).
- **H.264 10-bit (High 10, FREH10-1/2):** as VP9/HEVC (VLD_TOP +0x100 depth,
  MC +0xcec, PP +0xb8c = 1, PP +0xb80 bit 2 cleared, luma ×5/4) but PP
  +0xb90 = 0: MT2110R, which mtk-vcodec already picks for H.264. Bit-exact
  on the first try.
- **Interrupt wait bug, found by the throughput measurement (2026-11-18):**
  mainline's IRQ handler wakes the context with `wake_up_interruptible()`,
  the backends slept in `wait_event_timeout()` (uninterruptible), so the
  interrupt never woke them: every picture waited out its 20 ms stall slice
  and then found the condition set. Correct output, but ~40 fps at most.
  Now `wait_event_interruptible_timeout()` (as mainline's
  `mtk_vcodec_wait_for_done_ctx()`). `scripts/tools/vdec/perf.py`
  (GStreamer → fakevideosink, no frame copies; ffmpeg testsrc2 + noise
  streams, 30 fps), before → after:

  | stream | before | after | CPU (one core) |
  |---|---|---|---|
  | H.264 1080p 8 Mb/s | 38 fps | 312 fps | 47 % |
  | H.264 1080p (long1080, x264) | ~40 | 293 | 43 % |
  | H.264 4K 25 Mb/s | – | 67 | 59 % |
  | VP8 720p | – | 217 | 42 % |
  | HEVC 4K 25 Mb/s | 35 | 81 | 38 % |
  | VP9 4K 25 Mb/s | 35 | 53 | 62 % (software probability adaptation) |

  Power: not measured yet (needs the tablet on battery, USB unplugged:
  `scripts/tools/power-sample.sh` with a playback running).
- **Robustness (2026-11-18, opensol98 + hot-swapped modules 40/41):**
  - `scripts/tools/vdec/fuzz.py CODEC N SEED` (on the tablet): mutated
    conformance vectors through GStreamer, kernel log and a clean re-decode
    checked after each. Seed 1 found a real H.264 bug: entries past the end
    of the reference lists were never written, so a damaged ref_idx made
    the MC read a stale address (IOMMU read faults at e.g. 0x1ffe0c000,
    larb 4 port 0; with a freed buffer, it could read other memory). Now
    every list slot (32 MC, 16 frame / 32 field AMV entries) holds a real
    picture's buffers; the picture-number table (AVLD +0xa8/+0x128/+0x1a8,
    what list modifications search) stays as long as the list: duplicates
    there broke the MR*_BT/TANDBERG vectors and FRExt2_Panasonic_C. Then 150 runs per codec, seed 100: no kernel messages, no
    timeouts, every clean re-decode bit-exact (out/vdec/fuzz/). A fuzz "timeout"
    can be GStreamer's: a corrupted WebM (seed 7, run 22) hangs
    `matroskademux ! vp9parse ! fakesink` without any decoder.
  - `scripts/tools/vdec/stress.sh concurrent`: 8 decodes at once (4K H.264,
    VP8, VP9 1080p and tiles, HEVC incl. Main 10, MPEG-2, 3 rounds) next to
    the long 1080p H.264 one: all bit-identical to their solo decodes.
  - `stress.sh suspend N`: s2idle (rtcwake) in the middle of the long
    decode; the output stays bit-exact (18 of 18 cycles with the series as is).
    No system sleep callbacks are needed: the decode workqueue is
    `WQ_FREEZABLE`, so freezing waits for the picture in progress and starts
    no new one before devices suspend. Adding `v4l2_m2m_suspend()` (tried as
    a patch 11) was wrong: when the freezer had held back an already
    scheduled job, it waited for that job forever and the watchdog reset the
    tablet (2 of 21 cycles; found with `no_console_suspend` +
    `/sys/power/pm_print_times`: `mtk_vcodec_dec_suspend` never returned).
  - v4l2-compliance -m /dev/media0 (opensol98): 57/57, no warnings
    (streams H.264 only; the control tests cover every codec).
  - Dev-tool lesson: the hot-swap shim (`dev-regions.py`) changes the
    decoder device struct; on a kernel with the full series it made the
    swapped module take a spinlock at the wrong offset (oops in
    `mtk_vcodec_set_curr_ctx`). `vdec-mod.sh` now applies it only for
    opensol93.
- **MPEG-2 field pictures, solved (2026-11-18 night).** The hardware was
  never the problem: **the driver took the wrong field for the second
  one.** It derived "second field" as hantro does, from the parity and
  `TOP_FIELD_FIRST`; but `top_field_first` is 0 in every field picture
  (13818-2 6.3.10), the order of the fields is their order in the stream.
  So in a top-first stream (the tcela vectors) the first field was decoded
  in second-field mode (predicting from a field that didn't exist yet) and
  the second without it. sony-ct3 came out right by accident (its first
  I/P frame has no forward reference, so the current frame stood in for
  it; its other one is bottom-first, where the old rule was right), which
  looked like "works after an I field, fails after a P field". Now `second = field picture && !m2m_ctx->new_frame`: the m2m
  core's flag for an OUTPUT buffer that continues the held CAPTURE buffer.
  - Arrangement, as the vendor library and LDVT: I and P pictures are
    written through slot R2 (OPBUF 1, R1 = forward, R2 = current), B
    pictures through the B slot; MC +0x20 = 1 for the second field of an
    I or P frame. A first field written through R2 leaves the other
    field's lines alone (checked with pre-filled buffers); the B slot for
    first fields (the previous workaround) gives identical output, the
    "damage" seen before was the mislabelled field itself.
  - The research reference had the vendor library's two cases swapped
    (its handle flag at +0x24f is 1 while the *first* field is programmed):
    since corrected. The library does nothing
    special for first fields; for a P second field it puts the forward
    frame in the forward slot only if the first field was P (after an I
    first field both slots hold the current frame).
  - Results (worst-frame luma PSNR against the ISO reference, before →
    after): tcela-8 7.7 → 61.1, tcela-9 5.9 → 53.6, tcela-10 16.6 → 63.7,
    sony-ct4 22.1 → 63.7, sony-ct3 65.4 (unchanged), sony-ct1 23.7 → 42.8,
    sony-ct2 24.6 → 46.1 dB; the other 30 vectors unchanged
    (`out/vdec/mpeg2-conf-vc5.txt`). tcela-9 is IDCT drift (one I frame,
    then 120 P fields: 66.9 dB falling evenly to 53.6, largest pixel error
    3), and so is `att` (131 P frames after one I, 66.8 → 46.6 dB, largest
    error 5; examined now).
  - **sony-ct1/ct2: GStreamer passes stale quantiser matrices.** These
    streams repeat the sequence header with other matrices. For the
    pictures between such a header and the next quant matrix extension,
    GStreamer 1.28.7 (`mpegvideoparse ! v4l2slmpeg2dec`) still passes the
    matrices of the last extension: sony-ct1 pictures 45 and 61 (of 77,
    counted from 0 in decode order), sony-ct2 pictures 8–11 (of 30). Found by logging the
    control's matrices per picture and comparing with a parse of the
    stream; every other picture gets the right matrices and is within 62 dB,
    the errors (≤ 25 per pixel, spread over the picture) start exactly at
    those pictures and end at the next I picture. Userspace, not the driver.
  - How it was found: a temporary debug build of the backend with module
    parameters (per field class: output slot, slot contents, FWDP,
    second-field mode; stop after picture N; pre-fill the CAPTURE buffer;
    per-picture log), hot-swapped once and driven from the Mac. The first
    logged run showed `flags` without `TOP_FIELD_FIRST` on a top-first
    stream.
  - Tools: `scripts/tools/vdec/m2fld.py` (on the tablet: per-frame,
    per-field luma PSNR against the ISO reference). **Run the tablet's
    Python tools as `python3 -I` from another directory:** `/var/tmp/vdec`
    has a `bisect.py` (a prototype tool) that shadows the standard module
    and breaks `tempfile`/`random` imports.
- **MPEG-2 field pictures, second round (2026-11-18 late; superseded by
  the entry above: every observation here came from the swapped field
  labels).** Facts as recorded then:
  written through slot R2 (OPBUF 1), an I field or a first P field damages
  the opposite field; through the B slot (OPBUF 4, BY1/BC1) it is right. A
  second P field written through R2 in second-field mode (MC +0x20 = 1,
  R2 = current) predicts correctly **after an I first field** (sony-ct3, 65 dB
  on every field, before and after) but **after a P first field** it destroys that first
  field (tcela-8 frame 1 top 65 → 10.7 dB); without second-field mode, or
  through the B slot, it mispredicts (its lines stay at exactly 24.0 dB
  whatever R1/R2/FWDP say, so it reads the wrong field or isn't written).
  No effect: R1/R2 swapped with FWDP = 1, R2 = current for first fields,
  DECFLD off, half-height UMV clamp; ADDRSWAP 4 = 3, other ADDRSWAP values
  aren't MM21. The driver now uses the best combination (B slot except
  second P fields): sony-ct3 stays conformant; worst-frame PSNR
  sony-ct1 21.7 → 23.7, ct2 22.9 → 24.6, ct4 19.0 → 22.1, tcela-8 5.3 → 7.7,
  tcela-9 5.1 → 5.9, tcela-10 7.9 → 16.6 dB: better, still wrong. Next ideas: what else differs
  between a first I and a first P field (the MV buffer? MC +0x5e4 MODE_CTL,
  +0x80c bit 20, +0x834 from LDVT's list), or decode the two fields of a
  P frame as LDVT's "Field compact mode" (ADDRSWAP 8) and convert.
- **Interlaced H.264:** field pictures need, per list entry, one parameter
  word (not two), the *_FLD bits, field PicNums (2*FrameNumWrap + same
  parity), and for fields CurrPicNum = 2*frame_num+1 / MaxPicNum doubled
  (MR6-8_BT_B). Per reference, bits 18/19 of the parameter word say whether
  it was decoded as an MBAFF frame / a field; kept per CAPTURE buffer.
  Monochrome: the hardware writes luma only; the driver fills chroma with
  0x80.
- **Development loop details:** `vdec-mod.sh` builds only the decoder module
  (the common module stays). On the installed opensol101 (the default
  BUILD) it is built as is. Only for opensol93, whose DT lacks the new
  regions, `patches/debug/vdec-dbg/dev-regions.py` maps them, aliases the
  HEVC region index onto the unused `hwq` slot (that kernel's common module
  has the old device struct) and drops its 4K restriction; never on a kernel
  with the full series (it shifts the device struct: oops).
  MODULE_UNLOAD is off: every load needs a new N; a reboot returns to the
  installed module.

## Driver tests (2026-11-18)

- Test kernels: `patches/debug/vdec-dbg/make-test-branch.sh` (adds only the
  vdecsys `CLK_IGNORE_UNUSED` safety commit), kbuild, `boot-trials.sh`. The
  driver (`mtk-vcodec-dec`) loads by itself (`/dev/video0`, "MT6789 video
  decoder").
- On the tablet (installed 2026-11-18 for this: `apk add gstreamer-tools
  v4l-utils`; undo with `apk del`): fluster in `/var/tmp/vdec/fluster`
  (vectors in `resources/`, 240 MB):
  `python3 fluster.py -ne -tsd test_suites/h.264 -r resources -o /var/tmp/vdec/fl-out run -d GStreamer-H.264-V4L2SL -ts JVT-AVC_V1 -j 1 -t 60 -s`.
  Results in `out/vdec/fluster-*.txt`.
- Single streams: `gst-dec.sh IN.h264 OUT.yuv` on the tablet,
  `scripts/tools/vdec/yuvcmp.py W H OUT.yuv REF.yuv` on the Mac (GStreamer
  pads I420 chroma rows to 4 bytes: unpad first when the width/2 isn't a
  multiple of 4).
- To run the prototype on a driver kernel: unbind `16025000.video-codec`
  from `mtk-vcodec-dec`, insmod a debug module built for that kernel under a
  new name (`NAME=opensol_vdec_dbgN`), `VDEC_DBG=opensol_vdec_dbgN`.
- What the suites and the fuzzing found is in the series README ("Bugs the
  tests found"). Hardware facts learned on the way:
  - **YC_SEP, MC +0xb5c bit 0:** reference chroma from the per-reference
    chroma tables; without it the MC uses reference luma + the *current*
    picture's CbCr offset.
  - **Strides:** MC +0x22c (PP_MB_WIDTH) = output stride, MC +0x980
    (PIC_W_MB) = reference stride, in macroblocks of the buffer width.
  - **The done interrupt fires under the driver** (status bit 16, as
    mainline expects), for some pictures only (345 of 900), after the
    picture-finished flag.
  - Corrupt bitstreams stop the decoder mid-picture without an error flag;
    the macroblock position stops moving.

## Register-level sources (found 2026-11-18)

1. **MediaTek LDVT vdec driver** (hardware verification; "Dual BSD/GPL",
   no per-file headers; shipped in vendors' GPL kernel releases). The most
   complete copy is MT6795's (Helio X10, `CONFIG_CHIP_VER_CURR` =
   `CONFIG_CHIP_VER_ROCKY` = 120): `nofearnohappy/kernel_6.0_hermes`,
   `kernel-3.10/drivers/misc/mediatek/vdec/` (`hal/vdec_hal_if_h264.c`,
   `hal/vdec_hw_h264.c`, `hal/vdec_hw_common.h` with ~1400 register
   names; also H.265, VP8, VP9, MPEG, ...; `verify/` has a bitstream parser
   and the decode loop). Other copies: MT6735
   (`profglavcho/mt6735-kernel-3.10.61`, `drivers/misc/mediatek/vdec/`),
   MT6589/MT6595/MT6752/MT8127, MT8173 (`mt8173-dev/android_kernel_amazon_sloane`).
   Its ROCKY layout, relative to 0x16020000: VLD +0, VLD_TOP +0x800, MC
   +0x1000, AVC_VLD +0x2000, MV +0x3000, PP +0x4000, MISC +0x5000, BS2
   +0x6800, HEVC_VLD +0x8000, GCON (vdecsys) +0xf000 = **MT6789's factory DT
   layout** (the older chips put MISC at +0 and shift the rest by 0x1000).
   Use it as documentation; write new code (no copying into upstream code).
   Reading it: run `unifdef` with the ROCKY values to drop the other chips'
   branches.
2. **The stock decoder library's register writes**, for the few values that
   differ on the MT6789 from the older chips LDVT covers.
3. **Daylight's vendor kernel** (`makedaylight/android_kernel_5.10_daylight_mt6789`,
   branch `daylight/mt6789_t_13.0_daylight_dc_1`): `mtk-vcu` (the daemon's
   `/dev/vcu`: register mmap, IOMMU buffers, GCE, IRQ waits) and the VCU-era
   `mtk-vcodec`. Facts from it:
   - **Addresses:** the decoder takes 32-bit addresses; larb 4's IOVAs are in
     the IOMMU's region 1 (4-8 GiB) and the vendor ORs in bit 32 for the
     IOMMU ("iommu-padding"). So program the low 32 bits of the IOVA.
   - **IRQ:** MISC +0xa4: status bit 16 = decode done; ack by setting bits
     0 and 4, then clearing bit 4 (as mainline's mtk-vcodec does). VDEC_SYS
     +0 bit 4 = hardware active.
4. Mainline mtk-vcodec itself touches only a few registers (VP8 reset and
   segment table, the IRQ ack).

## The H.264 flow (LDVT, single core)

1. Reset: VLD +0x108 (WO_VLD_SRST) = 0x101, MISC +0x84 (SYS_CLK_SEL) = 2,
   MISC +0x0 (PDN_CTRL) low bits 0xff0, VLD +0x108 = 0.
2. AVC_VLD +0x268 timeout, +0x280 error mask.
3. Barrel shifter: VLD +0xb4/+0xb8 = bitstream start/end >> 6, +0xb0 read
   pointer, +0x110 write pointer, AVC_VLD +0x28c reset-sum pulse, VLD +0x8c
   = INIFET (bit 20), wait VLD +0xe8 bit 0, then INIBR (bit 23), then skip
   to the byte. Bits come from AVC_VLD +0x0 + 4n (peek/shift n); Exp-Golomb
   values directly from AVC_VLD +0x23c (ue) / +0x240 (se).
4. SPS / PPS / slice header into AVC_VLD SPS, PPS_1, PPS_2, SHDR_1, SHDR_2
   (plain bit fields of the syntax elements, i.e. what V4L2's stateless
   H.264 controls carry), VLD_TOP picture size in MBs; scaling lists,
   reference lists; reordering and prediction weights are parsed by the
   hardware itself on command.
5. Output: MC/PP writeback (Y >> 9, C >> 8), MV write address, VLD and PP
   wrapper work buffers, VLD_TOP total MBs and pixel size.
6. Start: AVC_VLD +0x238 (RW_AVLD_PROC) = 1; done = IRQ (or polling the
   AVC_VLD state register); errors from the error-info register.

The headers are read through the hardware's bit reader, as the MT8186 SCP
firmware does too: a stateless kernel driver positions the reader at the
slice and lets the hardware parse what it parses itself.


## Bring-up on the DC-1 (2026-11-18)

DT (in `patches/make-dts-m2.py`, "video decoder"): the VDEC power domain
under DISP, the vdecsys clock controller, larb 4 behind the multimedia IOMMU
(region 1), and the decoder node (`mediatek,mt6789-vcodec-dec`, disabled
until a driver exists). The kernel drivers needed nothing new: series 02
(vdecsys clocks), 04 (VDEC domain data), 11 (larb 4 ports and region) cover
it.

- **opensol84** (test boot 2026-11-18, OK, TE 236, no IOMMU faults): larb 4
  bound to the IOMMU, the decoder in IOMMU group 1, the debug module
  (`patches/debug/vdec-dbg/`) bound it and powered the decoder; registers
  read fine (vdecsys +0 = 0x111: VDEC CKEN/ACTIVE/CKEN_ENG on; MISC
  power-down registers +0xc8/+0xcc = 0xffffffff, i.e. all sub-blocks gated
  until the reset sequence; VLD/AVC_VLD/MC read 0 while gated).
- **Power-off timeout without subsystem clocks:** opensol84 gave the VDEC
  domain only `vdec_sel` and put vdecsys itself in the domain with runtime
  PM. Once larb 4 had been used, every power-off failed with -ETIMEDOUT in
  `scpsys_power_off_internal()` (genpd counts them as "Rejected"; the SPM
  showed VDEC still on): the bus-protection handshake needs the larb/VDEC
  gates running. The vendor DT and mainline MT8186/MT8192/MT8195/MT8188
  give the domain vdecsys' gates as subsystem clocks and vdecsys no power
  domain; the DT now does the same.
- **Settled 2026-11-18 (owner at the device): reading vdecsys with VDEC off is safe.**
  opensol93 (integration, no debug commit) booted: `clk: Disabling unused
  clocks` at 1.86 s with VDEC off, display fine (TE 236), `clk_summary` read
  with VDEC off fine, 1080p decode bit-exact. The `CLK_IGNORE_UNUSED` test
  commit (`make-test-branch.sh`) is no longer needed. Earlier note:
- **That model reads vdecsys in `clk_disable_unused()` while VDEC is off**
  (mainline's siblings do so on every boot). Not yet tested on MT6789: the
  test kernels (`patches/debug/vdec-dbg/make-test-branch.sh`) mark the
  vdecsys gates `CLK_IGNORE_UNUSED`. One boot without that flag, with the
  owner at the device, settles it.
- **An unbound decoder node blocks the power controller's `sync_state()`**
  ("sync_state() pending due to 16000000.video-codec"), so genpd keeps
  every boot-on domain powered. Hence `status = "disabled"` in the
  generated DT; test kernels enable it and the module must be loaded.

- **opensol85** (= the DT above + the debug commit; test boot 2026-11-18 OK,
  TE 236): VDEC powers off cleanly after use (68 cycles, 0 rejected).
- **First hardware decode, 2026-11-18: bit-exact.** One 320x240 IDR slice,
  both CAVLC (baseline) and CABAC (main), decoded by `vdec.py h264` with the
  LDVT flow and the MT6789 constants (reset, barrel shifter, DecStart);
  output in MM21 (luma 16x32 / CbCr 16x16 tiles), **PSNR infinite against
  ffmpeg** (identical bytes; only the 16 padding rows untouched). The
  hardware's own slice-header parse through the bit reader (ue/se at AVC_VLD
  +0x23c/+0x240) matched the software parse field for field. Decode time
  0.17 ms for 300 macroblocks (polling AVC_VLD +0x278 bit 31). No IOMMU
  faults: the low-32-bit addresses in region 1 work as the vendor kernel
  implies.
- **P frames, 2026-11-18: bit-exact.** IPPPPPPP streams (one reference,
  one slice per picture) decode identically to ffmpeg: 320x240 CAVLC and
  CABAC, and 1280x720 CABAC (I frame 1.97 ms, P frames ~0.9 ms on
  `testsrc2`). Per picture, as LDVT `vVDecSetPRefPicList` +
  `vVDEC_HAL_H264_InitPRefList` / `SetPRefPicListReg` / `SetPOC` before the
  SPS/PPS/SHDR writes: MC +0x564 = 0, AVC_VLD +0x228 = 1 (reset picture
  numbers, wait for bit 0 to clear), +0xa0 MaxFrameNum, +0xa4 current
  frame_num; per list entry i: MC +0x3dc+4i reference Y address, **MC
  +0xb60+4i reference C address (new on MT6789; the stock library writes
  it, LDVT derives C from the CbCr offset)**, AVC_VLD +0xa8+4i PicNum, MV
  +8i / +8i+4 parameter words (bit 21 top-POC <= bottom-POC, bit 22+ 2x
  DPB slot (+1 for the bottom field)); MV +0x200/+0x204/+0x208 current POCs.
  The hardware parses ref_pic_list_modification itself (AVC_VLD +0x22c = 1,
  wait until it reads 1).
- **Reference layout:** MC NBM_CTRL (+0x768) bits 2:0 must be 3 or 4 for
  MM21 references (0-2 and 5-7 give garbage P frames; the I frames, i.e.
  the PP output, are MM21 regardless). MC +0x90 (ADDRSWAP) doesn't matter
  for this. LDVT's verification value (ADDRSWAP_DDR3 = 2) is wrong here.
- **B frames, multi-slice, High profile, 2026-11-18: bit-exact.** The
  prototype (`vdec.py h264`) now decodes I/P/B pictures with a sliding-
  window DPB plus short-term MMCO, POC types 0 and 2, and one or more slices
  per picture. Everything below matches ffmpeg byte for byte (all frames,
  display order):
  - IBBP with 2 references, spatial and temporal direct;
  - x264 with B-pyramid (B references, MMCO), implicit bi-prediction
    weights, 3 references, High profile 8x8 transform, explicit weighted P
    (the hardware parses pred_weight_table() on command: MISC +0xf0 |= 1,
    AVC_VLD +0x230 = 1, wait until it reads 1);
  - 4 and 8 slices per picture (320x240, 720p);
  - 1920x1080 x264 defaults (High, cropped from 1088): I 4.3 ms, P ~2 ms,
    B ~2.8 ms per frame (testsrc2).
  B lists (LDVT `SetBRefPicListReg`, frames): per entry i, list 0 Y at MC
  +0x45c+4i, list 1 Y at MC +0x4dc+4i, **C at MC +0xbe0+4i / +0xc60+4i (new
  on MT6789)**, PicNums at AVC_VLD +0x128+4i / +0x1a8+4i, parameter words
  (as for P plus the reference's POC in bits 17:0) at MV +0x80+8i /
  +0x100+8i, list 1's co-located MV buffer at MV +0x180+8i (>> 4; +4 for the
  bottom field). The lists are built in software (8.2.4.2.3, including the
  list-1 swap); the hardware applies ref_pic_list_modification itself.
- **Multi-slice pictures need one start per picture:** with all of the
  picture's slice NALs in the bitstream buffer (start codes between them),
  the hardware decodes the later slices, headers included, by itself.
  Starting it again per slice (the stock library's `handleSLICENALU` does
  reset + init + DecStart per slice NAL, but for its own buffer handling)
  re-decodes from that slice into macroblock 0.
- **Completion:** AVC_VLD +0x278 bit 31 = picture finished. MISC +0xa4 bit
  12 (write 1 to clear) and +0x278 bit 0 are set at the end of the *first
  slice* already.
- **Not done yet:** interlaced (field pictures, MBAFF), long-term
  references, scaling matrices (the upload is known: VLD +0x260/+0x264 via
  LDVT `WriteScalingList`), the stock library's UFO compression, error
  handling. VP8/VP9/HEVC have LDVT HALs too.
- **Interrupt: exists, trigger unknown.** During the 2026-11-18 session the
  debug module's handler ran twice, with MISC +0xa4 = 0x10000 (bit 16 =
  mainline's `MTK_VDEC_IRQ_STATUS_DEC_SUCCESS`), somewhere in the B-frame /
  multi-slice / skip experiments; repeating each of those didn't reproduce
  it. So the line is wired and the status bit is mainline's; what arms it
  is open. Until then a driver can poll AVC_VLD +0x278 bit 31 (a 720p frame
  takes 1-2 ms). Earlier findings: SPI 458 (GIC INTID 490, level) never
  pends: not with any single bit of MISC +0xa4 set before the start, not
  with the MT6789-specific MISC/SYS writes left out; no other SPI pends or
  fires during a decode either. MISC +0xa4 bit 12 is set by the hardware at
  the end of a decode (write 1 clears it), where mainline/vendor expect bit
  16. Bits 0-1, 4-5, 8-9, 20-28 of +0xa4 are read-write, the rest read 0.
  The vendor kernel and library enable nothing else, so the gate is
  probably in a block neither touches by name (VDEC_BASE 0x16000000 reads
  all zero; vdecsys +0x18). Polling works meanwhile.
- **The MT6789 write sequence matters:** leaving out MISC +0xc8/+0xcc/+0x178
  (power-down/DCM of the sub-blocks) stops the decode (gated blocks read 0).

### Experiment loop

1. `patches/debug/vdec-dbg/make-test-branch.sh` (container) → commit;
   `scripts/opensol kbuild <commit> ... -opensolNN opensolNN`; build the
   module: `make -C /work/wt/dts O=/work/build/opensolNN
   M=/work/mod/vdec-dbg modules` (copy the directory there first).
2. One test boot (`boot-trials.sh opensolNN 1 --stub
   /work/out/dtbswap-trace-sw-clk.bin`), then `insmod
   /var/tmp/vdec/opensol_vdec_dbg.ko` on the tablet.
3. `sudo python3 /var/tmp/vdec/vdec.py probe` (register dump) or
   `vdec.py h264 IN.h264 OUT.bin`; on the Mac `scripts/tools/vdec/mm21.py
   OUT.bin REF.yuv` compares with ffmpeg's decode (test streams:
   `out/vdec/i320-{baseline,main}.h264` + `.yuv`, from ffmpeg's
   `testsrc2`, one IDR slice each).
4. Afterwards put the installed kernel back: `scripts/tools/reinstall-slot-b.sh
   device-data/backups/boot_b-uboot2-opensol83.img 7.4.0-rc2-opensol83+`.

## The MT6789 decoder (findings 2026-11-15)

From the factory DT (`device-data/factory/vendor_boot_a-base.dts`,
`vdec@16000000`, `mediatek,mt6789-vcodec-dec`):

- One decoder: VDEC_BASE 0x16000000, VDEC_SYS 0x1602f000, VLD 0x16020000,
  MC 0x16021000, MV 0x16023000, MISC 0x16025000; IRQ SPI 458; clock
  `CORE_MT_CG_VDEC0` (vdecsys); IOMMU larb 4 ports; DVFSRC vcore supply;
  EMI interconnect paths.
- Infrastructure, from the factory DT: power domain scpsys #8 (**already in
  our series 04** as `MT6789_POWER_DOMAIN_VDEC`), clock block `vdecsys` at
  0x1602f000 (series 02), SMI **larb 4** at 0x1602e000 (same power domain;
  clocks vdecsys 0 and 5) with IOMMU ports 0x10080–0x1008b, and its GCE
  events for the vendor's command-queue path.
- Formats in its rate table: MPEG-1/2/4, H.263, H.264, HEVC, HEIF, VP8,
  VP9, AV1.
- **Same layout as MT8186's** (mainline `mt8186-vcodec-dec` at 0x16000000
  with its core at 0x16025000; IRQ SPI 343 there), so the owner's
  observation that the register maps match holds as far as the DT shows;
  MT6789 adds formats (HEVC, AV1).
- **Vendor driver model: VCU**, not a co-processor. `vcu@16000000`
  (`mediatek-vcu`) hands decoding to a closed userspace daemon on the
  application CPU, which programs the hardware through GCE (CMDQ) events
  (`vdec_pic_start`, `vdec_decode_done`, ...). The VCP (`vcp@1ec00000`) is
  present but `vcp-support = <0>`. So there is no MT6789 decoder firmware to
  reuse.

## Can mainline's MT8186 path (SCP firmware) be borrowed?

Mainline drives MT8186's decoder through the SCP co-processor running
`mediatek/mt8186/scp.img` (linux-firmware). Checked 2026-11-15 (ELF
headers and strings only):

| firmware | CPU | SRAM use | decoder it drives |
|---|---|---|---|
| mt8186/scp.img | **ARM** (Cortex-M, ChromeOS EC `chip/mt_scp/mt818x`) | 0x0–0x3c000 | single-core, = MT6789's layout |
| mt8192/scp.img | RISC-V | to 0x105ffdb0 (1 MiB) | LAT + core |
| mt8195/scp.img | RISC-V | to 0x105c0000 (768 KiB) | LAT + core |

MT6789's SCP (`scp@10500000`): **dual-hart RISC-V**, 768 KiB SRAM, config
at 0x10724000 (clock 0x10721000, core0 0x10730000, L1 0x10760000), five
mailboxes at 0x107fb000..0x107ff000, IRQs SPI 466–472 = the MT8192/MT8195
SCP generation, not MT8186's (256 KiB, config 0x105c0000, one IRQ).

So no off-the-shelf firmware fits both sides: MT8186's matches the decoder
but can't execute on a RISC-V SCP; MT8192/MT8195's match the SCP but drive a
LAT + core decoder MT6789 doesn't have, and carry SoC clock code. The
decoder parts of all of them are MediaTek-private code linked into the
otherwise open ChromeOS EC firmware (`private-mt-scp/...` paths in the
strings), so they can't simply be rebuilt.

## Next steps

1. **Interrupt:** find what arms it (see above); poll meanwhile.
2. **Kernel driver:** a firmware-free backend for mainline `mtk-vcodec`'s
   stateless H.264 path (the V4L2 request API front end, MM21 output and
   the H.264 control parsing exist; MT8186's backend sends the same data to
   SCP firmware). Frame-based decode mode suits the hardware: it parses
   slice headers, list modifications and weight tables itself, and decodes
   all slices of a picture from one start. The prototype's register trace
   (`OUT.bin.json`) is the reference sequence. Needs a binding for
   `mediatek,mt6789-vcodec-dec`.
3. **Coverage:** interlaced, long-term references, scaling matrices; then
   VP8/VP9 (LDVT HALs exist; VP9 matters for web video), HEVC.
4. **Power:** compare battery draw for hardware vs software decode
   (`scripts/tools/power-sample.sh`).
5. **Owner at the device:** one boot without the test kernels'
   `CLK_IGNORE_UNUSED` on vdecsys (is `clk_disable_unused()` reading
   vdecsys with VDEC off safe on MT6789?).

## Options as seen on 2026-11-15 (superseded: option 1 is being done)

1. **Kernel-only stateless driver:** the kernel programs the decoder
   registers itself, as Hantro, rkvdec and cedrus do. The register
   programming would have to be learned, e.g. from what the MT8186 firmware
   writes (it's in linux-firmware). Blob-free; large effort; upstream would
   need to accept a firmware-less path next to `mtk-vcodec`.
2. Port ChromeOS EC to MT6789's SCP and implement the decoder service:
   larger still.
3. Android's VCU daemon: closed, Android-only. No.

## Browsers (checked 2026-11-19, opensol107, YouTube in Chromium)

- **Chromium does not use the decoder.** During YouTube playback nothing has
  `/dev/video0` open, the VDEC power domain stays off, and the renderer
  process decodes in software (~15 % of all CPUs ≈ 1.2 cores, little
  cluster at 1.0 GHz).
- **Why:** Alpine's `chromium` 157.0.8103.50-r0 is built with VA-API
  (`VaapiVideoDecoder`, links `libva`/`libva-drm`) but without Chromium's
  V4L2 stateless backend (`use_v4l2_codec`, no
  `V4L2StatelessVideoDecoderBackend` in the binary), and no VA-API driver
  is installed (`/usr/lib/dri/*_drv_video.so`: none).
- **Ways to get there (userspace, not kernel work):** a Chromium built with
  `use_v4l2_codec=true` (as ChromeOS does; covers H.264, VP8, VP9, HEVC on
  stateless V4L2), or a VA-API driver on top of V4L2 stateless (Bootlin's
  `libva-v4l2-request` and its forks: H.264/HEVC/MPEG-2, no VP9, which is
  what YouTube mostly serves; AV1 isn't in the hardware at all).
  GStreamer's `v4l2sl*dec` (the test path in this document) works today.
