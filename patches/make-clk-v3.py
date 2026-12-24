#!/usr/bin/env python3
"""Build the MT6789 clock series v3 on top of v7.4-rc2 from Arseniy Velikanov's v2.

Run inside the kernel worktree (cwd). Produces a small clk-mux helper commit
(ours) and two commits authored by Arseniy Velikanov, carrying his original
Signed-off-by from the public v2 posting plus Co-developed-by/Signed-off-by
for the v3 changes.

v3 changes (addressing v2 review + rebase):
  bindings:
    - drop mediatek,mt6789-{clock,sys-clock}.yaml; add the compatibles to the
      generic apmixedsys/topckgen/infracfg schemas and to mediatek,syscon.yaml
      (Rob Herring, v2 review; same layout as the merged MT6735 support)
    - drop the audio (AFE) and mmsys clock IDs: those controllers come with
      the AFE and display series, whose bindings own those nodes
  driver:
    - adapt to mtk_clk_register_plls(struct device *, ...)
    - apmixedsys: set drvdata (remove() read it but probe never set it) and
      delete the clock provider on remove
    - drop the audiosys and mm drivers (see above)
    - mfgcfg: let the GPU gate propagate rate requests (CLK_SET_RATE_PARENT),
      otherwise GPU DVFS changes the voltage but never the frequency
    - topckgen: park mfg_pll_sel on mfg_ref_sel while MFGPLL relocks, like
      MT8186/MT8188
    - imp_iic_wrap: the gates' parent "top_i2c" doesn't exist, so they
      were orphans and nothing held i2c_sel or its PLL; parent them on the
      infracfg_ao I2C gate (ifrao_i2c_pseudo -> i2c_sel), as MediaTek's
      driver does (on the DC-1 the I2C wrappers faulted once USB released
      UNIVPLL, the only other user of i2c_sel's parent)
    - topckgen: mfg_ref_sel must not forward rate requests: its parents are
      MAINPLL dividers, and as mfg_pll_sel's first parent it wins rate ties
      against MFGPLL (390 MHz = MAINPLL/6 at 2340 MHz), so a GPU OPP change
      would retune MAINPLL
    - infracfg_ao: the UniPro and UFS crypto resets were one bank too high
      (bank 3 bit 7, and bank 4 bit 21 past the 4-entry offset table); the
      stock devicetree's syscon-reset table has them at 0x140 bit 7 and
      0x150 bit 21, i.e. banks 2 and 3. ufs-mediatek pulses both on every
      host enable
    - topckgen: mark the gate-less bus and firmware muxes (axi, bus_aximem,
      spm, sspm, mcupm, dvfsrc) CLK_IS_CRITICAL, as
      MT8186/MT8188 do for theirs, so Linux never drops their parents
      (needs MUX_CLR_SET_UPD_FLAGS(), the first commit)
    - topckgen: register the 260 MHz ULPOSC (the stock DT's "ulposc" fixed
      clock), as MT8186/MT8188 do; osc_d2..osc_d20 had no parent and
      pwrap_ulposc_sel read 0 Hz (review 2026-11-22)
    - Kconfig: the sub-drivers default to COMMON_CLK_MT6789 (as MT8188 and
      MT8192 do), so a defconfig gets the I2C wrapper clocks
  bindings, more:
    - infracfg-ao requires #reset-cells (Rob Herring on v2)
"""
import os
import re
import subprocess
import sys

V2 = "/opensol/patches/upstream-v2-velikanov"
B = "Documentation/devicetree/bindings/clock/"
VEL = "Arseniy Velikanov <me@adomerle.pw>"
ME = "Alex Pawlowski <pawlowski.alx@gmail.com>"


def run(*a, **kw):
    return subprocess.run(a, check=True, **kw)


def edit(path, old, new, count=1):
    s = open(path).read()
    if s.count(old) != count:
        sys.exit(f"{path}: anchor found {s.count(old)}x (want {count}):\n{old}")
    open(path, "w").write(s.replace(old, new))


def insert_sorted_in_list(path, anchor_line, new_line):
    """Insert new_line before anchor_line (anchor is the next item in sort order)."""
    edit(path, anchor_line, new_line + anchor_line)


def commit(subject, body):
    msg = (f"{subject}\n\n{body}\n\nSigned-off-by: {VEL}\n"
           f"Co-developed-by: {ME}\nSigned-off-by: {ME}\n")
    run("git", "add", "-A")
    run("git", "-c", "user.name=Alex Pawlowski", "-c", "user.email=pawlowski.alx@gmail.com",
        "commit", "-q", "--author", VEL, "-m", msg)
    print("committed:", subject)


# ---------------------------------------------------------------- mux helper
edit("drivers/clk/mediatek/clk-mux.h", """#define MUX_CLR_SET_UPD(_id, _name, _parents, _mux_ofs,			\\
			_mux_set_ofs, _mux_clr_ofs, _shift, _width,	\\
			_upd_ofs, _upd)					\\
		GATE_CLR_SET_UPD_FLAGS(_id, _name, _parents, _mux_ofs,	\\
			_mux_set_ofs, _mux_clr_ofs, _shift, _width,	\\
			0, _upd_ofs, _upd, CLK_SET_RATE_PARENT,		\\
			mtk_mux_clr_set_upd_ops)
""", """#define MUX_CLR_SET_UPD_FLAGS(_id, _name, _parents, _mux_ofs,		\\
			_mux_set_ofs, _mux_clr_ofs, _shift, _width,	\\
			_upd_ofs, _upd, _flags)				\\
		GATE_CLR_SET_UPD_FLAGS(_id, _name, _parents, _mux_ofs,	\\
			_mux_set_ofs, _mux_clr_ofs, _shift, _width,	\\
			0, _upd_ofs, _upd, _flags,			\\
			mtk_mux_clr_set_upd_ops)

#define MUX_CLR_SET_UPD(_id, _name, _parents, _mux_ofs,			\\
			_mux_set_ofs, _mux_clr_ofs, _shift, _width,	\\
			_upd_ofs, _upd)					\\
		MUX_CLR_SET_UPD_FLAGS(_id, _name, _parents, _mux_ofs,	\\
			_mux_set_ofs, _mux_clr_ofs, _shift, _width,	\\
			_upd_ofs, _upd, CLK_SET_RATE_PARENT)
""")
msg = ("clk: mediatek: mux: Add MUX_CLR_SET_UPD_FLAGS()\n\n"
       "Gate-less muxes with set/clr/update registers can only be described\n"
       "with CLK_SET_RATE_PARENT. Add a variant that takes the clock flags, so\n"
       "that such a mux can also be marked critical, and define\n"
       "MUX_CLR_SET_UPD() with it.\n\n"
       f"Signed-off-by: {ME}\n")
run("git", "add", "-A")
run("git", "-c", "user.name=Alex Pawlowski", "-c", "user.email=pawlowski.alx@gmail.com",
    "commit", "-q", "-m", msg)
print("committed: clk: mediatek: mux: Add MUX_CLR_SET_UPD_FLAGS()")

# ---------------------------------------------------------------- bindings
run("git", "apply", f"{V2}/v2-1-bindings.patch")
os.remove(B + "mediatek,mt6789-clock.yaml")
os.remove(B + "mediatek,mt6789-sys-clock.yaml")

insert_sorted_in_list(B + "mediatek,apmixedsys.yaml",
                      "              - mediatek,mt6795-apmixedsys\n",
                      "              - mediatek,mt6789-apmixedsys\n")
insert_sorted_in_list(B + "mediatek,topckgen.yaml",
                      "              - mediatek,mt6795-topckgen\n",
                      "              - mediatek,mt6789-topckgen\n")
insert_sorted_in_list(B + "mediatek,infracfg.yaml",
                      "              - mediatek,mt6795-infracfg\n",
                      "              - mediatek,mt6789-infracfg-ao\n")
edit(B + "mediatek,infracfg.yaml",
     "          - mediatek,mt2712-infracfg\n          - mediatek,mt6795-infracfg\n",
     "          - mediatek,mt2712-infracfg\n          - mediatek,mt6789-infracfg-ao\n"
     "          - mediatek,mt6795-infracfg\n")
syscon_new = [
    "mediatek,mt6789-camsys", "mediatek,mt6789-camsys-rawa", "mediatek,mt6789-camsys-rawb",
    "mediatek,mt6789-imgsys", "mediatek,mt6789-imp-iic-wrap-c", "mediatek,mt6789-imp-iic-wrap-en",
    "mediatek,mt6789-imp-iic-wrap-n", "mediatek,mt6789-imp-iic-wrap-w", "mediatek,mt6789-ipesys",
    "mediatek,mt6789-mcusys", "mediatek,mt6789-mdpsys", "mediatek,mt6789-mfgcfg",
    "mediatek,mt6789-vdecsys", "mediatek,mt6789-vencsys",
]
insert_sorted_in_list(B + "mediatek,syscon.yaml",
                      "              - mediatek,mt6797-imgsys\n",
                      "".join(f"              - {c}\n" for c in syscon_new))

hdr = "include/dt-bindings/clock/mediatek,mt6789-clk.h"
lines = open(hdr).read().splitlines(keepends=True)
kept = [l for l in lines if not re.match(r"#define\s+CLK_(AFE|MM)_", l)]
dropped = len(lines) - len(kept)
open(hdr, "w").write("".join(kept))
print(f"header: dropped {dropped} AFE/MM ids")
# collapse runs of >1 blank line left behind
s = re.sub(r"\n{3,}", "\n\n", open(hdr).read())
# the ULPOSC oscillator, registered by topckgen (renumbered densely later)
s, n = re.subn(r"(#define CLK_TOP_APLL12_CK_DIV9\s+\d+\n)", r"\1#define CLK_TOP_ULPOSC\t\t\t130\n", s)
if n != 1:
    sys.exit("header: CLK_TOP_APLL12_CK_DIV9 not found")
open(hdr, "w").write(s)

commit("dt-bindings: clock: mediatek: Describe MT6789 clock controllers",
       "Add the MT6789 apmixedsys, topckgen and infracfg-ao system clock\n"
       "controllers to the generic MediaTek bindings, and the MCU, multimedia\n"
       "and I2C wrapper clock controllers to mediatek,syscon.yaml. Also add the\n"
       "clock and reset ID headers.")

# ---------------------------------------------------------------- driver
run("git", "apply", "--whitespace=fix", f"{V2}/v2-2-driver.patch")
D = "drivers/clk/mediatek/"
for f in ("clk-mt6789-audiosys.c", "clk-mt6789-mm.c"):
    os.remove(D + f)
k = open(D + "Kconfig").read()
for sym in ("COMMON_CLK_MT6789_AUDIOSYS", "COMMON_CLK_MT6789_MMSYS"):
    k, n = re.subn(rf"config {sym}\n(?:[ \t].*\n|\n(?=[ \t]))*\n?", "", k)
    if n != 1:
        sys.exit(f"Kconfig: {sym} removed {n}x")
open(D + "Kconfig", "w").write(k)
m = open(D + "Makefile").read()
m, n = re.subn(r"obj-\$\(CONFIG_COMMON_CLK_MT6789_(AUDIOSYS|MMSYS)\).*\n", "", m)
if n != 2:
    sys.exit(f"Makefile: removed {n} lines")
open(D + "Makefile", "w").write(m)

ap = D + "clk-mt6789-apmixed.c"
edit(ap, "\tr = mtk_clk_register_plls(node, plls, ARRAY_SIZE(plls), clk_data);",
         "\tr = mtk_clk_register_plls(&pdev->dev, plls, ARRAY_SIZE(plls), clk_data);")
edit(ap, "\tr = of_clk_add_hw_provider(node, of_clk_hw_onecell_get, clk_data);\n"
         "\tif (r)\n\t\tgoto unregister_plls;\n\n\treturn r;",
         "\tr = of_clk_add_hw_provider(node, of_clk_hw_onecell_get, clk_data);\n"
         "\tif (r)\n\t\tgoto unregister_plls;\n\n"
         "\tplatform_set_drvdata(pdev, clk_data);\n\n\treturn 0;")
edit(ap, "\tstruct clk_hw_onecell_data *clk_data = platform_get_drvdata(pdev);\n\n"
         "\tmtk_clk_unregister_plls(",
         "\tstruct clk_hw_onecell_data *clk_data = platform_get_drvdata(pdev);\n\n"
         "\tof_clk_del_provider(pdev->dev.of_node);\n"
         "\tmtk_clk_unregister_plls(")

mf = D + "clk-mt6789-mfgcfg.c"
edit(mf, """#define GATE_MFGCFG(_id, _name, _parent, _shift) {	\\
		.id = _id,				\\
		.name = _name,				\\
		.parent_name = _parent,			\\
		.regs = &mfgcfg_cg_regs,			\\
		.shift = _shift,			\\
		.ops = &mtk_clk_gate_ops_setclr,	\\
	}
""", """#define GATE_MFGCFG(_id, _name, _parent, _shift)			\\
	GATE_MTK_FLAGS(_id, _name, _parent, &mfgcfg_cg_regs, _shift,	\\
		       &mtk_clk_gate_ops_setclr, CLK_SET_RATE_PARENT)
""")

k = open(D + "Kconfig").read()
k, n = re.subn(r"(config COMMON_CLK_MT6789_[A-Z_]+\n\ttristate .*\n\tdepends on COMMON_CLK_MT6789\n)",
               r"\1\tdefault COMMON_CLK_MT6789\n", k)
if n != 8:
    sys.exit(f"Kconfig: {n} sub-drivers got a default (want 8)")
open(D + "Kconfig", "w").write(k)

tk = D + "clk-mt6789-topckgen.c"
edit(tk, "static const struct mtk_fixed_factor top_divs[] = {\n",
     "static const struct mtk_fixed_clk top_fixed_clks[] = {\n"
     "\tFIXED_CLK(CLK_TOP_ULPOSC, \"ulposc\", NULL, 260000000),\n"
     "};\n\n"
     "static const struct mtk_fixed_factor top_divs[] = {\n")
edit(tk, "static const struct mtk_clk_desc topck_desc = {\n\t.factor_clks = top_divs,\n",
     "static const struct mtk_clk_desc topck_desc = {\n"
     "\t.fixed_clks = top_fixed_clks,\n"
     "\t.num_fixed_clks = ARRAY_SIZE(top_fixed_clks),\n"
     "\t.factor_clks = top_divs,\n")
edit(tk, "\tMUX_GATE_CLR_SET_UPD(CLK_TOP_MFG_REF_SEL, \"mfg_ref_sel\", mfg_ref_parents, 0x50, 0x54,\n"
         "\t\t\t     0x58, 16, 2, 23, 0x04, 18),\n",
     "\t/* MAINPLL dividers only: never let a GPU rate request reach MAINPLL */\n"
     "\tMUX_GATE_CLR_SET_UPD_FLAGS(CLK_TOP_MFG_REF_SEL, \"mfg_ref_sel\", mfg_ref_parents,\n"
     "\t\t\t\t   0x50, 0x54, 0x58, 16, 2, 23, 0x04, 18, 0),\n")
edit(tk, "static const struct mtk_clk_desc topck_desc = {\n",
     """/* Register mux notifier for MFG mux */
static int clk_mt6789_reg_mfg_mux_notifier(struct device *dev, struct clk *clk)
{
	struct mtk_mux_nb *mfg_mux_nb;
	int i;

	mfg_mux_nb = devm_kzalloc_obj(dev, *mfg_mux_nb);
	if (!mfg_mux_nb)
		return -ENOMEM;

	for (i = 0; i < ARRAY_SIZE(top_muxes); i++)
		if (top_muxes[i].id == CLK_TOP_MFG_PLL_SEL)
			break;
	if (i == ARRAY_SIZE(top_muxes))
		return -EINVAL;

	mfg_mux_nb->ops = top_muxes[i].ops;
	mfg_mux_nb->bypass_index = 0; /* Bypass to mfg_ref_sel */

	return devm_mtk_clk_mux_notifier_register(dev, clk, mfg_mux_nb);
}

static const struct mtk_clk_desc topck_desc = {
""")
# Gate-less bus and firmware muxes: Linux must never drop their parents
# (MT8186/MT8188 mark the same clocks critical). The SPM, SSPM, MCUPM and
# DVFSRC run firmware from the boot chain.
t = open(tk).read()
crit = ("AXI", "SPM", "BUS_AXIMEM", "SSPM", "DVFSRC", "MCUPM")
for c in crit:
    pat = re.compile(r"\tMUX_CLR_SET_UPD\((CLK_TOP_%s_SEL, \"[a-z0-9_]+\", [a-z0-9_]+_parents,)"
                     r" *(0x[0-9a-fA-F]+), *(0x[0-9a-fA-F]+),\n\t+(0x[0-9a-fA-F]+), (\d+), (\d+), "
                     r"(0x[0-9a-fA-F]+), (\d+)\),\n" % c)
    m = pat.search(t)
    if not m:
        sys.exit(f"{tk}: mux CLK_TOP_{c}_SEL not found")
    g = m.groups()
    new = (f"\tMUX_CLR_SET_UPD_FLAGS({g[0]}\n"
           f"\t\t\t      {g[1]}, {g[2]}, {g[3]}, {g[4]}, {g[5]}, {g[6]}, {g[7]},\n"
           f"\t\t\t      CLK_IS_CRITICAL | CLK_SET_RATE_PARENT),\n")
    t = t[:m.start()] + new + t[m.end():]
t = t.replace("static const struct mtk_mux top_muxes[] = {\n\t/* CLK_CFG_0 */\n",
              "static const struct mtk_mux top_muxes[] = {\n"
              "\t/*\n"
              "\t * CLK_CFG_0\n"
              "\t * axi_sel and bus_aximem_sel are bus clocks; spm_sel, sspm_sel,\n"
              "\t * mcupm_sel and dvfsrc_sel clock always-on co-processors running\n"
              "\t * boot firmware. Linux must not close them.\n"
              "\t */\n", 1)
open(tk, "w").write(t)

ia = D + "clk-mt6789-infra_ao.c"
edit(ia, "\t[MT6789_INFRA_RST2_UNIPRO_SWRST] = 3 * RST_NR_PER_BANK + 7,\n"
         "\t[MT6789_INFRA_RST3_UFS_CRYPTO_SWRST] = 4 * RST_NR_PER_BANK + 21,\n",
     "\t[MT6789_INFRA_RST2_UNIPRO_SWRST] = 2 * RST_NR_PER_BANK + 7,\n"
     "\t[MT6789_INFRA_RST3_UFS_CRYPTO_SWRST] = 3 * RST_NR_PER_BANK + 21,\n")

iw = D + "clk-mt6789-imp_iic_wrap.c"
t = open(iw).read()
n = t.count('"top_i2c"')
if n < 9:
    sys.exit(f"{iw}: top_i2c found {n}x")
open(iw, "w").write(t.replace('"top_i2c"', '"ifrao_i2c_pseudo"'))

edit(tk, "\t.clk_lock = &mt6789_clk_lock,\n};\n",
     "\t.clk_lock = &mt6789_clk_lock,\n"
     "\t.clk_notifier_func = clk_mt6789_reg_mfg_mux_notifier,\n"
     "\t.mfg_clk_idx = CLK_TOP_MFG_PLL_SEL,\n};\n")

commit("clk: mediatek: Add MT6789 clock controllers",
       "Add support for the MT6789 clock controllers: apmixedsys, topckgen,\n"
       "infracfg-ao, mcusys, the I2C wrappers, camsys, imgsys/ipesys, mdpsys,\n"
       "mfgcfg, vdecsys and vencsys.")
