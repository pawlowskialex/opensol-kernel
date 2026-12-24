#!/usr/bin/env python3
"""Print the properties of every CRTC and connector of a DRM card (no master needed)."""
import ctypes, fcntl, os, struct, sys

def IOWR(nr, size): return (3 << 30) | (size << 16) | (0x64 << 8) | nr
fd = os.open(sys.argv[1] if len(sys.argv) > 1 else "/dev/dri/card1", os.O_RDWR)

def ioctl(nr, fmt, *vals):
    buf = bytearray(struct.pack(fmt, *vals))
    fcntl.ioctl(fd, IOWR(nr, len(buf)), buf)
    return struct.unpack(fmt, buf)

RES = "<QQQQIIIIIIII"
r = ioctl(0xA0, RES, *([0] * 12))
crtcs = (ctypes.c_uint32 * r[5])(); conns = (ctypes.c_uint32 * r[6])()
ioctl(0xA0, RES, 0, ctypes.addressof(crtcs), ctypes.addressof(conns), 0, 0, r[5], r[6], 0, 0, 0, 0, 0)

def props(oid, otype, label):
    G = "<QQIII4x"
    n = ioctl(0xB9, G, 0, 0, 0, oid, otype)[2]
    ids = (ctypes.c_uint32 * n)(); vals = (ctypes.c_uint64 * n)()
    ioctl(0xB9, G, ctypes.addressof(ids), ctypes.addressof(vals), n, oid, otype)
    for i in range(n):
        p = ioctl(0xAA, "<QQII32sII", 0, 0, ids[i], 0, b"", 0, 0)
        print("%s %d: %s = %d" % (label, oid, p[4].rstrip(b"\0").decode(), vals[i]))

for c in crtcs: props(c, 0xCCCCCCCC, "crtc")
for c in conns: props(c, 0xC0C0C0C0, "connector")
