# MT6789 MIPI D-PHY transmitter (12c)

To: phy (Vinod Koul), MediaTek, DT.

1. dt-bindings: phy: mediatek,dsi-phy: Add MT6789
2. phy: mediatek: mipi-dsi: Add MT6789 support

MT8183's register layout; only the bandgap low-pass filter stays off, as the
boot firmware leaves it. The PLL word for 672 Mbps matches LK's bit for bit.
Independent of the other display series.
