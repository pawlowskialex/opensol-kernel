#!/usr/bin/env python3
"""Switching the MT6789 DSI "VFP early stop" on and off, live (see vrr-timing.py).

  vrr-onoff.py   (root, panel on, 120 Hz mode active: VFP_NL = 54)

  T5  enable and trigger in one write from EARLY_STOP = 0; when MIN_NL acts
  T6  switching off inside a stretched porch: VFP_NL back, trigger, then 0
  T7  EARLY_STOP = 0 inside a stretched porch, and with a trigger pending

Restores DSI_VFP_EARLY_STOP = 0 and VFP_NL = 54 at the end.
"""
import ctypes, mmap, os, time
DSI = 0x14013000
fd = os.open("/dev/mem", os.O_RDWR | os.O_SYNC)
md = mmap.mmap(fd, 0x1000, mmap.MAP_SHARED, mmap.PROT_READ | mmap.PROT_WRITE, offset=DSI)
r = lambda o: ctypes.c_uint32.from_buffer(md, o)
vfp, early, d7 = r(0x28), r(0x3c), r(0x164)
now = time.perf_counter_ns
L = 1e6 / (118.5 * 1662) * 1000
EN, TRIG = 1, 1 << 8
assert vfp.value == 54 and early.value == 0
st = lambda: d7.value >> 12


def wait_edge(to):
    while st() == to:
        pass
    while st() != to:
        pass
    return now()


def at(to, delay_us):
    t = wait_edge(to)
    while now() < t + delay_us * 1000:
        pass


def porches(n, watch=None):
    """lengths of the next n porches (the current one first if we are in it)"""
    out = []
    if st() != 1:
        wait_edge(1)
    t0 = now()
    for _ in range(n):
        while st() == 1:
            pass
        out.append(f"{(now() - t0) / L:.0f}")
        t0 = wait_edge(1)
    return " ".join(out)


def trace_early(ms):
    t0, out, prev = now(), [], None
    while now() - t0 < ms * 1_000_000:
        v = (early.value, st())
        if v != prev:
            out.append(f"+{(now() - t0) / 1000:.0f}us {v[0]:#x}/{v[1]:x}")
            prev = v
    return " ".join(out[:14])


try:
    print("T5a: fixed mode, EARLY 0 -> EN|MIN 54|TRIG in VACT +2 ms; VFP_NL 1716 written just before")
    at(2, 2000)
    vfp.value = 1716
    early.value = EN | TRIG | 54 << 16
    print("   ", trace_early(12))
    print("    porches:", porches(4))
    early.value = 0; vfp.value = 54; time.sleep(0.1)

    print("T5b: the same written 100 us into a 54-line porch")
    at(1, 100)
    vfp.value = 1716
    early.value = EN | TRIG | 54 << 16
    print("   ", trace_early(12))
    print("    porches:", porches(4))
    early.value = 0; vfp.value = 54; time.sleep(0.1)

    print("T5c: MIN_NL latch: running EN|MIN 54, VFP_NL 1716; write MIN 1000|TRIG in VACT +2 ms")
    early.value = EN | 54 << 16; vfp.value = 1716; time.sleep(0.1)
    at(2, 2000)
    early.value = EN | TRIG | 1000 << 16
    print("    porches:", porches(3))
    print("T5d: write MIN 54|TRIG 3 ms into a porch (MIN_NL 1000 active)")
    at(1, 3000)
    early.value = EN | TRIG | 54 << 16
    print("    porches (current first):", porches(3))

    print("T6: disable: in a long porch (+3 ms) VFP_NL 54, trigger; EARLY 0 in the next VACT")
    early.value = EN | 54 << 16; vfp.value = 1716; time.sleep(0.1)
    at(1, 3000)
    vfp.value = 54
    early.value = EN | TRIG | 54 << 16
    print("    porches (current first):", porches(2))
    at(2, 2000)
    early.value = 0
    print("    after EARLY 0:", porches(4), f"EARLY {early.value:#x}")

    print("T7: EARLY 0 written 3 ms into a long porch, no trigger (VFP_NL stays 1716)")
    early.value = EN | 54 << 16; vfp.value = 1716; time.sleep(0.1)
    at(1, 3000)
    early.value = 0
    print("    porches (current first):", porches(3))
    print("T7b: EN|TRIG pending (written in VACT), then EARLY 0 written 1 ms later")
    early.value = EN | 54 << 16; time.sleep(0.1)
    at(2, 2000)
    early.value = EN | TRIG | 54 << 16
    t = now()
    while now() < t + 1_000_000:
        pass
    early.value = 0
    print("    porches:", porches(3))
finally:
    early.value = 0
    vfp.value = 54
    time.sleep(0.2)
    print("restored", vfp.value, hex(early.value), "porches", porches(3))
