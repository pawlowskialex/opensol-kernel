Subject: [PATCH 0/5] drm/mediatek: Let the display power domain turn off when blanked
To: Chun-Kuang Hu, Philipp Zabel (drm/mediatek, mtk-mutex); Matthias Brugger, AngeloGioacchino Del Regno (MediaTek SoC)
Cc: David Airlie, Simona Vetter; dri-devel, linux-mediatek, linux-arm-kernel, linux-kernel lists
(re-run scripts/get_maintainer.pl on the final patches before sending)
Base: v7.4-rc2 (rebase onto the subsystem's current -next before sending)
Depends on: nothing to build; tested on top of the MT6789 display series

On the Daylight DC-1 tablet (MT8781, an MT6789 variant) the display power
domain stayed on while the display was blanked. The causes are generic to
MediaTek DRM and not MT6789-specific (MT8195 has the same driverless DSC
node), so all five patches can be picked up on their own.

The COLOR, CCORR, AAL, GAMMA and DSI drivers and mtk-mutex never enabled
runtime PM, so genpd counted those devices as always active (patches
1-3). The DSI host also takes a reference of its own while it is powered
on and for every transfer, since a panel driver can send commands at any
time (patch 2). DITHER, DSC, OD, POSTMASK and UFOE have no driver of
their own: mtk_ddp_comp_init() mapped their registers for the DRM device
and set the driver data of devices nothing was bound to. Their unbound
nodes still reference the display power domain, so the power
controller's sync_state() never ran and genpd kept every domain that was
on at boot powered. Patch 4 gives them a small component driver that
owns their devices like the drivers of the other components do.

Patch 5 is a small unrelated cleanup found on the same board: without
"mboxes" in the mmsys node, every CRTC made the mailbox core log an error
before the driver's intended fallback to CPU register writes.

Patches:
  1. drm/mediatek: Enable runtime PM in the COLOR, CCORR, AAL and GAMMA blocks
  2. drm/mediatek: dsi: Hold a runtime PM reference while the host is used
  3. soc: mediatek: mtk-mutex: Enable runtime PM
  4. drm/mediatek: Add a driver for the components without one
  5. drm/mediatek: Don't ask for a CMDQ channel without a mailbox

Testing: checkpatch --strict and W=1 (drm/mediatek, mtk-mutex) clean. On
the DC-1 the DISP domain is off when blanked and comes back with a correct
image; 1 + 5 DPMS cycles clean, no IOMMU faults or DSI errors; blanked
power 0.40 -> 0.37 W. Patch 5: the mailbox error is gone, three more
blank/unblank cycles clean. Not tested on a mainline MT8173/MT8186/MT8195
board.
[ALEX] Re-test patches 2 and 4 (2026-11-24 rework) on the DC-1.

Open questions for reviewers: patch 4 puts one small driver behind five
component types, in mtk_ddp_comp.c next to their DDP ops. Would you
rather have a driver file per type, like AAL or CCORR?

Tool use: this series was written with an AI coding assistant
(Anthropic's Claude, in Claude Code). It wrote most of the code and the
changelogs, from the vendor kernel and boot-firmware state (GPL sources
and register dumps), the community port where credited, and
measurements on the device; it also ran the builds, checkpatch,
dt_binding_check/dtbs_check and the on-device tests listed above.
[ALEX] I have reviewed every patch, understand it, and tested it as
described; I take responsibility for it.
