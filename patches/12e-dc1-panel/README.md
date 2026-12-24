# Daylight DC-1 panel (12e)

To: drm/panel (Neil Armstrong, Jessica Zhang), DT, dri-devel.

1. dt-bindings: display: panel: novatek,nt36523: Add Daylight DC-1 panel
2. drm/panel: novatek-nt36523: Add the Daylight DC-1 Sharp panel

Production NT36523N panel: DSC 1.2 8 bpc/8 bpp, "60 and 120 Hz" (the modes'
clock is the measured line rate since 2026-11-20: 257 707 kHz, i.e.
59.18/118.37 Hz; `docs/display.md` "Mode clock"), 672 Mbps per lane, extra
AVDD/AVEE supplies. Timings, init table and DSC parameters were
recovered from the vendor module by the dc-1-pmos community: credit
them in the commit message (no permission needed: `docs/upstream-plan.md`
"DCO"). Needs 12d's DSC support at
runtime (the panel gets no PPS, so host and panel must agree).

**2026-11-24 (review):** the panel's `drm_dsc_config` holds only the inputs
(DSC 1.2, 8 bpc, 8 bpp, block prediction, 1200x1600, 2 slices of 600x20);
the DSI host completes it at attach (12d "dsi: Support DSC-compressed video
streams"). The completed values, the DSC registers and the 20 PPS words are
identical to the old hardcoded ones (checked with a userspace harness built
from drm_dsc_helper.c and the driver code). A failed init now asserts reset
for every panel of the driver before the supplies go off (as unprepare).
