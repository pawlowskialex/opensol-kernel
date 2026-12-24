Subject: [PATCH v3 0/3] clk: mediatek: Add MT6789 clock controllers
To: Michael Turquette, Stephen Boyd (clk); Rob Herring, Krzysztof Kozlowski, Conor Dooley (DT); Matthias Brugger, AngeloGioacchino Del Regno (MediaTek)
Cc: Arseniy Velikanov; Philipp Zabel (reset header); linux-clk, devicetree, linux-mediatek, linux-arm-kernel, linux-kernel lists
(re-run scripts/get_maintainer.pl on the final patches before sending)
Base: v7.4-rc2 (rebase onto the subsystem's current -next before sending)
Depends on: nothing

This is v3 of Arseniy Velikanov's MT6789 clock series. v2 was posted to
linux-mediatek on 2025-07-18 and got no further. Arseniy stays the author
of the binding and driver patches with his original Signed-off-by; the v3
changes are mine. The series is needed to boot the Daylight DC-1 tablet
(MT8781, an MT6789 variant), on which it has been tested.

It adds apmixedsys, topckgen, infracfg-ao, mcusys, the I2C wrappers,
camsys, imgsys/ipesys, mdpsys, mfgcfg, vdecsys and vencsys. The audio and
mmsys clocks are left out; they come with the AFE and display series.

Changes since v2:
- bindings: per Rob Herring's v2 review, drop the SoC-specific schemas and
  add the compatibles to the generic apmixedsys/topckgen/infracfg/syscon
  schemas, as for MT6735
- topckgen IDs renumbered densely (0-129): v2 removed 39 FACTOR clocks but
  kept their IDs, so IDs >= 130 (ufs_sel = 134) were invalid indices for
  mtk_clk_simple_probe() and UFS could not probe
- the imp_iic_wrap gates are parented on the infracfg_ao I2C gate (as in
  MediaTek's driver) instead of the unregistered "top_i2c", which left
  i2c_sel and its PLL unheld; once UNIVPLL was released, the next I2C clock
  enable faulted in the wrapper's CG register
- infracfg_ao reset map: the UniPro and crypto UFS resets were one bank too
  high (UniPro is 0x140 bit 7 and crypto 0x150 bit 21, per the stock DT)
- GPU path: mfgcfg_bg3d gets CLK_SET_RATE_PARENT, mfg_pll_sel the MFG mux
  notifier (as on MT8186/MT8188), and mfg_ref_sel no longer forwards rate
  requests (it would retune MAINPLL for a 390 MHz GPU OPP)
- the gate-less bus and firmware muxes (axi, bus_aximem, spm, sspm, mcupm,
  dvfsrc) are CLK_IS_CRITICAL, as on MT8186/MT8188, using a new
  MUX_CLR_SET_UPD_FLAGS() helper (patch 1)
- apmixedsys remove() read drvdata that probe() never set; fixed
- rebased: mtk_clk_register_plls() takes a struct device *

The GPU clock changes rely on "clk: mediatek: mux: Keep the parent chosen
during a rate change", sent with the MT6789 GPU series.

Patches:
  1. clk: mediatek: mux: Add MUX_CLR_SET_UPD_FLAGS()
  2. dt-bindings: clock: mediatek: Describe MT6789 clock controllers
  3. clk: mediatek: Add MT6789 clock controllers

Testing: W=1, checkpatch --strict and dt_binding_check clean;
scripts/tools/clkids.py check (dense IDs) passes for every block. On the
DC-1 all 15 controllers bind and UFS root, MSDC, Wi-Fi/BT and keys work;
no orphan clocks, i2c_sel is gated while I2C is idle and all I2C devices
keep working after USB is unbound; the GPU runs at 390-1100 MHz with
MAINPLL staying at 2184 MHz. The reset-map and critical-mux changes were
test-booted (UFS fine, s2idle still reaches the deepest SPM level). The
MCUSYS clock controller has not been booted on a DC-1 yet.

Credit: patches 2 and 3 are Arseniy Velikanov's v2 code (his authorship
and Signed-off-by kept); the AI assistance described below applies to
patch 1 and to the v3 changes listed above. An MT6789 clock series also
exists in the Advan X1 port (github.com/sysretq0/advan-x1-port); [ALEX]
check that it has not been posted before sending, to avoid two competing
series.

Tool use: this series was written with an AI coding assistant
(Anthropic's Claude, in Claude Code). It wrote most of the code and the
changelogs, from the vendor kernel and boot-firmware state (GPL sources
and register dumps), the community port where credited, and
measurements on the device; it also ran the builds, checkpatch,
dt_binding_check/dtbs_check and the on-device tests listed above.
[ALEX] I have reviewed every patch, understand it, and tested it as
described; I take responsibility for it.
