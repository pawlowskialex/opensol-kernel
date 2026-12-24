#!/usr/bin/env python3
"""Probe MT6789 DSI "VFP early stop" (MediaTek Msync 2.0) live, in video mode.

  vrr-probe.py   (root, panel on, 120 Hz mode active: VFP_NL = 54)

Phases (TE edges from GPIO83 counted over 2 s each; 2 edges per frame):
  A  baseline
  B  early stop enabled, MIN_NL = 54, VFP_NL = 1716 (no trigger): ~60 Hz?
  C  B + trigger bit 8 every ~11 ms (~90 Hz)
  D  trigger every ~25 ms (~40 Hz requested; floor is the 60 Hz VFP)
Restores DSI_VFP_EARLY_STOP = 0 and VFP_NL = original at the end.
"""
import ctypes, mmap, os, subprocess, threading, time

BASE = 0x14013000
VFP_NL, EARLY = 0x28, 0x3C
fd = os.open("/dev/mem", os.O_RDWR | os.O_SYNC)
m = mmap.mmap(fd, 0x1000, mmap.MAP_SHARED, mmap.PROT_READ | mmap.PROT_WRITE, offset=BASE)
reg = lambda off: ctypes.c_uint32.from_buffer(m, off)


def te(secs=2.0):
    out = subprocess.run(["timeout", str(secs), "gpiomon", "-c", "gpiochip0", "83"],
                         capture_output=True, text=True).stdout
    return len(out.splitlines())


def trig_loop(period, secs, res):
    v = 1 | (MIN << 16)
    end = time.monotonic() + secs
    n = 0
    while time.monotonic() < end:
        reg(EARLY).value = v | (1 << 8)
        n += 1
        time.sleep(period)
    res.append(n)


orig_vfp = reg(VFP_NL).value
orig_early = reg(EARLY).value
MIN = orig_vfp
print(f"start: VFP_NL={orig_vfp} EARLY_STOP={orig_early:#x}")
try:
    print("A baseline TE/2s:", te())
    reg(EARLY).value = 1 | (MIN << 16)
    reg(VFP_NL).value = 1716
    time.sleep(0.2)
    print(f"B early-stop on, VFP_NL=1716: readback EARLY={reg(EARLY).value:#x} VFP={reg(VFP_NL).value}, TE/2s:", te())
    for name, per in (("C ~90 Hz", 0.011), ("D ~40 Hz", 0.025)):
        res = []
        t = threading.Thread(target=trig_loop, args=(per, 3.0, res)); t.start()
        time.sleep(0.5)
        n = te()
        t.join()
        print(f"{name} trigger: TE/2s {n}, triggers {res[0]}, EARLY readback {reg(EARLY).value:#x}")
finally:
    reg(EARLY).value = 0
    reg(VFP_NL).value = orig_vfp
    time.sleep(0.2)
    print(f"restored: VFP_NL={reg(VFP_NL).value} EARLY={reg(EARLY).value:#x}; TE/2s:", te())
