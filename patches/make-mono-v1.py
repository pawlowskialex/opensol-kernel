#!/usr/bin/env python3
"""Build series 28 (grey conversion for the monochrome DC-1 panel) on top of
series 26.

Run inside a clean kernel worktree at opensol/26-mt6789-vrr (cwd).
Produces:

  1. drm/connector: Let panels report that they are monochrome
  2. drm/panel: novatek-nt36523: Mark the DC-1 panel as monochrome
  3. drm/mediatek: Convert to grey for monochrome panels
"""
import subprocess
import sys

ME = "Alex Pawlowski <pawlowski.alx@gmail.com>"
M = "drivers/gpu/drm/mediatek/"


def run(*a):
    subprocess.run(a, check=True)


def edit(path, old, new, count=1):
    s = open(path).read()
    if s.count(old) != count:
        sys.exit(f"{path}: anchor found {s.count(old)}x (want {count}):\n{old}")
    open(path, "w").write(s.replace(old, new))


def commit(subject, body):
    msg = f"{subject}\n\n{body}\n\nSigned-off-by: {ME}\n"
    run("git", "add", "-A")
    run("git", "-c", "user.name=Alex Pawlowski", "-c", "user.email=pawlowski.alx@gmail.com",
        "commit", "-q", "-m", msg)
    print("committed:", subject)


# ------------------------------------------------------------ 1: display_info.monochrome
edit("include/drm/drm_connector.h", """	/**
	 * @non_desktop: Non desktop display (HMD).
	 */
	bool non_desktop;
""", """	/**
	 * @non_desktop: Non desktop display (HMD).
	 */
	bool non_desktop;

	/**
	 * @monochrome: The panel takes RGB data but has no colour filters: the
	 * R, G and B values of a pixel drive three grey subpixels next to each
	 * other. The display driver must send the same value for all three,
	 * or coloured areas show as stripes. Set by panel drivers.
	 */
	bool monochrome;
""")
edit("drivers/gpu/drm/drm_edid.c", """	info->non_desktop = 0;
	memset(&info->monitor_range""", """	info->non_desktop = 0;
	info->monochrome = false;
	memset(&info->monitor_range""")
commit("drm/connector: Let panels report that they are monochrome",
       """There are LCD panels that are built and driven like a colour panel, with
three subpixels for each pixel and RGB data on the link, but have no
colour filters. Such a panel shows grey as intended, but a saturated
colour only lights one or two of the three subpixels and appears as fine
stripes.

The picture has to be converted to grey before it is sent. The display
driver can usually do that with its colour matrix, but it can't know that
it has to: only the panel driver knows what the panel is.

Add a flag to struct drm_display_info for that.""")

# ------------------------------------------------------------ 2: the DC-1 panel
P = "drivers/gpu/drm/panel/panel-novatek-nt36523.c"
edit(P, """	bool has_dcs_backlight;
	bool has_avdd_avee;
};
""", """	bool has_dcs_backlight;
	bool has_avdd_avee;
	bool monochrome;
};
""")
edit(P, """	connector->display_info.bpc = pinfo->desc->bpc;
""", """	connector->display_info.bpc = pinfo->desc->bpc;
	if (pinfo->desc->monochrome) {
		connector->display_info.monochrome = true;
		connector->display_info.subpixel_order = SubPixelNone;
	}
""")
edit(P, """	.init_sequence = dc1_sharp_init_sequence,
	.reset = dc1_sharp_reset,
	.has_avdd_avee = true,
""", """	.init_sequence = dc1_sharp_init_sequence,
	.reset = dc1_sharp_reset,
	.has_avdd_avee = true,
	.monochrome = true,
""")
commit("drm/panel: novatek-nt36523: Mark the DC-1 panel as monochrome",
       """The reflective Sharp panel of the Daylight DC-1 has three subpixels for
each pixel but no colour filters. A red area only lights every third
subpixel column and shows as stripes.

Report the panel as monochrome, so that the display driver converts the
picture to grey. Also report that there is no subpixel order: text
rendering that relies on it only makes the edges uneven.""")

# ------------------------------------------------------------ 3: drm/mediatek
C = M + "mtk_crtc.c"
edit(C, """	struct drm_crtc			base;
	bool				enabled;

	bool				pending_needs_vblank;
""", """	struct drm_crtc			base;
	bool				enabled;
	bool				monochrome;

	bool				pending_needs_vblank;
""")
edit(C, """	vrefresh = drm_mode_vrefresh(&crtc->state->adjusted_mode);

	drm_for_each_encoder(encoder, crtc->dev) {
""", """	vrefresh = drm_mode_vrefresh(&crtc->state->adjusted_mode);
	mtk_crtc->monochrome = false;

	drm_for_each_encoder(encoder, crtc->dev) {
""")
edit(C, """				bpc = connector->display_info.bpc;
		}
""", """				bpc = connector->display_info.bpc;
			if (connector->display_info.monochrome)
				mtk_crtc->monochrome = true;
		}
""")
edit(C, """		mtk_ddp_comp_config(comp, width, height, vrefresh, bpc, NULL);
		mtk_ddp_comp_start(comp);
""", """		mtk_ddp_comp_config(comp, width, height, vrefresh, bpc, NULL);
		if (mtk_crtc->monochrome)
			mtk_ddp_ctm_set(comp, crtc->state, true);
		mtk_ddp_comp_start(comp);
""")
edit(C, """			mtk_ddp_ctm_set(mtk_crtc->ddp_comp[i], crtc->state);
""", """			mtk_ddp_ctm_set(mtk_crtc->ddp_comp[i], crtc->state,
					mtk_crtc->monochrome);
""")
H = M + "mtk_ddp_comp.h"
edit(H, """	void (*ctm_set)(struct device *dev,
			struct drm_crtc_state *state);
""", """	void (*ctm_set)(struct device *dev,
			struct drm_crtc_state *state, bool monochrome);
""")
edit(H, """static inline void mtk_ddp_ctm_set(struct mtk_ddp_comp *comp,
				   struct drm_crtc_state *state)
{
	if (comp->funcs && comp->funcs->ctm_set)
		comp->funcs->ctm_set(comp->dev, state);
""", """static inline void mtk_ddp_ctm_set(struct mtk_ddp_comp *comp,
				   struct drm_crtc_state *state,
				   bool monochrome)
{
	if (comp->funcs && comp->funcs->ctm_set)
		comp->funcs->ctm_set(comp->dev, state, monochrome);
""")
edit(M + "mtk_disp_drv.h", """void mtk_ccorr_ctm_set(struct device *dev, struct drm_crtc_state *state);
""", """void mtk_ccorr_ctm_set(struct device *dev, struct drm_crtc_state *state,
		       bool monochrome);
""")
R = M + "mtk_disp_ccorr.c"
edit(R, """void mtk_ccorr_ctm_set(struct device *dev, struct drm_crtc_state *state)
{
	struct mtk_disp_ccorr *ccorr = dev_get_drvdata(dev);
	struct drm_property_blob *blob = state->ctm;
	struct drm_color_ctm *ctm;
	const u64 *input;
""", """/* Make each output channel the BT.709 luma of what the matrix gave before. */
static void mtk_ccorr_to_grey(u16 *coeffs)
{
	/* in 1/2048 */
	static const int luma[] = { 435, 1465, 148 };
	int i;

	for (i = 0; i < 3; i++) {
		int sum = luma[0] * (s16)coeffs[i] +
			  luma[1] * (s16)coeffs[3 + i] +
			  luma[2] * (s16)coeffs[6 + i];

		coeffs[i] = DIV_ROUND_CLOSEST(sum, 2048);
		coeffs[3 + i] = coeffs[i];
		coeffs[6 + i] = coeffs[i];
	}
}

void mtk_ccorr_ctm_set(struct device *dev, struct drm_crtc_state *state,
		       bool monochrome)
{
	struct mtk_disp_ccorr *ccorr = dev_get_drvdata(dev);
	struct drm_property_blob *blob = state->ctm;
	struct drm_color_ctm *ctm;
	const u64 *input;
""")
edit(R, """	if (!blob)
		return;

	ctm = (struct drm_color_ctm *)blob->data;
	input = ctm->matrix;

	for (i = 0; i < ARRAY_SIZE(coeffs); i++)
		coeffs[i] = drm_color_ctm_s31_32_to_qm_n(input[i], 2, matrix_bits);
""", """	if (blob) {
		ctm = (struct drm_color_ctm *)blob->data;
		input = ctm->matrix;

		for (i = 0; i < ARRAY_SIZE(coeffs); i++)
			coeffs[i] = drm_color_ctm_s31_32_to_qm_n(input[i], 2,
								 matrix_bits);
	} else if (monochrome) {
		coeffs[0] = BIT(matrix_bits);
		coeffs[4] = BIT(matrix_bits);
		coeffs[8] = BIT(matrix_bits);
	} else {
		return;
	}

	if (monochrome)
		mtk_ccorr_to_grey(coeffs);
""")
commit("drm/mediatek: Convert to grey for monochrome panels",
       """A panel without colour filters needs the same value for R, G and B, or
coloured areas show as stripes. Program the colour matrix (CCORR) to put
the BT.709 luma on all three channels when the panel is reported as
monochrome. If userspace sets a CTM, it is applied first and the result is
converted.

CCORR loses its registers with the power domain, so write the matrix
whenever the CRTC is enabled, not only when userspace changes it. Nothing
changes for other panels.

On the Daylight DC-1, whose reflective panel is of this kind, red areas
were striped before and are an even grey now.""")
