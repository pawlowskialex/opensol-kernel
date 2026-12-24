// SPDX-License-Identifier: GPL-2.0
/*
 * HEVC stateless decoding without a coprocessor: the kernel programs the
 * single-core decoder of MT6789 directly.
 *
 * As for H.264, the hardware parses slice headers itself and decodes all
 * slices of a picture from one start; it also parses the reference list
 * modifications and the prediction weight tables. The driver reads the first
 * slice segment header through the hardware's bit reader (to position it and
 * to learn what the frame-based controls don't carry), programs the initial
 * reference lists from the decode parameters and the parameter set
 * registers, and starts the picture.
 *
 * Blocks: VLD (bitstream DMA) at the base, VLD_TOP +0x800, MC +0x1000, MV
 * +0x3000, PP +0x4000, MISC +0x5000, HEVC_VLD +0x8000.
 *
 * Constants written without an explanation (to registers named after their
 * offset, error masks, mode bits) are the vendor library's values; what
 * they mean is not known.
 */

#include <linux/bitfield.h>
#include <linux/iopoll.h>
#include <linux/log2.h>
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
#define VLD_IQ_ADDR			0x260
#define VLD_IQ_DATA			0x264

/* VLD_TOP */
#define VLDTOP_PIC_CTB_SIZE_M1		0x68
#define VLDTOP_PIC_CTB_SIZE		0x94

/* MC */
#define MC_PIC_WIDTH			0x208
#define MC_PIC_HEIGHT			0x20c
#define MC_L0_Y(i)			(0x45c + 4 * (i))
#define MC_L1_Y(i)			(0x4dc + 4 * (i))
#define MC_CBCR_OFFSET			0x934
#define MC_AF8				0xaf8
#define MC_L0_C(i)			(0xbe0 + 4 * (i))
#define MC_L1_C(i)			(0xc60 + 4 * (i))

/* MV */
#define MV_L0(i)			(0x00 + 4 * (i))	/* >> 4 */
#define MV_L1(i)			(0x40 + 4 * (i))
#define MV_WR_ADDR			0x20c
#define MV_EC_REF			0x210
#define MV_NO_BACKWARD_PRED		0x320
#define MV_LONG_TERM			0x324
#define MV_LT_BUF_ID(i)			(0x328 + 4 * (i))
#define MV_L0_INFO(i)			(0x338 + 4 * (i))
#define MV_L1_INFO(i)			(0x378 + 4 * (i))

/* PP */
#define PP_ERROR_HANDLE			0x40
#define PP_IQ_SRAM_32BITS		0x504
#define PP_IQ_SL_CTRL			0x630
#define PP_IQ_DC_0			0x634
#define PP_IQ_DC_1			0x638

/* HEVC_VLD */
#define HV_BARL				0x00	/* + 4 * n: peek, then shift n */
#define HV_CTRL				0x84
#define HV_CTRL_EN			BIT(0)
#define HV_CTRL_BIT_POS			GENMASK(10, 8)
#define HV_PIC_TRG			0x90
#define HV_FC_TRG			0x94
#define HV_FC_WEIGHT_PRED		BIT(0)
#define HV_FC_RPL_MOD			BIT(4)
#define HV_UE				0x98
#define HV_SE				0x9c
#define HV_SPS_0			0xa0
#define HV_SPS_1			0xa4
#define HV_SPS_SIZE			0xa8
#define HV_PPS				0xac
#define HV_PPS_QP			0xb0
#define HV_PPS_TILE			0xb4
#define HV_PPS_DBK			0xb8
#define HV_SLICE_0			0xbc
#define HV_SLICE_1			0xc0
#define HV_SLICE_2			0xc4
#define HV_SLICE_STR_LT			0xc8
#define HV_REF_PIC_LIST_MOD		0xcc
#define HV_PIC_BYTES			0xd0
#define HV_ERR_HANDLING			0xd4
#define HV_ERR_TYPE_EN			0xe0
#define HV_ERR_TYPE			0xe4
#define HV_ERR_ACC			0xe8
#define HV_ERR_DET_CTRL			0xf4
#define HV_LCU_POS			0x12c
#define HV_TILE_X(i)			((i) < 16 ? 0x140 + 4 * (i) : 0x1c0)
#define HV_TILE_Y(i)			((i) < 16 ? 0x180 + 4 * (i) : 0x1d0)
#define HV_2AC				0x2ac

/* NAL unit types */
#define HEVC_NAL_BLA_W_LP		16
#define HEVC_NAL_IDR_W_RADL		19
#define HEVC_NAL_IDR_N_LP		20
#define HEVC_NAL_RSV_IRAP_23		23

enum hevc_slice_type { HEVC_SLICE_B, HEVC_SLICE_P, HEVC_SLICE_I };

#define BS_TAIL				0x200
#define BS_TERMINATOR			5
#define MAX_START_CODE_SCAN		65536
#define HEVC_MAX_HW_ID			31
#define HEVC_MAX_W			4096
#define HEVC_MAX_AREA			(4096 * 2304)

/* what the first slice segment header gives beyond the controls */
struct vdec_hevc_hw_slice {
	u8 nal_type;
	u8 slice_type;
	bool sao_luma;
	bool sao_chroma;
	bool cabac_init;
	bool tmvp;
	bool collocated_from_l0;
	bool mvd_l1_zero;
	bool lf_across_slices;
	bool deblocking_disabled;
	u8 num_ref_idx[2];
	u8 collocated_ref_idx;
	u8 max_num_merge_cand;
	s8 qp_delta;
	s8 cb_qp_offset;
	s8 cr_qp_offset;
	s8 beta_offset_div2;
	s8 tc_offset_div2;
	u8 rps_inter_delta_pocs;
	u8 rps_num_pics;
	u8 num_lt_sps;
	u8 num_lt_pics;
};

struct vdec_hevc_hw_ref {
	dma_addr_t y;
	dma_addr_t c;
	dma_addr_t mv;
	u8 id;
	s32 poc;
	bool long_term;
};

/**
 * struct vdec_hevc_hw_inst - instance of the firmware-less HEVC decoder
 * @ctx: v4l2 context
 * @mv_buf: collocated motion vectors, one buffer per CAPTURE buffer index
 * @need: what the picture being decoded needs of its buffers and references
 * @sps: SPS of the picture being decoded
 * @pps: PPS of the picture being decoded
 * @dec: decode parameters of the picture being decoded
 * @ctb_log2: CtbLog2SizeY
 * @wctb: PicWidthInCtbsY
 * @hctb: PicHeightInCtbsY
 * @set: the current reference picture set, StCurrBefore, StCurrAfter, LtCurr
 */
struct vdec_hevc_hw_inst {
	struct mtk_vcodec_dec_ctx *ctx;
	struct mtk_vcodec_mem mv_buf[HEVC_MAX_HW_ID];
	struct vdec_hw_need need;
	const struct v4l2_ctrl_hevc_sps *sps;
	const struct v4l2_ctrl_hevc_pps *pps;
	const struct v4l2_ctrl_hevc_decode_params *dec;
	unsigned int ctb_log2;
	unsigned int wctb;
	unsigned int hctb;
	struct vdec_hevc_hw_ref set[V4L2_HEVC_DPB_ENTRIES_NUM_MAX];
};

static void __iomem *reg(struct vdec_hevc_hw_inst *inst, int blk)
{
	return vdec_hw_reg(inst->ctx, blk);
}

static u32 rd(struct vdec_hevc_hw_inst *inst, int blk, u32 off)
{
	return vdec_hw_rd(inst->ctx, blk, off);
}

static void wr(struct vdec_hevc_hw_inst *inst, int blk, u32 off, u32 val)
{
	vdec_hw_wr(inst->ctx, blk, off, val);
}

static void rmw(struct vdec_hevc_hw_inst *inst, int blk, u32 off, u32 clr, u32 set)
{
	vdec_hw_rmw(inst->ctx, blk, off, clr, set);
}

/* ------------------------------------------------------------ bit reader */

static u32 bits(struct vdec_hevc_hw_inst *inst, unsigned int n)
{
	u32 val;

	if (!n)
		return 0;
	val = rd(inst, VDEC_HEVC, HV_BARL) >> (32 - n);
	rd(inst, VDEC_HEVC, HV_BARL + 4 * n);
	return val;
}

static void skip(struct vdec_hevc_hw_inst *inst, unsigned int n)
{
	while (n >= 32) {
		rd(inst, VDEC_HEVC, HV_BARL + 0x80);
		n -= 32;
	}
	bits(inst, n);
}

static u32 ue(struct vdec_hevc_hw_inst *inst)
{
	return rd(inst, VDEC_HEVC, HV_UE);
}

static s32 se(struct vdec_hevc_hw_inst *inst)
{
	return (s32)rd(inst, VDEC_HEVC, HV_SE);
}

/* Ceil(Log2(n)), 0 for n <= 1 */
static unsigned int clog2(unsigned int n)
{
	return n > 1 ? order_base_2(n) : 0;
}

/* ------------------------------------------------------------ hardware setup */

/* the vendor library's sub-block power-down and clock values for HEVC */
static const struct vdec_hw_power vdec_hevc_hw_power = {
	.pdn = { 0xfeff, 0x77e30180, 0xfffdfa60 },
	.clk_sel = 2,
};

static void vdec_hevc_hw_reset(struct vdec_hevc_hw_inst *inst)
{
	vdec_hw_reset(inst->ctx, &vdec_hevc_hw_power, VDEC_LD);
	wr(inst, VDEC_MISC, MISC_04, 0x100);
	wr(inst, VDEC_HEVC, HV_CTRL, HV_CTRL_EN);
}

/*
 * Move the reader past the NAL header of the first slice segment of the
 * picture (first_slice_segment_in_pic_flag = 1); return its NAL unit type.
 */
static int vdec_hevc_hw_find_slice(struct vdec_hevc_hw_inst *inst)
{
	unsigned int n;
	u32 hdr;

	for (n = 0; n < MAX_START_CODE_SCAN; n++) {
		if (rd(inst, VDEC_HEVC, HV_BARL) >> 8 == 1) {
			bits(inst, 24);
			hdr = bits(inst, 16);
			if ((hdr >> 9 & 0x3f) <= 31 && rd(inst, VDEC_HEVC, HV_BARL) >> 31)
				return hdr >> 9 & 0x3f;
			continue;
		}
		bits(inst, 8);
	}
	return -EINVAL;
}

/* ------------------------------------------------------------ parameter sets */

static void vdec_hevc_hw_write_param_sets(struct vdec_hevc_hw_inst *inst)
{
	const struct v4l2_ctrl_hevc_sps *sps = inst->sps;
	const struct v4l2_ctrl_hevc_pps *pps = inst->pps;
	unsigned int min_cb = sps->log2_min_luma_coding_block_size_minus3 + 3;
	unsigned int min_tb = sps->log2_min_luma_transform_block_size_minus2 + 2;
	u32 w = sps->pic_width_in_luma_samples, h = sps->pic_height_in_luma_samples;
	u32 val, edges[2][17];
	unsigned int i, pos;

	wr(inst, VDEC_TOP, VLDTOP_PIC_CTB_SIZE_M1, (inst->hctb - 1) << 16 | (inst->wctb - 1));
	wr(inst, VDEC_TOP, VLDTOP_PIC_PIX_SIZE, h << 16 | w);
	wr(inst, VDEC_TOP, VLDTOP_PIC_CTB_SIZE, inst->hctb << 16 | inst->wctb);
	wr(inst, VDEC_TOP, VLDTOP_BIT_DEPTH,
	   sps->bit_depth_chroma_minus8 << 4 | sps->bit_depth_luma_minus8);

	val = FIELD_PREP(GENMASK(1, 0), sps->chroma_format_idc) |
	      FIELD_PREP(GENMASK(11, 8), sps->pcm_sample_bit_depth_luma_minus1) |
	      FIELD_PREP(GENMASK(15, 12), sps->pcm_sample_bit_depth_chroma_minus1) |
	      FIELD_PREP(GENMASK(21, 16), sps->num_long_term_ref_pics_sps) |
	      FIELD_PREP(GENMASK(30, 24), sps->num_short_term_ref_pic_sets);
	if (sps->flags & V4L2_HEVC_SPS_FLAG_PCM_ENABLED)
		val |= BIT(2);
	if (pps->flags & V4L2_HEVC_PPS_FLAG_LISTS_MODIFICATION_PRESENT)
		val |= BIT(3);
	if (sps->flags & V4L2_HEVC_SPS_FLAG_AMP_ENABLED)
		val |= BIT(4);
	if (sps->flags & V4L2_HEVC_SPS_FLAG_SAMPLE_ADAPTIVE_OFFSET)
		val |= BIT(5);
	if (sps->flags & V4L2_HEVC_SPS_FLAG_PCM_LOOP_FILTER_DISABLED)
		val |= BIT(6);
	if (sps->flags & V4L2_HEVC_SPS_FLAG_SPS_TEMPORAL_MVP_ENABLED)
		val |= BIT(7);
	if (sps->flags & V4L2_HEVC_SPS_FLAG_LONG_TERM_REF_PICS_PRESENT)
		val |= BIT(22);
	wr(inst, VDEC_HEVC, HV_SPS_0, val);

	val = FIELD_PREP(GENMASK(4, 0), sps->log2_max_pic_order_cnt_lsb_minus4 + 4) |
	      FIELD_PREP(GENMASK(10, 8), max(1U, clog2(sps->num_short_term_ref_pic_sets))) |
	      FIELD_PREP(GENMASK(14, 12), max(1U, clog2(sps->num_long_term_ref_pics_sps)));
	if (sps->flags & V4L2_HEVC_SPS_FLAG_STRONG_INTRA_SMOOTHING_ENABLED)
		val |= BIT(16);
	wr(inst, VDEC_HEVC, HV_SPS_1, val);

	val = FIELD_PREP(GENMASK(2, 0), min_cb) |
	      FIELD_PREP(GENMASK(6, 4), inst->ctb_log2) |
	      FIELD_PREP(GENMASK(10, 8), min_tb) |
	      FIELD_PREP(GENMASK(14, 12),
			 min_tb + sps->log2_diff_max_min_luma_transform_block_size) |
	      FIELD_PREP(GENMASK(18, 16), sps->log2_min_pcm_luma_coding_block_size_minus3 + 3) |
	      FIELD_PREP(GENMASK(22, 20), sps->log2_min_pcm_luma_coding_block_size_minus3 + 3 +
			 sps->log2_diff_max_min_pcm_luma_coding_block_size) |
	      FIELD_PREP(GENMASK(26, 24), sps->max_transform_hierarchy_depth_inter) |
	      FIELD_PREP(GENMASK(30, 28), sps->max_transform_hierarchy_depth_intra);
	wr(inst, VDEC_HEVC, HV_SPS_SIZE, val);

	val = FIELD_PREP(GENMASK(19, 16), pps->num_ref_idx_l0_default_active_minus1) |
	      FIELD_PREP(GENMASK(23, 20), pps->num_ref_idx_l1_default_active_minus1) |
	      FIELD_PREP(GENMASK(26, 24), pps->log2_parallel_merge_level_minus2 + 2) |
	      FIELD_PREP(GENMASK(30, 28), pps->num_extra_slice_header_bits);
	if (pps->flags & V4L2_HEVC_PPS_FLAG_SIGN_DATA_HIDING_ENABLED)
		val |= BIT(0);
	if (pps->flags & V4L2_HEVC_PPS_FLAG_CABAC_INIT_PRESENT)
		val |= BIT(1);
	if (pps->flags & V4L2_HEVC_PPS_FLAG_CONSTRAINED_INTRA_PRED)
		val |= BIT(2);
	if (pps->flags & V4L2_HEVC_PPS_FLAG_TRANSFORM_SKIP_ENABLED)
		val |= BIT(3);
	if (pps->flags & V4L2_HEVC_PPS_FLAG_WEIGHTED_PRED)
		val |= BIT(4);
	if (pps->flags & V4L2_HEVC_PPS_FLAG_WEIGHTED_BIPRED)
		val |= BIT(5);
	if (pps->flags & V4L2_HEVC_PPS_FLAG_OUTPUT_FLAG_PRESENT)
		val |= BIT(6);
	if (pps->flags & V4L2_HEVC_PPS_FLAG_TRANSQUANT_BYPASS_ENABLED)
		val |= BIT(7);
	if (pps->flags & V4L2_HEVC_PPS_FLAG_DEPENDENT_SLICE_SEGMENT_ENABLED)
		val |= BIT(8);
	if (pps->flags & V4L2_HEVC_PPS_FLAG_ENTROPY_CODING_SYNC_ENABLED)
		val |= BIT(9);
	if (pps->flags & V4L2_HEVC_PPS_FLAG_SLICE_SEGMENT_HEADER_EXTENSION_PRESENT)
		val |= BIT(11);
	wr(inst, VDEC_HEVC, HV_PPS, val);

	val = FIELD_PREP(GENMASK(6, 4), inst->ctb_log2 - pps->diff_cu_qp_delta_depth) |
	      FIELD_PREP(GENMASK(14, 8), 26 + pps->init_qp_minus26) |
	      FIELD_PREP(GENMASK(20, 16), pps->pps_cb_qp_offset) |
	      FIELD_PREP(GENMASK(28, 24), pps->pps_cr_qp_offset);
	if (pps->flags & V4L2_HEVC_PPS_FLAG_CU_QP_DELTA_ENABLED)
		val |= BIT(0);
	if (pps->flags & V4L2_HEVC_PPS_FLAG_PPS_SLICE_CHROMA_QP_OFFSETS_PRESENT)
		val |= BIT(1);
	wr(inst, VDEC_HEVC, HV_PPS_QP, val);

	val = 0;
	if (pps->flags & V4L2_HEVC_PPS_FLAG_TILES_ENABLED)
		val = BIT(0) | FIELD_PREP(GENMASK(12, 8), pps->num_tile_columns_minus1) |
		      FIELD_PREP(GENMASK(20, 16), pps->num_tile_rows_minus1);
	if (pps->flags & V4L2_HEVC_PPS_FLAG_LOOP_FILTER_ACROSS_TILES_ENABLED)
		val |= BIT(24);
	wr(inst, VDEC_HEVC, HV_PPS_TILE, val);

	val = FIELD_PREP(GENMASK(8, 4), pps->pps_beta_offset_div2) |
	      FIELD_PREP(GENMASK(13, 9), pps->pps_tc_offset_div2);
	if (pps->flags & V4L2_HEVC_PPS_FLAG_PPS_LOOP_FILTER_ACROSS_SLICES_ENABLED)
		val |= BIT(0);
	if (pps->flags & V4L2_HEVC_PPS_FLAG_DEBLOCKING_FILTER_CONTROL_PRESENT)
		val |= BIT(1);
	if (pps->flags & V4L2_HEVC_PPS_FLAG_DEBLOCKING_FILTER_OVERRIDE_ENABLED)
		val |= BIT(2);
	if (pps->flags & V4L2_HEVC_PPS_FLAG_PPS_DISABLE_DEBLOCKING_FILTER)
		val |= BIT(3);
	wr(inst, VDEC_HEVC, HV_PPS_DBK, val);

	/* tiles: bitmaps of the last CTB column / row of each tile (6.5.1) */
	memset(edges, 0, sizeof(edges));
	for (i = 0; i < 2; i++) {
		unsigned int n = 1 + (i ? pps->num_tile_rows_minus1 : pps->num_tile_columns_minus1);
		unsigned int ctbs = i ? inst->hctb : inst->wctb, t, end = 0;

		if (!(pps->flags & V4L2_HEVC_PPS_FLAG_TILES_ENABLED))
			n = 1;
		for (t = 0; t < n; t++) {
			if (t == n - 1)
				end = ctbs;
			else if (pps->flags & V4L2_HEVC_PPS_FLAG_UNIFORM_SPACING)
				end = (t + 1) * ctbs / n;
			else
				end += 1 + (i ? pps->row_height_minus1[t] :
						pps->column_width_minus1[t]);
			pos = min(end, ctbs) - 1;
			if (pos < 17 * 32)
				edges[i][pos / 32] |= BIT(pos % 32);
		}
	}
	for (i = 0; i < 17; i++) {
		wr(inst, VDEC_HEVC, HV_TILE_X(i), edges[0][i]);
		wr(inst, VDEC_HEVC, HV_TILE_Y(i), edges[1][i]);
	}
}

/* 7.3.4: the scaling lists, one column per word, raster-order matrices */
static void vdec_hevc_hw_write_scaling_lists(struct vdec_hevc_hw_inst *inst)
{
	const struct v4l2_ctrl_hevc_scaling_matrix *m;
	struct v4l2_ctrl *ctrl;
	unsigned int i, k, idx = 0;

	if (!(inst->sps->flags & V4L2_HEVC_SPS_FLAG_SCALING_LIST_ENABLED)) {
		wr(inst, VDEC_PP, PP_IQ_SL_CTRL, 0);
		return;
	}
	ctrl = v4l2_ctrl_find(&inst->ctx->ctrl_hdl, V4L2_CID_STATELESS_HEVC_SCALING_MATRIX);
	if (!ctrl)
		return;
	m = ctrl->p_cur.p;

	wr(inst, VDEC_PP, PP_IQ_SL_CTRL, 1);
	wr(inst, VDEC_PP, PP_IQ_DC_0, m->scaling_list_dc_coef_16x16[0] |
	   m->scaling_list_dc_coef_16x16[1] << 8 | m->scaling_list_dc_coef_16x16[2] << 16 |
	   m->scaling_list_dc_coef_16x16[3] << 24);
	wr(inst, VDEC_PP, PP_IQ_DC_1, m->scaling_list_dc_coef_16x16[4] |
	   m->scaling_list_dc_coef_16x16[5] << 8 | m->scaling_list_dc_coef_32x32[0] << 16 |
	   m->scaling_list_dc_coef_32x32[1] << 24);
	wr(inst, VDEC_PP, PP_IQ_SRAM_32BITS, 1);
	for (i = 0; i < 6; i++) {
		const u8 *s = m->scaling_list_4x4[i];

		for (k = 0; k < 4; k++, idx++) {
			wr(inst, VDEC_LD, VLD_IQ_ADDR, idx);
			wr(inst, VDEC_LD, VLD_IQ_DATA, s[k] | s[4 + k] << 8 | s[8 + k] << 16 |
			   s[12 + k] << 24);
		}
	}
	for (i = 0; i < 14; i++) {
		const u8 *s = i < 6 ? m->scaling_list_8x8[i] :
			      i < 12 ? m->scaling_list_16x16[i - 6] : m->scaling_list_32x32[i - 12];

		for (k = 0; k < 8; k++) {
			wr(inst, VDEC_LD, VLD_IQ_ADDR, idx++);
			wr(inst, VDEC_LD, VLD_IQ_DATA, s[k] | s[8 + k] << 8 | s[16 + k] << 16 |
			   s[24 + k] << 24);
			wr(inst, VDEC_LD, VLD_IQ_ADDR, idx++);
			wr(inst, VDEC_LD, VLD_IQ_DATA, s[32 + k] | s[40 + k] << 8 |
			   s[48 + k] << 16 | s[56 + k] << 24);
		}
	}
	wr(inst, VDEC_PP, PP_IQ_SRAM_32BITS, 0);
}

/* ------------------------------------------------------------ slice header */

static int vdec_hevc_hw_wait_cmd(struct vdec_hevc_hw_inst *inst, u32 bit)
{
	u32 val;

	wr(inst, VDEC_HEVC, HV_FC_TRG, bit);
	return readl_poll_timeout_atomic(reg(inst, VDEC_HEVC) + HV_FC_TRG, val, !(val & bit),
					 1, 10000);
}

/* 7.3.7: st_ref_pic_set(num_short_term_ref_pic_sets) in a slice header */
static void vdec_hevc_hw_skip_rps(struct vdec_hevc_hw_inst *inst, struct vdec_hevc_hw_slice *sh)
{
	unsigned int i, n;

	if (inst->sps->num_short_term_ref_pic_sets && bits(inst, 1)) {
		/* inter_ref_pic_set_prediction_flag */
		ue(inst);	/* delta_idx_minus1 */
		bits(inst, 1);	/* delta_rps_sign */
		ue(inst);	/* abs_delta_rps_minus1 */
		sh->rps_inter_delta_pocs = inst->dec->num_delta_pocs_of_ref_rps_idx;
		for (i = 0, n = 0; i <= sh->rps_inter_delta_pocs; i++) {
			if (bits(inst, 1) || bits(inst, 1))	/* used_by_curr_pic, use_delta */
				n++;
		}
		sh->rps_num_pics = n;
		return;
	}
	n = ue(inst);		/* num_negative_pics */
	n += ue(inst);		/* num_positive_pics */
	sh->rps_num_pics = n;
	for (i = 0; i < n && i < 32; i++) {
		ue(inst);	/* delta_poc_sX_minus1 */
		bits(inst, 1);	/* used_by_curr_pic_sX_flag */
	}
}

/* NumPicTotalCurr, at most as many as the reference lists hold */
static unsigned int vdec_hevc_hw_num_pic_total_curr(struct vdec_hevc_hw_inst *inst)
{
	return min_t(unsigned int, inst->dec->num_poc_st_curr_before +
		     inst->dec->num_poc_st_curr_after + inst->dec->num_poc_lt_curr,
		     V4L2_HEVC_DPB_ENTRIES_NUM_MAX);
}

/*
 * Read the first slice segment header through the hardware bit reader
 * (7.3.6.1), letting the hardware parse ref_pic_lists_modification() and
 * pred_weight_table(), up to the start of the slice data.
 */
static int vdec_hevc_hw_parse_slice(struct vdec_hevc_hw_inst *inst, int nal_type,
				    struct vdec_hevc_hw_slice *sh)
{
	const struct v4l2_ctrl_hevc_sps *sps = inst->sps;
	const struct v4l2_ctrl_hevc_pps *pps = inst->pps;
	bool idr = nal_type == HEVC_NAL_IDR_W_RADL || nal_type == HEVC_NAL_IDR_N_LP;
	unsigned int i, n, total_curr = vdec_hevc_hw_num_pic_total_curr(inst);
	u32 val;
	int ret;

	memset(sh, 0, sizeof(*sh));
	sh->nal_type = nal_type;
	bits(inst, 1);		/* first_slice_segment_in_pic_flag */
	if (nal_type >= HEVC_NAL_BLA_W_LP && nal_type <= HEVC_NAL_RSV_IRAP_23)
		bits(inst, 1);	/* no_output_of_prior_pics_flag */
	if (ue(inst) != pps->pic_parameter_set_id)
		mtk_vdec_debug(inst->ctx, "slice refers to another PPS");
	bits(inst, pps->num_extra_slice_header_bits);
	sh->slice_type = ue(inst);
	if (sh->slice_type > HEVC_SLICE_I)
		return -EINVAL;
	if (pps->flags & V4L2_HEVC_PPS_FLAG_OUTPUT_FLAG_PRESENT)
		bits(inst, 1);	/* pic_output_flag */
	/* separate_colour_plane_flag is rejected */

	wr(inst, VDEC_HEVC, HV_SLICE_0,
	   FIELD_PREP(GENMASK(24, 20), clog2(inst->wctb * inst->hctb)) |
	   FIELD_PREP(GENMASK(29, 28), sh->slice_type) | (idr ? BIT(31) : 0));

	if (!idr) {
		bits(inst, sps->log2_max_pic_order_cnt_lsb_minus4 + 4);
		if (!bits(inst, 1))	/* short_term_ref_pic_set_sps_flag */
			vdec_hevc_hw_skip_rps(inst, sh);
		else
			bits(inst, clog2(sps->num_short_term_ref_pic_sets));
		if (sps->flags & V4L2_HEVC_SPS_FLAG_LONG_TERM_REF_PICS_PRESENT) {
			if (sps->num_long_term_ref_pics_sps)
				sh->num_lt_sps = ue(inst);
			sh->num_lt_pics = ue(inst);
			n = sh->num_lt_sps + sh->num_lt_pics;
			for (i = 0; i < n && i < 32; i++) {
				if (i < sh->num_lt_sps) {
					bits(inst, clog2(sps->num_long_term_ref_pics_sps));
				} else {
					bits(inst, sps->log2_max_pic_order_cnt_lsb_minus4 + 4);
					bits(inst, 1);	/* used_by_curr_pic_lt_flag */
				}
				if (bits(inst, 1))	/* delta_poc_msb_present_flag */
					ue(inst);
			}
		}
		if (sps->flags & V4L2_HEVC_SPS_FLAG_SPS_TEMPORAL_MVP_ENABLED)
			sh->tmvp = bits(inst, 1);
	}
	if (sps->flags & V4L2_HEVC_SPS_FLAG_SAMPLE_ADAPTIVE_OFFSET) {
		sh->sao_luma = bits(inst, 1);
		if (sps->chroma_format_idc)
			sh->sao_chroma = bits(inst, 1);
	}

	sh->collocated_from_l0 = true;
	if (sh->slice_type != HEVC_SLICE_I) {
		bool b = sh->slice_type == HEVC_SLICE_B;

		sh->num_ref_idx[0] = pps->num_ref_idx_l0_default_active_minus1 + 1;
		sh->num_ref_idx[1] = b ? pps->num_ref_idx_l1_default_active_minus1 + 1 : 0;
		if (bits(inst, 1)) {	/* num_ref_idx_active_override_flag */
			sh->num_ref_idx[0] = ue(inst) + 1;
			if (b)
				sh->num_ref_idx[1] = ue(inst) + 1;
		}
		if (sh->num_ref_idx[0] > 15 || sh->num_ref_idx[1] > 15)
			return -EINVAL;
		rmw(inst, VDEC_HEVC, HV_SLICE_2, GENMASK(7, 0),
		    (sh->num_ref_idx[0] - 1) | ((sh->num_ref_idx[1] - 1) & 0xf) << 4);
		val = total_curr | (total_curr > 1 ? clog2(total_curr) : 0) << 4;
		wr(inst, VDEC_HEVC, HV_REF_PIC_LIST_MOD, val);
		if (pps->flags & V4L2_HEVC_PPS_FLAG_LISTS_MODIFICATION_PRESENT && total_curr > 1) {
			ret = vdec_hevc_hw_wait_cmd(inst, HV_FC_RPL_MOD);
			if (ret) {
				mtk_vdec_err(inst->ctx, "reference list modification timeout");
				return ret;
			}
		}
		if (b)
			sh->mvd_l1_zero = bits(inst, 1);
		if (pps->flags & V4L2_HEVC_PPS_FLAG_CABAC_INIT_PRESENT)
			sh->cabac_init = bits(inst, 1);
		if (sh->tmvp) {
			if (b)
				sh->collocated_from_l0 = bits(inst, 1);
			if (sh->num_ref_idx[sh->collocated_from_l0 ? 0 : 1] > 1)
				sh->collocated_ref_idx = ue(inst);
		}
		if ((pps->flags & V4L2_HEVC_PPS_FLAG_WEIGHTED_PRED && !b) ||
		    (pps->flags & V4L2_HEVC_PPS_FLAG_WEIGHTED_BIPRED && b)) {
			ret = vdec_hevc_hw_wait_cmd(inst, HV_FC_WEIGHT_PRED);
			if (ret) {
				mtk_vdec_err(inst->ctx, "prediction weight table timeout");
				return ret;
			}
		}
		sh->max_num_merge_cand = 5 - ue(inst);
	}
	sh->qp_delta = se(inst);
	if (pps->flags & V4L2_HEVC_PPS_FLAG_PPS_SLICE_CHROMA_QP_OFFSETS_PRESENT) {
		sh->cb_qp_offset = se(inst);
		sh->cr_qp_offset = se(inst);
	}
	sh->deblocking_disabled = pps->flags & V4L2_HEVC_PPS_FLAG_PPS_DISABLE_DEBLOCKING_FILTER;
	sh->beta_offset_div2 = pps->pps_beta_offset_div2;
	sh->tc_offset_div2 = pps->pps_tc_offset_div2;
	if (pps->flags & V4L2_HEVC_PPS_FLAG_DEBLOCKING_FILTER_OVERRIDE_ENABLED &&
	    bits(inst, 1)) {	/* deblocking_filter_override_flag */
		sh->deblocking_disabled = bits(inst, 1);
		if (!sh->deblocking_disabled) {
			sh->beta_offset_div2 = se(inst);
			sh->tc_offset_div2 = se(inst);
		}
	}
	sh->lf_across_slices =
		pps->flags & V4L2_HEVC_PPS_FLAG_PPS_LOOP_FILTER_ACROSS_SLICES_ENABLED;
	if (sh->lf_across_slices &&
	    (sh->sao_luma || sh->sao_chroma || !sh->deblocking_disabled))
		sh->lf_across_slices = bits(inst, 1);
	if (pps->flags & (V4L2_HEVC_PPS_FLAG_TILES_ENABLED |
			  V4L2_HEVC_PPS_FLAG_ENTROPY_CODING_SYNC_ENABLED)) {
		n = ue(inst);	/* num_entry_point_offsets */
		if (n) {
			unsigned int len = ue(inst) + 1;

			if (n > 4400 || len > 32)
				return -EINVAL;
			for (i = 0; i < n; i++)
				skip(inst, len);
		}
	}
	if (pps->flags & V4L2_HEVC_PPS_FLAG_SLICE_SEGMENT_HEADER_EXTENSION_PRESENT) {
		n = ue(inst);
		for (i = 0; i < n; i++)
			bits(inst, 8);
	}
	/* byte_alignment() */
	n = FIELD_GET(HV_CTRL_BIT_POS, rd(inst, VDEC_HEVC, HV_CTRL));
	bits(inst, n ? 8 - n : 8);
	return 0;
}

static void vdec_hevc_hw_write_slice(struct vdec_hevc_hw_inst *inst,
				     const struct vdec_hevc_hw_slice *sh)
{
	const struct v4l2_ctrl_hevc_pps *pps = inst->pps;
	bool sao = inst->sps->flags & V4L2_HEVC_SPS_FLAG_SAMPLE_ADAPTIVE_OFFSET;
	unsigned int total_curr = vdec_hevc_hw_num_pic_total_curr(inst);
	u32 val;

	val = FIELD_PREP(GENMASK(14, 8), 26 + pps->init_qp_minus26 + sh->qp_delta) |
	      FIELD_PREP(GENMASK(20, 16), pps->pps_cb_qp_offset + sh->cb_qp_offset) |
	      FIELD_PREP(GENMASK(28, 24), pps->pps_cr_qp_offset + sh->cr_qp_offset);
	if (sao && sh->sao_luma)
		val |= BIT(5);
	if (sao && sh->sao_chroma)
		val |= BIT(6);
	if (sh->cabac_init)
		val |= BIT(7);
	wr(inst, VDEC_HEVC, HV_SLICE_1, val);

	val = FIELD_PREP(GENMASK(3, 0), sh->num_ref_idx[0] - 1) |
	      FIELD_PREP(GENMASK(7, 4), sh->num_ref_idx[1] - 1) |
	      FIELD_PREP(GENMASK(11, 8), sh->collocated_ref_idx) |
	      FIELD_PREP(GENMASK(14, 12), sh->max_num_merge_cand) |
	      FIELD_PREP(GENMASK(20, 16), sh->beta_offset_div2) |
	      FIELD_PREP(GENMASK(25, 21), sh->tc_offset_div2);
	if (sh->tmvp)
		val |= BIT(26);
	if (sh->collocated_from_l0)
		val |= BIT(27);
	if (sh->mvd_l1_zero)
		val |= BIT(28);
	if (sh->lf_across_slices)
		val |= BIT(29);
	if (sh->deblocking_disabled)
		val |= BIT(30);
	wr(inst, VDEC_HEVC, HV_SLICE_2, val);

	wr(inst, VDEC_HEVC, HV_SLICE_STR_LT,
	   FIELD_PREP(GENMASK(4, 0), sh->rps_inter_delta_pocs) |
	   FIELD_PREP(GENMASK(13, 8), sh->rps_num_pics) |
	   FIELD_PREP(GENMASK(20, 16), sh->num_lt_sps + sh->num_lt_pics) |
	   FIELD_PREP(GENMASK(28, 24), sh->num_lt_sps));
	wr(inst, VDEC_HEVC, HV_REF_PIC_LIST_MOD,
	   total_curr | (total_curr > 1 ? clog2(total_curr) : 0) << 4);
	wr(inst, VDEC_HEVC, HV_ERR_DET_CTRL, 0xffff0000 | sh->nal_type << 8 | 0x15);
}

/* ------------------------------------------------------------ references */

/*
 * Resolve DPB entry @dpb_idx to its CAPTURE buffer. A reference that isn't
 * there or is too small for the picture is replaced by @cur, so that the
 * hardware never reads past a buffer.
 */
static void vdec_hevc_hw_ref(struct vdec_hevc_hw_inst *inst, unsigned int dpb_idx,
			     const struct vdec_hevc_hw_ref *cur, struct vdec_hevc_hw_ref *out)
{
	const struct v4l2_hevc_dpb_entry *e = NULL;
	struct vb2_buffer *vb = NULL;

	if (dpb_idx < inst->dec->num_active_dpb_entries) {
		e = &inst->dec->dpb[dpb_idx];
		vb = vdec_hw_find_cap(inst->ctx, e->timestamp);
	}
	if (!vb || vb->index >= HEVC_MAX_HW_ID ||
	    !vdec_hw_buf_fits(vb, &inst->need, &inst->mv_buf[vb->index])) {
		mtk_vdec_debug(inst->ctx, "missing reference %u", dpb_idx);
		*out = *cur;
		return;
	}
	out->y = vb2_dma_contig_plane_dma_addr(vb, 0);
	out->c = vb2_dma_contig_plane_dma_addr(vb, 1);
	out->mv = inst->mv_buf[vb->index].dma_addr;
	out->id = vb->index;
	out->poc = e->pic_order_cnt_val;
	out->long_term = e->flags & V4L2_HEVC_DPB_ENTRY_LONG_TERM_REFERENCE;
}

static u32 ref_info(const struct vdec_hevc_hw_ref *r, s32 cur_poc)
{
	return ((r->id + 1) & 0x1f) << 8 | (u8)clamp(cur_poc - r->poc, -128, 127);
}

/* 8.3.4: RefPicListTemp0/1, 16 entries each, and what goes with them */
static void vdec_hevc_hw_write_refs(struct vdec_hevc_hw_inst *inst,
				    const struct vdec_hevc_hw_ref *cur)
{
	const struct v4l2_ctrl_hevc_decode_params *dec = inst->dec;
	struct vdec_hevc_hw_ref *set = inst->set;
	unsigned int n = 0, nb = 0, na = 0, i, lt_ids = 0, best = 0;
	bool backward = false;
	u32 lt_bits = 0, lt_words[4] = {};

	for (i = 0; i < dec->num_poc_st_curr_before && n < V4L2_HEVC_DPB_ENTRIES_NUM_MAX; i++)
		vdec_hevc_hw_ref(inst, dec->poc_st_curr_before[i], cur, &set[n++]);
	nb = n;
	for (i = 0; i < dec->num_poc_st_curr_after && n < V4L2_HEVC_DPB_ENTRIES_NUM_MAX; i++)
		vdec_hevc_hw_ref(inst, dec->poc_st_curr_after[i], cur, &set[n++]);
	na = n - nb;
	for (i = 0; i < dec->num_poc_lt_curr && n < V4L2_HEVC_DPB_ENTRIES_NUM_MAX; i++)
		vdec_hevc_hw_ref(inst, dec->poc_lt_curr[i], cur, &set[n++]);

	/* unused entries point at mapped memory: a reference, or this picture */
	for (i = 0; i < 16; i++) {
		const struct vdec_hevc_hw_ref *r = n ? &set[0] : cur;

		wr(inst, VDEC_CM, MC_L0_Y(i), lower_32_bits(r->y));
		wr(inst, VDEC_CM, MC_L1_Y(i), lower_32_bits(r->y));
		wr(inst, VDEC_CM, MC_L0_C(i), lower_32_bits(r->c));
		wr(inst, VDEC_CM, MC_L1_C(i), lower_32_bits(r->c));
		wr(inst, VDEC_AV, MV_L0(i), lower_32_bits(r->mv) >> 4);
		wr(inst, VDEC_AV, MV_L1(i), lower_32_bits(r->mv) >> 4);
	}

	for (i = 0; i < n; i++) {
		if (abs(dec->pic_order_cnt_val - set[i].poc) <
		    abs(dec->pic_order_cnt_val - set[best].poc))
			best = i;
		if (set[i].poc > dec->pic_order_cnt_val)
			backward = true;
	}
	wr(inst, VDEC_AV, MV_EC_REF, best << 4);
	wr(inst, VDEC_AV, MV_NO_BACKWARD_PRED, !backward);

	for (i = 0; i < V4L2_HEVC_DPB_ENTRIES_NUM_MAX && i < dec->num_active_dpb_entries; i++) {
		struct vdec_hevc_hw_ref r;

		if (!(dec->dpb[i].flags & V4L2_HEVC_DPB_ENTRY_LONG_TERM_REFERENCE) || lt_ids >= 16)
			continue;
		vdec_hevc_hw_ref(inst, i, cur, &r);
		lt_words[lt_ids / 4] |= ((r.id + 1) & 0x1f) << (8 * (lt_ids % 4));
		lt_ids++;
	}
	for (i = 0; i < 4; i++)
		wr(inst, VDEC_AV, MV_LT_BUF_ID(i), lt_words[i]);

	if (n) {
		for (i = 0; i < 16; i++) {
			/* L0: before, after, long-term; L1: after, before, long-term */
			const struct vdec_hevc_hw_ref *r0 = &set[i % n];
			unsigned int j = i % n;
			const struct vdec_hevc_hw_ref *r1 =
				&set[j < na ? nb + j : j < na + nb ? j - na : j];

			if (r0->long_term)
				lt_bits |= BIT(i);
			if (r1->long_term)
				lt_bits |= BIT(16 + i);
			wr(inst, VDEC_AV, MV_L0_INFO(i), ref_info(r0, dec->pic_order_cnt_val));
			wr(inst, VDEC_AV, MV_L1_INFO(i), ref_info(r1, dec->pic_order_cnt_val));
			wr(inst, VDEC_AV, MV_L0(i), lower_32_bits(r0->mv) >> 4);
			wr(inst, VDEC_CM, MC_L0_Y(i), lower_32_bits(r0->y));
			wr(inst, VDEC_CM, MC_L0_C(i), lower_32_bits(r0->c));
			wr(inst, VDEC_AV, MV_L1(i), lower_32_bits(r1->mv) >> 4);
			wr(inst, VDEC_CM, MC_L1_Y(i), lower_32_bits(r1->y));
			wr(inst, VDEC_CM, MC_L1_C(i), lower_32_bits(r1->c));
		}
		wr(inst, VDEC_AV, MV_LONG_TERM, lt_bits);
	}
	wr(inst, VDEC_AV, MV_WR_ADDR, lower_32_bits(cur->mv) >> 4);
	/* chroma planes are separate buffers: reference chroma from the C tables */
	rmw(inst, VDEC_CM, MC_YC_SEP, 0, MC_YC_SEP_EN);
}

/* ------------------------------------------------------------ picture */

static void vdec_hevc_hw_write_output(struct vdec_hevc_hw_inst *inst, struct vdec_fb *fb)
{
	const struct v4l2_ctrl_hevc_sps *sps = inst->sps;
	u32 w = sps->pic_width_in_luma_samples, h = sps->pic_height_in_luma_samples;
	u32 y = lower_32_bits(fb->base_y.dma_addr), c = lower_32_bits(fb->base_c.dma_addr);
	u32 stride_mb = inst->ctx->picinfo.buf_w / 16;
	bool ten = sps->bit_depth_luma_minus8;

	rmw(inst, VDEC_CM, MC_AF8, 0, BIT(8));
	wr(inst, VDEC_CM, MC_PIC_WIDTH, w);
	wr(inst, VDEC_CM, MC_PIC_HEIGHT, h);
	wr(inst, VDEC_CM, MC_PIC_W_MB, stride_mb);	/* reference stride */
	vdec_hw_pp_out(inst->ctx, y, c, stride_mb, (inst->wctb << inst->ctb_log2) / 16,
		       (inst->hctb << inst->ctb_log2) / 16);
	wr(inst, VDEC_CM, MC_PP_DBLK_MODE, 3);
	wr(inst, VDEC_CM, MC_UFO, 0);
	wr(inst, VDEC_CM, MC_CBCR_OFFSET, c - y);
	rmw(inst, VDEC_CM, MC_NBM_CTRL, MC_NBM_LAYOUT, MC_NBM_LAYOUT_MM21);
	vdec_hw_out_depth(inst->ctx, ten, true);
}

static u32 vdec_hevc_hw_progress(struct mtk_vcodec_dec_ctx *ctx)
{
	return vdec_hw_rd(ctx, VDEC_HEVC, HV_LCU_POS);
}

static const void *vdec_hevc_hw_ctrl(struct mtk_vcodec_dec_ctx *ctx, u32 id)
{
	struct v4l2_ctrl *ctrl = v4l2_ctrl_find(&ctx->ctrl_hdl, id);

	return ctrl ? ctrl->p_cur.p : NULL;
}

static int vdec_hevc_hw_decode(void *h_vdec, struct mtk_vcodec_mem *bs,
			       struct vdec_fb *unused, bool *res_chg)
{
	struct vdec_hevc_hw_inst *inst = h_vdec;
	struct mtk_vcodec_dec_ctx *ctx = inst->ctx;
	const struct v4l2_ctrl_hevc_sps *sps;
	struct mtk_video_dec_buf *src, *dst;
	struct vdec_hevc_hw_slice sh;
	struct vdec_hevc_hw_ref cur = {};
	struct vb2_buffer *dst_vb;
	struct vdec_fb *fb;
	u32 w, h, sa, ea, plane, val;
	int ret, nal;

	*res_chg = false;
	if (!bs)
		return 0;

	inst->sps = vdec_hevc_hw_ctrl(ctx, V4L2_CID_STATELESS_HEVC_SPS);
	inst->pps = vdec_hevc_hw_ctrl(ctx, V4L2_CID_STATELESS_HEVC_PPS);
	inst->dec = vdec_hevc_hw_ctrl(ctx, V4L2_CID_STATELESS_HEVC_DECODE_PARAMS);
	if (!inst->sps || !inst->pps || !inst->dec)
		return -EINVAL;
	sps = inst->sps;

	w = sps->pic_width_in_luma_samples;
	h = sps->pic_height_in_luma_samples;
	inst->ctb_log2 = sps->log2_min_luma_coding_block_size_minus3 + 3 +
			 sps->log2_diff_max_min_luma_coding_block_size;
	/* the format and bit depth are checked in vdec_hevc_hw_try_ctrl() */
	if (!!sps->bit_depth_luma_minus8 != ctx->is_10bit_bitstream ||
	    inst->ctb_log2 < 4 || inst->ctb_log2 > 6 || !w || !h || w > HEVC_MAX_W ||
	    w * h > HEVC_MAX_AREA || w > ctx->picinfo.buf_w || h > ctx->picinfo.buf_h) {
		mtk_vdec_err(ctx, "unsupported stream: %ux%u, %u-bit, log2 CTB size %u", w, h,
			     sps->bit_depth_luma_minus8 + 8, inst->ctb_log2);
		return -EINVAL;
	}
	inst->wctb = DIV_ROUND_UP(w, 1 << inst->ctb_log2);
	inst->hctb = DIV_ROUND_UP(h, 1 << inst->ctb_log2);
	inst->need.pitch = ctx->picinfo.buf_w;
	inst->need.height = h;
	inst->need.ten = sps->bit_depth_luma_minus8;
	inst->need.mv_size = 64 * ((ALIGN(w, 64) / 16) * (ALIGN(h, 64) / 16) + 8);

	fb = ctx->dev->vdec_pdata->get_cap_buffer(ctx);
	if (!fb)
		return -ENOMEM;
	src = container_of(bs, struct mtk_video_dec_buf, bs_buffer);
	dst = container_of(fb, struct mtk_video_dec_buf, frame_buffer);
	dst_vb = &dst->m2m_buf.vb.vb2_buf;
	v4l2_m2m_buf_copy_metadata(&src->m2m_buf.vb, &dst->m2m_buf.vb);
	if (dst_vb->index >= HEVC_MAX_HW_ID)
		return -EINVAL;

	ret = vdec_hw_alloc(inst->ctx, &inst->mv_buf[dst_vb->index], inst->need.mv_size);
	if (ret)
		return ret;
	if (!vdec_hw_buf_fits(dst_vb, &inst->need, &inst->mv_buf[dst_vb->index])) {
		mtk_vdec_err(ctx, "CAPTURE buffer %u is too small", dst_vb->index);
		return -EINVAL;
	}
	memset(inst->mv_buf[dst_vb->index].va, 0, inst->need.mv_size);
	cur.y = fb->base_y.dma_addr;
	cur.c = fb->base_c.dma_addr;
	cur.mv = inst->mv_buf[dst_vb->index].dma_addr;
	cur.id = dst_vb->index;
	cur.poc = inst->dec->pic_order_cnt_val;

	/*
	 * Like the vendor library, end the data with 00 00 00 01 ff, a start
	 * code after the last slice, and count it in the picture size
	 * (HV_PIC_BYTES). The five bytes go into the OUTPUT buffer after the
	 * payload, where the plane has room and a kernel mapping; the buffer is
	 * the driver's while it is queued. The decoder sees them through
	 * coherent mappings only, which MMAP buffers have. Whether the size
	 * alone would do has not been tested.
	 */
	plane = vb2_plane_size(&src->m2m_buf.vb.vb2_buf, 0);
	if (bs->va && bs->size + BS_TERMINATOR <= plane)
		memcpy(bs->va + bs->size, "\x00\x00\x00\x01\xff", BS_TERMINATOR);
	sa = lower_32_bits(bs->dma_addr);
	ea = sa + min_t(u32, ALIGN(bs->size + BS_TAIL, 64), ALIGN_DOWN(plane, 64));

	vdec_hevc_hw_reset(inst);
	vdec_hevc_hw_write_param_sets(inst);
	ret = vdec_hw_init_bs(inst->ctx, VDEC_LD, sa, ea, sa);
	if (ret)
		goto err_reset;
	nal = vdec_hevc_hw_find_slice(inst);
	if (nal < 0) {
		mtk_vdec_err(ctx, "no slice NAL unit in the bitstream");
		ret = nal;
		goto err_reset;
	}
	ret = vdec_hevc_hw_parse_slice(inst, nal, &sh);
	if (ret)
		goto err_reset;

	/* error handling and the end of the picture, as the vendor sets them */
	wr(inst, VDEC_HEVC, HV_ERR_TYPE_EN, 0xfffef7fb);
	wr(inst, VDEC_HEVC, HV_PIC_BYTES, bs->size + BS_TERMINATOR);
	rmw(inst, VDEC_HEVC, HV_2AC, 0, BIT(31));
	wr(inst, VDEC_HEVC, HV_ERR_HANDLING, 0x04011d01);
	wr(inst, VDEC_PP, PP_ERROR_HANDLE, 0xf011);

	vdec_hevc_hw_write_refs(inst, &cur);
	vdec_hevc_hw_write_output(inst, fb);
	vdec_hevc_hw_write_scaling_lists(inst);
	vdec_hevc_hw_write_slice(inst, &sh);

	if (w > 2560 && h > 1440) {
		static const u32 esl[] = { 0x001e0fff, 0x00790fff, 0x01e40fff };

		if (!(inst->pps->flags & V4L2_HEVC_PPS_FLAG_TILES_ENABLED))
			rmw(inst, VDEC_PP, PP_B80, 0, BIT(12));
		rmw(inst, VDEC_MISC, MISC_160, 0, BIT(4));
		wr(inst, VDEC_MISC, MISC_1F0, esl[inst->ctb_log2 - 4]);
	} else {
		rmw(inst, VDEC_PP, PP_B80, BIT(12), 0);
		rmw(inst, VDEC_MISC, MISC_160, BIT(4), 0);
	}

	ctx->int_cond[MTK_VDEC_CORE] = 0;
	wr(inst, VDEC_HEVC, HV_PIC_TRG, 1);
	ret = vdec_hw_wait(inst->ctx, vdec_hevc_hw_progress, NULL);
	if (ret) {
		val = rd(inst, VDEC_HEVC, HV_LCU_POS);
		dev_err_ratelimited(&ctx->dev->plat_dev->dev,
				    "HEVC decode %s at CTB (%u, %u), error %#x/%#x\n",
				    ret == -EBADMSG ? "stalled" : "timeout",
				    val & 0xffff, val >> 16, rd(inst, VDEC_HEVC, HV_ERR_TYPE),
				    rd(inst, VDEC_HEVC, HV_ERR_ACC));
		goto err_reset;
	}
	val = (rd(inst, VDEC_HEVC, HV_ERR_ACC) | rd(inst, VDEC_HEVC, HV_ERR_TYPE)) &
	      rd(inst, VDEC_HEVC, HV_ERR_TYPE_EN);
	if (val)
		mtk_vdec_debug(ctx, "HEVC decode errors %#x", val);
	return 0;

err_reset:
	vdec_hevc_hw_reset(inst);
	return ret;
}

static int vdec_hevc_hw_get_param(void *h_vdec, enum vdec_get_param_type type, void *out)
{
	struct vdec_hevc_hw_inst *inst = h_vdec;
	struct mtk_vcodec_dec_ctx *ctx = inst->ctx;
	struct v4l2_rect *cr;

	switch (type) {
	case GET_PARAM_PIC_INFO:
		ctx->picinfo.buf_w = ALIGN(ctx->picinfo.pic_w, VCODEC_DEC_ALIGNED_64);
		ctx->picinfo.buf_h = ALIGN(ctx->picinfo.pic_h, VCODEC_DEC_ALIGNED_64);
		/* MT2110T for 10 bits: 5 bytes for 4 pixels, same tile pitch */
		ctx->picinfo.fb_sz[0] = ctx->picinfo.buf_w * ctx->picinfo.buf_h;
		if (ctx->is_10bit_bitstream)
			ctx->picinfo.fb_sz[0] = ctx->picinfo.fb_sz[0] * 5 / 4;
		ctx->picinfo.fb_sz[1] = ctx->picinfo.fb_sz[0] >> 1;
		*(struct vdec_pic_info *)out = ctx->picinfo;
		break;
	case GET_PARAM_DPB_SIZE:
		*(unsigned int *)out = V4L2_HEVC_DPB_ENTRIES_NUM_MAX + 1;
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

static int vdec_hevc_hw_init(struct mtk_vcodec_dec_ctx *ctx)
{
	struct vdec_hevc_hw_inst *inst;

	if (!ctx->dev->reg_base[VDEC_HEVC])
		return -ENODEV;
	inst = kzalloc_obj(*inst);
	if (!inst)
		return -ENOMEM;
	inst->ctx = ctx;
	ctx->drv_handle = inst;
	return 0;
}

static void vdec_hevc_hw_deinit(void *h_vdec)
{
	struct vdec_hevc_hw_inst *inst = h_vdec;
	unsigned int i;

	for (i = 0; i < HEVC_MAX_HW_ID; i++)
		if (inst->mv_buf[i].va)
			mtk_vcodec_mem_free(inst->ctx, &inst->mv_buf[i]);
	kfree(inst);
}

/*
 * What the hardware decodes (4:2:0 at 8 or 10 bits, one colour plane), and
 * the values that steer the bit reader or index the reference tables.
 */
int vdec_hevc_hw_try_ctrl(struct v4l2_ctrl *ctrl)
{
	const struct v4l2_ctrl_hevc_decode_params *dec = ctrl->p_new.p;
	const struct v4l2_ctrl_hevc_sps *sps = ctrl->p_new.p_hevc_sps;
	const struct v4l2_ctrl_hevc_pps *pps = ctrl->p_new.p_hevc_pps;

	switch (ctrl->id) {
	case V4L2_CID_STATELESS_HEVC_SPS:
		if (sps->chroma_format_idc != 1 ||
		    (sps->bit_depth_luma_minus8 != 0 && sps->bit_depth_luma_minus8 != 2) ||
		    sps->bit_depth_chroma_minus8 != sps->bit_depth_luma_minus8 ||
		    sps->flags & V4L2_HEVC_SPS_FLAG_SEPARATE_COLOUR_PLANE ||
		    sps->log2_max_pic_order_cnt_lsb_minus4 > 12)
			return -EINVAL;
		break;
	case V4L2_CID_STATELESS_HEVC_PPS:
		/* u(3) in the PPS */
		if (pps->num_extra_slice_header_bits > 7)
			return -EINVAL;
		break;
	case V4L2_CID_STATELESS_HEVC_DECODE_PARAMS:
		if (dec->num_poc_st_curr_before > V4L2_HEVC_DPB_ENTRIES_NUM_MAX ||
		    dec->num_poc_st_curr_after > V4L2_HEVC_DPB_ENTRIES_NUM_MAX ||
		    dec->num_poc_lt_curr > V4L2_HEVC_DPB_ENTRIES_NUM_MAX)
			return -EINVAL;
		break;
	}
	return 0;
}

const struct vdec_common_if vdec_hevc_slice_hw_if = {
	.init		= vdec_hevc_hw_init,
	.decode		= vdec_hevc_hw_decode,
	.get_param	= vdec_hevc_hw_get_param,
	.deinit		= vdec_hevc_hw_deinit,
};
