#!/usr/bin/env python3
"""Write one 32-bit MMIO register through /dev/mem (root). Experiments only.

  mmio-write.py ADDR-HEX VALUE-HEX [MASK-HEX]   (with MASK: read-modify-write)

Prints the value before and after. Only touch powered, clocked blocks.
"""
import ctypes, mmap, os, sys
addr, val = int(sys.argv[1], 16), int(sys.argv[2], 16)
mask = int(sys.argv[3], 16) if len(sys.argv) > 3 else 0xffffffff
page = addr & ~0xfff
fd = os.open("/dev/mem", os.O_RDWR | os.O_SYNC)
m = mmap.mmap(fd, 0x1000, mmap.MAP_SHARED, mmap.PROT_READ | mmap.PROT_WRITE, offset=page)
r = ctypes.c_uint32.from_buffer(m, addr - page)
old = r.value
r.value = (old & ~mask) | (val & mask)
print("%#010x: %#010x -> %#010x" % (addr, old, r.value))
