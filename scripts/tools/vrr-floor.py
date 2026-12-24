#!/usr/bin/env python3
"""How low can the DC-1 panel refresh? Stretch the DSI vertical front porch
(VFP_NL) for a series of target rates in video mode, ~5 s each, and measure
the real rate from TE (GPIO83, 2 edges per frame). Run from the 120 Hz mode
(VFP_NL 54, vtotal 1662, 118.5 Hz). Restores VFP_NL at the end.

  vrr-floor.py [Hz ...]   (root; default 48 40 30 24 20 15 10 5)
"""
import ctypes, mmap, os, subprocess, sys, time

BASE, VFP_NL = 0x14013000, 0x28
fd = os.open("/dev/mem", os.O_RDWR | os.O_SYNC)
m = mmap.mmap(fd, 0x1000, mmap.MAP_SHARED, mmap.PROT_READ | mmap.PROT_WRITE, offset=BASE)
vfp = ctypes.c_uint32.from_buffer(m, VFP_NL)
orig = vfp.value
assert orig == 54, f"expected the 120 Hz mode (VFP 54), got {orig}"
line_us = 1e6 / (118.5 * 1662)            # measured line time in the 120 Hz mode
rates = [float(x) for x in sys.argv[1:]] or [48, 40, 30, 24, 20, 15, 10, 5]


def te_rate(secs=3.0):
    out = subprocess.run(["timeout", str(secs), "gpiomon", "-c", "gpiochip0", "83"],
                         capture_output=True, text=True).stdout.splitlines()
    return len(out) / 2 / secs


try:
    for i, hz in enumerate(rates, 1):
        want = int(1e6 / hz / line_us) - (1600 + 2 + 6)
        vfp.value = want
        got = vfp.value
        time.sleep(1.5)
        print(f"step {i}: target {hz:g} Hz, VFP_NL {want} (readback {got}), TE {te_rate():.1f} Hz", flush=True)
finally:
    vfp.value = orig
    time.sleep(0.3)
    print(f"restored VFP_NL {vfp.value}, TE {te_rate(2):.1f} Hz")
