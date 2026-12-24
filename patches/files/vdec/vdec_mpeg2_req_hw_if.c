// SPDX-License-Identifier: GPL-2.0
/*
 * MPEG-2 stateless decoding without a coprocessor: the kernel programs the
 * single-core decoder of MT6789 directly.
 *
 * Software provides the sequence and picture header fields and the
 * quantiser matrices, the hardware parses the slices: one start decodes all
 * slices of a picture (frame or field). References sit in the motion
 * compensation unit's two slots, each with its own luma and chroma address;
 * the output goes straight from the motion compensation unit (no
 * post-processor) into the MM21 CAPTURE buffer.
 *
 * Blocks: VLD (bitstream reader) at the base, VLD_TOP +0x800, MC +0x1000,
 * PP +0x4000, MISC +0x5000.
 *
 * Constants written without an explanation (to registers named after their
 * offset, error masks, mode bits) are the vendor library's values; what
 * they mean is not known.
 */

#include <linux/bitfield.h>
#include <linux/module.h>
#include <linux/slab.h>
#include <media/v4l2-mem2mem.h>
#include <media/videobuf2-dma-contig.h>

#include "../mtk_vcodec_dec.h"
#include "../../common/mtk_vcodec_intr.h"
#include "../vdec_drv_base.h"
#include "../vdec_drv_if.h"
#include "vdec_req_hw_common.h"

/* VLD */
#define VLD_BARL			0x00	/* + 4 * n: shift n, then read */
#define VLD_PARA			0x88
#define VLD_PARA_STRUCT			GENMASK(31, 30)
#define VLD_PARA_FRAME_PRED_DCT		BIT(29)
#define VLD_PARA_CONCEALMENT_MV		BIT(28)
#define VLD_PARA_Q_SCALE_TYPE		BIT(27)
#define VLD_PARA_TOP_FIELD_FIRST	BIT(26)
#define VLD_PARA_CODING_TYPE		GENMASK(23, 21)
#define VLD_PARA_INTRA_VLC		BIT(20)
#define VLD_PARA_DC_PRECISION		GENMASK(19, 18)
#define VLD_PARA_ALT_SCAN		BIT(17)
#define VLD_PROC_DECODE			0x004000ff
#define VLD_PICSZ			0x90
#define VLD_PICSZ_MPEG2			BIT(30)
#define VLD_MBROWPRM			0x94
#define VLD_DIGMBSA			0x98
#define VLD_SCALE			0x9c
#define VLD_ERROR			0xe4
#define VLD_FDEC			0x104
#define VLD_FDEC_RELOAD_INTRA		BIT(8)
#define VLD_FDEC_RELOAD_NONINTRA	BIT(9)
#define VLD_BBUFRST			0x10c
#define VLD_MV_OVERFLOW_OFF		0x830

/* MC */
#define MC_R1Y				0x00	/* >> 9 */
#define MC_R1C				0x04	/* >> 8 */
#define MC_R2Y				0x08
#define MC_R2C				0x0c
#define MC_FWDP				0x18
#define MC_DECFLD			0x1c
#define MC_2FLDMD			0x20
#define MC_OPBUF_R2			1
#define MC_OPBUF_B			4
#define MC_ADDRSWAP_MM21		3	/* 4 works too */
#define MC_BY1				0x9c	/* >> 9 */
#define MC_BC1				0xa0	/* >> 8 */
#define MC_NBM_LAYOUT_SLOTS_MM21	3	/* 4: from the H.264 list tables */
#define MC_OUT_C			0x850	/* >> 4 */
#define MC_OUT_Y			0x854	/* >> 4 */
#define MC_OUT_EN			0x858
#define MC_904				0x904

/* PP */
#define PP_3C				0x3c

#define BS_TAIL				0x240
#define MAX_START_CODE_SCAN		4096
#define MPEG2_DPB_SIZE			4
#define MPEG2_MAX_W			2048
#define MPEG2_MAX_AREA			(2048 * 1088)

/**
 * struct vdec_mpeg2_hw_inst - instance of the firmware-less MPEG-2 decoder
 * @ctx: v4l2 context
 * @need: what the picture being decoded needs of its buffers and references
 */
struct vdec_mpeg2_hw_inst {
	struct mtk_vcodec_dec_ctx *ctx;
	struct vdec_hw_need need;
};

static u32 rd(struct vdec_mpeg2_hw_inst *inst, int blk, u32 off)
{
	return vdec_hw_rd(inst->ctx, blk, off);
}

static void wr(struct vdec_mpeg2_hw_inst *inst, int blk, u32 off, u32 val)
{
	vdec_hw_wr(inst->ctx, blk, off, val);
}

static void rmw(struct vdec_mpeg2_hw_inst *inst, int blk, u32 off, u32 clr, u32 set)
{
	vdec_hw_rmw(inst->ctx, blk, off, clr, set);
}

/* the vendor library's sub-block power-down and clock values for MPEG */
static const struct vdec_hw_power vdec_mpeg2_hw_power = {
	.pdn = { 0xfffe, 0x7f6a11df, 0xfffffffb },
	.clk_sel = 1,
};

static void vdec_mpeg2_hw_reset(struct vdec_mpeg2_hw_inst *inst)
{
	vdec_hw_reset(inst->ctx, &vdec_mpeg2_hw_power, VDEC_LD);
	wr(inst, VDEC_MISC, MISC_04, 1);
}

/* Leave the reader at the first slice start code, 00 00 01 01..af. */
static int vdec_mpeg2_hw_find_slice(struct vdec_mpeg2_hw_inst *inst)
{
	unsigned int n;
	u32 win;

	for (n = 0; n < MAX_START_CODE_SCAN; n++) {
		win = rd(inst, VDEC_LD, VLD_BARL);
		if (win >> 8 == 1 && (win & 0xff) >= 0x01 && (win & 0xff) <= 0xaf)
			return 0;
		rd(inst, VDEC_LD, VLD_BARL + 4 * 8);
	}
	return -EINVAL;
}

/* the matrices in zigzag order, as V4L2 has them, first one in bits 31:24 */
static void vdec_mpeg2_hw_write_matrix(struct vdec_mpeg2_hw_inst *inst, u32 base, const u8 *m)
{
	unsigned int i;

	for (i = 0; i < 16; i++) {
		wr(inst, VDEC_LD, VLD_SCL_ADDR, 0x200 + base + 4 * i);
		wr(inst, VDEC_LD, VLD_SCL_DATA, m[4 * i] << 24 | m[4 * i + 1] << 16 |
		   m[4 * i + 2] << 8 | m[4 * i + 3]);
		wr(inst, VDEC_LD, VLD_SCL_ADDR, 0x100 + base + 4 * i);
	}
}

static void vdec_mpeg2_hw_write_matrices(struct vdec_mpeg2_hw_inst *inst,
					 const struct v4l2_ctrl_mpeg2_quantisation *q)
{
	wr(inst, VDEC_LD, VLD_FDEC, 0);
	wr(inst, VDEC_LD, VLD_FDEC, VLD_FDEC_RELOAD_INTRA | VLD_FDEC_RELOAD_NONINTRA);
	vdec_mpeg2_hw_write_matrix(inst, 0x00, q->intra_quantiser_matrix);
	wr(inst, VDEC_LD, VLD_FDEC, VLD_FDEC_RELOAD_INTRA);
	vdec_mpeg2_hw_write_matrix(inst, 0x40, q->non_intra_quantiser_matrix);
	wr(inst, VDEC_LD, VLD_FDEC, VLD_FDEC_RELOAD_NONINTRA);
}

static void vdec_mpeg2_hw_ref(struct vdec_mpeg2_hw_inst *inst, u64 ts, struct vdec_fb *cur,
			      dma_addr_t *y, dma_addr_t *c)
{
	struct vb2_buffer *vb = vdec_hw_find_cap(inst->ctx, ts);

	/* a missing reference, or one too small for this picture, is this picture */
	if (vb && vdec_hw_buf_fits(vb, &inst->need, NULL)) {
		*y = vb2_dma_contig_plane_dma_addr(vb, 0);
		*c = vb2_dma_contig_plane_dma_addr(vb, 1);
	} else {
		mtk_vdec_debug(inst->ctx, "missing reference (ts %llu)", ts);
		*y = cur->base_y.dma_addr;
		*c = cur->base_c.dma_addr;
	}
}

static void vdec_mpeg2_hw_slot(struct vdec_mpeg2_hw_inst *inst, u32 y_reg, u32 c_reg,
			       dma_addr_t y, dma_addr_t c)
{
	wr(inst, VDEC_CM, y_reg, lower_32_bits(y) >> 9);
	wr(inst, VDEC_CM, c_reg, lower_32_bits(c) >> 8);
}

static const void *vdec_mpeg2_hw_ctrl(struct mtk_vcodec_dec_ctx *ctx, u32 id)
{
	struct v4l2_ctrl *ctrl = v4l2_ctrl_find(&ctx->ctrl_hdl, id);

	return ctrl ? ctrl->p_cur.p : NULL;
}

static int vdec_mpeg2_hw_decode(void *h_vdec, struct mtk_vcodec_mem *bs,
				struct vdec_fb *unused, bool *res_chg)
{
	struct vdec_mpeg2_hw_inst *inst = h_vdec;
	struct mtk_vcodec_dec_ctx *ctx = inst->ctx;
	const struct v4l2_ctrl_mpeg2_sequence *seq;
	const struct v4l2_ctrl_mpeg2_picture *pic;
	const struct v4l2_ctrl_mpeg2_quantisation *quant;
	struct mtk_video_dec_buf *src, *dst;
	dma_addr_t fy, fc, by, bc, cy, cc;
	struct vdec_fb *fb;
	u32 w, h, sa, ea, val;
	bool field, second;
	int ret;

	*res_chg = false;
	if (!bs)
		return 0;

	seq = vdec_mpeg2_hw_ctrl(ctx, V4L2_CID_STATELESS_MPEG2_SEQUENCE);
	pic = vdec_mpeg2_hw_ctrl(ctx, V4L2_CID_STATELESS_MPEG2_PICTURE);
	quant = vdec_mpeg2_hw_ctrl(ctx, V4L2_CID_STATELESS_MPEG2_QUANTISATION);
	if (!seq || !pic || !quant)
		return -EINVAL;

	w = ALIGN(seq->horizontal_size, 16);
	h = ALIGN(seq->vertical_size, 16);
	if (seq->chroma_format != 1 || !w || !h || w > MPEG2_MAX_W || w * h > MPEG2_MAX_AREA ||
	    w > ctx->picinfo.buf_w || h > ctx->picinfo.buf_h ||
	    pic->picture_coding_type < V4L2_MPEG2_PIC_CODING_TYPE_I ||
	    pic->picture_coding_type > V4L2_MPEG2_PIC_CODING_TYPE_B ||
	    !pic->picture_structure) {
		mtk_vdec_err(ctx, "unsupported picture: %ux%u, chroma format %u, type %u",
			     w, h, seq->chroma_format, pic->picture_coding_type);
		return -EINVAL;
	}
	inst->need.pitch = ctx->picinfo.buf_w;
	inst->need.height = h;
	field = pic->picture_structure != V4L2_MPEG2_PIC_FRAME;
	/*
	 * The second field of an I or P frame: the one decoded into the
	 * CAPTURE buffer that holds the first. The order of the fields is their
	 * order in the stream (top_field_first is 0 in every field picture).
	 */
	second = field && !ctx->m2m_ctx->new_frame &&
		 pic->picture_coding_type != V4L2_MPEG2_PIC_CODING_TYPE_B;

	fb = ctx->dev->vdec_pdata->get_cap_buffer(ctx);
	if (!fb)
		return -ENOMEM;
	src = container_of(bs, struct mtk_video_dec_buf, bs_buffer);
	dst = container_of(fb, struct mtk_video_dec_buf, frame_buffer);
	v4l2_m2m_buf_copy_metadata(&src->m2m_buf.vb, &dst->m2m_buf.vb);
	if (!vdec_hw_buf_fits(&dst->m2m_buf.vb.vb2_buf, &inst->need, NULL)) {
		mtk_vdec_err(ctx, "CAPTURE buffer %u is too small", dst->m2m_buf.vb.vb2_buf.index);
		return -EINVAL;
	}
	cy = fb->base_y.dma_addr;
	cc = fb->base_c.dma_addr;

	sa = lower_32_bits(bs->dma_addr);
	ea = sa + min_t(u32, ALIGN(bs->size + BS_TAIL, 64),
			ALIGN_DOWN(vb2_plane_size(&src->m2m_buf.vb.vb2_buf, 0), 64));

	vdec_mpeg2_hw_reset(inst);
	wr(inst, VDEC_LD, VLD_SCALE, 0x30fff);
	ret = vdec_hw_init_bs(inst->ctx, VDEC_LD, sa, ea, sa);
	if (ret)
		goto err_reset;
	ret = vdec_mpeg2_hw_find_slice(inst);
	if (ret) {
		mtk_vdec_err(ctx, "no slice in the bitstream");
		goto err_reset;
	}
	vdec_mpeg2_hw_write_matrices(inst, quant);

	val = FIELD_PREP(VLD_PARA_STRUCT, pic->picture_structure) |
	      FIELD_PREP(VLD_PARA_CODING_TYPE, pic->picture_coding_type) |
	      FIELD_PREP(VLD_PARA_DC_PRECISION, pic->intra_dc_precision) |
	      (pic->f_code[0][0] & 0xf) << 12 | (pic->f_code[0][1] & 0xf) << 8 |
	      (pic->f_code[1][0] & 0xf) << 4 | (pic->f_code[1][1] & 0xf);
	if (pic->flags & V4L2_MPEG2_PIC_FLAG_FRAME_PRED_DCT)
		val |= VLD_PARA_FRAME_PRED_DCT;
	if (pic->flags & V4L2_MPEG2_PIC_FLAG_CONCEALMENT_MV)
		val |= VLD_PARA_CONCEALMENT_MV;
	if (pic->flags & V4L2_MPEG2_PIC_FLAG_Q_SCALE_TYPE)
		val |= VLD_PARA_Q_SCALE_TYPE;
	if (pic->flags & V4L2_MPEG2_PIC_FLAG_TOP_FIELD_FIRST)
		val |= VLD_PARA_TOP_FIELD_FIRST;
	if (pic->flags & V4L2_MPEG2_PIC_FLAG_INTRA_VLC)
		val |= VLD_PARA_INTRA_VLC;
	if (pic->flags & V4L2_MPEG2_PIC_FLAG_ALT_SCAN)
		val |= VLD_PARA_ALT_SCAN;
	wr(inst, VDEC_LD, VLD_PARA, val);
	wr(inst, VDEC_LD, VLD_PICSZ, VLD_PICSZ_MPEG2 | h << 16 | 0x1ff);
	wr(inst, VDEC_TOP, VLDTOP_PIC_PIX_SIZE, (field ? h / 2 : h) << 16 | w);
	wr(inst, VDEC_CM, MC_PIC_W_MB, ctx->picinfo.buf_w / 16);	/* MM21 pitch */
	wr(inst, VDEC_LD, VLD_MBROWPRM, 0x1ff);
	wr(inst, VDEC_LD, VLD_DIGMBSA, 0x3ff);
	wr(inst, VDEC_CM, MC_PP_ENABLE, 0);
	wr(inst, VDEC_CM, MC_UFO, 0);
	/* the MC writes MM21, and reads MM21 references from slots R1/R2 */
	wr(inst, VDEC_CM, MC_ADDRSWAP, MC_ADDRSWAP_MM21);
	rmw(inst, VDEC_CM, MC_NBM_CTRL, MC_NBM_LAYOUT, MC_NBM_LAYOUT_SLOTS_MM21);
	rmw(inst, VDEC_CM, MC_YC_SEP, MC_YC_SEP_EN, 0);
	wr(inst, VDEC_CM, MC_920, BIT(24));
	wr(inst, VDEC_PP, PP_3C, BIT(28));

	/*
	 * Slot 1 forward, slot 2 backward (B) or the current frame. I and P
	 * pictures are written through slot 2, B pictures through the B output
	 * slot. The second field of an I or P frame is decoded in second-field
	 * mode: a P field then predicts from the first field in the current
	 * frame and from the field of its own parity in the forward reference.
	 */
	vdec_mpeg2_hw_ref(inst, pic->forward_ref_ts, fb, &fy, &fc);
	vdec_mpeg2_hw_ref(inst, pic->backward_ref_ts, fb, &by, &bc);
	switch (pic->picture_coding_type) {
	case V4L2_MPEG2_PIC_CODING_TYPE_I:
		vdec_mpeg2_hw_slot(inst, MC_R1Y, MC_R1C, cy, cc);
		vdec_mpeg2_hw_slot(inst, MC_R2Y, MC_R2C, cy, cc);
		break;
	case V4L2_MPEG2_PIC_CODING_TYPE_P:
		vdec_mpeg2_hw_slot(inst, MC_R1Y, MC_R1C, fy, fc);
		vdec_mpeg2_hw_slot(inst, MC_R2Y, MC_R2C, cy, cc);
		break;
	default:
		vdec_mpeg2_hw_slot(inst, MC_R1Y, MC_R1C, fy, fc);
		vdec_mpeg2_hw_slot(inst, MC_R2Y, MC_R2C, by, bc);
		break;
	}
	if (pic->picture_coding_type == V4L2_MPEG2_PIC_CODING_TYPE_B) {
		vdec_mpeg2_hw_slot(inst, MC_BY1, MC_BC1, cy, cc);
		wr(inst, VDEC_CM, MC_OPBUF, MC_OPBUF_B);
	} else {
		wr(inst, VDEC_CM, MC_OPBUF, MC_OPBUF_R2);
	}
	wr(inst, VDEC_CM, MC_FWDP, 0);
	wr(inst, VDEC_CM, MC_OUT_C, lower_32_bits(cc) >> 4);
	wr(inst, VDEC_CM, MC_OUT_Y, lower_32_bits(cy) >> 4);
	wr(inst, VDEC_CM, MC_OUT_EN, 1);
	wr(inst, VDEC_CM, MC_DECFLD, pic->picture_structure == V4L2_MPEG2_PIC_BOTTOM_FIELD);
	wr(inst, VDEC_CM, MC_2FLDMD, second);
	wr(inst, VDEC_CM, MC_UMV_PIC_WIDTH, w);
	wr(inst, VDEC_CM, MC_UMV_PIC_HEIGHT, h);
	/* no motion vector overflow detection, as the vendor's conformance mode */
	rmw(inst, VDEC_LD, VLD_BBUFRST, 0, VLD_MV_OVERFLOW_OFF);
	rmw(inst, VDEC_CM, MC_904, 0, 0x30);

	ctx->int_cond[MTK_VDEC_CORE] = 0;
	wr(inst, VDEC_LD, VLD_PROC, VLD_PROC_DECODE);
	ret = vdec_hw_wait(inst->ctx, vdec_hw_mc_pos, NULL);
	if (ret) {
		dev_err_ratelimited(&ctx->dev->plat_dev->dev,
				    "MPEG-2 decode %s at MB (%u, %u), error %#x\n",
				    ret == -EBADMSG ? "stalled" : "timeout",
				    rd(inst, VDEC_CM, MC_MBX), rd(inst, VDEC_CM, MC_MBY),
				    rd(inst, VDEC_LD, VLD_ERROR));
		goto err_reset;
	}
	val = rd(inst, VDEC_LD, VLD_ERROR);
	if (val & GENMASK(5, 0))
		mtk_vdec_debug(ctx, "MPEG-2 decode error %#x", val);
	return 0;

err_reset:
	vdec_mpeg2_hw_reset(inst);
	return ret;
}

static int vdec_mpeg2_hw_get_param(void *h_vdec, enum vdec_get_param_type type, void *out)
{
	struct vdec_mpeg2_hw_inst *inst = h_vdec;
	struct mtk_vcodec_dec_ctx *ctx = inst->ctx;
	struct v4l2_rect *cr;

	switch (type) {
	case GET_PARAM_PIC_INFO:
		ctx->picinfo.buf_w = ALIGN(ctx->picinfo.pic_w, VCODEC_DEC_ALIGNED_64);
		ctx->picinfo.buf_h = ALIGN(ctx->picinfo.pic_h, VCODEC_DEC_ALIGNED_64);
		ctx->picinfo.fb_sz[0] = ctx->picinfo.buf_w * ctx->picinfo.buf_h;
		ctx->picinfo.fb_sz[1] = ctx->picinfo.fb_sz[0] >> 1;
		*(struct vdec_pic_info *)out = ctx->picinfo;
		break;
	case GET_PARAM_DPB_SIZE:
		*(unsigned int *)out = MPEG2_DPB_SIZE;
		break;
	case GET_PARAM_CROP_INFO:
		cr = out;
		cr->left = 0;
		cr->top = 0;
		cr->width = ctx->picinfo.pic_w;
		cr->height = ctx->picinfo.pic_h;
		break;
	default:
		return -EINVAL;
	}
	return 0;
}

static int vdec_mpeg2_hw_init(struct mtk_vcodec_dec_ctx *ctx)
{
	struct vdec_mpeg2_hw_inst *inst;

	inst = kzalloc_obj(*inst);
	if (!inst)
		return -ENOMEM;
	inst->ctx = ctx;
	ctx->drv_handle = inst;
	return 0;
}

static void vdec_mpeg2_hw_deinit(void *h_vdec)
{
	kfree(h_vdec);
}

const struct vdec_common_if vdec_mpeg2_slice_hw_if = {
	.init		= vdec_mpeg2_hw_init,
	.decode		= vdec_mpeg2_hw_decode,
	.get_param	= vdec_mpeg2_hw_get_param,
	.deinit		= vdec_mpeg2_hw_deinit,
};
