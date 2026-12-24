// SPDX-License-Identifier: GPL-2.0
/*
 * Steps shared by the decoders the kernel programs itself: reset, the
 * bitstream reader, waiting for a picture, work buffers, CAPTURE buffers
 * as references.
 */

#include <linux/iopoll.h>
#include <linux/ktime.h>
#include <linux/regmap.h>
#include <media/v4l2-mem2mem.h>

#include "../mtk_vcodec_dec.h"
#include "../../common/mtk_vcodec_intr.h"
#include "../../common/mtk_vcodec_util.h"
#include "vdec_req_hw_common.h"

static void vdec_hw_wait_sram_idle(struct mtk_vcodec_dec_ctx *ctx, int vld)
{
	u32 val;

	if (vdec_hw_rd(ctx, vld, VLD_SRAMCTRL) & VLD_SRAM_PROCESS)
		readl_poll_timeout_atomic(vdec_hw_reg(ctx, vld) + VLD_SRAMCTRL, val,
					  val & VLD_SRAM_AA_FIT, 1, 1000);
}

/*
 * Reset the decoder for a picture and power what the codec uses; @vld is
 * the bitstream reader to reset with it. Codec-specific setup follows.
 */
void vdec_hw_reset(struct mtk_vcodec_dec_ctx *ctx, const struct vdec_hw_power *pwr,
		   int vld)
{
	struct regmap *sys = ctx->dev->vdecsys_regmap;

	regmap_write(sys, SYS_00, 1);
	vdec_hw_wr(ctx, VDEC_MISC, MISC_F4, 0);
	vdec_hw_wait_sram_idle(ctx, vld);
	vdec_hw_wr(ctx, vld, VLD_SRST, 0x101);
	vdec_hw_wr(ctx, VDEC_MISC, MISC_C8, pwr->pdn[0]);
	vdec_hw_wr(ctx, VDEC_MISC, MISC_CC, pwr->pdn[1]);
	vdec_hw_wr(ctx, VDEC_MISC, MISC_178, pwr->pdn[2]);
	vdec_hw_wr(ctx, VDEC_MISC, MISC_SYS_CLK_SEL, pwr->clk_sel);
	vdec_hw_wr(ctx, vld, VLD_SRST, 0);
	regmap_write(sys, SYS_18, 1);
	vdec_hw_wr(ctx, VDEC_MISC, MISC_EC, 1);
}

/*
 * Start the bitstream reader @vld on the FIFO [@sa, @ea) at @rptr (all
 * the low 32 bits of IOVAs; the FIFO bounds 64-byte aligned) and load its
 * barrel shifter.
 */
int vdec_hw_init_bs(struct mtk_vcodec_dec_ctx *ctx, int vld, u32 sa, u32 ea, u32 rptr)
{
	u32 val;
	int ret;

	vdec_hw_wait_sram_idle(ctx, vld);
	vdec_hw_wr(ctx, vld, VLD_VSTART, sa >> 6);
	vdec_hw_wr(ctx, vld, VLD_VEND, ea >> 6);
	vdec_hw_rmw(ctx, vld, VLD_VBAR, 0, BIT(28));
	vdec_hw_wr(ctx, vld, VLD_RPTR, rptr);
	vdec_hw_wr(ctx, vld, VLD_WPTR, ea);
	vdec_hw_wr(ctx, vld, VLD_SRST, 0x100);
	vdec_hw_wr(ctx, vld, VLD_SRST, 0);
	vdec_hw_wr(ctx, vld, VLD_PROC, VLD_PROC_INIFET);
	ret = readl_poll_timeout_atomic(vdec_hw_reg(ctx, vld) + VLD_FETCHOK, val,
					val & VLD_FETCH_OK, 1, 1000);
	if (ret) {
		mtk_vdec_err(ctx, "bitstream fetch timeout");
		return ret;
	}
	vdec_hw_wr(ctx, vld, VLD_PROC, VLD_PROC_INIBR);
	return 0;
}

/*
 * Wait for the picture: for the done interrupt (the interrupt handler
 * acknowledges it and wakes the context) or @done, if the codec has a
 * picture-finished flag. A broken bitstream can stop the decoder in the
 * middle of a picture without an error flag; @progress (a position the
 * decoder advances) then stands still: that picture fails with -EBADMSG
 * (a broken picture, not a broken context, which -EIO would mean), and the
 * next one starts from a reset.
 */
int vdec_hw_wait(struct mtk_vcodec_dec_ctx *ctx,
		 u32 (*progress)(struct mtk_vcodec_dec_ctx *ctx),
		 bool (*done)(struct mtk_vcodec_dec_ctx *ctx))
{
	ktime_t start = ktime_get();
	u32 pos, last = U32_MAX;
	int ret = 0;

	while (wait_event_interruptible_timeout(ctx->queue[MTK_VDEC_CORE],
						ctx->int_cond[MTK_VDEC_CORE],
						msecs_to_jiffies(DECODE_STALL_MS)) <= 0) {
		if (done && done(ctx))
			break;
		pos = progress(ctx);
		if (pos == last) {
			ret = -EBADMSG;
			break;
		}
		last = pos;
		if (ktime_ms_delta(ktime_get(), start) > DECODE_TIMEOUT_MS) {
			ret = -ETIMEDOUT;
			break;
		}
	}
	ctx->int_cond[MTK_VDEC_CORE] = 0;
	ctx->int_type[MTK_VDEC_CORE] = 0;
	return ret;
}

/*
 * Output through the post-processor (which also deblocks, MC_PP_DBLK_MODE)
 * as MM21: Y at @y, CbCr at @c (low 32 bits of the IOVAs), @stride_mb
 * macroblocks per row, the picture @mb_w x @mb_h macroblocks.
 */
void vdec_hw_pp_out(struct mtk_vcodec_dec_ctx *ctx, u32 y, u32 c, u32 stride_mb,
		    u32 mb_w, u32 mb_h)
{
	vdec_hw_wr(ctx, VDEC_CM, MC_PP_ENABLE, 1);
	vdec_hw_wr(ctx, VDEC_CM, MC_PP_Y_ADDR, y >> 9);
	vdec_hw_wr(ctx, VDEC_CM, MC_PP_C_ADDR, c >> 8);
	vdec_hw_wr(ctx, VDEC_CM, MC_PP_MB_WIDTH, stride_mb);
	vdec_hw_wr(ctx, VDEC_CM, MC_PP_WB_BY_POST, 1);
	vdec_hw_wr(ctx, VDEC_CM, MC_PP_X_RANGE, mb_w - 1);
	vdec_hw_wr(ctx, VDEC_CM, MC_PP_Y_RANGE, mb_h - 1);
}

/*
 * 8-bit output, or with @ten 10-bit output: MediaTek's compact formats, the
 * 2 low bits of each pixel apart from the 8 high bits, in 16x4 blocks with
 * @tiled (MT2110T: VP9, HEVC) or in raster order (MT2110R: H.264).
 */
void vdec_hw_out_depth(struct mtk_vcodec_dec_ctx *ctx, bool ten, bool tiled)
{
	vdec_hw_wr(ctx, VDEC_CM, MC_10BIT, ten);
	vdec_hw_wr(ctx, VDEC_PP, PP_10BIT_COMPACT, ten);
	vdec_hw_wr(ctx, VDEC_PP, PP_10BIT_EXT_COL, ten && tiled);
	vdec_hw_rmw(ctx, VDEC_PP, PP_B80, BIT(2), 0);
}

/* The macroblock the motion compensation unit is at: a progress for vdec_hw_wait(). */
u32 vdec_hw_mc_pos(struct mtk_vcodec_dec_ctx *ctx)
{
	return vdec_hw_rd(ctx, VDEC_CM, MC_MBY) << 16 | vdec_hw_rd(ctx, VDEC_CM, MC_MBX);
}

/* A work buffer of at least @size bytes; kept if it is big enough. */
int vdec_hw_alloc(struct mtk_vcodec_dec_ctx *ctx, struct mtk_vcodec_mem *mem, size_t size)
{
	if (mem->va && mem->size >= size)
		return 0;
	if (mem->va)
		mtk_vcodec_mem_free(ctx, mem);
	mem->size = size;
	return mtk_vcodec_mem_alloc(ctx, mem);
}

/* The CAPTURE buffer holding the picture with timestamp @ts, if any. */
struct vb2_buffer *vdec_hw_find_cap(struct mtk_vcodec_dec_ctx *ctx, u64 ts)
{
	struct vb2_queue *vq;

	vq = v4l2_m2m_get_vq(ctx->m2m_ctx, V4L2_BUF_TYPE_VIDEO_CAPTURE_MPLANE);
	return vb2_find_buffer(vq, ts);
}

/*
 * Bytes of the luma plane of a picture: whole 64-line units, the most any
 * codec writes (HEVC and VP9 write whole CTBs and superblocks, the others
 * macroblock rows into 32-line MM21 tiles). The chroma plane has half.
 */
size_t vdec_hw_luma_size(const struct vdec_hw_need *need)
{
	size_t size = (size_t)need->pitch * ALIGN(need->height, 64);

	return need->ten ? size * 5 / 4 : size;
}

/*
 * Whether CAPTURE buffer @vb, and with @need->mv_size its motion vector
 * buffer @mv, can take a picture that needs @need, as the destination or
 * as a reference: nothing but the addresses limits what the hardware writes
 * and reads. The buffers need not fit: they were allocated for the
 * CAPTURE format of their time (VIDIOC_CREATE_BUFS adds buffers at any
 * point, a 10-bit stream grows the format once its parameter set arrives),
 * and the picture's size comes from the controls.
 */
bool vdec_hw_buf_fits(struct vb2_buffer *vb, const struct vdec_hw_need *need,
		      const struct mtk_vcodec_mem *mv)
{
	size_t luma = vdec_hw_luma_size(need);

	if (vb->num_planes != 2 || vb2_plane_size(vb, 0) < luma ||
	    vb2_plane_size(vb, 1) < luma / 2)
		return false;
	return !need->mv_size || (mv && mv->va && mv->size >= need->mv_size);
}

/*
 * Values from userspace that the decoders put into registers or use to
 * steer the bit readers: reject what is out of range for them, so that
 * userspace sees the error where it sets the control.
 */
int vdec_hw_try_ctrl(struct v4l2_ctrl *ctrl)
{
	switch (ctrl->id) {
	case V4L2_CID_STATELESS_H264_SPS:
	case V4L2_CID_STATELESS_H264_PPS:
		return vdec_h264_hw_try_ctrl(ctrl);
	case V4L2_CID_STATELESS_VP8_FRAME:
		return vdec_vp8_hw_try_ctrl(ctrl);
	case V4L2_CID_STATELESS_VP9_FRAME:
		return vdec_vp9_hw_try_ctrl(ctrl);
	case V4L2_CID_STATELESS_HEVC_SPS:
	case V4L2_CID_STATELESS_HEVC_PPS:
	case V4L2_CID_STATELESS_HEVC_DECODE_PARAMS:
		return vdec_hevc_hw_try_ctrl(ctrl);
	default:
		return 0;
	}
}
