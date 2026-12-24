Subject: [PATCH 0/12] media: mediatek: vcodec: Add the firmware-less MT6789 video decoder
To: Tiffany Lin, Andrew-CT Chen, Yunfei Dong (mtk-vcodec); Mauro Carvalho Chehab (media); Rob Herring, Krzysztof Kozlowski, Conor Dooley (DT); Matthias Brugger, AngeloGioacchino Del Regno (MediaTek)
Cc: linux-media, devicetree, linux-mediatek, linux-arm-kernel, linux-kernel lists
(re-run scripts/get_maintainer.pl on the final patches before sending)
Base: v7.4-rc2 (rebase onto the subsystem's current -next before sending)
Depends on: kernel patches: nothing; DT patch 12: the MT6789 clock, power-domain, SMI/IOMMU and display DT

The video decoder of the MediaTek MT6789 (Helio G99) is the single-core
VLD/MC/PP decoder of MT8173/MT8183 with a newer register layout. It has
no coprocessor firmware: the vendor drives it from a closed userspace
daemon. This series lets mtk-vcodec program it from the kernel through the
V4L2 stateless API, for every codec the hardware and the API share:
H.264, HEVC, VP9, VP8 and MPEG-2. Tested on the Daylight DC-1 tablet
(MT8781, an MT6789 variant).

Patches 1 and 2 fix mainline and can go in on their own (Fixes:, Cc:
stable): S_FMT reported -EBUSY to nobody and changed the format of a
queue with buffers anyway (and, with the stateless API, S_FMT on OUTPUT
changed the CAPTURE format without looking at the CAPTURE queue); and
the decoder interrupt is enabled before the current context is set and
disabled after it is cleared, so an interrupt in between dereferences a
NULL context. Patch 4 adds a firmware type for decoders without a
coprocessor (loads nothing, refuses IPIs). Patch 5 enables
V4L2_BUF_FLAG_M2M_HOLD_CAPTURE_BUF so field pairs share a CAPTURE
buffer. Patches 6, 7 and 9-11 add one backend per codec; the first adds
vdec_req_hw_common.c with what they share (reset, bitstream reader,
interrupt wait with stall detection, post-processor output, a check of
every buffer a picture uses against what it needs, and a try_ctrl for
the control values that reach registers). Patch 8 moves the VP9
probability and count layouts out of the LAT driver so that the MT6789
backend can use them (no functional change).

Patches:
  1. media: mediatek: vcodec: Refuse format changes while buffers are allocated
  2. media: mediatek: vcodec: Don't crash on a decoder interrupt without a context
  3. dt-bindings: media: mediatek,vcodec-decoder: Add MT6789
  4. media: mediatek: vcodec: Support decoders without a coprocessor
  5. media: mediatek: vcodec: Let stateless decoders hold the capture buffer
  6. media: mediatek: vcodec: Add the MT6789 H.264 decoder
  7. media: mediatek: vcodec: Add the MT6789 VP8 decoder
  8. media: mediatek: vcodec: Share the VP9 probability and count layouts
  9. media: mediatek: vcodec: Add the MT6789 VP9 decoder
 10. media: mediatek: vcodec: Add the MT6789 MPEG-2 decoder
 11. media: mediatek: vcodec: Add the MT6789 HEVC decoder
 12. arm64: dts: mediatek: mt6789: Add the video decoder

Testing (fluster with GStreamer 1.28 v4l2sl*dec): JVT-AVC_V1 129/135,
JVT-FR-EXT 48/69 (the 21 failures are 4:2:2, not in the hardware), VP8
61/61, VP9 276/305 (profile 1, and the 27 vectors that change resolution
on inter frames: GStreamer only follows those without stopping the
stream if the driver has VIDIOC_REMOVE_BUFS, see below),
JCT-VC-HEVC_V1 142/147; MPEG-2 (ISO
13818-4) frame and field pictures within IDCT tolerance of the reference
decoder. x264/x265/libvpx/ffmpeg streams of all codecs bit-exact, also at
4K. v4l2-compliance 57/57. 150 corrupted streams per codec: no kernel
messages, the decoder recovers each time. 8 concurrent decodes identical
to solo runs; 23 s2idle cycles in mid-decode, output bit-exact. 1080p
H.264 about 300 fps. checkpatch --strict: no errors; the remaining
warnings are FILE_PATH_CHANGES (covered by the existing vcodec entry),
MACRO_ARG_REUSE in register-offset macros and one UNNECESSARY_PARENTHESES.
W=1 clean at every patch; dt_binding_check and CHECK_DTBS clean.

Credit: the register programming follows MediaTek's hardware verification
(LDVT) driver for this decoder family, released under the GPL (dual
BSD/GPL, without per-file headers) in several vendor kernels, static
analysis of the vendor's userspace decoder library, and measurements on
MT6789. The VP9 probability and count layouts are mainline's MT8192 ones.

Not in this series: VIDIOC_REMOVE_BUFS. With it, GStreamer follows a VP9
resolution change on an inter frame without stopping the stream, and the
27 vectors pass. But the client may remove (or close the DMABUF of) a
reference buffer as soon as the last request using it is queued,
which dev-stateless-decoder.rst allows, and a driver can't keep that
buffer alive without help from vb2/m2m; waiting for the queued requests
in the driver means sleeping under the device lock. I'd like to propose
that separately on linux-media.

Open questions for reviewers: is register knowledge taken from MediaTek's
GPL LDVT driver and from analysis of the vendor library acceptable as a
source? Userspace notes: GStreamer passes stale MPEG-2 quantiser matrices
after a repeated sequence header (sony-ct1/ct2), and hantro takes the
second field from parity and top_field_first, which is 0 in every field
picture; that rule broke this driver's field decoding and may affect
hantro too (not tested there).

Tool use: this series was written with an AI coding assistant
(Anthropic's Claude, in Claude Code). It wrote most of the code and the
changelogs, from the vendor kernel and boot-firmware state (GPL sources
and register dumps), the community port where credited, and
measurements on the device; it also ran the builds, checkpatch,
dt_binding_check/dtbs_check and the on-device tests listed above.
[ALEX] I have reviewed every patch, understand it, and tested it as
described; I take responsibility for it.
