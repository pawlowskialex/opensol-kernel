# Post-mortem tracing on the DC-1 (2026-11-13)

Goal: see why a test kernel dies when it fails silently (the intermittent
~1 in 5–10 boot failure, `docs/display.md`, "Unattended boot trials"),
without UART and without someone watching the panel.

## What was wrong with "pstore is wiped"

Earlier sessions concluded that the boot chain wipes pstore. Two things
were happening instead: userspace erased the records, and LK *overwrites*
the ramoops region with an old Android dump. DRAM itself survives.

- ramoops is set up by LK's command line on every kernel (ours and
  dc-1-pmos'): `ramoops.mem_address=0x48090000 mem_size=0xe0000
  console_size=0x80000 pmsg_size=0x10000 record_size=0x40000 max_reason=5`
  (reserved node `ramoops@48090000`, nomap). With the default
  `ftrace_size` (4 KiB) the zones are: dmesg `+0x0` (0x4f000), console
  `+0x4f000` (0x80000), ftrace `+0xcf000`, pmsg `+0xd0000`.
- `systemd-pstore.service` (enabled in dc-1-pmos) **moves** every record from
  `/sys/fs/pstore` to `/var/lib/systemd/pstore/` at ~2.5 s, so
  `/sys/fs/pstore` always looked empty. That directory has a single name per
  record type, so each boot overwrote the previous boot's copy.
- Worse, unlinking `console-ramoops-0` calls `ramoops_pstore_erase()`, which
  **zaps the live console zone**: every boot discarded its own log up to
  ~2.5 s, and only later messages could survive into the next boot (seen on
  opensol25: live console zone header `start = size = 0x56a` after 30 min).
- **And LK overwrites the region on every boot.** LK's kedump finds an old
  dump in the `expdb` partition and restores it ("kedump: found content in
  expdb", "read SYS_PSTORE_RAW from offset 0x3000 size 0xe0000",
  "mboot_params_should_restore"). The image is stock Android's (its console
  ends with `reboot: Restarting system with command 'bootloader'`, its dmesg
  record is "Shutdown#1"). So every boot "found" that Android log and never
  the previous Linux boot's. Clearing `expdb` would stop this, but `expdb` is
  outside the partitions we write (hardware safety rule), so we move ramoops
  instead.

## The boot chain's own log: log-store

`log-store@7ffbf000` (256 KiB, reserved, mapped) holds the preloader's and
LK's log of the **current** boot as plain text (~1700 lines), readable through
`/dev/mem`. It records why the SoC came up and how:

- `[AB] Current boot: Preloader_b`, `metadata.slot_info[..].retry` (A/B
  state as LK saw it);
- `BOOT_REASON: 4` and `[PLFM] WDT reboot bypass power key!` (4 = watchdog,
  power key bypassed);
- `aee exception info exp_type: …`, `wdt_status: …` (reset kind; 0x2 after a
  clean `systemctl reboot`);
- `LASTPC "CPU0 pc=…"` (MCUSYS last-PC latch; garbage after a clean reboot);
- `[DDR Reserve] … ddr reserve mode not be enabled yet`, `DDR_RESERVE: 0/1/…`;
- `kedump: …`, `[SEC] Bypass version update due to boot failure on slot 1`;
- where LK put things: `booting linux @ 0x40000000, ramdisk @ 0x66f00000,
  dtb @ 0x47c80000`.

Related registers (read on opensol25): DBGTOP ("MTK_DRM", DDR reserve mode)
at `0x1000d000` = `0x00000001` while Linux runs (the preloader logged 0 before
something enabled it), `DEBUG_CTL 0x1000d030 = 0x83f1`; TOPRGU `WDT_MODE
0x10007000 = 0x35`. SRAM `0x11d000` (LK's "ram_console sram_addr") holds no
readable structure.

## Archiving setup on the device

Device changes (2026-11-13), active on both slots:

- `/etc/systemd/pstore.conf.d/50-opensol.conf`: `Unlink=no` (records stay in
  `/sys/fs/pstore`, the live console zone is no longer zapped). Source:
  `scripts/device/pstore-50-opensol.conf`.
- `/usr/local/sbin/opensol-pstore-archive` +
  `/etc/systemd/system/opensol-pstore-archive.service` (enabled, wanted by
  `sysinit.target`, after `systemd-pstore`): once per boot, copies
  `/sys/fs/pstore/*` (skipping records identical to the previous archive),
  the log-store text, `cmdline` and `uname` into
  `/var/lib/opensol/boots/<date>-<kernel>/` (newest 200 kept). Sources in
  `scripts/device/`.
- Undo: `systemctl disable opensol-pstore-archive`, delete the three files,
  `systemctl daemon-reload`; `/var/lib/opensol/` holds only the archives.

Reading: the archive made on boot N contains boot N-1's console (pstore) and
boot N's own boot-chain log (log-store), i.e. *why boot N started*.

## Crash test (2026-11-13, opensol25 → slot a)

Wrote `OPENSOL-MARK-1310` into `debug-met@9f670000` (8 MiB, nomap, MET
profiler buffer, used by neither kernel) and a marker line into the kernel
log, then `systemd-run --on-active=4 sh -c 'echo c > /proc/sysrq-trigger'`.
(Backgrounding `echo c | sudo tee …` from an SSH command does nothing: it dies
with the session.) Panic without reboot, hardware watchdog after ~30 s, LK
booted proven slot a.

- **debug-met kept the marker**: raw DRAM survives a watchdog reset and LK.
- ramoops@48090000 held the restored Android image again (0 markers).
- log-store of the recovery boot: `kedump: last is full pmic reset!`,
  `aee exception info wdt_status: 0x800`, `exp_type: 0x0`, `[AB] Current
  boot: Preloader_a`, `chk DDR Reserve status=0`. After a clean
  `systemctl reboot`: `last is not full pmic reset`, `wdt_status: 0x2`. So
  **wdt_status tells a watchdog bite (0x800) from a reboot (0x2)**.
- `LASTPC "CPU0 pc=0xDD15BE418F3EC078"`: not a kernel address after either
  kind of reset; not usable.

## Relocated ramoops for test kernels

Test kernels get, in the boot.img command line (after LK's, so it wins):

    ramoops.mem_address=0x9f670000 ramoops.mem_size=0x100000
    ramoops.console_size=0x80000 ramoops.record_size=0x40000
    ramoops.pmsg_size=0x10000 ramoops.ftrace_size=0x1000

Zones: dmesg `+0x0` (0x6f000), console `+0x6f000`, ftrace `+0xef000`, pmsg
`+0xf0000`. The proven kernel keeps LK's region, so it never touches this
one. `opensol-pstore-archive` saves the 1 MiB raw as `opensol-ramoops.bin`
when it holds a ramoops header (mmap of `/dev/mem`: arm64 `read()` refuses
nomap memory).

Tools:
- `scripts/tools/boot-trials.sh` adds this command line by default
  (`--no-trace` to drop it), records `ramoops_moved` for good boots, and after
  every FAIL fetches the recovery boot's archive to
  `out/trials/<tag>-<n>-fail/`.
- `scripts/tools/fetch-boot-archive.sh <dest> [name]`: copy an archive from
  the tablet and decode it (`prev-console.txt`, `prev-dmesg.txt`,
  `reset.txt`).
- `scripts/tools/ramoops-decode.py DUMP [--mem-size 0x100000] [--zone ..]
  [--info]`: decode a raw region.

## Trace kernel and stub

- **opensol25t** = opensol25's tree (`425446ab2`) with `configs/dc1-trace.config`
  (= `dc1-display.config` + soft/hard (buddy) lockup detectors and hung-task
  detector, all panicking; `PANIC_ON_OOPS`; RCU stall timeout 10 s). Trials
  add `watchdog_thresh=5` so a lockup panics within 10 s, well before the
  31 s hardware watchdog.
- **Debug dtbswap stub** `/work/out/dtbswap-trace.bin` = the proven
  live-framebuffer stub (rebuilt byte-identical with clang 19 first) +
  `patches/community/dtbswap-persistent-trace.diff`: on every entry a record
  at `0x9fe60000` (last 64 KiB of debug-met): magic `OSTB`, entry counter,
  last step, EL, SCTLR, VBAR, arch-counter time at entry and at the jump, and
  u32-word sums of the kernel as LK left it, of the copy at 0x44000000, and of
  our dtb. `scripts/tools/stub-trace.py` decodes it and compares the sums
  with the packed files (`out/<name>/Image`, `dc1-padded.dtb`). Debug only:
  the counter and sums cost time and are not for the community stub.
  The stock stub's own trace word at `0xff0c1000` is inside LK's splash
  buffer, which the next boot repaints, so it can't be used post mortem.

## Two failure modes (2026-11-13, batch t2: opensol25t, 8 trials, 2 FAIL)

The tracing setup separated the intermittent failure into two kinds:

**Mode A, fast software reset before the kernel's ramoops (trial t2-5).**
Recovery log-store: `wdt_status 0x2`, `last is not full pmic reset` (like a
clean reboot, not a watchdog bite). The relocated console still held the
*previous* boot's log, so the failed kernel never reached ramoops init
(0.017 s). Timing from the proven kernel's journal (it has an RTC): proven
shutdown → recovery boot took 33 s, against 26 s for a direct boot, so the
failed slot-b attempt cost ~7 s (one preloader + LK pass: LK's "load boot
image takes 5467 ms"). A kernel crash before ramoops would hang until the
watchdog (0x800, +30 s), so something *reset* the SoC: LK itself, firmware,
or an exception taken through LK's still-installed vectors (the kernel only
installs its own after the MMU is on). Hypothesis to test with the trace
stub: LK doesn't clean the whole decompressed payload to PoC (`bootimg.py`
puts the full blob size in the Image header, but whether LK cleans by that
size is unknown), so the stub, running with caches off, can copy stale
lines.

**Mode B, whole-system freeze ~10 ms after mediatek-drm initialises (trial
t2-8).** Recovery log-store: `wdt_status 0x800`, `last is full pmic reset`
(watchdog bite). The failed kernel's console (relocated ramoops) ends at
`[1.330960] [drm] Initialized mediatek 1.0.0 for mediatek-drm.2.auto on
minor 1`; the msdc retry messages that good boots print every ~1 ms after
that point stop too, and no lockup detector fired (with
`watchdog_thresh=5`). Every CPU stopped at once: typical of a bus hang (an
MMIO access to an unclocked or unpowered block), here during DRM's first
modeset (fbdev client, CRTC/DSI enable, panel cold init). Earlier evidence
fits: the failure also happened with DRM blacklisted (b4, 1/10) and before
the display series (b5, 2/10), which would be mode A; mode B is
display-specific.

Next batch (t3): opensol25t + trace stub + `drm.debug=0x16
ignore_loglevel`, to localise mode B to a DRM/DSI step and to see whether
mode A reaches the stub at all.

## Batch t3: first root cause (2026-11-13)

opensol25t + trace stub + `watchdog_thresh=5 drm.debug=0x16 ignore_loglevel`.

**t3-5 failed with a full Oops in the relocated console** (recovery
log-store `wdt_status 0x800`: `PANIC_ON_OOPS` panics, `PANIC_TIMEOUT=0` hangs,
the watchdog bites):

    [1.357353] Unable to handle kernel NULL pointer dereference at virtual address 0000000000000158
    [1.357404] pc : mtk_crtc_ddp_config+0x28/0x28c
    [1.357415] lr : mtk_crtc_ddp_irq+0x5c/0x104
               mtk_disp_ovl_irq_handler+0x50/0x6c  (CPU0, idle, hard IRQ)
    [1.360748] Kernel panic - not syncing: Oops: Fatal exception in interrupt

It happened while mediatek-drm was binding (right after `bound
14013000.dsi`). `mtk_crtc_create()` registers `mtk_crtc_ddp_irq()` as OVL0's
vblank callback, but the CRTC only gets a state later in
`drm_mode_config_reset()`. LK leaves OVL0 scanning out with its frame-done
interrupt enabled, so a frame-done in that window dereferences
`crtc->state == NULL`. (Patch 0015 already covered frame-done *before* the
callback exists.) Stub record for that boot: entry #5, step 8, done, kernel
and dtb sums OK, so the payload was intact.

Fix: `patches/files/display/drm/0022-drm-mediatek-crtc-Ignore-frame-done-before-the-CRTC-.patch`
(guard in `mtk_crtc_ddp_irq()`; no `Signed-off-by`, to be signed on review).
Integration `4ab4d14fe` = opensol25's tree + this patch only.

Before this, the same bug probably looked like the "silent" failures: without
`PANIC_ON_OOPS` an oops in hard-IRQ context on CPU0 at ~1.3 s kills the boot
without anything readable on the panel (DRM is taking it over).

Stub records of good boots (baseline): EL1, `SCTLR_EL1 0x30d00800` (MMU,
D-cache and I-cache off), **`VBAR_EL1 = 0`**, stub runtime 6.4 s (byte copy
and sums with caches off), sums OK. With `VBAR_EL1 = 0`, any exception taken
before the kernel installs its vectors jumps to physical 0x200 (boot ROM
space), which could explain mode A's software-reset signature.

## Batches

| Batch | Kernel | Stub | Result | Failures |
|---|---|---|---|---|
| t1 | opensol25 | livefb | 2/2 | – (checks the relocated ramoops end to end) |
| t2 | opensol25t | livefb | 6/8 | t2-5 mode A (sw reset, no ramoops); t2-8 mode B (freeze after `[drm] Initialized`, wdt 0x800, no oops printed) |
| t3 | opensol25t + drm.debug | trace | 8/9 | t3-5 NULL deref in `mtk_crtc_ddp_config()` from the OVL IRQ (fixed by 0022) |
| t4 | opensol26t (= 25t + 0022) + drm.debug | trace | 15/20 | mode A ×3 (t4-3, 11, 18: stub never entered, wdt 0x2); mode B ×2 (t4-4: 1 s first modeset, DRM stalls, freeze at 5.19 s; t4-20: freeze at 1.47 s right after the fbdev FB is created, before the first modeset); no NULL-deref oops |

Results per trial: `out/trials/<tag>.tsv`, logs `out/trials/<tag>.log`,
failure archives `out/trials/<tag>-<n>-fail/` (git-ignored).

## Batch t4: mode A is in the boot chain; mode B is a display cold-init stall

**t4-3 (mode A): LK never handed over.** Recovery log-store `wdt_status
0x2`; the relocated console holds the previous boot's log; and the trace
stub's entry counter did **not** advance (still #11, from the good trial
t4-2). So the failed slot-b attempt reset inside the boot chain (preloader_b /
LK_b and the firmware they load) before jumping to the boot.img payload.
Neither our kernel nor the stub was involved. This fits the pre-display
failures (opensol16b 2/10, DRM blacklisted 1/10). Its own preloader/LK log is
lost: the recovery boot's preloader rewrites log-store.

**t4-4 (mode B): display stall, then a whole-system freeze.** Stub entered
(#12, sums OK), and the kernel reached userspace. The relocated console
shows:

- mediatek-drm bound late (fbcon switched at 2.917 s; good boots ~1.86 s);
- its first modeset commit (CRTC/DSI enable, panel cold init) took **1.02 s**
  (`committing` 2.917160 → `Clearing atomic state` 3.940964), against
  ~17 ms in good boots, with no warning printed;
- after that mediatek-drm never committed again (good boots commit every
  ~16 ms for fbcon with `ignore_loglevel`);
- the log ends at `[5.186140] systemd-journald: Received client request to
  flush runtime journal`; in good boots the next line is a DRM commit
  (5.193 s). No lockup detector fired, and the watchdog bit (`0x800`).

t2-8 (console ends at `[drm] Initialized`, i.e. just before the first
modeset) looks like the same mode. Working hypothesis: the cold init
sometimes leaves the pipeline stalled (no frame-done/vblank), and a later
hardware access by the next commit hangs the bus. The DSI driver has almost
no debug output (`drm.debug` doesn't cover it), and none of its timeout
warnings fired. Next step: a debug-only patch with timestamps along
`mtk_crtc_atomic_enable` → DSI power-on → panel prepare/enable and around
the commit's hardware writes and waits.

**The slots run different boot-chain firmware.** log-store of a slot-a
(proven) boot: `[AB] Current boot: Preloader_a`, `[BLDR] Build Time:
20250926-202519`, `[SEC] Update version, boot successfully on slot 0`. Every
slot-b (test) boot: `Preloader_b`, `[BLDR] Build Time: 20260210-184143`,
`[SEC] Bypass version update due to boot failure on slot 1`. So test kernels
always boot through a newer preloader/LK (and the firmware it loads) than the
proven kernel, presumably the last stock OTA's. Mode A happens in that slot-b
chain before the handoff. Open questions for the owner: does a proven
dc-1-pmos kernel staged on slot b also fail ~1 in 10 (same test, community
image), and should test kernels move to slot a (both boot slots would be
rewritten; firmware partitions stay untouched)? Display behaviour may differ
too: LK_b, not LK_a, leaves the panel running for our cold init.

**t4 summary (20 trials, 2026-11-13):** 15 OK, mode A 3 (15 %), mode B 2
(10 %), no recurrence of the OVL IRQ oops. Both mode-B freezes are tied to
mediatek-drm's first modeset after binding (t2-8 and t4-20 stop between
`[drm] Initialized` / fbdev FB creation and the first commit; t4-4's first
commit took 1 s and DRM never committed again). In a whole-SoC freeze the last
printed line need not come from the CPU that hung the bus, so the next step is
the debug timestamps along CRTC/DSI/panel enable (one CPU's progress), maybe
with the DRM driver's other CPUs quiet (`maxcpus=1` as a contrast run).

**Which releases these are (checked 2026-11-13).** Daylight's public release
notes (Notion page "Daylight Release Notes", read through the public page
API) list, newest first: 0.9.9.58 (Feb 17, 2026, "latest security patches
through January 2026"), 0.9.9.51 (Jul 9, 2025), 0.9.9.48 (Jun 16, 2025), …
Slot b's stock build (survey of 2026-11-12: `ro.build.display.id
20260210.1745.user`, security patch 2026-01-05, vendor build Feb 10 18:39 UTC)
matches 0.9.9.58, the newest listed release, and its preloader `Build Time
20260210-184143` belongs to it. Slot a's preloader (`20250926-202519`) matches
no listed release; it is probably an unlisted OTA between 0.9.9.51 and
0.9.9.58. Only Daylight's OTA server could confirm that nothing newer exists
(querying it would send device identity; not done).

**Preloader A vs B: same code (2026-11-13).** The preloaders are the two UFS
boot LUNs (`/dev/sda`, `/dev/sdb`, 4 MiB each, `UFS_BOOT` header); copies are
in `device-data/firmware/fw/` (git-ignored, read-only dumps, together with
`lk`, `tee`, `gz`, `scp`, `sspm`, `mcupm`, `spmfw`, `dpm` of both slots, all
of which differ by hash). Strings differ only by the build server path
(`/var/lib/jenkins/` → `/var/jenkins/` in 14 source paths, 56 bytes) and the
build stamp. After normalising those in A and comparing word by word with B:
2439 differing words are data pointers shifted by 4..0x38, 296 are Thumb-2
`MOVW` immediates shifted by 1..0x38 (string addresses), nothing else differs
in the code; the only other differences are two high-entropy blocks at the
end of the image (0x59b7c, 256 B; 0x59c98, 288 B), consistent with
signature/hash data. So the September 2025 and February 2026 preloaders are
the same source rebuilt on a moved build server. Mode A is not caused by a
preloader code change; candidates are the other slot-b firmware (LK, TEE,
GenieZone, …) or the a→b slot switch itself (every trial so far switched).

Also from the archives: after every failure (mode A and mode B alike) the
recovery boot's DRAM init takes the cold path (`for cold boot, always
return`, `[dramc] init SRAM region for DRAM exception detection`), and after
every clean reboot the warm path (`[dramc] latch check in channel` ×4).

**LK A vs B: same code too.** Both `lk` partitions hold the same sub-images
at the same offsets and sizes (`lk` 0xac188, `bl2_ext` 0x88030, `aee`
0xbe348, `lk_main_dtb` 0x2ba55, each followed by `cert1`/`cert2`).
`bl2_ext` and `lk_main_dtb` are byte-identical (only their certificates
differ, i.e. re-signed). `lk` and `aee` differ only by the embedded version
string, `73225ab8f_202509261455` (A) vs `202602101841_` (B), and its
knock-on effects: data after it moved by 16 (lk) / 8 (aee) bytes, 1454 + 665
AArch64 `ADD` immediates and a few `ADRP`/`LDR` offsets shifted by 16/8/9,
and 64-bit pointer tables moved and adjusted accordingly; a word-by-word
classification leaves nothing unexplained. Not compared yet: `tee`, `gz`,
`scp`, `sspm`, `mcupm`, `spmfw`, `dpm` (all differ by hash).

## b→b test (`scripts/tools/bb-trials.sh`, 2026-11-13)

Goal: Linux running on slot b (the newest firmware, 0.9.9.58) with no
unexplained failures. Every earlier trial switched a→b on the failing boot,
so mode A could be the switch itself. This test, with the owner's OK,
raises slot b's tries to 7 after staging (`dc1-slotctl arm b --tries 7`;
slot b is still never marked successful, slot a stays the proven fallback)
and reboots b→b until LK falls back to a. One row per slot-b boot in
`out/trials/<tag>.tsv`: slot-b tries left, the trace stub's entry counter,
the boot's log-store `wdt_status` and DRAM path (warm = `latch check`,
cold = `init SRAM region`). A failed slot-b attempt in between shows as tries
dropping by 2, the counter jumping by 2, or a cold path / `0x800`.

### bb1 results (opensol26t, 4 rounds × 7 tries, 2026-11-13)

24 handovers to the stub on slot b (entries #27–#50): 4 a→b switches and 20
b→b reboots.

- **No failure after a clean reboot**: 4/4 a→b switches and all clean b→b
  reboots booted (tries −1, stub counter +1, warm DRAM path every time).
- **3 mode-B failures** (12.5 % of handovers), all in mediatek-drm's
  first-modeset period:
  - round 2 (#38): first modeset commit 1.526 → 2.917 s (1.39 s), next
    2.917 → 3.941 s (1.02 s, identical to t4-4), commit at 4.018 s never
    completes, freeze at ~5.21 s;
  - round 3 (#44): freeze at 1.491 s right after the fbdev FB is created,
    before the first commit (like t2-8, t4-20);
  - round 4 (#48): first commit 263 ms, later commits fine, a commit at
    3.685 s never completes, freeze ~4.77 s.
  Common shape: a mediatek-drm commit hangs (or the first one never starts),
  and ~1.1 s later the whole SoC freezes with no detector output.
- **After every watchdog bite the boot chain added a reset without a
  handover** (3/3: software reset `0x2`, stub counter unchanged, extra slot-b
  try spent). After two bites LK then gave up on slot b (tries → 0, boot slot
  a); after the third it retried slot b and booted (#49). The recovery boot
  takes the cold DRAM path in all of these. So the "no-stub software reset"
  also happens as the boot chain's reaction to a bite. The a→b "mode A"
  events (t2-5, t4-3/11/18) followed *clean* slot-a boots, though, so they
  are not explained by this; with 4 a→b and ~19 clean b→b transitions here
  and no mode A, it may be tied to the a→b switch (not conclusive: at ~10 %,
  0 in 19 has a 13 % chance).

Open hypothesis for the no-stub reset: whenever the preloader's DRAM init
takes the cold path (after a full PMIC reset, and perhaps sometimes after a
switch to the other preloader binary), the boot chain resets once more
before booting. Cheap test: record the `dram_para` partition header (DRAM
calibration data, read-only) in every archive and see when it is rewritten.

## `CONFIG_BUG` was off: WARN() silent, BUG() a silent spin (2026-11-13)

All our configs (`dc1-m1`, `dc1-m2`, `dc1-display`, inherited from the
community base with `CONFIG_EXPERT=y`) have `# CONFIG_BUG is not set`. Then
`WARN()` prints nothing and `BUG()` is an endless loop without a message.

- Mode B's slow commits match a silent WARN exactly. Good boots: first
  mediatek-drm modeset 262–361 ms (cold panel init), later commits ~16 ms
  (one frame). Failures: 1391 ms and 1023 ms, i.e. about 1 s more, which is
  `drm_atomic_helper_wait_for_vblanks()`'s 1000 ms vblank wait (mediatek-drm
  uses `drm_atomic_helper_commit_tail_rpm`) followed by a `WARN` that printed
  nothing. So after the cold init **no vblank (OVL frame-done) arrives**.
  Ruled out on the way: the 500 ms CMDQ waits in `mtk_crtc.c` (no CMDQ
  channel on this board), the DSI IRQ waits (they print a warning), the OVL
  drain poll (100 ms, warns).
- A `BUG()` on a path that holds a spinlock with IRQs off would freeze every
  CPU without a message and without a lockup report, as mode B does.

`configs/dc1-trace.config` now has `CONFIG_BUG=y` and
`CONFIG_DEBUG_BUGVERBOSE=y` (kernel opensol26tb = opensol26t + these).
`dc1-display.config` should get them too (separately, after this batch).
Batch bb2 (b→b, opensol26tb) is meant to catch mode B with its WARN/BUG
output.

## Mode B root cause and fix (2026-11-13)

**bb2 (opensol26tb, `CONFIG_BUG` on, 4×7):** 3 slot-b incidents in 28
handovers. The journal (journald reads `/dev/kmsg`, so it keeps messages the
starved console never saw) of the failed #77 boot shows the chain:

    mediatek-disp-ovl 14005000.ovl: layers still busy (flow 0x80b1020)
    [CRTC:62:crtc-0] vblank wait timed out
    WARNING: drivers/gpu/drm/drm_atomic_helper.c:1928 at drm_atomic_helper_wait_for_vblanks+0x1d8/0x200
      ... drm_client_modeset_commit ← fbcon_init ← register_framebuffer ← drm_fbdev_client_hotplug ← mtk_drm_bind

**The relocated console can starve.** Boot #68 kept running (SSH at 12 s,
accepted the reboot) while its ramoops console ends at 4.66 s: a DRM commit
blocked fbcon with the console lock held, so no console (ramoops included)
got further messages. Its reboot then hung and the watchdog bit. For
failures that reach userspace, read the **journal** of that boot
(`journalctl -b <id> -k -o short-monotonic`) as well.

**Cause.** `layers still busy (flow 0x80b1020)` comes from our OVL "drain on
stop" (12d/0014): when LK's layers don't drain within 100 ms it warns and
clears `OVL_EN` anyway. It shows in 15 of 64 good boots and in every failure
whose log reaches that point; when OVL0 is then stuck, no frame-done arrives
and every commit waits out the 1 s vblank timeout until the system freezes.
The community kernel documents the mechanism ("Clearing EN while LK layer DMA
is active is what traps MT6789 in h_w_rst") and stops the DSI at a frame end
before touching the OVL. In our driver the order was wrong twice:
`mtk_dsi_bind()` hard-resets the DSI engine (`device_reset_optional()`) while
LK's video stream runs, mid-frame, which leaves OVL0 stalled mid-frame; and
the CRTC enable stops OVL0 before the DSI bridge is enabled.

**Fix:** `patches/files/display/dsi/0011-drm-mediatek-dsi-Stop-a-boot-video-stream-at-a-frame.patch`
(`mtk_dsi_stop_boot_video()`).

- v1 (opensol27tb) switched to command mode at bind and waited for
  `VM_DONE`: it never arrived (`Wait DSI IRQ(0x00000008) Timeout`, `failed
  to switch cmd mode`), the fallback reset the engine mid-frame anyway, and
  the first modeset took 2.24 s. Stopped after one boot.
- v2 (opensol27tc, integration `46075b1ae` = opensol26tb's tree + v2):
  MT6789's `DSI_INTSTA` bit 4 is `FRAME_DONE` (as the community driver
  documents). At bind, if the DSI is in video mode: clear the firmware's
  `INTEN`/`INTSTA`, arm only `FRAME_DONE`, and stop the stream (INTEN 0,
  command mode, `DSI_START` 0) from the hard-IRQ handler in the gap after a
  frame; wait ≤100 ms, else warn and stop abruptly. Gated by
  `has_frame_done_int` (MT6789 only). Two check boots: no warning, no
  `layers still busy`, first modeset 255–260 ms. Validation: bb5, 7×7.


### bb5 results (opensol27tc = DSI fix v2, 7 rounds × 7, 2026-11-13)

45 handovers to the stub (#84–#128), **45 kernels booted to userspace, no
display freeze** (bb1+bb2 before the fix: 6 mode-B failures in 52; at that
rate 0 in 45 has a ~0.3 % chance). No `layers still busy`, no vblank
timeouts in the boots checked.

Remaining events (all at reboot time, none during boot):

- **3 hung reboots** (log-store `0x800`, cold DRAM path, stub counter +1,
  tries −2): after slot-b boots #87 (journal −48) and #98 (−35), and once
  after the **proven slot-a kernel** (round 4 → 5 boundary). The journals end
  normally ("Reached target System Reboot", journald stopped at 17–19 s), so
  the hang is later in the kernel's shutdown/restart path, after journald.
  #87's kernel was healthy up to shutdown (DRM commits at 13 s and 15 s
  completed). The proven kernel hanging too suggests a platform-level
  shutdown/restart problem, not the display series.
- **1 mode A on a b→b reboot** (after #121: `0x2`, cold, no stub entry,
  slot b's last try spent, LK booted slot a). So mode A is not only an a→b
  effect (1 in ~40 b→b transitions here).

**The relocated ramoops console stops early in most boots.** In good and
bad boots alike it often ends at ~4.7–5.4 s (frequently on `Bluetooth: hci0:
Device setup in … usecs`), while journald (reading `/dev/kmsg`) keeps
receiving messages; only 5 of ~16 archived consoles reach `reboot:
Restarting system`. `console_loglevel` is 7 and not lowered by userspace;
cause not found yet (suspects: the console lock held by fbcon/VT activity
when the desktop takes the display, or the drm.debug ↔ fbcon feedback).
Consequence: the relocated console covers early-boot failures; anything
after ~5 s must come from the journal (if root mounted) and, for the
shutdown path, needs a console that keeps working.

### bb6 (opensol27tc, quiet command line, 2 rounds, 2026-11-13)

`watchdog_thresh=5` and the relocated ramoops only (no `drm.debug`, no
`ignore_loglevel`). 14 slot-b boots, **0 boot failures**, **1 hung reboot**
(after #132). So the hung reboots are not an artefact of the debug
flood. Stopped after 2 rounds to switch to the breadcrumb kernel.

## Shutdown breadcrumbs (debug kernel opensol27ts)

`patches/debug/0001-DEBUG-ONLY-persistent-shutdown-breadcrumbs.patch`
(branch `opensol/debug-osbc` = integration `46075b1ae` + this; kernel
opensol27ts with `dc1-trace.config`): `opensol_bc(step, name)` records a
32-entry ring at 0x9fe61000 (debug-met) for the reboot path: 1 reboot
notifiers, 2/5 around `device_shutdown()`, 3/4 before/after each device's
shutdown callback (device name), 6 `syscore_shutdown`, 7 `machine_restart`,
8/9 before/after the restart handlers (9 = no handler reset the SoC, after
which arm64 prints "Reboot failed -- System halted" and spins). At early
boot the previous page is copied to 0x9fe62000 first. The archive saves
both (`shutdown-trace.bin`, `shutdown-trace-prev.bin`);
`scripts/tools/osbc-decode.py` prints them. After a hung reboot of a test
kernel: if the next boot is slot a, read `shutdown-trace.bin`; if it is
slot b (b→b), read `shutdown-trace-prev.bin`. Batch bb7.

### bb7: hung reboots are PSCI `SYSTEM_RESET` not resetting (2026-11-13)

bb7 (opensol27ts, quiet command line), 13 slot-b boots, 1 hung reboot (after
boot 2 of round 1). Its breadcrumbs (`shutdown-trace-prev.bin` of the next,
b→b, boot) are identical to a clean reboot's up to the very end: every
device's shutdown callback returned, `devices done`, `syscore_shutdown`,
`machine_restart`, then **step 8 "restart handlers" and nothing after**. A
clean reboot also ends at step 8, but the SoC resets; here it did not, and
the watchdog bit ~30 s later (`0x800`, full PMIC reset, cold DRAM path,
extra reset that spends a slot try).

The first restart handler is PSCI (`psci_sys_reset`, priority 129): an SMC
to MediaTek's ATF (BL31 v2.4) for `SYSTEM_RESET`. The call never returned
and never reset. `mtk_wdt_restart` (TOPRGU `SWRST`, priority 128) never ran.
The proven dc-1-pmos kernel resets through PSCI as well, which fits its one
hung reboot in bb5. Rate across bb5–bb7: about 5 % of reboots.

Experiment bb8: opensol27tw = opensol27ts +
`patches/debug/0002-DEBUG-ONLY-prefer-the-mtk-wdt-restart-handler-over-P.patch`
(mtk-wdt restart priority 255, i.e. reset by TOPRGU directly, without ATF).

### Correction: the "hung reboots" are not hangs (bb8 + journal timing)

bb8 (opensol27tw, mtk-wdt restart preferred) was stopped after 3 slot-b
boots: **every** reboot through TOPRGU `SWRST` is recorded as `0x800` with
"[PLFM] continue reboot, pl force full pmic reset!", takes the cold DRAM
path and spends 2–3 slot tries. So `0x800` is what a software watchdog reset
looks like here, not proof of a 30 s bite, and preferring mtk-wdt is not a
fix.

Real reboot gaps from the journal (shutdown → next kernel start; test
kernels get real time from the RTC at ~3.9 s): b→b 18–20 s, a→b 25–27 s,
b→a 21–22 s. bb7's "hung" PSCI reboot took **19.5 s**, i.e. no 30 s hang.
Working explanation: in ~5 % of reboots PSCI `SYSTEM_RESET` *returns* to
the kernel, the restart chain falls through to `mtk_wdt_restart` (TOPRGU
`SWRST`), and the preloader treats that like a watchdog reset (full PMIC
reset + an extra pass that spends a slot try; when tries are low, LK then
falls back to slot a, which looks like "mode A"). The breadcrumbs stopped at
step 8 because step 9 comes only after the whole chain.

Experiment bb9: opensol27tp = breadcrumbs + `patches/debug/0003` (steps 10,
11 around the PSCI call with its return value, 12 at `mtk_wdt_restart`
entry).

### bb9: the `0x800` reboots happen inside ATF; this also explains mode A

bb9 (opensol27tp, 15 slot-b boots, 1 `0x800` reboot). The breadcrumbs of
that reboot end at **step 10 "psci SYSTEM_RESET"**: PSCI did not return
(no step 11) and `mtk_wdt_restart` never ran (no step 12). So ATF's
`SYSTEM_RESET` itself reset the SoC, but in a way the preloader records
like a watchdog/`SWRST` reset (`0x800`, "pl force full pmic reset", cold
DRAM path, an extra pass that spends a slot try). Normal timing (~19 s), no
hang. Clean reboots also end at step 10 and come back as `0x2`. Rate ~5 %
of PSCI reboots, on our kernels and on the proven dc-1-pmos kernel alike.

**Mode A is the same effect.** In the a→b trials slot b was armed with one
try for the reboot *from the proven kernel*; when that reboot came out as
`0x800`, the preloader's extra pass spent the only try and LK booted slot a
again. The recovery boot then shows the extra pass's reset (`0x2`) with the
cold DRAM path and no stub entry, which is the mode-A signature. The b→b mode A
in bb5 had one try left as well. Nothing in our kernel or stub fails.

Consequences:

- On a slot marked successful, a `0x800` reboot only means a full PMIC reset
  and cold DRAM init (no fallback; slower but harmless as far as seen).
- For test boots, arm with ≥ 2 tries (`dc1-test-kernel --tries 2`) so one
  `0x800` reboot does not send the boot back to slot a, and count a
  failure only when the stub counter or the console shows one.
- Cause inside ATF unknown (vendor BL31 v2.4). Next cheap probe: whether the
  hardware watchdog's state at reboot matters (systemd keeps it running
  through shutdown, `RebootWatchdogSec` 1 min 30 s); e.g. reboot with the
  watchdog stopped (`RebootWatchdogSec=0`) and compare the `0x800` rate.

## Status (2026-11-13 evening)

- Display takeover freeze (mode B): fixed by dsi/0011 v2; 0 boot failures
  in 45 + 14 + 13 + 15 slot-b boots since.
- OVL IRQ NULL dereference during bind: fixed by 12d/0020.
- "Mode A" and the "hung reboots": an ATF reset variant (`0x800`) plus the
  preloader's extra pass; not a kernel or stub failure.
- Open: the ATF `0x800` variant itself; the relocated console stopping at
  ~5 s in most boots (use the journal after that); `tee`, `gz`, `scp`,
  `sspm`, `mcupm`, `spmfw`, `dpm` not compared between slots.

### Probe: reboot with the hardware watchdog stopped (bb10)

Device change (2026-11-13, both slots):
`/etc/systemd/system.conf.d/50-opensol-reboot-watchdog.conf` =
`[Manager] RebootWatchdogSec=0` (source `scripts/device/`), overriding
dc-1-pmos' `10-dc1-watchdog.conf` (`RebootWatchdogSec=90s`;
`RuntimeWatchdogSec=30s` unchanged). systemd-shutdown then stops the
watchdog before the final reboot instead of keeping it armed. Undo: delete
the file, `systemctl daemon-reexec`. Batch bb10 = opensol27tp, quiet
command line, 7×7; compare the `0x800` rate with bb5–bb9 (~5 %).

**All slot-b firmware is code-identical to slot a (2026-11-13).** Byte
comparison of the remaining A/B pairs (same sizes everywhere): `scp`,
`sspm`, `mcupm`, `spmfw`, `dpm`, `gz` differ only in their 256-byte
`cert1`/`cert2` signature blocks; `tee` additionally in 21 bytes of its
`atf` (BL31) image, which are the build stamp (`Built : 20:25:30, Sep 26
2025` vs `Built : 18:41:53, Feb 10 2026`, `v2.4(release)`). Together with
the preloader and LK results: the February 2026 boot chain is the September
2025 code rebuilt and re-signed. Running on slot b is "latest firmware", but
with no behavioural difference to expect from the firmware itself.

bb10 result: 2 `0x800`-type reboots in ~22 with the watchdog stopped
(one on the proven kernel's reboot into slot b, one that sent the last
slot-b try back to slot a). **Negative: the watchdog's state is not the
cause.** Drop-in removed again (dc-1-pmos defaults, `RebootWatchdogSec=90s`).

Next probe (bb11, opensol27tr = breadcrumbs + `patches/debug/0004`):
snapshot TOPRGU (0x10007000..+0xfc) and DBGTOP (0x1000d000..+0x7c) into
the breadcrumb page (+0x800, +0xc00) right before the PSCI call, then
compare clean (`0x2`) and `0x800` reboots.

### bb11: TOPRGU/DBGTOP state does not decide the reset kind

bb11 (opensol27tr): one `0x800` reboot among 9 snapshot-carrying reboots.
`scripts/tools/regsnap-compare.py`: every TOPRGU and DBGTOP register right
before the PSCI call is identical between clean (`0x2`) and `0x800`
reboots, except TOPRGU `+0x24` (the non-reset register dc-1-pmos uses for
reboot mode), which LK sets to `0x44002000` for the first boot after an
a→b switch and `0x48002000` afterwards, with both outcomes seen for
`0x44002000`. So the kernel leaves nothing behind that decides the outcome;
the `0x800` variant comes from inside the vendor ATF (and what it drives) and
happens on the stock dc-1-pmos kernel too. Without ATF sources this is as
far as tracing goes.

**Decision:** treat the `0x800` reboot as a boot-chain property and make
sure it cannot cause a fallback: (1) soak the production kernel (opensol28 =
`46075b1ae` + `dc1-display.config`, no debug patches) b→b (bb12); (2)
acceptance with slot b marked successful (LK does not count tries for a
successful slot), which needs the owner's OK.

### bb12: production soak (opensol28, 2026-11-13)

opensol28 = integration `46075b1ae` (12d/0020 OVL-IRQ fix, dsi/0011 v2
display-takeover fix) with `configs/dc1-display.config` (`CONFIG_BUG` on, no
trace/debug options), b→b, relocated ramoops only. 6 rounds (round 7's
staging failed on the host: the Docker daemon had stopped; nothing was
written to the tablet). **39 handovers (#206–#244), 39 kernels booted, 0
boot failures.** 4 `0x800` reboots (~9 % of 45 reboots), each spending one
extra try and none causing a fallback.

Since the DSI fix (bb5–bb12): about 160 slot-b boots, **0 kernel boot
failures**; the only irregularity left is the ATF `0x800` reset variant
(~5–9 % of reboots, also on the stock dc-1-pmos kernel), which costs a slot
try on an unproven slot and nothing on a successful one (to be confirmed
by the acceptance run).

**Acceptance (needs the owner's OK):** install opensol28 on slot b, mark
slot b successful (`dc1-slotctl mark-successful b`; slot a stays proven as
the fallback), and run b→b reboots: expect every reboot, `0x800` ones
included, to come back on slot b.

## Correction: DSI fix v2 killed the panel; v3 (2026-11-13 night)

The "0 boot failures" counts from bb5 on only meant that the kernel came up
and answered SSH: `bb-trials.sh` did not check the display. A journal scan of
every opensol boot on the tablet:

| kernel | boots | `failed to initialize panel` |
|---|---|---|
| opensol25/25t/26t/26tb (before the DSI fix) | 81 | 0 |
| opensol27tc (v2), verbose command line (bb5) | 47 | 0 |
| opensol27tc, quiet command line (bb6) | 13 | 13 |
| opensol27ts/tw/tp/tr, opensol28 (v2, quiet) | 105 | 105 |

With the normal (quiet) timing, v2 left the DSI unable to send commands:
the panel's first DCS command (`ff 20`) timed out (`Wait DSI IRQ(0x00000002)
Timeout`, `failed to initialize panel: -110`), the DSI interrupt fired once
per boot (the frame-end stop), `DSI_INTSTA` showed no `CMD_DONE`. The
verbose `drm.debug`/`ignore_loglevel` boots only worked because the logging
delayed the panel init. So the display stack was broken in every quiet run
from bb6 on; the boot-chain findings (ATF `0x800` reset variant, mode A)
are unaffected.

v3 (dsi/0011): after the frame-end stop, wait until `DSI_BUSY` (INTSTA bit
31) clears (≤100 ms) before the engine is reset; the community driver checks
the same before its handoff proceeds. opensol29 = integration `6e6eb3440`
(v3) with `dc1-display.config`: two quiet boots with a live panel (TE 236,
237 / 2 s), no DSI, OVL or vblank warnings. `bb-trials.sh` now records
`panel_fail` and TE edges for every boot. Validation: bb13.

### bb13: opensol29 (DSI fix v3) validated with display checks

opensol29 = integration `6e6eb3440` + `dc1-display.config`, quiet command
line (relocated ramoops only), b→b 7×7: **46 slot-b boots, all with a live
panel (TE 235–237 edges / 2 s), 0 panel failures**; 4 ATF `0x800` reboots,
all recovered on slot b. A journal scan of all 49 opensol29 boots on the
tablet finds none of: `failed to initialize panel`, `layers still busy`,
DSI busy/frame-end warnings, `Wait DSI IRQ`, `vblank wait timed out`,
`WARNING:`, `BUG:`.

## Status (2026-11-13, end of day)

- **Kernel candidate: opensol29** (`6e6eb3440`, `dc1-display.config` with
  `CONFIG_BUG`): display takeover fixed (dsi/0011 v3), OVL IRQ race fixed
  (12d/0020); 46/46 slot-b boots with a working panel.
- **Boot chain:** slot b's firmware is code-identical to slot a's. The only
  irregularity is the vendor-ATF `0x800` reset variant (~5–9 % of reboots,
  any kernel): one extra preloader pass that spends a slot try; harmless on
  a slot marked successful, tolerated in tests by ≥2 tries and the
  NOHANDOVER classification.
- **Owner decision pending:** install opensol29 on slot b and mark it
  successful (slot a stays proven).

### Installed: opensol29 on slot b, marked successful (2026-11-13)

With the owner's OK: opensol29 written to `boot_b` (live-framebuffer stub,
relocated ramoops on the command line), first boot checked (TE 236, none
of the warning patterns, GNOME up), then `dc1-slotctl mark-successful b`.
Acceptance, 10 consecutive reboots (`out/trials/accept-opensol29.tsv`):
**10/10 back on opensol29 in slot b with a live panel** (TE 236–237); one
was an ATF `0x800` reset (full PMIC reset, cold DRAM path) and it too came
back on slot b, with the slot metadata unchanged. Confirms that the `0x800`
variant is harmless on a successful slot.

### Installed: opensol30 on slot b (2026-11-14)

With the owner's OK, opensol30 (opensol29 + series 10: cpufreq-hw, LVTS,
thermal zones) replaced opensol29 on `boot_b`: same live-framebuffer stub and
command line (image `device-data/backups/boot_b-opensol30.img`, sha256
`a3f83682…`), installed with `scripts/tools/reinstall-slot-b.sh` (first boot
TE 236, then marked successful). Acceptance with
`scripts/tools/accept-trials.sh` (`out/trials/accept-7.4.0-rc2-opensol30.tsv`):
**10/10 back on opensol30 in slot b with a live panel** (TE 236–237), one
`0x800`/cold-DRAM reboot among them, slot metadata unchanged. Back to
opensol29: `scripts/tools/reinstall-slot-b.sh` with its defaults.

### Installed: opensol32 on slot b (2026-11-14)

opensol32 = opensol30 + lid switch (`gpio-keys`) + S-35390A RTC with
`rtc0`/`rtc1` aliases (low-risk DT change). Installed with
`scripts/tools/reinstall-slot-b.sh device-data/backups/boot_b-opensol32.img
7.4.0-rc2-opensol32+` (sha256 `09f8606e…`), first boot checked (live panel),
marked successful. No acceptance run (owner: not needed for low-risk
changes). Lid closing is unverified (no cover at hand). Back to opensol30:
same script with `boot_b-opensol30.img` / `7.4.0-rc2-opensol30+`.

### Installed: opensol37 on slot b (2026-11-14)

opensol37 = opensol32 + audio (series 17, `docs/audio.md`). Image
`device-data/backups/boot_b-opensol37.img` (sha256 `2b7d8558…`), same stub
and command line as before; installed with `reinstall-slot-b.sh`, first
boot checked (live panel), marked successful. Sound card `mt6789-dc1` is
up and the amps are off while idle. The UCM files and the WirePlumber
profile are on the root filesystem (`docs/audio.md`, device changes).

### Installed: opensol58 on slot b (2026-11-15)

opensol58 = opensol55 + series 14/5–6 (MUSB host role across boot,
`docs/usb.md`). Image `device-data/backups/boot_b-opensol58.img` (sha256
`ad044085…`), same stub and command line; installed with `install-kernel.sh
opensol58`, first boot checked (TE 237 / 2 s), marked successful. (The
installs of opensol41, 53 and 55 are recorded in `docs/power.md` and
`docs/usb.md`.) Back to opensol55: `scripts/tools/install-kernel.sh
opensol55`.

### Installed: opensol60 on slot b (2026-11-15)

opensol60 = opensol58 + USB DMA (`CONFIG_USB_INVENTRA_DMA`) + `ZONE_DMA`/
`ZONE_DMA32`, with the new live-framebuffer stub `dtbswap-livefb-sw.bin`
(drops LK's `swiotlb=noforce`; `docs/usb.md` "DMA"). Image
`device-data/backups/boot_b-opensol60.img` (sha256 `9d04027f…`); installed with
`install-kernel.sh opensol60`, first boot checked (TE 237 / 2 s, swiotlb
64 MB at 0xea000000), marked successful. Back to opensol58:
`scripts/tools/reinstall-slot-b.sh device-data/backups/boot_b-opensol58.img
7.4.0-rc2-opensol58+` (its image has the old stub, which is fine for it).

### Installed: opensol63 on slot b (2026-11-15)

opensol63 = opensol60 + series 19 (CPU idle states) + series 20 (MT7902
SDIO power saving) + `NO_HZ_IDLE`, menu/TEO governors and the PSCI cpuidle
driver in the config. Image `device-data/backups/boot_b-opensol63.img`
(sha256 `77a606c4…`), `-sw` stub; installed with `install-kernel.sh opensol63`,
first boot checked (TE 237), marked successful. Back to opensol60:
`scripts/tools/reinstall-slot-b.sh device-data/backups/boot_b-opensol60.img
7.4.0-rc2-opensol60+`.

### Installed: opensol64 on slot b (2026-11-15)

opensol64 = opensol63 + series 21 (display power domain off when blanked).
Image `device-data/backups/boot_b-opensol64.img` (sha256 `c9f9ad31…`), `-sw`
stub; installed with `install-kernel.sh opensol64`, first boot checked
(TE 237), marked successful. Back to opensol63:
`scripts/tools/reinstall-slot-b.sh device-data/backups/boot_b-opensol63.img
7.4.0-rc2-opensol63+`.

### Installed: opensol66, opensol72, opensol74 (2026-11-15/16)

ALS (66), unused clocks off + MUSB runtime PM + SPM s2idle state (72, first
install with the `-sw-clk` stub), panfrost suspend fix + RT9471 node (74,
image sha256 `8b8ad0ff…`). Details in `docs/power.md` .

### Installed: opensol79 on slot b (2026-11-17)

opensol79 = opensol74 + series 10 patch 5 (LVTS reprogrammed on resume).
Image `device-data/backups/boot_b-opensol79.img` (sha256 `c478f1d1…`),
`-sw-clk` stub; first boot TE 236, all thermal zones read.

### Installed: opensol82 on slot b (2026-11-17)

opensol82 = opensol79 + series 22 (Wi-Fi card powered off in suspend and
re-probed). Image `device-data/backups/boot_b-opensol82.img` (sha256
`b6428007…`), `-sw-clk` stub; first boot TE 236, Wi-Fi and Bluetooth up,
thermal zones read; s2idle ≈2 mA. Back to opensol79:
`scripts/tools/reinstall-slot-b.sh device-data/backups/boot_b-opensol79.img
7.4.0-rc2-opensol79+`.

## Debugging a hang inside suspend/resume (2026-11-17)

The MT7902 power-off work (12 test boots of opensol81) hung inside system
resume; the hardware watchdog reset the SoC ≈30 s later and LK fell back to
slot a. What found it:
- boot the test kernel with `--cmdline 'no_console_suspend'`
  (`boot-trials.sh`): the console keeps printing through suspend and resume
  into the relocated ramoops, and `scripts/tools/fetch-boot-archive.sh`
  from slot a then shows the last lines before the reset
  (`prev-console.txt`). Without it the console stops at "Suspending
  console(s)". `pm_print_times=1` added nothing visible there;
- a timed-out MCU command in a loop is a "hang" too: userspace stays frozen
  during resume, so systemd stops feeding the watchdog;
- dump the device's interrupt status on the first timeout (debug patch):
  `WHISR` WDT_INT showed the Wi-Fi firmware itself had crashed;
- after each such run slot b is dead: reinstall the daily image.
