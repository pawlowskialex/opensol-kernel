#!/usr/bin/env python3
"""Dump 32-bit MMIO registers through /dev/mem (read-only; run as root).

  mmio-dump.py BASE-HEX OFF-HEX[-END-HEX] [OFF...]   e.g. 14000000 f00-f40 100 1a0

Only read blocks whose power domain and clocks are on: reading a powered-off
block can stall the bus and hang the SoC.
"""
import ctypes
import mmap
import os
import sys

base = int(sys.argv[1], 16)
offs = []
for a in sys.argv[2:]:
    if "-" in a:
        s, e = (int(x, 16) for x in a.split("-"))
        offs += range(s, e, 4)
    else:
        offs.append(int(a, 16))
page = base & ~0xfff
span = ((base + max(offs) + 4 - page + 0xfff) // 0x1000) * 0x1000
# Mapped writable only so ctypes can issue single 32-bit loads (slicing an
# mmap copies bytewise); nothing is ever written.
fd = os.open("/dev/mem", os.O_RDWR | os.O_SYNC)
m = mmap.mmap(fd, span, mmap.MAP_SHARED, mmap.PROT_READ | mmap.PROT_WRITE, offset=page)
for o in offs:
    v = ctypes.c_uint32.from_buffer(m, base - page + o).value
    print("%#010x +%#05x = %#010x" % (base + o, o, v))
