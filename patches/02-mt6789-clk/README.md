# MT6789 clock controllers: v3 of Arseniy Velikanov's series

v2 was posted 2025-07-18 (linux-mediatek) and then went quiet. This v3 keeps
Arseniy as the author with his original Signed-off-by, and adds
Co-developed-by/Signed-off-by for the v3 changes. **Not sent.** Cc Arseniy
when sending (credit only). Regenerate with `patches/make-clk-v3.py` followed by the
`topckgen` renumbering below.

Changes since v2:
- **Bindings (Rob Herring's v2 review):** drop the SoC-specific
  `mediatek,mt6789-{clock,sys-clock}.yaml`. Add the compatibles to the generic
  `mediatek,{apmixedsys,topckgen,infracfg}.yaml` and `mediatek,syscon.yaml`,
  the same layout as the merged MT6735 support.
- **Header ID fix (would break any MT6789 board):**
  - v2 removed 39 `FACTOR(…,1,1)` `*_ck` clocks from the driver but kept
    their IDs, so `topckgen` IDs reached 168 while only 130 clocks register.
  - `mtk_clk_simple_probe()` sizes the onecell table by count, so IDs ≥ 130
    were "invalid index". On the DC-1 that is `ufs_sel` (134), meaning no UFS
    and no root.
  - Fix: drop the dead IDs and renumber `topckgen` densely (0–129).
    `scripts/tools/clkids.py check` now passes for every block.
- **Scope:** drop the audio (AFE) and display (mmsys) clocks, which come with
  those series. **Consequence for DTs:** the DISP power domain, and the
  IPE/ISP/VENC/VDEC/CAM domains nested under it, reference mmsys clocks, so
  they also move to the display series. Otherwise the whole SCPSYS power
  controller defers and UFS never probes.
- **Rebase:** `mtk_clk_register_plls()` now takes a `struct device *`.
- **apmixedsys bug:** `remove()` read drvdata that `probe()` never set. Now it
  is set, and the provider is deleted on remove.

- **I2C wrapper clocks were orphans (found 2026-11-15, deep-sleep work):**
  - v2 gives every `imp_iic_wrap` gate the parent `"top_i2c"`, which no
    driver registers, so nothing held `i2c_sel` or its PLL. Under
    `clk_ignore_unused` that went unnoticed; on the DC-1, once USB released
    UNIVPLL (`i2c_sel`'s source, univpll_d5_d4), the next I2C clock enable
    faulted in the wrapper's CG register (SError).
  - Fix: parent them on the infracfg_ao I2C gate `ifrao_i2c_pseudo`
    (→ `i2c_sel`), as MediaTek's driver does (`i2c_pseudo_ck` = factor of
    that gate). Tested on opensol68: no orphans, `i2c_sel` gated while I2C
    is idle, all I2C devices work after unbinding USB. Mention it in the
    cover letter (cc Arseniy).
- **GPU clock path (M2, found when bringing up GPU DVFS):**
  - `mfgcfg_bg3d` gets `CLK_SET_RATE_PARENT`, otherwise devfreq scales the
    voltage but never the GPU clock.
  - `mfg_pll_sel` gets the MFG mux notifier, as on MT8186/MT8188.
  - `mfg_ref_sel` no longer forwards rate requests. Its parents are MAINPLL
    dividers, and as parent 0 of `mfg_pll_sel` it wins rate ties against
    MFGPLL: 390 MHz equals MAINPLL/6 at 2340 MHz, so the first GPU OPP change
    would have retuned MAINPLL.
  - These need `clk: mediatek: mux: Keep the parent chosen during a rate
    change` (series 13, patch 1).
  - Verified on hardware: the GPU runs at 390–1100 MHz and MAINPLL stays at
    2184 MHz. See `patches/13-mt6789-gpu/README.md`.

Hardware: booted on a Daylight DC-1 on 2026-11-12 (v7.4-rc2 + this series +
community pinctrl/pmdomain). All 15 controllers bind, and UFS root, MSDC,
Wi-Fi/BT, and keys work. Logs: `reports/2026-11-12/m1-stage1.md`.

**Bug, fixed 2026-11-18 (`make-clk-v3.py`, in opensol83; found while
porting the tables to U-Boot):** `infra_ao_idx_map` puts two of the three UFS resets one bank too
high. The stock devicetree's `ti,syscon-reset` table for infracfg_ao
(`device-data/factory/vendor_boot_a-base.dts`, UFS node `resets = <1 2 3>`)
says HCI 0x130 bit 15, **UniPro 0x140 bit 7, crypto 0x150 bit 21**; ours
says UniPro `3 * 32 + 7` (0x150 bit 7, some other block's reset) and crypto
`4 * 32 + 21`, past the 4-entry `infra_ao_rst_ofs` (in the opensol82 build
`rst_bank_ofs[4]` reads `infra_ao_idx_map[0]` = 0, so the "crypto" reset
writes `BIT(21)` to `infracfg_ao + 0x000/0x004`). Linux's ufs-mediatek
pulses all three on every HCE enable, i.e. every boot. Fix:
`[MT6789_INFRA_RST2_UNIPRO_SWRST] = 2 * RST_NR_PER_BANK + 7` and
`[MT6789_INFRA_RST3_UFS_CRYPTO_SWRST] = 3 * RST_NR_PER_BANK + 21` (the
offset table stays as it is). Regenerated from its generator; the
only diff to the previous branch is these two lines. Mention it when
sending.

**Critical bus and firmware muxes (2026-11-18, opensol102):** the gate-less
muxes `axi_sel`, `bus_aximem_sel`, `spm_sel`, `sspm_sel`, `mcupm_sel` and
`dvfsrc_sel` are now `CLK_IS_CRITICAL | CLK_SET_RATE_PARENT`, as MT8186/MT8188
mark theirs. They have no gate in this driver (the hardware has PDN bits;
the vendor-derived U-Boot table uses them for axi/spm), so Linux could never
close them; the flag keeps their parents prepared and documents the
ownership. Needs a new helper, `MUX_CLR_SET_UPD_FLAGS()` in `clk-mux.h`
(patch 1, ours; `MUX_CLR_SET_UPD()` is now defined with it). No functional
change on the DC-1 (MAINPLL is held by `axi_sel` anyway); test boot and
s2idle unchanged (deepest SPM level). Not marked: `dxcc_sel`, `spmi_mst_sel`
(MT8186 doesn't either), `scp_sel` (gated, and the SCP doesn't run under
opensol). U-Boot's generator (`uboot/gen-clk-mt6789.py`) knows the new macro;
its output is identical.

Patches now: 1. clk: mediatek: mux: Add MUX_CLR_SET_UPD_FLAGS() (ours),
2. bindings, 3. driver (both Arseniy, with our Co-developed-by).

Open: the MCUSYS clock driver (CPU muxes at 0xc530000) has not yet been
booted on a DC-1. The community never enabled it.
