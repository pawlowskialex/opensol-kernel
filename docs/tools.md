# Tools

Most of these run on a computer and reach the tablet with `scripts/dc1` (SSH;
set `DC1_HOST` or write `.dc1.env`, see the script). [dev-loop.md](dev-loop.md)
explains the test procedure.

| Tool | What it does |
|---|---|
| `scripts/opensol kbuild` | build a kernel into `/work/out/<name>` |
| `scripts/tools/boot-trials.sh` | stage a test kernel on slot b and boot it (a→b, 2 tries); pads the DTB; `--stub`, `--cmdline` |
| `scripts/tools/install-kernel.sh` | stub era: build a stub install image and write it over slot b (replaces U-Boot; rollback path only) |
| `scripts/tools/reinstall-slot-b.sh IMAGE RELEASE` | put an image back on slot b (now `boot_b-uboot8-opensol83.img`), boot it, check RELEASE and the panel, mark slot b successful |
| `scripts/tools/bb-trials.sh`, `accept-trials.sh <release> N [--tag T]` | repeated boots of the installed kernel; accept-trials records wdt status, cold/warm, TE, boot path (sd-boot/efi/stub), thermal zones, LVTS errors |
| `scripts/tools/discharge-load.sh [target%] [max_hours]` | discharge to a target with synthetic load (CPU loops, 3× `gpu-frame.py`, front lights full, panel kept on): ≈5.8 W; stops at the target, 45 °C pack, max time or `/var/tmp/discharge.STOP`, restores the lights; run as root under `systemd-run` |
| `scripts/tools/charge-log.sh [secs] [max_hours]` | charge log (gauge, MT6375 ADC incl. die temperature, PD contract, RT9471 + GPIO151, all thermal zones); read-only; run as root under `systemd-run` |
| `scripts/tools/power-sample.sh <tag> [s] [nowifi]` | battery drain awake: screen on / blanked |
| `scripts/tools/fetch-boot-archive.sh <dir>` | previous boot's console, panic record (`prev-dmesg.txt` is zlib-compressed: `zlib.decompressobj(-15)` after the first line) and reset reason |
| `scripts/tools/dc1-serial.py` | run a command in the dc-1-pmos initramfs shell over USB (hung boots) |
| `patches/debug/lpm-dbg/` | debug module: TF-A low-power manager queries (constraint enable/count/block, blocking clock-gate bits) via `MTK_SIP_MTK_LPM_CONTROL`; build with `make O=/work/build/<installed> M=…`; module unloading is off, rename to reload |
| `scripts/tools/i2c-probe.py`, `i2c-dump.py`, `i2c-regs.py` | read-only I²C via i2c-dev |
| `scripts/tools/mt6375-adc.py` | MT6375 charger ADC readings without the driver |
| `scripts/tools/mmio-dump.py`, `mmio-write.py` | `/dev/mem`; only powered, clocked blocks |
| `scripts/tools/gpu-frame.py` | GPU smoke/timing test (offscreen GLES, checks a pixel) |
| `scripts/tools/lvts-read.py` | temperature sensors directly |
| `scripts/tools/sleep-aba.sh` | s2idle current with matched awake load, A/B phases (`docs/dev-loop.md` lists the other power/suspend tools) |
| `scripts/tools/lvts-resume-test.sh` | thermal zones across s2idle cycles; run after any suspend-related change |
| `scripts/tools/mt7902-poweroff-kernel-test.sh` | Wi-Fi return time / BT / SPM flags per s2idle cycle |
| `scripts/in-container/uboot-build.sh`, `uboot-payload.sh` | generate + build U-Boot (`opensol/dc1`), pack a U-Boot boot image for a kernel (`uboot/README.md`) |
| `scripts/tools/frame-trace.sh`, `frame-trace-user.sh` | page flips, GPU jobs, devfreq/cpufreq while toggling the overview / during the owner's use (`docs/display.md` "Frame pacing") |
| `scripts/tools/input-timing.py` | input report rate and jitter per device |
| `scripts/tools/vrr-probe.py`, `vrr-floor.py` | live DSI VFP early-stop and minimum-rate experiments (`docs/display.md` "VRR") |
| `scripts/tools/vrr-timing.py`, `vrr-latch.py`, `vrr-onoff.py` | what the early stop does when: trigger and `VFP_NL` written at chosen points of a frame, readback, on/off sequences (live `/dev/mem`, unblank first, restore themselves) |
| `scripts/tools/vrr-kms/run.sh [-n] [FPS:SECS ...]` | KMS test client on the tablet from a text VT: page flips at programmed rates with or without `VRR_ENABLED`, flip timestamps against commit times, the panel's real frames from TE; a moving bar shows tearing |
| `scripts/tools/vrr-power.sh [secs] [rounds]` | battery drain with a static picture at fixed 120 Hz, fixed 60 Hz and VRR idle (gauge current, `vrr-kms` on a text VT); tablet on battery; use ≥ 120 s phases (the gauge settles slowly) |
| `scripts/tools/grey-matrix.py read / grey / colour` | the display's colour matrix (DISP_CCORR0) live via `/dev/mem`; needed only on kernels before opensol121 |
| `scripts/tools/gamma-lut.py read [FILE] / write FILE / test R G B` | DISP_GAMMA0 LUT live via `/dev/mem` (all 4 banks, absolute values; writes encode the odd-entry differences); display on only; mutter rewrites it on night-light changes |
| `scripts/tools/drm-props.py [card]` | CRTC and connector properties (`VRR_ENABLED`, `GAMMA_LUT`, `vrr_capable`) without DRM master, while the compositor runs |
| `scripts/tools/video-power.sh [secs] [rounds] [dmabuf\|sysmem]` | battery drain, still desktop vs. looped 1080p30 H.264 hardware playback (fullscreen waylandsink), GNOME idle inhibited; on battery, session unlocked |
| `scripts/tools/evlog.py SECS DEV...` | evdev events with timestamps (lid, touch contacts, keys) |
| `scripts/tools/frontlight/` | GTK test app: white/amber sliders + RT4539 dimming mode, PFM, transition (`fl-reg.py` root helper) |
| `scripts/tools/usb-throughput.sh` | gadget up/down MB/s and MUSB IRQs per MiB |
| `scripts/tools/install-daily-kernel.sh NEW PREV [TITLE]` | install a test-booted kernel as the daily one (ESP entry + extlinux fallback, previous kept); then reinstall-slot-b + accept-trials |
| `scripts/in-container/check-export-sync.sh` | exported `patches/` == integration commits (patch-id) |
| `scripts/tools/prepare-send.sh` | export a series for sending without the AI-added Signed-off-by |
| `uboot/qemu-smoke.sh` | U-Boot handover test on QEMU virt (handed-over FDT, console picture) |

- **Sleep measurement:** `scripts/tools/sleep-aba.sh` (copy to `/var/tmp`,
  `systemd-run`); older: `/var/tmp/opensol-s2idle-measure.sh <secs>` under
  `systemd-run` (gauge check, forced bq27xxx refresh, s2idle, SPM flags);
  the overnight breakdown scripts are examples of cumulative phases.
  Use ≥1800 s and the same pre-sleep load in compared runs (see "Lessons").
- **SPM sleep depth:** `mmio-dump.py 10006000 84c 850 640 b8` right after
  resume; decode 0x84c/0x850 with the `SPM_DBG_DEBUG_IDX_*` /
  `SPM_DBG1_DEBUG_IDX_*` names in the vendor `lpm_spm_comm.h` (LineageOS
  Daylight kernel). Deepest so far: 0xf8001bff / 0x4001e06e
  (INFRA_MTCMOS_OFF, SCP_CLK_TO_32K).
- Stop a trial script with `touch out/trials/STOP`.
- TCPM's debugfs log is consumed by reading it: save the first read.
- **Tracing:** kprobes/kretprobes (`/sys/kernel/tracing/kprobe_events`, as
  root); run the readout as root (`sudo sh -c`).
- **Experiments that can kill the Wi-Fi/SSH link** (suspend, Wi-Fi off,
  unbinding the SDIO host): run them under `systemd-run`, never in the
  foreground SSH session; arm a revert if they could leave it broken.
- **GNOME blanking from scripts:** needs `XDG_RUNTIME_DIR=/run/user/10000`
  and the session bus; Mutter's `PowerSaveMode` (0/3) always works.

