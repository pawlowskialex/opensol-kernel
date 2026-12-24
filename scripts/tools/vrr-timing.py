#!/usr/bin/env python3
"""Timing semantics of the MT6789 DSI "VFP early stop", measured live.

  vrr-timing.py [test ...]   (root, panel on, 120 Hz mode active: VFP_NL = 54)

Polls DSI_STATE_DBG7 bit 12 ("VFP period") in a tight loop and writes
DSI_VFP_EARLY_STOP / DSI_VFP_NL at chosen points of a frame, then reports how
long the porch (bit high) and the rest of the frame (bit low) lasted, in
lines. Answers what the driver needs to know:

  base     the bit itself in the fixed 120 Hz mode, and the DBG6/DBG7 values
  stretch  early stop on, VFP_NL 1716, no trigger
  early    trigger 50 us into the porch (before MIN_NL)
  minnl    the same with MIN_NL 1000
  mid      trigger 2 ms into the porch
  act      trigger in the active period (4 ms, 20 us and 8.0 ms after its start)
  grow     VFP_NL 1716 -> 3432 written 1 ms into the porch (no early stop)
  shrink   VFP_NL 1716 -> 54 written 4 ms into the porch (no early stop)
  guard    VFP_NL 1716 -> 1816 just before the porch would end, trigger
           300 us later (after the old end), VFP_NL back to 1716
  ovl      OVL0 frame-done status against the porch start (only while the
           kernel has the vblank interrupt off)

Restores DSI_VFP_EARLY_STOP = 0 and VFP_NL at the end.
"""
import ctypes, mmap, os, sys, time

DSI, OVL = 0x14013000, 0x14005000
VFP_NL, EARLY, DBG6, DBG7 = 0x28, 0x3C, 0x160, 0x164
OVL_INTEN, OVL_INTSTA = 0x04, 0x08
LINE_US = 1e6 / (118.5 * 1662)
EN, TRIG = 1, 1 << 8

fd = os.open("/dev/mem", os.O_RDWR | os.O_SYNC)


def mapping(base):
    return mmap.mmap(fd, 0x1000, mmap.MAP_SHARED, mmap.PROT_READ | mmap.PROT_WRITE, offset=base)


dsi, ovl = mapping(DSI), mapping(OVL)
vfp_nl = ctypes.c_uint32.from_buffer(dsi, VFP_NL)
early = ctypes.c_uint32.from_buffer(dsi, EARLY)
dbg6 = ctypes.c_uint32.from_buffer(dsi, DBG6)
dbg7 = ctypes.c_uint32.from_buffer(dsi, DBG7)
ovl_inten = ctypes.c_uint32.from_buffer(ovl, OVL_INTEN)
ovl_intsta = ctypes.c_uint32.from_buffer(ovl, OVL_INTSTA)
now = time.perf_counter_ns

try:
    os.sched_setaffinity(0, {max(os.sched_getaffinity(0))})
    os.sched_setscheduler(0, os.SCHED_FIFO, os.sched_param(10))
except OSError as e:
    print("no realtime priority:", e)


def record(frames, edge=None, delay_us=0, actions=(), every=3):
    """Poll the VFP bit for `frames` porch starts. On every `every`th `edge`
    (1 = porch start, 0 = porch end) run the `actions`, a list of
    (extra delay in us, callable), the first one `delay_us` after the edge.
    Returns [(t_ns, what)] with what = 1/0 for the bit's edges, "A<n>" for
    actions."""
    ev, n, edges = [], 0, 0
    prev = (dbg7.value >> 12) & 1
    queue = []
    while n < frames:
        v = (dbg7.value >> 12) & 1
        t = now()
        if v != prev:
            ev.append((t, v))
            prev = v
            if v:
                n += 1
            if actions and v == edge:
                edges += 1
                if edges % every == 0:
                    at, queue = t + int(delay_us * 1000), []
                    for i, (d, fn) in enumerate(actions):
                        at += int(d * 1000)
                        queue.append((at, i, fn))
        if queue and t >= queue[0][0]:
            _, i, fn = queue.pop(0)
            fn()
            ev.append((now(), f"A{i}"))
    return ev


def phases(ev):
    """[(porch lines, rest lines, [actions as (name, lines after the porch
    start or the porch end, whichever came last)])] per frame."""
    out, rise, fall, acts = [], None, None, []
    for t, w in ev:
        if w == 1:
            if rise is not None and fall is not None:
                out.append(((fall - rise) / 1000 / LINE_US, (t - fall) / 1000 / LINE_US, acts))
            rise, fall, acts = t, None, []
        elif w == 0:
            fall = t
        elif rise is not None:
            ref, tag = (fall, "act") if fall is not None else (rise, "vfp")
            acts.append(f"{w}@{tag}+{(t - ref) / 1000 / LINE_US:.0f}")
    return out


def show(title, ev, only_actions=True):
    print(f"== {title}")
    ph = phases(ev)
    plain = [p for p in ph if not p[2]]
    if plain:
        a = sorted(p[0] for p in plain)
        b = sorted(p[1] for p in plain)
        print(f"   frames without action: {len(plain)}; porch lines min/med/max "
              f"{a[0]:.0f}/{a[len(a) // 2]:.0f}/{a[-1]:.0f}; rest {b[0]:.0f}/{b[len(b) // 2]:.0f}/{b[-1]:.0f}")
    for i, p in enumerate(ph):
        if p[2]:
            nxt = ph[i + 1] if i + 1 < len(ph) else None
            s = f"   porch {p[0]:7.0f} rest {p[1]:6.0f}  {' '.join(p[2])}"
            if nxt:
                s += f"   | next porch {nxt[0]:.0f} rest {nxt[1]:.0f} {' '.join(nxt[2])}"
            print(s)
    sys.stdout.flush()


def w_early(v):
    return lambda: setattr(early, "value", v)


def w_vfp(v):
    return lambda: setattr(vfp_nl, "value", v)


orig_vfp, orig_early = vfp_nl.value, early.value
assert orig_vfp == 54 and orig_early == 0, f"expected the 120 Hz mode: VFP_NL {orig_vfp}, EARLY {orig_early:#x}"
tests = sys.argv[1:] or ["base", "stretch", "early", "minnl", "mid", "act", "grow", "shrink", "guard", "ovl"]
try:
    for t in tests:
        if t == "base":
            vals6, vals7 = set(), set()
            end = now() + 100_000_000
            while now() < end:
                vals6.add(dbg6.value)
                vals7.add(dbg7.value)
            print("== base: DBG6 values", " ".join(f"{v:#x}" for v in sorted(vals6)))
            print("         DBG7 values", " ".join(f"{v:#x}" for v in sorted(vals7)))
            show("base (fixed 120 Hz)", record(40))
        elif t == "stretch":
            early.value = EN | 54 << 16
            vfp_nl.value = 1716
            time.sleep(0.1)
            show("stretch: EN, MIN_NL 54, VFP_NL 1716, no trigger", record(20))
        elif t in ("early", "mid", "minnl"):
            mn = 1000 if t == "minnl" else 54
            early.value = EN | mn << 16
            vfp_nl.value = 1716
            time.sleep(0.1)
            d = 2000 if t == "mid" else 50
            show(f"{t}: trigger {d} us into the porch, MIN_NL {mn}",
                 record(30, edge=1, delay_us=d, actions=[(0, w_early(EN | TRIG | mn << 16))]))
            print(f"   EARLY readback {early.value:#x}")
        elif t == "act":
            early.value = EN | 54 << 16
            vfp_nl.value = 1716
            time.sleep(0.1)
            for d in (4000, 20, 8000):
                show(f"act: trigger {d} us after the porch end (frame start)",
                     record(30, edge=0, delay_us=d, actions=[(0, w_early(EN | TRIG | 54 << 16))]))
        elif t == "grow":
            early.value = 0
            vfp_nl.value = 1716
            time.sleep(0.1)
            show("grow: VFP_NL 1716 -> 3432 1 ms into the porch, back in the next active period",
                 record(30, edge=1, delay_us=1000, every=5,
                        actions=[(0, w_vfp(3432)), (20000, w_vfp(1716))]))
        elif t == "shrink":
            early.value = 0
            vfp_nl.value = 1716
            time.sleep(0.1)
            show("shrink: VFP_NL 1716 -> 54 4 ms into the porch, 1716 again 30 ms later",
                 record(30, edge=1, delay_us=4000, every=8,
                        actions=[(0, w_vfp(54)), (30000, w_vfp(1716))]))
        elif t == "guard":
            early.value = EN | 54 << 16
            vfp_nl.value = 1716
            time.sleep(0.1)
            show("guard: VFP_NL 1816 at 8.5 ms, trigger 300 us later, VFP_NL 1716",
                 record(30, edge=1, delay_us=8500, every=4,
                        actions=[(0, w_vfp(1816)), (300, w_early(EN | TRIG | 54 << 16)),
                                 (0, w_vfp(1716))]))
        elif t == "ovl":
            early.value = 0
            vfp_nl.value = orig_vfp
            time.sleep(0.1)
            if ovl_inten.value:
                print(f"== ovl: skipped, the kernel has the OVL interrupt on (INTEN {ovl_inten.value:#x})")
                continue
            res, prev, rise = [], (dbg7.value >> 12) & 1, None
            ovl_intsta.value = 0
            seen = None
            end = now() + 300_000_000
            while now() < end and not ovl_inten.value:
                s = ovl_intsta.value
                v = (dbg7.value >> 12) & 1
                t_ = now()
                if s & 2 and seen is None:
                    seen = t_
                    ovl_intsta.value = 0
                if v != prev:
                    prev = v
                    if v and seen is not None:
                        res.append((t_ - seen) / 1000 / LINE_US)
                    if v:
                        seen = None
            res.sort()
            if res:
                print(f"== ovl: OVL0 frame done precedes the porch start by min/med/max "
                      f"{res[0]:.1f}/{res[len(res) // 2]:.1f}/{res[-1]:.1f} lines ({len(res)} frames)")
            else:
                print("== ovl: no frame-done status seen before a porch start")
finally:
    early.value = orig_early
    vfp_nl.value = orig_vfp
    time.sleep(0.3)
    show(f"restored: VFP_NL {vfp_nl.value}, EARLY {early.value:#x}", record(10))
