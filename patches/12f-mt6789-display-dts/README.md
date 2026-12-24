# MT6789 / DC-1 display device tree (12f)

To: MediaTek SoC tree. Applies on 05 + the other M2 DT commits.

1. mt6789: Add display power domain, mmsys and DSI
2. mt8781-daylight-dc1: Describe the display panel (rotation, size, TPS65132,
   white front light as backlight, framebuffer → panel)
3. mt8781-daylight-dc1: Keep the boot display powered (framebuffer holds DISP
   + clocks)
4. mt6789: Add the display pipeline
5. mt8781-daylight-dc1: Enable the display
6. mt8781-daylight-dc1: Keep the boot splash mapped (`iommu-addresses`)

Needs every display binding (12a–12e) and series 11 (SMI/IOMMU nodes).
