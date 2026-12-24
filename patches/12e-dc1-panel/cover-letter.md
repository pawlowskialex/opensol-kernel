Subject: [PATCH 0/2] drm/panel: novatek-nt36523: Add the Daylight DC-1 panel
To: Neil Armstrong, Jessica Zhang (drm/panel); Jianhua Lu (nt36523); Rob Herring, Krzysztof Kozlowski, Conor Dooley (DT)
Cc: Maarten Lankhorst, Maxime Ripard, Thomas Zimmermann, David Airlie, Simona Vetter; dri-devel, devicetree, linux-kernel lists
(re-run scripts/get_maintainer.pl on the final patches before sending)
Base: v7.4-rc2 (rebase onto the subsystem's current -next before sending)
Depends on: nothing to build; at runtime, DSC support in the MediaTek DSI host (MT6789 drm/mediatek series)

The Daylight DC-1 tablet (MT8781, an MT6789 variant) has a 1200x1600
Sharp panel with a Novatek NT36523N on a single four-lane DSI link. It
runs in sync pulse video mode and takes a DSC 1.2 stream (8 bpc, 8 bpp,
two 600x20 slices) at 672 Mbps per lane. The production panels keep DSC
enabled in their MTP and are not sent a PPS, so the host has to compress
with exactly the panel's parameters. The panel describes only the DSC
inputs (version, bit depths, picture and slice geometry, block
prediction); the DSI host completes them with the DSC helpers, and the
result is the panel's rate control configuration.

Two modes share the line rate of the native 120 Hz timing: 120 Hz, and
the preferred 60 Hz (the factory default) with the vertical total doubled
through the front porch. Unlike the other panels in this driver it has
external AVDD/AVEE supplies (a TPS65132 on the DC-1) and its own power-on
sequence, so patch 2 adds optional per-panel AVDD/AVEE supplies, a reset
hook and DSC and HS-rate fields. The existing panels keep their
behaviour, except that a failed initialisation now asserts reset before
the supplies go off, as unprepare does.

Patches:
  1. dt-bindings: display: panel: novatek,nt36523: Add Daylight DC-1 panel
  2. drm/panel: novatek-nt36523: Add the Daylight DC-1 Sharp panel

Testing: on the DC-1 with the MT6789 display stack, the panel initialises
from cold, decodes the host's DSC stream at 60 and 120 Hz, blanks and
unblanks; TE GPIO 236-237 edges per 2 s; 46/46 boots with a live panel.

Credit: the mode timings, initialisation sequence and DSC parameters were
recovered from the vendor's panel module by the dc-1-pmos community
(github.com/denysvitali/dc-1-linux-kernel); stated in patch 2.

Tool use: this series was written with an AI coding assistant
(Anthropic's Claude, in Claude Code). It wrote most of the code and the
changelogs, from the vendor kernel and boot-firmware state (GPL sources
and register dumps), the community port where credited, and
measurements on the device; it also ran the builds, checkpatch,
dt_binding_check/dtbs_check and the on-device tests listed above.
[ALEX] I have reviewed every patch, understand it, and tested it as
described; I take responsibility for it.
