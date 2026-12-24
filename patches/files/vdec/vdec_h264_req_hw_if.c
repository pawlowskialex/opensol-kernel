// SPDX-License-Identifier: GPL-2.0
/*
 * H.264 stateless decoding without a coprocessor: the kernel programs the
 * single-core decoder of MT6789 directly.
 *
 * The hardware parses the slice header, the reference list modifications and
 * the prediction weight table through its own bit reader, and decodes all
 * slices of a picture from one start. The driver therefore reads the first
 * slice header through that reader (to position it and to learn what V4L2's
 * frame-based controls don't carry) and programs everything else from the
 * SPS, PPS, scaling matrix and decode parameter controls.
 *
 * The register layout is the one of MediaTek's "VLD/MC/PP" decoder family
 * (VLD at the base, VLD_TOP +0x800, MC +0x1000, AVC_VLD +0x2000, AVC_MV
 * +0x3000, PP +0x4000, MISC +0x5000).
 *
 * Constants written without an explanation (to registers named after their
 * offset, error masks, mode bits) are the vendor library's values; what
 * they mean is not known.
 */

#include <linux/bitfield.h>
#include <linux/iopoll.h>
#include <linux/module.h>
#include <linux/slab.h>
#include <media/v4l2-h264.h>
#include <media/v4l2-mem2mem.h>
#include <media/videobuf2-dma-contig.h>

#include "../mtk_vcodec_dec.h"
#include "../../common/mtk_vcodec_intr.h"
#include "../vdec_drv_base.h"
#include "../vdec_drv_if.h"
#include "vdec_req_hw_common.h"
#include "vdec_h264_req_common.h"

/* VLD (bitstream DMA and barrel shifter) */
#define VLD_RDY_SWITCH			0xc0
#define VLD_RDY_TO_RISC			BIT(18)
#define VLD_BS_SPEEDUP			0xcc
#define VLD_WPTR_CLEAR_PROCESS		BIT(0)

/* VLD_TOP */
#define VLDTOP_PRED_ADDR		0x28
#define VLDTOP_TIMEOUT_THD		0x50
#define VLDTOP_TIMEOUT_SW		0x54
#define VLDTOP_DEC_CYCLE_EN		BIT(0)
#define VLDTOP_BUSY_THRESHOLD		0x58
#define VLDTOP_TOTAL_MBS		0x6c

/* AVC_VLD */
#define AVLD_BARL			0x00	/* + 4 * n: peek, then shift n bits */
#define AVLD_CTRL			0x84
#define AVLD_CTRL_REMOVE_03		BIT(31)
#define AVLD_SPS			0x88
#define AVLD_PIC_SIZE			0x8c
#define AVLD_PPS_1			0x90
#define AVLD_PPS_2			0x94
#define AVLD_SHDR_1			0x98
#define AVLD_SHDR_2			0x9c
#define AVLD_MAX_PIC_NUM		0xa0
#define AVLD_CUR_PIC_NUM		0xa4
#define AVLD_REORD_P0_RPL		0xa8
#define AVLD_REORD_B0_RPL		0x128
#define AVLD_REORD_B1_RPL		0x1a8
#define AVLD_RESET_PIC_NUM		0x228
#define AVLD_RPL_REORD			0x22c
#define AVLD_WEIGHT_PRED_TBL		0x230
#define AVLD_INIT_CTX_SRAM		0x234
#define AVLD_PROC			0x238
#define AVLD_UE				0x23c
#define AVLD_SE				0x240
#define AVLD_ERR_MASK2			0x26c
#define AVLD_ERR_MSG			0x270
#define AVLD_STATE			0x278
#define AVLD_STATE_PIC_FINISH		BIT(31)
#define AVLD_ERR_MASK			0x280
#define AVLD_ERR_ACC			0x284
#define AVLD_RESET_SUM			0x28c
#define AVLD_2B4			0x2b4
#define AVLD_2B8			0x2b8
#define AVLD_RM03R			0x2c8
#define AVLD_2D0			0x2d0
#define AVLD_2D4			0x2d4

/* MC */
#define MC_P_LIST0			0x3dc
#define MC_B_LIST0			0x45c
#define MC_B_LIST1			0x4dc
#define MC_CBCR_OFFSET			0x55c
#define MC_Y_OUT_ADDR			0x560
#define MC_P_LIST0_FLD			0x564
#define MC_B_LIST0_FLD			0x568
#define MC_B_LIST1_FLD			0x56c
#define MC_MODE_CTL			0x5e4
#define MC_P_LIST0_C			0xb60
#define MC_B_LIST0_C			0xbe0
#define MC_B_LIST1_C			0xc60

/* AVC_MV */
#define AMV_P_REF_PARA			0x00
#define AMV_B0_REF_PARA			0x80
#define AMV_B1_REF_PARA			0x100
#define AMV_B1_REF_ADDR			0x180
#define AMV_CURR_POC			0x200
#define AMV_CURR_TFLD_POC		0x204
#define AMV_CURR_BFLD_POC		0x208

/* MISC */
#define MISC_PDN_CTRL			0x00

/* SPS/PPS register fields */
#define SPS_CHROMA_FORMAT		GENMASK(1, 0)
#define SPS_LOG2_MAX_FRAME_NUM_M4	GENMASK(5, 2)
#define SPS_POC_TYPE			GENMASK(7, 6)
#define SPS_LOG2_MAX_POC_LSB_M4		GENMASK(11, 8)
#define SPS_DELTA_POC_ZERO		BIT(12)
#define SPS_NUM_REF_FRAMES		GENMASK(17, 13)
#define SPS_FRAME_MBS_ONLY		BIT(18)
#define SPS_MBAFF			BIT(19)
#define SPS_DIRECT_8X8			BIT(20)
#define SPS_21				BIT(21)

#define PPS1_ENTROPY			BIT(0)
#define PPS1_BOTTOM_FIELD_POC		BIT(1)
#define PPS1_WEIGHTED_PRED		BIT(2)
#define PPS1_WEIGHTED_BIPRED		GENMASK(4, 3)
#define PPS1_INIT_QP_M26		GENMASK(10, 5)
#define PPS1_CHROMA_QP_OFFSET		GENMASK(15, 11)
#define PPS1_DEBLOCK_CTRL		BIT(16)
#define PPS1_CONSTR_INTRA		BIT(17)
#define PPS1_TRANSFORM_8X8		BIT(18)
#define PPS1_CHROMA_QP_OFFSET2		GENMASK(23, 19)

#define PPS2_NUM_REF_L0_M1		GENMASK(4, 0)
#define PPS2_NUM_REF_L1_M1		GENMASK(9, 5)
#define PPS2_SCALING_LISTS		GENMASK(17, 10)
#define PPS2_SCALING_MATRIX		BIT(18)

#define SHDR1_SLICE_TYPE		GENMASK(16, 13)
#define SHDR1_FIELD_PIC			BIT(17)
#define SHDR1_BOTTOM_FIELD		BIT(18)
#define SHDR1_DIRECT_SPATIAL		BIT(19)
#define SHDR1_NUM_REF_L0_M1		GENMASK(24, 20)
#define SHDR1_NUM_REF_L1_M1		GENMASK(29, 25)

#define SHDR2_QP_DELTA			GENMASK(6, 0)
#define SHDR2_DISABLE_DEBLOCK		GENMASK(8, 7)
#define SHDR2_ALPHA_DIV2		GENMASK(12, 9)
#define SHDR2_BETA_DIV2			GENMASK(16, 13)
#define SHDR2_NAL_REF_IDC		GENMASK(18, 17)
#define SHDR2_IDR			BIT(19)
#define SHDR2_CABAC_INIT_IDC		GENMASK(21, 20)

/* reference parameter words (AVC_MV) */
#define REF_PARA_POC			GENMASK(17, 0)
#define REF_PARA_MBAFF			BIT(18)	/* decoded in an MBAFF frame */
#define REF_PARA_FIELD_PIC		BIT(19)	/* decoded as a field picture */
#define REF_PARA_LONG_TERM		BIT(20)
#define REF_PARA_TOP_FIRST		BIT(21)
#define REF_PARA_FBUF			GENMASK(27, 22)

#define REF_RPL_PIC_NUM			GENMASK(18, 0)
#define REF_RPL_LONG_TERM		BIT(19)

#define BS_TAIL				0x180
#define MAX_START_CODE_SCAN		4096
/* AVC_MV write address offset of the bottom field's motion vectors (>> 4) */
#define MV_BOTTOM_FIELD			4

enum h264_slice_type { SLICE_P, SLICE_B, SLICE_I, SLICE_SP, SLICE_SI };

struct vdec_h264_hw_slice {
	u8 nal_ref_idc;
	u8 nal_type;
	bool field_pic;
	bool bottom_field;
	u32 first_mb;
	u32 slice_type;
	u32 frame_num;
	u32 direct_spatial;
	u32 num_ref_idx_l0_minus1;
	u32 num_ref_idx_l1_minus1;
	u32 cabac_init_idc;
	s32 qp_delta;
	u32 disable_deblocking;
	s32 alpha_div2;
	s32 beta_div2;
};

struct vdec_h264_hw_ref {
	dma_addr_t y;
	dma_addr_t c;
	dma_addr_t mv;
	u32 index;
	u32 pic_num;
	s32 top_poc;
	s32 bottom_poc;
	u32 para[2];
	bool long_term;
	bool bottom;
};

/*
 * What the hardware needs to know about a reference beyond its addresses:
 * how each of its fields was decoded (REF_PARA_FIELD_PIC, REF_PARA_MBAFF).
 * Kept per CAPTURE buffer, with the timestamp of the picture in it.
 */
struct vdec_h264_hw_buf_info {
	u64 ts;
	u32 para[2];
	u8 fields;
};

/**
 * struct vdec_h264_hw_inst - instance of the firmware-less H.264 decoder
 * @ctx: v4l2 context
 * @pred_buf: VLD_TOP prediction buffer
 * @vld_wrap: MC VLD wrapper work buffer
 * @pp_wrap: MC PP wrapper work buffer
 * @mv_buf: motion vector buffers, one per CAPTURE buffer index
 * @need: what the picture being decoded needs of its buffers and references
 * @buf_info: per CAPTURE buffer index, how its picture was decoded
 * @sps: SPS of the picture being decoded
 * @pps: PPS of the picture being decoded
 * @dec: decode parameters of the picture being decoded
 * @p0: initial P reference list of the picture being decoded
 * @b0: initial B list 0
 * @b1: initial B list 1
 * @cur: the picture being decoded, as a reference (for lists without one)
 * @num_refs: number of entries in each list
 * @field: the picture being decoded is a field
 * @bottom: ... and it is the bottom field
 * @mbaff: the picture being decoded is an MBAFF frame
 * @frame_mb_h: frame height in macroblocks
 */
struct vdec_h264_hw_inst {
	struct mtk_vcodec_dec_ctx *ctx;
	struct mtk_vcodec_mem pred_buf;
	struct mtk_vcodec_mem vld_wrap;
	struct mtk_vcodec_mem pp_wrap;
	struct mtk_vcodec_mem mv_buf[H264_MAX_MV_NUM];
	struct vdec_hw_need need;
	struct vdec_h264_hw_buf_info buf_info[H264_MAX_MV_NUM];

	const struct v4l2_ctrl_h264_sps *sps;
	const struct v4l2_ctrl_h264_pps *pps;
	const struct v4l2_ctrl_h264_decode_params *dec;
	struct vdec_h264_hw_ref cur;
	struct vdec_h264_hw_ref p0[V4L2_H264_REF_LIST_LEN];
	struct vdec_h264_hw_ref b0[V4L2_H264_REF_LIST_LEN];
	struct vdec_h264_hw_ref b1[V4L2_H264_REF_LIST_LEN];
	unsigned int num_refs;
	bool field;
	bool bottom;
	bool mbaff;
	u32 frame_mb_h;
};

static void __iomem *reg(struct vdec_h264_hw_inst *inst, int blk)
{
	return vdec_hw_reg(inst->ctx, blk);
}

static u32 rd(struct vdec_h264_hw_inst *inst, int blk, u32 off)
{
	return vdec_hw_rd(inst->ctx, blk, off);
}

static void wr(struct vdec_h264_hw_inst *inst, int blk, u32 off, u32 val)
{
	vdec_hw_wr(inst->ctx, blk, off, val);
}

static void rmw(struct vdec_h264_hw_inst *inst, int blk, u32 off, u32 clr, u32 set)
{
	vdec_hw_rmw(inst->ctx, blk, off, clr, set);
}

/* ------------------------------------------------------------ bit reader */

static u32 bits(struct vdec_h264_hw_inst *inst, unsigned int n)
{
	u32 val;

	if (!n)
		return 0;
	val = rd(inst, VDEC_AD, AVLD_BARL) >> (32 - n);
	rd(inst, VDEC_AD, AVLD_BARL + 4 * n);
	return val;
}

static u32 ue(struct vdec_h264_hw_inst *inst)
{
	return rd(inst, VDEC_AD, AVLD_UE);
}

static s32 se(struct vdec_h264_hw_inst *inst)
{
	return (s32)rd(inst, VDEC_AD, AVLD_SE);
}

/* ------------------------------------------------------------ hardware setup */

/* the vendor library's sub-block power-down and clock values for H.264 */
static const struct vdec_hw_power vdec_h264_hw_power = {
	.pdn = { 0xfff7, 0x51e30182, 0xfffffe60 },
	.clk_sel = 2,
};

static void vdec_h264_hw_reset(struct vdec_h264_hw_inst *inst)
{
	vdec_hw_reset(inst->ctx, &vdec_h264_hw_power, VDEC_LD);
	rmw(inst, VDEC_MISC, MISC_PDN_CTRL, ~0xff400000, 0x801ff0);
	wr(inst, VDEC_MISC, MISC_04, 0x10);
	wr(inst, VDEC_MISC, MISC_160, 0x65ff10);
	wr(inst, VDEC_AD, AVLD_ERR_MASK, (u32)~(BIT(14) | BIT(21)));
}

/* Point the barrel shifter at @start; the bitstream FIFO is [@sa, @ea). */
static int vdec_h264_hw_init_bs(struct vdec_h264_hw_inst *inst, u32 sa, u32 ea,
				u32 start)
{
	int ret;

	wr(inst, VDEC_LD, VLD_RDY_SWITCH, VLD_RDY_TO_RISC);
	wr(inst, VDEC_AD, AVLD_CTRL, 0x6600e007);
	rmw(inst, VDEC_TOP, VLDTOP_TIMEOUT_SW, 0, VLDTOP_DEC_CYCLE_EN);
	wr(inst, VDEC_CM, MC_OPBUF, 6);
	wr(inst, VDEC_TOP, VLDTOP_PRED_ADDR, lower_32_bits(inst->pred_buf.dma_addr));
	rmw(inst, VDEC_LD, VLD_WPTR, 0, VLD_WPTR_CLEAR_PROCESS);
	wr(inst, VDEC_LD, VLD_BS_SPEEDUP, 0);
	/* the AVC VLD's checksum is held in reset while the reader starts */
	wr(inst, VDEC_AD, AVLD_RESET_SUM, 1);
	ret = vdec_hw_init_bs(inst->ctx, VDEC_LD, sa, ea, start);
	wr(inst, VDEC_AD, AVLD_RESET_SUM, 0);
	return ret;
}

/*
 * Move the barrel shifter past the next start code and return the NAL
 * header byte, skipping NAL units other than coded slices.
 */
static int vdec_h264_hw_next_slice_nal(struct vdec_h264_hw_inst *inst, u32 *hdr)
{
	unsigned int n;

	for (n = 0; n < MAX_START_CODE_SCAN; n++) {
		if ((rd(inst, VDEC_AD, AVLD_BARL) >> 8) == 1 &&
		    !(rd(inst, VDEC_AD, AVLD_CTRL) & AVLD_CTRL_REMOVE_03)) {
			bits(inst, 24);
			*hdr = bits(inst, 8);
			if ((*hdr & 0x1f) == NAL_NON_IDR_SLICE ||
			    (*hdr & 0x1f) == NAL_IDR_SLICE)
				return 0;
			continue;
		}
		bits(inst, 8);
	}
	return -EINVAL;
}

/*
 * Resolve a list entry to its CAPTURE buffer. A reference that isn't there
 * (a stream starting at a non-IDR picture, a buffer userspace re-used) or
 * is too small for the picture is replaced by @cur, so that the hardware
 * never reads past a buffer; the picture then decodes with
 * concealment-like artefacts.
 */
static void vdec_h264_hw_ref(struct vdec_h264_hw_inst *inst,
			     struct v4l2_h264_reflist_builder *b,
			     const struct v4l2_h264_reference *ref,
			     const struct vdec_h264_hw_ref *cur,
			     struct vdec_h264_hw_ref *out)
{
	struct mtk_vcodec_dec_ctx *ctx = inst->ctx;
	const struct v4l2_h264_dpb_entry *e = &inst->dec->dpb[ref->index];
	struct vb2_buffer *vb;

	vb = vdec_hw_find_cap(ctx, e->reference_ts);
	if (!vb || vb->index >= H264_MAX_MV_NUM ||
	    !vdec_hw_buf_fits(vb, &inst->need, &inst->mv_buf[vb->index])) {
		mtk_vdec_debug(ctx, "missing reference %u (ts %llu)",
			       ref->index, e->reference_ts);
		*out = *cur;
	} else {
		out->index = vb->index;
		out->y = vb2_dma_contig_plane_dma_addr(vb, 0);
		out->c = vb2_dma_contig_plane_dma_addr(vb, 1);
		out->mv = inst->mv_buf[vb->index].dma_addr;
		out->para[0] = inst->buf_info[vb->index].para[0];
		out->para[1] = inst->buf_info[vb->index].para[1];
	}
	out->long_term = b->refs[ref->index].longterm;
	out->top_poc = e->top_field_order_cnt;
	out->bottom_poc = e->bottom_field_order_cnt;
	out->bottom = ref->fields == V4L2_H264_BOTTOM_FIELD_REF;
	/*
	 * The builder's frame_num is FrameNumWrap, or LongTermFrameIdx for
	 * long-term references; frames: PicNum = FrameNumWrap, fields: 2 *
	 * FrameNumWrap, + 1 for the parity of the current field (8.2.4.1).
	 */
	out->pic_num = b->refs[ref->index].frame_num;
	if (inst->field)
		out->pic_num = 2 * out->pic_num + (out->bottom == inst->bottom);
}

static void vdec_h264_hw_build_lists(struct vdec_h264_hw_inst *inst,
				     const struct vdec_h264_hw_ref *cur)
{
	struct v4l2_h264_reflist_builder b;
	struct v4l2_h264_reference p0[V4L2_H264_REF_LIST_LEN];
	struct v4l2_h264_reference b0[V4L2_H264_REF_LIST_LEN];
	struct v4l2_h264_reference b1[V4L2_H264_REF_LIST_LEN];
	unsigned int i;

	v4l2_h264_init_reflist_builder(&b, inst->dec, inst->sps, inst->dec->dpb);
	v4l2_h264_build_p_ref_list(&b, p0);
	v4l2_h264_build_b_ref_lists(&b, b0, b1);
	inst->num_refs = min_t(unsigned int, b.num_valid, V4L2_H264_REF_LIST_LEN);
	inst->cur = *cur;

	for (i = 0; i < b.num_valid; i++) {
		vdec_h264_hw_ref(inst, &b, &p0[i], cur, &inst->p0[i]);
		vdec_h264_hw_ref(inst, &b, &b0[i], cur, &inst->b0[i]);
		vdec_h264_hw_ref(inst, &b, &b1[i], cur, &inst->b1[i]);
	}
}

/* @bottom: the bottom field of @r; @frame: as part of a frame reference */
static u32 ref_para(const struct vdec_h264_hw_ref *r, bool bottom, bool frame, bool poc)
{
	u32 val = FIELD_PREP(REF_PARA_FBUF, 2 * r->index + bottom) | r->para[bottom];

	if (frame && r->top_poc <= r->bottom_poc)
		val |= REF_PARA_TOP_FIRST;
	if (r->long_term)
		val |= REF_PARA_LONG_TERM;
	if (poc)
		val |= FIELD_PREP(REF_PARA_POC, bottom ? r->bottom_poc : r->top_poc);
	return val;
}

static u32 ref_rpl(const struct vdec_h264_hw_ref *r)
{
	return FIELD_PREP(REF_RPL_PIC_NUM, r->pic_num) |
	       (r->long_term ? REF_RPL_LONG_TERM : 0);
}

/*
 * List entry @i: a frame (two parameter words, one per field) or, when a
 * field is being decoded, a field (one word; @fld has a bit per bottom field).
 */
static void vdec_h264_hw_write_ref(struct vdec_h264_hw_inst *inst, unsigned int i,
				   u32 mc_y, u32 mc_c, u32 rpl, u32 para, u32 fld,
				   const struct vdec_h264_hw_ref *r, bool poc)
{
	wr(inst, VDEC_CM, mc_y + 4 * i, lower_32_bits(r->y));
	wr(inst, VDEC_CM, mc_c + 4 * i, lower_32_bits(r->c));
	/*
	 * The picture numbers are what list modifications search: the
	 * entries the lists don't have must not repeat one (MR*_BT/TANDBERG).
	 */
	if (i < inst->num_refs)
		wr(inst, VDEC_AD, rpl + 4 * i, ref_rpl(r));
	if (inst->field) {
		wr(inst, VDEC_AV, para + 4 * i, ref_para(r, r->bottom, false, poc));
		if (r->bottom)
			rmw(inst, VDEC_CM, fld, 0, BIT(i));
	} else {
		wr(inst, VDEC_AV, para + 8 * i, ref_para(r, false, true, poc));
		wr(inst, VDEC_AV, para + 8 * i + 4, ref_para(r, true, true, poc));
	}
}

static void vdec_h264_hw_write_entry(struct vdec_h264_hw_inst *inst, unsigned int i,
				     const struct vdec_h264_hw_ref *p0,
				     const struct vdec_h264_hw_ref *b0,
				     const struct vdec_h264_hw_ref *b1)
{
	u32 mv = lower_32_bits(b1->mv) >> 4;

	vdec_h264_hw_write_ref(inst, i, MC_P_LIST0, MC_P_LIST0_C, AVLD_REORD_P0_RPL,
			       AMV_P_REF_PARA, MC_P_LIST0_FLD, p0, false);
	vdec_h264_hw_write_ref(inst, i, MC_B_LIST0, MC_B_LIST0_C, AVLD_REORD_B0_RPL,
			       AMV_B0_REF_PARA, MC_B_LIST0_FLD, b0, true);
	vdec_h264_hw_write_ref(inst, i, MC_B_LIST1, MC_B_LIST1_C, AVLD_REORD_B1_RPL,
			       AMV_B1_REF_PARA, MC_B_LIST1_FLD, b1, true);
	/* co-located motion vectors (direct prediction): top and bottom field */
	if (inst->field) {
		wr(inst, VDEC_AV, AMV_B1_REF_ADDR + 4 * i, mv + (b1->bottom ? MV_BOTTOM_FIELD : 0));
	} else {
		wr(inst, VDEC_AV, AMV_B1_REF_ADDR + 8 * i, mv);
		wr(inst, VDEC_AV, AMV_B1_REF_ADDR + 8 * i + 4, mv + MV_BOTTOM_FIELD);
	}
}

/*
 * A picture's slices may be of different types and the hardware decodes them
 * all from one start, so every list is programmed whatever the first slice is.
 */
static void vdec_h264_hw_write_lists(struct vdec_h264_hw_inst *inst)
{
	const struct v4l2_ctrl_h264_decode_params *dec = inst->dec;
	/* entries per list: 32 fields, or 16 frames (two parameter words each) */
	unsigned int i, len = inst->field ? V4L2_H264_REF_LIST_LEN : V4L2_H264_REF_LIST_LEN / 2;
	const struct vdec_h264_hw_ref *n = inst->num_refs ? NULL : &inst->cur;
	u32 val;

	wr(inst, VDEC_CM, MC_P_LIST0_FLD, 0);
	wr(inst, VDEC_CM, MC_B_LIST0_FLD, 0);
	wr(inst, VDEC_CM, MC_B_LIST1_FLD, 0);
	wr(inst, VDEC_AD, AVLD_RESET_PIC_NUM, 1);
	readl_poll_timeout_atomic(reg(inst, VDEC_AD) + AVLD_RESET_PIC_NUM, val,
				  !(val & 1), 1, 1000);
	/* MaxPicNum and CurrPicNum (8.2.4.1, 7.4.3) */
	val = 1 << (inst->sps->log2_max_frame_num_minus4 + 4);
	wr(inst, VDEC_AD, AVLD_MAX_PIC_NUM, inst->field ? 2 * val : val);
	wr(inst, VDEC_AD, AVLD_CUR_PIC_NUM,
	   inst->field ? 2 * dec->frame_num + 1 : dec->frame_num);

	for (i = 0; i < min(inst->num_refs, len); i++)
		vdec_h264_hw_write_entry(inst, i, &inst->p0[i], &inst->b0[i], &inst->b1[i]);
	/*
	 * A damaged slice can use reference indices past the end of the lists:
	 * the remaining entries get the first one's buffers (or with no
	 * references the picture's own) rather than whatever an earlier picture
	 * left there.
	 */
	for (; i < len; i++)
		vdec_h264_hw_write_entry(inst, i, n ?: &inst->p0[0], n ?: &inst->b0[0],
					 n ?: &inst->b1[0]);
	/* frames: the motion compensation tables still have 32 entries */
	for (i = len; i < V4L2_H264_REF_LIST_LEN; i++) {
		wr(inst, VDEC_CM, MC_P_LIST0 + 4 * i, lower_32_bits((n ?: &inst->p0[0])->y));
		wr(inst, VDEC_CM, MC_P_LIST0_C + 4 * i, lower_32_bits((n ?: &inst->p0[0])->c));
		wr(inst, VDEC_CM, MC_B_LIST0 + 4 * i, lower_32_bits((n ?: &inst->b0[0])->y));
		wr(inst, VDEC_CM, MC_B_LIST0_C + 4 * i, lower_32_bits((n ?: &inst->b0[0])->c));
		wr(inst, VDEC_CM, MC_B_LIST1 + 4 * i, lower_32_bits((n ?: &inst->b1[0])->y));
		wr(inst, VDEC_CM, MC_B_LIST1_C + 4 * i, lower_32_bits((n ?: &inst->b1[0])->c));
	}

	wr(inst, VDEC_AV, AMV_CURR_TFLD_POC, dec->top_field_order_cnt & REF_PARA_POC);
	wr(inst, VDEC_AV, AMV_CURR_BFLD_POC, dec->bottom_field_order_cnt & REF_PARA_POC);
	if (!inst->field)
		val = min(dec->top_field_order_cnt, dec->bottom_field_order_cnt);
	else if (inst->bottom)
		val = dec->bottom_field_order_cnt;
	else
		val = dec->top_field_order_cnt;
	wr(inst, VDEC_AV, AMV_CURR_POC, val & REF_PARA_POC);
}

/* ------------------------------------------------------------ parameter sets */

static void vdec_h264_hw_write_scaling_list(struct vdec_h264_hw_inst *inst,
					    unsigned int base, const u8 *list,
					    unsigned int len)
{
	unsigned int i;

	for (i = 0; i < len / 4; i++) {
		u32 word = list[4 * i] << 24 | list[4 * i + 1] << 16 |
			   list[4 * i + 2] << 8 | list[4 * i + 3];

		wr(inst, VDEC_LD, VLD_SCL_ADDR, 0x200 + base + 4 * i);
		wr(inst, VDEC_LD, VLD_SCL_DATA, word);
		wr(inst, VDEC_LD, VLD_SCL_ADDR, 0x100 + base + 4 * i);
	}
}

static void vdec_h264_hw_write_param_sets(struct vdec_h264_hw_inst *inst,
					  const struct vdec_h264_hw_slice *sh)
{
	const struct v4l2_ctrl_h264_sps *sps = inst->sps;
	const struct v4l2_ctrl_h264_pps *pps = inst->pps;
	bool matrix = pps->flags & V4L2_H264_PPS_FLAG_SCALING_MATRIX_PRESENT;
	u32 val;

	if (matrix) {
		const struct v4l2_ctrl_h264_scaling_matrix *m =
			mtk_vdec_h264_get_ctrl_ptr(inst->ctx,
						   V4L2_CID_STATELESS_H264_SCALING_MATRIX);
		unsigned int i;

		for (i = 0; i < 6; i++)
			vdec_h264_hw_write_scaling_list(inst, i << 4, m->scaling_list_4x4[i], 16);
		/* 4:2:0: only the luma 8x8 lists (intra Y, inter Y) */
		vdec_h264_hw_write_scaling_list(inst, 6 << 4, m->scaling_list_8x8[0], 64);
		vdec_h264_hw_write_scaling_list(inst, 10 << 4, m->scaling_list_8x8[1], 64);
	}

	val = FIELD_PREP(SPS_CHROMA_FORMAT, sps->chroma_format_idc) |
	      FIELD_PREP(SPS_LOG2_MAX_FRAME_NUM_M4, sps->log2_max_frame_num_minus4) |
	      FIELD_PREP(SPS_POC_TYPE, sps->pic_order_cnt_type) |
	      FIELD_PREP(SPS_LOG2_MAX_POC_LSB_M4, sps->log2_max_pic_order_cnt_lsb_minus4) |
	      FIELD_PREP(SPS_NUM_REF_FRAMES, sps->max_num_ref_frames) | SPS_21;
	if (sps->flags & V4L2_H264_SPS_FLAG_DELTA_PIC_ORDER_ALWAYS_ZERO)
		val |= SPS_DELTA_POC_ZERO;
	if (sps->flags & V4L2_H264_SPS_FLAG_FRAME_MBS_ONLY)
		val |= SPS_FRAME_MBS_ONLY;
	if (sps->flags & V4L2_H264_SPS_FLAG_MB_ADAPTIVE_FRAME_FIELD)
		val |= SPS_MBAFF;
	if (sps->flags & V4L2_H264_SPS_FLAG_DIRECT_8X8_INFERENCE)
		val |= SPS_DIRECT_8X8;
	wr(inst, VDEC_AD, AVLD_SPS, val);
	wr(inst, VDEC_TOP, VLDTOP_PIC_MB_SIZE_M1,
	   sps->pic_height_in_map_units_minus1 << 16 | sps->pic_width_in_mbs_minus1);

	val = FIELD_PREP(PPS1_WEIGHTED_BIPRED, pps->weighted_bipred_idc) |
	      FIELD_PREP(PPS1_INIT_QP_M26, pps->pic_init_qp_minus26) |
	      FIELD_PREP(PPS1_CHROMA_QP_OFFSET, pps->chroma_qp_index_offset) |
	      FIELD_PREP(PPS1_CHROMA_QP_OFFSET2, pps->second_chroma_qp_index_offset);
	if (pps->flags & V4L2_H264_PPS_FLAG_ENTROPY_CODING_MODE)
		val |= PPS1_ENTROPY;
	if (pps->flags & V4L2_H264_PPS_FLAG_BOTTOM_FIELD_PIC_ORDER_IN_FRAME_PRESENT)
		val |= PPS1_BOTTOM_FIELD_POC;
	if (pps->flags & V4L2_H264_PPS_FLAG_WEIGHTED_PRED)
		val |= PPS1_WEIGHTED_PRED;
	if (pps->flags & V4L2_H264_PPS_FLAG_DEBLOCKING_FILTER_CONTROL_PRESENT)
		val |= PPS1_DEBLOCK_CTRL;
	if (pps->flags & V4L2_H264_PPS_FLAG_CONSTRAINED_INTRA_PRED)
		val |= PPS1_CONSTR_INTRA;
	if (pps->flags & V4L2_H264_PPS_FLAG_TRANSFORM_8X8_MODE)
		val |= PPS1_TRANSFORM_8X8;
	wr(inst, VDEC_AD, AVLD_PPS_1, val);

	val = FIELD_PREP(PPS2_NUM_REF_L0_M1, pps->num_ref_idx_l0_default_active_minus1) |
	      FIELD_PREP(PPS2_NUM_REF_L1_M1, pps->num_ref_idx_l1_default_active_minus1);
	if (matrix)
		val |= PPS2_SCALING_LISTS | PPS2_SCALING_MATRIX;
	wr(inst, VDEC_AD, AVLD_PPS_2, val);

	rmw(inst, VDEC_AD, AVLD_PIC_SIZE, GENMASK(16, 0), sh->first_mb & GENMASK(12, 0));
	val = FIELD_PREP(SHDR1_SLICE_TYPE, sh->slice_type) |
	      FIELD_PREP(SHDR1_NUM_REF_L0_M1, sh->num_ref_idx_l0_minus1) |
	      FIELD_PREP(SHDR1_NUM_REF_L1_M1, sh->num_ref_idx_l1_minus1);
	if (sh->field_pic)
		val |= SHDR1_FIELD_PIC;
	if (sh->bottom_field)
		val |= SHDR1_BOTTOM_FIELD;
	if (sh->direct_spatial)
		val |= SHDR1_DIRECT_SPATIAL;
	rmw(inst, VDEC_AD, AVLD_SHDR_1, GENMASK(31, 13), val);
}

/* ------------------------------------------------------------ slice header */

static int vdec_h264_hw_wait_cmd(struct vdec_h264_hw_inst *inst, u32 off)
{
	u32 val;

	wr(inst, VDEC_AD, off, 1);
	return readl_poll_timeout_atomic(reg(inst, VDEC_AD) + off, val, val, 1, 10000);
}

/*
 * Read the first slice header through the hardware bit reader (7.3.3). The
 * reference lists and parameter sets are programmed where the header reaches
 * ref_pic_list_modification(), which the hardware then parses itself, like
 * pred_weight_table().
 */
static int vdec_h264_hw_parse_slice(struct vdec_h264_hw_inst *inst, u32 hdr,
				    struct vdec_h264_hw_slice *sh)
{
	const struct v4l2_ctrl_h264_sps *sps = inst->sps;
	const struct v4l2_ctrl_h264_pps *pps = inst->pps;
	u32 st, first_mbs;
	int ret;

	memset(sh, 0, sizeof(*sh));
	sh->nal_ref_idc = (hdr >> 5) & 3;
	sh->nal_type = hdr & 0x1f;
	sh->first_mb = ue(inst);
	sh->slice_type = ue(inst);
	st = sh->slice_type % 5;
	/* first_mb_in_slice counts macroblock pairs in MBAFF frames */
	first_mbs = (sps->pic_width_in_mbs_minus1 + 1) * inst->frame_mb_h;
	if (inst->field || inst->mbaff)
		first_mbs /= 2;
	if (sh->first_mb >= first_mbs || sh->slice_type > 9 || st == SLICE_SP ||
	    st == SLICE_SI) {
		mtk_vdec_err(inst->ctx, "unsupported slice: first_mb %u type %u",
			     sh->first_mb, sh->slice_type);
		return -EINVAL;
	}
	if (ue(inst) != pps->pic_parameter_set_id)
		mtk_vdec_debug(inst->ctx, "slice refers to another PPS");
	if (sps->flags & V4L2_H264_SPS_FLAG_SEPARATE_COLOUR_PLANE)
		bits(inst, 2);
	sh->frame_num = bits(inst, sps->log2_max_frame_num_minus4 + 4);
	if (!(sps->flags & V4L2_H264_SPS_FLAG_FRAME_MBS_ONLY)) {
		sh->field_pic = bits(inst, 1);
		if (sh->field_pic)
			sh->bottom_field = bits(inst, 1);
	}
	if (sh->field_pic != inst->field || sh->bottom_field != inst->bottom) {
		mtk_vdec_err(inst->ctx, "slice header and decode parameters disagree on the field");
		return -EINVAL;
	}
	if (sh->nal_type == NAL_IDR_SLICE)
		ue(inst);	/* idr_pic_id */
	if (sps->pic_order_cnt_type == 0) {
		bits(inst, sps->log2_max_pic_order_cnt_lsb_minus4 + 4);
		if (pps->flags & V4L2_H264_PPS_FLAG_BOTTOM_FIELD_PIC_ORDER_IN_FRAME_PRESENT &&
		    !sh->field_pic)
			se(inst);
	} else if (sps->pic_order_cnt_type == 1 &&
		   !(sps->flags & V4L2_H264_SPS_FLAG_DELTA_PIC_ORDER_ALWAYS_ZERO)) {
		se(inst);
		if (pps->flags & V4L2_H264_PPS_FLAG_BOTTOM_FIELD_PIC_ORDER_IN_FRAME_PRESENT &&
		    !sh->field_pic)
			se(inst);
	}
	if (pps->flags & V4L2_H264_PPS_FLAG_REDUNDANT_PIC_CNT_PRESENT)
		ue(inst);
	if (st == SLICE_B)
		sh->direct_spatial = bits(inst, 1);
	sh->num_ref_idx_l0_minus1 = pps->num_ref_idx_l0_default_active_minus1;
	sh->num_ref_idx_l1_minus1 = st == SLICE_B ?
				    pps->num_ref_idx_l1_default_active_minus1 : 0;
	if (st == SLICE_P || st == SLICE_B) {
		if (bits(inst, 1)) {
			sh->num_ref_idx_l0_minus1 = ue(inst);
			if (st == SLICE_B)
				sh->num_ref_idx_l1_minus1 = ue(inst);
		}
		if (sh->num_ref_idx_l0_minus1 > 31 || sh->num_ref_idx_l1_minus1 > 31)
			return -EINVAL;
	}

	vdec_h264_hw_write_lists(inst);
	vdec_h264_hw_write_param_sets(inst, sh);

	if (st != SLICE_I) {
		ret = vdec_h264_hw_wait_cmd(inst, AVLD_RPL_REORD);
		if (ret) {
			mtk_vdec_err(inst->ctx, "reference list modification timeout");
			return ret;
		}
	}
	if ((pps->flags & V4L2_H264_PPS_FLAG_WEIGHTED_PRED && st == SLICE_P) ||
	    (pps->weighted_bipred_idc == 1 && st == SLICE_B)) {
		rmw(inst, VDEC_MISC, MISC_LAT_BUF_BYPASS, 0, BIT(0));
		ret = vdec_h264_hw_wait_cmd(inst, AVLD_WEIGHT_PRED_TBL);
		if (ret) {
			mtk_vdec_err(inst->ctx, "prediction weight table timeout");
			return ret;
		}
	}

	if (sh->nal_ref_idc) {	/* dec_ref_pic_marking() */
		if (sh->nal_type == NAL_IDR_SLICE) {
			bits(inst, 2);
		} else if (bits(inst, 1)) {
			unsigned int n;
			u32 op;

			for (n = 0; n < 66; n++) {
				op = ue(inst);
				if (!op)
					break;
				if (op == 1 || op == 2 || op == 3 || op == 6)
					ue(inst);
				if (op == 3)
					ue(inst);
				if (op == 4)
					ue(inst);
			}
		}
	}
	if (pps->flags & V4L2_H264_PPS_FLAG_ENTROPY_CODING_MODE && st != SLICE_I)
		sh->cabac_init_idc = ue(inst);
	sh->qp_delta = se(inst);
	if (pps->flags & V4L2_H264_PPS_FLAG_DEBLOCKING_FILTER_CONTROL_PRESENT) {
		sh->disable_deblocking = ue(inst);
		if (sh->disable_deblocking != 1) {
			sh->alpha_div2 = se(inst);
			sh->beta_div2 = se(inst);
		}
	}
	return 0;
}

/* ------------------------------------------------------------ picture */

static void vdec_h264_hw_start(struct vdec_h264_hw_inst *inst,
			       const struct vdec_h264_hw_slice *sh,
			       dma_addr_t y, dma_addr_t c, dma_addr_t mv)
{
	const struct v4l2_ctrl_h264_sps *sps = inst->sps;
	u32 mb_w = sps->pic_width_in_mbs_minus1 + 1;
	/* the picture: a frame, or one field of it (every other line) */
	u32 mb_h = inst->field ? inst->frame_mb_h / 2 : inst->frame_mb_h;
	u32 w = mb_w * 16, h = inst->frame_mb_h * 16;
	/* MM21 rows of the CAPTURE buffers, in macroblocks */
	u32 stride_mb = inst->ctx->picinfo.buf_w / 16;
	u32 val;

	wr(inst, VDEC_CM, MC_ADDRSWAP, 0);
	wr(inst, VDEC_TOP, VLDTOP_BUSY_THRESHOLD, 0xffffffff);
	wr(inst, VDEC_CM, MC_UMV_PIC_WIDTH, w);
	wr(inst, VDEC_CM, MC_UMV_PIC_HEIGHT, h);
	wr(inst, VDEC_MISC, MISC_04, 0x10);
	wr(inst, VDEC_TOP, VLDTOP_PIC_PIX_SIZE, h << 16 | w);
	wr(inst, VDEC_TOP, VLDTOP_BIT_DEPTH, sps->bit_depth_chroma_minus8 << 4 |
	   sps->bit_depth_luma_minus8);
	vdec_hw_out_depth(inst->ctx, sps->bit_depth_luma_minus8, false);
	wr(inst, VDEC_AD, AVLD_ERR_MASK, 0x7fffbcb7);
	wr(inst, VDEC_AD, AVLD_ERR_MASK2, 0x7fffbcb7);

	/* deblocked output through the post-processor */
	vdec_hw_pp_out(inst->ctx, lower_32_bits(y), lower_32_bits(c), stride_mb, mb_w, mb_h);
	wr(inst, VDEC_CM, MC_PP_DBLK_MODE, 3);
	wr(inst, VDEC_CM, MC_MODE_CTL, BIT(17));
	wr(inst, VDEC_CM, MC_Y_OUT_ADDR, lower_32_bits(y));
	wr(inst, VDEC_CM, MC_CBCR_OFFSET, lower_32_bits(c) - lower_32_bits(y));
	wr(inst, VDEC_CM, MC_PIC_W_MB, stride_mb);	/* reference stride */
	/*
	 * Chroma planes are separate buffers: take reference chroma from the
	 * C address tables, not from luma + MC_CBCR_OFFSET.
	 */
	rmw(inst, VDEC_CM, MC_YC_SEP, 0, MC_YC_SEP_EN);

	wr(inst, VDEC_AD, AVLD_RM03R, 0xf900a03b);
	wr(inst, VDEC_AD, AVLD_2D0, 0x8009101);
	wr(inst, VDEC_AD, AVLD_2B4, 0xffffffff);
	wr(inst, VDEC_AD, AVLD_2B8, 0xffffffff);
	wr(inst, VDEC_AV, AMV_WR_ADDR,
	   (lower_32_bits(mv) >> 4) + (inst->bottom ? MV_BOTTOM_FIELD : 0));

	val = FIELD_PREP(SHDR2_QP_DELTA, sh->qp_delta) |
	      FIELD_PREP(SHDR2_DISABLE_DEBLOCK, sh->disable_deblocking) |
	      FIELD_PREP(SHDR2_ALPHA_DIV2, sh->alpha_div2) |
	      FIELD_PREP(SHDR2_BETA_DIV2, sh->beta_div2) |
	      FIELD_PREP(SHDR2_NAL_REF_IDC, sh->nal_ref_idc) |
	      FIELD_PREP(SHDR2_CABAC_INIT_IDC, sh->cabac_init_idc);
	if (sh->nal_type == NAL_IDR_SLICE)
		val |= SHDR2_IDR;
	wr(inst, VDEC_AD, AVLD_SHDR_2, val);
	if (inst->pps->flags & V4L2_H264_PPS_FLAG_ENTROPY_CODING_MODE)
		wr(inst, VDEC_AD, AVLD_INIT_CTX_SRAM, 1);

	rmw(inst, VDEC_CM, MC_MODE_CTL, 0, BIT(12));
	rmw(inst, VDEC_CM, MC_920, 0, BIT(24));
	/* the MC reads MM21 references */
	rmw(inst, VDEC_CM, MC_NBM_CTRL, MC_NBM_LAYOUT, MC_NBM_LAYOUT_MM21);
	if (w < 176)
		rmw(inst, VDEC_MISC, MISC_LAT_BUF_BYPASS, 0, BIT(0));
	else
		rmw(inst, VDEC_MISC, MISC_LAT_BUF_BYPASS, BIT(0), 0);
	wr(inst, VDEC_TOP, VLDTOP_TOTAL_MBS, mb_w * mb_h);
	wr(inst, VDEC_TOP, VLDTOP_TIMEOUT_THD, 0xffffffff);
	wr(inst, VDEC_CM, MC_VLD_WRAPPER, lower_32_bits(inst->vld_wrap.dma_addr));
	wr(inst, VDEC_CM, MC_PP_WRAPPER, lower_32_bits(inst->pp_wrap.dma_addr));
	wr(inst, VDEC_AD, AVLD_2D0, 0x8001201);
	wr(inst, VDEC_AD, AVLD_2D4, 0x204008);
	if (w * h > 0x1fe000)
		wr(inst, VDEC_MISC, MISC_160, 0x1eff10);
	rmw(inst, VDEC_PP, PP_B80, 0, BIT(12));

	inst->ctx->int_cond[MTK_VDEC_CORE] = 0;
	wr(inst, VDEC_AD, AVLD_PROC, 1);
}

static bool vdec_h264_hw_done(struct mtk_vcodec_dec_ctx *ctx)
{
	return vdec_hw_rd(ctx, VDEC_AD, AVLD_STATE) & AVLD_STATE_PIC_FINISH;
}

static int vdec_h264_hw_decode(void *h_vdec, struct mtk_vcodec_mem *bs,
			       struct vdec_fb *unused, bool *res_chg)
{
	struct vdec_h264_hw_inst *inst = h_vdec;
	struct mtk_vcodec_dec_ctx *ctx = inst->ctx;
	struct mtk_video_dec_buf *src, *dst;
	struct vdec_h264_hw_slice sh;
	struct vdec_h264_hw_ref cur = {};
	struct vdec_h264_hw_buf_info *info;
	struct vb2_buffer *dst_vb;
	struct vdec_fb *fb;
	u32 sa, ea, val, hdr;
	u32 w, h;
	bool second_field;
	int ret;

	*res_chg = false;
	if (!bs)	/* flush: nothing is held back */
		return 0;

	inst->sps = mtk_vdec_h264_get_ctrl_ptr(ctx, V4L2_CID_STATELESS_H264_SPS);
	inst->pps = mtk_vdec_h264_get_ctrl_ptr(ctx, V4L2_CID_STATELESS_H264_PPS);
	inst->dec = mtk_vdec_h264_get_ctrl_ptr(ctx, V4L2_CID_STATELESS_H264_DECODE_PARAMS);
	if (IS_ERR(inst->sps) || IS_ERR(inst->pps) || IS_ERR(inst->dec))
		return -EINVAL;

	/* the CAPTURE format must have the stream's bit depth */
	if (!!inst->sps->bit_depth_luma_minus8 != ctx->is_10bit_bitstream) {
		mtk_vdec_err(ctx, "bit depth doesn't match the CAPTURE format");
		return -EINVAL;
	}
	inst->field = inst->dec->flags & V4L2_H264_DECODE_PARAM_FLAG_FIELD_PIC;
	inst->bottom = inst->field && inst->dec->flags & V4L2_H264_DECODE_PARAM_FLAG_BOTTOM_FIELD;
	inst->mbaff = !inst->field && inst->sps->flags & V4L2_H264_SPS_FLAG_MB_ADAPTIVE_FRAME_FIELD;
	inst->frame_mb_h = (inst->sps->pic_height_in_map_units_minus1 + 1) *
			   (inst->sps->flags & V4L2_H264_SPS_FLAG_FRAME_MBS_ONLY ? 1 : 2);
	w = (inst->sps->pic_width_in_mbs_minus1 + 1) * 16;
	h = inst->frame_mb_h * 16;
	if (w > ctx->picinfo.buf_w || h > ctx->picinfo.buf_h) {
		mtk_vdec_err(ctx, "%ux%u does not fit the %ux%u buffers", w, h,
			     ctx->picinfo.buf_w, ctx->picinfo.buf_h);
		return -EINVAL;
	}
	inst->need.pitch = ctx->picinfo.buf_w;
	inst->need.height = h;
	inst->need.ten = inst->sps->bit_depth_luma_minus8;
	inst->need.mv_size = mtk_vdec_h264_get_mv_buf_size(ALIGN(w, 64), ALIGN(h, 64));

	fb = ctx->dev->vdec_pdata->get_cap_buffer(ctx);
	if (!fb)
		return -ENOMEM;
	src = container_of(bs, struct mtk_video_dec_buf, bs_buffer);
	dst = container_of(fb, struct mtk_video_dec_buf, frame_buffer);
	dst_vb = &dst->m2m_buf.vb.vb2_buf;
	v4l2_m2m_buf_copy_metadata(&src->m2m_buf.vb, &dst->m2m_buf.vb);
	if (dst_vb->index >= H264_MAX_MV_NUM)
		return -EINVAL;

	ret = vdec_hw_alloc(inst->ctx, &inst->mv_buf[dst_vb->index], inst->need.mv_size);
	if (ret)
		return ret;
	if (!vdec_hw_buf_fits(dst_vb, &inst->need, &inst->mv_buf[dst_vb->index])) {
		mtk_vdec_err(ctx, "CAPTURE buffer %u is too small", dst_vb->index);
		return -EINVAL;
	}

	/*
	 * The second field of a frame goes to the CAPTURE buffer of the first
	 * one (userspace holds it with V4L2_BUF_FLAG_M2M_HOLD_CAPTURE_BUF).
	 */
	info = &inst->buf_info[dst_vb->index];
	second_field = inst->field && info->ts == dst_vb->timestamp &&
		       info->fields == (inst->bottom ? V4L2_H264_TOP_FIELD_REF :
						       V4L2_H264_BOTTOM_FIELD_REF);
	if (!second_field) {
		/* a new picture in this buffer: its old motion vectors are gone */
		memset(inst->mv_buf[dst_vb->index].va, 0, inst->need.mv_size);
		info->ts = dst_vb->timestamp;
		info->fields = 0;
		info->para[0] = 0;
		info->para[1] = 0;
	}

	/*
	 * Monochrome (4:0:0): the hardware writes luma only, the CAPTURE
	 * format has chroma. Make it neutral.
	 */
	if (!inst->sps->chroma_format_idc && !second_field) {
		if (fb->base_c.va)
			memset(fb->base_c.va, 0x80, vdec_hw_luma_size(&inst->need) / 2);
		else
			mtk_vdec_debug(ctx, "no CPU mapping for the chroma of a 4:0:0 picture");
	}

	cur.index = dst_vb->index;
	cur.y = fb->base_y.dma_addr;
	cur.c = fb->base_c.dma_addr;
	cur.mv = inst->mv_buf[dst_vb->index].dma_addr;
	cur.para[0] = info->para[0];
	cur.para[1] = info->para[1];
	vdec_h264_hw_build_lists(inst, &cur);

	/* how this picture is decoded, for when it is a reference */
	if (!inst->field) {
		info->fields = V4L2_H264_FRAME_REF;
		info->para[0] = inst->mbaff ? REF_PARA_MBAFF : 0;
		info->para[1] = info->para[0];
	} else {
		info->fields |= inst->bottom ? V4L2_H264_BOTTOM_FIELD_REF : V4L2_H264_TOP_FIELD_REF;
		info->para[inst->bottom] = REF_PARA_FIELD_PIC;
	}

	/* the FIFO ends at the buffer's end; the hardware reads ahead */
	sa = lower_32_bits(bs->dma_addr);
	ea = sa + min_t(u32, ALIGN(bs->size + BS_TAIL, 64),
			ALIGN_DOWN(vb2_plane_size(&src->m2m_buf.vb.vb2_buf, 0), 64));

	vdec_h264_hw_reset(inst);
	ret = vdec_h264_hw_init_bs(inst, sa, ea, sa);
	if (ret)
		goto err_reset;
	ret = vdec_h264_hw_next_slice_nal(inst, &hdr);
	if (ret) {
		mtk_vdec_err(ctx, "no slice NAL unit in the bitstream");
		goto err_reset;
	}
	ret = vdec_h264_hw_parse_slice(inst, hdr, &sh);
	if (ret)
		goto err_reset;
	if (sh.first_mb)
		mtk_vdec_debug(ctx, "picture starts at macroblock %u", sh.first_mb);

	vdec_h264_hw_start(inst, &sh, fb->base_y.dma_addr, fb->base_c.dma_addr,
			   inst->mv_buf[dst_vb->index].dma_addr);

	ret = vdec_hw_wait(inst->ctx, vdec_hw_mc_pos, vdec_h264_hw_done);
	if (ret) {
		dev_err_ratelimited(&ctx->dev->plat_dev->dev,
				    "decode %s at MB (%u, %u), error %#x/%#x\n",
				    ret == -EBADMSG ? "stalled" : "timeout",
				    rd(inst, VDEC_CM, MC_MBX), rd(inst, VDEC_CM, MC_MBY),
				    rd(inst, VDEC_AD, AVLD_ERR_MSG),
				    rd(inst, VDEC_AD, AVLD_ERR_ACC));
		goto err_reset;
	}

	val = rd(inst, VDEC_AD, AVLD_ERR_ACC);
	if (val & ~BIT(14))
		mtk_vdec_debug(ctx, "decode errors %#x (message %#x)", val,
			       rd(inst, VDEC_AD, AVLD_ERR_MSG));
	return 0;

err_reset:
	vdec_h264_hw_reset(inst);
	return ret;
}

static void vdec_h264_hw_get_pic_info(struct vdec_h264_hw_inst *inst,
				      struct vdec_pic_info *pic)
{
	struct mtk_vcodec_dec_ctx *ctx = inst->ctx;

	ctx->picinfo.buf_w = ALIGN(ctx->picinfo.pic_w, VCODEC_DEC_ALIGNED_64);
	ctx->picinfo.buf_h = ALIGN(ctx->picinfo.pic_h, VCODEC_DEC_ALIGNED_64);
	ctx->picinfo.fb_sz[0] = ctx->picinfo.buf_w * ctx->picinfo.buf_h;
	if (ctx->is_10bit_bitstream)	/* MT2110R: 5 bytes for 4 pixels */
		ctx->picinfo.fb_sz[0] = ctx->picinfo.fb_sz[0] * 5 / 4;
	ctx->picinfo.fb_sz[1] = ctx->picinfo.fb_sz[0] >> 1;
	*pic = ctx->picinfo;
}

static int vdec_h264_hw_get_param(void *h_vdec, enum vdec_get_param_type type,
				  void *out)
{
	struct vdec_h264_hw_inst *inst = h_vdec;
	struct v4l2_rect *cr;

	switch (type) {
	case GET_PARAM_PIC_INFO:
		vdec_h264_hw_get_pic_info(inst, out);
		break;
	case GET_PARAM_DPB_SIZE:
		*(unsigned int *)out = V4L2_H264_NUM_DPB_ENTRIES + 1;
		break;
	case GET_PARAM_CROP_INFO:
		cr = out;
		cr->left = 0;
		cr->top = 0;
		cr->width = inst->ctx->picinfo.pic_w;
		cr->height = inst->ctx->picinfo.pic_h;
		break;
	default:
		return -EINVAL;
	}
	return 0;
}

static int vdec_h264_hw_init(struct mtk_vcodec_dec_ctx *ctx)
{
	struct vdec_h264_hw_inst *inst;
	int ret;

	inst = kzalloc_obj(*inst);
	if (!inst)
		return -ENOMEM;
	inst->ctx = ctx;

	ret = vdec_hw_alloc(inst->ctx, &inst->pred_buf, BUF_PREDICTION_SZ);
	ret = ret ?: vdec_hw_alloc(inst->ctx, &inst->vld_wrap, VLD_WRAPPER_SZ);
	ret = ret ?: vdec_hw_alloc(inst->ctx, &inst->pp_wrap, PP_WRAPPER_SZ);
	if (ret)
		goto err_free;

	ctx->drv_handle = inst;
	return 0;

err_free:
	if (inst->pred_buf.va)
		mtk_vcodec_mem_free(ctx, &inst->pred_buf);
	if (inst->vld_wrap.va)
		mtk_vcodec_mem_free(ctx, &inst->vld_wrap);
	kfree(inst);
	return ret;
}

static void vdec_h264_hw_deinit(void *h_vdec)
{
	struct vdec_h264_hw_inst *inst = h_vdec;
	unsigned int i;

	for (i = 0; i < H264_MAX_MV_NUM; i++)
		if (inst->mv_buf[i].va)
			mtk_vcodec_mem_free(inst->ctx, &inst->mv_buf[i]);
	mtk_vcodec_mem_free(inst->ctx, &inst->pp_wrap);
	mtk_vcodec_mem_free(inst->ctx, &inst->vld_wrap);
	mtk_vcodec_mem_free(inst->ctx, &inst->pred_buf);
	kfree(inst);
}

/* What the hardware decodes: 4:2:0 (or 4:0:0) at 8 or 10 bits, no FMO */
int vdec_h264_hw_try_ctrl(struct v4l2_ctrl *ctrl)
{
	const struct v4l2_ctrl_h264_sps *sps = ctrl->p_new.p_h264_sps;
	const struct v4l2_ctrl_h264_pps *pps = ctrl->p_new.p_h264_pps;

	switch (ctrl->id) {
	case V4L2_CID_STATELESS_H264_SPS:
		if (sps->chroma_format_idc > 1 ||
		    (sps->bit_depth_luma_minus8 != 0 && sps->bit_depth_luma_minus8 != 2) ||
		    sps->bit_depth_chroma_minus8 != sps->bit_depth_luma_minus8)
			return -EINVAL;
		break;
	case V4L2_CID_STATELESS_H264_PPS:
		if (pps->num_slice_groups_minus1)
			return -EINVAL;
		break;
	}
	return 0;
}

const struct vdec_common_if vdec_h264_slice_hw_if = {
	.init		= vdec_h264_hw_init,
	.decode		= vdec_h264_hw_decode,
	.get_param	= vdec_h264_hw_get_param,
	.deinit		= vdec_h264_hw_deinit,
};
