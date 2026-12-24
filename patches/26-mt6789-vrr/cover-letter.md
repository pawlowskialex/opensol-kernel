Subject: [PATCH 0/5] drm/mediatek: Variable refresh rate on the MT6789 DSI
To: Chun-Kuang Hu, Philipp Zabel (drm/mediatek); Neil Armstrong, Jessica Zhang (drm/panel); Jianhua Lu (nt36523); drm bridge maintainers (drm_bridge_connector, per get_maintainer.pl)
Cc: Matthias Brugger, AngeloGioacchino Del Regno; David Airlie, Simona Vetter; dri-devel, linux-mediatek, linux-arm-kernel, linux-kernel lists
(re-run scripts/get_maintainer.pl on the final patches before sending)
Base: v7.4-rc2 (rebase onto the subsystem's current -next before sending)
Depends on: the MT6789 display series (DSI host support, the DC-1 panel)

The DSI host of MT6789 can end the vertical front porch of a video mode
frame on request ("VFP early stop"; MediaTek's vendor kernel uses it for
its "Msync 2.0"). This series uses it to give the Daylight DC-1 tablet
(MT8781, an MT6789 variant) a variable refresh rate through the standard
KMS properties: "vrr_capable" on the connector, VRR_ENABLED on the CRTC.
The tablet has a reflective LCD that keeps its image between frames, and a
low refresh rate while reading is the point.

Patch 1 lets the bridge connector set "vrr_capable" from the range of
refresh rates the sink reports, for drivers that attach the property.
Patch 2 lets the panel driver report the range of the DC-1 panel. Patch 3
adds the early stop to the DSI host, with what was measured about the
hardware in its changelog. Patch 4 lets the OVL tell whether it is
between two frames. Patch 5 makes the CRTC start frames when there is
something to show.

The pipeline of MT6789 is written by the CPU while it is idle (no command
queue, no shadow registers), so a frame must not start while an update is
being written. The hardware does not tell how far a front porch is, and
the porch length cannot be changed for a porch in progress, which rules
out the vendor kernel's way of extending the porch before an update. What
it does tell is whether a requested frame start is still pending. From
that and the time of the driver's last request follows a time until which
the next frame cannot start by itself; the driver starts every frame
itself, repeats included, so that this always holds (patches 3 and 5 have
the details).

Patches:
  1. drm/bridge-connector: Set "vrr_capable" from the monitor range
  2. drm/panel: novatek-nt36523: Report the refresh rate range of the DC-1 panel
  3. drm/mediatek: dsi: Add VFP early stop for a variable refresh rate
  4. drm/mediatek: ovl: Tell whether the OVL waits for the next frame
  5. drm/mediatek: crtc: Support a variable refresh rate

Testing: W=1 and checkpatch --strict clean. On the DC-1, with a KMS test
client that flips at a programmed rate and counts the panel's frames from
its TE signal: the panel shows one frame per flip at 60, 30, 15 and 8
flips per second and at random 5-60 ms spacing, 118.3 Hz (the mode's real
rate) at 120 flips per second, and 6.2 Hz without flips. A flip that finds the
pipeline idle has its timestamp 0.2 ms after the commit; with the fixed
rate it is 0.4-9 ms. With VRR_ENABLED off nothing changes.
With a static picture the tablet draws about 1.10 W in the 120 Hz mode,
0.89 W in the 60 Hz mode and 0.76 W with VRR (6 Hz when idle).
[fill in: compositor and suspend results]

Open questions for reviewers:
- Patch 1 sets "vrr_capable" in the bridge connector after get_modes(),
  from display_info.monitor_range, for every connector that has the
  property attached. For an EDID sink that is the EDID's range without
  further checks (amdgpu, for one, also wants the range to be wider than
  10 Hz). Is the bridge connector the right place, and should it check
  more?
- Is display_info.monitor_range the right place for a DSI panel's range?
  So far only EDID fills it.
- The lowest rate of the DC-1 panel is not a figure from a data sheet: it
  is what the DSI host's longest porch allows, and the panel showed no
  flicker there in short tests.
- After an update that is shown right from the commit,
  drm_atomic_helper_wait_for_vblanks() in the commit tail waits for the
  next frame start, up to the longest frame time. Would you prefer the
  driver to wait for the flip instead (drm_atomic_helper_wait_for_flip_done)?

Tool use: this series was written with an AI coding assistant
(Anthropic's Claude, in Claude Code). It wrote most of the code and the
changelogs, from the vendor kernel (GPL source) and measurements on the
device; it also ran the builds, checkpatch and the on-device tests listed
above.
[ALEX] I have reviewed every patch, understand it, and tested it as
described; I take responsibility for it.
