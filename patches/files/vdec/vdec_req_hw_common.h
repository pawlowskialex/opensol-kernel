/* SPDX-License-Identifier: GPL-2.0 */
/*
 * Shared by the decoders the kernel programs itself, without a coprocessor
 * (MT6789): the register blocks of MediaTek's VLD/MC/PP decoder family that
 * more than one codec uses, and the steps every codec takes.
 *
 * Register blocks are the decoder's reg_base[] entries: VDEC_LD (the VLD,
 * with the bitstream reader; VP8 has a second reader of the same layout in
 * VDEC_HWB), VDEC_TOP (VLD_TOP), VDEC_CM (motion compensation and output),
 * VDEC_AV (motion vectors), VDEC_PP (post-processor) and VDEC_MISC, plus
 * vdecsys through its syscon.
 *
 * Registers are named as in MediaTek's hardware verification driver where it
 * names them. Those named after their offset (MISC_04, MC_920, ...) have no
 * known name or meaning: the values written to them are the vendor library's.
 */

#ifndef _VDEC_REQ_HW_COMMON_H_
#define _VDEC_REQ_HW_COMMON_H_

#include <linux/bits.h>
#include <linux/io.h>
#include <linux/types.h>
#include <media/v4l2-ctrls.h>
#include <media/videobuf2-core.h>

#include "../mtk_vcodec_dec_drv.h"

/* vdecsys */
#define SYS_00				0x00
#define SYS_18				0x18

/* MISC */
#define MISC_04				0x04
#define MISC_SYS_CLK_SEL		0x84
#define MISC_160			0x160
#define MISC_178			0x178
#define MISC_1F0			0x1f0
#define MISC_C8				0xc8
#define MISC_CC				0xcc
#define MISC_EC				0xec
#define MISC_LAT_BUF_BYPASS		0xf0
#define MISC_F4				0xf4

/* VLD: the bitstream reader */
#define VLD_PROC			0x8c
#define VLD_PROC_INIFET			BIT(20)
#define VLD_PROC_INIBR			BIT(23)
#define VLD_RPTR			0xb0
#define VLD_VSTART			0xb4
#define VLD_VEND			0xb8
#define VLD_FETCHOK			0xe8
#define VLD_FETCH_OK			BIT(0)
#define VLD_VBAR			0xec
#define VLD_SRAMCTRL			0xf4
#define VLD_SRAM_AA_FIT			BIT(0)
#define VLD_SRAM_PROCESS		BIT(15)
#define VLD_SRST			0x108
#define VLD_WPTR			0x110
#define VLD_SCL_ADDR			0x260
#define VLD_SCL_DATA			0x264

/* VLD_TOP */
#define VLDTOP_PIC_MB_SIZE_M1		0x68
#define VLDTOP_PIC_PIX_SIZE		0x70
#define VLDTOP_BIT_DEPTH		0x100

/* MC */
#define MC_OPBUF			0x24
#define MC_MBX				0x28
#define MC_MBY				0x2c
#define MC_ADDRSWAP			0x90
#define MC_UMV_PIC_WIDTH		0x208
#define MC_UMV_PIC_HEIGHT		0x20c
#define MC_PP_ENABLE			0x220
#define MC_PP_Y_ADDR			0x224	/* >> 9 */
#define MC_PP_C_ADDR			0x228	/* >> 8 */
#define MC_PP_MB_WIDTH			0x22c
#define MC_PP_DBLK_MODE			0x238
#define MC_PP_WB_BY_POST		0x250
#define MC_PP_X_RANGE			0x260
#define MC_PP_Y_RANGE			0x264
#define MC_NBM_CTRL			0x768
#define MC_NBM_LAYOUT			GENMASK(2, 0)
#define MC_NBM_LAYOUT_MM21		4
#define MC_920				0x920
#define MC_PIC_W_MB			0x980
#define MC_VLD_WRAPPER			0xa20
#define MC_PP_WRAPPER			0xa24
#define MC_UFO				0xa60
#define MC_YC_SEP			0xb5c
#define MC_YC_SEP_EN			BIT(0)
#define MC_10BIT			0xcec

/* AVC_MV */
#define AMV_WR_ADDR			0x20c

/* PP */
#define PP_B80				0xb80
#define PP_10BIT_COMPACT		0xb8c
#define PP_10BIT_EXT_COL		0xb90

#define VLD_WRAPPER_SZ			(64 * 1024)
#define PP_WRAPPER_SZ			(128 * 1024)

/*
 * A healthy decode keeps the macroblock/CTB position moving; give up on a
 * picture once it stands still for DECODE_STALL_MS, or after
 * DECODE_TIMEOUT_MS in any case.
 */
#define DECODE_STALL_MS			20
#define DECODE_TIMEOUT_MS		1000

static inline void __iomem *vdec_hw_reg(struct mtk_vcodec_dec_ctx *ctx, int blk)
{
	return ctx->dev->reg_base[blk];
}

static inline u32 vdec_hw_rd(struct mtk_vcodec_dec_ctx *ctx, int blk, u32 off)
{
	return readl(vdec_hw_reg(ctx, blk) + off);
}

static inline void vdec_hw_wr(struct mtk_vcodec_dec_ctx *ctx, int blk, u32 off, u32 val)
{
	writel(val, vdec_hw_reg(ctx, blk) + off);
}

static inline void vdec_hw_rmw(struct mtk_vcodec_dec_ctx *ctx, int blk, u32 off, u32 clr,
			       u32 set)
{
	vdec_hw_wr(ctx, blk, off, (vdec_hw_rd(ctx, blk, off) & ~clr) | set);
}

/**
 * struct vdec_hw_need - what a picture needs of the buffers it uses
 * @pitch: bytes per line of the (8-bit) luma plane, the MM21 pitch
 * @height: lines of the picture
 * @ten: 10 bits per sample (MT2110T/R: 5/4 of the 8-bit plane sizes)
 * @mv_size: bytes of the motion vector buffer that goes with each CAPTURE
 *	     buffer, 0 if the codec keeps none per buffer
 */
struct vdec_hw_need {
	u32 pitch;
	u32 height;
	bool ten;
	size_t mv_size;
};

/**
 * struct vdec_hw_power - what the decoder powers for a codec
 * @pdn: sub-block power-down and clock gating, MISC +0xc8, +0xcc and +0x178
 *	 (the vendor library's values; they differ per codec)
 * @clk_sel: clock select, MISC +0x84
 */
struct vdec_hw_power {
	u32 pdn[3];
	u32 clk_sel;
};

void vdec_hw_reset(struct mtk_vcodec_dec_ctx *ctx, const struct vdec_hw_power *pwr,
		   int vld);
int vdec_hw_init_bs(struct mtk_vcodec_dec_ctx *ctx, int vld, u32 sa, u32 ea, u32 rptr);
int vdec_hw_wait(struct mtk_vcodec_dec_ctx *ctx,
		 u32 (*progress)(struct mtk_vcodec_dec_ctx *ctx),
		 bool (*done)(struct mtk_vcodec_dec_ctx *ctx));
u32 vdec_hw_mc_pos(struct mtk_vcodec_dec_ctx *ctx);
void vdec_hw_pp_out(struct mtk_vcodec_dec_ctx *ctx, u32 y, u32 c, u32 stride_mb,
		    u32 mb_w, u32 mb_h);
void vdec_hw_out_depth(struct mtk_vcodec_dec_ctx *ctx, bool ten, bool tiled);
int vdec_hw_alloc(struct mtk_vcodec_dec_ctx *ctx, struct mtk_vcodec_mem *mem, size_t size);
struct vb2_buffer *vdec_hw_find_cap(struct mtk_vcodec_dec_ctx *ctx, u64 ts);
size_t vdec_hw_luma_size(const struct vdec_hw_need *need);
bool vdec_hw_buf_fits(struct vb2_buffer *vb, const struct vdec_hw_need *need,
		      const struct mtk_vcodec_mem *mv);

int vdec_hw_try_ctrl(struct v4l2_ctrl *ctrl);
int vdec_h264_hw_try_ctrl(struct v4l2_ctrl *ctrl);
int vdec_vp8_hw_try_ctrl(struct v4l2_ctrl *ctrl);
int vdec_vp9_hw_try_ctrl(struct v4l2_ctrl *ctrl);
int vdec_hevc_hw_try_ctrl(struct v4l2_ctrl *ctrl);

#endif
