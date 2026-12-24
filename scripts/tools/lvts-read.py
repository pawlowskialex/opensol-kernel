#!/usr/bin/env python3
"""Read the MT6789 LVTS measurement registers through /dev/mem (run as root).

  lvts-read.py [COUNT] [INTERVAL-S]

Converts each MSR with the MT8195 formula, T = (-250460 * raw >> 14) +
golden * 500 + 250460 (golden = efuse 0x1a4 byte 3). Works on whatever state
the controller is in (LK-initialised under dc-1-pmos, or the opensol driver).
Only run it while the LVTS clock is on (it is whenever LK or the driver left
the controller running)."""
import ctypes, mmap, os, sys, time
gt = open("/sys/bus/nvmem/devices/nvmem0/nvmem", "rb").read()[0x1a7]
fd = os.open("/dev/mem", os.O_RDWR | os.O_SYNC)
m = mmap.mmap(fd, 0x1000, mmap.MAP_SHARED, mmap.PROT_READ | mmap.PROT_WRITE, offset=0x1100b000)
names = [f"TS{c+1}_{s}" for c in range(4) for s in range(4)][:13]
def read():
    out = []
    for c in range(4):
        for s in range(4 if c < 3 else 1):
            for _ in range(2000):  # poll for the valid bit, as lvts_get_temp() does
                v = ctypes.c_uint32.from_buffer(m, c * 0x100 + 0x90 + 4 * s).value
                if v & 0x10000:
                    break
            raw = v & 0xffff
            out.append(((-250460 * raw) >> 14) + gt * 500 + 250460 if v & 0x10000 else None)
    return out
n = int(sys.argv[1]) if len(sys.argv) > 1 else 1
dt = float(sys.argv[2]) if len(sys.argv) > 2 else 1
print("t    " + " ".join(f"{x:>6}" for x in names))
t0 = time.time()
for i in range(n):
    print(f"{time.time()-t0:4.0f} " + " ".join(f"{(x/1000 if x is not None else float('nan')):6.1f}" for x in read()), flush=True)
    if i < n - 1: time.sleep(dt)
