#!/usr/bin/env python3
"""Read or write the MT6789 DISP_GAMMA0 LUT live through /dev/mem (root).

  gamma-lut.py read [FILE]        dump all 1024 entries (absolute R G B, 12 bit)
  gamma-lut.py write FILE         load a dump written by "read"
  gamma-lut.py test R G B         load a linear ramp per channel scaled by the
                                  given factors (e.g. 1 0 0: red only)

Layout as mainline's MT8195 data: BANK (0x100) bits 1:0 = bank of 256,
bit 2 = 12-bit mode; LUT0 (0x700) R 11:0, G 23:12; LUT1 (0xB00) B 11:0; even
entries absolute, odd entries the difference to the previous entry; reads
return absolute values. Only while the display is on (DISP domain powered,
gamma clock on). Mutter overwrites the table when night light changes.
"""
import ctypes
import mmap
import os
import sys

BASE = 0x1400D000
fd = os.open("/dev/mem", os.O_RDWR | os.O_SYNC)
m = mmap.mmap(fd, 0x1000, mmap.MAP_SHARED, mmap.PROT_READ | mmap.PROT_WRITE, offset=BASE)


def rd(o):
    return ctypes.c_uint32.from_buffer(m, o).value


def wr(o, v):
    ctypes.c_uint32.from_buffer(m, o).value = v


def read_lut():
    bank0 = rd(0x100)
    out = []
    for b in range(4):
        wr(0x100, b | 4)
        for j in range(256):
            w0, w1 = rd(0x700 + 4 * j), rd(0xB00 + 4 * j)
            out.append((w0 & 0xFFF, (w0 >> 12) & 0xFFF, w1 & 0xFFF))
    wr(0x100, bank0)
    return out


def write_lut(lut):
    bank0 = rd(0x100)
    for b in range(4):
        wr(0x100, b | 4)
        for j in range(256):
            n = b * 256 + j
            v = lut[n]
            if j % 2:
                v = tuple((lut[n][c] - lut[n - 1][c]) & 0xFFF for c in range(3))
            wr(0x700 + 4 * j, v[0] | v[1] << 12)
            wr(0xB00 + 4 * j, v[2])
    wr(0x100, bank0)


cmd = sys.argv[1]
if cmd == "read":
    lut = read_lut()
    text = "".join("%d %d %d %d\n" % (i, *e) for i, e in enumerate(lut))
    if len(sys.argv) > 2:
        open(sys.argv[2], "w").write(text)
    else:
        sys.stdout.write(text)
    print("CFG %#x BANK %#x SHADOW %#x" % (rd(0x20), rd(0x100), rd(0x14)), file=sys.stderr)
elif cmd == "write":
    lut = [tuple(int(x) for x in l.split()[1:4]) for l in open(sys.argv[2])]
    write_lut(lut)
elif cmd == "test":
    f = [float(x) for x in sys.argv[2:5]]
    write_lut([tuple(min(4095, round(i * 4095 / 1023 * f[c])) for c in range(3)) for i in range(1024)])
else:
    sys.exit(__doc__)
