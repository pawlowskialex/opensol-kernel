#!/usr/bin/env python3
"""Set the MT6789 DISP_CCORR0 colour matrix live through /dev/mem (root).

  grey-matrix.py read     show the matrix
  grey-matrix.py grey     every channel = BT.709 luma (R, G, B on one grey)
  grey-matrix.py colour   identity

Lost when the display is switched off or userspace sets a CTM.
"""
import ctypes
import mmap
import os
import sys

COEF = (0x80, 0x84, 0x88, 0x8C, 0x90)
MATRIX = {
    "grey": (0x01B305B9, 0x009401B3, 0x05B90094, 0x01B305B9, 0x00940000),
    "colour": (0x08000000, 0x00000000, 0x08000000, 0x00000000, 0x08000000),
}

if len(sys.argv) != 2 or sys.argv[1] not in ("read", *MATRIX):
    sys.exit(__doc__)
fd = os.open("/dev/mem", os.O_RDWR | os.O_SYNC)
m = mmap.mmap(fd, 0x1000, mmap.MAP_SHARED, mmap.PROT_READ | mmap.PROT_WRITE, offset=0x1400B000)
regs = [ctypes.c_uint32.from_buffer(m, o) for o in COEF]
for r, v in zip(regs, MATRIX.get(sys.argv[1], ())):
    r.value = v
print(" ".join(f"{r.value:08x}" for r in regs))
