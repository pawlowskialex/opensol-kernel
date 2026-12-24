// SPDX-License-Identifier: GPL-2.0
/*
 * VP8 stateless decoding without a coprocessor: the kernel programs the
 * single-core decoder of MT6789 directly.
 *
 * The hardware decodes the first partition with its own boolean decoder, but
 * can only start that decoder at the beginning of the partition: there is no
 * way to load an entropy coder state. So the driver reads the frame header
 * through the hardware (the values must agree with the V4L2 control), loads
 * the probabilities V4L2 gives into the decoder's tables, and lets the
 * hardware consume the probability updates, which leaves the tables as V4L2
 * says. The DCT partitions are read by a second bitstream reader.
 *
 * Blocks: VLD (first bitstream reader) at the base, VLD_TOP +0x800, MC
 * +0x1000, AVC_MV +0x3000, PP +0x4000, MISC +0x5000, the second bitstream
 * reader at +0x6800 and the VP8 block (header registers, boolean decoders,
 * probability tables) at +0x7800.
 *
 * Constants written without an explanation (to registers named after their
 * offset, error masks, mode bits) are the vendor library's values; what
 * they mean is not known.
 */

#include <linux/bitfield.h>
#include <linux/iopoll.h>
#include <linux/module.h>
#include <linux/overflow.h>
#include <linux/slab.h>
#include <media/v4l2-mem2mem.h>
#include <media/videobuf2-dma-contig.h>

#include "../mtk_vcodec_dec.h"
#include "../../common/mtk_vcodec_intr.h"
#include "../vdec_drv_base.h"
#include "../vdec_drv_if.h"
#include "vdec_req_hw_common.h"

/* VLD_TOP */
#define VLDTOP_SEGID_ADDR		0x3c
#define VLDTOP_ERR_CONCEAL		0x5c

/* MC */
#define MC_REF_Y(i)			(0x3e0 + 4 * (i))	/* last, golden, altref */
#define MC_WRAPPER_SWITCH		0x57c
#define MC_LUMA_SIZE			0x934
#define MC_VLD_WRAPPER_ADDR		0x93c
#define MC_VLD_WRAPPER_WRITE		BIT(16)
#define MC_VLD_WRAPPER_DATA		0x940
#define MC_VP8_SETTING			0x97c
#define MC_VP8_6TAP			BIT(4)
#define MC_VP8_FULL_PIXEL		BIT(8)
#define MC_REF_C(i)			(0xb64 + 4 * (i))

/* AVC_MV */
#define AMV_VP8_SIGN_BIAS		0x2d4

/* PP */
#define PP_VP8_PARA			0x20
#define PP_VP8_FILTER_LEVEL		0x24
#define PP_VP8_REF_DELTA		0x28
#define PP_VP8_MODE_DELTA		0x2c

/* VP8 block */
#define VP8_BARL(r)			(0x200 * (r))	/* + 4 * n: peek, then shift n */
#define VP8_LITERAL(n)			(0x80 + 4 * (n))	/* next n-bit literal */
#define VP8_CTRL			0xa4
#define VP8_HEADER2			0xa8
#define VP8_HEADER3			0xac
#define VP8_PICPROB			0xb0
#define VP8_START			0xb8
#define VP8_COEF_ADDR(i)		(0xc0 + 4 * (i))
#define VP8_COEF_SIZE(i)		(0xe0 + 4 * (i))
#define VP8_COEF_SRAM_ADDR		0x100
#define VP8_COEF_SRAM_DATA		0x104
#define VP8_CTX_SRAM_ADDR		0x108
#define VP8_CTX_SRAM_DATA		0x10c
#define VP8_BOOL_INIT(r)		(0x110 + 4 * (r))
#define VP8_MV_PROB			0x120
#define VP8_BOOL_RESET			0x144
#define VP8_COEF_UPDATE			0x148
#define VP8_MV_UPDATE			0x14c
#define VP8_ERROR			0x15c
#define VP8_ERROR_XY			0x160
#define VP8_VLD_OK			0x170
#define VP8_PIC_FINISH			0x174

/* context SRAM rows */
#define CTX_SEGMENT_PROBS		0x00
#define CTX_Y_MODE_PROBS		0x04
#define CTX_UV_MODE_PROBS		0x08
#define CTX_MV_SHORT(c)			(0x0c + 8 * (c))
#define CTX_MV_LONG(c)			(0x10 + 8 * (c))

#define VP8_MV_IS_SHORT			0
#define VP8_MV_SIGN			1
#define VP8_MV_SHORT			2
#define VP8_MV_LONG			9

/* the segment map is kept in the VLD wrapper SRAM: 272 rows of 4 words */
#define SEG_SRAM_ROWS			272

#define SEGID_SZ			(256 * 1024)
#define BS_TAIL				0x400
#define VP8_DPB_SIZE			4
#define VP8_MAX_W			2048
#define VP8_MAX_AREA			0x220000

/* RFC 6386, 14.1 */
static const u16 vp8_dc_q[128] = {
	4, 5, 6, 7, 8, 9, 10, 10, 11, 12, 13, 14, 15, 16, 17, 17,
	18, 19, 20, 20, 21, 21, 22, 22, 23, 23, 24, 25, 25, 26, 27, 28,
	29, 30, 31, 32, 33, 34, 35, 36, 37, 37, 38, 39, 40, 41, 42, 43,
	44, 45, 46, 46, 47, 48, 49, 50, 51, 52, 53, 54, 55, 56, 57, 58,
	59, 60, 61, 62, 63, 64, 65, 66, 67, 68, 69, 70, 71, 72, 73, 74,
	75, 76, 76, 77, 78, 79, 80, 81, 82, 83, 84, 85, 86, 87, 88, 89,
	91, 93, 95, 96, 98, 100, 101, 102, 104, 106, 108, 110, 112, 114, 116, 118,
	122, 124, 126, 128, 130, 132, 134, 136, 138, 140, 143, 145, 148, 151, 154, 157,
};

static const u16 vp8_ac_q[128] = {
	4, 5, 6, 7, 8, 9, 10, 11, 12, 13, 14, 15, 16, 17, 18, 19,
	20, 21, 22, 23, 24, 25, 26, 27, 28, 29, 30, 31, 32, 33, 34, 35,
	36, 37, 38, 39, 40, 41, 42, 43, 44, 45, 46, 47, 48, 49, 50, 51,
	52, 53, 54, 55, 56, 57, 58, 60, 62, 64, 66, 68, 70, 72, 74, 76,
	78, 80, 82, 84, 86, 88, 90, 92, 94, 96, 98, 100, 102, 104, 106, 108,
	110, 112, 114, 116, 119, 122, 125, 128, 131, 134, 137, 140, 143, 146, 149, 152,
	155, 158, 161, 164, 167, 170, 173, 177, 181, 185, 189, 193, 197, 201, 205, 209,
	213, 217, 221, 225, 229, 234, 239, 245, 249, 254, 259, 264, 269, 274, 279, 284,
};

/* RFC 6386, 17.2: default motion vector probabilities (row, column) */
static const u8 vp8_default_mv_probs[2][V4L2_VP8_MV_PROB_CNT] = {
	{ 162, 128, 225, 146, 172, 147, 214, 39, 156,
	  128, 129, 132, 75, 145, 178, 206, 239, 254, 254 },
	{ 164, 128, 204, 170, 119, 235, 140, 230, 228,
	  128, 130, 130, 74, 148, 180, 203, 236, 254, 254 },
};

/**
 * struct vdec_vp8_hw_inst - instance of the firmware-less VP8 decoder
 * @ctx: v4l2 context
 * @segid: segment ID buffer
 * @vld_wrap: MC VLD wrapper work buffer
 * @pp_wrap: MC PP wrapper work buffer
 * @seg_sram: the segment map, saved from the VLD wrapper SRAM
 * @seg_sram_valid: @seg_sram holds the map of the last decoded frame
 * @need: what the frame being decoded needs of its buffers and references
 * @clamping_type: from the last key frame
 */
struct vdec_vp8_hw_inst {
	struct mtk_vcodec_dec_ctx *ctx;
	struct mtk_vcodec_mem segid;
	struct mtk_vcodec_mem vld_wrap;
	struct mtk_vcodec_mem pp_wrap;
	u32 seg_sram[SEG_SRAM_ROWS][4];
	bool seg_sram_valid;
	struct vdec_hw_need need;
	u8 clamping_type;
};

static void __iomem *reg(struct vdec_vp8_hw_inst *inst, int blk)
{
	return vdec_hw_reg(inst->ctx, blk);
}

static u32 rd(struct vdec_vp8_hw_inst *inst, int blk, u32 off)
{
	return vdec_hw_rd(inst->ctx, blk, off);
}

static void wr(struct vdec_vp8_hw_inst *inst, int blk, u32 off, u32 val)
{
	vdec_hw_wr(inst->ctx, blk, off, val);
}

static void rmw(struct vdec_vp8_hw_inst *inst, int blk, u32 off, u32 clr, u32 set)
{
	vdec_hw_rmw(inst->ctx, blk, off, clr, set);
}

/* ------------------------------------------------------------ bit readers */

/* raw bits from bitstream reader @r (0: first partition, 1: DCT partitions) */
static u32 raw_bits(struct vdec_vp8_hw_inst *inst, unsigned int r, unsigned int n)
{
	u32 val = rd(inst, VDEC_HWD, VP8_BARL(r)) >> (32 - n);

	rd(inst, VDEC_HWD, VP8_BARL(r) + 4 * n);
	return val;
}

/* L(n) from the boolean decoder of the first partition */
static u32 lit(struct vdec_vp8_hw_inst *inst, unsigned int n)
{
	return rd(inst, VDEC_HWD, VP8_LITERAL(n));
}

/* an optional signed value: flag, magnitude, sign */
static s32 lit_signed(struct vdec_vp8_hw_inst *inst, unsigned int n)
{
	s32 val;

	if (!lit(inst, 1))
		return 0;
	val = lit(inst, n);
	return lit(inst, 1) ? -val : val;
}

/* ------------------------------------------------------------ hardware setup */

/* the vendor library's sub-block power-down and clock values for VP8 */
static const struct vdec_hw_power vdec_vp8_hw_power = {
	.pdn = { 0xff7f, 0x71201102, 0xfffffffb },
	.clk_sel = 1,
};

/* @blk: the bitstream reader to reset (VDEC_LD or VDEC_HWB) */
static void vdec_vp8_hw_reset(struct vdec_vp8_hw_inst *inst, int blk)
{
	vdec_hw_reset(inst->ctx, &vdec_vp8_hw_power, blk);
	rmw(inst, VDEC_CM, MC_920, 0, BIT(24));
	wr(inst, VDEC_HWD, VP8_CTRL, 1);
	wr(inst, VDEC_MISC, MISC_160, 0x65ff10);
}

/*
 * Start bitstream reader @blk (VDEC_LD or VDEC_HWB) at byte @start: the
 * reader starts at a 16-byte boundary and skips the rest.
 */
static int vdec_vp8_hw_init_bs(struct vdec_vp8_hw_inst *inst, int blk, u32 sa, u32 ea,
			       u32 start)
{
	unsigned int r = blk == VDEC_HWB, i;
	int ret;

	ret = vdec_hw_init_bs(inst->ctx, blk, sa, ea, start & ~15);
	if (ret)
		return ret;
	for (i = 0; i < (start & 15); i++)
		raw_bits(inst, r, 8);
	return 0;
}

static int vdec_vp8_hw_wait_cmd(struct vdec_vp8_hw_inst *inst, u32 off)
{
	u32 val;

	wr(inst, VDEC_HWD, off, 1);
	return readl_poll_timeout_atomic(reg(inst, VDEC_HWD) + off, val, !val, 1, 10000);
}

/* ------------------------------------------------------------ probabilities */

static void vdec_vp8_hw_ctx_row(struct vdec_vp8_hw_inst *inst, u32 row, const u8 *p,
				unsigned int n)
{
	unsigned int i;
	u32 word = 0;

	wr(inst, VDEC_HWD, VP8_CTX_SRAM_ADDR, row);
	for (i = 0; i < n; i++) {
		word |= p[i] << (8 * (i % 4));
		if (i % 4 == 3 || i == n - 1) {
			wr(inst, VDEC_HWD, VP8_CTX_SRAM_DATA, word);
			word = 0;
		}
	}
}

static void vdec_vp8_hw_write_mv_probs(struct vdec_vp8_hw_inst *inst,
				       const u8 (*mv)[V4L2_VP8_MV_PROB_CNT])
{
	unsigned int c;

	/* c = 0: row (vertical) component, c = 1: column */
	wr(inst, VDEC_HWD, VP8_MV_PROB,
	   mv[1][VP8_MV_IS_SHORT] | mv[0][VP8_MV_IS_SHORT] << 8 |
	   mv[1][VP8_MV_SIGN] << 16 | mv[0][VP8_MV_SIGN] << 24);
	for (c = 0; c < 2; c++) {
		vdec_vp8_hw_ctx_row(inst, CTX_MV_SHORT(c), &mv[c][VP8_MV_SHORT], 7);
		vdec_vp8_hw_ctx_row(inst, CTX_MV_LONG(c), &mv[c][VP8_MV_LONG], 10);
	}
}

static void vdec_vp8_hw_write_coef_probs(struct vdec_vp8_hw_inst *inst,
					 const struct v4l2_ctrl_vp8_frame *f)
{
	unsigned int t, b, c, i;
	u32 addr = 0, word;

	for (t = 0; t < 4; t++) {
		for (b = 0; b < 8; b++) {
			for (c = 0; c < 3; c++, addr += 4) {
				const u8 *p = f->entropy.coeff_probs[t][b][c];

				wr(inst, VDEC_HWD, VP8_COEF_SRAM_ADDR, addr);
				for (i = 0; i < V4L2_VP8_COEFF_PROB_CNT; i += 4) {
					word = p[i] | p[i + 1] << 8 | p[i + 2] << 16;
					if (i + 3 < V4L2_VP8_COEFF_PROB_CNT)
						word |= p[i + 3] << 24;
					wr(inst, VDEC_HWD, VP8_COEF_SRAM_DATA, word);
				}
			}
		}
	}
}

/* ------------------------------------------------------------ quantization */

static unsigned int q_index(int q)
{
	return clamp(q, 0, 127);
}

static void vdec_vp8_hw_write_dequant(struct vdec_vp8_hw_inst *inst,
				      const struct v4l2_ctrl_vp8_frame *f)
{
	const struct v4l2_vp8_quantization *q = &f->quant;
	unsigned int s;

	for (s = 0; s < 4; s++) {
		int base = q->y_ac_qi;
		u32 dc, ac;

		if (f->segment.flags & V4L2_VP8_SEGMENT_FLAG_ENABLED) {
			if (f->segment.flags & V4L2_VP8_SEGMENT_FLAG_DELTA_VALUE_MODE)
				base += f->segment.quant_update[s];
			else
				base = f->segment.quant_update[s];
		}
		base = q_index(base);

		/* Y2 */
		dc = 2 * vp8_dc_q[q_index(base + q->y2_dc_delta)];
		ac = max(vp8_ac_q[q_index(base + q->y2_ac_delta)] * 155 / 100, 8);
		wr(inst, VDEC_LD, VLD_SCL_ADDR, 16 * s);
		wr(inst, VDEC_LD, VLD_SCL_DATA, dc << 16 | ac);
		/* Y1 */
		dc = vp8_dc_q[q_index(base + q->y_dc_delta)];
		ac = vp8_ac_q[base];
		wr(inst, VDEC_LD, VLD_SCL_ADDR, 16 * s + 4);
		wr(inst, VDEC_LD, VLD_SCL_DATA, dc << 16 | ac);
		/* UV */
		dc = min_t(u32, vp8_dc_q[q_index(base + q->uv_dc_delta)], 132);
		ac = vp8_ac_q[q_index(base + q->uv_ac_delta)];
		wr(inst, VDEC_LD, VLD_SCL_ADDR, 16 * s + 8);
		wr(inst, VDEC_LD, VLD_SCL_DATA, dc << 16 | ac);
	}
}

/* ------------------------------------------------------------ segment map */

/* The segment map lives in the VLD wrapper SRAM, which other decodes overwrite. */
static void vdec_vp8_hw_seg_sram(struct vdec_vp8_hw_inst *inst, bool save)
{
	u32 base = (rd(inst, VDEC_TOP, VLDTOP_SEGID_ADDR) >> 4) << 2;
	unsigned int i;
	int j;

	for (i = 0; i < SEG_SRAM_ROWS; i++) {
		for (j = 3; j >= 0; j--) {
			u32 addr = base + 4 * i + j;

			if (save) {
				wr(inst, VDEC_CM, MC_VLD_WRAPPER_ADDR, addr);
				inst->seg_sram[i][j] = rd(inst, VDEC_CM, MC_VLD_WRAPPER_DATA);
			} else {
				wr(inst, VDEC_CM, MC_VLD_WRAPPER_ADDR, addr | MC_VLD_WRAPPER_WRITE);
				wr(inst, VDEC_CM, MC_VLD_WRAPPER_DATA, inst->seg_sram[i][j]);
			}
		}
	}
}

/*
 * Read the frame header (RFC 6386, 9.2-9.11 and 19.2) through the first
 * boolean decoder, programming the probability tables where the hardware
 * parses the updates itself. Returns the number of DCT partitions or an error.
 */
static int vdec_vp8_hw_parse_header(struct vdec_vp8_hw_inst *inst,
				    const struct v4l2_ctrl_vp8_frame *f, bool key)
{
	struct mtk_vcodec_dec_ctx *ctx = inst->ctx;
	bool seg_enabled, update_map = false, skip;
	unsigned int i, log2_parts;
	u32 val;
	int ret;

	if (key) {
		lit(inst, 1);	/* color_space */
		inst->clamping_type = lit(inst, 1);
	}
	seg_enabled = lit(inst, 1);
	if (seg_enabled) {
		bool update_data;

		update_map = lit(inst, 1);
		update_data = lit(inst, 1);
		if (update_data) {
			lit(inst, 1);	/* segment_feature_mode */
			for (i = 0; i < 4; i++)
				lit_signed(inst, 7);
			for (i = 0; i < 4; i++)
				lit_signed(inst, 6);
		}
		if (update_map)
			for (i = 0; i < 3; i++)
				if (lit(inst, 1))
					lit(inst, 8);
		vdec_vp8_hw_ctx_row(inst, CTX_SEGMENT_PROBS, f->segment.segment_probs, 3);
	}
	if (seg_enabled != !!(f->segment.flags & V4L2_VP8_SEGMENT_FLAG_ENABLED) ||
	    update_map != !!(f->segment.flags & V4L2_VP8_SEGMENT_FLAG_UPDATE_MAP))
		goto mismatch;

	lit(inst, 1);	/* filter_type */
	if (lit(inst, 6) != f->lf.level)
		goto mismatch;
	lit(inst, 3);	/* sharpness_level */
	/* loop_filter_adj_enable, mode_ref_lf_delta_update */
	if (lit(inst, 1) && lit(inst, 1)) {
		for (i = 0; i < 8; i++)
			lit_signed(inst, 6);
	}

	log2_parts = lit(inst, 2);
	if (1 << log2_parts != f->num_dct_parts)
		goto mismatch;
	ret = log2_parts;

	if (lit(inst, 7) != f->quant.y_ac_qi)
		goto mismatch;
	for (i = 0; i < 5; i++)
		lit_signed(inst, 4);

	if (!key) {
		bool refresh_golden = lit(inst, 1), refresh_alt = lit(inst, 1);

		if (!refresh_golden)
			lit(inst, 2);	/* copy_buffer_to_golden */
		if (!refresh_alt)
			lit(inst, 2);	/* copy_buffer_to_alternate */
		val = lit(inst, 1);	/* sign_bias_golden */
		val |= lit(inst, 1) << 1;
		wr(inst, VDEC_AV, AMV_VP8_SIGN_BIAS, val);
	} else {
		wr(inst, VDEC_AV, AMV_VP8_SIGN_BIAS, 0);
	}
	lit(inst, 1);	/* refresh_entropy_probs */
	if (!key)
		lit(inst, 1);	/* refresh_last */

	vdec_vp8_hw_write_coef_probs(inst, f);
	if (vdec_vp8_hw_wait_cmd(inst, VP8_COEF_UPDATE)) {
		mtk_vdec_err(ctx, "coefficient probability update timeout");
		return -ETIMEDOUT;
	}

	skip = lit(inst, 1);
	if (skip != !!(f->flags & V4L2_VP8_FRAME_FLAG_MB_NO_SKIP_COEFF))
		goto mismatch;
	val = inst->clamping_type | FIELD_PREP(GENMASK(13, 12), log2_parts);
	if (seg_enabled)
		val |= BIT(4) | (update_map ? BIT(8) : 0);
	if (skip)
		val |= BIT(16);
	wr(inst, VDEC_HWD, VP8_HEADER3, val);

	val = 0;
	if (skip)
		val = lit(inst, 8);	/* prob_skip_false */
	if (!key) {
		val |= lit(inst, 8) << 8;	/* prob_intra */
		val |= lit(inst, 8) << 16;	/* prob_last */
		val |= lit(inst, 8) << 24;	/* prob_gf */
		if (lit(inst, 1))
			for (i = 0; i < 4; i++)
				lit(inst, 8);
		if (lit(inst, 1))
			for (i = 0; i < 3; i++)
				lit(inst, 8);
		vdec_vp8_hw_ctx_row(inst, CTX_Y_MODE_PROBS, f->entropy.y_mode_probs, 4);
		vdec_vp8_hw_ctx_row(inst, CTX_UV_MODE_PROBS, f->entropy.uv_mode_probs, 3);
		vdec_vp8_hw_write_mv_probs(inst, f->entropy.mv_probs);
		if (vdec_vp8_hw_wait_cmd(inst, VP8_MV_UPDATE)) {
			mtk_vdec_err(ctx, "motion vector probability update timeout");
			return -ETIMEDOUT;
		}
	}
	wr(inst, VDEC_HWD, VP8_PICPROB, val);
	return ret;

mismatch:
	mtk_vdec_err(ctx, "frame header doesn't match the frame control");
	return -EINVAL;
}

/* ------------------------------------------------------------ picture */

static void vdec_vp8_hw_ref(struct vdec_vp8_hw_inst *inst, u64 ts, struct vdec_fb *cur,
			    unsigned int i)
{
	dma_addr_t y = cur->base_y.dma_addr, c = cur->base_c.dma_addr;
	struct vb2_buffer *vb;

	/* a missing reference, or one too small for this frame, is this frame */
	vb = vdec_hw_find_cap(inst->ctx, ts);
	if (vb && vdec_hw_buf_fits(vb, &inst->need, NULL)) {
		y = vb2_dma_contig_plane_dma_addr(vb, 0);
		c = vb2_dma_contig_plane_dma_addr(vb, 1);
	} else {
		mtk_vdec_debug(inst->ctx, "missing reference %u (ts %llu)", i, ts);
	}
	wr(inst, VDEC_CM, MC_REF_Y(i), lower_32_bits(y));
	wr(inst, VDEC_CM, MC_REF_C(i), lower_32_bits(c));
}

static void vdec_vp8_hw_loop_filter(struct vdec_vp8_hw_inst *inst,
				    const struct v4l2_ctrl_vp8_frame *f, bool key)
{
	const struct v4l2_vp8_loop_filter *lf = &f->lf;
	bool simple = lf->flags & V4L2_VP8_LF_FILTER_TYPE_SIMPLE;
	u32 levels = 0, refd = 0, moded = 0;
	unsigned int s;

	if (!lf->level) {
		wr(inst, VDEC_CM, MC_PP_DBLK_MODE, 0);
		wr(inst, VDEC_PP, PP_VP8_PARA, 0);
		return;
	}
	wr(inst, VDEC_CM, MC_PP_DBLK_MODE, simple ? 2 : 3);
	wr(inst, VDEC_PP, PP_VP8_PARA, 1 | (simple ? BIT(4) : 0) |
	   (lf->flags & V4L2_VP8_LF_ADJ_ENABLE ? BIT(8) : 0) | (key ? 0 : BIT(12)) |
	   FIELD_PREP(GENMASK(18, 16), lf->sharpness_level));
	for (s = 0; s < 4; s++) {
		int level = lf->level;

		if (f->segment.flags & V4L2_VP8_SEGMENT_FLAG_ENABLED) {
			if (f->segment.flags & V4L2_VP8_SEGMENT_FLAG_DELTA_VALUE_MODE)
				level = clamp(level + f->segment.lf_update[s], 0, 63);
			else
				level = f->segment.lf_update[s];
		}
		levels |= (level & 0x3f) << (8 * s);
		refd |= (u8)lf->ref_frm_delta[s] << (8 * s);
		moded |= (u8)lf->mb_mode_delta[s] << (8 * s);
	}
	wr(inst, VDEC_PP, PP_VP8_FILTER_LEVEL, levels);
	wr(inst, VDEC_PP, PP_VP8_REF_DELTA, refd);
	wr(inst, VDEC_PP, PP_VP8_MODE_DELTA, moded);
}

static void vdec_vp8_hw_start(struct vdec_vp8_hw_inst *inst,
			      const struct v4l2_ctrl_vp8_frame *f, bool key,
			      struct vdec_fb *fb)
{
	u32 mb_w = DIV_ROUND_UP(f->width, 16), mb_h = DIV_ROUND_UP(f->height, 16);
	u32 stride_mb = inst->ctx->picinfo.buf_w / 16;
	u32 y = lower_32_bits(fb->base_y.dma_addr), c = lower_32_bits(fb->base_c.dma_addr);
	u32 val;

	wr(inst, VDEC_CM, MC_ADDRSWAP, 0);
	wr(inst, VDEC_CM, MC_UMV_PIC_WIDTH, mb_w * 16);
	wr(inst, VDEC_CM, MC_UMV_PIC_HEIGHT, mb_h * 16);
	wr(inst, VDEC_CM, MC_PIC_W_MB, stride_mb);	/* reference stride */
	val = rd(inst, VDEC_CM, MC_VP8_SETTING) & BIT(0);
	if (f->version == 0)
		val |= MC_VP8_6TAP;
	if (f->version == 3)
		val |= MC_VP8_FULL_PIXEL;
	wr(inst, VDEC_CM, MC_VP8_SETTING, val);

	wr(inst, VDEC_CM, MC_LUMA_SIZE, c - y);
	if (key) {
		struct vdec_fb none = *fb;

		vdec_vp8_hw_ref(inst, 0, &none, 0);
		vdec_vp8_hw_ref(inst, 0, &none, 1);
		vdec_vp8_hw_ref(inst, 0, &none, 2);
	} else {
		vdec_vp8_hw_ref(inst, f->last_frame_ts, fb, 0);
		vdec_vp8_hw_ref(inst, f->golden_frame_ts, fb, 1);
		vdec_vp8_hw_ref(inst, f->alt_frame_ts, fb, 2);
	}
	/* chroma planes are separate buffers: reference chroma from the C table */
	rmw(inst, VDEC_CM, MC_YC_SEP, 0, MC_YC_SEP_EN);
	rmw(inst, VDEC_CM, MC_NBM_CTRL, MC_NBM_LAYOUT, MC_NBM_LAYOUT_MM21);

	/* output through the post-processor */
	vdec_hw_pp_out(inst->ctx, y, c, stride_mb, mb_w, mb_h);
	wr(inst, VDEC_CM, MC_WRAPPER_SWITCH, 0);

	wr(inst, VDEC_TOP, VLDTOP_SEGID_ADDR, lower_32_bits(inst->segid.dma_addr));
	wr(inst, VDEC_CM, MC_VLD_WRAPPER, lower_32_bits(inst->vld_wrap.dma_addr));
	wr(inst, VDEC_CM, MC_PP_WRAPPER, lower_32_bits(inst->pp_wrap.dma_addr));
	rmw(inst, VDEC_MISC, MISC_LAT_BUF_BYPASS, 0, BIT(0));
	vdec_vp8_hw_loop_filter(inst, f, key);
	rmw(inst, VDEC_TOP, VLDTOP_ERR_CONCEAL, GENMASK(30, 29), BIT(29));
	wr(inst, VDEC_MISC, MISC_04, 3);

	inst->ctx->int_cond[MTK_VDEC_CORE] = 0;
	wr(inst, VDEC_HWD, VP8_START, 1);
	wr(inst, VDEC_HWD, VP8_START, 0);
}

static bool vdec_vp8_hw_done(struct mtk_vcodec_dec_ctx *ctx)
{
	return vdec_hw_rd(ctx, VDEC_HWD, VP8_PIC_FINISH) & BIT(0) ||
	       vdec_hw_rd(ctx, VDEC_HWD, VP8_VLD_OK) & BIT(0);
}

/*
 * The bytes the frame occupies from the frame tag to the end of the last DCT
 * partition: @hdr_len, the first partition, the partition sizes, the DCT
 * partitions. Userspace gives the sizes; they must not wrap.
 */
static int vdec_vp8_hw_frame_size(const struct v4l2_ctrl_vp8_frame *f, u32 hdr_len, u32 *size)
{
	unsigned int i;
	u32 end;

	if (check_add_overflow(hdr_len + 3 * (f->num_dct_parts - 1), f->first_part_size, &end))
		return -EINVAL;
	for (i = 0; i < f->num_dct_parts; i++)
		if (check_add_overflow(end, f->dct_part_sizes[i], &end))
			return -EINVAL;
	*size = end;
	return 0;
}

static int vdec_vp8_hw_decode(void *h_vdec, struct mtk_vcodec_mem *bs,
			      struct vdec_fb *unused, bool *res_chg)
{
	struct vdec_vp8_hw_inst *inst = h_vdec;
	struct mtk_vcodec_dec_ctx *ctx = inst->ctx;
	const struct v4l2_ctrl_vp8_frame *f;
	struct mtk_video_dec_buf *src, *dst;
	struct v4l2_ctrl *ctrl;
	struct vdec_fb *fb;
	u32 sa, ea, val, hdr_len, part, end;
	unsigned int i, mb_w, mb_h;
	bool key;
	int ret;

	*res_chg = false;
	if (!bs)
		return 0;

	ctrl = v4l2_ctrl_find(&ctx->ctrl_hdl, V4L2_CID_STATELESS_VP8_FRAME);
	if (!ctrl)
		return -EINVAL;
	f = ctrl->p_cur.p;
	key = f->flags & V4L2_VP8_FRAME_FLAG_KEY_FRAME;
	hdr_len = key ? 10 : 3;
	mb_w = DIV_ROUND_UP(f->width, 16);
	mb_h = DIV_ROUND_UP(f->height, 16);
	if (!f->width || !f->height || f->width > VP8_MAX_W ||
	    mb_w * mb_h * 256 > VP8_MAX_AREA || mb_w * 16 > ctx->picinfo.buf_w ||
	    mb_h * 16 > ctx->picinfo.buf_h) {
		mtk_vdec_err(ctx, "unsupported size %ux%u", f->width, f->height);
		return -EINVAL;
	}
	/* num_dct_parts is 1, 2, 4 or 8 (v4l2-ctrls checks it) */
	if (vdec_vp8_hw_frame_size(f, hdr_len, &end) || end > bs->size) {
		mtk_vdec_err(ctx, "the frame doesn't fit the %zu bytes of data", bs->size);
		return -EINVAL;
	}
	inst->need.pitch = ctx->picinfo.buf_w;
	inst->need.height = mb_h * 16;
	inst->need.ten = false;
	inst->need.mv_size = 0;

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

	sa = lower_32_bits(bs->dma_addr);
	ea = sa + min_t(u32, ALIGN(bs->size + BS_TAIL, 64),
			ALIGN_DOWN(vb2_plane_size(&src->m2m_buf.vb.vb2_buf, 0), 64));

	/* first partition */
	vdec_vp8_hw_reset(inst, VDEC_LD);
	ret = vdec_vp8_hw_init_bs(inst, VDEC_LD, sa, ea, sa);
	if (ret)
		goto err_reset;
	wr(inst, VDEC_HWD, VP8_BOOL_RESET, 1);
	wr(inst, VDEC_HWD, VP8_BOOL_RESET, 0);
	vdec_vp8_hw_reset(inst, VDEC_HWB);
	wr(inst, VDEC_HWB, VLD_VSTART, sa >> 6);
	wr(inst, VDEC_HWB, VLD_VEND, ea >> 6);
	wr(inst, VDEC_MISC, MISC_04, 1);

	/* the uncompressed chunk: frame tag, and for key frames start code and size */
	val = raw_bits(inst, 0, 24);
	val = (val & 0xff) << 16 | (val & 0xff00) | val >> 16;
	if ((val & 1) == key || ((val >> 1) & 7) != f->version ||
	    val >> 5 != f->first_part_size)
		goto mismatch;
	if (key) {
		u32 w, h;

		if (raw_bits(inst, 0, 24) != 0x9d012a)
			goto mismatch;
		w = raw_bits(inst, 0, 16);
		h = raw_bits(inst, 0, 16);
		w = ((w & 0xff) << 8 | w >> 8) & 0x3fff;
		h = ((h & 0xff) << 8 | h >> 8) & 0x3fff;
		if (w != f->width || h != f->height)
			goto mismatch;
	}

	wr(inst, VDEC_TOP, VLDTOP_PIC_MB_SIZE_M1, (mb_w - 1) | (mb_h - 1) << 16);
	wr(inst, VDEC_HWD, VP8_HEADER2, (key ? 0 : BIT(0)) |
	   FIELD_PREP(GENMASK(3, 1), f->version) |
	   FIELD_PREP(GENMASK(26, 8), f->first_part_size + hdr_len));
	if (key) {
		wr(inst, VDEC_HWD, VP8_CTX_SRAM_ADDR, 0);
		vdec_vp8_hw_write_mv_probs(inst, vp8_default_mv_probs);
	}
	rd(inst, VDEC_HWD, VP8_BOOL_INIT(0));

	/* the DCT partitions, read by the second reader */
	part = sa + hdr_len + f->first_part_size + 3 * (f->num_dct_parts - 1);
	for (i = 0; i < f->num_dct_parts; i++) {
		wr(inst, VDEC_HWD, VP8_COEF_ADDR(i), part);
		wr(inst, VDEC_HWD, VP8_COEF_SIZE(i), f->dct_part_sizes[i]);
		part += f->dct_part_sizes[i];
	}

	ret = vdec_vp8_hw_parse_header(inst, f, key);
	if (ret < 0)
		goto err_reset;

	ret = vdec_vp8_hw_init_bs(inst, VDEC_HWB, sa, ea, rd(inst, VDEC_HWD, VP8_COEF_ADDR(0)));
	if (ret)
		goto err_reset;
	wr(inst, VDEC_HWD, VP8_BOOL_RESET, 0x100);
	wr(inst, VDEC_HWD, VP8_BOOL_RESET, 0);
	for (i = 0; i < 3; i++)
		rd(inst, VDEC_HWD, VP8_BOOL_RESET);
	rd(inst, VDEC_HWD, VP8_BOOL_INIT(1));

	vdec_vp8_hw_write_dequant(inst, f);

	/* a map that isn't updated is the previous frame's */
	if (f->segment.flags & V4L2_VP8_SEGMENT_FLAG_ENABLED &&
	    !(f->segment.flags & V4L2_VP8_SEGMENT_FLAG_UPDATE_MAP) && inst->seg_sram_valid)
		vdec_vp8_hw_seg_sram(inst, false);

	vdec_vp8_hw_start(inst, f, key, fb);
	ret = vdec_hw_wait(inst->ctx, vdec_hw_mc_pos, vdec_vp8_hw_done);
	if (ret) {
		dev_err_ratelimited(&ctx->dev->plat_dev->dev,
				    "VP8 decode %s at MB (%u, %u), error %#x\n",
				    ret == -EBADMSG ? "stalled" : "timeout",
				    rd(inst, VDEC_CM, MC_MBX), rd(inst, VDEC_CM, MC_MBY),
				    rd(inst, VDEC_HWD, VP8_ERROR));
		goto err_reset;
	}
	val = rd(inst, VDEC_HWD, VP8_ERROR);
	if (val)
		mtk_vdec_debug(ctx, "VP8 decode errors %#x at %#x", val,
			       rd(inst, VDEC_HWD, VP8_ERROR_XY));

	if (f->segment.flags & V4L2_VP8_SEGMENT_FLAG_ENABLED) {
		vdec_vp8_hw_seg_sram(inst, true);
		inst->seg_sram_valid = true;
	}
	return 0;

mismatch:
	mtk_vdec_err(ctx, "frame data doesn't match the frame control");
	ret = -EINVAL;
err_reset:
	vdec_vp8_hw_reset(inst, VDEC_LD);
	return ret;
}

static int vdec_vp8_hw_get_param(void *h_vdec, enum vdec_get_param_type type, void *out)
{
	struct vdec_vp8_hw_inst *inst = h_vdec;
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
		*(unsigned int *)out = VP8_DPB_SIZE;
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

static void vdec_vp8_hw_free(struct vdec_vp8_hw_inst *inst)
{
	if (inst->segid.va)
		mtk_vcodec_mem_free(inst->ctx, &inst->segid);
	if (inst->vld_wrap.va)
		mtk_vcodec_mem_free(inst->ctx, &inst->vld_wrap);
	if (inst->pp_wrap.va)
		mtk_vcodec_mem_free(inst->ctx, &inst->pp_wrap);
	kfree(inst);
}

static int vdec_vp8_hw_init(struct mtk_vcodec_dec_ctx *ctx)
{
	struct vdec_vp8_hw_inst *inst;
	int ret;

	if (!ctx->dev->reg_base[VDEC_HWD] || !ctx->dev->reg_base[VDEC_HWB])
		return -ENODEV;

	inst = kzalloc_obj(*inst);
	if (!inst)
		return -ENOMEM;
	inst->ctx = ctx;

	ret = vdec_hw_alloc(inst->ctx, &inst->segid, SEGID_SZ);
	ret = ret ?: vdec_hw_alloc(inst->ctx, &inst->vld_wrap, VLD_WRAPPER_SZ);
	ret = ret ?: vdec_hw_alloc(inst->ctx, &inst->pp_wrap, PP_WRAPPER_SZ);
	if (ret) {
		vdec_vp8_hw_free(inst);
		return ret;
	}
	ctx->drv_handle = inst;
	return 0;
}

static void vdec_vp8_hw_deinit(void *h_vdec)
{
	vdec_vp8_hw_free(h_vdec);
}

/* The partition sizes must add up without wrapping (the 10-byte key frame header at most). */
int vdec_vp8_hw_try_ctrl(struct v4l2_ctrl *ctrl)
{
	u32 size;

	return vdec_vp8_hw_frame_size(ctrl->p_new.p_vp8_frame, 10, &size);
}

const struct vdec_common_if vdec_vp8_slice_hw_if = {
	.init		= vdec_vp8_hw_init,
	.decode		= vdec_vp8_hw_decode,
	.get_param	= vdec_vp8_hw_get_param,
	.deinit		= vdec_vp8_hw_deinit,
};
