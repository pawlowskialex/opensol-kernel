# USB (series 14): findings

Started 2026-11-14.

## Current state (2026-11-15)

- **Device mode works** (opensol53): the Mac enumerates the tablet at
  480 Mbit/s, macOS brings up the ECM interface ("dc1-pmos", `en19`), and
  SSH over the cable works: `DC1_USB=1 scripts/dc1`. Latency ~1 ms (Wi-Fi
  ~25 ms); 64 MiB over SSH in 9.2 s = 7.3 MB/s (Wi-Fi 4.4 MB/s).
- Mainline's MUSB glue (`drivers/usb/musb/mediatek.c`) is used with two
  fixes (patches 4 and 5) plus one MUSB core fix (patch 6); the role comes
  from TCPM through the glue's USB role switch.
- **Host mode works** (opensol55) when the hub is plugged in after boot:
  the tablet becomes power source (OTG 5 V / 500 mA, PD contract with the
  hub) and data host, and enumerates the owner's hub chain (USB2.0 hubs
  214b:7250 and 14cd:8608), a Realtek RTL8152 Ethernet adapter (`r8152`,
  `eth0`) and a MXTronics card reader (`usb-storage`). Since opensol57 this
  also works with the hub attached across boot (patches 5 and 6; see "Host
  mode across boot" below).
- **DMA** since opensol60 (Inventra engine, swiotlb bounce buffers below
  4 GiB; no patch, config + stub fix): SSH download 9.2 → 21.2 MB/s, card
  reads 5.2 → 7.4 MB/s; upload unchanged at ~6.8 MB/s ("DMA" below).

## Hardware

- **Controller:** MUSB dual-role, `usb@11200000`, SPI 128, clocks
  `CLK_IFRAO_SSUSB` (main), `CLK_TOP_USB_TOP_SEL` (mcu),
  `CLK_APMIXED_USBPLL` (univpll), no power domain. Compatible
  `mediatek,mt6789-musb`, `mediatek,mtk-musb`.
- **PHY:** T-PHY v2, `t-phy@11f40000`, one U2 port at offset 0 (26 MHz ref).
  Stock tuning: eye-vrt 7, eye-term 4, discth 7 (the last two are the
  defaults). Not carried over: stock's `rx_sqth = 5` (no mainline property)
  and the `intr` efuse calibration (cell offset unknown).
- **VBUS** goes to the MT6375 only: the PHY's session inputs stay at
  "session end", so MUSB never sees a valid B-session without help. The
  community forced the session signals in the T-PHY (`mediatek,force-vbus-
  valid` on `u2port0`).

## Series 14 (`patches/make-usb-v1.py` + DT in `make-dts-m2.py`)

1. dt-bindings: usb: mediatek,musb: MT6789, and a graph `port` as an
   alternative to the `connector` child for the role switch.
2. dt-bindings: phy: mediatek,tphy: MT6789 (v2) and
   `mediatek,force-vbus-valid`.
3. phy: mediatek: tphy: with that flag, `set_mode` forces VBUSVALID +
   B/A-session valid (device) or VBUSVALID + A-session valid (host), and
   returns the signals to detection in OTG mode (no role).
4. usb: musb: mediatek: set the PHY mode before starting a session.
5. usb: musb: mediatek: start the controller for the host role (when no
   gadget driver is bound); exports `musb_start()`.
6. usb: musb: gadget: leave a host session alone on gadget (un)binding.
7. DT: MUSB + T-PHY nodes in `mt6789.dtsi`; on the DC-1, MUSB in OTG mode
   with `usb-role-switch` and a graph link to the MT6375 connector's
   high-speed port, `u2port0` with `mediatek,force-vbus-valid` and
   eye-vrt 7; the connector's data role becomes "dual".

The community also changed the MUSB glue (keep the gadget bound across role
changes, set the host role in a different order) and added two late-probe
debug hacks; none of that was needed for device mode.

## Host mode (opensol54–55, 2026-11-14)

- **opensol53** (data role "device"): with the owner's hub the tablet became
  source, but TCPM reported "Data role mismatch" and looped through error
  recovery. Fix: connector `data-role = "dual"` (in the "Enable USB" DT
  patch).
- **opensol54** (dual): source + host, PD contract with the hub (SRC_READY,
  partner identity and SVIDs read), role switch "host", MUSB sees the hub
  connect at high speed, but every descriptor read times out (-110).
- **MUSB glue bug (patch 4):** `mtk_otg_switch_set()` started the host
  session (DEVCTL SESSION, host mode) *before* `phy_set_mode()`, i.e. while
  the PHY still reported a B-device (ID high, and with the forced
  device-mode session signals). Now the PHY mode is set first in every role.
- **opensol55:** still fails at boot, but a role cycle (none → host via
  `/sys/class/usb_role/*/role`) enumerates the whole hub chain, and so does
  unplugging and replugging the hub.
- **Why boot fails:** dc-1-pmos's `dc1-usb-gadget` unbinds and rebinds the
  gadget at ~5.5 s, after TCPM set the host role at ~1.9 s. MUSB's
  `musb_gadget_stop()`/`musb_gadget_start()` stop and restart the
  controller as a B-device regardless of the current role (DevCtl
  0x5d → 0x98 on an unbind while the hub was enumerated; the code has a
  FIXME about this). That is MUSB core behaviour. The soft-connect pull-up
  is not the issue: host mode works with POWER 0xf0 (soft-connect on).
- Fixed in opensol57–58; see the next section.

## Host mode across boot (opensol56–57, 2026-11-14)

- **opensol56** (patch 6 only: `musb_gadget_start()`/`musb_gadget_stop()`
  leave the controller alone while `is_host` and DEVCTL SESSION are set):
  the hub still wasn't enumerated, and there was no `usb 1-1` line at all.
  Registers: DevCtl 0x5d (host session, A-device, full-speed device seen),
  but IntrUsbE 0x00, IntrTxE 0x0000 and Power 0x40: **the controller's
  interrupts had never been enabled.**
- **Why:** in OTG mode only the gadget driver starts MUSB (`musb_start()`:
  interrupts, HSENAB). The root hub's port power starts it only when
  `musb_has_gadget()` is true, which is false in OTG mode. On opensol55 the
  gadget bind at ~5.7 s did start it, but also reset the state to B_IDLE and
  dropped the host session. With patch 6 alone, nothing started it.
  - Boot order: TCPM sets the host role at 1.89 s (PD contract 2.30 s); the
    initramfs binds and unbinds its gadget; `dc1-usb-gadget` binds at ~5.7 s.
- **Patch 5:** the MediaTek glue calls `musb_start()` (inside a runtime PM
  get/put) when switching to the host role with no gadget driver bound,
  before it sets the session. With a gadget bound, the gadget has already
  started the controller, and `musb_start()` would clear SOFTCONN, which a
  later device role needs.
- **opensol57** (patches 5 + 6): with the hub chain attached across boot,
  everything enumerates at 2.28–3.37 s (hubs, RTL8152 `eth0`, card reader)
  and survives the gadget rebind. Display live (TE 236 / 2 s). Device mode
  with the Mac at boot was re-checked on opensol56 (patch 6 doesn't change
  that path): link "configured", SSH over USB.
- **Unplug after a boot-time host session (opensol57):** no `USB disconnect`;
  the hubs stayed listed until the next host session (the next connect
  clears them). Device mode with the Mac afterwards worked (SSH over USB,
  64 MiB in 7.3 s). A normal replug (gadget bound before the host session)
  disconnected fine. Reproduced without a reboot by unbinding and rebinding
  the gadget during a host session (a `systemd-run` watcher), traced with
  the `musb` tracepoints plus kprobes on `mtk_otg_switch_set`,
  `musb_gadget_start/stop`, `musb_start/stop` and `musb_root_disconnect`:
  MUSB raised the disconnect but logged `DISCONNECT (b_idle) as Host` and
  ignored it. **Cause:** `otg_set_peripheral()` in patch 6's host branch;
  the generic PHY's `nop_set_peripheral()` sets the OTG state to B_IDLE
  unless it is B_PERIPHERAL. Fix (opensol58): save and restore the OTG state
  around it.
- **opensol58** (patch 6 with the state fix): booted with the hub chain
  attached, all enumerated, OTG state `a_host` after the gadget rebind
  (`/sys/bus/platform/devices/musb-hdrc.4.auto/mode`); unplug → `USB
  disconnect` for all four devices; Mac plugged in → `b_peripheral`, link
  configured, SSH over USB.
  - Note: `tcpm_log()` drops messages while the port is disconnected and
    unattached, so the role-none request at an unplug may be missing from
    the TCPM log; the kprobe on `mtk_otg_switch_set` shows it.
- Seen once, on opensol56 with the hub attached at boot: ten
  `bq78z100-0: driver failed to report 'capacity' property: -110` at ~11 s.
  Not on opensol57 (same hub, capacity reads fine). Watch for it.

## DMA (opensol59–60, 2026-11-15)

- **Engine:** RAMINFO (0x79) = 0x8b: 8 Inventra DMA channels, RAM bits 11.
  The glue already supports the engine (`MUSB_DMA_INVENTRA`, DMA IRQ in the
  L1 status) with a **32-bit** mask; no high-address bits are known for this
  MUSB (MediaTek's 36-bit DMA flag exists only in mtu3).
- **RAM above 4 GiB** (8 GiB, up to 0x2_3fff_ffff) means bounce buffers, and
  two things prevented them:
  1. LK passes **`swiotlb=noforce`**, which disables swiotlb for good (a
     later `swiotlb=` can't undo it). The dtbswap stub now drops that one
     argument while copying LK's command line
     (`patches/community/dtbswap-drop-swiotlb-noforce.diff`, host test
     `scripts/tests/stub-bootargs-test.sh`; stubs
     `/work/out/dtbswap-livefb-sw.bin` and `dtbswap-trace-sw.bin`).
     Booted with opensol58 (PIO): swiotlb active, everything else unchanged.
  2. **`CONFIG_ZONE_DMA`/`ZONE_DMA32` were off** (inherited from the
     community's minimal `jagar_defconfig`, no reason recorded). Without a
     DMA zone, arm64's DMA limit is the end of RAM, so the pool landed at
     0x2_3510_0000. With both zones on (as in arm64 defconfig): ZONE_DMA =
     0x4000_0000–0xffff_ffff, Normal above, swiotlb 64 MB at 0xea00_0000.
- **opensol60** = opensol58 + `CONFIG_USB_INVENTRA_DMA` + both DMA zones,
  booted with the `-sw` trace stub: display live (TE 237), device mode
  works. kprobes during a transfer: ~28 000 `dma_channel_program` calls,
  all with addresses inside the swiotlb pool, and as many
  `swiotlb_tbl_map_single` bounces. Data intact (sha256 of 64 MiB down and
  32 MiB up).
- **Throughput, SSH over USB to the Mac (same kernel, PIO = boot with
  `musb_hdrc.use_dma=0`):** down 9.2 → **21.2 MB/s**; up 6.6 → 6.8 MB/s. The
  upload is not CPU-bound (tablet 90 % idle), so it's limited by the gadget
  RX path (per-packet handling of ECM's short-terminated OUT transfers) or
  by the Mac's ECM driver. Follow-up, not a regression.
- **Host mode, Realtek USB 3.0 card reader (0bda:0306) with a 478 GiB card,
  plugged in directly,** read-only (`blockdev --setro`, `dd iflag=direct`,
  256 MiB at 0 and at 100 GiB): PIO 5.1/5.3 MB/s → DMA **7.1/7.7 MB/s**,
  identical sha256 in both modes; 1 GiB read twice under DMA, identical; no
  I/O or MUSB errors. The reader stayed attached across the DMA boot and
  enumerated at boot (also a check of 14/5–6 with a different device).
- `platform mt6375-*: DMA mask not set` (MT6375 MFD cells, which do no
  DMA) is not new: opensol58 logs it too.

## Notes

- dc-1-pmos's `dc1-usb-gadget` service binds its gadget `g1` (ACM×2 + ECM,
  vendor 0x18d1, product 0x4ee7, serial "dc1-pmos", usb0 172.16.42.1/24)
  as soon as a UDC exists. macOS handles ECM; NCM isn't needed. The Mac's
  `en19` had 172.16.42.2.
- Until opensol59 `CONFIG_MUSB_PIO_ONLY=y`; since opensol60 the Inventra DMA
  engine (see "DMA"). `musb_hdrc.use_dma=0` on the command line goes back
  to PIO without a rebuild.
- One `musb_g_ep0_irq: SetupEnd came in a wrong ep0stage setup` message at
  enumeration; harmless so far.
- fw_devlink reports a fixed dependency cycle between `usb@11200000` and the
  connector (the graph link points both ways); harmless.

## Next

- (Done: the boot-time host case and the unplug after it, opensol58.)
- (Done: device mode with the Mac re-verified on opensol55 right after host
  mode; opensol55 installed on slot b.)
- BC1.2 vs. USB data: detection now runs while the PHY is in use; check
  enumeration on replug.
- DMA: done (opensol60), device and host mode. The gadget RX (upload)
  path: understood, not fixed (below).

## Gadget upload limit (2026-11-18, opensol101, SSH over the cable)

`scripts/tools/usb-throughput.sh`: 64 MiB `dd` into `ssh … 'cat > /dev/null'`
and `head -c 64M /dev/zero` back, MUSB IRQ (180) counted around each:

| Setup | up (Mac → tablet) | IRQs per MiB up | down |
|---|---|---|---|
| default (IRQ on CPU0, A55, schedutil) | 7.4 MB/s | ~2660 | 20.4 MB/s |
| CPU0 cluster at 2.0 GHz (performance) | 7.4 MB/s | ~2570 | 22.0 MB/s |
| IRQ 180 on CPU7 (A76) | 10.8 MB/s | ~2540 | 20.8 MB/s |
| IRQ on CPU7, both clusters performance | 11.4 MB/s | ~2910 | 23.7 MB/s |

- **Cause:** `rxstate()` in `musb_gadget.c` uses Inventra DMA mode 0 for
  OUT requests unless the function sets `short_not_ok` (only mass storage
  does): one DMA per 512-byte packet, an endpoint interrupt plus a DMA
  interrupt each, i.e. ~2048 packet IRQs per MiB. The per-packet path is
  CPU-bound on the core that takes the IRQ; a faster little core doesn't
  help, a big core does.
- **Not pursued:** a kernel fix means RX DMA mode 1 for unknown-length OUT
  transfers (mainline's own comment: "didn't seem to work reliably"; needs
  short-packet handling while a mode-1 DMA is armed) or a driver for
  MediaTek's QMU queue engine (vendor only). IRQ placement on a big core is
  userspace policy (irqbalance), not a kernel default.
- All settings were reverted after the test (`schedutil`, affinity 0-7).
