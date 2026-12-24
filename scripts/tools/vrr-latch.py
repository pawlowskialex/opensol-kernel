#!/usr/bin/env python3
"""More MT6789 DSI "VFP early stop" timing, live (see vrr-timing.py).

  vrr-latch.py   (root, panel on, 120 Hz mode active: VFP_NL = 54)

  T1  when DSI_VFP_NL is latched: written in VACT, VSA, VBP and in the porch
  T2  the trigger bit's readback while it is pending
  T4  when OVL0 leaves idle (FLOW_CTRL_DBG) against the DSI's frame parts

Restores DSI_VFP_EARLY_STOP = 0 and VFP_NL = 54 at the end.
"""
import ctypes, mmap, os, time
DSI, OVL = 0x14013000, 0x14005000
fd = os.open("/dev/mem", os.O_RDWR | os.O_SYNC)
mp = lambda b: mmap.mmap(fd, 0x1000, mmap.MAP_SHARED, mmap.PROT_READ | mmap.PROT_WRITE, offset=b)
md, mo = mp(DSI), mp(OVL)
r = lambda m, o: ctypes.c_uint32.from_buffer(m, o)
vfp, early, d7 = r(md, 0x28), r(md, 0x3c), r(md, 0x164)
flow, osta = r(mo, 0x240), r(mo, 0x24)
now = time.perf_counter_ns
L = 1e6 / (118.5 * 1662) * 1000  # ns per line
EN, TRIG = 1, 1 << 8
assert vfp.value == 54 and early.value == 0
st = lambda: d7.value >> 12


def wait_edge(to):
    """wait until state becomes `to` (from something else)"""
    while st() == to:
        pass
    while st() != to:
        pass
    return now()


def porch_len():
    t0 = wait_edge(1)
    while st() == 1:
        pass
    return (now() - t0) / L


try:
    early.value = 0
    vfp.value = 1716
    time.sleep(0.1)
    print("T1: VFP_NL latch point (base 1716; write 800, measure the porch that follows)")
    for name, to, delay in (("in VACT +4 ms", 2, 4_000_000), ("in VACT +8.05 ms", 2, 8_050_000),
                            ("in VSA", 8, 0), ("in VBP", 4, 0), ("porch +20 us", 1, 20_000)):
        res = []
        for _ in range(4):
            t = wait_edge(to)
            while now() < t + delay:
                pass
            vfp.value = 800
            s_at = st()
            # measure the current/following porch
            if to == 1:
                while st() == 1:
                    pass
                cur = (now() - t) / L
                nxt = porch_len()
                res.append(f"state {s_at:x}: this porch {cur:.0f}, next {nxt:.0f}")
            else:
                res.append(f"state {s_at:x}: next porch {porch_len():.0f}, then {porch_len():.0f}")
            vfp.value = 1716
            for _ in range(3):
                porch_len()
        print(f"   write {name}: " + "; ".join(res))

    print("T2: trigger readback")
    early.value = EN | 1000 << 16
    vfp.value = 1716
    time.sleep(0.1)
    for name, to, delay in (("in VACT +2 ms", 2, 2_000_000), ("porch +50 us (MIN_NL 1000)", 1, 50_000)):
        t = wait_edge(to)
        while now() < t + delay:
            pass
        early.value = EN | TRIG | 1000 << 16
        t0, out, prev = now(), [], None
        while now() - t0 < 12_000_000:
            v = (early.value, st())
            if v != prev:
                out.append(f"+{(now() - t0) / 1000:.0f}us {v[0]:#x}/{v[1]:x}")
                prev = v
        print(f"   {name}: " + " ".join(out))
        time.sleep(0.05)

    print("T4: OVL0 FLOW_CTRL_DBG / STA vs DSI state, fixed mode")
    early.value = 0
    vfp.value = 54
    time.sleep(0.1)
    t0, out, prev = None, [], None
    wait_edge(2)
    t0 = wait_edge(1)
    while now() - t0 < 9_500_000:
        v = (flow.value, osta.value, st())
        if v != prev:
            if len(out) < 40:
                out.append(f"+{(now() - t0) / L:.0f}L flow {v[0]:#x} sta {v[1]:#x} dsi {v[2]:x}")
            prev = v
    print("   " + "\n   ".join(out))
finally:
    early.value = 0
    vfp.value = 54
    time.sleep(0.2)
    print("restored", vfp.value, hex(early.value), f"porch {porch_len():.0f}")
