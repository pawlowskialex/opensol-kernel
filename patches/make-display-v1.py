#!/usr/bin/env python3
"""Build the kernel half of the MT6789 display series (12), part 1.

Run inside a clean kernel worktree at opensol/02-mt6789-clk (cwd): patches 1-2
extend files that series 02 adds. Produces:

  1. dt-bindings: arm: mediatek: mmsys: Add MT6789
  2. clk: mediatek: Add MT6789 mmsys clock controller
  3. soc: mediatek: mmsys: Add MT6789 support
  4. dt-bindings: phy: mediatek,dsi-phy: Add MT6789
  5. dt-bindings: display: mediatek: dsi: Add MT6789
  6. dt-bindings: display: panel: novatek,nt36523: Add Daylight DC-1 panel

Patches 1-2 are the mmsys part of Arseniy Velikanov's v2 clock series, which
v3 (series 02) left for the display series. They keep his authorship and his
Signed-off-by from the public v2 posting.

Part 1 only describes the hardware: the mmsys clocks let the DISP power domain
and the display nodes exist in the DT, and the panel node gives simpledrm the
panel's rotation and physical size (simple-framebuffer "panel" phandle). The
DSI host, MIPI-TX and panel drivers come in part 2.

The DT half is make-dts-m2.py (display commits).
"""
import subprocess
import sys

V2 = "/opensol/patches/upstream-v2-velikanov"
VEL = "Arseniy Velikanov <me@adomerle.pw>"
ME = "Alex Pawlowski <pawlowski.alx@gmail.com>"
CLKH = "include/dt-bindings/clock/mediatek,mt6789-clk.h"
MMSYS_YAML = "Documentation/devicetree/bindings/arm/mediatek/mediatek,mmsys.yaml"
PHY_YAML = "Documentation/devicetree/bindings/phy/mediatek,dsi-phy.yaml"
DSI_YAML = "Documentation/devicetree/bindings/display/mediatek/mediatek,dsi.yaml"
NT_YAML = "Documentation/devicetree/bindings/display/panel/novatek,nt36523.yaml"


def run(*a, **kw):
    return subprocess.run(a, check=True, **kw)


def edit(path, old, new, count=1):
    s = open(path).read()
    if s.count(old) != count:
        sys.exit(f"{path}: anchor found {s.count(old)}x (want {count}):\n{old}")
    open(path, "w").write(s.replace(old, new))


def commit(subject, body, author=None):
    tags = f"Signed-off-by: {ME}\n"
    if author == VEL:
        tags = f"Signed-off-by: {VEL}\nCo-developed-by: {ME}\nSigned-off-by: {ME}\n"
    msg = f"{subject}\n\n{body}\n\n{tags}"
    run("git", "add", "-A")
    cmd = ["git", "-c", "user.name=Alex Pawlowski", "-c",
           "user.email=pawlowski.alx@gmail.com", "commit", "-q", "-m", msg]
    if author:
        cmd += ["--author", author]
    run(*cmd)
    print("committed:", subject)


def v2_file(path):
    """Extract a newly added file from Arseniy's v2 driver patch."""
    p = open(f"{V2}/v2-2-driver.patch").read()
    start = p.index(f"diff --git a/{path} b/{path}\n")
    body = p[start:].split("\n@@ ", 1)[1].split("\n", 1)[1]
    end = body.find("\ndiff --git ")
    if end >= 0:
        body = body[:end + 1]
    lines = [l[1:] for l in body.splitlines() if l.startswith("+")]
    return "\n".join(lines) + "\n"


# ------------------------------------------------------------ 1: bindings
edit(MMSYS_YAML, "              - mediatek,mt6779-mmsys\n",
     "              - mediatek,mt6779-mmsys\n"
     "              - mediatek,mt6789-mmsys\n")

MM_IDS = """#define CLK_MM_DISP_MUTEX0	0
#define CLK_MM_APB_BUS	1
#define CLK_MM_DISP_OVL0	2
#define CLK_MM_DISP_RDMA0	3
#define CLK_MM_DISP_OVL0_2L	4
#define CLK_MM_DISP_WDMA0	5
#define CLK_MM_DISP_RSZ0	6
#define CLK_MM_DISP_AAL0	7
#define CLK_MM_DISP_CCORR0	8
#define CLK_MM_DISP_COLOR0	9
#define CLK_MM_SMI_INFRA	10
#define CLK_MM_DISP_DSC_WRAP0	11
#define CLK_MM_DISP_GAMMA0	12
#define CLK_MM_DISP_POSTMASK0	13
#define CLK_MM_DISP_DITHER0	14
#define CLK_MM_SMI_COMMON	15
#define CLK_MM_DSI0	16
#define CLK_MM_DISP_FAKE_ENG0	17
#define CLK_MM_DISP_FAKE_ENG1	18
#define CLK_MM_SMI_GALS	19
#define CLK_MM_SMI_IOMMU	20
#define CLK_MM_DSI0_DSI_CK_DOMAIN	21
#define CLK_MM_DISP_26M	22

"""
edit(CLKH, "#define CLK_MFGCFG_BG3D\t0\n\n", "#define CLK_MFGCFG_BG3D\t0\n\n" + MM_IDS)
commit("dt-bindings: arm: mediatek: mmsys: Add MT6789",
       """Add the MT6789 multimedia system controller, which also provides the
display clocks, and the IDs of those clocks.""", author=VEL)

# ------------------------------------------------------------ 2: clk driver
K = "drivers/clk/mediatek/Kconfig"
edit(K, """config COMMON_CLK_MT6789_MFGCFG
	tristate "Clock driver for Mediatek MT6789 mfgcfg clocks"
	depends on COMMON_CLK_MT6789
	default COMMON_CLK_MT6789
	help
	  This driver supports Mediatek MT6789 mfgcfg clocks.
""", """config COMMON_CLK_MT6789_MFGCFG
	tristate "Clock driver for Mediatek MT6789 mfgcfg clocks"
	depends on COMMON_CLK_MT6789
	default COMMON_CLK_MT6789
	help
	  This driver supports Mediatek MT6789 mfgcfg clocks.

config COMMON_CLK_MT6789_MMSYS
	tristate "Clock driver for Mediatek MT6789 mmsys clocks"
	depends on COMMON_CLK_MT6789
	default COMMON_CLK_MT6789
	help
	  This driver supports the clock gates of the MediaTek MT6789
	  multimedia system (mmsys). They feed the display pipeline: the
	  overlay and read DMA engines, the display post-processing blocks,
	  the DSI host and the multimedia SMI bus.
""")
edit("drivers/clk/mediatek/Makefile",
     "obj-$(CONFIG_COMMON_CLK_MT6789_MFGCFG) += clk-mt6789-mfgcfg.o\n",
     "obj-$(CONFIG_COMMON_CLK_MT6789_MFGCFG) += clk-mt6789-mfgcfg.o\n"
     "obj-$(CONFIG_COMMON_CLK_MT6789_MMSYS) += clk-mt6789-mm.o\n")
mm = v2_file("drivers/clk/mediatek/clk-mt6789-mm.c")
# The driver is instantiated by mtk-mmsys as a platform device; it has no OF
# match table, so it does not need <linux/of_device.h>.
mm = mm.replace("#include <linux/of_device.h>\n", "")
open("drivers/clk/mediatek/clk-mt6789-mm.c", "w").write(mm)
commit("clk: mediatek: Add MT6789 mmsys clock controller",
       """Add the display (mmsys) clock gates of MT6789. The mmsys driver
instantiates this driver, like on the other MediaTek SoCs.""", author=VEL)

# ------------------------------------------------------------ 3: mmsys
M = "drivers/soc/mediatek/mtk-mmsys.c"
edit(M, """static const struct mtk_mmsys_driver_data mt6795_mmsys_driver_data = {""",
     """static const struct mtk_mmsys_driver_data mt6789_mmsys_driver_data = {
	.clk_driver = "clk-mt6789-mm",
};

static const struct mtk_mmsys_driver_data mt6795_mmsys_driver_data = {""")
edit(M, """	{ .compatible = "mediatek,mt6779-mmsys", .data = &mt6779_mmsys_driver_data },
""", """	{ .compatible = "mediatek,mt6779-mmsys", .data = &mt6779_mmsys_driver_data },
	{ .compatible = "mediatek,mt6789-mmsys", .data = &mt6789_mmsys_driver_data },
""")
commit("soc: mediatek: mmsys: Add MT6789 support",
       """Add the MT6789 multimedia system controller. For now it only
instantiates the mmsys clock driver; the display routing follows with the
display pipeline.""")

# ------------------------------------------------------------ 4: dsi-phy
edit(PHY_YAML, """          - enum:
              - mediatek,mt6893-mipi-tx
""", """          - enum:
              - mediatek,mt6789-mipi-tx
              - mediatek,mt6893-mipi-tx
""")
commit("dt-bindings: phy: mediatek,dsi-phy: Add MT6789",
       """The MIPI D-PHY transmitter of the MT6789 is compatible with the MT8183
one: same register layout, and the MT8183 programming (PLL, LDO
reference, impedance codes, lane control, bandgap low-pass filter) drives
the DSC panel of a Daylight DC-1 at 672 Mbps per lane. Add a compatible
for it with the MT8183 fallback.""")

# ------------------------------------------------------------ 5: dsi
edit(DSI_YAML, """          - mediatek,mt2701-dsi
          - mediatek,mt7623-dsi
""", """          - mediatek,mt2701-dsi
          - mediatek,mt6789-dsi
          - mediatek,mt7623-dsi
""")
commit("dt-bindings: display: mediatek: dsi: Add MT6789",
       """Add the MT6789 DSI host. Its register map is close to the MT8186 one
(command queue at 0xd00, DSI_SIZE_CON), but the hardware differs from it
in ways a driver has to know about, so it gets its own compatible
without a fallback:

- DSI_INTSTA bit 4 flags the end of a video mode frame (on MT8186 it is
  the external TE interrupt);
- it can end the vertical front porch of a frame early on request
  (DSI_VFP_EARLY_STOP at 0x3c);
- its horizontal sync, back and front porch word counts are the payload
  sizes of the blanking packets, without the allowance for the LP/HS
  transitions that the MT8186 values have;
- its D-PHY timing follows MediaTek's nanosecond-based calculation for
  this SoC (LPX and HS-PREPARE even, HS-EXIT odd, CONT_DET 3), which the
  boot firmware programs; the MT8186 calculation gives other values at
  the same lane rate.""")

# ------------------------------------------------------------ 6: panel
edit(NT_YAML, """description: |
  The Novatek NT36523 is a generic DSI Panel IC used to drive dsi
  panels. Support video mode panels from China Star Optoelectronics
  Technology (CSOT) and BOE Technology.
""", """description: |
  The Novatek NT36523 is a generic DSI Panel IC used to drive dsi
  panels. Support video mode panels from China Star Optoelectronics
  Technology (CSOT), BOE Technology and Sharp.
""")
edit(NT_YAML, """      - items:
          - enum:
              - lenovo,j606f-boe-nt36523w
          - const: novatek,nt36523w
""", """      - items:
          - enum:
              - lenovo,j606f-boe-nt36523w
          - const: novatek,nt36523w
      - items:
          - enum:
              - daylight,dc-1-sharp-nt36523n
          - const: novatek,nt36523n
""")
edit(NT_YAML, """  vddio-supply:
    description: regulator that supplies the I/O voltage
""", """  vddio-supply:
    description: regulator that supplies the I/O voltage

  avdd-supply:
    description: positive analog supply (AVDD)

  avee-supply:
    description: negative analog supply (AVEE)
""")
edit(NT_YAML, """  - if:
      properties:
        compatible:
          contains:
            enum:
              - novatek,nt36523w
    then:
""", """  - if:
      properties:
        compatible:
          contains:
            enum:
              - novatek,nt36523n
              - novatek,nt36523w
    then:
""")
edit(NT_YAML, """        ports:
          required:
            - port@1

unevaluatedProperties: false
""", """        ports:
          required:
            - port@1
  - if:
      properties:
        compatible:
          contains:
            const: novatek,nt36523n
    then:
      required:
        - avdd-supply
        - avee-supply
    else:
      properties:
        avdd-supply: false
        avee-supply: false

unevaluatedProperties: false
""")
commit("dt-bindings: display: panel: novatek,nt36523: Add Daylight DC-1 panel",
       """The Daylight DC-1 tablet uses a 10.5" 1200x1600 Sharp video mode panel
driven by a Novatek NT36523N over a single four-lane DSI link. Unlike the
other NT36523 panels it needs external positive and negative analog
supplies.""")

# ============================================================ part 2
# ------------------------------------------------------------ 8: OVL boot framebuffer binding
for y in ("mediatek,ovl.yaml", "mediatek,ovl-2l.yaml"):
    p = "Documentation/devicetree/bindings/display/mediatek/" + y
    s = open(p).read()
    anchor = "  power-domains:\n"
    assert s.count(anchor) == 1, (p, s.count(anchor))
    s = s.replace(anchor, """  memory-region:
    maxItems: 1
    description:
      Boot framebuffer the engine may still be scanning out when the OS
      starts; with "iommu-addresses" it stays mapped until the driver takes
      over.

""" + anchor)
    open(p, "w").write(s)
commit("dt-bindings: display: mediatek: ovl: Allow a boot framebuffer region",
       """The boot loader can leave the overlay engines scanning out a splash
screen. Allow a memory-region on the OVL nodes, so that a reserved-memory
node with "iommu-addresses" can keep that buffer mapped in the IOMMU until
the display driver takes over.""")

# ------------------------------------------------------------ 9+: stored patch sets
# Written as plain commits in scratch worktrees and exported with
# git format-patch; applied in order here. dsi/ = DSI host + panel, drm/ =
# mmsys routing, mutex, DRM path, DDP components, DSC encoder.
import glob
for d in ("drm", "dsi"):
    files = sorted(glob.glob(f"/opensol/patches/files/display/{d}/*.patch"))
    if files:
        run("git", "-c", "user.name=Alex Pawlowski", "-c", "user.email=pawlowski.alx@gmail.com",
            "am", "-q", "--committer-date-is-author-date", *files)
        print(f"applied {len(files)} patches from {d}/")

