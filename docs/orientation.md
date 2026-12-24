# DC-1 display, touch, pen and accelerometer orientation

Measured on 2026-11-12 on kernel opensol15 (simpledrm era), with the owner
holding the tablet. Tools: `scripts/tools/orient-probe.py` (raw touch and
pen coordinates with the axis ranges, plus the accelerometer vector) and
`scripts/tools/input-capture.py`.

## Frames, measured

"Upright" means the owner's normal portrait grip.

| Thing | Native frame | Evidence |
|---|---|---|
| Panel scanout (LK's framebuffer) | **180° from the glass** | The boot console and the unrotated desktop appear upside down when the tablet is held upright |
| Touch (ILI2910, `ilitek_ts`) | **glass** | Finger on the top-left corner reads (0.07, 0.04) of the axis ranges (0..16384 each) |
| Pen (HID 2d1f:0199) | **glass** | Pen on the top-left corner reads (0.97, 0.97) **with** `touchscreen-inverted-x/y` set, so it is glass without them. Ranges 0..16008 × 0..21344 (160 × 213 mm) |
| Accelerometer (MC3416) | display frame via the mount matrix `0,-1,0; -1,0,0; 0,0,-1` | Upright gives device Y ≈ +0.6–0.8 g, and iio-sensor-proxy reports **bottom-up** |

## Which convention userspace expects

- **Accelerometer:** systemd's `60-sensor.hwdb` header says that when the
  LCD is mounted rotated in the casing, the mount matrix must follow the
  **display's** axes, so desktops flip the output when the device is held
  upright.
  - The community matrix does exactly that: it includes the panel's 180°.
    Keep it.
  - The kernel's `mount-matrix.txt` wording, "screen" axes, is ambiguous on
    this point. The hwdb note is the one userspace follows.
- **Touch and pen:** the kernel reports both in the glass frame, as
  measured. Whether userspace then needs a correction depends on whether the
  compositor maps them to the panel; see the next section.
  - dc-1-pmos forces both into the display (scanout) frame: a udev
    `LIBINPUT_CALIBRATION_MATRIX="-1 0 1 0 -1 1"` for `ilitek_ts`, and DT
    `touchscreen-inverted-x/y` for its pen driver. That's only right while
    the desktop shows the unrotated scanout.

## Why touch and pen were wrong in three of four orientations (simpledrm)

- **Symptom:** touch and pen were correct only in upside-down portrait.
  That's the unrotated scanout, transform 0.
- **The output isn't mapped.** Mutter maps absolute input devices to a
  monitor only through `src/backends/meta-input-mapper.c` (mutter 51.1),
  and every route fails for simpledrm:
  - **`output` setting:** compares vendor/product/serial with `g_strcmp0`.
    simpledrm has no EDID, so they are NULL (D-Bus shows "unknown"), and
    the setting can never match. An all-empty value is skipped. Setting
    `['unknown','unknown','unknown']` was tried on 2026-11-12 and did
    nothing, so it was reset.
  - **Size match:** input physical size within 5% of the monitor's.
    simpledrm reports a 96-dpi guess ("Unknown 21""), and the ILI2910
    reports no resolution.
  - **Built-in match and the touchscreen fallback:** both need a built-in
    monitor. simpledrm's connector type is "Unknown", so `is-builtin` is
    false.
- **What happens instead:** unmapped devices are scaled over the whole
  **logical** screen with no transform.
  - With the desktop upright (bridge transform 2), the logical frame is the
    **glass** frame, where touch and pen already report, so no correction is
    needed.
  - The dc-1-pmos 180° touch rule (and the DT pen inversion) are right only
    in transform 0.
- **Interim on the owner's tablet (2026-11-12):** the rule below overrides
  dc-1-pmos'. Touch and pen are then correct with the desktop upright
  portrait, and wrong in the other three orientations. Rotation lock in
  upright avoids that.

  `/etc/udev/rules.d/91-opensol-input.rules` (undo: delete it, then
  `udevadm control --reload` and replug or reboot):

  ```
  ACTION=="add|change", SUBSYSTEM=="input", ATTRS{name}=="ilitek_ts", ENV{LIBINPUT_CALIBRATION_MATRIX}="1 0 0 0 1 0"
  ACTION=="add|change", SUBSYSTEM=="input", ATTRS{name}=="hid-over-i2c 2D1F:0199 Stylus", ENV{LIBINPUT_CALIBRATION_MATRIX}="-1 0 1 0 -1 1"
  ```

  The pen line only cancels the DT's `touchscreen-inverted-x/y` in
  opensol15/16. Those properties are gone from the DT as of m2-integration
  077fd62f9. **Before booting a kernel built from that or later, delete the
  pen line from the rule,** or the pen will be inverted again.
  - **Done 2026-11-12** (display session, before staging opensol17): the
    rule now holds only the `ilitek_ts` line.
- **Owner check, 2026-11-12 on opensol16 with this rule:** finger and pen
  land correctly in upright portrait.
- **Proper fix: the display series (12).** A real DSI connector is built in,
  so mutter maps touch and pen itself and applies every rotation to them.

## Upside-down boot console

- Nothing tells DRM that the panel is mounted upside down. simpledrm has no
  DT property for it; efidrm and corebootdrm take it from firmware.
- **The boot image header command line doesn't work.** On 2026-11-12,
  opensol16 was booted with
  `video=Unknown-1:panel_orientation=upside_down` in the boot.img v4 header
  command line. The boot text was upside down.
  - **Correction (2026-11-12, display session):** LK does not drop the
    header command line; it **loses its first 20 bytes**. opensol16's
    `/proc/cmdline` contains `... root=/dev/ram l_orientation=upside_down
    bootopt=...`: the `video=Unknown-1:pane` prefix (exactly 20 bytes) is
    gone. A header command line padded with 20 throwaway bytes might
    survive; untested. Not needed once the DT route below works.
- **The DT way, which works with mainline simpledrm today:** give the
  `simple-framebuffer` node `panel = <&panel>`. simpledrm then reads
  `width-mm`, `height-mm` and `rotation` from that node
  (`drm_of_get_panel_orientation`). That fixes the orientation and the
  21-inch size guess.
  - It needs the real panel node: NT36523 under the DSI host, using mainline
    `novatek,nt36523.yaml`. So it lands with the display series, or earlier
    if the panel node is described first.
  - Panel area: 10.5" 3:4 is about 160 × 213 mm, which also matches the
    pen's 160 × 213 mm and lets mutter's size match map the pen.
- **Kernel command-line fallback:** if this is ever needed before then, the
  dtbswap stub would have to append to `/chosen/bootargs`.
- **Proper fix, with the display series (12):** the DSI panel gets
  `rotation = <180>` and the connector becomes built-in DSI with a real
  physical size. Mutter then maps touch and pen itself.
- **Re-check the accelerometer then.** Once DRM advertises the panel
  orientation, verify that mutter doesn't count the 180° twice: once from
  the panel property and once from the display-frame mount matrix. The
  community never had a panel orientation property, so this combination is
  untested.
- **Userspace that compensates today and must be revisited when that lands:**
  - the dc-1-pmos `dc1-orientation` bridge, which maps sensor orientation
    straight to mutter transforms and defaults to transform 2;
  - its `ilitek_ts` calibration rule;
  - the gsettings mappings above.

## Other facts

- **Ranges:** touch 0..16384 on both axes, 10 contacts. Pen 0..16008 ×
  0..21344, with pressure, hover distance, tilt X/Y and eraser.
- **Accelerometer:** at rest flat, Z ≈ −16400 raw (1 g) and device Z +1 g.

## With the panel described (opensol17, 2026-11-12)

opensol17's DT gives the panel `rotation = <180>`, `width-mm = <160>`,
`height-mm = <213>`, and points `simple-framebuffer` at it. Measured with the
owner:

- **Size:** mutter names the output "Unknown 10"" instead of the 21" guess.
- **Panel orientation:** mutter applies it. With the `dc1-orientation` bridge
  still forcing logical transform 2, the desktop came up **upside down**
  (2 + the panel's 180°). With the bridge stopped and logical transform 0, the
  desktop is **upright**. The bridge (and its "bottom-up = transform 2"
  default) is wrong for any kernel that describes the panel.
- **Boot console stayed upside down:** `CONFIG_FRAMEBUFFER_CONSOLE_ROTATION`
  is off, so fbcon ignores the rotation hint simpledrm provides. Enabled for
  the next kernel.
- **Touch** (unmapped, ILI2910 reports no size, identity rule): correct.
- **Pen: flipped.** Its 160 × 213 mm now matches the output's size, so
  mutter maps it to the panel and applies the panel's 180° to it. Restoring
  the 180° pen calibration (`-1 0 1 0 -1 1`) in
  `/etc/udev/rules.d/91-opensol-input.rules` fixed it (owner check).

**Conclusion (reverses the 077fd62f9 decision):** an absolute input device
that mutter maps to the panel gets the panel's whole transform, so it must
report in the **panel's scanout frame**, not the glass frame. That is also the
mainline convention (touch coordinates follow the panel's native orientation;
the DRM panel-orientation property rotates everything together). So the DT
must invert **both** pen and touch (`touchscreen-inverted-x/y`).

- The pen is mapped by size already, so its DT inversion is right now.
- Touch stays unmapped until the DSI connector (built-in) exists. Until then
  the inverted touch needs a cancelling `-1 0 1 0 -1 1` udev rule.
- Device state after this test (opensol17, until reboot): `dc1-orientation`
  user unit stopped; mutter at logical transform 0 (temporary config);
  `91-opensol-input.rules` = touch identity + pen 180°. Slot a's kernel is not
  affected by the bridge being stopped (it restarts at boot).
- The accelerometer double-rotation question is still open: mutter only
  auto-rotates a built-in output, which simpledrm is not.

### Device state for opensol18 (set 2026-11-12)

- `/etc/udev/rules.d/91-opensol-input.rules`: only `ilitek_ts` →
  `-1 0 1 0 -1 1` (cancels the opensol18 DT touch inversion while touch is
  unmapped under simpledrm; identical to dc-1-pmos' own rule, so slot a is
  unaffected). No pen line: the DT inverts the pen and mutter maps it.
  **Delete the file once the DSI connector exists.**
- `/etc/systemd/user/dc1-orientation.service.d/50-opensol.conf`:
  `ConditionKernelVersion=!*opensol*` — the bridge is skipped on opensol
  kernels only. Undo: delete the drop-in (then `systemctl --user
  daemon-reload`).
- No `~/.config/monitors.xml`, so mutter starts at logical transform 0.

### opensol18 result (2026-11-12)

DT inverts touch and pen; `CONFIG_FRAMEBUFFER_CONSOLE_ROTATION=y`; device
state as above. Owner check: boot console upright, desktop upright, finger and
pen correct in upright portrait. This is the intended end state for the
kernel side; only the interim touch udev rule remains, until the DSI
connector makes mutter map touch itself.

### Before opensol20 (DSI takeover, 2026-11-12)

Deleted `/etc/udev/rules.d/91-opensol-input.rules`: with a built-in DSI
connector mutter maps touch itself, and the cancelling rule would invert it.
dc-1-pmos' own `90-device-daylight-jagar.rules` still gives slot a's kernel
the same 180° touch matrix. If opensol20's DSI fails and simpledrm is used
again, recreate the rule (see "Device state for opensol18").

## With the DSI connector (opensol20, 2026-11-13)

mutter sees "Built-in display" (DSI-1) with the panel orientation.

- **Touch:** mapped by mutter now. dc-1-pmos'
  `90-device-daylight-jagar.rules` (180° matrix) flipped it on top of the DT
  inversion. Fix on the device: `/etc/udev/rules.d/91-opensol-input.rules`
  sets the identity matrix only when
  `/sys/firmware/devicetree/base/soc/dsi@14013000/panel@0/rotation` exists
  (opensol DTs), so slot a is unaffected. Owner check: correct.
- **Pen:** correct with no rule (DT inversion + mutter mapping).
- **Accelerometer: the display-frame (panel-frame) mount matrix is right,
  as the hwdb says.** Measured: upright, iio-sensor-proxy reports
  `bottom-up`, mutter sets logical transform 0 and the OVL rotates 180°;
  owner: upright, auto-rotation works. mutter interprets the sensor relative
  to the panel's native frame. A glass-frame matrix (tested through a udev
  `ACCEL_MOUNT_MATRIX` override) made every orientation land flipped
  (`normal` → transform 2). So the 08 matrix stays.
  - The "flipped" desktop right after boot was before the sensor settled
    (`undefined`); my orientation lock then hid the auto-rotation. Lock reset
    to false.
- So the end state needs no userspace orientation hacks except cancelling
  dc-1-pmos' touch rule (and its `dc1-orientation` bridge, skipped by the
  drop-in).
