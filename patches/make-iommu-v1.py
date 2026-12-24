#!/usr/bin/env python3
"""Build the MT6789 multimedia IOMMU + SMI series (11) on top of v7.4-rc2.

Run inside a clean kernel worktree at v7.4-rc2 (cwd). Produces:

  1. dt-bindings: memory: mediatek: Add MT6789 SMI
  2. dt-bindings: iommu: mediatek: Add MT6789 multimedia IOMMU
  3. memory: mtk-smi: Add MT6789 support
  4. iommu/mediatek: Add MT6789 support

The M4U is MT8186's design (one bank at 0x14016000, the same flags); the SMI
common is MT6893's (bus_sel) with the vendor's init registers, and the larbs
use MT6893's larb generation with MT6789's outstanding-request tables. The
SoC tables (larb ostd, common init, IOVA region mask, port IDs) are the
community port's, which cites the vendor MT8781 kernel as their source; the
community's physical-display workarounds (clearing MMU_EN, LK handoff) are not
carried. Port header: the vendor/community one, rewritten from the downstream
MTK_M4U_PORT_ID(table, domain, larb, port) to mainline's MTK_M4U_ID().

The DT half is make-dts-m2.py (SMI/IOMMU commit).
"""
import re
import subprocess
import sys

ME = "Alex Pawlowski <pawlowski.alx@gmail.com>"
FWD = "fwd/v7.4-rc2"
B = "Documentation/devicetree/bindings/"
IOMMU_YAML = B + "iommu/mediatek,iommu.yaml"
COMMON_YAML = B + "memory-controllers/mediatek,smi-common.yaml"
LARB_YAML = B + "memory-controllers/mediatek,smi-larb.yaml"
PORTH = "include/dt-bindings/memory/mediatek,mt6789-memory-port.h"
SMI = "drivers/memory/mtk-smi.c"
IOMMU = "drivers/iommu/mtk_iommu.c"


def run(*a, **kw):
    return subprocess.run(a, check=True, **kw)


def show(path):
    return run("git", "show", f"{FWD}:{path}", capture_output=True, text=True).stdout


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


def block(text, start, end="\n};\n"):
    i = text.index(start)
    j = text.index(end, i) + len(end)
    return text[i:j]


# ------------------------------------------------------------ 1: SMI bindings
edit(COMMON_YAML, "          - mediatek,mt6779-smi-common\n          - mediatek,mt6795-smi-common\n",
     "          - mediatek,mt6779-smi-common\n          - mediatek,mt6789-smi-common\n          - mediatek,mt6795-smi-common\n")
edit(COMMON_YAML, """  - if:  # for gen2 HW that have gals
      properties:
        compatible:
          enum:
            - mediatek,mt6779-smi-common
""", """  - if:  # for gen2 HW that have gals
      properties:
        compatible:
          enum:
            - mediatek,mt6779-smi-common
            - mediatek,mt6789-smi-common
""")
edit(COMMON_YAML, "  generation 2: mt2712, mt6779, mt8167,",
     "  generation 2: mt2712, mt6779, mt6789, mt8167,")
edit(LARB_YAML, "          - mediatek,mt6779-smi-larb\n          - mediatek,mt6795-smi-larb\n",
     "          - mediatek,mt6779-smi-larb\n          - mediatek,mt6789-smi-larb\n          - mediatek,mt6795-smi-larb\n")
edit(LARB_YAML, """            - mediatek,mt8183-smi-larb
            - mediatek,mt8186-smi-larb
            - mediatek,mt8188-smi-larb
""", """            - mediatek,mt6789-smi-larb
            - mediatek,mt8183-smi-larb
            - mediatek,mt8186-smi-larb
            - mediatek,mt8188-smi-larb
""")
edit(LARB_YAML, """              - mediatek,mt6779-smi-larb
              - mediatek,mt8186-smi-larb
""", """              - mediatek,mt6779-smi-larb
              - mediatek,mt6789-smi-larb
              - mediatek,mt8186-smi-larb
""")
s = open(COMMON_YAML).read()
assert "mediatek,mt6789-smi-common" in s
commit("dt-bindings: memory: mediatek: Add MT6789 SMI",
       """Add the MT6789 SMI common and local arbiters. Like MT8186, the common
has GALS clocks and every larb has an ID.""")

# ------------------------------------------------------------ 2: IOMMU binding + ports
edit(IOMMU_YAML, "          - mediatek,mt6795-m4u  # generation two\n",
     "          - mediatek,mt6789-iommu-mm         # generation two\n"
     "          - mediatek,mt6795-m4u  # generation two\n")
edit(IOMMU_YAML, """              - mediatek,mt2712-m4u
              - mediatek,mt6795-m4u
              - mediatek,mt6893-iommu-mm
""", """              - mediatek,mt2712-m4u
              - mediatek,mt6789-iommu-mm
              - mediatek,mt6795-m4u
              - mediatek,mt6893-iommu-mm
""")
edit(IOMMU_YAML, """          enum:
            - mediatek,mt6893-iommu-mm
            - mediatek,mt8186-iommu-mm
""", """          enum:
            - mediatek,mt6789-iommu-mm
            - mediatek,mt6893-iommu-mm
            - mediatek,mt8186-iommu-mm
""")
edit(IOMMU_YAML, "      dt-binding/memory/mt6795-larb-port.h for mt6795,\n",
     "      dt-binding/memory/mediatek,mt6789-memory-port.h for mt6789,\n"
     "      dt-binding/memory/mt6795-larb-port.h for mt6795,\n")

# An independent header: only the facts (port name, larb, port number) are
# taken from the vendor header, parsed and laid out afresh, so it can carry
# the dual licence DT binding headers need.
src = show(PORTH)
ports = re.findall(r"#define\s+(M4U_PORT_L\d+_\w+)\s+MTK_M4U_PORT_ID\(\s*MM_TAB\s*,\s*\w+\s*,\s*(\d+)\s*,\s*(\d+)\s*\)", src)
assert len(ports) == 132, len(ports)
lines, cur = [], None
for name, larb, port in ports:
    if larb != cur:
        lines.append(("" if cur is None else "\n") + f"/* larb{larb} */")
        cur = larb
    pad = "\t" * max(1, (48 - len("#define " + name) + 7) // 8)
    lines.append(f"#define {name}{pad}MTK_M4U_ID({larb}, {port})")
header = """/* SPDX-License-Identifier: GPL-2.0-only OR BSD-2-Clause */
#ifndef _DT_BINDINGS_MEMORY_MEDIATEK_MT6789_MEMORY_PORT_H_
#define _DT_BINDINGS_MEMORY_MEDIATEK_MT6789_MEMORY_PORT_H_

#include <dt-bindings/memory/mtk-memory-port.h>

/*
 * MT6789 multimedia IOMMU ports, as larb/port pairs.
 *
 * The IOMMU covers a 16 GiB DMA address space in 4 GiB regions; all ports of
 * a larb share one region. Display (larb0/1) uses 0~4G, video (larb4/7)
 * 4G~8G, camera and MDP (larb2/9/13/14/16/17/19/20) 8G~12G. Larbs 3, 5, 6,
 * 8, 10, 11, 12, 15 and 18 do not exist on MT6789.
 */

"""
open(PORTH, "w").write(header + "\n".join(lines) + "\n\n#endif\n")
commit("dt-bindings: iommu: mediatek: Add MT6789 multimedia IOMMU",
       """Add the multimedia IOMMU of MT6789 and its port IDs. It is the same design
as MT8186's: one bank, a bus clock, and the DISP power domain.

The port names and numbers follow MediaTek's vendor header for this SoC.""")

# ------------------------------------------------------------ 3: mtk-smi
fsmi = show(SMI)
ostd = block(fsmi, "static const u8 mtk_smi_larb_mt6789_ostd[][SMI_LARB_PORT_NR_MAX] = {")
init = block(fsmi, "static const struct mtk_smi_reg_pair mtk_smi_common_mt6789_init[SMI_COMMON_INIT_REGS_NR] = {")
edit(SMI, "static const u8 mtk_smi_larb_mt6893_ostd[][SMI_LARB_PORT_NR_MAX] = {",
     ostd + "\n" + "static const u8 mtk_smi_larb_mt6893_ostd[][SMI_LARB_PORT_NR_MAX] = {")
edit(SMI, "static const struct mtk_smi_larb_gen mtk_smi_larb_mt6893 = {",
     """static const struct mtk_smi_larb_gen mtk_smi_larb_mt6789 = {
	.config_port                = mtk_smi_larb_config_port_gen2_general,
	.flags_general	            = MTK_SMI_FLAG_THRT_UPDATE | MTK_SMI_FLAG_SW_FLAG,
	.larb_direct_to_common_mask = BIT(3) | BIT(5) | BIT(6) | BIT(8) |
				      BIT(10) | BIT(11) | BIT(12) | BIT(15) |
				      BIT(18) | BIT(19) | BIT(21) | BIT(22),
	.ostd		            = mtk_smi_larb_mt6789_ostd,
};

static const struct mtk_smi_larb_gen mtk_smi_larb_mt6893 = {""")
edit(SMI, """	{.compatible = "mediatek,mt6795-smi-larb", .data = &mtk_smi_larb_mt8173},
""", """	{.compatible = "mediatek,mt6789-smi-larb", .data = &mtk_smi_larb_mt6789},
	{.compatible = "mediatek,mt6795-smi-larb", .data = &mtk_smi_larb_mt8173},
""")
edit(SMI, "static const struct mtk_smi_reg_pair mtk_smi_common_mt6795_init[SMI_COMMON_INIT_REGS_NR] = {",
     init + "\n" + "static const struct mtk_smi_reg_pair mtk_smi_common_mt6795_init[SMI_COMMON_INIT_REGS_NR] = {")
edit(SMI, "static const struct mtk_smi_common_plat mtk_smi_common_mt6795 = {",
     """static const struct mtk_smi_common_plat mtk_smi_common_mt6789 = {
	.type     = MTK_SMI_GEN2,
	.has_gals = true,
	.bus_sel  = F_MMU1_LARB(1) | F_MMU1_LARB(2) | F_MMU1_LARB(4) |
		    F_MMU1_LARB(5) | F_MMU1_LARB(7),
	.init     = mtk_smi_common_mt6789_init,
};

static const struct mtk_smi_common_plat mtk_smi_common_mt6795 = {""")
s = open(SMI).read()
anchor = re.search(r'\t\{\.compatible = "mediatek,mt6795-smi-common", *\.data = &mtk_smi_common_mt6795\},\n', s)
assert anchor, "mt6795 smi-common match entry"
edit(SMI, anchor.group(0),
     '\t{.compatible = "mediatek,mt6789-smi-common", .data = &mtk_smi_common_mt6789},\n' + anchor.group(0))
# Strip the community's comments about its physical-display flag, if any
# leaked in through the copied tables.
s = open(SMI).read()
assert "PHYSICAL_DISPLAY" not in s
commit("memory: mtk-smi: Add MT6789 support",
       """Add the MT6789 SMI common and larbs. The common routes larbs 1, 2, 4,
5 and 7 to the second bus like MT6893's and needs the vendor's threshold
registers; the larbs use the MT6893 generation with MT6789's outstanding
request limits. Both tables come from the vendor kernel, as collected by
the dc-1-pmos community port.""",
       trailers="Link: https://github.com/denysvitali/dc-1-linux-kernel/blob/40b46d6fc4e6bfe08dd52b1d7fbe682e41ed9d06/drivers/memory/mtk-smi.c\n")

# ------------------------------------------------------------ 4: mtk_iommu
fio = show(IOMMU)
msk = block(fio, "static const unsigned int mt6789_larb_region_msk[MT6789_MULTI_REGION_NR_MAX][MTK_LARB_NR_MAX] = {")
# Reuse mainline's MT8192 layout (0~4G, 4G~8G, 8G~12G, ...): MT6789 uses its
# first three regions, so its plat data can point at mt8192_multi_dom.
msk = msk.replace("[MT6789_MULTI_REGION_NR_MAX]", "[MT8192_MULTI_REGION_NR_MAX]")
edit(IOMMU, "\tM4U_MT6779,\n", "\tM4U_MT6779,\n\tM4U_MT6789,\n")
s = open(IOMMU).read()
i = s.index("static const struct mtk_iommu_plat_data mt6795_data = {")
s = s[:i] + msk + """
static const struct mtk_iommu_plat_data mt6789_data_mm = {
	.m4u_plat       = M4U_MT6789,
	.flags          = HAS_BCLK | HAS_SUB_COMM_2BITS | OUT_ORDER_WR_EN |
			  WR_THROT_EN | IOVA_34_EN | MTK_IOMMU_TYPE_MM,
	.larbid_remap   = {{0}, {1}, {4}, {7}, {2},
			   {9, MTK_INVALID_LARBID, 19, 20},
			   {MTK_INVALID_LARBID, 14, 16},
			   {MTK_INVALID_LARBID, 13, MTK_INVALID_LARBID, 17}},
	.inv_sel_reg    = REG_MMU_INV_SEL_GEN2,
	.banks_num      = 1,
	.banks_enable   = {true},
	.iova_region    = mt8192_multi_dom,
	.iova_region_nr = ARRAY_SIZE(mt8192_multi_dom),
	.iova_region_larb_msk = mt6789_larb_region_msk,
};

""" + s[i:]
open(IOMMU, "w").write(s)
s = open(IOMMU).read()
anchor = re.search(r'\t\{ \.compatible = "mediatek,mt6795-m4u", +\.data = &mt6795_data\},\n', s)
assert anchor, "mt6795 match entry"
edit(IOMMU, anchor.group(0),
     '\t{ .compatible = "mediatek,mt6789-iommu-mm",    .data = &mt6789_data_mm}, /* mm: m4u */\n'
     + anchor.group(0))
commit("iommu/mediatek: Add MT6789 support",
       """MT6789's multimedia IOMMU is MT8186's design: one bank, the same
generation-two flags and 34-bit IOVAs. Its page tables are kept below 4 GiB
(no PGTABLE_PA_35_EN) until 35-bit table addresses are confirmed on this
SoC. The display larbs (0, 1) share the first 4 GiB region; the codecs and
camera/MDP larbs use the next two, as on MT8186.

The larb tables follow the dc-1-pmos community port (Denys Vitali), which
took them from MediaTek's MT8781 vendor kernel.""",
       trailers="Link: https://github.com/denysvitali/dc-1-linux-kernel/blob/40b46d6fc4e6bfe08dd52b1d7fbe682e41ed9d06/drivers/iommu/mtk_iommu.c\n")

# ------------------------------------------------------------ 5: map before attach
edit(IOMMU, """	struct mtk_iommu_domain *dom = to_mtk_domain(domain);

	/* The "4GB mode" M4U physically can not use the lower remap of Dram. */""", """	struct mtk_iommu_domain *dom = to_mtk_domain(domain);

	/* The page table only exists once the domain is attached */
	if (!dom->iop)
		return -ENODEV;

	/* The "4GB mode" M4U physically can not use the lower remap of Dram. */""")
edit(IOMMU, """	struct mtk_iommu_domain *dom = to_mtk_domain(domain);
	phys_addr_t pa;

	pa = dom->iop->iova_to_phys(dom->iop, iova);""", """	struct mtk_iommu_domain *dom = to_mtk_domain(domain);
	phys_addr_t pa;

	if (!dom->iop)
		return 0;

	pa = dom->iop->iova_to_phys(dom->iop, iova);""")
commit("iommu/mediatek: Don't touch the page table before the domain is attached",
       """A domain gets its bank and io-pgtable when it is first attached
(mtk_iommu_domain_finalise()). The IOMMU core installs the direct mappings
of a device's reserved regions in the default domain before attaching the
device, and expects drivers to either accept that or fail, in which case it
retries after the attach. mtk_iommu_iova_to_phys() and mtk_iommu_map()
instead dereference the not yet allocated page table.

This driver reports no IOMMU_RESV_DIRECT regions yet, so nothing reaches
these paths today; the next patch adds the device tree's reserved regions,
and without this one a device with such a region would crash the kernel
while it is probed. Report nothing mapped and refuse to map until the
domain is attached.""")

# ------------------------------------------------------------ 6: DT reserved regions
edit(IOMMU, "#include <dt-bindings/memory/mtk-memory-port.h>\n",
     "#include <dt-bindings/memory/mtk-memory-port.h>\n\n#include \"dma-iommu.h\"\n")
edit(IOMMU, """	if ((int)regionid < 0)
		return;
	curdom = data->plat_data->iova_region + regionid;""", """	iommu_dma_get_resv_regions(dev, head);

	if ((int)regionid < 0)
		return;
	curdom = data->plat_data->iova_region + regionid;""")
commit("iommu/mediatek: Report reserved regions from the device tree",
       """Boot firmware may leave a display engine scanning out a splash screen
from a physical address. When the IOMMU takes over the engine's port, that
address must stay mapped until the display driver reprograms the engine,
or the engine faults: on MT6789 the boot loader's overlay engine keeps
fetching its framebuffer, and as soon as the larb ports are switched to
translation it reads unmapped IOVAs (fault type 0x5 on larb 0 port 2) and
the screen turns to noise.

The device tree describes such regions with "iommu-addresses" on a
reserved-memory node referenced by the device's "memory-region". Collect
them with iommu_dma_get_resv_regions(), as other IOMMU drivers do, so the
core identity-maps them in the default domain.""")
