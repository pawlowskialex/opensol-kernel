#!/usr/bin/env python3
"""DEVELOPMENT ONLY (applied by scripts/in-container/vdec-mod.sh, never
exported): map the decoder blocks the running kernel's DT doesn't list yet
(VP8, second bitstream reader, VP9, HEVC), relative to the "ld" region, so
that new backends can be hot-swapped before the DT has them.
cwd: the generated tree."""
import sys
p = "drivers/media/platform/mediatek/vcodec/decoder/mtk_vcodec_dec_drv.c"
s = open(p).read()
anchor = """		dev->vdecsys_regmap = syscon_regmap_lookup_by_phandle(pdev->dev.of_node,
								      "mediatek,vdecsys");"""
if s.count(anchor) != 1:
    sys.exit("dev-regions.py: anchor not found")
shim = """		/* DEVELOPMENT ONLY: blocks the running DT doesn't list yet */
		if (dev->vdec_pdata->fw_less) {
			static const struct { int idx; u32 off, size; } extra[] = {
				{ VDEC_HWD, 0x7800, 0x800 }, { VDEC_HWQ, 0x8000, 0x400 },
				{ VDEC_HWB, 0x6800, 0x800 }, { VDEC_HWG, 0x8400, 0x400 },
			};
			struct resource *ld = platform_get_resource_byname(pdev, IORESOURCE_MEM, "ld");

			for (i = 0; ld && i < ARRAY_SIZE(extra); i++)
				if (!dev->reg_base[extra[i].idx])
					dev->reg_base[extra[i].idx] =
						devm_ioremap(&pdev->dev, ld->start + extra[i].off,
							     extra[i].size);
		}
"""
open(p, "w").write(s.replace(anchor, shim + anchor))

# The running mtk-vcodec-common predates the NO_FW capability change (it
# reports 4K disabled); only the decoder module is swapped.
p = "drivers/media/platform/mediatek/vcodec/decoder/mtk_vcodec_dec_drv.c"
s = open(p).read()
anchor = """		dev->dec_capability =
			mtk_vcodec_fw_get_vdec_capa(dev->fw_handler);
"""
if s.count(anchor) != 1:
    sys.exit("dev-regions.py: capability anchor not found")
open(p, "w").write(s.replace(anchor, anchor + """		if (dev->vdec_pdata->fw_less)	/* DEVELOPMENT ONLY */
			dev->dec_capability = 0;
"""))

# The running mtk-vcodec-common has the old register index enum (and the
# decoder device struct layout it implies): keep it, and put the HEVC block
# (mapped above at 0x8000) in the unused hwq slot.
p = "drivers/media/platform/mediatek/vcodec/common/mtk_vcodec_cmn_drv.h"
s = open(p).read()
if s.count("\tVDEC_HEVC,\n") != 1:
    sys.exit("dev-regions.py: VDEC_HEVC not found")
s = s.replace("\tVDEC_HEVC,\n", "")
open(p, "w").write(s)
p = "drivers/media/platform/mediatek/vcodec/decoder/mtk_vcodec_dec_drv.h"
s = open(p).read()
open(p, "w").write("#define VDEC_HEVC VDEC_HWQ\t/* DEVELOPMENT ONLY */\n" + s)
