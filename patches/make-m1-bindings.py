#!/usr/bin/env python3
"""Create the MT6789/DC-1 binding commits on the current branch (run in the worktree)."""
import subprocess, sys
B = "Documentation/devicetree/bindings/"
AUTHOR = "Alex Pawlowski <pawlowski.alx@gmail.com>"

def edit(path, old, new):
    s = open(path).read()
    if s.count(old) != 1:
        sys.exit(f"{path}: anchor found {s.count(old)} times:\n{old}")
    open(path, "w").write(s.replace(old, new))

def commit(paths, subject, body):
    subprocess.run(["git", "add", *paths], check=True)
    msg = f"{subject}\n\n{body}\n\nSigned-off-by: {AUTHOR}\n"
    subprocess.run(["git", "-c", "user.name=Alex Pawlowski", "-c", "user.email=pawlowski.alx@gmail.com",
                    "commit", "-q", "--author", AUTHOR, "-m", msg], check=True)
    print("committed:", subject)

p = B + "vendor-prefixes.yaml"
edit(p, '  "^dcltek,.*":\n', '  "^daylight,.*":\n    description: Daylight Computer Co.\n  "^dcltek,.*":\n')
commit([p], "dt-bindings: vendor-prefixes: Add Daylight Computer Co.",
       "Daylight Computer Co. makes the DC-1, a tablet with a reflective LCD.\nAdd a vendor prefix for it.")

p = B + "arm/mediatek.yaml"
edit(p, "          - const: mediatek,mt6779\n",
     "          - const: mediatek,mt6779\n"
     "      - items:\n          - enum:\n              - daylight,dc-1\n"
     "          - const: mediatek,mt8781\n          - const: mediatek,mt6789\n")
commit([p], "dt-bindings: arm: mediatek: Add Daylight DC-1",
       "The Daylight DC-1 is a 10.5\" tablet with a reflective LCD, built around\n"
       "the MediaTek MT8781, the tablet/IoT variant of the MT6789 (Helio G99).\n\n"
       "Follow the MT8370/MT8188 precedent: the board compatible is followed by\n"
       "the MT8781 compatible and then the MT6789 one it is derived from.")

simple = [
    ("timer/mediatek,timer.yaml", "              - mediatek,mt8183-timer\n", "mediatek,mt6789-timer",
     "dt-bindings: timer: mediatek: Add MT6789 system timer",
     "The MT6789 system timer is compatible with the MT6765 one. Add a\ncompatible for it with the MT6765 fallback."),
    ("serial/mediatek,uart.yaml", "              - mediatek,mt6795-uart\n", "mediatek,mt6789-uart",
     "dt-bindings: serial: mediatek,uart: Add MT6789",
     "Add a compatible for the UARTs on the MT6789 SoC, which are compatible\nwith the MT6577 UART."),
    ("watchdog/mediatek,mtk-wdt.yaml", "              - mediatek,mt6797-wdt\n", "mediatek,mt6789-wdt",
     "dt-bindings: watchdog: mediatek,mtk-wdt: Add MT6789",
     "The MT6789 watchdog is compatible with the MT6589 one. Add a compatible\nfor it with the MT6589 fallback."),
    ("i2c/i2c-mt65xx.yaml", "              - mediatek,mt6878-i2c\n", "mediatek,mt6789-i2c",
     "dt-bindings: i2c: i2c-mt65xx: Add MT6789",
     "The I2C controllers on the MT6789 SoC are compatible with the MT8188\nones. Add a compatible for them with the MT8188 fallback."),
    ("nvmem/mediatek,efuse.yaml", "              - mediatek,mt7622-efuse\n", "mediatek,mt6789-efuse",
     "dt-bindings: nvmem: mediatek: efuse: Add MT6789",
     "Add a compatible for the efuse block on the MT6789 SoC, which works with\nthe generic MediaTek efuse driver."),
]
for f, anchor, compat, subj, body in simple:
    p = B + f
    edit(p, anchor, f"              - {compat}\n" + anchor)
    commit([p], subj, body)

p = B + "soc/mediatek/mediatek,pwrap.yaml"
edit(p, "              - mediatek,mt8188-pwrap\n              - mediatek,mt8189-pwrap\n",
        "              - mediatek,mt6789-pwrap\n              - mediatek,mt8188-pwrap\n              - mediatek,mt8189-pwrap\n")
commit([p], "dt-bindings: soc: mediatek: pwrap: Add MT6789",
       "The PMIC wrapper on the MT6789 SoC is compatible with the MT8195 one.\n"
       "Add a compatible for it with the MT8195 fallback, as done for MT8188.")

# ---- UFS host: the reset lines (generic), then MT6789 with its clocks ----
p = B + "ufs/mediatek,ufs.yaml"
edit(p, """  reg:
    maxItems: 1

  vcc-supply: true
""", """  reg:
    maxItems: 1

  resets:
    minItems: 3
    maxItems: 4

  reset-names:
    minItems: 3
    items:
      - const: hci_rst
      - const: unipro_rst
      - const: crypto_rst
      - const: mphy_rst

  vcc-supply: true
""")
commit([p], "dt-bindings: ufs: mediatek,ufs: Describe the reset lines",
       "The driver requests the host controller, UniPro, crypto and M-PHY reset\n"
       "lines by name and pulses them before enabling the host controller, but\n"
       "the binding doesn't describe them. Add them, the M-PHY reset as\n"
       "optional (the driver carries on without any of them).")

edit(p, """  compatible:
    enum:
      - mediatek,mt8183-ufshci
      - mediatek,mt8192-ufshci
      - mediatek,mt8195-ufshci
""", """  compatible:
    oneOf:
      - enum:
          - mediatek,mt8183-ufshci
          - mediatek,mt8192-ufshci
          - mediatek,mt8195-ufshci
      - items:
          - enum:
              - mediatek,mt6789-ufshci
          - const: mediatek,mt8183-ufshci
""")
UFS_PATH = p

p = B + "phy/mediatek,ufs-phy.yaml"
edit(p, "              - mediatek,mt8195-ufsphy\n          - const: mediatek,mt8183-ufsphy\n",
        "              - mediatek,mt6789-ufsphy\n              - mediatek,mt8195-ufsphy\n          - const: mediatek,mt8183-ufsphy\n")
commit([p], "dt-bindings: phy: mediatek,ufs-phy: Add MT6789",
       "The UFS M-PHY in the MT6789 SoC is compatible with the MT8183 one. Add a\n"
       "compatible for it with the MT8183 fallback.")

p = UFS_PATH
edit(p, """            - const: ufs_mem_sub
    else:
      properties:
        clocks:
          maxItems: 1
        clock-names:
          items:
            - const: ufs
""", """            - const: ufs_mem_sub

  - if:
      properties:
        compatible:
          contains:
            const: mediatek,mt6789-ufshci
    then:
      properties:
        clocks:
          minItems: 3
          maxItems: 3
        clock-names:
          items:
            - const: ufs
            - const: ufs_aes
            - const: unipro_tick

  - if:
      properties:
        compatible:
          not:
            contains:
              enum:
                - mediatek,mt6789-ufshci
                - mediatek,mt8195-ufshci
    then:
      properties:
        clocks:
          maxItems: 1
        clock-names:
          items:
            - const: ufs
""")
commit([p], "dt-bindings: ufs: mediatek,ufs: Add MT6789",
       "The UFS host controller in the MT6789 SoC is compatible with the MT8183\n"
       "one; add a compatible for it with the MT8183 fallback.\n\n"
       "Besides its core clock, it needs the inline crypto engine clock and the\n"
       "UniPro tick clock: without them the UniPro link times out. (The UniPro\n"
       "system and M-PHY bus clocks belong to the M-PHY.)")

p = B + "mmc/mtk-sd.yaml"
edit(p, "              - mediatek,mt6893-mmc\n",
        "              - mediatek,mt6789-mmc\n              - mediatek,mt6893-mmc\n")
edit(p, """        compatible:
          contains:
            const: mediatek,mt2712-mmc
    then:
      properties:
        clocks:
          minItems: 3
          items:
            - description: source clock
            - description: HCLK which used for host
            - description: independent source clock gate
            - description: bus clock used for internal register access (required for MSDC0/3).
""", """        compatible:
          contains:
            enum:
              - mediatek,mt2712-mmc
              - mediatek,mt6789-mmc
    then:
      properties:
        clocks:
          minItems: 3
          items:
            - description: source clock
            - description: HCLK which used for host
            - description: independent source clock gate
            - description: bus clock used for internal register access
                (required for MSDC0/3 of MT2712 and MSDC0 of MT6789).
""")
commit([p], "dt-bindings: mmc: mtk-sd: Add MT6789",
       "The MSDC controllers on the MT6789 SoC are compatible with the MT8183\n"
       "ones. Add a compatible for them with the MT8183 fallback.\n\n"
       "As on MT2712, MSDC0 has a separate bus clock for register access and\n"
       "MSDC1 doesn't: share MT2712's clock description with its optional\n"
       "fourth clock.")

# ---- keypad ----
p = B + "input/mediatek,mt6779-keypad.yaml"
edit(p, "              - mediatek,mt6572-keypad\n",
        "              - mediatek,mt6572-keypad\n              - mediatek,mt6789-keypad\n")
commit([p], "dt-bindings: input: mediatek,mt6779-keypad: Add MT6789",
       "The keypad controller on the MT6789 SoC is compatible with the MT6779\n"
       "one. Add a compatible for it with the MT6779 fallback.")
