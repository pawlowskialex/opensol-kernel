# MT6789 mmsys routing and display mutex (12b)

To: soc/mediatek (Matthias Brugger, AngeloGioacchino Del Regno), DT.

1. soc: mediatek: mmsys: Add MT6789 support (clock driver instance)
2. dt-bindings: soc: mediatek: mutex: Add MT6789
3. soc: mediatek: mmsys: Add MT6789 display routing (MT8186 layout + DSC)
4. soc: mediatek: mutex: Allow output engines in the MOD register (generic)
5. soc: mediatek: mutex: Add MT6789 support

**2026-11-24 (review):** patch 3's OVL0 route mask is `GENMASK(1, 0)`, OVL0's
own bits of OVL_CON (it was `GENMASK(3, 0)`, which also cleared OVL0_2L's
cascade into the OVL0 background). LK's cascade (OVL_CON 0x9) is now left
alone until the DISP domain powers off; OVL0 stops using it because the OVL
driver clears OVL0's BGCLR_SEL_IN when it takes over the boot scanout
(12d, "ovl: Stop a scanout left by the boot loader on MT6789"). Untested on
hardware at the time of writing.

Needs 12a for the `mediatek,mt6789-mmsys` binding. Patch 4 is a generic
change (per-SoC flag); LK and the community both put DSI0 in mutex MOD,
unproven whether the hardware needs it.
