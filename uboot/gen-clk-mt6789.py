#!/usr/bin/env python3
"""Generate U-Boot's drivers/clk/mediatek/clk-mt6789.c from the Linux driver.

  gen-clk-mt6789.py LINUX_TREE OUT.c

Reads drivers/clk/mediatek/clk-mt6789-{apmixed,topckgen,infra_ao}.c and
include/dt-bindings/clock/mediatek,mt6789-clk.h of an opensol kernel tree
(series 02) and writes the equivalent tables for U-Boot's MediaTek clock
framework: apmixedsys PLLs, topckgen fixed factors and muxes, infracfg_ao
gates. Every parent name is resolved to its block (APMIXED, TOPCKGEN,
INFRASYS, or an external pad); an unknown name is an error.

Left out on purpose: the audio dividers (DIV_GATE) and the other subsystem
gate blocks (mm, img, cam, ...): nothing in U-Boot uses them. PLL enable
is not used either (U-Boot only reads PLL rates); a PLL whose enable bit is
not in its CON0 register (usbpll) gets an empty enable mask.
"""
import os
import re
import sys

LINUX, OUT = sys.argv[1], sys.argv[2]
CLK = os.path.join(LINUX, "drivers/clk/mediatek")
HDR = os.path.join(LINUX, "include/dt-bindings/clock/mediatek,mt6789-clk.h")

# External inputs. ulposc is the internal low-power oscillator; Linux has
# no clock for it either (orphan), the rate is the nominal one.
EXT = {"clk26m": ("CLK_PAD_CLK26M", "26 * MHZ"),
       "clk32k": ("CLK_PAD_CLK32K", "32768"),
       "ulposc": ("CLK_PAD_ULPOSC", "260 * MHZ")}
ALIAS = {"clkrtc": "clk32k"}  # the 32 kHz RTC clock is the clk32k pad


def src(name):
    s = open(os.path.join(CLK, name)).read()
    s = re.sub(r"/\*.*?\*/", "", s, flags=re.S)
    return re.sub(r"//[^\n]*", "", s)


def calls(text, macro):
    """Argument lists of every top-level MACRO(...) in text."""
    out = []
    for m in re.finditer(r"(?<![A-Za-z_0-9])" + macro + r"\(", text):
        i, depth, start = m.end(), 1, m.end()
        while depth:
            depth += {"(": 1, ")": -1}.get(text[i], 0)
            i += 1
        body = text[start:i - 1]
        args, depth, cur = [], 0, ""
        for c in body:
            if c == "," and depth == 0:
                args.append(cur.strip()); cur = ""
                continue
            depth += {"(": 1, ")": -1}.get(c, 0)
            cur += c
        args.append(cur.strip())
        out.append(args)
    return out


def unq(s):
    assert s.startswith('"') and s.endswith('"'), s
    return s[1:-1]


ids = {}
for m in re.finditer(r"#define\s+(CLK_\w+)\s+(\d+)", open(HDR).read()):
    ids[m.group(1)] = int(m.group(2))

# --- apmixedsys -------------------------------------------------------------
ap = src("clk-mt6789-apmixed.c")
plls = []
for a in calls(ap, "PLL"):
    if len(a) != 17 or not a[0].startswith("CLK_"):
        continue  # the macro definition itself
    (cid, name, reg, en_reg, en_mask, en_bit, pwr, flags, rst_bar, pd_reg,
     pd_shift, _tr, _ter, _teb, pcw_reg, pcw_shift, pcwbits) = a
    if en_reg == reg:
        mask = f"{en_mask} | BIT({en_bit})" if en_mask != "0" else f"BIT({en_bit})"
    else:
        mask = "0"
    uflags = "CLK_PLL_HAVE_RST_BAR" if "HAVE_RST_BAR" in flags else "0"
    plls.append(dict(id=cid, name=unq(name), reg=reg, pwr=pwr, mask=mask,
                     flags=uflags, rst=rst_bar, pd_reg=pd_reg,
                     pd_shift=pd_shift, pcw_reg=pcw_reg, pcw_shift=pcw_shift,
                     pcwbits=pcwbits))
plls.sort(key=lambda p: ids[p["id"]])
assert [ids[p["id"]] for p in plls] == list(range(len(plls))), "PLL ids not 0..n-1"

# --- topckgen ---------------------------------------------------------------
tk = src("clk-mt6789-topckgen.c")
parent_lists = {}
for m in re.finditer(r"static const char \* const (\w+)\[\]\s*=\s*\{(.*?)\};", tk, re.S):
    parent_lists[m.group(1)] = re.findall(r'"([^"]+)"', m.group(2))

factors = [dict(id=a[0], name=unq(a[1]), parent=unq(a[2]), mult=a[3], div=a[4])
           for a in calls(tk, "FACTOR") if len(a) == 5 and a[0].startswith("CLK_")]
muxes = []
for macro, kind in (("MUX_GATE_CLR_SET_UPD_FLAGS", "gate"), ("MUX_GATE_CLR_SET_UPD", "gate"),
                    ("MUX_CLR_SET_UPD_FLAGS", "nogate"), ("MUX_CLR_SET_UPD", "nogate"),
                    ("MUX", "plain")):
    for a in calls(tk, macro):
        if not a[0].startswith("CLK_"):
            continue
        if kind == "gate":
            cid, name, par, ofs, set_, clr, shift, width, gate, upd_ofs, upd = a[:11]
        elif kind == "nogate":
            cid, name, par, ofs, set_, clr, shift, width, upd_ofs, upd = a[:10]
            gate = "-1"
        else:
            cid, name, par, ofs, shift, width = a
            set_ = clr = upd_ofs = upd = gate = None
        muxes.append(dict(id=cid, name=unq(name), parents=par, ofs=ofs, set=set_,
                          clr=clr, shift=shift, width=width, gate=gate,
                          upd_ofs=upd_ofs, upd=upd, kind=kind))
muxes.sort(key=lambda m: ids[m["id"]])
factors.sort(key=lambda f: ids[f["id"]])

# --- infracfg_ao --------------------------------------------------------------
ia = src("clk-mt6789-infra_ao.c")
regs = {}
for m in re.finditer(r"static const struct mtk_gate_regs (\w+) = \{(.*?)\};", ia, re.S):
    f = dict(re.findall(r"\.(\w+)\s*=\s*(0x[0-9a-fA-F]+)", m.group(2)))
    regs[m.group(1)] = (f["set_ofs"], f["clr_ofs"], f["sta_ofs"])
gate_macros = {}
for m in re.finditer(r"#define (GATE_IFRAO\d)\(.*?\.regs = &(\w+),.*?\.ops = &(\w+)", ia, re.S):
    assert m.group(3) == "mtk_clk_gate_ops_setclr", m.group(0)
    gate_macros[m.group(1)] = m.group(2)
gates = []
for macro, rname in gate_macros.items():
    for a in calls(ia, macro):
        if a[0].startswith("CLK_"):
            gates.append(dict(id=a[0], name=unq(a[1]), parent=unq(a[2]), regs=rname,
                              shift=a[3]))
gates.sort(key=lambda g: ids[g["id"]])

# --- resets (infracfg_ao) -------------------------------------------------------
# From the stock devicetree's ti,syscon-reset table for infracfg_ao (assert
# register and bit; deassert is the register 4 bytes above), indices as in
# the binding header. Linux's index map (series 02) has UniPro and crypto one
# bank too high; compare and warn until that is fixed there.
RESETS = [("MT6789_INFRA_RST0_LVTS_AP_SWRST", 0x120, 0),
          ("MT6789_INFRA_RST1_UFSHCI_SWRST", 0x130, 15),
          ("MT6789_INFRA_RST2_UNIPRO_SWRST", 0x140, 7),
          ("MT6789_INFRA_RST3_UFS_CRYPTO_SWRST", 0x150, 21)]
resets = [(n, f"0x{o:x}", b) for n, o, b in RESETS]
rst_banks = sorted({o for _, o, _ in RESETS})
bank = {o: i for i, o in enumerate(rst_banks)}
for m in re.finditer(r"\[(MT6789_\w+)\]\s*=\s*(\d+)\s*\*\s*RST_NR_PER_BANK\s*\+\s*(\d+)", ia):
    want = next(((bank[o], b) for n, o, b in RESETS if n == m.group(1)), None)
    if want != (int(m.group(2)), int(m.group(3))):
        print(f"warning: Linux maps {m.group(1)} to bank {m.group(2)} bit {m.group(3)}, "
              f"stock DT says bank {want[0]} bit {want[1]}", file=sys.stderr)

# --- parent resolution ----------------------------------------------------------
where = {}
for p in plls:
    where[p["name"]] = ("APMIXED", p["id"])
for f in factors:
    where[f["name"]] = ("TOP", f["id"])
for m in muxes:
    where[m["name"]] = ("TOP", m["id"])
for g in gates:
    where[g["name"]] = ("INFRA", g["id"])
for n, (pad, _) in EXT.items():
    where[n] = ("EXT", pad)
for n, to in ALIAS.items():
    where[n] = where[to]

missing = sorted({n for n in [f["parent"] for f in factors] + [g["parent"] for g in gates]
                  + [p for m in muxes for p in parent_lists[m["parents"]]] if n not in where})
if missing:
    sys.exit(f"unresolved parent clocks: {missing}")

FLAG = {"APMIXED": "CLK_PARENT_APMIXED", "TOP": "CLK_PARENT_TOPCKGEN",
        "INFRA": "CLK_PARENT_INFRASYS", "EXT": "CLK_PARENT_EXT"}
PMACRO = {"APMIXED": "APMIXED_PARENT", "TOP": "TOP_PARENT", "INFRA": "INFRA_PARENT",
          "EXT": "EXT_PARENT"}


def nr(prefix):
    return max(v for k, v in ids.items() if k.startswith(prefix)) + 1


# --- output ---------------------------------------------------------------------
o = []
w = o.append
w("""// SPDX-License-Identifier: GPL-2.0
/*
 * MediaTek MT6789 clocks: apmixedsys, topckgen, infracfg_ao.
 *
 * Tables converted from the Linux driver (drivers/clk/mediatek/clk-mt6789-*.c,
 * Copyright (c) 2022 MediaTek Inc., Copyright (c) 2025 Arseniy Velikanov)
 * by opensol's uboot/gen-clk-mt6789.py, plus the infracfg_ao resets. Not
 * included: the audio dividers and the multimedia/camera gate blocks.
 */

#include <dm.h>
#include <log.h>
#include <asm/arch-mediatek/reset.h>
#include <asm/io.h>
#include <dt-bindings/clock/mediatek,mt6789-clk.h>
#include <dt-bindings/reset/mediatek,mt6789-resets.h>
#include <linux/bitops.h>
#include <linux/kernel.h>

#include "clk-mtk.h"

#define MT6789_PLL_FMAX		(3800UL * MHZ)
#define MT6789_PLL_FMIN		(1500UL * MHZ)
""")
w("enum {")
for pad, _ in EXT.values():
    w(f"\t{pad},")
w("};\n")
w("static const ulong ext_clock_rates[] = {")
for pad, rate in EXT.values():
    w(f"\t[{pad}] = {rate},")
w("};\n")

w("""#define PLL(_id, _reg, _pwr_reg, _en_mask, _flags, _rst_bar_mask,	\\
	    _pd_reg, _pd_shift, _pcw_reg, _pcw_shift, _pcwbits) {	\\
		.id = _id,						\\
		.reg = _reg,						\\
		.pwr_reg = _pwr_reg,					\\
		.en_mask = _en_mask,					\\
		.flags = _flags,					\\
		.rst_bar_mask = _rst_bar_mask,				\\
		.fmax = MT6789_PLL_FMAX,				\\
		.fmin = MT6789_PLL_FMIN,				\\
		.pd_reg = _pd_reg,					\\
		.pd_shift = _pd_shift,					\\
		.pcw_reg = _pcw_reg,					\\
		.pcw_shift = _pcw_shift,				\\
		.pcwbits = _pcwbits,					\\
		.pcwibits = 8,						\\
	}
""")
w("static const struct mtk_pll_data apmixed_plls[] = {")
for p in plls:
    w(f"\tPLL({p['id']}, {p['reg']}, {p['pwr']}, {p['mask']}, {p['flags']},")
    w(f"\t    {p['rst']}, {p['pd_reg']}, {p['pd_shift']}, {p['pcw_reg']}, {p['pcw_shift']},"
      f" {p['pcwbits']}),")
w("};\n")
w("""static const struct mtk_clk_tree mt6789_apmixedsys_clk_tree = {
	.pll_parent = EXT_PARENT(CLK_PAD_CLK26M),
	.ext_clk_rates = ext_clock_rates,
	.num_ext_clks = ARRAY_SIZE(ext_clock_rates),
	.plls = apmixed_plls,
	.num_plls = ARRAY_SIZE(apmixed_plls),
	.type = MTK_CLK_TREE_APMIXED,
};
""")

w("static const struct mtk_fixed_factor top_fixed_divs[] = {")
for f in factors:
    kind, pid = where[f["parent"]]
    w(f"\tFACTOR({f['id']}, {pid}, {f['mult']}, {f['div']}, {FLAG[kind]}),")
w("};\n")

used = []
for m in muxes:
    if m["parents"] not in used:
        used.append(m["parents"])
for pl in used:
    w(f"static const struct mtk_parent {pl}[] = {{")
    for n in parent_lists[pl]:
        kind, pid = where[n]
        w(f"\t{PMACRO[kind]}({pid}),")
    w("};\n")

w("static const struct mtk_composite top_muxes[] = {")
for m in muxes:
    if m["kind"] == "plain":
        w(f"\tMUX({m['id']}, {m['parents']}, {m['ofs']}, {m['shift']}, {m['width']}),")
    else:
        w(f"\tMUX_CLR_SET_UPD_FLAGS({m['id']}, {m['parents']}, {m['ofs']}, {m['set']},"
          f" {m['clr']},")
        w(f"\t\t\t      {m['shift']}, {m['width']}, {m['gate']}, {m['upd_ofs']},"
          f" {m['upd']}, CLK_MUX_SETCLR_UPD),")
w("};\n")

ntop = nr("CLK_TOP_")
w("static const int mt6789_id_top_offs_map[] = {")
w(f"\t[0 ... {ntop - 1}] = -1,")
for i, f in enumerate(factors):
    w(f"\t[{f['id']}] = {i},")
for i, m in enumerate(muxes):
    w(f"\t[{m['id']}] = {len(factors) + i},")
w("};\n")
w(f"""static const struct mtk_clk_tree mt6789_topckgen_clk_tree = {{
	.ext_clk_rates = ext_clock_rates,
	.num_ext_clks = ARRAY_SIZE(ext_clock_rates),
	.id_offs_map = mt6789_id_top_offs_map,
	.id_offs_map_size = ARRAY_SIZE(mt6789_id_top_offs_map),
	.fdivs_offs = 0,
	.muxes_offs = {len(factors)},
	.fdivs = top_fixed_divs,
	.muxes = top_muxes,
	.num_fdivs = ARRAY_SIZE(top_fixed_divs),
	.num_muxes = ARRAY_SIZE(top_muxes),
	.type = MTK_CLK_TREE_TOPCKGEN,
}};
""")

for rname, (s, c, st) in regs.items():
    w(f"static const struct mtk_gate_regs {rname} = {{")
    w(f"\t.set_ofs = {s},\n\t.clr_ofs = {c},\n\t.sta_ofs = {st},\n}};\n")
w("""#define GATE_IFRAO(_id, _parent, _regs, _shift, _pflag)	\\
	GATE_FLAGS(_id, _parent, &(_regs), _shift, CLK_GATE_SETCLR | (_pflag))
""")
w("static const struct mtk_gate infracfg_ao_clks[] = {")
for g in gates:
    kind, pid = where[g["parent"]]
    line = f"\tGATE_IFRAO({g['id']}, {pid}, {g['regs']}, {g['shift']}, {FLAG[kind]}),"
    if len(line.expandtabs(8)) > 100:
        line = (f"\tGATE_IFRAO({g['id']}, {pid}, {g['regs']}, {g['shift']},\n"
                f"\t\t   {FLAG[kind]}),")
    w(line)
w("};\n")
nifr = nr("CLK_IFRAO_")
w("static const int mt6789_id_ifrao_offs_map[] = {")
w(f"\t[0 ... {nifr - 1}] = -1,")
for i, g in enumerate(gates):
    w(f"\t[{g['id']}] = {i},")
w("};\n")
w("""static const struct mtk_clk_tree mt6789_infracfg_ao_clk_tree = {
	.ext_clk_rates = ext_clock_rates,
	.num_ext_clks = ARRAY_SIZE(ext_clock_rates),
	.id_offs_map = mt6789_id_ifrao_offs_map,
	.id_offs_map_size = ARRAY_SIZE(mt6789_id_ifrao_offs_map),
	.gates_offs = 0,
	.gates = infracfg_ao_clks,
	.num_gates = ARRAY_SIZE(infracfg_ao_clks),
	.type = MTK_CLK_TREE_INFRASYS,
};

/*
 * infracfg_ao software resets: one set register per bank (assert), the
 * clear register 4 bytes above (deassert).
 */
static const u16 mt6789_infra_rst_ofs[] = {
""" + "\n".join(f"\t0x{o:x}," for o in rst_banks) + """
};

static const u16 mt6789_infra_rst_idx_map[] = {
""" + "\n".join(f"\t[{n}] = {rst_banks.index(int(o, 16))} * 32 + {b}," for n, o, b in resets) + """
};

static const struct mediatek_reset_desc mt6789_infra_rst_desc = {
	.bank_ofs = mt6789_infra_rst_ofs,
	.nr_banks = ARRAY_SIZE(mt6789_infra_rst_ofs),
	.idx_map = mt6789_infra_rst_idx_map,
	.nr_idx = ARRAY_SIZE(mt6789_infra_rst_idx_map),
};

/* infracfg_ao is a reset controller as well. */
static int mt6789_clk_bind(struct udevice *dev)
{
	int ret = 0;

	if (dev_get_driver_data(dev) != (ulong)&mt6789_infracfg_ao_clk_tree)
		return 0;

	if (CONFIG_IS_ENABLED(RESET_MEDIATEK)) {
		ret = mediatek_reset_bind_set_clr(dev, &mt6789_infra_rst_desc);
		if (ret)
			debug("Warning: failed to bind reset controller\\n");
	}

	return ret;
}

static const struct udevice_id mt6789_clk_compat[] = {
	{
		.compatible = "mediatek,mt6789-apmixedsys",
		.data = (ulong)&mt6789_apmixedsys_clk_tree,
	},
	{
		.compatible = "mediatek,mt6789-topckgen",
		.data = (ulong)&mt6789_topckgen_clk_tree,
	},
	{
		.compatible = "mediatek,mt6789-infracfg-ao",
		.data = (ulong)&mt6789_infracfg_ao_clk_tree,
	},
	{ }
};

U_BOOT_DRIVER(mt6789_clk) = {
	.name = "mt6789-clk",
	.id = UCLASS_CLK,
	.of_match = mt6789_clk_compat,
	.bind = mt6789_clk_bind,
	.probe = mtk_clk_probe,
	.priv_auto = sizeof(struct mtk_clk_priv),
	.ops = &mtk_clk_ops,
};""")
open(OUT, "w").write("\n".join(o) + "\n")
print(f"{OUT}: {len(plls)} PLLs, {len(factors)} factors, {len(muxes)} muxes, "
      f"{len(gates)} infracfg_ao gates, {len(resets)} resets")
