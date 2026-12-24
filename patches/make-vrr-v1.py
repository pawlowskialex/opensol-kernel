#!/usr/bin/env python3
"""Build series 26 (variable refresh rate on the MT6789 DSI) on top of series 21.

Run inside a clean kernel worktree at opensol/21-mt6789-disp-pm (cwd).
Produces:

  1. drm/bridge-connector: Set "vrr_capable" from the monitor range
  2. drm/panel: novatek-nt36523: Report the refresh rate range of the DC-1 panel
  3. drm/mediatek: dsi: Add VFP early stop for a variable refresh rate
  4. drm/mediatek: ovl: Tell whether the OVL waits for the next frame
  5. drm/mediatek: crtc: Support a variable refresh rate

Patch 1 replaces setting "vrr_capable" from the DSI bridge's mode_valid()
(review 2026-11-22: reviewers would reject that).

Hardware behaviour and the design: docs/display.md "VRR on the DSI panel";
measured with scripts/tools/vrr-probe.py, vrr-floor.py, vrr-timing.py,
vrr-latch.py and vrr-onoff.py.
"""
import subprocess
import sys

ME = "Alex Pawlowski <pawlowski.alx@gmail.com>"
M = "drivers/gpu/drm/mediatek/"


def run(*a):
    subprocess.run(a, check=True)


def edit(path, old, new, count=1):
    s = open(path).read()
    if s.count(old) != count:
        sys.exit(f"{path}: anchor found {s.count(old)}x (want {count}):\n{old}")
    open(path, "w").write(s.replace(old, new))


def commit(subject, body):
    msg = f"{subject}\n\n{body}\n\nSigned-off-by: {ME}\n"
    run("git", "add", "-A")
    run("git", "-c", "user.name=Alex Pawlowski", "-c", "user.email=pawlowski.alx@gmail.com",
        "commit", "-q", "-m", msg)
    print("committed:", subject)

# ------------------------------------------------------------ 1: bridge connector vrr_capable
BC = "drivers/gpu/drm/display/drm_bridge_connector.c"
edit(BC, """static int drm_bridge_connector_get_modes(struct drm_connector *connector)
{
	struct drm_bridge_connector *bridge_connector =
		to_drm_bridge_connector(connector);
	struct drm_bridge *bridge;
""", """static int drm_bridge_connector_bridge_get_modes(struct drm_connector *connector)
{
	struct drm_bridge_connector *bridge_connector =
		to_drm_bridge_connector(connector);
	struct drm_bridge *bridge;
""")
edit(BC, """	/*
	 * We can't retrieve modes, which can happen for instance for a DVI or
	 * VGA output with the DDC bus unconnected. The KMS core will add the
	 * default modes.
	 */
	return 0;
}
""", """	/*
	 * We can't retrieve modes, which can happen for instance for a DVI or
	 * VGA output with the DDC bus unconnected. The KMS core will add the
	 * default modes.
	 */
	return 0;
}

static int drm_bridge_connector_get_modes(struct drm_connector *connector)
{
	const struct drm_monitor_range_info *range =
		&connector->display_info.monitor_range;
	int n;

	n = drm_bridge_connector_bridge_get_modes(connector);

	/*
	 * A sink that reports a range of refresh rates, in its EDID or (a
	 * panel) from its get_modes(), can be driven at a variable refresh
	 * rate. This only shows if a driver offers that on the connector and
	 * has attached the "vrr_capable" property.
	 */
	drm_connector_set_vrr_capable_property(connector,
					       range->min_vfreq &&
					       range->min_vfreq < range->max_vfreq);

	return n;
}
""")
commit('drm/bridge-connector: Set "vrr_capable" from the monitor range',
       """A driver that can drive a variable refresh rate through a bridge
connector attaches the "vrr_capable" property to the connector, but
the value has to be set where the sink's capabilities are known. For a
bridge connector that is in its get_modes(): the EDID is parsed there,
or a panel reports its modes, and with them
display_info.monitor_range. The driver behind the connector has no hook
after that; the only place it could use is mode_valid().

Set "vrr_capable" after the modes have been read, from whether the sink
reports a range of refresh rates. drm_connector_set_vrr_capable_property()
does nothing if the property has not been attached, so connectors
without it are not affected.""")

# ------------------------------------------------------------ 2: panel refresh rate range
P = "drivers/gpu/drm/panel/panel-novatek-nt36523.c"
edit(P, """	const struct drm_display_mode *modes;
	unsigned int num_modes;
	const struct mipi_dsi_device_info dsi_info;
""", """	const struct drm_display_mode *modes;
	unsigned int num_modes;
	/* lowest refresh rate, for panels that can wait for the next frame */
	unsigned int min_vrefresh;
	const struct mipi_dsi_device_info dsi_info;
""")
edit(P, """	struct panel_info *pinfo = to_panel_info(panel);
	int i;

	for (i = 0; i < pinfo->desc->num_modes; i++) {
		const struct drm_display_mode *m = &pinfo->desc->modes[i];
		struct drm_display_mode *mode;
""", """	struct panel_info *pinfo = to_panel_info(panel);
	unsigned int max_vrefresh = 0;
	int i;

	for (i = 0; i < pinfo->desc->num_modes; i++) {
		const struct drm_display_mode *m = &pinfo->desc->modes[i];
		struct drm_display_mode *mode;
""")
edit(P, """		drm_mode_set_name(mode);
		drm_mode_probed_add(connector, mode);
	}

	connector->display_info.width_mm = pinfo->desc->width_mm;
	connector->display_info.height_mm = pinfo->desc->height_mm;
	connector->display_info.bpc = pinfo->desc->bpc;
""", """		drm_mode_set_name(mode);
		drm_mode_probed_add(connector, mode);
		max_vrefresh = max_t(unsigned int, max_vrefresh,
				     drm_mode_vrefresh(mode));
	}

	connector->display_info.width_mm = pinfo->desc->width_mm;
	connector->display_info.height_mm = pinfo->desc->height_mm;
	connector->display_info.bpc = pinfo->desc->bpc;
	if (pinfo->desc->min_vrefresh) {
		connector->display_info.monitor_range.min_vfreq =
			pinfo->desc->min_vrefresh;
		connector->display_info.monitor_range.max_vfreq = max_vrefresh;
	}
""")
edit(P, """static const struct panel_desc dc1_sharp_desc = {
	.modes = dc1_sharp_modes,
	.num_modes = ARRAY_SIZE(dc1_sharp_modes),
""", """static const struct panel_desc dc1_sharp_desc = {
	.modes = dc1_sharp_modes,
	.num_modes = ARRAY_SIZE(dc1_sharp_modes),
	.min_vrefresh = 6,
""")
commit("drm/panel: novatek-nt36523: Report the refresh rate range of the DC-1 panel",
       """The 60 Hz and 120 Hz modes of the Daylight DC-1's Sharp panel differ only
in the vertical front porch, and the panel follows other porch lengths as
well: it keeps its image for as long as the porch lasts. Stretching the
porch on a running panel gave every rate that was tried from 118 Hz down
to 5.7 Hz, the longest porch the DSI host of the tablet can make, without
visible flicker in short tests.

Report 6 Hz up to the rate of the fastest mode as the panel's range of
refresh rates, so that a DSI host that can vary the front porch can offer
a variable refresh rate.""")

# ------------------------------------------------------------ 3: DSI VFP early stop
D = M + "mtk_dsi.c"
edit(D, """#define DSI_VFP_NL		0x28
""", """#define DSI_VFP_NL		0x28
#define VFP_NL				GENMASK(14, 0)
""")
edit(D, """#define DSI_HEIGHT				GENMASK(30, 16)
#define DSI_WIDTH				GENMASK(14, 0)
""", """#define DSI_HEIGHT				GENMASK(30, 16)
#define DSI_WIDTH				GENMASK(14, 0)
#define DSI_VFP_EARLY_STOP	0x3c
#define VFP_EARLY_STOP_EN		BIT(0)
#define VFP_EARLY_STOP			BIT(8)
#define VFP_EARLY_STOP_MIN_NL		GENMASK(30, 16)
""")
edit(D, """/* How long the IRQ handler acknowledges a busy engine before giving up */
#define DSI_IRQ_BUSY_TIMEOUT_US		1000
""", """/* How long the IRQ handler acknowledges a busy engine before giving up */
#define DSI_IRQ_BUSY_TIMEOUT_US		1000

/*
 * Part of the longest frame that is not counted on when the refresh rate is
 * variable: 1/32 of it for a link that runs faster than the pixel clock of
 * the mode says, plus the time an update of the frame may take.
 */
#define DSI_VRR_GUARD_SHIFT		5
#define DSI_VRR_GUARD_NS		(200 * NSEC_PER_USEC)
""")
edit(D, """	bool vdo_timing_aligned_wc;
	bool has_frame_done_int;
};
""", """	bool vdo_timing_aligned_wc;
	bool has_frame_done_int;
	bool has_vfp_early_stop;
};
""")
edit(D, """	int irq;
	bool stop_at_frame_done;
	const struct mtk_dsi_driver_data *driver_data;
};
""", """	int irq;
	bool stop_at_frame_done;

	/* Variable refresh rate */
	spinlock_t vrr_lock;
	bool vrr;
	ktime_t vrr_frame_after;
	u64 vrr_hold_ns;

	const struct mtk_dsi_driver_data *driver_data;
};
""")
edit(D, """	mtk_dsi_set_vm_cmd(dsi);
	mtk_dsi_config_vdo_timing(dsi);
	mtk_dsi_set_interrupt_enable(dsi);
""", """	mtk_dsi_set_vm_cmd(dsi);
	mtk_dsi_config_vdo_timing(dsi);
	if (dsi->driver_data->has_vfp_early_stop)
		writel(0, dsi->regs + DSI_VFP_EARLY_STOP);
	mtk_dsi_set_interrupt_enable(dsi);
""")
edit(D, """	phy_power_off(dsi->phy);
	pm_runtime_put(dsi->host.dev);

	dsi->lanes_ready = false;
}
""", """	phy_power_off(dsi->phy);
	pm_runtime_put(dsi->host.dev);

	dsi->lanes_ready = false;
	dsi->vrr = false;
}
""")
edit(D, """static void mtk_dsi_bridge_atomic_disable(struct drm_bridge *bridge,
					  struct drm_atomic_commit *state)
{
	struct mtk_dsi *dsi = bridge_to_dsi(bridge);

	mtk_output_dsi_disable(dsi);
}
""", """/*
 * Variable refresh rate with "VFP early stop"
 *
 * The vertical front porch is programmed to the length that gives the
 * panel's lowest refresh rate, and a trigger ends it as soon as it is as long
 * as the porch of the mode, which gives the highest rate. The trigger can be
 * written at any time: it is kept until the next porch has that length, and
 * reads back as set until the frame after that porch has started.
 *
 * The CPU changes the frame while the pipeline is idle, between two frames.
 * The next frame must not start meanwhile, and the hardware does not tell
 * how far a porch is: DSI_VFP_NL takes effect at the start of a frame, so a
 * porch in progress cannot be made longer, and no register counts its lines.
 * But when the pipeline is idle and no trigger is pending, the last frame
 * started after the last trigger was written, so the next one does not start
 * by itself before the longest frame time has passed since that write. To
 * keep this useful, the CRTC starts every frame itself, also when it only
 * repeats the last one: mtk_dsi_vrr_start_frame() tells by when.
 */
static void mtk_dsi_vrr_trigger(struct mtk_dsi *dsi)
{
	dsi->vrr_frame_after = ktime_get();
	writel(VFP_EARLY_STOP_EN | VFP_EARLY_STOP |
	       FIELD_PREP(VFP_EARLY_STOP_MIN_NL, dsi->vm.vfront_porch),
	       dsi->regs + DSI_VFP_EARLY_STOP);
}

static void mtk_dsi_vrr_stop(struct mtk_dsi *dsi)
{
	unsigned long flags;

	spin_lock_irqsave(&dsi->vrr_lock, flags);
	if (dsi->vrr) {
		/*
		 * Back to the porch of the mode from the next frame on, and
		 * end a stretched porch that is in progress. Early stop
		 * stays enabled, as disabling it drops the trigger; without
		 * triggers and with the porch of the mode it changes nothing.
		 */
		writel(dsi->vm.vfront_porch, dsi->regs + DSI_VFP_NL);
		mtk_dsi_vrr_trigger(dsi);
		dsi->vrr = false;
	}
	spin_unlock_irqrestore(&dsi->vrr_lock, flags);
}

static void mtk_dsi_bridge_atomic_disable(struct drm_bridge *bridge,
					  struct drm_atomic_commit *state)
{
	struct mtk_dsi *dsi = bridge_to_dsi(bridge);

	/* The panel is switched off with commands, between frames */
	mtk_dsi_vrr_stop(dsi);
	mtk_output_dsi_disable(dsi);
}
""")
edit(D, """void mtk_dsi_ddp_stop(struct device *dev)
{
	struct mtk_dsi *dsi = dev_get_drvdata(dev);

	mtk_dsi_poweroff(dsi);
}
""", """void mtk_dsi_ddp_stop(struct device *dev)
{
	struct mtk_dsi *dsi = dev_get_drvdata(dev);

	mtk_dsi_poweroff(dsi);
}

bool mtk_dsi_vrr_enable(struct device *dev)
{
	struct mtk_dsi *dsi = dev_get_drvdata(dev);
	struct videomode *vm = &dsi->vm;
	u32 htotal = vm->hactive + vm->hfront_porch + vm->hsync_len +
		     vm->hback_porch;
	u32 lines = vm->vsync_len + vm->vback_porch + vm->vactive;
	u32 min_vfreq, max_lines, vfp;
	u64 frame_ns, hold_ns;
	unsigned long flags;

	if (!dsi->driver_data->has_vfp_early_stop ||
	    !(dsi->mode_flags & MIPI_DSI_MODE_VIDEO) || !vm->pixelclock)
		return false;

	min_vfreq = dsi->connector->display_info.monitor_range.min_vfreq;
	if (!min_vfreq)
		return false;

	max_lines = div_u64(vm->pixelclock, htotal * min_vfreq);
	if (max_lines <= lines + vm->vfront_porch)
		return false;
	vfp = min_t(u32, max_lines - lines, FIELD_MAX(VFP_NL));

	/* The longest frame must leave time after the frame of the mode */
	frame_ns = div64_ul((u64)(lines + vm->vfront_porch) * htotal *
			    NSEC_PER_SEC, vm->pixelclock);
	hold_ns = div64_ul((u64)(lines + vfp) * htotal * NSEC_PER_SEC,
			   vm->pixelclock);
	hold_ns -= hold_ns >> DSI_VRR_GUARD_SHIFT;
	if (hold_ns <= frame_ns + DSI_VRR_GUARD_NS)
		return false;

	spin_lock_irqsave(&dsi->vrr_lock, flags);
	if (dsi->enabled) {
		/*
		 * The porch has the new length from the next frame on. The
		 * trigger changes nothing in a porch of the old length, and
		 * is set until that frame has started.
		 */
		dsi->vrr_hold_ns = hold_ns - DSI_VRR_GUARD_NS;
		writel(vfp, dsi->regs + DSI_VFP_NL);
		mtk_dsi_vrr_trigger(dsi);
		dsi->vrr = true;
	}
	spin_unlock_irqrestore(&dsi->vrr_lock, flags);

	return dsi->vrr;
}

void mtk_dsi_vrr_disable(struct device *dev)
{
	mtk_dsi_vrr_stop(dev_get_drvdata(dev));
}

/*
 * What happens about the next frame; meaningful while the pipeline is idle,
 * that is when it has finished the last frame.
 */
enum mtk_vrr_state mtk_dsi_vrr_state(struct device *dev)
{
	struct mtk_dsi *dsi = dev_get_drvdata(dev);
	enum mtk_vrr_state state = MTK_VRR_FRAME_STARTING;
	ktime_t now = ktime_get();
	unsigned long flags;

	spin_lock_irqsave(&dsi->vrr_lock, flags);
	if (dsi->vrr &&
	    !(readl(dsi->regs + DSI_VFP_EARLY_STOP) & VFP_EARLY_STOP)) {
		if (ktime_before(now, ktime_add_ns(dsi->vrr_frame_after,
						   dsi->vrr_hold_ns)))
			state = MTK_VRR_FRAME_HELD;
		else
			state = MTK_VRR_FRAME_DUE;
	}
	spin_unlock_irqrestore(&dsi->vrr_lock, flags);

	return state;
}

/*
 * Start the next frame: now if the porch is long enough, else as soon as it
 * is. Returns the time in ns within which to call this again.
 */
u64 mtk_dsi_vrr_start_frame(struct device *dev)
{
	struct mtk_dsi *dsi = dev_get_drvdata(dev);
	unsigned long flags;
	u64 ns = 0;

	spin_lock_irqsave(&dsi->vrr_lock, flags);
	if (dsi->vrr) {
		mtk_dsi_vrr_trigger(dsi);
		ns = dsi->vrr_hold_ns;
	}
	spin_unlock_irqrestore(&dsi->vrr_lock, flags);

	return ns;
}
""")
edit(D, """	init_waitqueue_head(&dsi->irq_wait_queue);
	dsi->irq = irq_num;
""", """	init_waitqueue_head(&dsi->irq_wait_queue);
	spin_lock_init(&dsi->vrr_lock);
	dsi->irq = irq_num;
""")
edit(D, """		ret = PTR_ERR(dsi->connector);
		goto err_cleanup_encoder;
	}

	return 0;
""", """		ret = PTR_ERR(dsi->connector);
		goto err_cleanup_encoder;
	}

	if (dsi->driver_data->has_vfp_early_stop &&
	    (dsi->mode_flags & MIPI_DSI_MODE_VIDEO))
		drm_connector_attach_vrr_capable_property(dsi->connector);

	return 0;
""")
edit(D, """	.vdo_timing_aligned_wc = true,
	.has_frame_done_int = true,
};
""", """	.vdo_timing_aligned_wc = true,
	.has_frame_done_int = true,
	.has_vfp_early_stop = true,
};
""")
edit(M + "mtk_disp_drv.h", """#include <linux/soc/mediatek/mtk-mutex.h>
#include "mtk_mdp_rdma.h"
""", """#include <linux/soc/mediatek/mtk-mutex.h>
#include "mtk_ddp_comp.h"
#include "mtk_mdp_rdma.h"
""")
edit(M + "mtk_disp_drv.h", """unsigned int mtk_dsi_encoder_index(struct device *dev);
""", """unsigned int mtk_dsi_encoder_index(struct device *dev);
bool mtk_dsi_vrr_enable(struct device *dev);
void mtk_dsi_vrr_disable(struct device *dev);
enum mtk_vrr_state mtk_dsi_vrr_state(struct device *dev);
u64 mtk_dsi_vrr_start_frame(struct device *dev);
""")
edit(M + "mtk_ddp_comp.c", """	.encoder_index = mtk_dsi_encoder_index,
""", """	.encoder_index = mtk_dsi_encoder_index,
	.vrr_enable = mtk_dsi_vrr_enable,
	.vrr_disable = mtk_dsi_vrr_disable,
	.vrr_state = mtk_dsi_vrr_state,
	.vrr_start_frame = mtk_dsi_vrr_start_frame,
""")
H = M + "mtk_ddp_comp.h"
edit(H, """struct mtk_ddp_comp;
struct cmdq_pkt;
struct mtk_ddp_comp_funcs {""", """/*
 * What an output with a variable refresh rate does about the next frame:
 * @MTK_VRR_FRAME_STARTING: it starts the frame as soon as it can
 * @MTK_VRR_FRAME_HELD: it waits to be told, for long enough to change the
 *	frame before
 * @MTK_VRR_FRAME_DUE: it waits to be told, but may start the frame by itself
 *	at any moment
 */
enum mtk_vrr_state {
	MTK_VRR_FRAME_STARTING,
	MTK_VRR_FRAME_HELD,
	MTK_VRR_FRAME_DUE,
};

struct mtk_ddp_comp;
struct cmdq_pkt;
struct mtk_ddp_comp_funcs {""")
edit(H, """	void (*set_dsc_config)(struct device *dev,
			       const struct drm_dsc_config *dsc);
};
""", """	void (*set_dsc_config)(struct device *dev,
			       const struct drm_dsc_config *dsc);
	bool (*vrr_enable)(struct device *dev);
	void (*vrr_disable)(struct device *dev);
	enum mtk_vrr_state (*vrr_state)(struct device *dev);
	u64 (*vrr_start_frame)(struct device *dev);
};
""")
edit(H, """static inline void mtk_ddp_comp_encoder_index_set(struct mtk_ddp_comp *comp)
{
	if (comp->funcs && comp->funcs->encoder_index)
		comp->encoder_index = (int)comp->funcs->encoder_index(comp->dev);
}
""", """static inline void mtk_ddp_comp_encoder_index_set(struct mtk_ddp_comp *comp)
{
	if (comp->funcs && comp->funcs->encoder_index)
		comp->encoder_index = (int)comp->funcs->encoder_index(comp->dev);
}

static inline bool mtk_ddp_comp_vrr_enable(struct mtk_ddp_comp *comp)
{
	if (comp->funcs && comp->funcs->vrr_enable)
		return comp->funcs->vrr_enable(comp->dev);

	return false;
}

static inline void mtk_ddp_comp_vrr_disable(struct mtk_ddp_comp *comp)
{
	if (comp->funcs && comp->funcs->vrr_disable)
		comp->funcs->vrr_disable(comp->dev);
}

static inline enum mtk_vrr_state mtk_ddp_comp_vrr_state(struct mtk_ddp_comp *comp)
{
	if (comp->funcs && comp->funcs->vrr_state)
		return comp->funcs->vrr_state(comp->dev);

	return MTK_VRR_FRAME_STARTING;
}

static inline u64 mtk_ddp_comp_vrr_start_frame(struct mtk_ddp_comp *comp)
{
	if (comp->funcs && comp->funcs->vrr_start_frame)
		return comp->funcs->vrr_start_frame(comp->dev);

	return 0;
}
""")
commit("drm/mediatek: dsi: Add VFP early stop for a variable refresh rate",
       """The DSI host of MT6789 can end the vertical front porch of a video mode
frame on request. MediaTek calls this "VFP early stop" and uses it for
"Msync 2.0" in its vendor kernel. With the porch programmed for the lowest
refresh rate of the panel, the refresh rate follows the requests.

Measured on MT6789 with the stream running:

- DSI_VFP_NL takes effect at the start of a frame. A porch in progress
  keeps its length.
- The trigger bit ends the porch at once, or as soon as the porch has its
  minimum length (MIN_NL) when it is written before that. Written while a
  frame is sent, it applies to the porch after that frame. The bit reads
  back as set until the frame after the porch has started.
- Without a trigger the porch has its full length.
- Nothing counts the lines of the porch.

Add what the CRTC needs for a variable refresh rate: enabling and
disabling it, starting the next frame, and telling what happens about the
next frame if the CRTC does nothing. The pipeline is updated by the CPU
between two frames, so the CRTC has to know that the next frame does not
start during an update, and the hardware does not tell how far a porch
is. But when the pipeline is idle and no trigger is pending, the last
frame started after the last trigger was written, so the next one does
not start by itself before the longest frame time has passed since that
write. For this to be of use, the CRTC has to start every frame, also
when it only repeats the last one; starting a frame returns the time it
has for that. A slice of the longest frame time is not counted on, for a
link that is faster than the pixel clock of the mode says and for the
update itself.

The panel is switched off with DSI commands while the stream still runs,
before the CRTC is disabled. Go back to the fixed rate before that.

The lowest rate is the low end of the range of refresh rates the panel
reports. The connector gets the "vrr_capable" property; the bridge
connector sets it when the panel reports such a range.""")

# ------------------------------------------------------------ 4: OVL
O = M + "mtk_disp_ovl.c"
edit(O, """#define DISP_REG_OVL_FLOW_CTRL_DBG		0x0240
""", """#define DISP_REG_OVL_FLOW_CTRL_DBG		0x0240
#define OVL_FLOW_STATE					GENMASK(9, 0)
#define OVL_FLOW_STATE_WAIT_SOF				BIT(1)
""")
edit(O, """void mtk_ovl_enable_vblank(struct device *dev)
{
""", """/* Has the OVL finished its frame, and not started the next one? */
bool mtk_ovl_frame_idle(struct device *dev)
{
	struct mtk_disp_ovl *ovl = dev_get_drvdata(dev);
	u32 val = readl(ovl->regs + DISP_REG_OVL_FLOW_CTRL_DBG);

	return (val & OVL_FLOW_STATE) == OVL_FLOW_STATE_WAIT_SOF;
}

void mtk_ovl_enable_vblank(struct device *dev)
{
""")
edit(M + "mtk_disp_drv.h", """void mtk_ovl_enable_vblank(struct device *dev);
""", """void mtk_ovl_enable_vblank(struct device *dev);
bool mtk_ovl_frame_idle(struct device *dev);
""")
edit(M + "mtk_ddp_comp.c", """	.enable_vblank = mtk_ovl_enable_vblank,
	.disable_vblank = mtk_ovl_disable_vblank,
""", """	.enable_vblank = mtk_ovl_enable_vblank,
	.disable_vblank = mtk_ovl_disable_vblank,
	.frame_idle = mtk_ovl_frame_idle,
""")
edit(H, """	void (*enable_vblank)(struct device *dev);
	void (*disable_vblank)(struct device *dev);
""", """	void (*enable_vblank)(struct device *dev);
	void (*disable_vblank)(struct device *dev);
	bool (*frame_idle)(struct device *dev);
""")
edit(H, """static inline bool mtk_ddp_comp_vrr_enable(struct mtk_ddp_comp *comp)
""", """/* false also if the component cannot tell */
static inline bool mtk_ddp_comp_frame_idle(struct mtk_ddp_comp *comp)
{
	if (comp->funcs && comp->funcs->frame_idle)
		return comp->funcs->frame_idle(comp->dev);

	return false;
}

static inline bool mtk_ddp_comp_vrr_enable(struct mtk_ddp_comp *comp)
""")
commit("drm/mediatek: ovl: Tell whether the OVL waits for the next frame",
       """The state machine of the OVL can be read from its flow control debug
register. On MT6789 it changes from processing to waiting for the start
of the next frame at the moment the frame done interrupt is raised, and
back at the start of the next frame, which is the start of the vertical
sync of the DSI.

Add a component function that tells whether the OVL is in that state. A
CRTC with a variable refresh rate updates the pipeline whenever it is
idle, not only from the frame done interrupt, and has to tell a frame done
interrupt that is handled late from one that is in time.""")

# ------------------------------------------------------------ 5: CRTC
C = M + "mtk_crtc.c"
edit(C, """#include <linux/dma-mapping.h>
#include <linux/mailbox_controller.h>
""", """#include <linux/dma-mapping.h>
#include <linux/hrtimer.h>
#include <linux/mailbox_controller.h>
""")
edit(C, """ * @ddp_comp_nr: number of components in ddp_comp
 * @ddp_comp: array of pointers the mtk_ddp_comp structures used by this crtc
""", """ * @ddp_comp_nr: number of components in ddp_comp
 * @vrr: the refresh rate is variable: the driver starts every frame
 * @vrr_timer: starts a frame when the output has waited for its longest time
 * @ddp_comp: array of pointers the mtk_ddp_comp structures used by this crtc
""")
edit(C, """	bool				config_updating;
	/* lock for config_updating to cmd buffer */
	spinlock_t			config_lock;
""", """	bool				config_updating;
	/* lock for config_updating to cmd buffer */
	spinlock_t			config_lock;

	/* written with config_lock held */
	bool				vrr;
	struct hrtimer			vrr_timer;
""")
edit(C, """static void mtk_crtc_update_config(struct mtk_crtc *mtk_crtc, bool needs_vblank)
{
""", """/*
 * Variable refresh rate
 *
 * The output waits in its vertical front porch until the driver starts the
 * next frame. The driver does that when there is something new to show. If
 * that comes up while the pipeline is idle, the new configuration is written
 * and the frame started right away. If it comes up while the pipeline is
 * busy with a frame, both are done when that frame is done, as with a fixed
 * refresh rate. Without anything new, a timer starts the frame once more
 * when the output has waited for its longest time, which is the frame time
 * of the lowest refresh rate.
 *
 * A vblank event marks the start of a frame here.
 */
static struct mtk_ddp_comp *mtk_crtc_output_comp(struct mtk_crtc *mtk_crtc)
{
	return mtk_crtc->ddp_comp[mtk_crtc->ddp_comp_nr - 1];
}

static bool mtk_crtc_update_pending(struct mtk_crtc *mtk_crtc)
{
	struct mtk_crtc_state *state = to_mtk_crtc_state(mtk_crtc->base.state);

	return state->pending_config || mtk_crtc->pending_planes ||
	       mtk_crtc->pending_async_planes || mtk_crtc->pending_needs_vblank;
}

/* Called with config_lock held; @updated: the frame has the queued update */
static void mtk_crtc_vrr_start_frame(struct mtk_crtc *mtk_crtc, bool updated)
{
	u64 ns = mtk_ddp_comp_vrr_start_frame(mtk_crtc_output_comp(mtk_crtc));

	if (ns)
		hrtimer_start(&mtk_crtc->vrr_timer, ns_to_ktime(ns),
			      HRTIMER_MODE_REL);

	/* A repeated frame is not what a queued update waits for */
	if (!updated && mtk_crtc_update_pending(mtk_crtc))
		return;

	drm_crtc_handle_vblank(&mtk_crtc->base);

	if (mtk_crtc->pending_needs_vblank) {
		mtk_crtc_finish_page_flip(mtk_crtc);
		mtk_crtc->pending_needs_vblank = false;
	}
}

/*
 * An update was queued or a frame is done: show a queued update if the
 * pipeline is idle. Called with config_lock held.
 */
static void mtk_crtc_vrr_update(struct mtk_crtc *mtk_crtc)
{
	if (!mtk_crtc_update_pending(mtk_crtc))
		return;

	/* Still busy with a frame: its frame done interrupt comes here */
	if (!mtk_ddp_comp_frame_idle(mtk_crtc->ddp_comp[0]))
		return;

	switch (mtk_ddp_comp_vrr_state(mtk_crtc_output_comp(mtk_crtc))) {
	case MTK_VRR_FRAME_HELD:
		mtk_crtc_ddp_config(&mtk_crtc->base, NULL);
		mtk_crtc_vrr_start_frame(mtk_crtc, true);
		break;
	case MTK_VRR_FRAME_DUE:
		/* Send the old frame once more; the update follows it */
		mtk_crtc_vrr_start_frame(mtk_crtc, false);
		break;
	default:
		/* The update follows the frame that is about to start */
		break;
	}
}

/* Frame done interrupt; returns false if the refresh rate is fixed */
static bool mtk_crtc_vrr_frame_done(struct mtk_crtc *mtk_crtc)
{
	unsigned long flags;

	if (!READ_ONCE(mtk_crtc->vrr))
		return false;

	spin_lock_irqsave(&mtk_crtc->config_lock, flags);
	if (!mtk_crtc->vrr) {
		spin_unlock_irqrestore(&mtk_crtc->config_lock, flags);
		return false;
	}

	if (!mtk_crtc->config_updating)
		mtk_crtc_vrr_update(mtk_crtc);
	spin_unlock_irqrestore(&mtk_crtc->config_lock, flags);

	return true;
}

static enum hrtimer_restart mtk_crtc_vrr_timer(struct hrtimer *timer)
{
	struct mtk_crtc *mtk_crtc = container_of(timer, struct mtk_crtc,
						 vrr_timer);
	unsigned long flags;

	spin_lock_irqsave(&mtk_crtc->config_lock, flags);
	/* Not if a frame was started while this waited for the lock */
	if (mtk_crtc->vrr && !hrtimer_is_queued(timer))
		mtk_crtc_vrr_start_frame(mtk_crtc, false);
	spin_unlock_irqrestore(&mtk_crtc->config_lock, flags);

	return HRTIMER_NORESTART;
}

static void mtk_crtc_vrr_set(struct mtk_crtc *mtk_crtc, bool enable)
{
	struct mtk_ddp_comp *comp = mtk_crtc_output_comp(mtk_crtc);
	struct drm_crtc *crtc = &mtk_crtc->base;
	unsigned long flags;

	if (enable == mtk_crtc->vrr)
		return;

	if (enable) {
		struct mtk_drm_private *priv = crtc->dev->dev_private;

		/*
		 * Frames are started from the CPU, which writes the pipeline
		 * while it is idle: not with shadow registers or a command
		 * queue doing the writes.
		 */
		if (priv->data->shadow_register)
			return;
#if IS_REACHABLE(CONFIG_MTK_CMDQ)
		if (mtk_crtc->cmdq_client.chan)
			return;
#endif

		/* The first component has to tell when the pipeline is idle */
		comp = mtk_crtc->ddp_comp[0];
		if (!comp->funcs || !comp->funcs->frame_idle)
			return;
		comp = mtk_crtc_output_comp(mtk_crtc);

		/* Updates queued while a frame is sent need its interrupt */
		if (drm_crtc_vblank_get(crtc))
			return;

		spin_lock_irqsave(&mtk_crtc->config_lock, flags);
		enable = mtk_ddp_comp_vrr_enable(comp);
		WRITE_ONCE(mtk_crtc->vrr, enable);
		if (enable)
			mtk_crtc_vrr_start_frame(mtk_crtc, false);
		spin_unlock_irqrestore(&mtk_crtc->config_lock, flags);

		if (!enable)
			drm_crtc_vblank_put(crtc);
	} else {
		spin_lock_irqsave(&mtk_crtc->config_lock, flags);
		WRITE_ONCE(mtk_crtc->vrr, false);
		mtk_ddp_comp_vrr_disable(comp);
		spin_unlock_irqrestore(&mtk_crtc->config_lock, flags);

		hrtimer_cancel(&mtk_crtc->vrr_timer);
		drm_crtc_vblank_put(crtc);
	}
}

static void mtk_crtc_update_config(struct mtk_crtc *mtk_crtc, bool needs_vblank)
{
""")
edit(C, """#endif
	spin_lock_irqsave(&mtk_crtc->config_lock, flags);
	mtk_crtc->config_updating = false;
	spin_unlock_irqrestore(&mtk_crtc->config_lock, flags);

#if IS_REACHABLE(CONFIG_MTK_CMDQ)
update_config_out:
""", """#endif
	spin_lock_irqsave(&mtk_crtc->config_lock, flags);
	mtk_crtc->config_updating = false;
	if (mtk_crtc->vrr)
		mtk_crtc_vrr_update(mtk_crtc);
	spin_unlock_irqrestore(&mtk_crtc->config_lock, flags);

#if IS_REACHABLE(CONFIG_MTK_CMDQ)
update_config_out:
""")
edit(C, """	if (!crtc->state)
		return;

#if IS_REACHABLE(CONFIG_MTK_CMDQ)
	if (!priv->data->shadow_register && !mtk_crtc->cmdq_client.chan)
""", """	if (!crtc->state)
		return;

	if (mtk_crtc_vrr_frame_done(mtk_crtc))
		return;

#if IS_REACHABLE(CONFIG_MTK_CMDQ)
	if (!priv->data->shadow_register && !mtk_crtc->cmdq_client.chan)
""")
edit(C, """	drm_dbg_driver(dev, "%s %d\\n", __func__, crtc->base.id);
	if (!mtk_crtc->enabled)
		return;

	/* Set all pending plane state to disabled */
""", """	drm_dbg_driver(dev, "%s %d\\n", __func__, crtc->base.id);
	if (!mtk_crtc->enabled)
		return;

	mtk_crtc_vrr_set(mtk_crtc, false);

	/* Set all pending plane state to disabled */
""")
edit(C, """			mtk_ddp_ctm_set(mtk_crtc->ddp_comp[i], crtc->state);
		}
	mtk_crtc_update_config(mtk_crtc, !!mtk_crtc->event);
""", """			mtk_ddp_ctm_set(mtk_crtc->ddp_comp[i], crtc->state);
		}
	mtk_crtc_vrr_set(mtk_crtc, crtc->state->vrr_enabled);
	mtk_crtc_update_config(mtk_crtc, !!mtk_crtc->event);
""")
edit(C, """	mutex_init(&mtk_crtc->hw_lock);
	spin_lock_init(&mtk_crtc->config_lock);
""", """	mutex_init(&mtk_crtc->hw_lock);
	spin_lock_init(&mtk_crtc->config_lock);
	hrtimer_setup(&mtk_crtc->vrr_timer, mtk_crtc_vrr_timer, CLOCK_MONOTONIC,
		      HRTIMER_MODE_REL);
""")
commit("drm/mediatek: crtc: Support a variable refresh rate",
       """Let userspace vary the refresh rate with the CRTC's VRR_ENABLED property
when the output supports it, which for now is the DSI host of MT6789.

The output then waits in its vertical front porch until the CRTC starts
the next frame. The CRTC does that when an update is queued:

- If the pipeline is idle and the output keeps waiting for long enough,
  write the new configuration and start the frame right away, from the
  commit.
- If the pipeline is busy with a frame, do both when that frame is done,
  in the frame done interrupt, as with a fixed refresh rate. That
  interrupt stays enabled while the rate is variable.
- If the output is about to stop waiting, start a frame with the old
  configuration and treat the update like in the second case.

Without an update, a timer starts the frame again when the output has
waited for its longest time, which makes the lowest refresh rate. This
is the "timeout" of the VRR_ENABLED documentation (the porch is extended
"until page-flip or timeout", the maximum from the minimum rate), not a
refresh policy: the output would repeat the frame by itself a little
later, but then nothing would tell for how long it keeps waiting after
that, and the CPU must know when it may write the pipeline.

Whether the pipeline is idle is asked from its first component, as the
frame done interrupt alone does not tell: it can be handled after the
next frame was started from a commit.

This is for pipelines whose registers the CPU writes while the pipeline
is idle: VRR is refused with shadow registers or a command queue.

While the rate is variable, vblank events mark the start of a frame, and
a page flip event carries the time at which the frame with the new buffer
was started.""")
