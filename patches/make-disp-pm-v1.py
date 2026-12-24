#!/usr/bin/env python3
"""Build series 21 (let the display power domain turn off) on top of series 12.

Run inside a clean kernel worktree at opensol/12-mt6789-display (cwd).
Produces:

  1. drm/mediatek: Enable runtime PM in the COLOR, CCORR, AAL and GAMMA blocks
  2. drm/mediatek: dsi: Hold a runtime PM reference while the host is used
  3. soc: mediatek: mtk-mutex: Enable runtime PM
  4. drm/mediatek: Add a driver for the components without one
  5. drm/mediatek: Don't ask for a CMDQ channel without a mailbox

Why (DC-1, opensol63, 2026-11-15): with the screen blanked the DISP power
domain stays on for two reasons. (a) genpd counts devices without runtime PM
as always active, and COLOR/CCORR/AAL/GAMMA/mutex/DSI never enable it. (b)
DSC, DITHER and POSTMASK have DT nodes with power-domains but no driver
(DRM programs them through their DDP ops), so the power controller's
sync_state() never runs ("sync_state() pending due to 14012000.dsc") and
genpd keeps every domain that was on at boot powered (stay_on).

While the CRTC runs, mtk_crtc_atomic_enable() holds a runtime-PM reference on
the first component (OVL), which keeps the shared domain on; COLOR, CCORR,
AAL and GAMMA are only programmed in that window. The DSI host takes its own
reference (review 2026-11-22: the panel driver may send commands at any
time). Patch 4 (review 2026-11-22: two owners for one device's drvdata) gives
DITHER, DSC, OD, POSTMASK and UFOE one driver that maps their registers,
takes their clock and sets their driver data; mtk_ddp_comp_init() only looks
the device up. See docs/display.md.
"""
import subprocess
import sys

ME = "Alex Pawlowski <pawlowski.alx@gmail.com>"
D = "drivers/gpu/drm/mediatek/"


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


PM_INC = ("#include <linux/platform_device.h>\n",
          "#include <linux/platform_device.h>\n#include <linux/pm_runtime.h>\n")

for name in ("color", "ccorr", "aal", "gamma"):
    f = D + f"mtk_disp_{name}.c"
    edit(f, *PM_INC)
    edit(f, """	priv->data = of_device_get_match_data(dev);
	platform_set_drvdata(pdev, priv);
""", """	priv->data = of_device_get_match_data(dev);
	platform_set_drvdata(pdev, priv);

	ret = devm_pm_runtime_enable(dev);
	if (ret)
		return ret;
""")

commit("drm/mediatek: Enable runtime PM in the COLOR, CCORR, AAL and GAMMA blocks",
       "These blocks share the display power domain with OVL and RDMA but\n"
       "never enable runtime PM, so genpd counts them as always active and the\n"
       "domain stays powered while the display is off.\n\n"
       "They don't need references of their own: they are only programmed\n"
       "while the CRTC is enabled, and mtk_crtc_atomic_enable() holds a\n"
       "reference on the first component of the path for that time, which\n"
       "keeps the shared domain on. Enable runtime PM so that they no longer\n"
       "pin the domain.")

# ------------------------------------------------------------ 2: DSI
D_DSI = D + "mtk_dsi.c"
edit(D_DSI, *PM_INC)
edit(D_DSI, """	dsi->irq = irq_num;

	platform_set_drvdata(pdev, dsi);
""", """	dsi->irq = irq_num;

	platform_set_drvdata(pdev, dsi);

	ret = devm_pm_runtime_enable(dev);
	if (ret)
		return ret;
""")
edit(D_DSI, """	ret = clk_set_rate(dsi->hs_clk, dsi->data_rate);
	if (ret < 0) {
		dev_err(dev, "Failed to set data rate: %d\\n", ret);
		goto err_refcount;
	}
""", """	ret = pm_runtime_resume_and_get(dev);
	if (ret < 0) {
		dev_err(dev, "Failed to resume: %d\\n", ret);
		goto err_refcount;
	}

	ret = clk_set_rate(dsi->hs_clk, dsi->data_rate);
	if (ret < 0) {
		dev_err(dev, "Failed to set data rate: %d\\n", ret);
		goto err_pm_put;
	}
""")
edit(D_DSI, """err_phy_power_off:
	phy_power_off(dsi->phy);
err_refcount:
	dsi->refcount--;
	return ret;
""", """err_phy_power_off:
	phy_power_off(dsi->phy);
err_pm_put:
	pm_runtime_put(dev);
err_refcount:
	dsi->refcount--;
	return ret;
""")
edit(D_DSI, """	clk_disable_unprepare(dsi->engine_clk);
	clk_disable_unprepare(dsi->digital_clk);

	phy_power_off(dsi->phy);

	dsi->lanes_ready = false;
""", """	clk_disable_unprepare(dsi->engine_clk);
	clk_disable_unprepare(dsi->digital_clk);

	phy_power_off(dsi->phy);
	pm_runtime_put(dsi->host.dev);

	dsi->lanes_ready = false;
""")
edit(D_DSI, """	if (!dsi->driver_data->has_frame_done_int)
		return;
	if (clk_prepare_enable(dsi->engine_clk))
		return;
	if (clk_prepare_enable(dsi->digital_clk))
		goto out_engine_clk;
""", """	if (!dsi->driver_data->has_frame_done_int)
		return;
	if (pm_runtime_resume_and_get(dev))
		return;
	if (clk_prepare_enable(dsi->engine_clk))
		goto out_pm_put;
	if (clk_prepare_enable(dsi->digital_clk))
		goto out_engine_clk;
""")
edit(D_DSI, """	clk_disable_unprepare(dsi->digital_clk);
out_engine_clk:
	clk_disable_unprepare(dsi->engine_clk);
}
""", """	clk_disable_unprepare(dsi->digital_clk);
out_engine_clk:
	clk_disable_unprepare(dsi->engine_clk);
out_pm_put:
	pm_runtime_put(dev);
}
""")
edit(D_DSI, """static ssize_t mtk_dsi_host_transfer(struct mipi_dsi_host *host,
				     const struct mipi_dsi_msg *msg)
{
	struct mtk_dsi *dsi = host_to_dsi(host);
	struct drm_device *drm = dsi->bridge.dev;
""", """static ssize_t mtk_dsi_transfer(struct mtk_dsi *dsi,
				const struct mipi_dsi_msg *msg)
{
	struct drm_device *drm = dsi->bridge.dev;
""")
edit(D_DSI, """static const struct mipi_dsi_host_ops mtk_dsi_ops = {
""", """static ssize_t mtk_dsi_host_transfer(struct mipi_dsi_host *host,
				     const struct mipi_dsi_msg *msg)
{
	struct mtk_dsi *dsi = host_to_dsi(host);
	ssize_t ret;

	/* The peripheral may send commands at any time, e.g. for a backlight */
	ret = pm_runtime_resume_and_get(host->dev);
	if (ret < 0)
		return ret;

	ret = mtk_dsi_transfer(dsi, msg);

	pm_runtime_put(host->dev);

	return ret;
}

static const struct mipi_dsi_host_ops mtk_dsi_ops = {
""")
commit("drm/mediatek: dsi: Hold a runtime PM reference while the host is used",
       "The DSI host shares the display power domain with the rest of the\n"
       "pipeline but never enables runtime PM, so genpd counts it as always\n"
       "active and the domain stays powered while the display is off.\n\n"
       "Unlike the other components of the path, the host is not only used\n"
       "while the CRTC holds the domain: the panel driver can send commands\n"
       "whenever it likes, for instance to set a DCS backlight, and the boot\n"
       "video stream is stopped when the host is bound. Enable runtime PM and\n"
       "hold a reference while the host is powered on, while it stops the boot\n"
       "stream and for the duration of each transfer.")

M = "drivers/soc/mediatek/mtk-mutex.c"
edit(M, *PM_INC)
edit(M, """	platform_set_drvdata(pdev, mtx);
""", """	platform_set_drvdata(pdev, mtx);

	ret = devm_pm_runtime_enable(dev);
	if (ret)
		return ret;
""")
commit("soc: mediatek: mtk-mutex: Enable runtime PM",
       "The display mutex sits in the display power domain but never enables\n"
       "runtime PM, so genpd counts it as always active and the domain stays\n"
       "powered while the display is off. Its users already keep the domain\n"
       "on while they use it (DRM through its first component). Enable\n"
       "runtime PM so that it no longer pins the domain.")

# ------------------------------------------------------------ 4: one driver for DITHER, DSC, OD, POSTMASK, UFOE
C = D + "mtk_ddp_comp.c"
edit(C, """#include <linux/clk.h>
#include <linux/of.h>
#include <linux/of_address.h>
#include <linux/of_platform.h>
""", """#include <linux/clk.h>
#include <linux/component.h>
#include <linux/of.h>
#include <linux/of_platform.h>
""")
edit(C, *PM_INC)
edit(C, """static void mtk_ddp_comp_clk_put(void *_clk)
{
	struct clk *clk = _clk;

	clk_put(clk);
}

""", "")
edit(C, """static const struct of_device_id mtk_dsc_encoder_match[] = {
	{ .compatible = "mediatek,mt6789-disp-dsc", .data = &mt6789_dsc_data },
	{ /* sentinel */ }
};

""", "")
edit(C, """	struct platform_device *comp_pdev;
	enum mtk_ddp_comp_type type;
	struct mtk_ddp_comp_dev *priv;
	int ret;

	if (comp_id >= DDP_COMPONENT_DRM_ID_MAX)
		return -EINVAL;

	type = mtk_ddp_matches[comp_id].type;

	comp->id = comp_id;
""", """	struct platform_device *comp_pdev;

	if (comp_id >= DDP_COMPONENT_DRM_ID_MAX)
		return -EINVAL;

	comp->id = comp_id;
""")
edit(C, """	ret = devm_add_action_or_reset(dev, mtk_ddp_comp_put_device, comp->dev);
	if (ret)
		return ret;

	if (type == MTK_DISP_AAL ||
	    type == MTK_DISP_BLS ||
	    type == MTK_DISP_CCORR ||
	    type == MTK_DISP_COLOR ||
	    type == MTK_DISP_GAMMA ||
	    type == MTK_DISP_MERGE ||
	    type == MTK_DISP_OVL ||
	    type == MTK_DISP_OVL_2L ||
	    type == MTK_DISP_PWM ||
	    type == MTK_DISP_RDMA ||
	    type == MTK_DPI ||
	    type == MTK_DP_INTF ||
	    type == MTK_DSI)
		return 0;

	priv = devm_kzalloc_obj(dev, *priv);
	if (!priv)
		return -ENOMEM;

	priv->regs = devm_of_iomap(dev, node, 0, NULL);
	if (IS_ERR(priv->regs))
		return PTR_ERR(priv->regs);

	priv->clk = of_clk_get(node, 0);
	if (IS_ERR(priv->clk))
		return PTR_ERR(priv->clk);

	ret = devm_add_action_or_reset(dev, mtk_ddp_comp_clk_put, priv->clk);
	if (ret)
		return ret;

	if (type == MTK_DISP_DSC) {
		const struct of_device_id *match;

		match = of_match_node(mtk_dsc_encoder_match, node);
		if (match)
			priv->dsc = match->data;
	}

#if IS_REACHABLE(CONFIG_MTK_CMDQ)
	ret = cmdq_dev_get_client_reg(comp->dev, &priv->cmdq_reg, 0);
	if (ret)
		dev_dbg(comp->dev, "get mediatek,gce-client-reg fail!\\n");
#endif

	platform_set_drvdata(comp_pdev, priv);

	return 0;
}
""", """	return devm_add_action_or_reset(dev, mtk_ddp_comp_put_device, comp->dev);
}

/*
 * DITHER, DSC, OD, POSTMASK and UFOE are programmed through the DDP component
 * ops in this file. This driver owns their devices: it maps their registers,
 * takes their clock and enables runtime PM. Their nodes are in the display
 * power domain, so they must not stay unbound either: that would keep the
 * power controller's sync_state() from running.
 */
static int mtk_ddp_comp_drv_bind(struct device *dev, struct device *master,
				 void *data)
{
	return 0;
}

static void mtk_ddp_comp_drv_unbind(struct device *dev, struct device *master,
				    void *data)
{
}

static const struct component_ops mtk_ddp_comp_component_ops = {
	.bind = mtk_ddp_comp_drv_bind,
	.unbind = mtk_ddp_comp_drv_unbind,
};

static int mtk_ddp_comp_drv_probe(struct platform_device *pdev)
{
	struct device *dev = &pdev->dev;
	struct mtk_ddp_comp_dev *priv;
	int ret;

	priv = devm_kzalloc_obj(dev, *priv);
	if (!priv)
		return -ENOMEM;

	priv->regs = devm_platform_ioremap_resource(pdev, 0);
	if (IS_ERR(priv->regs))
		return dev_err_probe(dev, PTR_ERR(priv->regs),
				     "failed to map registers\\n");

	priv->clk = devm_clk_get(dev, NULL);
	if (IS_ERR(priv->clk))
		return dev_err_probe(dev, PTR_ERR(priv->clk),
				     "failed to get clock\\n");

	/* DSC encoder data, for the DSC blocks that encode */
	priv->dsc = of_device_get_match_data(dev);

#if IS_REACHABLE(CONFIG_MTK_CMDQ)
	ret = cmdq_dev_get_client_reg(dev, &priv->cmdq_reg, 0);
	if (ret)
		dev_dbg(dev, "get mediatek,gce-client-reg fail!\\n");
#endif

	platform_set_drvdata(pdev, priv);

	ret = devm_pm_runtime_enable(dev);
	if (ret)
		return ret;

	ret = component_add(dev, &mtk_ddp_comp_component_ops);
	if (ret)
		return dev_err_probe(dev, ret, "failed to add component\\n");

	return 0;
}

static void mtk_ddp_comp_drv_remove(struct platform_device *pdev)
{
	component_del(&pdev->dev, &mtk_ddp_comp_component_ops);
}

static const struct of_device_id mtk_ddp_comp_driver_dt_match[] = {
	{ .compatible = "mediatek,mt8167-disp-dither" },
	{ .compatible = "mediatek,mt8183-disp-dither" },
	{ .compatible = "mediatek,mt6789-disp-dsc", .data = &mt6789_dsc_data },
	{ .compatible = "mediatek,mt8195-disp-dsc" },
	{ .compatible = "mediatek,mt8173-disp-od" },
	{ .compatible = "mediatek,mt8192-disp-postmask" },
	{ .compatible = "mediatek,mt8173-disp-ufoe" },
	{ /* sentinel */ }
};
MODULE_DEVICE_TABLE(of, mtk_ddp_comp_driver_dt_match);

struct platform_driver mtk_ddp_comp_driver = {
	.probe = mtk_ddp_comp_drv_probe,
	.remove = mtk_ddp_comp_drv_remove,
	.driver = {
		.name = "mediatek-disp-comp",
		.of_match_table = mtk_ddp_comp_driver_dt_match,
	},
};
""")
DRV = D + "mtk_drm_drv.c"
edit(DRV, """		/*
		 * Currently only the AAL, CCORR, COLOR, GAMMA, MERGE, OVL, RDMA, DSI, and DPI
		 * blocks have separate component platform drivers and initialize their own
		 * DDP component structure. The others are initialized here.
		 */
		if (comp_type == MTK_DISP_AAL ||
		    comp_type == MTK_DISP_CCORR ||
		    comp_type == MTK_DISP_COLOR ||
		    comp_type == MTK_DISP_GAMMA ||
		    comp_type == MTK_DISP_MERGE ||
		    comp_type == MTK_DISP_OVL ||
		    comp_type == MTK_DISP_OVL_2L ||
		    comp_type == MTK_DISP_OVL_ADAPTOR ||
		    comp_type == MTK_DISP_RDMA ||
		    comp_type == MTK_DP_INTF ||
		    comp_type == MTK_DPI ||
		    comp_type == MTK_DSI) {""", """		/*
		 * These blocks have component platform drivers, which own their
		 * devices. BLS, PWM and WDMA have no DDP component ops.
		 */
		if (comp_type == MTK_DISP_AAL ||
		    comp_type == MTK_DISP_CCORR ||
		    comp_type == MTK_DISP_COLOR ||
		    comp_type == MTK_DISP_DITHER ||
		    comp_type == MTK_DISP_DSC ||
		    comp_type == MTK_DISP_GAMMA ||
		    comp_type == MTK_DISP_MERGE ||
		    comp_type == MTK_DISP_OD ||
		    comp_type == MTK_DISP_OVL ||
		    comp_type == MTK_DISP_OVL_2L ||
		    comp_type == MTK_DISP_OVL_ADAPTOR ||
		    comp_type == MTK_DISP_POSTMASK ||
		    comp_type == MTK_DISP_RDMA ||
		    comp_type == MTK_DISP_UFOE ||
		    comp_type == MTK_DP_INTF ||
		    comp_type == MTK_DPI ||
		    comp_type == MTK_DSI) {""")
edit(D + "mtk_drm_drv.h", "extern struct platform_driver mtk_disp_aal_driver;\n",
     "extern struct platform_driver mtk_ddp_comp_driver;\nextern struct platform_driver mtk_disp_aal_driver;\n")
edit(DRV, """static struct platform_driver * const mtk_drm_drivers[] = {
	&mtk_disp_aal_driver,
""", """static struct platform_driver * const mtk_drm_drivers[] = {
	&mtk_ddp_comp_driver,
	&mtk_disp_aal_driver,
""")
commit("drm/mediatek: Add a driver for the components without one",
       "DITHER, DSC, OD, POSTMASK and UFOE have no driver of their own. Their\n"
       "DDP component ops are in mtk_ddp_comp.c, and mtk_ddp_comp_init() maps\n"
       "their registers and takes their clock on behalf of the DRM device, and\n"
       "sets the driver data of a device that no driver is bound to.\n\n"
       "Their device tree nodes reference the display power domain (except OD\n"
       "on MT8173), so the unbound devices also keep the power controller's\n"
       "sync_state() from ever running. genpd then keeps every domain that was\n"
       "on at boot powered, including the display domain while the display is\n"
       "off.\n\n"
       "Add a component driver for them that owns their devices like the\n"
       "drivers of the other components do: it maps the registers, takes the\n"
       "clock, sets the driver data and enables runtime PM. The DRM device\n"
       "waits for it through the component framework, so the component ops\n"
       "are only used while it is bound, and mtk_ddp_comp_init() now only\n"
       "looks up the device for every component.")

# ------------------------------------------------------------ 5: no CMDQ without mboxes
# Every MediaTek board whose mmsys node has no "mboxes" (no GCE described)
# logs 'mbox_request_channel: can't parse "mboxes" property' from the mailbox
# core, once per CRTC, although the driver then falls back to CPU writes as
# intended (found on the DC-1, 2026-11-18).
edit(D + "mtk_crtc.c", """#if IS_REACHABLE(CONFIG_MTK_CMDQ)
	i = priv->mbox_index++;
	mtk_crtc->cmdq_client.client.dev = mtk_crtc->mmsys_dev;
	mtk_crtc->cmdq_client.client.tx_block = false;
	mtk_crtc->cmdq_client.client.knows_txdone = true;
	mtk_crtc->cmdq_client.client.rx_callback = ddp_cmdq_cb;
	mtk_crtc->cmdq_client.chan =
			mbox_request_channel(&mtk_crtc->cmdq_client.client, i);
	if (IS_ERR(mtk_crtc->cmdq_client.chan)) {""", """#if IS_REACHABLE(CONFIG_MTK_CMDQ)
	i = priv->mbox_index++;
	mtk_crtc->cmdq_client.client.dev = mtk_crtc->mmsys_dev;
	mtk_crtc->cmdq_client.client.tx_block = false;
	mtk_crtc->cmdq_client.client.knows_txdone = true;
	mtk_crtc->cmdq_client.client.rx_callback = ddp_cmdq_cb;
	/* Without a GCE in the device tree, write the registers by CPU */
	if (of_property_present(mtk_crtc->mmsys_dev->of_node, "mboxes"))
		mtk_crtc->cmdq_client.chan =
			mbox_request_channel(&mtk_crtc->cmdq_client.client, i);
	else
		mtk_crtc->cmdq_client.chan = ERR_PTR(-ENODEV);
	if (IS_ERR(mtk_crtc->cmdq_client.chan)) {""")
commit("drm/mediatek: Don't ask for a CMDQ channel without a mailbox",
       "When the mmsys node has no \"mboxes\" property, mtk_crtc_create()\n"
       "still requests a mailbox channel, and the mailbox core logs an error\n"
       "for each CRTC before the driver falls back to writing the registers\n"
       "from the CPU, as intended:\n\n"
       "  mbox_request_channel: can't parse \"mboxes\" property\n\n"
       "Only request the channel if the property is there.")
