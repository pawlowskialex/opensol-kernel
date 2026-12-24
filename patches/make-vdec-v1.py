#!/usr/bin/env python3
"""Build series 23 (MT6789 video decoder) on top of v7.4-rc2 (cwd: kernel
worktree at v7.4-rc2).

Produces:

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

1 and 2 fix mainline (Fixes:, Cc: stable) and come first.

MT6789's decoder is the single-core VLD/MC/PP decoder that MT8183/MT8186
drive through SCP firmware; on MT6789 no firmware exists (the vendor drives
it from a closed userspace daemon), so the kernel programs it. The register
knowledge comes from MediaTek's GPL-released hardware verification driver
and from measurements, see docs/video.md. The DT node is in make-dts-m2.py.
"""
import shutil
import subprocess
import sys

ME = "Alex Pawlowski <pawlowski.alx@gmail.com>"
F = "/opensol/patches/files/vdec/"
B = "Documentation/devicetree/bindings/media/mediatek,vcodec-decoder.yaml"
V = "drivers/media/platform/mediatek/vcodec/"


def run(*a):
    subprocess.run(a, check=True)


def edit(path, old, new, count=1):
    s = open(path).read()
    if s.count(old) != count:
        sys.exit(f"{path}: anchor found {s.count(old)}x (want {count}):\n{old}")
    open(path, "w").write(s.replace(old, new))


def cut(path, start, end):
    """Remove the text from @start up to (not including) @end."""
    s = open(path).read()
    if s.count(start) != 1:
        sys.exit(f"{path}: cut start found {s.count(start)}x:\n{start}")
    i = s.index(start)
    j = s.index(end, i)
    open(path, "w").write(s[:i] + s[j:])


def commit(subject, body, tags=""):
    msg = f"{subject}\n\n{body}\n\n{tags}Signed-off-by: {ME}\n"
    run("git", "add", "-A")
    run("git", "-c", "user.name=Alex Pawlowski", "-c", "user.email=pawlowski.alx@gmail.com",
        "commit", "-q", "-m", msg)
    print("committed:", subject)


# One provenance statement for every backend
SOURCES = ("The register programming follows MediaTek's hardware verification\n"
           "(LDVT) driver for this decoder family, released under the GPL (dual\n"
           "BSD/GPL, without per-file headers) in several vendor kernels, static\n"
           "analysis of the vendor's userspace decoder library, and measurements\n"
           "on MT6789.")

# vdec_hw_try_ctrl() dispatches to the codecs; each backend patch adds its case
CMN = V + "decoder/vdec/vdec_req_hw_common"
TRY_CASE = {
    "h264": "\tcase V4L2_CID_STATELESS_H264_SPS:\n\tcase V4L2_CID_STATELESS_H264_PPS:\n"
            "\t\treturn vdec_h264_hw_try_ctrl(ctrl);\n",
    "vp8": "\tcase V4L2_CID_STATELESS_VP8_FRAME:\n\t\treturn vdec_vp8_hw_try_ctrl(ctrl);\n",
    "vp9": "\tcase V4L2_CID_STATELESS_VP9_FRAME:\n\t\treturn vdec_vp9_hw_try_ctrl(ctrl);\n",
    "hevc": "\tcase V4L2_CID_STATELESS_HEVC_SPS:\n\tcase V4L2_CID_STATELESS_HEVC_PPS:\n"
            "\tcase V4L2_CID_STATELESS_HEVC_DECODE_PARAMS:\n"
            "\t\treturn vdec_hevc_hw_try_ctrl(ctrl);\n",
}
TRY_DECL = {c: f"int vdec_{c}_hw_try_ctrl(struct v4l2_ctrl *ctrl);\n" for c in TRY_CASE}


def add_try_ctrl(codec, after):
    """Give vdec_hw_try_ctrl() @codec's case, after that of @after."""
    edit(CMN + ".c", TRY_CASE[after], TRY_CASE[after] + TRY_CASE[codec])
    edit(CMN + ".h", TRY_DECL[after], TRY_DECL[after] + TRY_DECL[codec])


# ------------------------------------------------------------ 1: S_FMT while busy
edit(V + "decoder/mtk_vcodec_dec.c", """	if (!dec_pdata->uses_stateless_api &&
	    f->type == V4L2_BUF_TYPE_VIDEO_OUTPUT_MPLANE &&
	    vb2_is_busy(&ctx->m2m_ctx->out_q_ctx.q)) {
		mtk_v4l2_vdec_err(ctx, "out_q_ctx buffers already requested");
		ret = -EBUSY;
	}

	/*
	 * Setting CAPTURE format after CAPTURE buffers are allocated is
	 * invalid.
	 */
	if ((f->type == V4L2_BUF_TYPE_VIDEO_CAPTURE_MPLANE) &&
	    vb2_is_busy(&ctx->m2m_ctx->cap_q_ctx.q)) {
		mtk_v4l2_vdec_err(ctx, "cap_q_ctx buffers already requested");
		ret = -EBUSY;
	}
""", """	if (!dec_pdata->uses_stateless_api &&
	    f->type == V4L2_BUF_TYPE_VIDEO_OUTPUT_MPLANE &&
	    vb2_is_busy(&ctx->m2m_ctx->out_q_ctx.q)) {
		mtk_v4l2_vdec_err(ctx, "out_q_ctx buffers already requested");
		return -EBUSY;
	}

	/*
	 * Setting CAPTURE format after CAPTURE buffers are allocated is
	 * invalid. With the stateless API, setting the OUTPUT format sets the
	 * CAPTURE format too (see below).
	 */
	if ((f->type == V4L2_BUF_TYPE_VIDEO_CAPTURE_MPLANE ||
	     dec_pdata->uses_stateless_api) &&
	    vb2_is_busy(&ctx->m2m_ctx->cap_q_ctx.q)) {
		mtk_v4l2_vdec_err(ctx, "cap_q_ctx buffers already requested");
		return -EBUSY;
	}
""")
commit("media: mediatek: vcodec: Refuse format changes while buffers are allocated",
       "vidioc_vdec_s_fmt() sees that a queue already has buffers, sets ret to\n"
       "-EBUSY, and then carries on: it changes the format and returns 0. The\n"
       "buffers allocated for the old format stay in use, and the decoder is\n"
       "given the new format's sizes for them.\n\n"
       "With the stateless API, S_FMT on either queue sets the CAPTURE format\n"
       "(picture size, plane sizes and pitch), but S_FMT on OUTPUT doesn't look\n"
       "at the CAPTURE queue at all.\n\n"
       "Return -EBUSY, and with the stateless API also refuse S_FMT on OUTPUT\n"
       "while CAPTURE buffers are allocated, as other stateless decoders do.\n"
       "The dynamic resolution change of the stateless decoder interface frees\n"
       "the CAPTURE buffers before it sets the new OUTPUT format.",
       "Fixes: 590577a4e525 (\"[media] vcodec: mediatek: Add Mediatek V4L2 Video Decoder Driver\")\n"
       "Fixes: 8cdc3794b2e3 (\"media: mtk-vcodec: vdec: support stateless API\")\n"
       "Cc: stable@vger.kernel.org\n")

# ------------------------------------------------------------ 2: interrupts without a context
edit(V + "decoder/mtk_vcodec_dec_drv.c", """	if (!mtk_vcodec_is_hw_active(dev)) {
		mtk_v4l2_vdec_err(ctx, "DEC ISR, VDEC active is not 0x0");
		return IRQ_HANDLED;
	}

	dec_done_status = readl(vdec_misc_addr);
	ctx->irq_status = dec_done_status;
""", """	if (!mtk_vcodec_is_hw_active(dev)) {
		mtk_v4l2_err(dev->plat_dev, "DEC ISR, VDEC active is not 0x0");
		return IRQ_HANDLED;
	}

	dec_done_status = readl(vdec_misc_addr);
	if (ctx)
		ctx->irq_status = dec_done_status;
""")
edit(V + "decoder/mtk_vcodec_dec_drv.c", """		dev->reg_base[VDEC_MISC] + VDEC_IRQ_CFG_REG);

	wake_up_dec_ctx(ctx, MTK_INST_IRQ_RECEIVED, 0);
""", """		dev->reg_base[VDEC_MISC] + VDEC_IRQ_CFG_REG);

	/*
	 * The interrupt is enabled before the context is set and disabled
	 * after it is cleared: one in between has no one to wake.
	 */
	if (!ctx)
		return IRQ_HANDLED;

	wake_up_dec_ctx(ctx, MTK_INST_IRQ_RECEIVED, 0);
""")
edit(V + "decoder/mtk_vcodec_dec_hw.c",
     """		mtk_v4l2_vdec_err(ctx, "vdec active is not 0x0 (0x%08x)", cg_status);""",
     """		mtk_v4l2_err(dev->plat_dev, "vdec active is not 0x0 (0x%08x)", cg_status);""")
edit(V + "decoder/mtk_vcodec_dec_hw.c", """	writel(dec_done_status & ~VDEC_IRQ_CLR, vdec_misc_addr);

	wake_up_dec_ctx(ctx, MTK_INST_IRQ_RECEIVED, dev->hw_idx);
""", """	writel(dec_done_status & ~VDEC_IRQ_CLR, vdec_misc_addr);

	/* as in mtk_vcodec_dec_irq_handler(): no context, no one to wake */
	if (!ctx)
		return IRQ_HANDLED;

	wake_up_dec_ctx(ctx, MTK_INST_IRQ_RECEIVED, dev->hw_idx);
""")
commit("media: mediatek: vcodec: Don't crash on a decoder interrupt without a context",
       "vdec_if_decode(), and the core work of the decoders with a LAT, enable\n"
       "the decoder interrupt (in mtk_vcodec_dec_enable_hardware()) before they\n"
       "set the current context, and clear the context before they disable the\n"
       "interrupt. An interrupt in either window, one still pending when the\n"
       "interrupt is enabled or a done interrupt that arrives after the decode\n"
       "function has returned, finds no context, and the handlers dereference\n"
       "the NULL pointer: to store the status and to wake the context, and,\n"
       "if the hardware isn't active, already in the error message.\n\n"
       "Log through the device, and acknowledge an interrupt that comes without\n"
       "a context without waking anyone.",
       "Fixes: 7c6785d2e18d (\"media: mediatek: vcodec: Add vdec enable/disable hardware helpers\")\n"
       "Fixes: 41f03c673cb7 (\"media: mediatek: vcodec: replace pr_* with dev_* for v4l2 debug message\")\n"
       "Cc: stable@vger.kernel.org\n")

# ------------------------------------------------------------ 3: binding
edit(B, """    enum:
      - mediatek,mt8173-vcodec-dec
""", """    enum:
      - mediatek,mt6789-vcodec-dec
      - mediatek,mt8173-vcodec-dec
""")
edit(B, """  reg:
    minItems: 11
    maxItems: 11

  reg-names:
    items:
""", """  reg:
    minItems: 11
    maxItems: 12

  reg-names:
    minItems: 11
    items:
""")
edit(B, """      - const: hwg
""", """      - const: hwg
      - const: hevc
""")
edit(B, """    then:
      required:
        - mediatek,scp

      properties:
        clocks:""", """    then:
      required:
        - mediatek,scp

      properties:
        reg:
          maxItems: 11

        reg-names:
          maxItems: 11

        clocks:""")
edit(B, """    then:
      required:
        - mediatek,vpu

      properties:
        clocks:""", """    then:
      required:
        - mediatek,vpu

      properties:
        reg:
          maxItems: 11

        reg-names:
          maxItems: 11

        clocks:""")
edit(B, """additionalProperties: false
""", """  - if:
      properties:
        compatible:
          contains:
            enum:
              - mediatek,mt6789-vcodec-dec

    then:
      required:
        - reg-names
        - power-domains

      properties:
        reg:
          minItems: 12

        reg-names:
          minItems: 12

        clocks:
          minItems: 4
          maxItems: 4

        clock-names:
          items:
            - const: vdec-sel
            - const: vdec
            - const: vdec-active
            - const: vdec-eng

        mediatek,vpu: false

        mediatek,scp: false

additionalProperties: false
""")
commit("dt-bindings: media: mediatek,vcodec-decoder: Add MT6789",
       "MT6789 has the single-core decoder of MT8183, in the newer register\n"
       "layout: VLD at the base, VLD_TOP at +0x800, MC at +0x1000, AVC_VLD at\n"
       "+0x2000, AVC_MV at +0x3000, PP at +0x4000 and MISC at +0x5000, i.e.\n"
       "the misc, ld, top, cm, ad, av and pp regions, followed by the VP8,\n"
       "VP6, second bitstream reader and VP9 blocks (hwd, hwq, hwb, hwg, as on\n"
       "MT8173) and a block MT8173 doesn't have: the HEVC VLD (hevc). All\n"
       "twelve are required, by name: the driver maps the regions by name when\n"
       "the vdecsys registers come through the syscon, as they do here.\n\n"
       "There is no coprocessor firmware for it: the kernel programs the\n"
       "hardware, so neither a VPU nor an SCP is referenced.")

# ------------------------------------------------------------ 4: no coprocessor
edit(V + "Kconfig", "\tdepends on VIDEO_MEDIATEK_VPU || MTK_SCP\n", "")
edit(V + "Kconfig", """	  Note that support for MT8173 requires VIDEO_MEDIATEK_VPU to
	  also be selected. Support for MT8183 depends on MTK_SCP.
""", """	  Note that support for MT8173 requires VIDEO_MEDIATEK_VPU to
	  also be selected. Support for MT8183 depends on MTK_SCP.
	  MT6789's decoder needs neither.
""")
edit(V + "common/mtk_vcodec_fw.h", """enum mtk_vcodec_fw_type {
	VPU,
	SCP,
};""", """enum mtk_vcodec_fw_type {
	VPU,
	SCP,
	NO_FW,
};""")
edit(V + "common/mtk_vcodec_fw.c", """struct mtk_vcodec_fw *mtk_vcodec_fw_select(void *priv, enum mtk_vcodec_fw_type type,
""", """/*
 * Hardware programmed by the kernel itself: nothing to load or talk to. Its
 * decoders support sizes beyond full HD.
 */
static int mtk_vcodec_fw_none_load_firmware(struct mtk_vcodec_fw *fw)
{
	return 0;
}

static unsigned int mtk_vcodec_fw_none_get_vdec_capa(struct mtk_vcodec_fw *fw)
{
	return 0;
}

static unsigned int mtk_vcodec_fw_none_get_venc_capa(struct mtk_vcodec_fw *fw)
{
	return 0;
}

static void *mtk_vcodec_fw_none_map_dm_addr(struct mtk_vcodec_fw *fw, u32 addr)
{
	return NULL;
}

static int mtk_vcodec_fw_none_ipi_register(struct mtk_vcodec_fw *fw, int id,
					   mtk_vcodec_ipi_handler handler,
					   const char *name, void *priv)
{
	return -ENODEV;
}

static int mtk_vcodec_fw_none_ipi_send(struct mtk_vcodec_fw *fw, int id, void *buf,
				       unsigned int len, unsigned int wait)
{
	return -ENODEV;
}

static void mtk_vcodec_fw_none_release(struct mtk_vcodec_fw *fw)
{
	kfree(fw);
}

static const struct mtk_vcodec_fw_ops mtk_vcodec_fw_none_ops = {
	.load_firmware = mtk_vcodec_fw_none_load_firmware,
	.get_vdec_capa = mtk_vcodec_fw_none_get_vdec_capa,
	.get_venc_capa = mtk_vcodec_fw_none_get_venc_capa,
	.map_dm_addr = mtk_vcodec_fw_none_map_dm_addr,
	.ipi_register = mtk_vcodec_fw_none_ipi_register,
	.ipi_send = mtk_vcodec_fw_none_ipi_send,
	.release = mtk_vcodec_fw_none_release,
};

static struct mtk_vcodec_fw *mtk_vcodec_fw_none_init(struct platform_device *pdev,
						     enum mtk_vcodec_fw_use fw_use)
{
	struct mtk_vcodec_fw *fw;

	fw = kzalloc_obj(*fw);
	if (!fw)
		return ERR_PTR(-ENOMEM);

	fw->type = NO_FW;
	fw->ops = &mtk_vcodec_fw_none_ops;
	fw->pdev = pdev;
	fw->fw_use = fw_use;
	return fw;
}

struct mtk_vcodec_fw *mtk_vcodec_fw_select(void *priv, enum mtk_vcodec_fw_type type,
""")
edit(V + "common/mtk_vcodec_fw.c", """	case SCP:
		return mtk_vcodec_fw_scp_init(priv, fw_use);
""", """	case SCP:
		return mtk_vcodec_fw_scp_init(priv, fw_use);
	case NO_FW:
		return mtk_vcodec_fw_none_init(plat_dev, fw_use);
""")
edit(V + "decoder/mtk_vcodec_dec_drv.h", """ * @is_subdev_supported: whether support parent-node architecture(subdev)
 * @uses_stateless_api: whether the decoder uses the stateless API with requests
""", """ * @is_subdev_supported: whether support parent-node architecture(subdev)
 * @uses_stateless_api: whether the decoder uses the stateless API with requests
 * @fw_less: the kernel programs the hardware; no VPU or SCP firmware
""")
edit(V + "decoder/mtk_vcodec_dec_drv.h", """	bool is_subdev_supported;
	bool uses_stateless_api;
};""", """	bool is_subdev_supported;
	bool uses_stateless_api;
	bool fw_less;
};""")
edit(V + "decoder/mtk_vcodec_dec_drv.c", """	dev->vdec_pdata = of_device_get_match_data(&pdev->dev);
	if (!of_property_read_u32(pdev->dev.of_node, "mediatek,vpu",
				  &rproc_phandle)) {""", """	dev->vdec_pdata = of_device_get_match_data(&pdev->dev);
	if (dev->vdec_pdata->fw_less) {
		fw_type = NO_FW;
	} else if (!of_property_read_u32(pdev->dev.of_node, "mediatek,vpu",
					 &rproc_phandle)) {""")
commit("media: mediatek: vcodec: Support decoders without a coprocessor",
       "So far every MediaTek decoder is driven through firmware on a VPU or\n"
       "SCP coprocessor. MT6789 has no such firmware: its decoder is to be\n"
       "programmed by the kernel.\n\n"
       "Add a firmware type for that case, which loads nothing and refuses\n"
       "IPI traffic, and let the platform data select it. Drop the Kconfig\n"
       "dependency on a coprocessor driver accordingly.")

# ------------------------------------------------------------ 5: hold capture buffers
edit(V + "decoder/mtk_vcodec_dec.c", """	switch (cmd->cmd) {
	case V4L2_DEC_CMD_FLUSH:
		/*
		 * If the flag of the output buffer is equals V4L2_BUF_FLAG_M2M_HOLD_CAPTURE_BUF,
		 * this command will prevent dequeueing the capture buffer containing the last
		 * decoded frame. Or do nothing
		 */
		break;""", """	switch (cmd->cmd) {
	case V4L2_DEC_CMD_FLUSH:
		/* release a held capture buffer once its last OUTPUT buffer is done */
		return v4l2_m2m_ioctl_stateless_decoder_cmd(file, priv, cmd);""")
edit(V + "decoder/mtk_vcodec_dec_stateless.c", """	v4l2_ctrl_request_complete(mreq, &ctx->ctrl_hdl);
	v4l2_m2m_src_buf_remove(ctx->m2m_ctx);
	v4l2_m2m_buf_done(vb2_v4l2_src, buf_state);
""", """	v4l2_ctrl_request_complete(mreq, &ctx->ctrl_hdl);
	if (dev->vdec_pdata->fw_less) {
		/*
		 * Return both buffers, unless the OUTPUT buffer asks to hold the
		 * CAPTURE buffer for the next one (e.g. the second field of this
		 * frame). The m2m core returns a held buffer once an OUTPUT
		 * buffer with another timestamp comes.
		 */
		v4l2_m2m_buf_done_and_job_finish(dev->m2m_dev_dec, ctx->m2m_ctx, buf_state);
		/* the references cap_to_disp and the end of this function drop */
		kref_put(&req->refcount, mtk_vcodec_dec_request_release);
		kref_put(&req->refcount, mtk_vcodec_dec_request_release);
		return;
	}
	v4l2_m2m_src_buf_remove(ctx->m2m_ctx);
	v4l2_m2m_buf_done(vb2_v4l2_src, buf_state);
""")
edit(V + "decoder/mtk_vcodec_dec_stateless.c", """	/* Support request api for output plane */
	src_vq->supports_requests = true;
	src_vq->requires_requests = true;
}""", """	/* Support request api for output plane */
	src_vq->supports_requests = true;
	src_vq->requires_requests = true;
	/* decoders programmed by the kernel can decode two fields into one buffer */
	if (ctx->dev->vdec_pdata->fw_less)
		src_vq->subsystem_flags |= VB2_V4L2_FL_SUPPORTS_M2M_HOLD_CAPTURE_BUF;
}""")
commit("media: mediatek: vcodec: Let stateless decoders hold the capture buffer",
       "Interlaced H.264 is decoded field by field, both fields into one\n"
       "CAPTURE buffer: userspace queues the first field's OUTPUT buffer with\n"
       "V4L2_BUF_FLAG_M2M_HOLD_CAPTURE_BUF. Support that for the decoders the\n"
       "kernel programs itself: keep the CAPTURE buffer queued after such an\n"
       "OUTPUT buffer, and implement V4L2_DEC_CMD_FLUSH with the m2m helper,\n"
       "which releases a held buffer.\n\n"
       "The firmware-driven decoders keep rejecting the flag; whether their\n"
       "firmware supports field decoding is unknown.")

# ------------------------------------------------------------ 6: MT6789 H.264
shutil.copy(F + "vdec_h264_req_hw_if.c", V + "decoder/vdec/vdec_h264_req_hw_if.c")
shutil.copy(F + "vdec_req_hw_common.c", V + "decoder/vdec/vdec_req_hw_common.c")
shutil.copy(F + "vdec_req_hw_common.h", V + "decoder/vdec/vdec_req_hw_common.h")
for c in ("vp8", "vp9", "hevc"):    # added with their backends
    edit(CMN + ".c", TRY_CASE[c], "")
    edit(CMN + ".h", TRY_DECL[c], "")
edit(V + "decoder/Makefile", "\t\tvdec/vdec_h264_req_if.o \\\n",
     "\t\tvdec/vdec_h264_req_if.o \\\n\t\tvdec/vdec_h264_req_hw_if.o \\\n"
     "\t\tvdec/vdec_req_hw_common.o \\\n")
edit(V + "decoder/vdec_drv_if.h", "extern const struct vdec_common_if vdec_h264_slice_if;\n",
     "extern const struct vdec_common_if vdec_h264_slice_if;\n"
     "extern const struct vdec_common_if vdec_h264_slice_hw_if;\n")
edit(V + "decoder/vdec_drv_if.c", """	case V4L2_PIX_FMT_H264_SLICE:
		if (!ctx->dev->vdec_pdata->is_subdev_supported) {""", """	case V4L2_PIX_FMT_H264_SLICE:
		if (ctx->dev->vdec_pdata->fw_less) {
			ctx->dec_if = &vdec_h264_slice_hw_if;
			ctx->hw_id = MTK_VDEC_CORE;
		} else if (!ctx->dev->vdec_pdata->is_subdev_supported) {""")
edit(V + "decoder/mtk_vcodec_dec_drv.h", """	MTK_VDEC_INVAL = 0,
""", """	MTK_VDEC_INVAL = 0,
	MTK_VDEC_MT6789 = 6789,
""")
edit(V + "decoder/mtk_vcodec_dec.h", "extern const struct mtk_vcodec_dec_pdata mtk_vdec_8183_pdata;\n",
     "extern const struct mtk_vcodec_dec_pdata mtk_vdec_6789_pdata;\n"
     "extern const struct mtk_vcodec_dec_pdata mtk_vdec_8183_pdata;\n")
edit(V + "decoder/mtk_vcodec_dec_drv.c", """	if (of_device_is_compatible(dev->of_node, "mediatek,mt8173-vcodec-dec"))
		vdec_dev->chip_name = MTK_VDEC_MT8173;""", """	if (of_device_is_compatible(dev->of_node, "mediatek,mt6789-vcodec-dec"))
		vdec_dev->chip_name = MTK_VDEC_MT6789;
	else if (of_device_is_compatible(dev->of_node, "mediatek,mt8173-vcodec-dec"))
		vdec_dev->chip_name = MTK_VDEC_MT8173;""")
edit(V + "decoder/mtk_vcodec_dec_drv.c", """static const struct of_device_id mtk_vcodec_match[] = {
	{
""", """static const struct of_device_id mtk_vcodec_match[] = {
	{
		.compatible = "mediatek,mt6789-vcodec-dec",
		.data = &mtk_vdec_6789_pdata,
	},
	{
""")
# 4096x2304 is level 5.1's frame size; High 10 is decoded
edit(V + "decoder/mtk_vcodec_dec_stateless.c", """	case MTK_VDEC_MT8183:
	case MTK_VDEC_MT8186:
		cfg->max = V4L2_MPEG_VIDEO_H264_LEVEL_4_2;""", """	case MTK_VDEC_MT6789:
		cfg->max = V4L2_MPEG_VIDEO_H264_LEVEL_5_1;
		break;
	case MTK_VDEC_MT8183:
	case MTK_VDEC_MT8186:
		cfg->max = V4L2_MPEG_VIDEO_H264_LEVEL_4_2;""")
edit(V + "decoder/mtk_vcodec_dec_stateless.c", """	case MTK_VDEC_MT8188:
	case MTK_VDEC_MT8195:
		cfg->max = V4L2_MPEG_VIDEO_H264_PROFILE_HIGH_10;""", """	case MTK_VDEC_MT6789:
	case MTK_VDEC_MT8188:
	case MTK_VDEC_MT8195:
		cfg->max = V4L2_MPEG_VIDEO_H264_PROFILE_HIGH_10;""")
edit(V + "decoder/mtk_vcodec_dec_stateless.c", """const struct mtk_vcodec_dec_pdata mtk_vdec_8183_pdata = {""", """/* Single core, programmed by the kernel */
const struct mtk_vcodec_dec_pdata mtk_vdec_6789_pdata = {
	.init_vdec_params = mtk_init_vdec_params,
	.ctrls_setup = mtk_vcodec_dec_ctrls_setup,
	.vdec_vb2_ops = &mtk_vdec_request_vb2_ops,
	.vdec_formats = mtk_video_formats,
	.num_formats = &num_formats,
	.default_out_fmt = &default_out_format,
	.default_cap_fmt = &default_cap_format,
	.uses_stateless_api = true,
	.worker = mtk_vdec_worker,
	.flush_decoder = mtk_vdec_flush_decoder,
	.cap_to_disp = mtk_vdec_stateless_cap_to_disp,
	.get_cap_buffer = vdec_get_cap_buffer,
	.is_subdev_supported = false,
	.hw_arch = MTK_VDEC_PURE_SINGLE_CORE,
	.fw_less = true,
	.capability = MTK_VDEC_IS_SUPPORT_10BIT,
};

const struct mtk_vcodec_dec_pdata mtk_vdec_8183_pdata = {""")
edit(V + "decoder/mtk_vcodec_dec_stateless.c", """	if (!ctx->dev->vdec_pdata->is_subdev_supported)
		ctx->dev->dec_capability |=
			MTK_VDEC_FORMAT_H264_SLICE | MTK_VDEC_FORMAT_MM21;""", """	if (!ctx->dev->vdec_pdata->is_subdev_supported)
		ctx->dev->dec_capability |=
			MTK_VDEC_FORMAT_H264_SLICE | MTK_VDEC_FORMAT_MM21;
	ctx->dev->dec_capability |= ctx->dev->vdec_pdata->capability;""")
edit(V + "decoder/mtk_vcodec_dec_drv.h", """ * @fw_less: the kernel programs the hardware; no VPU or SCP firmware
""", """ * @fw_less: the kernel programs the hardware; no VPU or SCP firmware
 * @capability: what the decoder supports beyond what the firmware reports
 *		(MTK_VDEC_FORMAT_*, MTK_VDEC_IS_SUPPORT_10BIT)
""")
edit(V + "decoder/mtk_vcodec_dec_drv.h", """	bool fw_less;
};""", """	bool fw_less;
	u32 capability;
};""")
edit(V + "decoder/mtk_vcodec_dec_stateless.c", """#include "mtk_vcodec_dec.h"
#include "mtk_vcodec_dec_pm.h"
#include "vdec_drv_if.h"
""", """#include "mtk_vcodec_dec.h"
#include "mtk_vcodec_dec_pm.h"
#include "vdec_drv_if.h"
#include "vdec/vdec_req_hw_common.h"
""")
edit(V + "decoder/mtk_vcodec_dec_stateless.c", """static const struct v4l2_ctrl_ops mtk_vcodec_dec_ctrl_ops = {
	.s_ctrl = mtk_vdec_s_ctrl,
};""", """/* The decoders the kernel programs check what reaches their registers. */
static int mtk_vdec_try_ctrl(struct v4l2_ctrl *ctrl)
{
	struct mtk_vcodec_dec_ctx *ctx = ctrl_to_dec_ctx(ctrl);

	if (!ctx->dev->vdec_pdata->fw_less)
		return 0;
	return vdec_hw_try_ctrl(ctrl);
}

static const struct v4l2_ctrl_ops mtk_vcodec_dec_ctrl_ops = {
	.try_ctrl = mtk_vdec_try_ctrl,
	.s_ctrl = mtk_vdec_s_ctrl,
};""")
commit("media: mediatek: vcodec: Add the MT6789 H.264 decoder",
       "MT6789's decoder is the single-core VLD/MC/PP decoder of MT8183 and\n"
       "MT8186, with the newer register layout and a few additions (separate\n"
       "chroma reference addresses, a reference layout switch). No coprocessor\n"
       "firmware exists for it, so program it from the kernel.\n\n"
       "The hardware parses slice headers, reference list modifications and\n"
       "prediction weight tables with its own bit reader and decodes all\n"
       "slices of a picture from one start, which suits the frame-based\n"
       "stateless API: read the first slice header through the bit reader,\n"
       "build the initial reference lists from the DPB, program the parameter\n"
       "sets and start the picture; wait for the done interrupt.\n\n"
       "What the codecs the following patches add share (the register blocks\n"
       "of the decoder family, reset, the bitstream reader, waiting for a\n"
       "picture) goes into vdec_req_hw_common.c. So do two checks every codec\n"
       "makes. The hardware writes the picture and reads the references with\n"
       "nothing but their addresses to bound it, and the CAPTURE buffers need\n"
       "not fit the picture: they were allocated for the format of their time\n"
       "(VIDIOC_CREATE_BUFS adds buffers at any point, a 10-bit stream grows\n"
       "the format when its parameter set arrives), and the picture's size\n"
       "comes from the controls. vdec_hw_buf_fits() checks a buffer and its\n"
       "motion vectors against what the picture being decoded needs, from its\n"
       "own size and bit depth. A destination that is too small fails the\n"
       "picture, a reference that is too small counts as missing (the picture\n"
       "itself takes its place). The other check is a try_ctrl for the\n"
       "controls whose values go into registers or steer the bit reader:\n"
       "userspace gets -EINVAL where it sets them.\n\n"
       "Supported: I, P and B pictures, CAVLC and CABAC, the 8x8 transform,\n"
       "scaling matrices, weighted prediction, long-term references, multiple\n"
       "slices, field pictures and MBAFF frames (both fields go into one\n"
       "CAPTURE buffer), 4:0:0 (the driver fills the chroma plane) and 10 bits\n"
       "(MT2110R output), up to 4096x2304 (level 5.1).\n\n" + SOURCES)

# ------------------------------------------------------------ 7: MT6789 VP8
shutil.copy(F + "vdec_vp8_req_hw_if.c", V + "decoder/vdec/vdec_vp8_req_hw_if.c")
edit(V + "decoder/Makefile", "\t\tvdec/vdec_vp8_req_if.o \\\n",
     "\t\tvdec/vdec_vp8_req_if.o \\\n\t\tvdec/vdec_vp8_req_hw_if.o \\\n")
edit(V + "decoder/vdec_drv_if.h", "extern const struct vdec_common_if vdec_vp8_slice_if;\n",
     "extern const struct vdec_common_if vdec_vp8_slice_if;\n"
     "extern const struct vdec_common_if vdec_vp8_slice_hw_if;\n")
edit(V + "decoder/vdec_drv_if.c", """	case V4L2_PIX_FMT_VP8_FRAME:
		ctx->dec_if = &vdec_vp8_slice_if;
		ctx->hw_id = MTK_VDEC_CORE;""", """	case V4L2_PIX_FMT_VP8_FRAME:
		if (ctx->dev->vdec_pdata->fw_less)
			ctx->dec_if = &vdec_vp8_slice_hw_if;
		else
			ctx->dec_if = &vdec_vp8_slice_if;
		ctx->hw_id = MTK_VDEC_CORE;""")
edit(V + "decoder/mtk_vcodec_dec_stateless.c", """	.capability = MTK_VDEC_IS_SUPPORT_10BIT,""",
     """	.capability = MTK_VDEC_IS_SUPPORT_10BIT | MTK_VDEC_FORMAT_VP8_FRAME,""")
add_try_ctrl("vp8", "h264")
commit("media: mediatek: vcodec: Add the MT6789 VP8 decoder",
       "MT6789's decoder has the VP8 blocks MT8173's has: a VP8 block with the\n"
       "boolean decoders and probability tables, and a second bitstream\n"
       "reader for the DCT partitions. Program them from the kernel.\n\n"
       "The boolean decoder can only start at the beginning of the first\n"
       "partition, so the frame header is read again through the hardware\n"
       "(it must agree with the frame control). The probabilities of the frame\n"
       "control are loaded into the decoder's tables before the hardware\n"
       "applies the updates it reads from the header, so the tables end up as\n"
       "the control says. The segment map lives in an SRAM that other decodes\n"
       "overwrite; keep a copy per instance.\n\n"
       "The frame control's partition sizes locate the partitions in the\n"
       "bitstream; a try_ctrl makes sure they add up without wrapping.\n\n" + SOURCES)

# ------------------------------------------------------------ 8: shared VP9 layouts
LAT = V + "decoder/vdec/vdec_vp9_req_lat_if.c"
shutil.copy(F + "vdec_vp9_req_common.c", V + "decoder/vdec/vdec_vp9_req_common.c")
shutil.copy(F + "vdec_vp9_req_common.h", V + "decoder/vdec/vdec_vp9_req_common.h")
edit(V + "decoder/Makefile", "\t\tvdec/vdec_vp9_req_lat_if.o \\\n",
     "\t\tvdec/vdec_vp9_req_lat_if.o \\\n\t\tvdec/vdec_vp9_req_common.o \\\n")
edit(LAT, '#include "../vdec_vpu_if.h"\n', '#include "../vdec_vpu_if.h"\n#include "vdec_vp9_req_common.h"\n')
edit(LAT, "#define VP9_BAND_6(band) ((band) == 0 ? 3 : 6)\n", "")
cut(LAT, "/*\n * struct vdec_vp9_slice_frame_ctx - vp9 prob tables footprint",
    "/*\n * struct vdec_vp9_slice_uncompressed_header")
cut(LAT, "/* clang stack usage explodes if this is inlined */", "static void vdec_vp9_slice_map_to_coef(")
cut(LAT, "static void vdec_vp9_slice_map_from_coef(", "static\nvoid vdec_vp9_slice_framectx_map_helper(")
cut(LAT, "static void vdec_vp9_slice_helper_map_framectx(", "static int vdec_vp9_slice_update_prob(")
commit("media: mediatek: vcodec: Share the VP9 probability and count layouts",
       "The stateless VP9 decoder keeps the probability tables and the symbol\n"
       "counts in the layouts of the decoder hardware, and maps them to and\n"
       "from the structures of the v4l2-vp9 helpers. The layouts belong to\n"
       "the hardware generation, not to the LAT architecture: a single-core\n"
       "decoder of the same generation, programmed without firmware, uses\n"
       "them too.\n\n"
       "Move the three structures and the mappings that the helpers' results\n"
       "go through, vdec_vp9_slice_counts_map_helper() and\n"
       "vdec_vp9_slice_helper_map_framectx(), from vdec_vp9_req_lat_if.c to\n"
       "vdec_vp9_req_common.{c,h}.\n\n"
       "No functional change.")

# ------------------------------------------------------------ 9: MT6789 VP9
shutil.copy(F + "vdec_vp9_req_hw_if.c", V + "decoder/vdec/vdec_vp9_req_hw_if.c")
edit(V + "decoder/Makefile", "\t\tvdec/vdec_vp9_req_lat_if.o \\\n",
     "\t\tvdec/vdec_vp9_req_lat_if.o \\\n\t\tvdec/vdec_vp9_req_hw_if.o \\\n")
edit(V + "decoder/vdec_drv_if.h", "extern const struct vdec_common_if vdec_vp9_slice_lat_if;\n",
     "extern const struct vdec_common_if vdec_vp9_slice_lat_if;\n"
     "extern const struct vdec_common_if vdec_vp9_slice_hw_if;\n")
edit(V + "decoder/vdec_drv_if.c", """	case V4L2_PIX_FMT_VP9_FRAME:
		ctx->dec_if = &vdec_vp9_slice_lat_if;
		ctx->hw_id = IS_VDEC_LAT_ARCH(hw_arch) ? MTK_VDEC_LAT0 : MTK_VDEC_CORE;""", """	case V4L2_PIX_FMT_VP9_FRAME:
		if (ctx->dev->vdec_pdata->fw_less)
			ctx->dec_if = &vdec_vp9_slice_hw_if;
		else
			ctx->dec_if = &vdec_vp9_slice_lat_if;
		ctx->hw_id = IS_VDEC_LAT_ARCH(hw_arch) ? MTK_VDEC_LAT0 : MTK_VDEC_CORE;""")
edit(V + "decoder/mtk_vcodec_dec_stateless.c",
     """	.capability = MTK_VDEC_IS_SUPPORT_10BIT | MTK_VDEC_FORMAT_VP8_FRAME,""",
     """	.capability = MTK_VDEC_IS_SUPPORT_10BIT | MTK_VDEC_FORMAT_VP8_FRAME |
		      MTK_VDEC_FORMAT_VP9_FRAME,""")
add_try_ctrl("vp9", "vp8")
# 4096x2304 is level 5.1's picture size; profile 2 is decoded
edit(V + "decoder/mtk_vcodec_dec_stateless.c", """	case MTK_VDEC_MT8192:
	case MTK_VDEC_MT8188:
		cfg->max = V4L2_MPEG_VIDEO_VP9_LEVEL_5_1;""", """	case MTK_VDEC_MT6789:
	case MTK_VDEC_MT8192:
	case MTK_VDEC_MT8188:
		cfg->max = V4L2_MPEG_VIDEO_VP9_LEVEL_5_1;""")
edit(V + "decoder/mtk_vcodec_dec_stateless.c", """	case MTK_VDEC_MT8188:
	case MTK_VDEC_MT8195:
		cfg->max = V4L2_MPEG_VIDEO_VP9_PROFILE_2;""", """	case MTK_VDEC_MT6789:
	case MTK_VDEC_MT8188:
	case MTK_VDEC_MT8195:
		cfg->max = V4L2_MPEG_VIDEO_VP9_PROFILE_2;""")
edit(V + "decoder/mtk_vcodec_dec_stateless.c", """ * @codec_type: codec type (V4L2 pixel format) for CID control type
 */
struct mtk_stateless_control {
	struct v4l2_ctrl_config cfg;
	int codec_type;
};""", """ * @codec_type: codec type (V4L2 pixel format) for CID control type
 * @fw_less_only: only for decoders the kernel programs itself
 */
struct mtk_stateless_control {
	struct v4l2_ctrl_config cfg;
	int codec_type;
	bool fw_less_only;
};""")
edit(V + "decoder/mtk_vcodec_dec_stateless.c", """	{
		.cfg = {
			.id = V4L2_CID_STATELESS_VP9_FRAME,
		},
		.codec_type = V4L2_PIX_FMT_VP9_FRAME,
	},""", """	{
		.cfg = {
			.id = V4L2_CID_STATELESS_VP9_FRAME,
		},
		.codec_type = V4L2_PIX_FMT_VP9_FRAME,
	},
	{
		/* the firmware parses the compressed header itself */
		.cfg = {
			.id = V4L2_CID_STATELESS_VP9_COMPRESSED_HDR,
		},
		.codec_type = V4L2_PIX_FMT_VP9_FRAME,
		.fw_less_only = true,
	},""")
edit(V + "decoder/mtk_vcodec_dec_stateless.c", """		struct v4l2_ctrl_config cfg = mtk_stateless_controls[i].cfg;
		cfg.ops = &mtk_vcodec_dec_ctrl_ops;
""", """		struct v4l2_ctrl_config cfg = mtk_stateless_controls[i].cfg;
		cfg.ops = &mtk_vcodec_dec_ctrl_ops;

		if (mtk_stateless_controls[i].fw_less_only &&
		    !ctx->dev->vdec_pdata->fw_less)
			continue;
""")
commit("media: mediatek: vcodec: Add the MT6789 VP9 decoder",
       "MT6789's decoder has a VP9 block next to the H.264 and VP8 ones.\n"
       "Program it from the kernel.\n\n"
       "Software handles everything above the tile data: the uncompressed\n"
       "header comes parsed in the frame control, the forward probability\n"
       "updates of the compressed header are applied with the v4l2-vp9\n"
       "helpers and the result is loaded into the decoder's probability\n"
       "tables. The hardware decodes the tiles from a table of their\n"
       "positions and counts the symbols, which drive the backward\n"
       "adaptation, again with the helpers. Probability and count layouts\n"
       "are those of the MT8192 VP9 support, the same hardware generation\n"
       "(vdec_vp9_req_common.h).\n\n"
       "Profiles 0 and 2 (8 and 10 bits, 4:2:0) are supported, up to 4096x2304\n"
       "(level 5.1), with tiles, reference scaling, segmentation and lossless\n"
       "frames. 10-bit frames come out as MT2110T. A reference is used if its\n"
       "buffer holds its picture and its size is within the scaling limits of\n"
       "the spec; otherwise the frame itself takes its place. A try_ctrl keeps\n"
       "the tile counts within the spec's limits for the frame width, which\n"
       "the tile table relies on.\n\n" + SOURCES)

# ------------------------------------------------------------ 10: MT6789 MPEG-2
shutil.copy(F + "vdec_mpeg2_req_hw_if.c", V + "decoder/vdec/vdec_mpeg2_req_hw_if.c")
edit(V + "decoder/Makefile", "\t\tvdec/vdec_h264_req_hw_if.o \\\n",
     "\t\tvdec/vdec_h264_req_hw_if.o \\\n\t\tvdec/vdec_mpeg2_req_hw_if.o \\\n")
edit(V + "decoder/vdec_drv_if.h", "extern const struct vdec_common_if vdec_vp9_slice_hw_if;\n",
     "extern const struct vdec_common_if vdec_vp9_slice_hw_if;\n"
     "extern const struct vdec_common_if vdec_mpeg2_slice_hw_if;\n")
edit(V + "decoder/vdec_drv_if.c", """	case V4L2_PIX_FMT_AV1_FRAME:""", """	case V4L2_PIX_FMT_MPEG2_SLICE:
		if (!ctx->dev->vdec_pdata->fw_less)
			return -EINVAL;
		ctx->dec_if = &vdec_mpeg2_slice_hw_if;
		ctx->hw_id = MTK_VDEC_CORE;
		break;
	case V4L2_PIX_FMT_AV1_FRAME:""")
edit(V + "decoder/mtk_vcodec_dec_drv.h", """	MTK_VDEC_FORMAT_HEVC_FRAME = 0x1000,
""", """	MTK_VDEC_FORMAT_HEVC_FRAME = 0x1000,
	MTK_VDEC_FORMAT_MPEG2_SLICE = 0x2000,
""")
edit(V + "decoder/mtk_vcodec_dec_stateless.c", """	{
		/* the firmware parses the compressed header itself */""", """	{
		.cfg = {
			.id = V4L2_CID_STATELESS_MPEG2_SEQUENCE,
		},
		.codec_type = V4L2_PIX_FMT_MPEG2_SLICE,
		.fw_less_only = true,
	},
	{
		.cfg = {
			.id = V4L2_CID_STATELESS_MPEG2_PICTURE,
		},
		.codec_type = V4L2_PIX_FMT_MPEG2_SLICE,
		.fw_less_only = true,
	},
	{
		.cfg = {
			.id = V4L2_CID_STATELESS_MPEG2_QUANTISATION,
		},
		.codec_type = V4L2_PIX_FMT_MPEG2_SLICE,
		.fw_less_only = true,
	},
	{
		/* the firmware parses the compressed header itself */""")
edit(V + "decoder/mtk_vcodec_dec_stateless.c", """	case V4L2_PIX_FMT_HEVC_SLICE:
	case V4L2_PIX_FMT_AV1_FRAME:
		mtk_video_formats[count_formats].fourcc = fourcc;""", """	case V4L2_PIX_FMT_HEVC_SLICE:
	case V4L2_PIX_FMT_AV1_FRAME:
	case V4L2_PIX_FMT_MPEG2_SLICE:
		mtk_video_formats[count_formats].fourcc = fourcc;""")
edit(V + "decoder/mtk_vcodec_dec_stateless.c", """		if (!(ctx->dev->dec_capability & VCODEC_CAPABILITY_4K_DISABLED) &&
		    fourcc != V4L2_PIX_FMT_VP8_FRAME) {""", """		if (!(ctx->dev->dec_capability & VCODEC_CAPABILITY_4K_DISABLED) &&
		    fourcc != V4L2_PIX_FMT_VP8_FRAME && fourcc != V4L2_PIX_FMT_MPEG2_SLICE) {""")
edit(V + "decoder/mtk_vcodec_dec_stateless.c", """	if (ctx->dev->dec_capability & MTK_VDEC_FORMAT_HEVC_FRAME) {""", """	if (ctx->dev->dec_capability & MTK_VDEC_FORMAT_MPEG2_SLICE) {
		mtk_vcodec_add_formats(V4L2_PIX_FMT_MPEG2_SLICE, ctx);
		out_format_count++;
	}
	if (ctx->dev->dec_capability & MTK_VDEC_FORMAT_HEVC_FRAME) {""")
edit(V + "decoder/mtk_vcodec_dec_stateless.c", """		      MTK_VDEC_FORMAT_VP9_FRAME,""",
     """		      MTK_VDEC_FORMAT_VP9_FRAME | MTK_VDEC_FORMAT_MPEG2_SLICE,""")
commit("media: mediatek: vcodec: Add the MT6789 MPEG-2 decoder",
       "MT6789's decoder decodes MPEG-2 (Main profile, 4:2:0, frame and field\n"
       "pictures) with the same VLD and motion compensation blocks as H.264.\n"
       "mtk-vcodec has no MPEG-2 support so far: add the stateless MPEG-2\n"
       "format and its controls for the decoders the kernel programs, and the\n"
       "MT6789 backend.\n\n"
       "Software provides the header fields and the quantiser matrices; one\n"
       "start decodes all slices of a picture. References sit in the motion\n"
       "compensation unit's two slots, each with a luma and a chroma address,\n"
       "and the output is written straight into the MM21 buffer.\n\n"
       "The two fields of a frame go into one buffer through the\n"
       "hold-capture-buffer mechanism. A field picture doesn't say whether it\n"
       "is the first or the second field of its frame (top_field_first is 0\n"
       "in field pictures), so the second field of an I or P frame, which the\n"
       "hardware decodes in a mode of its own, is the one that continues a\n"
       "held buffer.\n\n" + SOURCES)

# ------------------------------------------------------------ 11: MT6789 HEVC
shutil.copy(F + "vdec_hevc_req_hw_if.c", V + "decoder/vdec/vdec_hevc_req_hw_if.c")
edit(V + "decoder/Makefile", "\t\tvdec/vdec_hevc_req_multi_if.o \\\n",
     "\t\tvdec/vdec_hevc_req_multi_if.o \\\n\t\tvdec/vdec_hevc_req_hw_if.o \\\n")
edit(V + "decoder/vdec_drv_if.h", "extern const struct vdec_common_if vdec_mpeg2_slice_hw_if;\n",
     "extern const struct vdec_common_if vdec_mpeg2_slice_hw_if;\n"
     "extern const struct vdec_common_if vdec_hevc_slice_hw_if;\n")
edit(V + "decoder/vdec_drv_if.c", """	case V4L2_PIX_FMT_HEVC_SLICE:
		ctx->dec_if = &vdec_hevc_slice_multi_if;
		ctx->hw_id = MTK_VDEC_LAT0;""", """	case V4L2_PIX_FMT_HEVC_SLICE:
		if (ctx->dev->vdec_pdata->fw_less) {
			ctx->dec_if = &vdec_hevc_slice_hw_if;
			ctx->hw_id = MTK_VDEC_CORE;
		} else {
			ctx->dec_if = &vdec_hevc_slice_multi_if;
			ctx->hw_id = MTK_VDEC_LAT0;
		}""")
edit(V + "common/mtk_vcodec_cmn_drv.h", """	VDEC_HWG,
	NUM_MAX_VDEC_REG_BASE,""", """	VDEC_HWG,
	VDEC_HEVC,
	NUM_MAX_VDEC_REG_BASE,""")
edit(V + "decoder/mtk_vcodec_dec_drv.c", """		"hwg"
	};""", """		"hwg",
		"hevc"
	};""")
edit(V + "decoder/mtk_vcodec_dec_stateless.c",
     """		      MTK_VDEC_FORMAT_VP9_FRAME | MTK_VDEC_FORMAT_MPEG2_SLICE,""",
     """		      MTK_VDEC_FORMAT_VP9_FRAME | MTK_VDEC_FORMAT_MPEG2_SLICE |
		      MTK_VDEC_FORMAT_HEVC_FRAME,""")
add_try_ctrl("hevc", "vp9")
# 4096x2304 is within level 5.1; Main 10 is decoded
edit(V + "decoder/mtk_vcodec_dec_stateless.c", """	case MTK_VDEC_MT8188:
		cfg->max = V4L2_MPEG_VIDEO_HEVC_LEVEL_5_1;""", """	case MTK_VDEC_MT6789:
	case MTK_VDEC_MT8188:
		cfg->max = V4L2_MPEG_VIDEO_HEVC_LEVEL_5_1;""")
edit(V + "decoder/mtk_vcodec_dec_stateless.c", """	case MTK_VDEC_MT8188:
	case MTK_VDEC_MT8195:
		cfg->max = V4L2_MPEG_VIDEO_HEVC_PROFILE_MAIN_10;""", """	case MTK_VDEC_MT6789:
	case MTK_VDEC_MT8188:
	case MTK_VDEC_MT8195:
		cfg->max = V4L2_MPEG_VIDEO_HEVC_PROFILE_MAIN_10;""")
commit("media: mediatek: vcodec: Add the MT6789 HEVC decoder",
       "MT6789's decoder has an HEVC VLD block next to the H.264 one, with its\n"
       "own bit reader; motion compensation, post-processing and the motion\n"
       "vector store are shared. Program it from the kernel, the same way as\n"
       "H.264: the hardware parses slice headers, reference list modifications\n"
       "and prediction weight tables itself and decodes all slices of a\n"
       "picture from one start, so the driver reads the first slice segment\n"
       "header through the hardware reader and programs the initial reference\n"
       "lists (RefPicListTemp0/1) from the decode parameters.\n\n"
       "The HEVC VLD block is a new register region, \"hevc\".\n\n"
       "Like the vendor library, the driver ends the picture's data with a\n"
       "start code (00 00 00 01 ff) and counts it in the size it gives the\n"
       "hardware; the five bytes are written into the OUTPUT buffer after the\n"
       "payload, where the buffer has room.\n\n"
       "Main and Main 10 streams (MT2110T output) are supported up to\n"
       "4096x2304 (level 5.1), with tiles, wavefront parallel processing,\n"
       "scaling lists, long-term references, PCM and weighted prediction. A\n"
       "try_ctrl rejects what the hardware doesn't decode and the values that\n"
       "would take the bit reader or the reference tables out of range.\n\n"
       + SOURCES)
