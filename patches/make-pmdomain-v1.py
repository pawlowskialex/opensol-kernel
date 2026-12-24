#!/usr/bin/env python3
"""Build the MT6789 SCPSYS power-domain series (04) on top of v7.4-rc2.

Run inside a clean kernel worktree at v7.4-rc2 (cwd). Produces three commits:

  1. dt-bindings: power: mediatek: Add MT6789 power controller
  2. dt-bindings: mfd: mediatek: mt8195-scpsys: Add MT6789
  3. pmdomain: mediatek: Add MT6789 power domains

Sources:
  - domain data: the community DC-1 port (fwd/v7.4-rc2,
    drivers/pmdomain/mediatek/mt6789-pm-domains.h, Denys Vitali), rewritten in
    mainline style (patches/files/pmdomain/), with the INFRACFG offsets taken
    from the identical MT8192 layout in <linux/soc/mediatek/infracfg.h> and
    new-style access-controllers bus protection
  - power-off order: mainline's (PWR_ON_2ND, then PWR_ON). MediaTek's
    MT6781 code releases PWR_ON first; an extra option for that was dropped
    after opensol117x (2026-11-24) ran the standard order cleanly: cold boot,
    3 blank/unblank cycles with the DISP domain off, GPU, 3 s2idle at the
    deepest SPM level
  - the community's 100 us post-ack delay (pwr_on_delay_us) is NOT carried:
    no MediaTek source for it was found
"""
import shutil
import subprocess
import sys

F = "/opensol/patches/files/pmdomain/"
ME = "Alex Pawlowski <pawlowski.alx@gmail.com>"
PC = "Documentation/devicetree/bindings/power/mediatek,power-controller.yaml"
SC = "Documentation/devicetree/bindings/mfd/mediatek,mt8195-scpsys.yaml"
D = "drivers/pmdomain/mediatek/"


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


# ------------------------------------------------------------ 1: binding
edit(PC, "      - mediatek,mt6735-power-controller\n",
     "      - mediatek,mt6735-power-controller\n"
     "      - mediatek,mt6789-power-controller\n")
edit(PC, '              "include/dt-bindings/power/mt6795-power.h" - for MT8167 type power domain.\n',
     '              "include/dt-bindings/power/mediatek,mt6789-power.h" - for MT6789 type power domain.\n'
     '              "include/dt-bindings/power/mt6795-power.h" - for MT8167 type power domain.\n')
edit(PC, """  - if:
      properties:
        compatible:
          contains:
            enum:
              - mediatek,mt8183-power-controller
""", """  - if:
      properties:
        compatible:
          contains:
            const: mediatek,mt6789-power-controller
    then:
      properties:
        access-controllers:
          items:
            - description: handle to INFRACFG register block

  - if:
      properties:
        compatible:
          contains:
            enum:
              - mediatek,mt8183-power-controller
""")
shutil.copy(F + "mediatek,mt6789-power.h", "include/dt-bindings/power/")
commit("dt-bindings: power: mediatek: Add MT6789 power controller",
       "Add the compatible for the SCPSYS power controller of the MediaTek\n"
       "MT6789 (Helio G99) and the header with its power domain IDs.\n\n"
       "MT6789 needs a single access controller for bus protection, the\n"
       "INFRACFG_AO block.")

# ------------------------------------------------------------ 2: scpsys syscon
edit(SC, "          - mediatek,mt6795-scpsys\n",
     "          - mediatek,mt6789-scpsys\n"
     "          - mediatek,mt6795-scpsys\n")
commit("dt-bindings: mfd: mediatek: mt8195-scpsys: Add MT6789",
       "Add the compatible for the SCPSYS block of the MediaTek MT6789, which\n"
       "holds its power controller.")

# ------------------------------------------------------------ 3: MT6789 data
shutil.copy(F + "mt6789-pm-domains.h", D)
edit(D + "mtk-pm-domains.c", '#include "mt6735-pm-domains.h"\n',
     '#include "mt6735-pm-domains.h"\n#include "mt6789-pm-domains.h"\n')
edit(D + "mtk-pm-domains.c", """	{
		.compatible = "mediatek,mt6795-power-controller",
""", """	{
		.compatible = "mediatek,mt6789-power-controller",
		.data = &mt6789_scpsys_data,
	},
	{
		.compatible = "mediatek,mt6795-power-controller",
""")
commit("pmdomain: mediatek: Add MT6789 power domains",
       "Add the 15 SCPSYS power domains of the MediaTek MT6789 (Helio G99):\n"
       "MD, CONN, the four MFG (GPU) domains, ISP, IPE, VDEC, VENC, DISP,\n"
       "AUDIO and the three CAM domains.\n\n"
       "The INFRACFG bus protection registers sit at the MT8192 offsets, so\n"
       "reuse those definitions. All domains but DISP are kept off at probe\n"
       "and powered by their consumers only; DISP is left as the boot firmware\n"
       "leaves it (scanning out the splash screen), as on MT8186.\n\n"
       "The domain table follows the one in the dc-1-pmos community port\n"
       "(Denys Vitali); its status registers and bits were checked on the\n"
       "device.\n\n"
       "Tested on a Daylight DC-1 (MT8781, a MT6789 variant): MFG0-3 power the\n"
       "Mali-G57 MC2 through panfrost.",
       "Link: https://github.com/denysvitali/dc-1-linux-kernel/blob/40b46d6fc4e6bfe08dd52b1d7fbe682e41ed9d06/drivers/pmdomain/mediatek/mt6789-pm-domains.h\n")
