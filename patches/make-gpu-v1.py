#!/usr/bin/env python3
"""Build the kernel half of the MT6789 GPU series (13) on top of v7.4-rc2.

Run inside a clean kernel worktree at v7.4-rc2 (cwd). Produces five commits:

  1. clk: mediatek: mux: Keep the parent chosen during a rate change
  2. dt-bindings: gpu: mali-bifrost: Add MT6789
  3. soc: mediatek: mtk-regulator-coupler: Add support for MT6789
  4. drm/panfrost: Unprepare the clocks in system suspend
  5. drm/panfrost: Drop the GPU supply in runtime suspend

Patch 1 is a fix found on hardware (2026-11-12): MT6789's LK leaves the GPU
mux on its MAINPLL-derived parent, and the MFG mux notifier put that parent
back after every rate change, so the GPU never left 364 MHz although the clock
framework (and devfreq) reported 390-1100 MHz (CLK_CFG_4 bit 18 stayed 0,
a fill-rate load ran at 95.8 ms per frame at every OPP).

No panfrost change for MT6789 support: its Mali-G57 MC2 integration (two core
power domains, one coupled supply, AArch64 page tables) is what panfrost
already does for "mediatek,mt8370-mali", so MT6789 uses that as a fallback,
the same way MT8195 falls back to MT8192. Patches 4 and 5 are power fixes
for every GPU_PM_CLK_DIS / GPU_PM_VREG_OFF SoC: the GPU PLL unprepared in
system suspend (4), the GPU supply off while the GPU is runtime-suspended (5;
the owner approved it 2026-11-18 and decides later whether to send it).

The DT half (SCPSYS node, GPU node, DC-1 enablement) is make-dts-m2.py.
"""
import subprocess
import sys

ME = "Alex Pawlowski <pawlowski.alx@gmail.com>"
MB = "Documentation/devicetree/bindings/gpu/arm,mali-bifrost.yaml"
RC = "drivers/soc/mediatek/mtk-regulator-coupler.c"
MX = "drivers/clk/mediatek/clk-mux"


def run(*a):
    subprocess.run(a, check=True)


def edit(path, old, new, count=1):
    s = open(path).read()
    if s.count(old) != count:
        sys.exit(f"{path}: anchor found {s.count(old)}x (want {count}):\n{old}")
    open(path, "w").write(s.replace(old, new))


def commit(subject, body, trailers=""):
    msg = f"{subject}\n\n{body}\n\n{trailers}Signed-off-by: {ME}\n"
    run("git", "add", "-A")
    run("git", "-c", "user.name=Alex Pawlowski", "-c", "user.email=pawlowski.alx@gmail.com",
        "commit", "-q", "-m", msg)
    print("committed:", subject)


edit(MX + ".c", """ * This clock notifier is called when the frequency of the parent
 * PLL clock is to be changed. The idea is to switch the parent to a
 * stable clock, such as the main oscillator, while the PLL frequency
 * stabilizes.
 */""", """ * This clock notifier is called when the frequency of the parent
 * PLL clock is to be changed. The idea is to switch the parent to a
 * stable clock, such as the main oscillator, while the PLL frequency
 * stabilizes.
 *
 * The same rate change may also move the mux to another parent, e.g. from
 * the one the bootloader left to the PLL. So once it is done, switch to the
 * parent the clock framework now has on record, not to the one found before.
 */""")
edit(MX + ".c", """	struct mtk_mux_nb *mux_nb = to_mtk_mux_nb(nb);
	int ret = 0;

	switch (event) {
	case PRE_RATE_CHANGE:
		mux_nb->original_index = mux_nb->ops->get_parent(hw);
		ret = mux_nb->ops->set_parent(hw, mux_nb->bypass_index);
		break;
	case POST_RATE_CHANGE:
	case ABORT_RATE_CHANGE:
		ret = mux_nb->ops->set_parent(hw, mux_nb->original_index);
		break;
	}
""", """	struct mtk_mux_nb *mux_nb = to_mtk_mux_nb(nb);
	int index, ret = 0;

	switch (event) {
	case PRE_RATE_CHANGE:
		ret = mux_nb->ops->set_parent(hw, mux_nb->bypass_index);
		break;
	case POST_RATE_CHANGE:
	case ABORT_RATE_CHANGE:
		index = clk_hw_get_parent_index(hw);
		if (index < 0)
			ret = index;
		else
			ret = mux_nb->ops->set_parent(hw, index);
		break;
	}
""")
edit(MX + ".h", "\tu8\tbypass_index;\t/* Which parent to temporarily use */\n"
                "\tu8\toriginal_index;\t/* Set by notifier callback */\n",
     "\tu8\tbypass_index;\t/* Which parent to temporarily use */\n")
commit("clk: mediatek: mux: Keep the parent chosen during a rate change",
       "The MFG mux notifier parks the mux on a bypass parent before a rate\n"
       "change and afterwards switches back to the parent it found before the\n"
       "change. When the rate change also reparents the mux, the hardware is\n"
       "therefore put back on the old parent while the clock framework records\n"
       "the new one.\n\n"
       "This happens on the first GPU frequency change whenever the bootloader\n"
       "left the GPU mux on a parent other than the GPU PLL. On MT6789 the GPU\n"
       "then stays at the bootloader's 364 MHz while devfreq reports 390 to\n"
       "1100 MHz and scales the voltage accordingly.\n\n"
       "Switch back to the parent the clock framework has on record instead.",
       trailers='Fixes: b66add7a74e8 ("clk: mediatek: mux: add clk notifier functions")\n'
                "Cc: stable@vger.kernel.org\n")

edit(MB, """      - items:
          - enum:
              - mediatek,mt8195-mali
          - const: mediatek,mt8192-mali
          - const: arm,mali-valhall-jm # Mali Valhall GPU model/revision is fully discoverable
""", """      - items:
          - enum:
              - mediatek,mt6789-mali
          - const: mediatek,mt8370-mali
          - const: arm,mali-valhall-jm # Mali Valhall GPU model/revision is fully discoverable
      - items:
          - enum:
              - mediatek,mt8195-mali
          - const: mediatek,mt8192-mali
          - const: arm,mali-valhall-jm # Mali Valhall GPU model/revision is fully discoverable
""")
commit("dt-bindings: gpu: mali-bifrost: Add MT6789",
       "The MediaTek MT6789 (Helio G99) has a Mali-G57 MC2 integrated like the\n"
       "one in MT8370: two core power domains and a single supply coupled to\n"
       "the GPU SRAM rail. Add its compatible with MT8370 as the fallback.")

edit(RC, '\tif (!of_machine_is_compatible("mediatek,mt8183") &&\n',
     '\tif (!of_machine_is_compatible("mediatek,mt6789") &&\n'
     '\t    !of_machine_is_compatible("mediatek,mt8183") &&\n')
commit("soc: mediatek: mtk-regulator-coupler: Add support for MT6789",
       "MT6789 boards pair the GPU rail with a GPU SRAM rail that must track it,\n"
       "like MT8186 does with the same MT6366 PMIC. Register the coupler on\n"
       "MT6789 too.")

# ------------------------------------------------------------ 4: panfrost clocks in system sleep
PD = "drivers/gpu/drm/panfrost/panfrost_device.c"
edit(PD, """static int panfrost_clk_init(struct panfrost_device *pfdev)
{
""", """/*
 * The clocks stay prepared from probe to removal; with GPU_PM_CLK_DIS, system
 * suspend drops that as well, since some SoCs (MediaTek) keep a clock's PLL
 * powered while the clock is prepared, keeping the SoC out of its deepest
 * sleep state.
 */
static int panfrost_clks_prepare(struct panfrost_device *pfdev)
{
	int err;

	err = clk_prepare(pfdev->clock);
	if (err)
		return err;

	err = clk_prepare(pfdev->bus_clock);
	if (err)
		clk_unprepare(pfdev->clock);

	return err;
}

static void panfrost_clks_unprepare(struct panfrost_device *pfdev)
{
	clk_unprepare(pfdev->bus_clock);
	clk_unprepare(pfdev->clock);
}

static int panfrost_clk_init(struct panfrost_device *pfdev)
{
""")
edit(PD, """	if (pfdev->comp->pm_features & BIT(GPU_PM_CLK_DIS)) {
		ret = panfrost_clks_enable(pfdev, false);
		if (ret)
			goto err_clk;
	}

	ret = pm_runtime_force_resume(dev);
	if (ret)
		goto err_resume;

	return 0;

err_resume:
	if (pfdev->comp->pm_features & BIT(GPU_PM_CLK_DIS))
		panfrost_clks_disable(pfdev, false);
err_clk:
""", """	if (pfdev->comp->pm_features & BIT(GPU_PM_CLK_DIS)) {
		ret = panfrost_clks_prepare(pfdev);
		if (ret)
			goto err_clk;

		ret = panfrost_clks_enable(pfdev, false);
		if (ret) {
			panfrost_clks_unprepare(pfdev);
			goto err_clk;
		}
	}

	ret = pm_runtime_force_resume(dev);
	if (ret)
		goto err_resume;

	return 0;

err_resume:
	if (pfdev->comp->pm_features & BIT(GPU_PM_CLK_DIS)) {
		panfrost_clks_disable(pfdev, false);
		panfrost_clks_unprepare(pfdev);
	}
err_clk:
""")
edit(PD, """	if (pfdev->comp->pm_features & BIT(GPU_PM_CLK_DIS))
		panfrost_clks_disable(pfdev, false);

	if (pfdev->comp->pm_features & BIT(GPU_PM_VREG_OFF))
		dev_pm_opp_set_opp(dev, NULL);

	return 0;
}
""", """	if (pfdev->comp->pm_features & BIT(GPU_PM_CLK_DIS)) {
		panfrost_clks_disable(pfdev, false);
		panfrost_clks_unprepare(pfdev);
	}

	if (pfdev->comp->pm_features & BIT(GPU_PM_VREG_OFF))
		dev_pm_opp_set_opp(dev, NULL);

	return 0;
}
""")
commit("drm/panfrost: Unprepare the clocks in system suspend",
       "panfrost prepares its clocks at probe and keeps them prepared until it\n"
       "is removed; with GPU_PM_CLK_DIS, system suspend only disables them and\n"
       "undoes the prepare taken when they were enabled. On MediaTek SoCs a\n"
       "prepared clock keeps its PLL powered, so the GPU PLL runs through system\n"
       "suspend, and the SoC's power manager doesn't enter its deepest state\n"
       "while a PLL is on.\n\n"
       "Drop the probe-time prepare in system suspend and take it again on\n"
       "resume. On an MT6789 tablet (Mali-G57, the MT8370 data) the SoC then\n"
       "reaches its deepest suspend-to-idle state, and the battery current in\n"
       "suspend drops from about 42 mA to about 30 mA.")

# ------------------------------------------------------------ 5: VGPU off at runtime
edit(PD, """static int panfrost_device_runtime_resume(struct device *dev)
{
	struct panfrost_device *pfdev = dev_get_drvdata(dev);
	int ret;

	if (pfdev->comp->pm_features & BIT(GPU_PM_RT)) {
""", """/*
 * With GPU_PM_VREG_OFF, the OPP table's vote on the GPU supply is dropped
 * whenever the GPU is suspended. The supply then only stays on if something
 * else needs it: the boards using this feature hand the same rail to the GPU's
 * power domain as its domain supply (or keep it always on), so genpd brings it
 * back up before it powers the GPU on and before runtime resume restores the
 * vote, at the operating point the GPU had before.
 */
static int panfrost_vreg_resume(struct panfrost_device *pfdev)
{
	struct device *dev = pfdev->base.dev;
	unsigned long freq = pfdev->pfdevfreq.current_frequency;
	struct dev_pm_opp *opp;
	int ret;

	if (!(pfdev->comp->pm_features & BIT(GPU_PM_VREG_OFF)) ||
	    !pfdev->pfdevfreq.opp_of_table_added)
		return 0;

	opp = dev_pm_opp_find_freq_ceil(dev, &freq);
	if (IS_ERR(opp))
		return PTR_ERR(opp);

	ret = dev_pm_opp_set_opp(dev, opp);
	dev_pm_opp_put(opp);

	return ret;
}

static void panfrost_vreg_suspend(struct panfrost_device *pfdev)
{
	if (pfdev->comp->pm_features & BIT(GPU_PM_VREG_OFF))
		dev_pm_opp_set_opp(pfdev->base.dev, NULL);
}

static int panfrost_device_runtime_resume(struct device *dev)
{
	struct panfrost_device *pfdev = dev_get_drvdata(dev);
	int ret;

	ret = panfrost_vreg_resume(pfdev);
	if (ret)
		return ret;

	if (pfdev->comp->pm_features & BIT(GPU_PM_RT)) {
""")
edit(PD, """		ret = reset_control_deassert(pfdev->rstc);
		if (ret)
			return ret;

		ret = panfrost_clks_enable(pfdev, true);
		if (ret) {
			reset_control_assert(pfdev->rstc);
			return ret;
		}
	}

	panfrost_device_reset(pfdev, true);
""", """		ret = reset_control_deassert(pfdev->rstc);
		if (ret)
			goto err_vreg;

		ret = panfrost_clks_enable(pfdev, true);
		if (ret) {
			reset_control_assert(pfdev->rstc);
			goto err_vreg;
		}
	}

	panfrost_device_reset(pfdev, true);
""")
edit(PD, """	panfrost_devfreq_resume(pfdev);

	return 0;
}

static int panfrost_device_runtime_suspend(struct device *dev)
""", """	panfrost_devfreq_resume(pfdev);

	return 0;

err_vreg:
	panfrost_vreg_suspend(pfdev);
	return ret;
}

static int panfrost_device_runtime_suspend(struct device *dev)
""")
edit(PD, """	if (pfdev->comp->pm_features & BIT(GPU_PM_RT)) {
		panfrost_clks_disable(pfdev, true);
		reset_control_assert(pfdev->rstc);
	}

	return 0;
}
""", """	if (pfdev->comp->pm_features & BIT(GPU_PM_RT)) {
		panfrost_clks_disable(pfdev, true);
		reset_control_assert(pfdev->rstc);
	}

	panfrost_vreg_suspend(pfdev);

	return 0;
}
""")
edit(PD, """	struct panfrost_device *pfdev = dev_get_drvdata(dev);
	int ret;

	if (pfdev->comp->pm_features & BIT(GPU_PM_VREG_OFF)) {
		unsigned long freq = pfdev->pfdevfreq.fast_rate;
		struct dev_pm_opp *opp;

		opp = dev_pm_opp_find_freq_ceil(dev, &freq);
		if (IS_ERR(opp))
			return PTR_ERR(opp);
		dev_pm_opp_set_opp(dev, opp);
		dev_pm_opp_put(opp);
	}

	if (pfdev->comp->pm_features & BIT(GPU_PM_CLK_DIS)) {
		ret = panfrost_clks_prepare(pfdev);
		if (ret)
			goto err_clk;

		ret = panfrost_clks_enable(pfdev, false);
		if (ret) {
			panfrost_clks_unprepare(pfdev);
			goto err_clk;
		}
	}

	ret = pm_runtime_force_resume(dev);
	if (ret)
		goto err_resume;

	return 0;

err_resume:
	if (pfdev->comp->pm_features & BIT(GPU_PM_CLK_DIS)) {
		panfrost_clks_disable(pfdev, false);
		panfrost_clks_unprepare(pfdev);
	}
err_clk:
	if (pfdev->comp->pm_features & BIT(GPU_PM_VREG_OFF))
		dev_pm_opp_set_opp(dev, NULL);
	return ret;
}
""", """	struct panfrost_device *pfdev = dev_get_drvdata(dev);
	int ret;

	if (pfdev->comp->pm_features & BIT(GPU_PM_CLK_DIS)) {
		ret = panfrost_clks_prepare(pfdev);
		if (ret)
			return ret;

		ret = panfrost_clks_enable(pfdev, false);
		if (ret) {
			panfrost_clks_unprepare(pfdev);
			return ret;
		}
	}

	ret = pm_runtime_force_resume(dev);
	if (ret && (pfdev->comp->pm_features & BIT(GPU_PM_CLK_DIS))) {
		panfrost_clks_disable(pfdev, false);
		panfrost_clks_unprepare(pfdev);
	}

	return ret;
}
""")
edit(PD, """		panfrost_clks_disable(pfdev, false);
		panfrost_clks_unprepare(pfdev);
	}

	if (pfdev->comp->pm_features & BIT(GPU_PM_VREG_OFF))
		dev_pm_opp_set_opp(dev, NULL);

	return 0;
}
""", """		panfrost_clks_disable(pfdev, false);
		panfrost_clks_unprepare(pfdev);
	}

	/* devfreq may have voted again while the GPU was runtime-suspended */
	panfrost_vreg_suspend(pfdev);

	return 0;
}
""")
commit("drm/panfrost: Drop the GPU supply in runtime suspend",
       "With GPU_PM_VREG_OFF, panfrost drops the OPP table's vote on the GPU\n"
       "supply in system suspend only. While the GPU is runtime-suspended its\n"
       "power domains are off, but the supply stays enabled at the voltage of the\n"
       "last operating point, held by nothing but that vote.\n\n"
       "Drop the vote in runtime suspend as well, and restore it at the current\n"
       "operating point first thing in runtime resume. This relies on the rail\n"
       "being up before the GPU's power domains are: every board using\n"
       "GPU_PM_VREG_OFF either gives the GPU supply to the GPU's top power\n"
       "domain as its domain supply, which genpd enables before it powers the\n"
       "GPU on and before runtime resume runs, or keeps it always on.\n\n"
       "System resume then has nothing to restore: pm_runtime_force_resume()\n"
       "restores the vote if the GPU was active before the suspend, and if it\n"
       "was runtime-suspended the supply can stay off. System suspend still\n"
       "drops the vote, in case devfreq set an operating point while the GPU\n"
       "was runtime-suspended.\n\n"
       "On an MT6789 tablet (Mali-G57, the MT8370 data) VGPU now switches off\n"
       "whenever the GPU idles and back on for each job, and the GPU renders\n"
       "correctly across runtime and system suspend.")
