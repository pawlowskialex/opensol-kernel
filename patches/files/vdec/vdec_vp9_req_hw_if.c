// SPDX-License-Identifier: GPL-2.0
/*
 * VP9 stateless decoding without a coprocessor: the kernel programs the
 * single-core decoder of MT6789 directly.
 *
 * Software provides everything above the tile data: the uncompressed header
 * comes parsed from userspace, the forward probability updates of the
 * compressed header are applied with the v4l2-vp9 helpers and the resulting
 * probabilities uploaded into the decoder's tables. The hardware decodes the
 * tiles, from a table of their addresses and sizes, and counts the symbols;
 * the counts drive the backward adaptation, done in software.
 *
 * Blocks: VLD (bitstream reader) at the base, VLD_TOP +0x800, MC +0x1000,
 * AVC_MV +0x3000, PP +0x4000, MISC +0x5000, the second bitstream reader at
 * +0x6800 and the VP9 block at +0x8400.
 *
 * The in-memory layouts of the probability tables and of the symbol counts
 * are those of the MT8192 VP9 support (vdec_vp9_req_common.h): it is the
 * same hardware generation.
 *
 * Constants written without an explanation (to registers named after their
 * offset, error masks, mode bits) are the vendor library's values; what
 * they mean is not known.
 */

#include <linux/bitfield.h>
#include <linux/iopoll.h>
#include <linux/module.h>
#include <linux/slab.h>
#include <linux/unaligned.h>
#include <media/v4l2-mem2mem.h>
#include <media/v4l2-vp9.h>
#include <media/videobuf2-dma-contig.h>

#include "../mtk_vcodec_dec.h"
#include "../../common/mtk_vcodec_intr.h"
#include "../vdec_drv_base.h"
#include "../vdec_drv_if.h"
#include "vdec_req_hw_common.h"
#include "vdec_vp9_req_common.h"

/* VLD and the second reader (same layout) */
#define VLD_FETCH_MODE			0x140

/* VLD_TOP */
#define VLDTOP_PIC_SB_SIZE_M1		0x68
#define VLDTOP_TILE_TABLE		0xb8
#define VLDTOP_SEG_READ			0x118
#define VLDTOP_SEG_WRITE		0x11c
#define VLDTOP_SEG_PREFETCH		0x124
#define VLDTOP_WDMA_HIGH		0x188

/* MC */
#define MC_REF_Y(i)			(0xd28 + 4 * (i))	/* last, golden, altref */
#define MC_REF_C(i)			(0xd34 + 4 * (i))
#define MC_REF_STEP(i)			(0xd40 + 4 * (i))
#define MC_REF_SIZE(i)			(0xd4c + 4 * (i))
#define MC_REF_SCALE_X(i)		(0xd58 + 8 * (i))
#define MC_REF_SCALE_Y(i)		(0xd5c + 8 * (i))
#define MC_REF_PITCH(i)			(0xd70 + 4 * (i))
#define MC_REF_MAX_BLK			0xd7c
#define MC_REF_SCALED			0xd80
#define MC_MI_SIZE			0xd88

/* AVC_MV */
#define AMV_VP9_RD_ADDR			0x3c0
#define AMV_VP9_PREV_MVS		0x3c4

/* PP */
#define PP_VP9_LF			0xd8
#define PP_VP9_LF_REF_DELTAS		0xdc
#define PP_VP9_LF_MODE_DELTAS		0xe0
#define PP_VP9_LF_SEG			0xe4
#define PP_VP9_LF_SEG_DATA(i)		(0xe8 + 4 * (i))
#define PP_VP9_SIZE			0xf0
#define PP_IQ_WRITE			0x504
#define PP_LOSSLESS			0x9c0

/* MISC */
#define MISC_INT_CFG			0xa4

/* VP9 block */
#define VP9_BARL			0x00	/* + 4 * n: peek, then shift n */
#define VP9_MODE			0xa4
#define VP9_FRAME			0xa8
#define VP9_SEG_FEATURES		0xac
#define VP9_REF_MODE			0xb0
#define VP9_TX_MODE			0xb4
#define VP9_START			0xb8
#define VP9_FSM				0xbc
#define VP9_TILES			0xc4
#define VP9_TILE_SRAM_ADDR		0x100
#define VP9_TILE_SRAM_DATA		0x104
#define VP9_BIT_COUNT			0x138
#define VP9_BIT_COUNT_RESET		0x144
#define VP9_ERROR			0x15c
#define VP9_PROB_A_ADDR			0x198
#define VP9_PROB_A_DATA			0x19c
#define VP9_PROB_B_ADDR			0x1a0
#define VP9_PROB_B_DATA			0x1a4
#define VP9_PROB_WRITE			BIT(16)
#define VP9_COUNT_CLEAR			0x1a8
#define VP9_WDMA_SEL			0x1dc
#define VP9_WDMA_ADDR			0x1e0
#define VP9_WDMA_START			0x1e8
#define VP9_WDMA_DONE			0x1ec
#define VP9_SEG_TREE_PROBS(i)		(0x1f0 + 4 * (i))
#define VP9_SEG_PRED_PROBS		0x1f8

#define VP9_FRAME_INTER			BIT(0)
#define VP9_FRAME_INTRA_ONLY		BIT(1)
#define VP9_FRAME_LOSSLESS		BIT(2)
#define VP9_FRAME_PARALLEL		BIT(3)
#define VP9_FRAME_ERROR_RES		BIT(4)
#define VP9_FRAME_SEG_ENABLED		BIT(8)
#define VP9_FRAME_SEG_UPDATE_MAP	BIT(9)
#define VP9_FRAME_SEG_TEMPORAL		BIT(10)
#define VP9_FRAME_INTERP		GENMASK(26, 24)
#define VP9_FRAME_HIGH_PREC_MV		BIT(31)

#define REF_SCALE_SHIFT			14
#define REF_NO_SCALE			BIT(REF_SCALE_SHIFT)
#define MAX_TILES_IN_SRAM		8
#define TILE_TABLE_SZ			4096
#define COUNTS_SZ			sizeof(struct vdec_vp9_slice_frame_counts)
#define BS_TAIL				0x200
#define VP9_DPB_SIZE			9
#define VP9_MAX_W			4096
#define VP9_MAX_AREA			(4096 * 2304)
#define VP9_SB_MV_SZ			1152

/* VP9 spec, 8.6.1, 8-bit */
static const u16 vp9_dc_q[256] = {
	4, 8, 8, 9, 10, 11, 12, 12, 13, 14, 15, 16,
	17, 18, 19, 19, 20, 21, 22, 23, 24, 25, 26, 26,
	27, 28, 29, 30, 31, 32, 32, 33, 34, 35, 36, 37,
	38, 38, 39, 40, 41, 42, 43, 43, 44, 45, 46, 47,
	48, 48, 49, 50, 51, 52, 53, 53, 54, 55, 56, 57,
	57, 58, 59, 60, 61, 62, 62, 63, 64, 65, 66, 66,
	67, 68, 69, 70, 70, 71, 72, 73, 74, 74, 75, 76,
	77, 78, 78, 79, 80, 81, 81, 82, 83, 84, 85, 85,
	87, 88, 90, 92, 93, 95, 96, 98, 99, 101, 102, 104,
	105, 107, 108, 110, 111, 113, 114, 116, 117, 118, 120, 121,
	123, 125, 127, 129, 131, 134, 136, 138, 140, 142, 144, 146,
	148, 150, 152, 154, 156, 158, 161, 164, 166, 169, 172, 174,
	177, 180, 182, 185, 187, 190, 192, 195, 199, 202, 205, 208,
	211, 214, 217, 220, 223, 226, 230, 233, 237, 240, 243, 247,
	250, 253, 257, 261, 265, 269, 272, 276, 280, 284, 288, 292,
	296, 300, 304, 309, 313, 317, 322, 326, 330, 335, 340, 344,
	349, 354, 359, 364, 369, 374, 379, 384, 389, 395, 400, 406,
	411, 417, 423, 429, 435, 441, 447, 454, 461, 467, 475, 482,
	489, 497, 505, 513, 522, 530, 539, 549, 559, 569, 579, 590,
	602, 614, 626, 640, 654, 668, 684, 700, 717, 736, 755, 775,
	796, 819, 843, 869, 896, 925, 955, 988, 1022, 1058, 1098, 1139,
	1184, 1232, 1282, 1336,
};

/* VP9 spec, 8.6.1, 8-bit */
static const u16 vp9_ac_q[256] = {
	4, 8, 9, 10, 11, 12, 13, 14, 15, 16, 17, 18,
	19, 20, 21, 22, 23, 24, 25, 26, 27, 28, 29, 30,
	31, 32, 33, 34, 35, 36, 37, 38, 39, 40, 41, 42,
	43, 44, 45, 46, 47, 48, 49, 50, 51, 52, 53, 54,
	55, 56, 57, 58, 59, 60, 61, 62, 63, 64, 65, 66,
	67, 68, 69, 70, 71, 72, 73, 74, 75, 76, 77, 78,
	79, 80, 81, 82, 83, 84, 85, 86, 87, 88, 89, 90,
	91, 92, 93, 94, 95, 96, 97, 98, 99, 100, 101, 102,
	104, 106, 108, 110, 112, 114, 116, 118, 120, 122, 124, 126,
	128, 130, 132, 134, 136, 138, 140, 142, 144, 146, 148, 150,
	152, 155, 158, 161, 164, 167, 170, 173, 176, 179, 182, 185,
	188, 191, 194, 197, 200, 203, 207, 211, 215, 219, 223, 227,
	231, 235, 239, 243, 247, 251, 255, 260, 265, 270, 275, 280,
	285, 290, 295, 300, 305, 311, 317, 323, 329, 335, 341, 347,
	353, 359, 366, 373, 380, 387, 394, 401, 408, 416, 424, 432,
	440, 448, 456, 465, 474, 483, 492, 501, 510, 520, 530, 540,
	550, 560, 571, 582, 593, 604, 615, 627, 639, 651, 663, 676,
	689, 702, 715, 729, 743, 757, 771, 786, 801, 816, 832, 848,
	864, 881, 898, 915, 933, 951, 969, 988, 1007, 1026, 1046, 1066,
	1087, 1108, 1129, 1151, 1173, 1196, 1219, 1243, 1267, 1292, 1317, 1343,
	1369, 1396, 1423, 1451, 1479, 1508, 1537, 1567, 1597, 1628, 1660, 1692,
	1725, 1759, 1793, 1828,
};

/* VP9 spec, 8.6.1, 10-bit */
static const u16 vp9_dc_q10[256] = {
	4, 9, 10, 13, 15, 17, 20, 22, 25, 28, 31, 34,
	37, 40, 43, 47, 50, 53, 57, 60, 64, 68, 71, 75,
	78, 82, 86, 90, 93, 97, 101, 105, 109, 113, 116, 120,
	124, 128, 132, 136, 140, 143, 147, 151, 155, 159, 163, 166,
	170, 174, 178, 182, 185, 189, 193, 197, 200, 204, 208, 212,
	215, 219, 223, 226, 230, 233, 237, 241, 244, 248, 251, 255,
	259, 262, 266, 269, 273, 276, 280, 283, 287, 290, 293, 297,
	300, 304, 307, 310, 314, 317, 321, 324, 327, 331, 334, 337,
	343, 350, 356, 362, 369, 375, 381, 387, 394, 400, 406, 412,
	418, 424, 430, 436, 442, 448, 454, 460, 466, 472, 478, 484,
	490, 499, 507, 516, 525, 533, 542, 550, 559, 567, 576, 584,
	592, 601, 609, 617, 625, 634, 644, 655, 666, 676, 687, 698,
	708, 718, 729, 739, 749, 759, 770, 782, 795, 807, 819, 831,
	844, 856, 868, 880, 891, 906, 920, 933, 947, 961, 975, 988,
	1001, 1015, 1030, 1045, 1061, 1076, 1090, 1105, 1120, 1137, 1153, 1170,
	1186, 1202, 1218, 1236, 1253, 1271, 1288, 1306, 1323, 1342, 1361, 1379,
	1398, 1416, 1436, 1456, 1476, 1496, 1516, 1537, 1559, 1580, 1601, 1624,
	1647, 1670, 1692, 1717, 1741, 1766, 1791, 1817, 1844, 1871, 1900, 1929,
	1958, 1990, 2021, 2054, 2088, 2123, 2159, 2197, 2236, 2276, 2319, 2363,
	2410, 2458, 2508, 2561, 2616, 2675, 2737, 2802, 2871, 2944, 3020, 3102,
	3188, 3280, 3375, 3478, 3586, 3702, 3823, 3953, 4089, 4236, 4394, 4559,
	4737, 4929, 5130, 5347,
};

/* VP9 spec, 8.6.1, 10-bit */
static const u16 vp9_ac_q10[256] = {
	4, 9, 11, 13, 16, 18, 21, 24, 27, 30, 33, 37,
	40, 44, 48, 51, 55, 59, 63, 67, 71, 75, 79, 83,
	88, 92, 96, 100, 105, 109, 114, 118, 122, 127, 131, 136,
	140, 145, 149, 154, 158, 163, 168, 172, 177, 181, 186, 190,
	195, 199, 204, 208, 213, 217, 222, 226, 231, 235, 240, 244,
	249, 253, 258, 262, 267, 271, 275, 280, 284, 289, 293, 297,
	302, 306, 311, 315, 319, 324, 328, 332, 337, 341, 345, 349,
	354, 358, 362, 367, 371, 375, 379, 384, 388, 392, 396, 401,
	409, 417, 425, 433, 441, 449, 458, 466, 474, 482, 490, 498,
	506, 514, 523, 531, 539, 547, 555, 563, 571, 579, 588, 596,
	604, 616, 628, 640, 652, 664, 676, 688, 700, 713, 725, 737,
	749, 761, 773, 785, 797, 809, 825, 841, 857, 873, 889, 905,
	922, 938, 954, 970, 986, 1002, 1018, 1038, 1058, 1078, 1098, 1118,
	1138, 1158, 1178, 1198, 1218, 1242, 1266, 1290, 1314, 1338, 1362, 1386,
	1411, 1435, 1463, 1491, 1519, 1547, 1575, 1603, 1631, 1663, 1695, 1727,
	1759, 1791, 1823, 1859, 1895, 1931, 1967, 2003, 2039, 2079, 2119, 2159,
	2199, 2239, 2283, 2327, 2371, 2415, 2459, 2507, 2555, 2603, 2651, 2703,
	2755, 2807, 2859, 2915, 2971, 3027, 3083, 3143, 3203, 3263, 3327, 3391,
	3455, 3523, 3591, 3659, 3731, 3803, 3876, 3952, 4028, 4104, 4184, 4264,
	4348, 4432, 4516, 4604, 4692, 4784, 4876, 4972, 5068, 5168, 5268, 5372,
	5476, 5584, 5692, 5804, 5916, 6032, 6148, 6268, 6388, 6512, 6640, 6768,
	6900, 7036, 7172, 7312,
};

struct vdec_vp9_hw_buf_info {
	u64 ts;
	u16 width;
	u16 height;
	u16 stride;
};

/**
 * struct vdec_vp9_hw_inst - instance of the firmware-less VP9 decoder
 * @ctx: v4l2 context
 * @mv: motion vectors of the last decoded frame
 * @seg: segment map of the last decoded frame
 * @tiles: tile table, when the tiles don't fit the SRAM
 * @counts: symbol counts of the last decoded frame
 * @frame_ctx: the four probability contexts
 * @probs: probabilities of the frame being decoded
 * @hw_probs: @probs in the hardware layout
 * @counts_map: what @counts maps to for the helpers
 * @counts_helper: @counts for the helpers
 * @buf_info: per CAPTURE buffer, the size of its frame
 * @ten: the frame being decoded has 10 bits per sample
 * @fctx_idx: frame context of the frame being decoded
 * @last: the previously decoded frame (size, flags), @last_valid if any
 * @last_valid: see @last
 */
struct vdec_vp9_hw_inst {
	struct mtk_vcodec_dec_ctx *ctx;
	struct mtk_vcodec_mem mv;
	struct mtk_vcodec_mem seg;
	struct mtk_vcodec_mem tiles;
	struct mtk_vcodec_mem counts;
	struct v4l2_vp9_frame_context frame_ctx[4];
	struct v4l2_vp9_frame_context probs;
	struct vdec_vp9_slice_frame_ctx hw_probs;
	struct vdec_vp9_slice_counts_map counts_map;
	struct v4l2_vp9_frame_symbol_counts counts_helper;
	struct vdec_vp9_hw_buf_info buf_info[VB2_MAX_FRAME];
	bool ten;
	unsigned int fctx_idx;
	struct {
		u32 flags;
		u16 width;
		u16 height;
	} last;
	bool last_valid;
};

static void __iomem *reg(struct vdec_vp9_hw_inst *inst, int blk)
{
	return vdec_hw_reg(inst->ctx, blk);
}

static u32 rd(struct vdec_vp9_hw_inst *inst, int blk, u32 off)
{
	return vdec_hw_rd(inst->ctx, blk, off);
}

static void wr(struct vdec_vp9_hw_inst *inst, int blk, u32 off, u32 val)
{
	vdec_hw_wr(inst->ctx, blk, off, val);
}

static void rmw(struct vdec_vp9_hw_inst *inst, int blk, u32 off, u32 clr, u32 set)
{
	vdec_hw_rmw(inst->ctx, blk, off, clr, set);
}

static unsigned int qi(int q)
{
	return clamp(q, 0, 255);
}

/* ------------------------------------------------------------ probabilities */

static void vdec_vp9_hw_write_words(struct vdec_vp9_hw_inst *inst, u32 data_reg,
				    const void *src, unsigned int words)
{
	const u8 *b = src;
	unsigned int i;

	for (i = 0; i < words; i++, b += 4)
		wr(inst, VDEC_HWG, data_reg, b[0] | b[1] << 8 | b[2] << 16 | b[3] << 24);
}

/*
 * The hardware holds the probabilities in two SRAMs: the coefficient
 * probabilities in rows 0-95 (16 bytes in SRAM A, 4 in B), the others in
 * rows 96-127. SRAM A has 128 rows of 16 bytes, SRAM B 128 rows of 4; both
 * ports auto-increment. A rows 104-105 and 126-127 and B row 127 aren't
 * probabilities: leave them alone, as the vendor code does.
 */
static void vdec_vp9_hw_write_probs(struct vdec_vp9_hw_inst *inst)
{
	const struct vdec_vp9_slice_frame_ctx *h = &inst->hw_probs;
	const u8 *a_tail = h->y_mode_prob[0];
	const u8 *b_tail = h->partition_prob[0];
	unsigned int r;

	vdec_vp9_slice_helper_map_framectx(&inst->probs, &inst->hw_probs);

	wr(inst, VDEC_HWG, VP9_PROB_A_ADDR, VP9_PROB_WRITE | 0);
	wr(inst, VDEC_HWG, VP9_PROB_B_ADDR, VP9_PROB_WRITE | 0);
	for (r = 0; r < 96; r++) {
		const u8 *rec = (const u8 *)&h->coef_probs[0][0][0][0] + 20 * r;

		vdec_vp9_hw_write_words(inst, VP9_PROB_A_DATA, rec, 4);
		vdec_vp9_hw_write_words(inst, VP9_PROB_B_DATA, rec + 16, 1);
	}
	/* A rows 96-103, 106-125 */
	vdec_vp9_hw_write_words(inst, VP9_PROB_A_DATA, a_tail, 4 * 8);
	wr(inst, VDEC_HWG, VP9_PROB_A_ADDR, VP9_PROB_WRITE | 4 * 106);
	vdec_vp9_hw_write_words(inst, VP9_PROB_A_DATA, a_tail + 16 * 10, 4 * 20);
	/* B rows 96-126 */
	vdec_vp9_hw_write_words(inst, VP9_PROB_B_DATA, b_tail, 31);
}

/* 6.1.2 refresh_probs(), as rkvdec does it */
static int vdec_vp9_hw_refresh_probs(struct vdec_vp9_hw_inst *inst,
				     const struct v4l2_ctrl_vp9_frame *f, u8 tx_mode)
{
	struct v4l2_vp9_frame_context *probs = &inst->probs;
	bool intra = f->flags & (V4L2_VP9_FRAME_FLAG_KEY_FRAME | V4L2_VP9_FRAME_FLAG_INTRA_ONLY);
	struct v4l2_vp9_frame_symbol_counts *counts = &inst->counts_helper;
	u32 val;

	if (!(f->flags & V4L2_VP9_FRAME_FLAG_REFRESH_FRAME_CTX))
		return 0;

	if (!(f->flags & V4L2_VP9_FRAME_FLAG_PARALLEL_DEC_MODE)) {
		u8 tx8[2][1], tx16[2][2], tx32[2][3], skip[3];

		wr(inst, VDEC_TOP, VLDTOP_WDMA_HIGH, 0);
		wr(inst, VDEC_HWG, VP9_WDMA_SEL, 1);
		wr(inst, VDEC_HWG, VP9_WDMA_ADDR, lower_32_bits(inst->counts.dma_addr));
		wr(inst, VDEC_HWG, VP9_WDMA_START, 1);
		if (readl_poll_timeout(reg(inst, VDEC_HWG) + VP9_WDMA_DONE, val, val & BIT(0),
				       1, 10000)) {
			mtk_vdec_err(inst->ctx, "symbol count read-out timeout");
			return -ETIMEDOUT;
		}

		/* intra frames keep their forward-updated tx and skip probabilities */
		if (intra) {
			memcpy(tx8, probs->tx8, sizeof(tx8));
			memcpy(tx16, probs->tx16, sizeof(tx16));
			memcpy(tx32, probs->tx32, sizeof(tx32));
			memcpy(skip, probs->skip, sizeof(skip));
		}
		*probs = inst->frame_ctx[inst->fctx_idx];
		if (intra) {
			memcpy(probs->tx8, tx8, sizeof(tx8));
			memcpy(probs->tx16, tx16, sizeof(tx16));
			memcpy(probs->tx32, tx32, sizeof(tx32));
			memcpy(probs->skip, skip, sizeof(skip));
		}

		vdec_vp9_slice_counts_map_helper(&inst->counts_map, inst->counts.va, counts);
		v4l2_vp9_adapt_coef_probs(probs, counts,
					  !inst->last_valid ||
					  inst->last.flags & V4L2_VP9_FRAME_FLAG_KEY_FRAME,
					  intra);
		if (!intra)
			v4l2_vp9_adapt_noncoef_probs(probs, counts, f->reference_mode,
						     f->interpolation_filter, tx_mode, f->flags);
	}
	inst->frame_ctx[inst->fctx_idx] = *probs;
	return 0;
}

/* ------------------------------------------------------------ hardware setup */

/* the vendor library's sub-block power-down and clock values for VP9 */
static const struct vdec_hw_power vdec_vp9_hw_power = {
	.pdn = { 0xfdff, 0x71e31182, 0xfffff041 },
	.clk_sel = 2,
};

static void vdec_vp9_hw_reset(struct vdec_vp9_hw_inst *inst)
{
	u32 val;

	vdec_hw_reset(inst->ctx, &vdec_vp9_hw_power, VDEC_LD);
	wr(inst, VDEC_MISC, MISC_04, 3);
	wr(inst, VDEC_HWG, VP9_MODE, 1);
	wr(inst, VDEC_HWG, VP9_COUNT_CLEAR, 1);
	readl_poll_timeout_atomic(reg(inst, VDEC_HWG) + VP9_COUNT_CLEAR, val, !(val & BIT(0)),
				  1, 1000);
}

/*
 * Both readers get the FIFO [@sa, @ea); the first one starts at byte @start
 * (from a 16-byte boundary, skipping the rest through the VP9 reader).
 */
static int vdec_vp9_hw_init_bs(struct vdec_vp9_hw_inst *inst, u32 sa, u32 ea, u32 start)
{
	unsigned int i;
	int ret;

	wr(inst, VDEC_HWB, VLD_VSTART, sa >> 6);
	wr(inst, VDEC_HWB, VLD_VEND, ea >> 6);
	rmw(inst, VDEC_HWB, VLD_VBAR, 0, BIT(28));
	ret = vdec_hw_init_bs(inst->ctx, VDEC_LD, sa, ea, start);
	if (ret)
		return ret;
	for (i = 0; i < (start & 15); i++) {
		rd(inst, VDEC_HWG, VP9_BARL);
		rd(inst, VDEC_HWG, VP9_BARL + 4 * 8);
	}
	wr(inst, VDEC_HWG, VP9_BIT_COUNT_RESET, 1);
	wr(inst, VDEC_HWG, VP9_BIT_COUNT_RESET, 0);
	return 0;
}

/* ------------------------------------------------------------ frame header */

static bool seg_feature(const struct v4l2_vp9_segmentation *seg, unsigned int s,
			unsigned int feature)
{
	return seg->flags & V4L2_VP9_SEGMENTATION_FLAG_ENABLED &&
	       seg->feature_enabled[s] & V4L2_VP9_SEGMENT_FEATURE_ENABLED(feature);
}

static void vdec_vp9_hw_write_header(struct vdec_vp9_hw_inst *inst,
				     const struct v4l2_ctrl_vp9_frame *f, bool lossless)
{
	const struct v4l2_vp9_segmentation *seg = &f->seg;
	const struct v4l2_vp9_loop_filter *lf = &f->lf;
	bool key = f->flags & V4L2_VP9_FRAME_FLAG_KEY_FRAME;
	bool intra_only = f->flags & V4L2_VP9_FRAME_FLAG_INTRA_ONLY;
	u32 w = f->frame_width_minus_1 + 1, h = f->frame_height_minus_1 + 1;
	u32 val, skip = 0, ref = 0, ref_en = 0, lf_en = 0, lf_data[2] = {};
	unsigned int s;

	wr(inst, VDEC_TOP, VLDTOP_PIC_PIX_SIZE, h << 16 | w);
	wr(inst, VDEC_TOP, VLDTOP_BIT_DEPTH, f->bit_depth == 10 ? 0x22 : 0);
	wr(inst, VDEC_TOP, VLDTOP_PIC_SB_SIZE_M1,
	   (DIV_ROUND_UP(h, 64) - 1) << 16 | (DIV_ROUND_UP(w, 64) - 1));
	wr(inst, VDEC_HWG, VP9_MODE, 1);

	val = FIELD_PREP(VP9_FRAME_INTERP, f->interpolation_filter);
	if (!key && (!intra_only || f->bit_depth != 8))	/* as the vendor does it */
		val |= VP9_FRAME_INTER;
	if (intra_only)
		val |= VP9_FRAME_INTRA_ONLY;
	if (lossless)
		val |= VP9_FRAME_LOSSLESS;
	if (f->flags & V4L2_VP9_FRAME_FLAG_PARALLEL_DEC_MODE)
		val |= VP9_FRAME_PARALLEL;
	if (f->flags & V4L2_VP9_FRAME_FLAG_ERROR_RESILIENT)
		val |= VP9_FRAME_ERROR_RES;
	if (seg->flags & V4L2_VP9_SEGMENTATION_FLAG_ENABLED)
		val |= VP9_FRAME_SEG_ENABLED;
	if (seg->flags & V4L2_VP9_SEGMENTATION_FLAG_UPDATE_MAP)
		val |= VP9_FRAME_SEG_UPDATE_MAP;
	if (seg->flags & V4L2_VP9_SEGMENTATION_FLAG_TEMPORAL_UPDATE)
		val |= VP9_FRAME_SEG_TEMPORAL;
	if (f->flags & V4L2_VP9_FRAME_FLAG_ALLOW_HIGH_PREC_MV)
		val |= VP9_FRAME_HIGH_PREC_MV;
	wr(inst, VDEC_HWG, VP9_FRAME, val);

	for (s = 0; s < 8; s++) {
		if (seg_feature(seg, s, V4L2_VP9_SEG_LVL_SKIP))
			skip |= BIT(s);
		if (seg_feature(seg, s, V4L2_VP9_SEG_LVL_REF_FRAME)) {
			ref_en |= BIT(s);
			ref |= (seg->feature_data[s][V4L2_VP9_SEG_LVL_REF_FRAME] & 3) << (2 * s);
		}
		if (seg_feature(seg, s, V4L2_VP9_SEG_LVL_ALT_L)) {
			lf_en |= BIT(s);
			lf_data[s / 4] |= (u8)seg->feature_data[s][V4L2_VP9_SEG_LVL_ALT_L] <<
					  (8 * (s % 4));
		}
	}
	wr(inst, VDEC_HWG, VP9_SEG_FEATURES, skip | ref << 8 | ref_en << 24);

	wr(inst, VDEC_PP, PP_VP9_LF, (lf->flags & V4L2_VP9_LOOP_FILTER_FLAG_DELTA_ENABLED) |
	   lf->sharpness << 8 | lf->level << 16);
	if (lf->flags & V4L2_VP9_LOOP_FILTER_FLAG_DELTA_ENABLED) {
		wr(inst, VDEC_PP, PP_VP9_LF_REF_DELTAS,
		   (u8)lf->ref_deltas[0] | (u8)lf->ref_deltas[1] << 8 |
		   (u8)lf->ref_deltas[2] << 16 | (u8)lf->ref_deltas[3] << 24);
		wr(inst, VDEC_PP, PP_VP9_LF_MODE_DELTAS,
		   (u8)lf->mode_deltas[0] | (u8)lf->mode_deltas[1] << 8);
	}
	if (seg->flags & V4L2_VP9_SEGMENTATION_FLAG_ENABLED) {
		wr(inst, VDEC_PP, PP_VP9_LF_SEG, lf_en |
		   (seg->flags & V4L2_VP9_SEGMENTATION_FLAG_ABS_OR_DELTA_UPDATE ? BIT(8) : 0));
		wr(inst, VDEC_PP, PP_VP9_LF_SEG_DATA(0), lf_data[0]);
		wr(inst, VDEC_PP, PP_VP9_LF_SEG_DATA(1), lf_data[1]);

		wr(inst, VDEC_HWG, VP9_SEG_TREE_PROBS(0), seg->tree_probs[0] |
		   seg->tree_probs[1] << 8 | seg->tree_probs[2] << 16 | seg->tree_probs[3] << 24);
		wr(inst, VDEC_HWG, VP9_SEG_TREE_PROBS(1), seg->tree_probs[4] |
		   seg->tree_probs[5] << 8 | seg->tree_probs[6] << 16);
		wr(inst, VDEC_HWG, VP9_SEG_PRED_PROBS, seg->pred_probs[0] |
		   seg->pred_probs[1] << 8 | seg->pred_probs[2] << 16);
		wr(inst, VDEC_TOP, VLDTOP_SEG_READ, lower_32_bits(inst->seg.dma_addr));
		wr(inst, VDEC_TOP, VLDTOP_SEG_WRITE, lower_32_bits(inst->seg.dma_addr));
	}
	/* the vendor only ever writes this for lossless frames; 0 is the reset value */
	wr(inst, VDEC_PP, PP_LOSSLESS, lossless ? 0xe00 : 0);
}

static void vdec_vp9_hw_write_dequant(struct vdec_vp9_hw_inst *inst,
				      const struct v4l2_ctrl_vp9_frame *f)
{
	const struct v4l2_vp9_quantization *q = &f->quant;
	const struct v4l2_vp9_segmentation *seg = &f->seg;
	const u16 *dc_q = f->bit_depth == 10 ? vp9_dc_q10 : vp9_dc_q;
	const u16 *ac_q = f->bit_depth == 10 ? vp9_ac_q10 : vp9_ac_q;
	unsigned int s;

	wr(inst, VDEC_PP, PP_IQ_WRITE, 1);
	for (s = 0; s < 8; s++) {
		int base = q->base_q_idx;

		if (seg_feature(seg, s, V4L2_VP9_SEG_LVL_ALT_Q)) {
			int data = seg->feature_data[s][V4L2_VP9_SEG_LVL_ALT_Q];

			if (seg->flags & V4L2_VP9_SEGMENTATION_FLAG_ABS_OR_DELTA_UPDATE)
				base = data;
			else
				base += data;
		}
		base = qi(base);
		wr(inst, VDEC_LD, VLD_SCL_ADDR, 2 * s);
		wr(inst, VDEC_LD, VLD_SCL_DATA,
		   dc_q[qi(base + q->delta_q_y_dc)] | ac_q[base] << 16);
		wr(inst, VDEC_LD, VLD_SCL_ADDR, 2 * s + 1);
		wr(inst, VDEC_LD, VLD_SCL_DATA, dc_q[qi(base + q->delta_q_uv_dc)] |
		   ac_q[qi(base + q->delta_q_uv_ac)] << 16);
	}
	wr(inst, VDEC_PP, PP_IQ_WRITE, 0);
}

/* ------------------------------------------------------------ references */

/* the compound reference setup of the spec, 6.3.12 setup_compound_reference_mode() */
static u32 vdec_vp9_hw_ref_mode(const struct v4l2_ctrl_vp9_frame *f)
{
	u8 bias = f->ref_frame_sign_bias;	/* bit 0 LAST, 1 GOLDEN, 2 ALTREF */
	bool last = bias & 1, golden = bias & 2, alt = bias & 4;
	u32 fixed, var0, var1;

	if (last == golden) {
		fixed = 3;
		var0 = 1;
		var1 = 2;
	} else if (last == alt) {
		fixed = 2;
		var0 = 1;
		var1 = 3;
	} else {
		fixed = 1;
		var0 = 2;
		var1 = 3;
	}
	return f->reference_mode | fixed << 8 | (bias & 7) << 17 | var0 << 24 | var1 << 26;
}

static u32 rrf_blk(u32 scale)
{
	return scale * 1000 < 0xfa4000 ? 4 : 3;
}

/*
 * The CAPTURE buffer of reference @ts, if it holds that picture, its buffer
 * is big enough for it and its size is in the range the spec allows for a
 * reference (8.5.2.3: at most twice and at least a sixteenth of the frame).
 */
static struct vb2_buffer *vdec_vp9_hw_find_ref(struct vdec_vp9_hw_inst *inst, u64 ts,
					       u32 w, u32 h)
{
	struct vb2_buffer *vb = vdec_hw_find_cap(inst->ctx, ts);
	const struct vdec_vp9_hw_buf_info *info;
	struct vdec_hw_need need = {};

	if (!vb || vb->index >= VB2_MAX_FRAME)
		return NULL;
	info = &inst->buf_info[vb->index];
	need.pitch = info->stride;
	need.height = info->height;
	need.ten = inst->ten;
	if (info->ts != ts || !vdec_hw_buf_fits(vb, &need, NULL) ||
	    2 * w < info->width || 2 * h < info->height ||
	    w > 16 * info->width || h > 16 * info->height)
		return NULL;
	return vb;
}

static void vdec_vp9_hw_write_refs(struct vdec_vp9_hw_inst *inst,
				   const struct v4l2_ctrl_vp9_frame *f, struct vdec_fb *fb)
{
	bool intra = f->flags & (V4L2_VP9_FRAME_FLAG_KEY_FRAME | V4L2_VP9_FRAME_FLAG_INTRA_ONLY);
	u32 w = f->frame_width_minus_1 + 1, h = f->frame_height_minus_1 + 1;
	u64 ts[3] = { f->last_frame_ts, f->golden_frame_ts, f->alt_frame_ts };
	u32 scaled = 0, blk_x = 0, blk_y = 0;
	unsigned int i;

	for (i = 0; i < 3; i++) {
		dma_addr_t y = fb->base_y.dma_addr, c = fb->base_c.dma_addr;
		u32 rw = w, rh = h, stride = inst->ctx->picinfo.buf_w, sx, sy, bx = 7, by = 7;
		struct vb2_buffer *vb = intra ? NULL : vdec_vp9_hw_find_ref(inst, ts[i], w, h);

		/* a missing or unusable reference is this frame */
		if (vb) {
			y = vb2_dma_contig_plane_dma_addr(vb, 0);
			c = vb2_dma_contig_plane_dma_addr(vb, 1);
			rw = inst->buf_info[vb->index].width;
			rh = inst->buf_info[vb->index].height;
			stride = inst->buf_info[vb->index].stride;
		} else if (!intra) {
			mtk_vdec_debug(inst->ctx, "missing reference %u (ts %llu)", i, ts[i]);
		}
		wr(inst, VDEC_CM, MC_REF_Y(i), lower_32_bits(y));
		wr(inst, VDEC_CM, MC_REF_C(i), lower_32_bits(c));
		if (intra && f->flags & V4L2_VP9_FRAME_FLAG_KEY_FRAME)
			continue;

		/* 8.5.2.3: scale factors of the reference */
		sx = (rw << REF_SCALE_SHIFT) / w;
		sy = (rh << REF_SCALE_SHIFT) / h;
		wr(inst, VDEC_CM, MC_REF_SIZE(i), rw << 16 | rh);
		if (sx != REF_NO_SCALE || sy != REF_NO_SCALE) {
			scaled |= BIT(8 - 4 * i);
			wr(inst, VDEC_CM, MC_REF_STEP(i), (16 * sx) >> REF_SCALE_SHIFT << 16 |
			   (16 * sy) >> REF_SCALE_SHIFT);
			wr(inst, VDEC_CM, MC_REF_SCALE_X(i), sx);
			wr(inst, VDEC_CM, MC_REF_SCALE_Y(i), sy);
			bx = rrf_blk(sx);
			by = rrf_blk(sy);
		}
		blk_x |= bx << (24 - 4 * i);
		blk_y |= by << (8 - 4 * i);
		/* after a resolution change, references can have another stride */
		wr(inst, VDEC_CM, MC_REF_PITCH(i), stride / 16);
	}
	if (!(f->flags & V4L2_VP9_FRAME_FLAG_KEY_FRAME)) {
		wr(inst, VDEC_CM, MC_REF_SCALED, scaled);
		wr(inst, VDEC_CM, MC_REF_MAX_BLK, blk_x | blk_y);
	}
}

/* ------------------------------------------------------------ tiles */

static int tile_offset(int idx, int mis, int log2)
{
	int sbs = (mis + 7) >> 3;

	return min(((idx * sbs) >> log2) << 3, mis);
}

static int vdec_vp9_hw_write_tiles(struct vdec_vp9_hw_inst *inst,
				   const struct v4l2_ctrl_vp9_frame *f,
				   struct mtk_vcodec_mem *bs)
{
	unsigned int rows = 1 << f->tile_rows_log2, cols = 1 << f->tile_cols_log2;
	u32 mi_rows = (f->frame_height_minus_1 + 1 + 7) >> 3;
	u32 mi_cols = (f->frame_width_minus_1 + 1 + 7) >> 3;
	u32 offset = f->uncompressed_header_size + f->compressed_header_size;
	unsigned int i, j, actual_rows = 0, n = 0, sb_rows[4], sb_cols[64];
	const u8 *va = bs->va;
	u32 *tb = inst->tiles.va, word[4], size;
	bool sram;

	if (rows > 4 || cols > 64 || offset >= bs->size)
		return -EINVAL;
	for (i = 0; i < rows; i++) {
		sb_rows[i] = (tile_offset(i + 1, mi_rows, f->tile_rows_log2) -
			      tile_offset(i, mi_rows, f->tile_rows_log2) + 7) >> 3;
		if (sb_rows[i])
			actual_rows++;
	}
	for (j = 0; j < cols; j++)
		sb_cols[j] = (tile_offset(j + 1, mi_cols, f->tile_cols_log2) -
			      tile_offset(j, mi_cols, f->tile_cols_log2) + 7) >> 3;
	sram = actual_rows * cols <= MAX_TILES_IN_SRAM;

	wr(inst, VDEC_HWG, VP9_TILES, (actual_rows - 1) << 16 | (cols - 1));
	wr(inst, VDEC_HWG, VP9_TILE_SRAM_ADDR, 0);
	for (i = 0; i < rows; i++) {
		for (j = 0; j < cols; j++) {
			u32 addr;

			if (i == rows - 1 && j == cols - 1) {
				size = bs->size - offset;
			} else {
				if (bs->size - offset < 4)
					return -EINVAL;
				size = get_unaligned_be32(va + offset);
				offset += 4;
				if (bs->size - offset < size)
					return -EINVAL;
			}
			if (sb_rows[i]) {
				addr = lower_32_bits(bs->dma_addr) + offset;
				word[0] = (size + (addr & 15)) << 3;
				word[1] = addr & ~15;
				word[2] = (addr & 15) << 3;
				word[3] = ((sb_rows[i] - 1) & 0x1ff) << 6 |
					  ((sb_cols[j] - 1) & 0x3f);
				if (sram) {
					wr(inst, VDEC_HWG, VP9_TILE_SRAM_DATA, word[0]);
					wr(inst, VDEC_HWG, VP9_TILE_SRAM_DATA, word[1]);
					wr(inst, VDEC_HWG, VP9_TILE_SRAM_DATA, word[2]);
					wr(inst, VDEC_HWG, VP9_TILE_SRAM_DATA, word[3]);
				} else {
					memcpy(tb + 4 * n, word, sizeof(word));
				}
				n++;
			}
			offset += size;
		}
	}
	if (!sram)
		wr(inst, VDEC_TOP, VLDTOP_TILE_TABLE, lower_32_bits(inst->tiles.dma_addr));
	wr(inst, VDEC_LD, VLD_FETCH_MODE, 0x100014);
	wr(inst, VDEC_HWB, VLD_FETCH_MODE, 0x100014);
	/* bit 16: tile table in SRAM; 8, 4, 0: segment, tile, bitstream state machines */
	wr(inst, VDEC_HWG, VP9_FSM, (sram ? BIT(16) : 0) | 0x111);
	return 0;
}

/* progress: the macroblock position and the number of bits read */
static u32 vdec_vp9_hw_progress(struct mtk_vcodec_dec_ctx *ctx)
{
	return vdec_hw_mc_pos(ctx) ^ vdec_hw_rd(ctx, VDEC_HWG, VP9_BIT_COUNT);
}

static int vdec_vp9_hw_decode(void *h_vdec, struct mtk_vcodec_mem *bs,
			      struct vdec_fb *unused, bool *res_chg)
{
	struct vdec_vp9_hw_inst *inst = h_vdec;
	struct mtk_vcodec_dec_ctx *ctx = inst->ctx;
	const struct v4l2_ctrl_vp9_compressed_hdr *ch;
	const struct v4l2_ctrl_vp9_frame *f;
	struct mtk_video_dec_buf *src, *dst;
	struct vdec_hw_need need = {};
	struct vb2_buffer *dst_vb;
	struct v4l2_ctrl *ctrl;
	struct vdec_fb *fb;
	u32 w, h, sbs, sa, ea, val;
	bool key, intra_only, lossless, prev_mvs;
	u8 tx_mode;
	int ret;

	*res_chg = false;
	if (!bs)
		return 0;

	ctrl = v4l2_ctrl_find(&ctx->ctrl_hdl, V4L2_CID_STATELESS_VP9_FRAME);
	if (!ctrl)
		return -EINVAL;
	f = ctrl->p_cur.p;
	ctrl = v4l2_ctrl_find(&ctx->ctrl_hdl, V4L2_CID_STATELESS_VP9_COMPRESSED_HDR);
	if (!ctrl)
		return -EINVAL;
	ch = ctrl->p_cur.p;

	w = f->frame_width_minus_1 + 1;
	h = f->frame_height_minus_1 + 1;
	key = f->flags & V4L2_VP9_FRAME_FLAG_KEY_FRAME;
	intra_only = f->flags & V4L2_VP9_FRAME_FLAG_INTRA_ONLY;
	/* profiles 0 and 2: 4:2:0, 8 or 10 bits */
	if ((f->profile != 0 && f->profile != 2) || (f->bit_depth != 8 && f->bit_depth != 10) ||
	    (f->bit_depth == 10) != ctx->is_10bit_bitstream ||
	    !(f->flags & V4L2_VP9_FRAME_FLAG_X_SUBSAMPLING) ||
	    !(f->flags & V4L2_VP9_FRAME_FLAG_Y_SUBSAMPLING)) {
		mtk_vdec_err(ctx, "unsupported profile %u, %u-bit", f->profile, f->bit_depth);
		return -EINVAL;
	}
	if (w > VP9_MAX_W || w * h > VP9_MAX_AREA || ALIGN(w, 64) > ctx->picinfo.buf_w ||
	    ALIGN(h, 64) > ctx->picinfo.buf_h) {
		mtk_vdec_err(ctx, "%ux%u doesn't fit the %ux%u buffers", w, h,
			     ctx->picinfo.buf_w, ctx->picinfo.buf_h);
		return -EINVAL;
	}
	/* the tiles follow the headers */
	if (f->uncompressed_header_size + f->compressed_header_size >= bs->size) {
		mtk_vdec_err(ctx, "the headers don't fit the %zu bytes of data", bs->size);
		return -EINVAL;
	}
	inst->ten = f->bit_depth == 10;
	need.pitch = ctx->picinfo.buf_w;
	need.height = h;
	need.ten = inst->ten;

	fb = ctx->dev->vdec_pdata->get_cap_buffer(ctx);
	if (!fb)
		return -ENOMEM;
	src = container_of(bs, struct mtk_video_dec_buf, bs_buffer);
	dst = container_of(fb, struct mtk_video_dec_buf, frame_buffer);
	dst_vb = &dst->m2m_buf.vb.vb2_buf;
	v4l2_m2m_buf_copy_metadata(&src->m2m_buf.vb, &dst->m2m_buf.vb);
	if (dst_vb->index >= VB2_MAX_FRAME)
		return -EINVAL;
	if (!vdec_hw_buf_fits(dst_vb, &need, NULL)) {
		mtk_vdec_err(ctx, "CAPTURE buffer %u is too small", dst_vb->index);
		return -EINVAL;
	}

	/* per-instance buffers, sized for the frame */
	sbs = DIV_ROUND_UP(w, 64) * DIV_ROUND_UP(h, 64);
	ret = vdec_hw_alloc(inst->ctx, &inst->mv, (sbs + 2) * VP9_SB_MV_SZ);
	ret = ret ?: vdec_hw_alloc(inst->ctx, &inst->seg, sbs * 32 + 256);
	if (ret)
		return ret;

	/* the frame context, with this frame's forward updates (6.1.2, 6.3) */
	inst->fctx_idx = v4l2_vp9_reset_frame_ctx(f, inst->frame_ctx);
	inst->probs = inst->frame_ctx[inst->fctx_idx];
	v4l2_vp9_fw_update_probs(&inst->probs, ch, f);
	lossless = !f->quant.base_q_idx && !f->quant.delta_q_y_dc && !f->quant.delta_q_uv_dc &&
		   !f->quant.delta_q_uv_ac;
	tx_mode = lossless ? V4L2_VP9_TX_MODE_ONLY_4X4 : ch->tx_mode;

	/* the segment map starts over (libvpx setup_past_independence()) */
	if (key || intra_only || f->flags & V4L2_VP9_FRAME_FLAG_ERROR_RESILIENT ||
	    !inst->last_valid || w != inst->last.width || h != inst->last.height)
		memset(inst->seg.va, 0, inst->seg.size);

	sa = lower_32_bits(bs->dma_addr);
	ea = sa + min_t(u32, ALIGN(bs->size + BS_TAIL, 64),
			ALIGN_DOWN(vb2_plane_size(&src->m2m_buf.vb.vb2_buf, 0), 64));

	vdec_vp9_hw_reset(inst);
	ret = vdec_vp9_hw_init_bs(inst, sa, ea, sa + f->uncompressed_header_size);
	if (ret)
		goto err_reset;
	vdec_vp9_hw_write_header(inst, f, lossless);
	vdec_vp9_hw_write_probs(inst);
	wr(inst, VDEC_HWG, VP9_TX_MODE, tx_mode);
	wr(inst, VDEC_HWG, VP9_REF_MODE, vdec_vp9_hw_ref_mode(f));

	/* 6.1.2: the previous frame's motion vectors */
	prev_mvs = inst->last_valid && w == inst->last.width && h == inst->last.height &&
		   !(inst->last.flags & V4L2_VP9_FRAME_FLAG_INTRA_ONLY) &&
		   inst->last.flags & V4L2_VP9_FRAME_FLAG_SHOW_FRAME &&
		   !(f->flags & V4L2_VP9_FRAME_FLAG_ERROR_RESILIENT);
	rmw(inst, VDEC_AV, AMV_VP9_PREV_MVS, BIT(0), prev_mvs ? BIT(0) : 0);
	wr(inst, VDEC_AV, AMV_VP9_RD_ADDR, lower_32_bits(inst->mv.dma_addr) >> 4);
	wr(inst, VDEC_AV, AMV_WR_ADDR, lower_32_bits(inst->mv.dma_addr) >> 4);

	vdec_vp9_hw_write_refs(inst, f, fb);
	wr(inst, VDEC_CM, MC_MI_SIZE, ((w + 7) >> 3) << 16 | ((h + 7) >> 3));

	/* output: whole superblocks through the post-processor */
	vdec_hw_pp_out(ctx, lower_32_bits(fb->base_y.dma_addr), lower_32_bits(fb->base_c.dma_addr),
		       ctx->picinfo.buf_w / 16, DIV_ROUND_UP(w, 64) * 4, DIV_ROUND_UP(h, 64) * 4);
	wr(inst, VDEC_CM, MC_PP_DBLK_MODE, 3);
	wr(inst, VDEC_PP, PP_VP9_SIZE, h << 16 | w);
	vdec_hw_out_depth(ctx, f->bit_depth == 10, true);
	vdec_vp9_hw_write_dequant(inst, f);
	wr(inst, VDEC_CM, MC_UFO, 0);
	wr(inst, VDEC_CM, MC_UMV_PIC_WIDTH, w);
	wr(inst, VDEC_CM, MC_UMV_PIC_HEIGHT, h);

	ret = vdec_vp9_hw_write_tiles(inst, f, bs);
	if (ret) {
		mtk_vdec_err(ctx, "broken tile sizes");
		goto err_reset;
	}
	wr(inst, VDEC_HWG, VP9_COUNT_CLEAR, 1);
	readl_poll_timeout_atomic(reg(inst, VDEC_HWG) + VP9_COUNT_CLEAR, val, !(val & BIT(0)),
				  1, 1000);
	rmw(inst, VDEC_TOP, VLDTOP_SEG_PREFETCH, GENMASK(15, 0), 0x10);
	if (w * h > 0x1fe000) {
		wr(inst, VDEC_MISC, MISC_160, 0x30ff10);
		wr(inst, VDEC_MISC, MISC_1F0, 0x1d00fff);
	}
	ctx->int_cond[MTK_VDEC_CORE] = 0;
	wr(inst, VDEC_HWG, VP9_START, 1);

	ret = vdec_hw_wait(inst->ctx, vdec_vp9_hw_progress, NULL);
	if (ret) {
		dev_err_ratelimited(&ctx->dev->plat_dev->dev,
				    "VP9 decode %s at MB (%u, %u), error %#x, irq %#x\n",
				    ret == -EBADMSG ? "stalled" : "timeout",
				    rd(inst, VDEC_CM, MC_MBX), rd(inst, VDEC_CM, MC_MBY),
				    rd(inst, VDEC_HWG, VP9_ERROR),
				    rd(inst, VDEC_MISC, MISC_INT_CFG));
		goto err_reset;
	}
	val = rd(inst, VDEC_HWG, VP9_ERROR);
	if (val)
		mtk_vdec_debug(ctx, "VP9 decode error %#x", val);

	ret = vdec_vp9_hw_refresh_probs(inst, f, tx_mode);
	if (ret)
		goto err_reset;

	inst->buf_info[dst_vb->index].ts = dst_vb->timestamp;
	inst->buf_info[dst_vb->index].width = w;
	inst->buf_info[dst_vb->index].height = h;
	inst->buf_info[dst_vb->index].stride = ctx->picinfo.buf_w;
	inst->last.flags = f->flags;
	inst->last.width = w;
	inst->last.height = h;
	inst->last_valid = true;
	return 0;

err_reset:
	vdec_vp9_hw_reset(inst);
	inst->last_valid = false;
	return ret;
}

static int vdec_vp9_hw_get_param(void *h_vdec, enum vdec_get_param_type type, void *out)
{
	struct vdec_vp9_hw_inst *inst = h_vdec;
	struct mtk_vcodec_dec_ctx *ctx = inst->ctx;
	struct v4l2_rect *cr;

	switch (type) {
	case GET_PARAM_PIC_INFO:
		ctx->picinfo.buf_w = ALIGN(ctx->picinfo.pic_w, VCODEC_DEC_ALIGNED_64);
		ctx->picinfo.buf_h = ALIGN(ctx->picinfo.pic_h, VCODEC_DEC_ALIGNED_64);
		ctx->picinfo.fb_sz[0] = ctx->picinfo.buf_w * ctx->picinfo.buf_h;
		if (ctx->is_10bit_bitstream)	/* MT2110T */
			ctx->picinfo.fb_sz[0] = ctx->picinfo.fb_sz[0] * 5 / 4;
		ctx->picinfo.fb_sz[1] = ctx->picinfo.fb_sz[0] >> 1;
		*(struct vdec_pic_info *)out = ctx->picinfo;
		break;
	case GET_PARAM_DPB_SIZE:
		*(unsigned int *)out = VP9_DPB_SIZE;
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

static void vdec_vp9_hw_free(struct vdec_vp9_hw_inst *inst)
{
	struct mtk_vcodec_mem *mem[] = { &inst->mv, &inst->seg, &inst->tiles, &inst->counts };
	unsigned int i;

	for (i = 0; i < ARRAY_SIZE(mem); i++)
		if (mem[i]->va)
			mtk_vcodec_mem_free(inst->ctx, mem[i]);
	kvfree(inst);
}

static int vdec_vp9_hw_init(struct mtk_vcodec_dec_ctx *ctx)
{
	struct vdec_vp9_hw_inst *inst;
	unsigned int i;
	int ret;

	if (!ctx->dev->reg_base[VDEC_HWB] || !ctx->dev->reg_base[VDEC_HWG])
		return -ENODEV;

	inst = kvzalloc_obj(*inst);
	if (!inst)
		return -ENOMEM;
	inst->ctx = ctx;
	for (i = 0; i < ARRAY_SIZE(inst->frame_ctx); i++)
		inst->frame_ctx[i] = v4l2_vp9_default_probs;

	ret = vdec_hw_alloc(inst->ctx, &inst->tiles, TILE_TABLE_SZ);
	ret = ret ?: vdec_hw_alloc(inst->ctx, &inst->counts, COUNTS_SZ);
	if (ret) {
		vdec_vp9_hw_free(inst);
		return ret;
	}
	ctx->drv_handle = inst;
	return 0;
}

static void vdec_vp9_hw_deinit(void *h_vdec)
{
	vdec_vp9_hw_free(h_vdec);
}

/*
 * Tiles: at most 4 rows, and the number of columns the spec allows for the
 * width (calc_min_log2_tile_cols(), calc_max_log2_tile_cols()), which the
 * tile table relies on.
 */
int vdec_vp9_hw_try_ctrl(struct v4l2_ctrl *ctrl)
{
	const struct v4l2_ctrl_vp9_frame *f = ctrl->p_new.p_vp9_frame;
	unsigned int sb_cols = DIV_ROUND_UP(f->frame_width_minus_1 + 1, 64);
	unsigned int min_log2 = 0, max_log2 = 1;

	while ((64 << min_log2) < sb_cols)
		min_log2++;
	while ((sb_cols >> max_log2) >= 4)
		max_log2++;
	max_log2--;
	if (f->tile_rows_log2 > 2 || f->tile_cols_log2 < min_log2 ||
	    f->tile_cols_log2 > max_log2)
		return -EINVAL;
	return 0;
}

const struct vdec_common_if vdec_vp9_slice_hw_if = {
	.init		= vdec_vp9_hw_init,
	.decode		= vdec_vp9_hw_decode,
	.get_param	= vdec_vp9_hw_get_param,
	.deinit		= vdec_vp9_hw_deinit,
};
